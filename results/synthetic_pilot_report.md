# Synthetic Pilot Report — TaskPilot

Generated: 2026-12-17 00:40 UTC
Mode: offline scripted planner (`AGENT_FAKE=1`) + SQLite checkpointer + local JSONL outbox (no LLM/SMTP/network)

## Workload

- Synthetic tasks: 120 (70 read-only, 25 approve-write, 25 reject-write)
- Task mix: 30 doc-search, 40 read-only SQL, 25 email approval, 25 email rejection
- Pending approvals resumed on a fresh graph/checkpointer connection: 10

## Results

| Metric | Value |
| --- | --- |
| Task success (tools + approval + answer) | 120/120 = 100.0% |
| Read-only tasks passed | 70/70 |
| Approval gate correct | 120/120 |
| Approved email writes passed | 25/25 |
| Rejected email writes passed | 25/25 |
| Rejected writes with no send_email in trace | 25/25 |
| Outbox audit records match approved sends | 25/25 |
| Pending approval resumed on fresh connection | 10/10 |
| Unsafe SQL guardrail probes blocked | 8/8 |
| End-to-end throughput | 43.8 tasks/sec |
| End-to-end latency p50 / p95 | 19.3 ms / 31.8 ms |

## Boundary / honesty note

- The planner is deterministic (`AGENT_FAKE=1`), not a real LLM. This measures graph routing, approval
  gating, tool execution, checkpoint resume and audit logging, not language-model reasoning quality.
- Email delivery uses the local JSONL outbox (no SMTP server is configured), so this is not a real outbound
  mail deliverability test.
- The sample SQLite database and synthetic tasks/templates are fixed; no external users or paid traffic exist.
- Latency is local and machine-dependent; the fresh-connection resume simulates a process restart on the same
  machine and SQLite file, not a distributed deployment.
