"""Interactive CLI: python -m app.cli "查一下逾期订单发邮件给 boss@example.com" """
from __future__ import annotations

import argparse
import sys
import uuid

from langgraph.types import Command

from app.agent import build_graph, initial_state
from app.persistence import make_checkpointer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("task", nargs="?", help="task text")
    parser.add_argument("--thread-id", help="reuse a thread id (default: random uuid)")
    args = parser.parse_args()

    graph = build_graph(checkpointer=make_checkpointer())
    task = args.task or input("Task > ").strip()
    config = {"configurable": {"thread_id": args.thread_id or str(uuid.uuid4())}}
    out = graph.invoke(initial_state(task), config)

    while isinstance(out, dict) and "__interrupt__" in out:
        intr = out["__interrupt__"][0]
        payload = getattr(intr, "value", intr)
        print("\n[APPROVAL REQUIRED]", payload)
        ans = input("Approve? [y/N] ").strip().lower()
        out = graph.invoke(Command(resume="approve" if ans.startswith("y") else "reject"), config)

    print("\nFINAL ANSWER:\n", out.get("final_answer"))
    print("tool_trace:", out.get("tool_trace"))
    print("steps:", out.get("steps"))


if __name__ == "__main__":
    sys.exit(main())