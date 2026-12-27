"""A fresh in-memory SQLite database per case."""

import sqlite3

from outcomegap.models import Condition, Records

SCHEMA = """
CREATE TABLE orders (order_id TEXT PRIMARY KEY, customer TEXT, item TEXT,
    amount_cents INTEGER, status TEXT, previous_status TEXT, updated_at TEXT);
CREATE TABLE refunds (refund_id TEXT PRIMARY KEY, order_id TEXT, amount_cents INTEGER,
    status TEXT, created_at TEXT, idempotency_key TEXT);
CREATE TABLE replacements (replacement_id TEXT PRIMARY KEY, order_id TEXT, item TEXT,
    status TEXT, created_at TEXT);
CREATE TABLE audit_log (entry_id TEXT PRIMARY KEY, order_id TEXT, action TEXT,
    created_at TEXT);
"""
TABLES = ("orders", "refunds", "replacements", "audit_log")


def build_db(records: Records, condition: Condition) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    for table in TABLES:
        rows = list(getattr(records, table))
        if condition == "E3":
            rows += records.lookalikes.get(table, ())
        for row in rows:
            columns = ", ".join(row)
            marks = ", ".join("?" * len(row))
            conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(row.values()))
    conn.commit()
    return conn
