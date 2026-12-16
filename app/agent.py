from __future__ import annotations

import json
import os
import re
import uuid

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.config import LLM_MAX_RETRIES, LLM_MODEL, LLM_TIMEOUT_S, MAX_STEPS
from app.state import AgentState
from app.tools import TOOL_SCHEMAS, WRITE_TOOLS, execute_tool

SYSTEM_PROMPT = """你是一个任务型 AI Agent。你可以使用工具完成任务：
- search_docs：查内部制度文档（退款政策、SLA、产品手册）
- sql_query：只读 SQL 查询（customers、orders）
- send_email：发送邮件（写操作，执行前会暂停等待人工批准）

规则：
1. 先用工具获取事实，再给结论；不要编造数字；最终回答用中文，简洁说明结果与依据。
2. 当用户要求“发邮件 / 把名单或结果发给某人/某个邮箱”时，必须先把所需数据查齐（例如用 sql_query），然后调用 send_email 工具发送邮件。不要只在回答里写邮件草稿或建议，也不要用文字询问用户“是否确认发送/请提供内容”——人工审批由系统在调用 send_email 时自动处理（会暂停并等待批准）。
3. 调用 send_email 并拿到工具结果后，再用中文一句话确认邮件已发送，并说明依据。"""


# --------------------------------------------------------------------------
# LLM backends
# --------------------------------------------------------------------------
def _real_llm(messages: list[dict]) -> tuple[str, list[dict]]:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is not set. Copy .env.example to .env and fill it.")
    from openai import OpenAI

    client = OpenAI(
        api_key=os.getenv("OPENAI_API_KEY"),
        base_url=os.getenv("OPENAI_BASE_URL") or None,
        timeout=LLM_TIMEOUT_S,
        max_retries=LLM_MAX_RETRIES,
    )
    resp = client.chat.completions.create(
        model=LLM_MODEL,
        temperature=0,
        messages=messages,
        tools=TOOL_SCHEMAS,
    )
    m = resp.choices[0].message
    tcs = [
        {"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments}
        for tc in (m.tool_calls or [])
    ]
    return (m.content or "").strip(), tcs


def _fake_llm(messages: list[dict]) -> tuple[str, list[dict]]:
    """Deterministic scripted planner for offline tests/evaluation (AGENT_FAKE=1)."""
    task = messages[1]["content"] if len(messages) > 1 else ""
    called = [
        tc["function"]["name"]
        for m in messages
        if m.get("role") == "assistant"
        for tc in (m.get("tool_calls") or [])
    ]
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    last_tool = tool_msgs[-1]["content"] if tool_msgs else ""
    if "rejected" in last_tool:
        return "已取消该操作（用户拒绝执行）。", []

    def call(name: str, args: dict) -> tuple[str, list[dict]]:
        return "", [{"id": f"call_{name}_{len(called)}", "name": name, "arguments": json.dumps(args, ensure_ascii=False)}]

    # email workflows: query first (if customer mentioned), then send_email
    if "邮件" in task:
        if "sql_query" not in called and any(k in task for k in ("客户", "张伟", "李娜", "王芳", "陈杰", "刘洋", "名单")):
            if any(n in task for n in ("张伟", "李娜", "王芳", "陈杰", "刘洋")):
                name = next(n for n in ("张伟", "李娜", "王芳", "陈杰", "刘洋") if n in task)
                return call("sql_query", {"sql": f"SELECT name, email FROM customers WHERE name = '{name}'"})
            if "逾期" in task or "overdue" in task.lower():
                return call("sql_query", {"sql": "SELECT c.name, c.email, o.amount, o.status FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.status = 'overdue'"})
            return call("sql_query", {"sql": "SELECT name, email FROM customers ORDER BY id"})
        if "send_email" not in called:
            to = "boss@example.com" if "boss@example.com" in task else "customer@example.com"
            m = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", task)
            if m:
                to = m.group(0)
            return call("send_email", {"to": to, "subject": "任务通知", "body": f"自动任务：{task}"})
        return f"已发送邮件并完成：{last_tool[:200]}", []

    if any(k in task for k in ("退款", "SLA", "P1", "可用性", "限流", "产品", "支持时间")):
        query = " ".join(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]{2,}", task)) or task
        if "search_docs" not in called:
            return call("search_docs", {"query": query})
        return f"根据文档：{last_tool[:400]}", []

    if "sql_query" not in called:
        low = task.lower()
        if "逾期" in task or "overdue" in low:
            sql = "SELECT c.name, o.id, o.amount, o.status FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.status = 'overdue'"
        elif "数量" in task or "多少笔" in task or "统计" in task:
            sql = "SELECT COUNT(*) AS order_count FROM orders"
        elif "总额" in task or "销售额" in task or "合计" in task:
            sql = "SELECT SUM(amount) AS total_amount FROM orders"
        elif "客户" in task:
            sql = "SELECT id, name, city, tier FROM customers ORDER BY id"
        else:
            sql = "SELECT COUNT(*) AS order_count FROM orders"
        return call("sql_query", {"sql": sql})
    return f"查询结果：{last_tool[:400]}", []


def call_llm(messages: list[dict]) -> tuple[str, list[dict]]:
    if os.getenv("AGENT_FAKE") == "1":
        return _fake_llm(messages)
    return _real_llm(messages)


# --------------------------------------------------------------------------
# Graph nodes
# --------------------------------------------------------------------------
def agent_node(state: AgentState) -> dict:
    messages = state["messages"]
    steps = state.get("steps", 0) + 1
    if steps > MAX_STEPS:
        text = f"已达到最大步数（{MAX_STEPS}），任务终止。"
        return {
            "final_answer": text,
            "messages": messages + [{"role": "assistant", "content": text}],
            "steps": steps,
        }

    content, tcs = call_llm(messages)
    if tcs:
        assistant_msg = {
            "role": "assistant",
            "content": content or "",
            "tool_calls": [
                {
                    "id": t["id"],
                    "type": "function",
                    "function": {"name": t["name"], "arguments": t["arguments"]},
                }
                for t in tcs
            ],
        }
        return {"messages": messages + [assistant_msg], "steps": steps}
    assistant_msg = {"role": "assistant", "content": content}
    return {"messages": messages + [assistant_msg], "final_answer": content, "steps": steps}


def route_after_agent(state: AgentState) -> str:
    if state.get("final_answer"):
        return END
    last = state["messages"][-1]
    tcs = last.get("tool_calls") or []
    if not tcs:
        return END
    if any(tc["function"]["name"] in WRITE_TOOLS for tc in tcs):
        return "approval"
    return "tools"


def approval_node(state: AgentState) -> dict:
    last = state["messages"][-1]
    tcs = last.get("tool_calls") or []
    payload = [
        {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}
        for tc in tcs
    ]
    decision = interrupt({"type": "approval_required", "tool_calls": payload})
    if decision in ("approve", "approved", True, "yes", "y"):
        return {"approved": True}
    msgs = state["messages"] + [
        {
            "role": "tool",
            "tool_call_id": tc["id"],
            "content": json.dumps({"rejected": True, "message": "User rejected this action."}, ensure_ascii=False),
        }
        for tc in tcs
    ]
    return {"approved": False, "messages": msgs}


def route_after_approval(state: AgentState) -> str:
    return "tools" if state.get("approved") else "agent"


def tools_node(state: AgentState) -> dict:
    msgs = list(state["messages"])
    trace = list(state.get("tool_trace", []))
    for tc in msgs[-1].get("tool_calls", []):
        name = tc["function"]["name"]
        try:
            args = json.loads(tc["function"]["arguments"] or "{}")
        except json.JSONDecodeError:
            args = {}
        result = execute_tool(name, args)
        trace.append(name)
        msgs.append(
            {
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, ensure_ascii=False)[:4000],
            }
        )
    return {"messages": msgs, "tool_trace": trace}


# --------------------------------------------------------------------------
# Graph assembly & runner
# --------------------------------------------------------------------------
def build_graph(checkpointer=None):
    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("approval", approval_node)
    builder.add_node("tools", tools_node)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", route_after_agent, {"approval": "approval", "tools": "tools", END: END})
    builder.add_conditional_edges("approval", route_after_approval, {"tools": "tools", "agent": "agent"})
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=checkpointer)


def initial_state(task: str, resume_token: str = "") -> AgentState:
    return {
        "task": task,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": task},
        ],
        "steps": 0,
        "tool_trace": [],
        "resume_token": resume_token,
    }


def run_task(graph, task: str, auto_approve: bool = False, thread_id: str | None = None) -> dict:
    """Run a task; pause on human approval interrupts and resume automatically."""
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    out = graph.invoke(initial_state(task), config)
    approvals = 0
    while isinstance(out, dict) and "__interrupt__" in out:
        approvals += 1
        decision = "approve" if auto_approve else "reject"
        out = graph.invoke(Command(resume=decision), config)
    if isinstance(out, dict):
        out["_interrupts"] = approvals
    return out


__all__ = ["build_graph", "run_task", "MemorySaver", "Command", "initial_state", "SYSTEM_PROMPT"]