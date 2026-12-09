"""SQLite: dedup alertow (7 dni) + cooldowny sklepow po 403/429."""
from __future__ import annotations

import hashlib
import sqlite3
import time


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, ts REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS cooldown (store_id TEXT PRIMARY KEY, until REAL)")
        self.db.commit()

    def close(self):
        self.db.close()

    @staticmethod
    def key(store_id: str, title: str, price: float) -> str:
        raw = f"{store_id}|{title.lower().strip()}|{round(price, 2)}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def already_sent(self, key: str, dedup_days: int) -> bool:
        row = self.db.execute("SELECT ts FROM sent WHERE key=?", (key,)).fetchone()
        return bool(row and time.time() - row[0] < dedup_days * 86400)

    def mark_sent(self, key: str):
        self.db.execute("INSERT OR REPLACE INTO sent VALUES (?,?)", (key, time.time()))
        self.db.commit()

    def unmark_sent(self, key: str):
        """Alert nie doszedl (np. blad Telegrama) - nastepny przebieg sprobuje znowu."""
        self.db.execute("DELETE FROM sent WHERE key=?", (key,))
        self.db.commit()

    def in_cooldown(self, store_id: str) -> bool:
        row = self.db.execute("SELECT until FROM cooldown WHERE store_id=?", (store_id,)).fetchone()
        return bool(row and time.time() < row[0])

    def set_cooldown(self, store_id: str, hours: float):
        self.db.execute("INSERT OR REPLACE INTO cooldown VALUES (?,?)",
                        (store_id, time.time() + hours * 3600))
        self.db.commit()
