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
    circuitState: str = "closed"  # closed | half_open | open
    cooldownUntilAt: str = ""
    cooldownRemainingMin: int = 0
    tripCount: int = 0
    skippedByCircuit: bool = False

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

    def record_circuit_skipped(
        self,
        *,
        store_id: str,
        store_name: str,
        layer: str,
        decision: dict[str, Any],
        checked_at: str | None = None,
    ) -> StoreHealthRecord:
        """Record a store gracefully skipped in 0 ms because its Per-Store Circuit Breaker is OPEN."""
        now = checked_at or utc_now_iso()
        prev = self._prev.get(store_id, {})
        last_ok = str(prev.get("lastSuccessAt") or "")
        last_err = str(decision.get("lastErrorType") or prev.get("errorType") or "http_403")
        rem_min = int(decision.get("remainingMin") or 0)
        until_at = str(decision.get("cooldownUntilAt") or "")
        trip_cnt = int(decision.get("tripCount") or 1)
        consec = int(decision.get("consecutiveFailures") or prev.get("consecutiveFailures") or 0)
        http_st = int(decision.get("lastHttpStatus") or prev.get("httpStatus") or 0)
        msg = (
            f"⏸ Circuit Breaker OPEN — cooldown {rem_min} min (przyczyna: {last_err}, "
            f"trip #{trip_cnt}, auto-probe po {until_at or 'wygaśnięciu'})"
        )
        rec = StoreHealthRecord(
            storeId=store_id,
            storeName=store_name,
            layer=layer,
            status="yellow",
            httpStatus=http_st,
            offersCount=0,
            rawCount=0,
            latencyMs=0,
            errorType="circuit_open",
            errorMessage=msg[:240],
            urlsChecked=0,
            urlsOk=0,
            retries=0,
            checkedAt=now,
            lastSuccessAt=last_ok,
            consecutiveFailures=consec,
            circuitState="open",
            cooldownUntilAt=until_at,
            cooldownRemainingMin=rem_min,
            tripCount=trip_cnt,
            skippedByCircuit=True,
        )
        self._records[store_id] = rec
        return rec

    def attach_circuit_info(self, store_id: str, decision: dict[str, Any]) -> None:
        """Attach updated post-scan Circuit Breaker state onto an existing StoreHealthRecord."""
        rec = self._records.get(store_id)
        if not rec or not isinstance(decision, dict):
            return
        rec.circuitState = str(decision.get("state") or "closed")
        rec.cooldownUntilAt = str(decision.get("cooldownUntilAt") or "")
        rec.cooldownRemainingMin = int(decision.get("remainingMin") or 0)
        rec.tripCount = int(decision.get("tripCount") or 0)
        if "consecutiveFailures" in decision and decision.get("consecutiveFailures") is not None:
            rec.consecutiveFailures = int(decision.get("consecutiveFailures") or 0)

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
            "circuitOpen": sum(1 for r in items if r.circuitState == "open"),
            "circuitHalfOpen": sum(1 for r in items if r.circuitState == "half_open"),
            "skippedByCircuit": sum(1 for r in items if r.skippedByCircuit),
            "totalOffers": sum(r.offersCount for r in items),
            "byLayer": by_layer,
            "stores": [r.to_dict() for r in sorted(items, key=lambda r: ({"red": 0, "yellow": 1, "green": 2}[r.status], r.layer, r.storeName))],
        }

    def save(self, path: str | Path) -> Path:
        import tempfile
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.summary(), ensure_ascii=False, indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp_name, 0o644)
            os.replace(tmp_name, p)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return p
