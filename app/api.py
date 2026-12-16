from __future__ import annotations

import uuid

from fastapi import FastAPI
from langgraph.types import Command
from pydantic import BaseModel

from app.agent import build_graph, initial_state
from app.persistence import make_checkpointer

graph = build_graph(checkpointer=make_checkpointer())
app = FastAPI(title="TaskPilot Agent API", version="0.1.0")


class RunRequest(BaseModel):
    task: str
    thread_id: str | None = None


class ResumeRequest(BaseModel):
    thread_id: str
    decision: str = "approve"  # approve | reject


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


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/run")
def run(req: RunRequest) -> dict:
    thread_id = req.thread_id or str(uuid.uuid4())
    out = graph.invoke(initial_state(req.task), {"configurable": {"thread_id": thread_id}})
    res = _serialize(out)
    res["thread_id"] = thread_id
    return res


@app.post("/resume")
def resume(req: ResumeRequest) -> dict:
    out = graph.invoke(
        Command(resume=req.decision),
        {"configurable": {"thread_id": req.thread_id}},
    )
    res = _serialize(out)
    res["thread_id"] = req.thread_id
    return res