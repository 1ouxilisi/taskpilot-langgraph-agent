from __future__ import annotations

import json
import os
import re
import smtplib
import sqlite3
import time
from email.message import EmailMessage
from pathlib import Path

from app.config import DB_PATH, DOCS_DIR, OUTBOX_PATH

WRITE_TOOLS = {"send_email"}

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_docs",
            "description": "Search internal policy documents (refund policy, SLA, product handbook).",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "search keywords"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sql_query",
            "description": (
                "Run a read-only SQLite SELECT query. Tables: "
                "customers(id TEXT, name TEXT, email TEXT, city TEXT, tier TEXT); "
                "orders(id TEXT, customer_id TEXT, amount REAL, status TEXT, created_at TEXT)."
            ),
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_email",
            "description": "Send an email. This is a WRITE action and requires human approval before execution.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
        },
    },
]


def _terms(query: str) -> list[str]:
    terms = [t for t in re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]+", query.lower()) if t]
    # add Chinese bigrams so "退款政策" matches "退款与付款政策"
    bigrams = []
    for t in terms:
        if re.fullmatch(r"[\u4e00-\u9fff]+", t) and len(t) >= 2:
            bigrams += [t[i : i + 2] for i in range(len(t) - 1)]
    seen, out = set(), []
    for t in terms + bigrams:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def search_docs(query: str, top_k: int = 3) -> dict:
    terms = _terms(query)
    scored = []
    for path in sorted(Path(DOCS_DIR).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        low = text.lower()
        score = sum(low.count(t) for t in terms)
        if score > 0:
            scored.append((score, path.stem, title, text))
    scored.sort(key=lambda x: x[0], reverse=True)
    results = [
        {"source": sid, "title": title, "snippet": text[:400]}
        for _, sid, title, text in scored[:top_k]
    ]
    return {"results": results, "hits": len(results)}


_READ_ONLY_RE = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)


def sql_query(sql: str) -> dict:
    sql = (sql or "").strip().rstrip(";")
    if not _READ_ONLY_RE.match(sql):
        return {"error": "Only read-only SELECT queries are allowed."}
    if ";" in sql:
        return {"error": "Multiple statements are not allowed."}
    if not Path(DB_PATH).exists():
        return {"error": f"Database not found: {DB_PATH}. Run python scripts/seed_db.py first."}
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        cur = conn.execute(sql)
        rows = [dict(r) for r in cur.fetchall()][:50]
        cols = [d[0] for d in cur.description] if cur.description else []
        conn.close()
        return {"columns": cols, "rows": rows, "row_count": len(rows)}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"SQL error: {exc}"}


def _send_via_smtp(to: str, subject: str, body: str) -> None:
    """Send one message through the SMTP server configured by env vars.

    Required: SMTP_HOST, plus SMTP_FROM or SMTP_USER.
    Optional: SMTP_PORT (465 for SSL, 587 otherwise), SMTP_USER, SMTP_PASSWORD,
    SMTP_USE_SSL=1, SMTP_USE_TLS=1, SMTP_TIMEOUT_S=10.
    """
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        raise RuntimeError("SMTP_HOST is not configured")
    use_ssl_default = "1" if os.getenv("SMTP_USE_SSL", "0") == "1" else "0"
    default_port = "465" if use_ssl_default == "1" else "587"
    port = int(os.getenv("SMTP_PORT", default_port))
    use_ssl = use_ssl_default == "1" or port == 465
    use_tls = os.getenv("SMTP_USE_TLS", "1") == "1"
    timeout = float(os.getenv("SMTP_TIMEOUT_S", "10"))
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    from_addr = os.getenv("SMTP_FROM", "").strip() or user
    if not from_addr:
        raise RuntimeError("SMTP_FROM or SMTP_USER must be configured")

    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    client: smtplib.SMTP
    if use_ssl:
        client = smtplib.SMTP_SSL(host, port, timeout=timeout)
    else:
        client = smtplib.SMTP(host, port, timeout=timeout)
    try:
        if not use_ssl and use_tls:
            client.starttls()
        if user:
            client.login(user, password)
        client.send_message(msg)
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001 - best-effort close
            pass


def send_email(to: str, subject: str, body: str) -> dict:
    """Send via SMTP when SMTP_HOST is set; otherwise append to the local outbox JSONL.

    Both paths append an audit record to OUTBOX_PATH. An SMTP failure raises so the
    agent tool wrapper can report an error instead of falsely claiming delivery.
    """
    record = {
        "to": to,
        "subject": subject,
        "body": body,
        "sent_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "transport": "smtp" if os.getenv("SMTP_HOST", "").strip() else "outbox",
    }
    if record["transport"] == "smtp":
        try:
            _send_via_smtp(to, subject, body)
        except Exception as exc:
            record["status"] = "failed"
            record["error"] = str(exc)[:200]
            Path(OUTBOX_PATH).parent.mkdir(parents=True, exist_ok=True)
            with Path(OUTBOX_PATH).open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            raise RuntimeError(f"SMTP delivery failed: {exc}") from exc
    else:
        record["simulated"] = True
    Path(OUTBOX_PATH).parent.mkdir(parents=True, exist_ok=True)
    with Path(OUTBOX_PATH).open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"status": "sent", "transport": record["transport"], "to": to, "subject": subject}


_DISPATCH = {"search_docs": search_docs, "sql_query": sql_query, "send_email": send_email}


def execute_tool(name: str, args: dict) -> dict:
    """Execute a tool with one retry on unexpected exceptions."""
    fn = _DISPATCH.get(name)
    if fn is None:
        return {"error": f"Unknown tool: {name}"}
    last_err = None
    for attempt in range(2):
        try:
            return fn(**args)
        except TypeError as exc:  # bad args -> no retry
            return {"error": f"Bad arguments for {name}: {exc}"}
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.2 * (attempt + 1))
    return {"error": f"{name} failed after retry: {last_err}"}