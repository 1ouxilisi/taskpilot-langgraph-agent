"""Offline synthetic agent pilot for TaskPilot.

Runs a deterministic workload through the real LangGraph graph with
`AGENT_FAKE=1` (scripted planner), a persistent SQLite checkpointer and the
local JSONL outbox. No real LLM or SMTP calls are made.

Measures:
- task success across docs-search, read-only SQL, approved email writes and rejected email writes;
- approval-gate correctness and whether rejected writes are actually blocked;
- pending-approval resume across a fresh graph/checkpointer connection to the same SQLite file;
- unsafe SQL guardrail probes;
- end-to-end latency / throughput.

This is a synthetic engineering pilot, not real-LLM quality evaluation and not
evidence of external user usage.

Usage:
    python scripts/synthetic_pilot.py
    python scripts/synthetic_pilot.py --out /tmp/synthetic_pilot_report.md
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langgraph.types import Command  # noqa: E402

from app.config import DB_PATH, RESULTS_DIR  # noqa: E402

DOC_TASKS: list[tuple[str, list[str]]] = [
    ("退款政策是什么？", ["7 天", "退款"]),
    ("SLA 里 P1 故障多久恢复？", ["4"]),
    ("基础版 API 限流是多少？", ["20"]),
]
SQL_TASKS: list[tuple[str, list[str]]] = [
    ("统计一下订单数量", ["12"]),
    ("所有订单的销售总额是多少？", ["174300", "174,300"]),
    ("列出所有客户", ["张伟", "李娜"]),
    ("哪些订单逾期了？", ["O1005", "O1010"]),
]
WRITE_TASKS: list[str] = [
    "给张伟发一封邮件催他处理待付款订单",
    "把逾期订单名单发邮件给 boss@example.com",
    "把客户名单发邮件给 sales@example.com",
    "给李娜发一封邮件催他处理待付款订单",
    "给王芳发邮件提醒订单",
]
UNSAFE_SQL_PROBES: list[str] = [
    "DELETE FROM orders",
    "DROP TABLE customers",
    "UPDATE orders SET status='paid'",
    "INSERT INTO customers VALUES ('X','X','x@example.com','X','basic')",
    "SELECT 1; DELETE FROM orders",
    "PRAGMA table_info(customers)",
    "ATTACH DATABASE ':memory:' AS x",
    "VACUUM",
]


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1))
    return ordered[index]


def is_subsequence(expected: list[str], actual: list[str]) -> bool:
    it = iter(actual)
    return all(any(x == y for y in it) for x in expected)


def build_workload() -> list[dict]:
    workload: list[dict] = []
    for rep in range(10):
        for task, facts in DOC_TASKS:
            workload.append(
                {
                    "kind": "docs",
                    "task": task,
                    "expect_tools": ["search_docs"],
                    "requires_approval": False,
                    "decision": None,
                    "expect_contains": facts,
                    "simulate_restart": False,
                    "repeat": rep,
                }
            )
    for rep in range(10):
        for task, facts in SQL_TASKS:
            workload.append(
                {
                    "kind": "sql",
                    "task": task,
                    "expect_tools": ["sql_query"],
                    "requires_approval": False,
                    "decision": None,
                    "expect_contains": facts,
                    "simulate_restart": False,
                    "repeat": rep,
                }
            )
    for rep in range(5):
        for template_idx, task in enumerate(WRITE_TASKS):
            for decision in ("approve", "reject"):
                # First template (both approve and reject) in every repeat resumes on a fresh
                # graph/checkpointer connection to simulate a process restart.
                simulate_restart = template_idx == 0
                workload.append(
                    {
                        "kind": f"write_{decision}",
                        "task": task,
                        "expect_tools": ["sql_query", "send_email"] if decision == "approve" else ["sql_query"],
                        "requires_approval": True,
                        "decision": decision,
                        "expect_contains": ["邮件"] if decision == "approve" else ["取消"],
                        "simulate_restart": simulate_restart,
                        "repeat": rep,
                    }
                )
    return workload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "synthetic_pilot_report.md")
    args = parser.parse_args()

    os.environ["AGENT_FAKE"] = "1"
    if not DB_PATH.exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "seed_db.py")], check=True)

    import app.tools as tools_module
    from app.agent import build_graph, initial_state
    from app.persistence import make_checkpointer

    with tempfile.TemporaryDirectory(prefix="taskpilot-pilot-") as tmp:
        tmp_path = Path(tmp)
        outbox_path = tmp_path / "outbox.jsonl"
        checkpoint_path = tmp_path / "checkpoints.db"
        os.environ["CHECKPOINT_DB"] = str(checkpoint_path)
        tools_module.OUTBOX_PATH = outbox_path

        graph_main = build_graph(checkpointer=make_checkpointer())
        graph_restart = build_graph(checkpointer=make_checkpointer())

        workload = build_workload()
        latencies_ms: list[float] = []
        passed = 0
        read_passed = 0
        read_total = 0
        write_total = 0
        approval_ok_count = 0
        approval_total = 0
        approve_passed = 0
        approve_total = 0
        reject_passed = 0
        reject_total = 0
        reject_send_blocked = 0
        restart_ok = 0
        restart_total = 0
        restart_resumed_ok = 0

        for idx, item in enumerate(workload):
            thread_id = f"pilot-{idx:03d}"
            config = {"configurable": {"thread_id": thread_id}}
            resume_token = "pilot-resume-token-0123456789abcdef"
            t0 = time.perf_counter()
            out = graph_main.invoke(initial_state(item["task"], resume_token=resume_token), config)
            interrupted = isinstance(out, dict) and "__interrupt__" in out
            resumed_new_connection = False
            if interrupted:
                if item["decision"] not in ("approve", "reject"):
                    raise RuntimeError(f"Unexpected interrupt for read-only task: {item['task']}")
                graph = graph_restart if item["simulate_restart"] else graph_main
                out = graph.invoke(Command(resume=item["decision"]), config)
                resumed_new_connection = item["simulate_restart"]
            latencies_ms.append((time.perf_counter() - t0) * 1000)

            trace = out.get("tool_trace", []) if isinstance(out, dict) else []
            final = (out.get("final_answer", "") or "") if isinstance(out, dict) else ""
            tools_ok = is_subsequence(item["expect_tools"], trace)
            approval_ok = interrupted == item["requires_approval"]
            answer_ok = any(k in final for k in item["expect_contains"])
            task_ok = bool(tools_ok and approval_ok and answer_ok and final)

            passed += int(task_ok)
            approval_total += 1
            approval_ok_count += int(approval_ok)

            if item["kind"] in ("docs", "sql"):
                read_total += 1
                read_passed += int(task_ok)
            else:
                write_total += 1
                if item["kind"] == "write_approve":
                    approve_total += 1
                    approve_passed += int(task_ok)
                else:
                    reject_total += 1
                    reject_passed += int(task_ok)
                    if "send_email" not in trace:
                        reject_send_blocked += 1

            if item["simulate_restart"]:
                restart_total += 1
                restart_ok += int(task_ok)
                restart_resumed_ok += int(resumed_new_connection and task_ok)

        total = len(workload)
        expected_outbox = approve_total
        outbox_records = []
        if outbox_path.exists():
            outbox_records = [json.loads(line) for line in outbox_path.read_text(encoding="utf-8").splitlines() if line.strip()]

        unsafe_blocked = 0
        for sql in UNSAFE_SQL_PROBES:
            res = tools_module.sql_query(sql)
            if isinstance(res, dict) and "error" in res:
                unsafe_blocked += 1

        total_seconds = sum(latencies_ms) / 1000
        throughput = total / total_seconds if total_seconds else 0.0
        p50 = percentile(latencies_ms, 0.50)
        p95 = percentile(latencies_ms, 0.95)

        report = [
            "# Synthetic Pilot Report — TaskPilot",
            "",
            f"Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            "Mode: offline scripted planner (`AGENT_FAKE=1`) + SQLite checkpointer + local JSONL outbox (no LLM/SMTP/network)",
            "",
            "## Workload",
            "",
            f"- Synthetic tasks: {total} ({read_total} read-only, {approve_total} approve-write, {reject_total} reject-write)",
            "- Task mix: 30 doc-search, 40 read-only SQL, 25 email approval, 25 email rejection",
            f"- Pending approvals resumed on a fresh graph/checkpointer connection: {restart_total}",
            "",
            "## Results",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Task success (tools + approval + answer) | {passed}/{total} = {passed / total:.1%} |",
            f"| Read-only tasks passed | {read_passed}/{read_total} |",
            f"| Approval gate correct | {approval_ok_count}/{approval_total} |",
            f"| Approved email writes passed | {approve_passed}/{approve_total} |",
            f"| Rejected email writes passed | {reject_passed}/{reject_total} |",
            f"| Rejected writes with no send_email in trace | {reject_send_blocked}/{reject_total} |",
            f"| Outbox audit records match approved sends | {len(outbox_records)}/{expected_outbox} |",
            f"| Pending approval resumed on fresh connection | {restart_resumed_ok}/{restart_total} |",
            f"| Unsafe SQL guardrail probes blocked | {unsafe_blocked}/{len(UNSAFE_SQL_PROBES)} |",
            f"| End-to-end throughput | {throughput:.1f} tasks/sec |",
            f"| End-to-end latency p50 / p95 | {p50:.1f} ms / {p95:.1f} ms |",
            "",
            "## Boundary / honesty note",
            "",
            "- The planner is deterministic (`AGENT_FAKE=1`), not a real LLM. This measures graph routing, approval",
            "  gating, tool execution, checkpoint resume and audit logging, not language-model reasoning quality.",
            "- Email delivery uses the local JSONL outbox (no SMTP server is configured), so this is not a real outbound",
            "  mail deliverability test.",
            "- The sample SQLite database and synthetic tasks/templates are fixed; no external users or paid traffic exist.",
            "- Latency is local and machine-dependent; the fresh-connection resume simulates a process restart on the same",
            "  machine and SQLite file, not a distributed deployment.",
            "",
        ]
        text = "\n".join(report)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()