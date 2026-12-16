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
    monkeypatch.delenv("SMTP_HOST", raising=False)
    res = tools.send_email("a@example.com", "hi", "body")
    assert res["status"] == "sent"
    assert res["transport"] == "outbox"
    assert outbox.exists() and "a@example.com" in outbox.read_text(encoding="utf-8")


class FakeSMTP:
    instances: list[FakeSMTP] = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.started_tls = False
        self.logged_in = None
        self.sent = []
        self.quit_called = False
        FakeSMTP.instances.append(self)

    def starttls(self):
        self.started_tls = True

    def login(self, user, password):
        self.logged_in = (user, password)

    def send_message(self, msg):
        self.sent.append(msg)

    def quit(self):
        self.quit_called = True


def test_send_email_uses_smtp_when_configured(monkeypatch, tmp_path):
    outbox = tmp_path / "outbox.jsonl"
    monkeypatch.setattr(tools, "OUTBOX_PATH", outbox)
    monkeypatch.setattr(tools.smtplib, "SMTP", FakeSMTP)
    FakeSMTP.instances.clear()
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("SMTP_FROM", "bot@example.com")
    monkeypatch.setenv("SMTP_USE_TLS", "1")

    res = tools.send_email("lead@example.com", "Proposal", "Hello")

    assert res == {
        "status": "sent",
        "transport": "smtp",
        "to": "lead@example.com",
        "subject": "Proposal",
    }
    client = FakeSMTP.instances[0]
    assert client.host == "smtp.example.com" and client.port == 587
    assert client.started_tls and client.logged_in == ("bot@example.com", "secret")
    assert client.sent[0]["To"] == "lead@example.com"
    assert client.sent[0]["Subject"] == "Proposal"
    assert '"transport": "smtp"' in outbox.read_text(encoding="utf-8")


def test_send_email_reports_smtp_failure(monkeypatch, tmp_path):
    outbox = tmp_path / "outbox.jsonl"
    monkeypatch.setattr(tools, "OUTBOX_PATH", outbox)
    monkeypatch.setattr(tools.time, "sleep", lambda _: None)

    class BrokenSMTP(FakeSMTP):
        def send_message(self, msg):
            raise OSError("connection refused")

    monkeypatch.setattr(tools.smtplib, "SMTP", BrokenSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "bot@example.com")

    res = tools.execute_tool("send_email", {"to": "a@example.com", "subject": "s", "body": "b"})

    assert "SMTP delivery failed" in res["error"]
    assert '"status": "failed"' in outbox.read_text(encoding="utf-8")