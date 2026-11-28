"""Penyimpanan lokal kecil: cache robots.txt untuk pengambilan website gym.

Sisa versi lama yang dipangkas — sekarang hanya dipakai oleh
gymfinder/enrich.py dan gymfinder/social.py.
"""

import json
import os
import sqlite3
import time
from pathlib import Path

DEFAULT_DB = Path(os.environ.get("GYMFINDER_DB", Path.home() / ".local/share/gymfinder/gymfinder.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS robots (
    host        TEXT PRIMARY KEY,
    rules       TEXT NOT NULL,
    fetched_at  TEXT NOT NULL
);
"""


class Store:
    """SQLite kecil untuk cache robots.txt per host (dipakai 24 jam)."""

    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def get_robots(self, host: str) -> tuple[float, dict] | None:
        row = self.conn.execute(
            "SELECT rules, fetched_at FROM robots WHERE host=?", (host,)
        ).fetchone()
        if not row:
            return None
        try:
            stamp = time.mktime(time.strptime(row["fetched_at"], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            stamp = 0.0
        return stamp, json.loads(row["rules"])

    def set_robots(self, host: str, rules: dict) -> None:
        self.conn.execute(
            "INSERT INTO robots (host, rules, fetched_at) VALUES (?,?,?) "
            "ON CONFLICT(host) DO UPDATE SET rules=excluded.rules, fetched_at=excluded.fetched_at",
            (host, json.dumps(rules), time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
