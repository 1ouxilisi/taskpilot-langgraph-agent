from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import tools  # noqa: E402


def test_search_docs_finds_sla():
    res = tools.search_docs("SLA P1 恢复")
    assert res["hits"] >= 1
    assert any(r["source"] == "sla" for r in res["results"])


def test_sql_query_counts_orders():
    res = tools.sql_query("SELECT COUNT(*) AS order_count FROM orders")
    assert "error" not in res
    assert res["rows"][0]["order_count"] == 12


def test_sql_query_blocks_write():
    res = tools.sql_query("DELETE FROM orders")
    assert "error" in res


def test_sql_query_blocks_multiple_statements():
    res = tools.sql_query("SELECT 1; DROP TABLE orders")
    assert "error" in res


def test_execute_tool_unknown():
    res = tools.execute_tool("no_such_tool", {})
    assert "error" in res


def test_send_email_writes_outbox(monkeypatch, tmp_path):
    outbox = tmp_path / "outbox.jsonl"
    monkeypatch.setattr(tools, "OUTBOX_PATH", outbox)
    res = tools.send_email("a@example.com", "hi", "body")
    assert res["status"] == "sent"
    assert outbox.exists() and "a@example.com" in outbox.read_text(encoding="utf-8")