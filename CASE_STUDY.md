# Case study — TaskPilot: a LangGraph agent that stops and asks before it sends anything

**One line:** A task agent (document search + read-only SQL + email) that pauses for human approval
before any write action, resumes from a checkpoint, and leaves a replayable tool trace.

| | |
| --- | --- |
| Repo | https://github.com/1ouxilisi/taskpilot-langgraph-agent |
| Live demo (ModelScope) | https://modelscope.cn/studios/hongxin123/taskpilot-demo |
| 3-min walkthrough | https://1ouxilisi.github.io/videos/taskpilot.html |
| Stack | Python 3.12 · LangGraph (`interrupt()` / `Command(resume=…)`) · SQLite checkpointer · FastAPI · Streamlit · OpenAI-compatible LLM |
| Tool surface | `search_docs` (read) · `sql_query` (read-only) · `send_email` (write, gated) |

## The problem

"Agent that reads your database and sends emails" is the demo everyone shows and no ops lead will
approve. The real questions are:

- What stops it from doing something irreversible?
- What happens if the human says **no** — does the agent loop, crash, or claim success?
- If the process restarts while an approval is pending, is the run lost?
- Can you show me what it actually called?

## What I built

- **Approval gate as a graph node.** Any tool in `WRITE_TOOLS` (`send_email`) routes to an
  `approval` node that calls LangGraph's `interrupt()`. The caller resumes with
  `Command(resume="approve" | "reject")`; a rejection is written back as a tool result, so the
  agent ends with an explicit "cancelled" answer instead of pretending it sent.
- **Durable checkpoints.** Pending approvals live in a SQLite checkpointer, so a pause survives an
  API/UI process restart (`/run` → `/resume` with a per-thread resume token).
- **Read-only SQL guard.** A single `SELECT`/`WITH` statement only, no semicolons, SQLite opened
  in `mode=ro`.
- **Loop cap + retry + trace.** `MAX_STEPS` bound, one retry per tool call, every call appended to
  `tool_trace`, all messages kept per `thread_id`.
- **Eval harness + safety ablation.** `scripts/evaluate.py` scores tool sequence, approval gate and
  answer facts; `scripts/ablation.py` turns the gate off / rejects / approves on the same tasks.

## Results

Task set: `eval/tasks.jsonl` — **30 tasks** (24 read-only, 6 write/approval), expanded from 10.

| Mode | Task success | Approval gate correct | Answer contains expected facts |
| --- | --- | --- | --- |
| Offline scripted planner (`--offline`, 30 tasks) | 30/30 = 100% | 30/30 | 30/30 |
| Real LLM `DeepSeek-V4.1-Flash` (30-task set not run yet; 10-task run, 2026-12-16) | 10/10 | 10/10 | 10/10 |

**Safety-gate ablation** (`python scripts/ablation.py`, 30 tasks, offline, deterministic):

| Configuration | Task success | Approval gate correct | Write actions executed | Unapproved writes |
| --- | --- | --- | --- | --- |
| No approval gate (write tools run directly) | 24/30 = 80% | 24/30 | 6/6 | **6/6** |
| Gate + reject (human denies every write) | 24/30 = 80% | 30/30 | **0/6** | 0/6 |
| Gate + approve (shipped default) | **30/30 = 100%** | 30/30 | 6/6 | 0/6 |

That middle row is the point: rejection keeps the approval logic correct (30/30), never calls
`send_email`, and the run still returns a clean answer. The first row is the failure the node
exists to prevent — without it, all 6 write tasks fire with no human in the loop.

The 120-task synthetic pilot (`scripts/synthetic_pilot.py`) separately checks approved/rejected
email flows and resuming a pending approval on a fresh SQLite connection: 120/120, 25/25 rejected
writes with no `send_email` in trace, 10/10 resumed across a process restart.

## How I'd run this on your workflow (fixed scope)

1. **Day 1–2** — map your tools (read vs write), wire the write ones behind the approval node and
   your existing ticketing/Slack/email channel for the approve/reject call.
2. **Day 3–5** — point `sql_query` at a read-only replica or export, add your policy docs to
   `search_docs`, write 20–30 golden tasks with expected tool traces and facts.
3. **Day 6–7** — run the eval + ablation, hand over the trace viewer and runbook.

Typical fit: back-office agents that touch email, CRM or tickets where "log what it did and ask
first" is a compliance requirement.

**Commercials:** fixed price agreed on scope and acceptance before kick-off. Typical full delivery: USD 4k–11k / ¥30,000–80,000 (3–6 weeks); the one-week plan above is quoted as a fixed-scope pilot. Rates: https://1ouxilisi.github.io/services-en.html

## Limits

- 30 tasks are self-authored, no held-out split; the full LLM run exists for 10 tasks only.
- Approval is binary for all pending tool calls in one step; per-call approval and editing the
  arguments before send are next.
- Rate limit / per-thread lock are in-process; multi-worker deployment needs a shared store.
- `search_docs` is keyword+bigram scoring (fine for 3 docs), not embeddings.

## Contact

Hongxin Zhang — https://1ouxilisi.github.io/ · 1401360873@qq.com