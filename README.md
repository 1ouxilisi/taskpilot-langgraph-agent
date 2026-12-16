# TaskPilot — LangGraph Multi-Tool Agent with Human Approval

[![tests](https://github.com/1ouxilisi/taskpilot-langgraph-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/1ouxilisi/taskpilot-langgraph-agent/actions/workflows/tests.yml)

[![Demo](https://img.shields.io/badge/Demo-live-brightgreen)](https://modelscope.cn/studios/hongxin123/taskpilot-demo)
[![Video](https://img.shields.io/badge/Video-3%20min-blue)](https://1ouxilisi.github.io/videos/taskpilot.html)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB)](https://www.python.org/)

**One-liner:** Give it a one-line task; the agent plans, calls tools (document search, read-only SQL, email), **pauses for human approval before any write action**, and resumes with a trace you can replay.

- **Live demo:** [Try TaskPilot on ModelScope](https://modelscope.cn/studios/hongxin123/taskpilot-demo)
- **3-min walkthrough video:** [Watch 3-min walkthrough](https://1ouxilisi.github.io/videos/taskpilot.html)
- **Evaluation:** [`results/eval_results.md`](results/eval_results.md) — 10-task set
- **UI preview:** `docs/ui.png` (Streamlit page paused at the approval gate)

![TaskPilot Streamlit UI](docs/ui.png)

---

## 1. Problem & approach

Most "agent demos" are a chat loop that calls a tool and hopes for the best. This one answers the three questions a client always asks: *what if it runs too long, what if it writes something wrong, and can you show me what it did?*

1. **Human-in-the-loop via `interrupt()`** — `send_email` is marked as a write tool. The graph routes to an approval node, `interrupt()` pauses the run, and the caller resumes with `Command(resume="approve" | "reject")`. Rejection becomes a tool result the agent can reason about. Interrupt state is persisted to SQLite (`data/checkpoints.db`), so a pending approval can be resumed after an API/UI process restart.
2. **Loop guard** — hard cap at `MAX_STEPS` (default 8).
3. **Read-only SQL** — `sql_query` only accepts a single `SELECT` / `WITH` statement (blocks `DELETE`, semicolons) and opens SQLite in read-only URI mode.
4. **Retry + structured trace** — tool calls retry once; every tool name lands in `tool_trace`, and all messages are kept in state (checkpointed per `thread_id`).
5. **10-task evaluation** — tool selection sequence, approval gating, and answer-fact checks.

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
| `send_email` | **write** | appends to `data/outbox.jsonl`; always gated by the approval node |

## 3. Evaluation results

10 tasks in `eval/tasks.jsonl` (7 read-only, 3 requiring approval):

| Mode | Task success | Approval gate correct | Answer contains expected facts |
| --- | --- | --- | --- |
| Offline scripted planner (`--offline`) | 10/10 = 100% | 10/10 | 10/10 |
| Real LLM (`deepseek-ai/DeepSeek-V4.1-Flash`) | 10/10 = 100% | 10/10 | 10/10 |

Real-LLM run: 2026-12-16 via OpenAI-compatible endpoint; tools called with native tool-calling, 3 write tasks correctly paused at the approval node. Offline still works without any API key.

Run: `python scripts/evaluate.py --offline` or `python scripts/evaluate.py` (needs `.env`), both write `results/eval_results.md`.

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
pytest -q
python scripts/evaluate.py --offline

# HTTP API (docs at /docs)
uvicorn app.api:app --reload

# Browser UI with Approve / Reject buttons (offline demo)
AGENT_FAKE=1 streamlit run app/ui.py
```

When `send_email` is reached, the CLI prints the pending call and asks `Approve? [y/N]`; `y` resumes the same thread, `n` puts a rejection tool result back to the agent.

## 5. Project structure

```
app/
  config.py   # env settings, paths
  state.py    # AgentState TypedDict
  tools.py    # tool schemas + search_docs / sql_query / send_email + retry wrapper
  agent.py    # graph nodes, conditional edges, fake planner, run_task()
  persistence.py # SQLite checkpointer (falls back to MemorySaver if extra missing)
  cli.py      # interactive CLI with approval prompt (supports --thread-id)
  api.py      # FastAPI /run + /resume (approval via thread_id)
  ui.py       # Streamlit UI: task box + Approve / Reject buttons
data/docs/         # 3 policy documents
data/sample.db     # created by scripts/seed_db.py
eval/tasks.jsonl   # 10 tasks with expected tools / approval / answer facts
scripts/evaluate.py
tests/test_tools.py, tests/test_graph_offline.py, tests/test_persistence.py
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
- Pending approvals persist across restarts via SQLite checkpoints, but there is still no long-term semantic memory across different threads — add a `memory` tool if cross-session recall is needed.
- `search_docs` is keyword/bigram scoring, not embeddings — fine for 3 docs, replace with the Project 1 retriever for real corpora.
- Approval is a binary approve/reject for all pending tool calls in the same step; per-call approval and editing arguments are next.

## License

MIT
