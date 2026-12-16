from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langgraph.types import Command  # noqa: E402

from app.agent import build_graph, initial_state  # noqa: E402
from app.persistence import make_checkpointer  # noqa: E402


def test_pending_approval_survives_new_graph(monkeypatch, tmp_path):
    """A paused approval interrupt is stored in SQLite and resumed by a fresh graph/connection."""
    monkeypatch.setenv("AGENT_FAKE", "1")
    monkeypatch.setenv("CHECKPOINT_DB", str(tmp_path / "checkpoints.db"))
    task = "把逾期订单名单发邮件给 boss@example.com"
    thread_id = "persist-1"
    config = {"configurable": {"thread_id": thread_id}}

    saver1 = make_checkpointer()
    graph1 = build_graph(checkpointer=saver1)
    out = graph1.invoke(initial_state(task), config)
    assert "__interrupt__" in out

    # Simulate a process restart: close the first connection, open a new saver/graph.
    saver1.conn.close()
    saver2 = make_checkpointer()
    graph2 = build_graph(checkpointer=saver2)
    out = graph2.invoke(Command(resume="approve"), config)
    assert out.get("final_answer")
    assert "send_email" in out.get("tool_trace", [])
    saver2.conn.close()