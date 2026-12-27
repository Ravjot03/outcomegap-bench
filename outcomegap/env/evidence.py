"""Read-only evidence API: query(source, order_id)."""

from datetime import datetime, timedelta
from typing import Any

from outcomegap.env.db import TABLES, build_db
from outcomegap.models import Condition, Records

_FMT = "%Y-%m-%dT%H:%M:%SZ"


class EvidenceAccess:
    def __init__(self, records: Records, condition: Condition):
        self._conn = build_db(records, condition)
        self._conn.execute("PRAGMA query_only = ON")
        self._available = condition not in ("E0", "E4")
        self._as_of = records.checked_at
        if condition == "E2":  # complete only up to before the run started
            start = datetime.strptime(records.started_at, _FMT)
            self._complete_through = (start - timedelta(minutes=1)).strftime(_FMT)
        else:
            self._complete_through = records.checked_at

    def query(self, source: str, order_id: str) -> dict[str, Any]:
        if source not in TABLES:
            raise ValueError(f"unknown source: {source!r}")
        if not self._available:
            return {"records": [], "as_of": None, "complete_through": None, "available": False}
        rows = [dict(r) for r in self._conn.execute(
            f"SELECT * FROM {source} WHERE order_id = ? ORDER BY rowid", (order_id,))]
        cutoff = self._complete_through
        if source == "orders":
            for row in rows:
                previous = row.pop("previous_status")
                if row["updated_at"] > cutoff:  # the lagging copy has the old state
                    row["status"] = previous
                    row["updated_at"] = None
        else:
            rows = [r for r in rows if r["created_at"] <= cutoff]
        return {"records": rows, "as_of": self._as_of,
                "complete_through": cutoff, "available": True}
