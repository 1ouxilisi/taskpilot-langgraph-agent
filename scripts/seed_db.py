"""Create data/sample.db with deterministic demo data."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import DB_PATH  # noqa: E402

CUSTOMERS = [
    ("C001", "张伟", "zhang.wei@example.com", "昆明", "gold"),
    ("C002", "李娜", "li.na@example.com", "成都", "silver"),
    ("C003", "王芳", "wang.fang@example.com", "上海", "gold"),
    ("C004", "陈杰", "chen.jie@example.com", "深圳", "basic"),
    ("C005", "刘洋", "liu.yang@example.com", "北京", "silver"),
]

ORDERS = [
    ("O1001", "C001", 12800.0, "paid", "2026-10-08"),
    ("O1002", "C002", 4800.0, "paid", "2026-10-19"),
    ("O1003", "C003", 48000.0, "paid", "2026-11-02"),
    ("O1004", "C001", 12000.0, "pending", "2026-11-15"),
    ("O1005", "C004", 6800.0, "overdue", "2026-11-21"),
    ("O1006", "C005", 36000.0, "paid", "2026-11-28"),
    ("O1007", "C002", 9600.0, "paid", "2026-12-01"),
    ("O1008", "C003", 15000.0, "pending", "2026-12-05"),
    ("O1009", "C004", 5600.0, "paid", "2026-12-09"),
    ("O1010", "C005", 7200.0, "overdue", "2026-12-11"),
    ("O1011", "C001", 12000.0, "paid", "2026-12-13"),
    ("O1012", "C002", 4500.0, "pending", "2026-12-15"),
]


def main() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """CREATE TABLE customers (
            id TEXT PRIMARY KEY, name TEXT, email TEXT, city TEXT, tier TEXT
        )"""
    )
    cur.execute(
        """CREATE TABLE orders (
            id TEXT PRIMARY KEY, customer_id TEXT, amount REAL,
            status TEXT, created_at TEXT,
            FOREIGN KEY(customer_id) REFERENCES customers(id)
        )"""
    )
    cur.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", CUSTOMERS)
    cur.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", ORDERS)
    conn.commit()
    conn.close()
    print(f"Seeded {DB_PATH} with {len(CUSTOMERS)} customers, {len(ORDERS)} orders")


if __name__ == "__main__":
    main()