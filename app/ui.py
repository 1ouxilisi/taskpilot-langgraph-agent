from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Streamlit Community Cloud exposes secrets via st.secrets, not env vars.
try:
    for _k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "LLM_MODEL", "AGENT_FAKE", "MAX_STEPS"):
        if _k in st.secrets and not os.getenv(_k):
            os.environ[_k] = str(st.secrets[_k])
except Exception:
    pass

from langgraph.types import Command  # noqa: E402

from app.agent import build_graph, initial_state  # noqa: E402
from app.persistence import make_checkpointer  # noqa: E402

st.set_page_config(page_title="TaskPilot — LangGraph Agent", page_icon="🤖", layout="wide")
st.title("🤖 TaskPilot — multi-tool agent with human approval")


@st.cache_resource
def get_graph():
    return build_graph(checkpointer=make_checkpointer())


graph = get_graph()

with st.sidebar:
    st.markdown("**Planner**")
    if os.getenv("AGENT_FAKE") == "1":
        st.success("Offline scripted planner (AGENT_FAKE=1)")
    else:
        st.info("Real LLM from `.env`")
    st.caption("Offline demo: `AGENT_FAKE=1 streamlit run app/ui.py`")
    st.markdown("**Example tasks**")
    st.code("统计一下订单数量")
    st.code("退款政策是什么？")
    st.code("把逾期订单名单发邮件给 boss@example.com")


def _summarize(out: dict) -> dict:
    approval = None
    if out and "__interrupt__" in out:
        intr = out["__interrupt__"][0]
        approval = getattr(intr, "value", intr)
    return {
        "final_answer": out.get("final_answer") if out else None,
        "tool_trace": out.get("tool_trace", []) if out else [],
        "steps": out.get("steps") if out else None,
        "approval": approval,
        "status": "awaiting_approval" if approval is not None else "completed",
    }


def _invoke(fn, *args) -> None:
    try:
        out = fn(*args)
    except Exception as exc:  # e.g. missing OPENAI_API_KEY
        st.error(f"Run failed: {exc}")
        return
    st.session_state.result = _summarize(out)


task = st.text_input(
    "Task",
    key="task_input",
    placeholder="e.g. 把逾期订单名单发邮件给 boss@example.com",
)

if st.button("Run", key="run_btn", type="primary", disabled=not task.strip()):
    thread_id = str(uuid.uuid4())
    st.session_state.thread_id = thread_id
    _invoke(graph.invoke, initial_state(task.strip()), {"configurable": {"thread_id": thread_id}})

res = st.session_state.get("result")
if res:
    st.divider()
    if res["status"] == "awaiting_approval":
        st.warning("APPROVAL REQUIRED — the agent wants to run a write action")
        st.json(res["approval"])
        c1, c2 = st.columns(2)
        if c1.button("Approve ✅", key="approve_btn", type="primary"):
            _invoke(
                graph.invoke,
                Command(resume="approve"),
                {"configurable": {"thread_id": st.session_state.thread_id}},
            )
            st.rerun()
        if c2.button("Reject ❌", key="reject_btn"):
            _invoke(
                graph.invoke,
                Command(resume="reject"),
                {"configurable": {"thread_id": st.session_state.thread_id}},
            )
            st.rerun()
    else:
        if res["final_answer"]:
            st.subheader("Final answer")
            st.write(res["final_answer"])

    st.caption(f"tool_trace: {res['tool_trace']}  ·  steps: {res['steps']}")