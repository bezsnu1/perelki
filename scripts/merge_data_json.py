"""Deterministyczne scalanie plikow JSON skanera (lens_live.json, store_prices.json, feeds7/*.json).

Sluzy do bezstratnego laczenia wynikow z wielu maszyn / galezi Git (np. wip-sync + main)
oraz do weryfikacji integralnosci plikow danych.

Uzycie:
  python3 scripts/merge_data_json.py --git-resolve
  python3 scripts/merge_data_json.py --verify
  python3 scripts/merge_data_json.py --kind lens --ours a.json --theirs b.json --out merged.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
LENS_REL = "data/lens_live.json"
STORES_REL = "data/store_prices.json"
FEEDS_PREFIX = "data/feeds7/"


def _int(val: Any) -> int:
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val) if math.isfinite(val) else 0
    s = str(val).strip()
    if not s:
        return 0
    try:
        f = float(s)
        return int(f) if math.isfinite(f) else 0
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return 0


def _has_lens_price(rec: dict | None) -> bool:
    if not isinstance(rec, dict):
        return False
    return bool(
        (rec.get("low") or 0) > 0
        or (rec.get("median") or 0) > 0
        or rec.get("cheapest_live")
        or rec.get("live_stores")
    )


def _lens_rank(rec: dict, now: int) -> tuple:
    """Deterministyczny ranking dwoch rekordow dla tego samego klucza oferty.

    Kolejnosc priorytetu:
    1. Rekord z realna cena wygrywa z pustym rekordem (pusta proba nigdy nie kasuje ceny).
    2. Swieze sprawdzenie po kodzie producenta (source='code' z cena, <=3 dni) wygrywa ze zdjeciem (lens).
    3. Nowszy stamp, potem nowszy checked_at, potem nowsza proba (code_try/lens_try).
    4. Bogatsza liczba live_stores / count.
    """
    priced = _has_lens_price(rec)
    stamp = _int(rec.get("stamp"))
    checked_at = _int(rec.get("checked_at"))
    fresh_code = (
        priced
        and rec.get("source") == "code"
        and bool(rec.get("live_stores"))
        and (now - stamp) < 3 * 86400
    )
    max_try = max(_int(rec.get("code_try")), _int(rec.get("lens_try")))
    live_n = len(rec.get("live_stores") or [])
    count = _int(rec.get("count"))
    return (priced, fresh_code, stamp, checked_at, max_try, live_n, count)


def merge_lens_record(ours: dict, theirs: dict, now: int) -> dict:
    """Scala dwa rekordy lens_live dla tego samego ID oferty bez utraty cen ani dat prob."""
    r_ours = _lens_rank(ours, now)
    r_theirs = _lens_rank(theirs, now)
    if r_theirs > r_ours:
        winner, loser = theirs, ours
    elif r_ours > r_theirs:
        winner, loser = ours, theirs
    else:
        # Remis: deterministyczny wybor po kanonicznym JSON
        w_s = json.dumps(ours, sort_keys=True, ensure_ascii=False)
        t_s = json.dumps(theirs, sort_keys=True, ensure_ascii=False)
        winner, loser = (theirs, ours) if t_s >= w_s else (ours, theirs)

    merged = dict(winner)
    if merged.get("source") == "code":
        for candidate in (loser.get("visual"), loser):
            if not isinstance(candidate, dict) or not candidate.get("stores") or candidate.get("source") == "code":
                continue
            at = _int(candidate.get("stamp"))
            if at > _int((merged.get("visual") or {}).get("stamp")) and -120 <= now - at < 259200:
                merged["visual"] = dict(stamp=at, stores=candidate["stores"][:12])
    for try_field in ("code_try", "lens_try"):
        best_try = max(_int(ours.get(try_field)), _int(theirs.get(try_field)))
        if best_try:
            merged[try_field] = best_try

    # Jesli oba rekordy maja ten sam source i ten sam stamp, zachowaj nowsze wpisy live_stores po URL.
    if (
        winner.get("source") == loser.get("source")
        and _int(winner.get("stamp")) == _int(loser.get("stamp"))
        and isinstance(winner.get("live_stores"), list)
        and isinstance(loser.get("live_stores"), list)
    ):
        by_url: dict[str, dict] = {}
        for entry in list(loser["live_stores"]) + list(winner["live_stores"]):
            if not isinstance(entry, dict):
                continue
            u = str(entry.get("url") or "")
            if not u:
                continue
            prev = by_url.get(u)
            if prev is None or _int(entry.get("at")) >= _int(prev.get("at")):
                by_url[u] = entry
        if by_url:
            merged["live_stores"] = sorted(
                by_url.values(),
                key=lambda x: (x.get("match") != "exact", not x.get("live"), x.get("price") or 99999, str(x.get("url") or "")),
            )
    return merged


def merge_lens_maps(ours: dict, theirs: dict, *, now: int | None = None, prune_days: float | None = None) -> tuple[dict, dict]:
    """Deterministycznie scala dwa slowniki data/lens_live.json."""
    now_ts = int(now if now is not None else time.time())
    ours_clean = {k: v for k, v in ours.items() if isinstance(v, dict)} if isinstance(ours, dict) else {}
    theirs_clean = {k: v for k, v in theirs.items() if isinstance(v, dict)} if isinstance(theirs, dict) else {}
    all_keys = sorted(set(ours_clean) | set(theirs_clean))
    out: dict[str, dict] = {}
    stats = {
        "ours": len(ours_clean),
        "theirs": len(theirs_clean),
        "only_ours": 0,
        "only_theirs": 0,
        "both_same": 0,
        "both_merged": 0,
        "picked_theirs": 0,
        "picked_ours": 0,
        "pruned": 0,
    }
    for k in all_keys:
        o = ours_clean.get(k)
        t = theirs_clean.get(k)
        if o is None:
            out[k] = t  # type: ignore[assignment]
            stats["only_theirs"] += 1
        elif t is None:
            out[k] = o
            stats["only_ours"] += 1
        elif o == t:
            out[k] = o
            stats["both_same"] += 1
        else:
            m = merge_lens_record(o, t, now_ts)
            out[k] = m
            stats["both_merged"] += 1
            if _lens_rank(t, now_ts) > _lens_rank(o, now_ts):
                stats["picked_theirs"] += 1
            else:
                stats["picked_ours"] += 1

    if prune_days is not None and prune_days > 0:
        keep_s = int(prune_days * 86400)
        kept = {}
        for k, v in out.items():
            latest = max(_int(v.get("stamp")), _int(v.get("code_try")), _int(v.get("lens_try")))
            if now_ts - latest <= keep_s:
                kept[k] = v
            else:
                stats["pruned"] += 1
        out = kept
    stats["merged"] = len(out)
    return out, stats


def merge_store_record(ours: dict, theirs: dict) -> dict:
    """Scala dwa rekordy store_prices.json dla tego samego URL sklepu."""
    at_o = _int(ours.get("at"))
    at_t = _int(theirs.get("at"))
    if at_t > at_o:
        winner, loser = theirs, ours
    elif at_o > at_t:
        winner, loser = ours, theirs
    else:
        # Ten sam timestamp: preferuj ok=True, potem wieksza mape m, potem deterministycznie
        rank_o = (bool(ours.get("ok")), len(ours.get("m") or {}), json.dumps(ours, sort_keys=True, ensure_ascii=False))
        rank_t = (bool(theirs.get("ok")), len(theirs.get("m") or {}), json.dumps(theirs, sort_keys=True, ensure_ascii=False))
        winner, loser = (theirs, ours) if rank_t >= rank_o else (ours, theirs)

    merged = dict(winner)
    # Zachowaj mapowanie item_id -> match z obu maszyn, jesli oba odczyty byly ok=True.
    if winner.get("ok") and loser.get("ok") and winner.get("code") == loser.get("code"):
        m_merged = {}
        if isinstance(loser.get("m"), dict):
            m_merged.update(loser["m"])
        if isinstance(winner.get("m"), dict):
            m_merged.update(winner["m"])
        if m_merged:
            merged["m"] = m_merged
    return merged


def merge_store_prices(ours: dict, theirs: dict, *, now: int | None = None, prune_days: float | None = None) -> tuple[dict, dict]:
    """Deterministycznie scala dwa slowniki data/store_prices.json."""
    now_ts = int(now if now is not None else time.time())
    ours_clean = {k: v for k, v in ours.items() if isinstance(v, dict)} if isinstance(ours, dict) else {}
    theirs_clean = {k: v for k, v in theirs.items() if isinstance(v, dict)} if isinstance(theirs, dict) else {}
    all_keys = sorted(set(ours_clean) | set(theirs_clean))
    out: dict[str, dict] = {}
    stats = {
        "ours": len(ours_clean),
        "theirs": len(theirs_clean),
        "only_ours": 0,
        "only_theirs": 0,
        "both_same": 0,
        "both_merged": 0,
        "picked_theirs": 0,
        "picked_ours": 0,
        "pruned": 0,
    }
    for k in all_keys:
        o = ours_clean.get(k)
        t = theirs_clean.get(k)
        if o is None:
            out[k] = t  # type: ignore[assignment]
            stats["only_theirs"] += 1
        elif t is None:
            out[k] = o
            stats["only_ours"] += 1
        elif o == t:
            out[k] = o
            stats["both_same"] += 1
        else:
            out[k] = merge_store_record(o, t)
            stats["both_merged"] += 1
            if _int(t.get("at")) > _int(o.get("at")):
                stats["picked_theirs"] += 1
            else:
                stats["picked_ours"] += 1

    if prune_days is not None and prune_days > 0:
        keep_s = int(prune_days * 86400)
        kept = {}
        for k, v in out.items():
            if now_ts - _int(v.get("at")) <= keep_s:
                kept[k] = v
            else:
                stats["pruned"] += 1
        out = kept
    stats["merged"] = len(out)
    return out, stats


def merge_feed_snapshot(ours: dict, theirs: dict) -> tuple[dict, dict]:
    """Dla migawki pojedynczego wezla (feeds7/*.json) wybiera nowszy stamp (z przemiennym tie-breakerem)."""
    ours_valid = isinstance(ours, dict) and ours.get("format") == 7
    theirs_valid = isinstance(theirs, dict) and theirs.get("format") == 7
    so = _int(ours.get("stamp")) if isinstance(ours, dict) else 0
    st = _int(theirs.get("stamp")) if isinstance(theirs, dict) else 0
    if theirs_valid and not ours_valid:
        return theirs, {"winner": "theirs", "ours_stamp": so, "theirs_stamp": st, "items": len(theirs.get("items") or [])}
    if ours_valid and not theirs_valid:
        return ours, {"winner": "ours", "ours_stamp": so, "theirs_stamp": st, "items": len(ours.get("items") or [])}
    if theirs_valid and ours_valid:
        if st > so:
            return theirs, {"winner": "theirs", "ours_stamp": so, "theirs_stamp": st, "items": len(theirs.get("items") or [])}
        if so > st:
            return ours, {"winner": "ours", "ours_stamp": so, "theirs_stamp": st, "items": len(ours.get("items") or [])}
        # Ten sam stamp: przemienny, deterministyczny wybor (wiecej itemow -> kanoniczny JSON)
        ro = (len(ours.get("items") or []), json.dumps(ours, sort_keys=True, ensure_ascii=False))
        rt = (len(theirs.get("items") or []), json.dumps(theirs, sort_keys=True, ensure_ascii=False))
        if rt >= ro:
            return theirs, {"winner": "theirs", "ours_stamp": so, "theirs_stamp": st, "items": len(theirs.get("items") or [])}
        return ours, {"winner": "ours", "ours_stamp": so, "theirs_stamp": st, "items": len(ours.get("items") or [])}
    fallback = ours if isinstance(ours, dict) else (theirs if isinstance(theirs, dict) else {})
    return fallback, {"winner": "ours", "ours_stamp": so, "theirs_stamp": st, "items": len(fallback.get("items") or [])}


def _check_finite(obj: Any, path: str = "$") -> list[str]:
    errs: list[str] = []
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        errs.append(f"{path}: non-finite float {obj}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            errs.extend(_check_finite(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            errs.extend(_check_finite(v, f"{path}[{i}]"))
    return errs


def verify_json_file(path: Path) -> dict:
    """Weryfikuje integralnosc pliku JSON danych skanera."""
    rel = path.as_posix()
    if not path.exists():
        return {"path": rel, "ok": False, "errors": [f"file does not exist: {rel}"]}
    errors: list[str] = []
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        return {"path": rel, "ok": False, "errors": [f"JSON load error: {exc}"]}

    errors.extend(_check_finite(data))
    summary: dict[str, Any] = {"path": rel, "bytes": len(raw.encode("utf-8"))}

    if rel.endswith(LENS_REL):
        if not isinstance(data, dict):
            errors.append("root must be object")
        else:
            bad_vals = sum(1 for v in data.values() if not isinstance(v, dict))
            if bad_vals:
                errors.append(f"{bad_vals} non-dict entries")
            stamps = [_int(v.get("stamp")) for v in data.values() if isinstance(v, dict)]
            summary.update(entries=len(data), min_stamp=min(stamps, default=0), max_stamp=max(stamps, default=0))
    elif rel.endswith(STORES_REL):
        if not isinstance(data, dict):
            errors.append("root must be object")
        else:
            bad_vals = sum(1 for v in data.values() if not isinstance(v, dict) or "at" not in v)
            if bad_vals:
                errors.append(f"{bad_vals} invalid entries (missing dict/at)")
            ats = [_int(v.get("at")) for v in data.values() if isinstance(v, dict)]
            ok_n = sum(1 for v in data.values() if isinstance(v, dict) and v.get("ok"))
            summary.update(entries=len(data), ok_entries=ok_n, min_at=min(ats, default=0), max_at=max(ats, default=0))
    elif FEEDS_PREFIX in rel:
        if not isinstance(data, dict) or data.get("format") != 7:
            errors.append("expected format=7 feed object")
        else:
            items = data.get("items")
            removed = data.get("removed")
            if not isinstance(items, list):
                errors.append("items must be list")
            if removed is not None and not isinstance(removed, dict):
                errors.append("removed must be dict")
            summary.update(
                node=data.get("node"),
                fast=bool(data.get("fast")),
                reader=data.get("reader"),
                stamp=_int(data.get("stamp")),
                items=len(items) if isinstance(items, list) else -1,
                removed=len(removed) if isinstance(removed, dict) else -1,
            )

    summary["ok"] = not errors
    if errors:
        summary["errors"] = errors
    return summary


def write_canonical_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            delete=False,
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
        ) as tmp:
            tmp_name = tmp.name
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
        tmp_name = None
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _git_show_json(root: Path, spec: str) -> dict:
    proc = subprocess.run(["git", "show", spec], cwd=root, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        return {}
    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in git object {spec}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError(f"Expected JSON object in git object {spec}, got {type(parsed).__name__}")
    return parsed


def resolve_git_conflicts(root: Path = ROOT, now: int | None = None, prune_days: float | None = None) -> list[dict]:
    """Rozwiazuje konflikty merge/rebase na plikach danych (lens_live, store_prices, feeds7/*.json)."""
    proc = subprocess.run(["git", "ls-files", "-u"], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True)
    conflicted = sorted({line.split("\t", 1)[1] for line in proc.stdout.splitlines() if "\t" in line})
    reports: list[dict] = []
    for rel in conflicted:
        if rel not in (LENS_REL, STORES_REL) and not (rel.startswith(FEEDS_PREFIX) and rel.endswith(".json")):
            continue
        ours = _git_show_json(root, f":2:{rel}")
        theirs = _git_show_json(root, f":3:{rel}")
        if rel == LENS_REL:
            merged, stats = merge_lens_maps(ours, theirs, now=now, prune_days=prune_days)
        elif rel == STORES_REL:
            merged, stats = merge_store_prices(ours, theirs, now=now, prune_days=prune_days)
        else:
            merged, stats = merge_feed_snapshot(ours, theirs)
        target = root / rel
        write_canonical_json(target, merged)
        v = verify_json_file(target)
        if not v["ok"]:
            raise RuntimeError(f"Integrity check failed for {rel}: {v['errors']}")
        subprocess.run(["git", "add", "--", rel], cwd=root, check=True)
        reports.append({"file": rel, "stats": stats, "verify": v})
    return reports


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministyczne scalanie i walidacja plikow JSON skanera Perelki.")
    ap.add_argument("--git-resolve", action="store_true", help="Rozwiaz biezace konflikty Git w data/ przez merge po kluczach i timestampach.")
    ap.add_argument("--verify", nargs="*", help="Zweryfikuj integralnosc plikow JSON (domyslnie lens_live, store_prices, feeds7/*.json).")
    ap.add_argument("--kind", choices=("lens", "stores", "feed"), help="Typ pliku przy recznym scalaniu.")
    ap.add_argument("--ours", type=Path, help="Plik zrodlowy OURS.")
    ap.add_argument("--theirs", type=Path, help="Plik zrodlowy THEIRS.")
    ap.add_argument("--out", type=Path, help="Plik wyjsciowy.")
    ap.add_argument("--now", type=int, default=None, help="Opcjonalny unix timestamp (dla deterministycznych testow).")
    ap.add_argument("--prune-days", type=float, default=None, help="Opcjonalne usuniecie rekordow starszych niz N dni.")
    args = ap.parse_args()

    if args.git_resolve:
        reports = resolve_git_conflicts(ROOT, now=args.now, prune_days=args.prune_days)
        print(json.dumps({"resolved": reports}, ensure_ascii=False, indent=2))
        return 0

    if args.verify is not None:
        explicit = bool(args.verify)
        paths = [Path(p) for p in args.verify] if explicit else [
            ROOT / LENS_REL,
            ROOT / STORES_REL,
            *sorted((ROOT / "data" / "feeds7").glob("*.json")),
        ]
        results = [verify_json_file(p) for p in paths] if explicit else [verify_json_file(p) for p in paths if p.exists()]
        ok = bool(results) and all(r["ok"] for r in results)
        print(json.dumps({"ok": ok, "files": results}, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    if args.kind and args.ours and args.theirs and args.out:
        ours = json.loads(args.ours.read_text(encoding="utf-8"))
        theirs = json.loads(args.theirs.read_text(encoding="utf-8"))
        if args.kind == "lens":
            merged, stats = merge_lens_maps(ours, theirs, now=args.now, prune_days=args.prune_days)
        elif args.kind == "stores":
            merged, stats = merge_store_prices(ours, theirs, now=args.now, prune_days=args.prune_days)
        else:
            merged, stats = merge_feed_snapshot(ours, theirs)
        write_canonical_json(args.out, merged)
        v = verify_json_file(args.out)
        print(json.dumps({"stats": stats, "verify": v}, ensure_ascii=False, indent=2))
        return 0 if v["ok"] else 1

    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
