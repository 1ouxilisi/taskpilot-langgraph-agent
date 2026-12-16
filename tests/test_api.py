from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.persistence import make_checkpointer  # noqa: E402
from app.security import RateLimiter  # noqa: E402


def _make(monkeypatch, tmp_path, *, token: str | None = "test-token", rate: int = 100):
    monkeypatch.setenv("AGENT_FAKE", "1")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", str(rate))
    if token is None:
        monkeypatch.delenv("API_TOKEN", raising=False)
    else:
        monkeypatch.setenv("API_TOKEN", token)
    monkeypatch.setenv("CHECKPOINT_DB", str(tmp_path / "checkpoints.db"))
    from app.api import create_app

    saver = make_checkpointer()
    app = create_app(checkpointer=saver)
    return TestClient(app), saver


def _close(saver) -> None:
    conn = getattr(saver, "conn", None)
    if conn is not None:
        conn.close()


def test_health_is_open_and_run_requires_configured_token(monkeypatch, tmp_path):
    client, saver = _make(monkeypatch, tmp_path, token=None)
    try:
        assert client.get("/health").json() == {"ok": True}
        assert client.post("/run", json={"task": "统计一下订单数量"}).status_code == 503
    finally:
        _close(saver)


def test_run_rejects_bad_token_and_invalid_input(monkeypatch, tmp_path):
    client, saver = _make(monkeypatch, tmp_path)
    try:
        assert client.post("/run", json={"task": "统计一下订单数量"}).status_code == 401
        headers = {"X-API-Token": "wrong"}
        assert client.post("/run", json={"task": "统计一下订单数量"}, headers=headers).status_code == 401
        auth = {"X-API-Token": "test-token"}
        assert client.post("/run", json={"task": "   "}, headers=auth).status_code == 422
        assert client.post("/run", json={"task": "x" * 2001}, headers=auth).status_code == 422
    finally:
        _close(saver)


def test_approval_flow_requires_resume_token_and_is_single_use(monkeypatch, tmp_path):
    client, saver = _make(monkeypatch, tmp_path)
    auth = {"X-API-Token": "test-token"}
    try:
        r = client.post("/run", json={"task": "把逾期订单名单发邮件给 boss@example.com"}, headers=auth)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "awaiting_approval"
        thread_id = data["thread_id"]
        token = data["resume_token"]
        assert len(token) >= 16
        assert data["approval"]["tool_calls"][0]["name"] == "send_email"

        # Status requires the per-thread resume token as well as the API token.
        assert client.get(f"/threads/{thread_id}", headers=auth).status_code == 403
        assert client.get(f"/threads/{thread_id}", headers={**auth, "X-Resume-Token": "x" * 24}).status_code == 403
        r = client.get(f"/threads/{thread_id}", headers={**auth, "X-Resume-Token": token})
        assert r.status_code == 200
        assert r.json()["status"] == "awaiting_approval"

        # Wrong token or invalid decision cannot approve.
        bad = {"thread_id": thread_id, "decision": "approve", "resume_token": "y" * 24}
        assert client.post("/resume", json=bad, headers=auth).status_code == 403
        bad_decision = {"thread_id": thread_id, "decision": "maybe", "resume_token": token}
        assert client.post("/resume", json=bad_decision, headers=auth).status_code == 422

        good = {"thread_id": thread_id, "decision": "approve", "resume_token": token}
        r = client.post("/resume", json=good, headers=auth)
        assert r.status_code == 200
        assert r.json()["status"] == "completed"
        assert "send_email" in r.json()["tool_trace"]
        assert r.json()["final_answer"]

        # A completed thread cannot be resumed again.
        assert client.post("/resume", json=good, headers=auth).status_code == 409
        r = client.get(f"/threads/{thread_id}", headers={**auth, "X-Resume-Token": token})
        assert r.json()["status"] == "completed"
    finally:
        _close(saver)


def test_resume_token_cannot_access_another_thread(monkeypatch, tmp_path):
    client, saver = _make(monkeypatch, tmp_path)
    auth = {"X-API-Token": "test-token"}
    try:
        first = client.post("/run", json={"task": "把逾期订单名单发邮件给 boss@example.com"}, headers=auth).json()
        second = client.post("/run", json={"task": "把逾期订单名单发邮件给 boss@example.com"}, headers=auth).json()
        assert first["thread_id"] != second["thread_id"]
        assert first["resume_token"] != second["resume_token"]

        r = client.get(
            f"/threads/{first['thread_id']}",
            headers={**auth, "X-Resume-Token": second["resume_token"]},
        )
        assert r.status_code == 403
        payload = {
            "thread_id": first["thread_id"],
            "decision": "approve",
            "resume_token": second["resume_token"],
        }
        assert client.post("/resume", json=payload, headers=auth).status_code == 403
    finally:
        _close(saver)


def test_read_only_task_completes_without_approval(monkeypatch, tmp_path):
    client, saver = _make(monkeypatch, tmp_path)
    auth = {"X-API-Token": "test-token"}
    try:
        r = client.post("/run", json={"task": "统计一下订单数量"}, headers=auth)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "completed"
        assert "sql_query" in data["tool_trace"]
        r = client.get(
            f"/threads/{data['thread_id']}",
            headers={**auth, "X-Resume-Token": data["resume_token"]},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "completed"
    finally:
        _close(saver)


def test_rate_limit(monkeypatch, tmp_path):
    client, saver = _make(monkeypatch, tmp_path, rate=2)
    auth = {"X-API-Token": "test-token"}
    try:
        assert client.post("/run", json={"task": "统计一下订单数量"}, headers=auth).status_code == 200
        assert client.post("/run", json={"task": "统计一下订单数量"}, headers=auth).status_code == 200
        r = client.post("/run", json={"task": "统计一下订单数量"}, headers=auth)
        assert r.status_code == 429
        assert r.headers.get("Retry-After")
    finally:
        _close(saver)


def test_rate_limiter_reset_is_available():
    limiter = RateLimiter()
    limiter.check("k")
    limiter.reset()