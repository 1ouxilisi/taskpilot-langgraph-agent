from __future__ import annotations

import sqlite3

from app.config import checkpoint_db


def make_checkpointer():
    """Return a persistent SQLite checkpointer (falls back to MemorySaver if the extra is missing).

    Persisting checkpoints lets a pending human-approval interrupt survive a process
    restart: the API/UI can resume the same thread_id in a new process and continue.
    """
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
    except ImportError:
        from langgraph.checkpoint.memory import MemorySaver

        return MemorySaver()

    path = checkpoint_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    saver = SqliteSaver(conn)
    saver.setup()
    return saver