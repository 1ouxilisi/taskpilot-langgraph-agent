from __future__ import annotations

from typing import TypedDict


class AgentState(TypedDict, total=False):
    task: str
    messages: list[dict]
    final_answer: str
    tool_trace: list[str]
    steps: int
    approved: bool
    resume_token: str