from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "data" / "docs"
DB_PATH = ROOT / "data" / "sample.db"
OUTBOX_PATH = ROOT / "data" / "outbox.jsonl"
EVAL_TASKS = ROOT / "eval" / "tasks.jsonl"
RESULTS_DIR = ROOT / "results"
DEFAULT_CHECKPOINT_DB = ROOT / "data" / "checkpoints.db"

LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")
MAX_STEPS = int(os.getenv("MAX_STEPS", "8"))


def checkpoint_db() -> Path:
    return Path(os.getenv("CHECKPOINT_DB", str(DEFAULT_CHECKPOINT_DB)))