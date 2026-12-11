"""SQLite: dedup alertow (7 dni), cooldowny sklepow po 403/429,
historia cen (wykrywanie swiezych spadkow FRESH DROP), wspolna synchronizacja
wyslanych alertow PC + Chmura (sent_alerts.json) i lista aktywnych ofert."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from datetime import datetime, timezone


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, ts REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS cooldown (store_id TEXT PRIMARY KEY, until REAL)")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS active (key TEXT PRIMARY KEY, store_id TEXT, "
            "data TEXT, first_seen REAL, last_seen REAL)")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS price_history "
            "(pkey TEXT PRIMARY KEY, min_price REAL, last_price REAL, first_seen REAL, last_seen REAL)")
        self.db.commit()

    def close(self):
        self.db.close()

    @staticmethod
    def key(store_id: str, title: str, price: float) -> str:
        raw = f"{store_id}|{title.lower().strip()}|{round(price, 2)}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    @staticmethod
    def product_key(store_id: str, title: str) -> str:
        raw = f"{store_id}|{title.lower().strip()}"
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

    def load_shared_sent(self, shared_path: str, dedup_days: int = 7) -> int:
        """Wczytuje wyslane alerty ze wspolnego pliku repo (PC + Chmura),
        zeby uniknac podwojnych powiadomien na Telegram."""
        if not shared_path or not os.path.exists(shared_path):
            return 0
        now = time.time()
        cutoff = now - dedup_days * 86400
        try:
            with open(shared_path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return 0
        if not isinstance(data, dict):
            return 0
        imported = 0
        with self.db:
            for k, ts in data.items():
                try:
                    ts_f = float(ts)
                except (TypeError, ValueError):
                    continue
                if ts_f < cutoff:
                    continue
                cur = self.db.execute("SELECT ts FROM sent WHERE key=?", (k,)).fetchone()
                if not cur or ts_f > cur[0]:
                    self.db.execute("INSERT OR REPLACE INTO sent VALUES (?,?)", (k, ts_f))
                    imported += 1
        return imported

    def save_shared_sent(self, shared_path: str, dedup_days: int = 7):
        """Zapisuje swieze klucze wyslanych alertow do lekkiego pliku JSON w repo."""
        if not shared_path:
            return
        now = time.time()
        cutoff = now - dedup_days * 86400
        merged: dict[str, float] = {}
        if os.path.exists(shared_path):
            try:
                with open(shared_path, encoding="utf-8") as f:
                    old = json.load(f)
                if isinstance(old, dict):
                    for k, ts in old.items():
                        ts_f = float(ts)
                        if ts_f >= cutoff:
                            merged[k] = ts_f
            except Exception:
                pass
        for k, ts in self.db.execute("SELECT key, ts FROM sent WHERE ts >= ?", (cutoff,)):
            if k not in merged or ts > merged[k]:
                merged[k] = round(float(ts), 1)
        os.makedirs(os.path.dirname(os.path.abspath(shared_path)), exist_ok=True)
        tmp = shared_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, shared_path)

    def record_price(self, store_id: str, title: str, price: float,
                     persist: bool = True, now: float | None = None) -> tuple[bool, float | None]:
        """Zapisuje historie ceny produktu. Zwraca (is_fresh_drop, poprzednia_cena).
        is_fresh_drop=True gdy cena spadla o co najmniej 10% wzgledem poprzedniej."""
        now = time.time() if now is None else now
        pk = self.product_key(store_id, title)
        row = self.db.execute(
            "SELECT min_price, last_price, first_seen FROM price_history WHERE pkey=?", (pk,)
        ).fetchone()
        fresh = False
        prev = None
        if row:
            min_p, last_p, first_seen = row
            prev = round(float(last_p), 2)
            if price > 0 and last_p > 0 and price <= last_p * 0.90:
                fresh = True
            new_min = min(float(min_p), float(price))
            if persist:
                self.db.execute(
                    "UPDATE price_history SET min_price=?, last_price=?, last_seen=? WHERE pkey=?",
                    (new_min, float(price), now, pk),
                )
        else:
            if persist:
                self.db.execute(
                    "INSERT OR REPLACE INTO price_history VALUES (?,?,?,?,?)",
                    (pk, float(price), float(price), now, now),
                )
        return fresh, prev

    def commit(self):
        self.db.commit()

    def in_cooldown(self, store_id: str) -> bool:
        row = self.db.execute("SELECT until FROM cooldown WHERE store_id=?", (store_id,)).fetchone()
        return bool(row and time.time() < row[0])

    def set_cooldown(self, store_id: str, hours: float):
        self.db.execute("INSERT OR REPLACE INTO cooldown VALUES (?,?)",
                        (store_id, time.time() + hours * 3600))
        self.db.commit()

    def refresh_active(self, current: dict[str, tuple[str, dict]], scanned_store_ids: set[str],
                       max_age_hours: float = 48.0, persist: bool = True,
                       now: float | None = None) -> list[dict]:
        """Aktualizuje liste aktywnych ofert i ja zwraca."""
        now = time.time() if now is None else now
        rows = {k: (sid, data, first, last) for k, sid, data, first, last in
                self.db.execute("SELECT key, store_id, data, first_seen, last_seen FROM active")}
        keep: dict[str, tuple[str, str, float, float]] = {}
        for k, (sid, data, first, last) in rows.items():
            if k in current:
                continue
            if sid in scanned_store_ids:
                continue
            if now - last > max_age_hours * 3600:
                continue
            keep[k] = (sid, data, first, last)
        for k, (sid, deal) in current.items():
            first = rows[k][2] if k in rows else now
            keep[k] = (sid, json.dumps(deal, ensure_ascii=False), first, now)
        if persist:
            with self.db:
                self.db.execute("DELETE FROM active")
                self.db.executemany("INSERT INTO active VALUES (?,?,?,?,?)",
                                    [(k, *v) for k, v in keep.items()])
        out = []
        for k, (sid, data, first, last) in keep.items():
            try:
                d = json.loads(data)
            except ValueError:
                continue
            d["first_seen"] = _iso(first)
            d["last_seen"] = _iso(last)
            out.append(d)
        return out
