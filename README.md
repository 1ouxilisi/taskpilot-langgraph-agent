# TaskPilot — LangGraph Multi-Tool Agent with Human Approval

[![tests](https://github.com/1ouxilisi/taskpilot-langgraph-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/1ouxilisi/taskpilot-langgraph-agent/actions/workflows/tests.yml)
[![Demo](https://img.shields.io/badge/Demo-live-brightgreen)](https://modelscope.cn/studios/hongxin123/taskpilot-demo)
[![Video](https://img.shields.io/badge/Video-3%20min-blue)](https://1ouxilisi.github.io/videos/taskpilot.html)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB)](https://www.python.org/)

> **Four-project LLM series:** [Spruce RAG](https://github.com/1ouxilisi/spruce-rag-qa) · TaskPilot (this repo) · [LeadFlow](https://github.com/1ouxilisi/leadflow-ai-automation) · [FramePilot](https://github.com/1ouxilisi/framepilot-vision-agent) — case studies PDF: [case-studies-en.pdf](https://1ouxilisi.github.io/case-studies-en.pdf)

Give it a one-line task; the agent plans, calls tools (`search_docs`, read-only `sql_query`, `send_email`), **pauses for human approval before any write action**, and resumes with a trace you can replay.

- **Live demo:** [ModelScope](https://modelscope.cn/studios/hongxin123/taskpilot-demo) · **3-min walkthrough:** [video](https://1ouxilisi.github.io/videos/taskpilot.html)
- **Evidence:** [`10-task real-LLM run`](results/eval_results.md) · [`30-task offline run`](results/eval_results_offline_30q.md) · [`safety-gate ablation`](results/ablation.md) · [`120-task synthetic pilot`](results/synthetic_pilot_report.md) · [`CASE_STUDY.md`](CASE_STUDY.md)

![TaskPilot Streamlit UI](docs/ui.png)

---

## Numbers first

| Check | Result |
|---|---|
| 30-task offline run | task success **30/30**, approval gate **30/30**, expected answer facts **30/30** |
| Real-LLM run (`DeepSeek-V4.1-Flash`) | **10/10** on original 10 tasks; 3 write tasks paused correctly |
| Safety-gate ablation (30 tasks) | no gate: **6/6** unapproved writes executed · gate+approve: **30/30** success, **0/6** unapproved writes · gate+reject: **0/6** writes |
| 120-task synthetic pilot | success **120/120**, approval gate **120/120**, resume after fresh SQLite connection **10/10**, unsafe SQL probes blocked **8/8** |
| Tests / CI | **20 tests** + Ruff + offline eval + synthetic pilot + Docker build |

**Important boundary:** the 30-task real-LLM run is not complete yet — the real-LLM result covers the original 10 tasks. Both the 30-task set and 120-task pilot are self-authored; CI runs offline scripted evaluation, not the real-LLM run.

---

## How it works

- **Human-in-the-loop:** `send_email` is a write tool; the graph routes to an approval node, `interrupt()` pauses, and `Command(resume="approve" | "reject")` continues. Rejection becomes a tool result; state persists in SQLite per `thread_id`.
- **Guardrails:** hard cap `MAX_STEPS` (default 8); `sql_query` accepts a single `SELECT` / `WITH` only and opens SQLite read-only; tool calls retry once; full `tool_trace`.
- **Tools:** `search_docs` (keyword + bigram over 3 policy docs), `sql_query` (5 customers / 12 orders), `send_email` (SMTP when configured, otherwise local `data/outbox.jsonl`, always approval-gated).

---

## Quick start

```bash
git clone https://github.com/1ouxilisi/taskpilot-langgraph-agent.git && cd taskpilot-langgraph-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/seed_db.py                  # create data/sample.db

AGENT_FAKE=1 python -m app.cli "给张伟发一封邮件催他处理待付款订单"   # offline, no API key
cp .env.example .env   # real LLM: fill OPENAI_API_KEY / OPENAI_BASE_URL / LLM_MODEL
python -m app.cli "统计一下订单数量"

pip install -r requirements-dev.txt
pytest -q && python scripts/evaluate.py --offline

AGENT_FAKE=1 API_TOKEN=dev-token uvicorn app.api:app --reload   # /docs
AGENT_FAKE=1 streamlit run app/ui.py                           # Approve / Reject UI
```

`/run`, `/resume`, `/threads/{id}` require `X-API-Token`; `/run` returns a per-thread `resume_token` required by `/resume` and `/threads/{id}`. Request limits: task ≤2,000 chars, body ≤128 KB, 60 req/min per IP. Docker: copy `.env.example` to `.env`, fill secrets, `docker compose up --build`.

---

## Scope & links

- **Stack:** Python 3.12, LangGraph, SQLite checkpointer, FastAPI, Streamlit, native tool calling.
- **Not included yet:** cross-thread semantic memory, per-call approval / argument editing, delivery receipts, multi-worker shared lock/store.
- **Design notes and full limitations:** [`CASE_STUDY.md`](CASE_STUDY.md) and [`results/`](results/).

MIT © 2026 Hongxin Zhang.
