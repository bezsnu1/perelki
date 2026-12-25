"""Automatic Store Health Monitor reporting green/yellow/red status, 403/timeout/0-offer errors per store."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class StoreHealthRecord:
    storeId: str
    storeName: str
    layer: str
    status: str  # green | yellow | red
    httpStatus: int
    offersCount: int
    rawCount: int
    latencyMs: int
    errorType: str  # none | http_403 | http_429 | timeout | http_5xx | parse_error | zero_offers | network_error
    errorMessage: str
    urlsChecked: int
    urlsOk: int
    retries: int
    checkedAt: str
    lastSuccessAt: str = ""
    consecutiveFailures: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HealthMonitor:
    """Tracks per-store scraping health across runs and persists atomic JSON reports."""

    def __init__(self, previous_records: dict[str, dict[str, Any]] | None = None) -> None:
        self._records: dict[str, StoreHealthRecord] = {}
        self._prev: dict[str, dict[str, Any]] = dict(previous_records or {})

    @classmethod
    def from_file(cls, path: str | Path) -> "HealthMonitor":
        p = Path(path)
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            stores = data.get("stores", {})
            if isinstance(stores, list):
                stores = {s["storeId"]: s for s in stores if isinstance(s, dict) and s.get("storeId")}
            return cls(previous_records=stores if isinstance(stores, dict) else {})
        except Exception:
            return cls()

    def record(
        self,
        *,
        store_id: str,
        store_name: str,
        layer: str,
        http_status: int,
        offers_count: int,
        raw_count: int = 0,
        latency_ms: int = 0,
        error_type: str = "none",
        error_message: str = "",
        urls_checked: int = 1,
        urls_ok: int = 1,
        retries: int = 0,
        checked_at: str | None = None,
    ) -> StoreHealthRecord:
        now = checked_at or utc_now_iso()
        prev = self._prev.get(store_id, {})
        prev_failures = int(prev.get("consecutiveFailures") or 0)
        last_ok = str(prev.get("lastSuccessAt") or "")

        resolved_err = error_type
        resolved_msg = error_message

        if urls_ok == 0:
            status = "red"
            if resolved_err == "none":
                resolved_err = "http_403" if http_status == 403 else ("timeout" if http_status == 0 else f"http_{http_status}")
            consecutive = prev_failures + 1
        elif offers_count > 0 and urls_ok == urls_checked and resolved_err == "none":
            status = "green"
            last_ok = now
            consecutive = 0
        elif offers_count > 0:
            # Partial URL failure or recovered retry
            status = "yellow"
            last_ok = now
            consecutive = 0
        else:
            # HTTP 200 OK but 0 offers parsed (selector drift or empty sale)
            resolved_err = "zero_offers" if resolved_err == "none" else resolved_err
            if not resolved_msg:
                resolved_msg = "HTTP 200 OK, ale 0 ofert spełniło filtry (sprawdź selektory/wyprzedaż)"
            consecutive = prev_failures + 1
            status = "red" if consecutive >= 3 else "yellow"

        rec = StoreHealthRecord(
            storeId=store_id,
            storeName=store_name,
            layer=layer,
            status=status,
            httpStatus=int(http_status),
            offersCount=int(offers_count),
            rawCount=int(raw_count),
            latencyMs=int(latency_ms),
            errorType=resolved_err,
            errorMessage=resolved_msg[:240],
            urlsChecked=int(urls_checked),
            urlsOk=int(urls_ok),
            retries=int(retries),
            checkedAt=now,
            lastSuccessAt=last_ok,
            consecutiveFailures=consecutive,
        )
        self._records[store_id] = rec
        return rec

    @property
    def records(self) -> dict[str, StoreHealthRecord]:
        return dict(self._records)

    def summary(self) -> dict[str, Any]:
        items = list(self._records.values())
        by_layer: dict[str, dict[str, int]] = {}
        for rec in items:
            bucket = by_layer.setdefault(rec.layer, {"green": 0, "yellow": 0, "red": 0, "offers": 0})
            bucket[rec.status] += 1
            bucket["offers"] += rec.offersCount
        return {
            "generatedAt": utc_now_iso(),
            "totalStores": len(items),
            "green": sum(1 for r in items if r.status == "green"),
            "yellow": sum(1 for r in items if r.status == "yellow"),
            "red": sum(1 for r in items if r.status == "red"),
            "totalOffers": sum(r.offersCount for r in items),
            "byLayer": by_layer,
            "stores": [r.to_dict() for r in sorted(items, key=lambda r: ({"red": 0, "yellow": 1, "green": 2}[r.status], r.layer, r.storeName))],
        }

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(self.summary(), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
        return p
