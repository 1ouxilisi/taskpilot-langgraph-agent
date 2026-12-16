from __future__ import annotations

import hmac
import logging
import os
import secrets
import threading
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator

from app.agent import build_graph, initial_state
from app.config import MAX_TASK_CHARS
from app.persistence import make_checkpointer
from app.security import RateLimiter, add_body_size_limit, client_key

logger = logging.getLogger(__name__)


class RunRequest(BaseModel):
    task: str = Field(min_length=1, max_length=MAX_TASK_CHARS)

    @field_validator("task")
    @classmethod
    def task_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("task must not be blank")
        return value


class ResumeRequest(BaseModel):
    thread_id: str = Field(min_length=1, max_length=128)
    decision: Literal["approve", "reject"]
    resume_token: str = Field(min_length=16, max_length=128)


def require_api_token(x_api_token: str | None = Header(default=None, alias="X-API-Token")) -> None:
    expected = os.getenv("API_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="API_TOKEN is not configured")
    if not x_api_token or not hmac.compare_digest(x_api_token, expected):
        raise HTTPException(status_code=401, detail="invalid API token")


def _serialize(out: dict) -> dict:
    res = {
        "final_answer": out.get("final_answer"),
        "tool_trace": out.get("tool_trace", []),
        "steps": out.get("steps"),
    }
    if "__interrupt__" in out:
        intr = out["__interrupt__"][0]
        res["status"] = "awaiting_approval"
        res["approval"] = getattr(intr, "value", str(intr))
    else:
        res["status"] = "completed"
    return res


def _snapshot_state(graph, thread_id: str):
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    if not snapshot.values:
        raise HTTPException(status_code=404, detail="thread not found")
    return snapshot


def _check_resume_token(snapshot, provided: str | None) -> None:
    expected = snapshot.values.get("resume_token")
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="invalid resume token")


def _approval_from_snapshot(snapshot):
    interrupts = getattr(snapshot, "interrupts", ()) or ()
    if not interrupts:
        return None
    first = interrupts[0]
    return getattr(first, "value", str(first))


def create_app(checkpointer=None) -> FastAPI:
    graph = build_graph(checkpointer=checkpointer if checkpointer is not None else make_checkpointer())
    limiter = RateLimiter()
    lock_guard = threading.Lock()
    thread_locks: dict[str, threading.Lock] = {}

    def lock_for(thread_id: str) -> threading.Lock:
        with lock_guard:
            return thread_locks.setdefault(thread_id, threading.Lock())

    application = FastAPI(title="TaskPilot Agent API", version="0.2.0")
    add_body_size_limit(application)

    @application.get("/health")
    def health() -> dict:
        return {"ok": True}

    @application.post("/run", dependencies=[Depends(require_api_token)])
    def run(req: RunRequest, request: Request) -> dict:
        limiter.check(client_key(request))
        thread_id = str(uuid.uuid4())
        resume_token = secrets.token_urlsafe(24)
        try:
            out = graph.invoke(
                initial_state(req.task, resume_token=resume_token),
                {"configurable": {"thread_id": thread_id}},
            )
        except Exception as exc:  # noqa: BLE001 - never leak upstream details
            logger.exception("agent run failed")
            raise HTTPException(status_code=502, detail="agent run failed") from exc
        res = _serialize(out)
        res["thread_id"] = thread_id
        # Needed to inspect this thread or approve a pending write action.
        res["resume_token"] = resume_token
        return res

    @application.post("/resume", dependencies=[Depends(require_api_token)])
    def resume(req: ResumeRequest, request: Request) -> dict:
        limiter.check(client_key(request))
        config = {"configurable": {"thread_id": req.thread_id}}
        with lock_for(req.thread_id):
            snapshot = _snapshot_state(graph, req.thread_id)
            _check_resume_token(snapshot, req.resume_token)
            if not snapshot.next:
                raise HTTPException(status_code=409, detail="thread is not awaiting approval")
            try:
                out = graph.invoke(Command(resume=req.decision), config)
            except Exception as exc:  # noqa: BLE001
                logger.exception("agent resume failed")
                raise HTTPException(status_code=502, detail="agent resume failed") from exc
        res = _serialize(out)
        res["thread_id"] = req.thread_id
        res["resume_token"] = req.resume_token
        return res

    @application.get("/threads/{thread_id}", dependencies=[Depends(require_api_token)])
    def thread_status(
        thread_id: str,
        request: Request,
        x_resume_token: str | None = Header(default=None, alias="X-Resume-Token"),
    ) -> dict:
        limiter.check(client_key(request))
        snapshot = _snapshot_state(graph, thread_id)
        _check_resume_token(snapshot, x_resume_token)
        awaiting = bool(snapshot.next)
        return {
            "thread_id": thread_id,
            "status": "awaiting_approval" if awaiting else "completed",
            "approval": _approval_from_snapshot(snapshot) if awaiting else None,
            "final_answer": snapshot.values.get("final_answer"),
            "tool_trace": snapshot.values.get("tool_trace", []),
            "steps": snapshot.values.get("steps"),
        }

    application.state.graph = graph
    return application


app = create_app()