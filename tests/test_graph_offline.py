from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["AGENT_FAKE"] = "1"

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from app.agent import build_graph, run_task  # noqa: E402


def test_simple_task_no_approval():
    graph = build_graph(checkpointer=MemorySaver())
    out = run_task(graph, "退款政策是什么？", auto_approve=True, thread_id="t1")
    assert out["_interrupts"] == 0
    assert "退款" in out["final_answer"]
    assert "search_docs" in out["tool_trace"]


def test_sql_task():
    graph = build_graph(checkpointer=MemorySaver())
    out = run_task(graph, "统计一下订单数量", auto_approve=True, thread_id="t2")
    assert "12" in out["final_answer"]


def test_write_tool_requires_approval_and_resumes():
    graph = build_graph(checkpointer=MemorySaver())
    out = run_task(graph, "给张伟发一封邮件催他处理待付款订单", auto_approve=True, thread_id="t3")
    assert out["_interrupts"] == 1
    assert "send_email" in out["tool_trace"]


def test_write_tool_rejection():
    graph = build_graph(checkpointer=MemorySaver())
    out = run_task(graph, "给张伟发一封邮件催他处理待付款订单", auto_approve=False, thread_id="t4")
    assert out["_interrupts"] == 1
    assert "send_email" not in out["tool_trace"]
    assert "取消" in out["final_answer"]