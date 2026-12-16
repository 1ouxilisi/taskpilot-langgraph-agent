"""Offline evaluation of the 10-task set (no API key needed).

Usage:
    python scripts/evaluate.py --offline
    python scripts/evaluate.py            # real LLM (needs OPENAI_API_KEY)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import EVAL_TASKS, RESULTS_DIR  # noqa: E402


def is_subsequence(expected: list[str], actual: list[str]) -> bool:
    it = iter(actual)
    return all(any(x == y for y in it) for x in expected)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="use scripted planner (AGENT_FAKE=1)")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "eval_results.md")
    args = parser.parse_args()
    if args.offline:
        os.environ["AGENT_FAKE"] = "1"

    from langgraph.checkpoint.memory import MemorySaver

    from app.agent import build_graph, run_task

    tasks = [json.loads(line) for line in EVAL_TASKS.read_text(encoding="utf-8").splitlines() if line.strip()]
    graph = build_graph(checkpointer=MemorySaver())

    rows = []
    passed_all = 0
    approval_ok_count = 0
    answer_ok_count = 0
    for t in tasks:
        out = run_task(graph, t["task"], auto_approve=True, thread_id=f"eval-{t['id']}")
        trace = out.get("tool_trace", [])
        tools_ok = is_subsequence(t["expect_tools"], trace)
        approval_ok = (out.get("_interrupts", 0) > 0) == bool(t["requires_approval"])
        final = out.get("final_answer", "") or ""
        answer_ok = any(k in final for k in t.get("expect_contains", []))
        passed = tools_ok and approval_ok and answer_ok
        passed_all += int(passed)
        approval_ok_count += int(approval_ok)
        answer_ok_count += int(answer_ok)
        rows.append((t["id"], t["task"], "→".join(trace) or "-", "Y" if approval_ok else "N",
                     "Y" if tools_ok else "N", "Y" if answer_ok else "N", "PASS" if passed else "FAIL"))

    total = len(tasks)
    lines = [
        "# Evaluation Results — LangGraph Multi-Tool Agent",
        "",
        f"- Mode: {'offline scripted planner' if args.offline else 'real LLM'}",
        f"- Tasks: {total}",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Task success (tools + approval + answer) | {passed_all}/{total} = {passed_all / total:.0%} |",
        f"| Approval gate correct | {approval_ok_count}/{total} |",
        f"| Answer contains expected facts | {answer_ok_count}/{total} |",
        "",
        "| # | Task | Tool trace | Approval | Tools | Answer | Result |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append("| " + " | ".join(str(x).replace("|", "/") for x in r) + " |")
    text = "\n".join(lines) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()