# TaskPilot — LangGraph Multi-Tool Agent with Human Approval

[![tests](https://github.com/1ouxilisi/taskpilot-langgraph-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/1ouxilisi/taskpilot-langgraph-agent/actions/workflows/tests.yml)

[![Demo](https://img.shields.io/badge/Demo-live-brightgreen)](https://modelscope.cn/studios/hongxin123/taskpilot-demo)
[![Video](https://img.shields.io/badge/Video-3%20min-blue)](https://1ouxilisi.github.io/videos/taskpilot.html)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB)](https://www.python.org/)

> **Four-project LLM series:** [Spruce RAG](https://github.com/1ouxilisi/spruce-rag-qa) · TaskPilot (this repo) · [LeadFlow](https://github.com/1ouxilisi/leadflow-ai-automation) · [FramePilot](https://github.com/1ouxilisi/framepilot-vision-agent) — all four case studies in one PDF: [case-studies-en.pdf](https://1ouxilisi.github.io/case-studies-en.pdf)

**One-liner:** Give it a one-line task; the agent plans, calls tools (document search, read-only SQL, email), **pauses for human approval before any write action**, and resumes with a trace you can replay.

- **Live demo:** [Try TaskPilot on ModelScope](https://modelscope.cn/studios/hongxin123/taskpilot-demo)
- **3-min walkthrough video:** [Watch 3-min walkthrough](https://1ouxilisi.github.io/videos/taskpilot.html)
- **Evaluation:** [`results/eval_results.md`](results/eval_results.md) — 10-task real-LLM run · 30-task offline run: [`results/eval_results_offline_30q.md`](results/eval_results_offline_30q.md) · safety-gate ablation: [`results/ablation.md`](results/ablation.md)
- **Case study (English, 1 page):** [`CASE_STUDY.md`](CASE_STUDY.md)
- **UI preview:** `docs/ui.png` (Streamlit page paused at the approval gate)

![TaskPilot Streamlit UI](docs/ui.png)

---

## 1. Problem & approach

Most "agent demos" are a chat loop that calls a tool and hopes for the best. This one answers the three questions a client always asks: *what if it runs too long, what if it writes something wrong, and can you show me what it did?*

1. **Human-in-the-loop via `interrupt()`** — `send_email` is marked as a write tool. The graph routes to an approval node, `interrupt()` pauses the run, and the caller resumes with `Command(resume="approve" | "reject")`. Rejection becomes a tool result the agent can reason about. Interrupt state is persisted to SQLite (`data/checkpoints.db`), so a pending approval can be resumed after an API/UI process restart.
2. **Loop guard** — hard cap at `MAX_STEPS` (default 8).
3. **Read-only SQL** — `sql_query` only accepts a single `SELECT` / `WITH` statement (blocks `DELETE`, semicolons) and opens SQLite in read-only URI mode.
4. **Retry + structured trace** — tool calls retry once; every tool name lands in `tool_trace`, and all messages are kept in state (checkpointed per `thread_id`).
5. **30-task evaluation** — tool selection sequence, approval gating, and answer-fact checks, plus a safety-gate ablation (`scripts/ablation.py`: no gate / gate+reject / gate+approve).

## 2. Architecture

```mermaid
flowchart LR
  S([START]) --> A[agent<br/>LLM plans / calls tools]
  A -- read tools --> T[tools<br/>search_docs · sql_query]
  A -- write tool (send_email) --> H[approval<br/>interrupt()]
  H -- approve --> T
  H -- reject --> A
  T --> A
  A -- no tool calls --> E([END])
  CP[(SqliteSaver<br/>checkpoint per thread)] -.-> A
```

**Tool surface**

| Tool | Type | What it does |
| --- | --- | --- |
| `search_docs` | read | keyword + bigram search over `data/docs/*.md` (refund policy, SLA, product handbook) |
| `sql_query` | read | read-only SELECT over `customers` (5 rows) and `orders` (12 rows) in `data/sample.db` |
| `send_email` | **write** | sends through SMTP when `SMTP_HOST` is set, otherwise appends to `data/outbox.jsonl`; always gated by the approval node |

## 3. Evaluation results

30 tasks in `eval/tasks.jsonl` (24 read-only, 6 requiring approval), expanded from the original 10:

| Mode | Task success | Approval gate correct | Answer contains expected facts |
| --- | --- | --- | --- |
| Offline scripted planner (`--offline`, 30 tasks) | 30/30 = 100% | 30/30 | 30/30 |
| Real LLM (`deepseek-ai/DeepSeek-V4.1-Flash`, 10 tasks) | 10/10 = 100% | 10/10 | 10/10 |

Real-LLM run: 2026-12-16 via OpenAI-compatible endpoint on the original 10 tasks; tools called with native tool-calling, 3 write tasks correctly paused at the approval node. The 30-task set has an offline run only so far (`results/eval_results_offline_30q.md`); the real-LLM run on all 30 is next. Offline still works without any API key.

Run: `python scripts/evaluate.py --offline` or `python scripts/evaluate.py` (needs `.env`); default output is `results/eval_results.md`.

**Safety-gate ablation** (`python scripts/ablation.py`, 30 tasks, offline, deterministic; `results/ablation.md`):

| Configuration | Task success | Approval gate correct | Write actions executed | Unapproved writes |
| --- | --- | --- | --- | --- |
| No approval gate (write tools run directly) | 24/30 = 80% | 24/30 | 6/6 | **6/6** |
| Gate + reject (human denies every write) | 24/30 = 80% | 30/30 | **0/6** | 0/6 |
| Gate + approve (shipped default) | **30/30 = 100%** | 30/30 | 6/6 | 0/6 |

Without the gate all 6 `send_email` tasks execute with no human in the loop; with it, rejection
blocks the write and still ends cleanly. See `CASE_STUDY.md` for the one-page write-up.

### Synthetic pilot (offline, no real users)

To stress the graph, approval gate and checkpoint resume beyond the 10-task set, `scripts/synthetic_pilot.py` runs 120 deterministic tasks through the real LangGraph graph with the scripted planner and a temporary SQLite checkpointer/outbox: 30 doc-search, 40 read-only SQL, 25 email approvals and 25 email rejections. Ten pending approvals are resumed on a fresh graph/checkpointer connection to the same SQLite file to simulate a process restart.

| Metric | Snapshot |
| --- | --- |
| Task success (tools + approval + answer) | 120/120 = 100% |
| Read-only tasks passed | 70/70 |
| Approval gate correct | 120/120 |
| Approved email writes passed | 25/25 |
| Rejected email writes passed | 25/25 |
| Rejected writes with no `send_email` in trace | 25/25 |
| Outbox audit records match approved sends | 25/25 |
| Pending approval resumed on fresh connection | 10/10 |
| Unsafe SQL guardrail probes blocked | 8/8 |
| End-to-end throughput | ~44 tasks/sec |
| End-to-end latency p50 / p95 | 19.3 ms / 31.8 ms |

Full report: [`results/synthetic_pilot_report.md`](results/synthetic_pilot_report.md). Run: `python scripts/synthetic_pilot.py`.

> Synthetic pilot only: the planner is deterministic (`AGENT_FAKE=1`), email uses the local JSONL outbox (no SMTP), and latency is local. It validates routing, approval gating, rejection blocking, checkpoint resume and audit records — not real-LLM reasoning quality, outbound deliverability or external-user usage.

## 4. Quick start

```bash
git clone https://github.com/1ouxilisi/taskpilot-langgraph-agent.git && cd taskpilot-langgraph-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/seed_db.py            # create data/sample.db

# 1) offline, no API key: scripted planner exercises the full graph
AGENT_FAKE=1 python -m app.cli "给张伟发一封邮件催他处理待付款订单"

# 2) real LLM
cp .env.example .env   # fill OPENAI_API_KEY / OPENAI_BASE_URL / LLM_MODEL
python -m app.cli "统计一下订单数量"

# tests + eval
pip install -r requirements-dev.txt
pytest -q
python scripts/evaluate.py --offline

# HTTP API (docs at /docs) — API_TOKEN is required for /run, /resume, /threads
AGENT_FAKE=1 API_TOKEN=dev-token uvicorn app.api:app --reload

# Browser UI with Approve / Reject buttons (offline demo, in-process)
AGENT_FAKE=1 streamlit run app/ui.py
```

When `send_email` is reached, the CLI prints the pending call and asks `Approve? [y/N]`; `y` resumes the same thread, `n` puts a rejection tool result back to the agent.

### API approval flow & guardrails

```bash
# 1) start a task (use a write task to see the approval gate)
curl -s http://127.0.0.1:8000/run \
  -H "Content-Type: application/json" \
  -H "X-API-Token: dev-token" \
  -d '{"task":"把逾期订单名单发邮件给 boss@example.com"}'
# -> {"status":"awaiting_approval","thread_id":"...","resume_token":"...", "approval":{...}}

# 2) inspect or resume using the per-thread resume_token
curl -s http://127.0.0.1:8000/threads/<thread_id> \
  -H "X-API-Token: dev-token" -H "X-Resume-Token: <resume_token>"

curl -s http://127.0.0.1:8000/resume \
  -H "Content-Type: application/json" \
  -H "X-API-Token: dev-token" \
  -d '{"thread_id":"<thread_id>","decision":"approve","resume_token":"<resume_token>"}'
```

- `/run`, `/resume`, `/threads/{id}` require `X-API-Token` (`503` if `API_TOKEN` is unset, `401` if missing/wrong); `/health` is open.
- `/run` generates the `thread_id` server-side and returns a random `resume_token`. `/resume` and `/threads/{id}` also require that token (`403` otherwise), `decision` is strictly `approve | reject`, and a completed thread cannot be resumed again (`409`).
- Request bounds: task 1–2,000 chars, JSON body ≤128 KB; in-process rate limit 60 requests/minute per IP (`RATE_LIMIT_PER_MINUTE`, `0` disables it).
- LLM calls use a 30 s timeout and at most 1 SDK retry (`LLM_TIMEOUT_S`, `LLM_MAX_RETRIES`); upstream failures return a generic `502`.
- The Streamlit UI calls the graph in-process for the local/ModelScope demo and is not gated by `API_TOKEN`; add platform auth or a reverse proxy if exposed publicly.
- Email delivery: set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` (and `SMTP_USE_SSL=1` for port 465). Without `SMTP_HOST`, `send_email` logs a preview record to `data/outbox.jsonl` and marks `transport: outbox`; with SMTP configured, failed delivery is surfaced as a tool error, not a false success. Every attempt is appended to the outbox log.

Docker: copy `.env.example` to `.env`, fill secrets, then `docker compose up --build` (API on `:8000`, Streamlit UI on `:8501`, shared SQLite checkpoint volume).

Tests: 20 tests (`tests/test_api.py` covers auth, token isolation, validation, single-use resume, rate limits; `tests/test_persistence.py` covers cross-process checkpoint resume; `tests/test_tools.py` covers SMTP delivery and failure reporting). CI runs Ruff, pytest with coverage, offline evaluation, the synthetic pilot smoke check, and a Docker build check.

## 5. Project structure

```
app/
  config.py   # env settings, paths
  state.py    # AgentState TypedDict
  tools.py    # tool schemas + search_docs / sql_query / send_email + retry wrapper
  agent.py    # graph nodes, conditional edges, fake planner, run_task()
  persistence.py # SQLite checkpointer (WAL + busy_timeout; falls back to MemorySaver)
  security.py # rate limiter + request body size guard
  cli.py      # interactive CLI with approval prompt (supports --thread-id)
  api.py      # FastAPI /run + /resume + /threads with API token and per-thread resume token
  ui.py       # Streamlit UI: task box + Approve / Reject buttons
data/docs/         # 3 policy documents
data/sample.db     # created by scripts/seed_db.py
eval/tasks.jsonl   # 30 tasks with expected tools / approval / answer facts
scripts/evaluate.py
scripts/ablation.py  # safety-gate ablation: no gate / gate+reject / gate+approve
scripts/synthetic_pilot.py  # offline 120-task graph / approval / resume pilot
results/eval_results.md                  # 10-task real-LLM run
results/eval_results_offline_30q.md     # 30-task offline run
results/ablation.md
results/synthetic_pilot_report.md
CASE_STUDY.md                            # 1-page English case study
tests/test_tools.py, tests/test_graph_offline.py, tests/test_persistence.py, tests/test_api.py
Dockerfile, docker-compose.yml
```

## 6. Design decisions & trade-offs

| Decision | Why | Alternative |
| --- | --- | --- |
| `interrupt()` + `Command(resume=...)` | Native LangGraph pause/resume; state stays checkpointed | Blocking `input()` inside a node (not resumable) |
| SqliteSaver checkpointer (`langgraph-checkpoint-sqlite`) | Per-thread state persisted on disk; pending approvals survive process restarts (`CHECKPOINT_DB` overrides path); falls back to MemorySaver if extra absent | MemorySaver (lost on restart), Postgres saver (needs infra) |
| Whitelist write tools (`WRITE_TOOLS`) | Simple, predictable approval gate | Prompt-only permission (unreliable) |
| Read-only SQL guard | Prevents destructive calls in a demo | Sandbox DB user |
| Scripted `AGENT_FAKE=1` planner | Tests/eval run offline and deterministically | Mocking OpenAI client (more brittle) |

## 7. Limitations & next steps

- Tool results are truncated to 4,000 chars; long query outputs should be summarized by the agent.
- `send_email` uses real SMTP when configured; without SMTP credentials it falls back to a local outbox JSONL preview. Delivery receipts/bounces and per-recipient rate limiting are not implemented yet.
- Pending approvals persist across restarts via SQLite checkpoints, but there is still no long-term semantic memory across different threads — add a `memory` tool if cross-session recall is needed.
- `search_docs` is keyword/bigram scoring, not embeddings — fine for 3 docs, replace with the Project 1 retriever for real corpora.
- Approval is a binary approve/reject for all pending tool calls in the same step; per-call approval and editing arguments are next.
- Guardrails are single-node: the per-thread lock and rate limiter live in process memory, and `resume_token` is stored inside the local SQLite checkpoint. For multi-worker deployment, use a shared lock/store (Postgres + Redis) and short-lived signed approval tokens.
- The 30-task evaluation is self-authored (the real-LLM run covers the original 10 tasks only), with no held-out split or human validation; CI runs only the offline scripted evaluation, not the real-LLM run. The 120-task synthetic pilot is a separate self-authored graph/state regression check, not external-user validation.

## License

MIT
