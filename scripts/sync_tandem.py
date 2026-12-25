r"""Synchronizacja Darmowego Tandemu (uruchamiana automatycznie co godzine przez rutyne OpenBot):
1. Odpala lokalny skan w C:\perelki-v3 (sklepy PL+UE + polskie IP + Strzal z kodem + Vinted PL Nowe P25).
2. Aktualizuje data/vinted_prices.json, sent_alerts.json, scanner_brain.json i local_picks.json.
3. Kopiuje lekkie pliki danych do C:\pv3-deploy i wysyla na GitHub z [skip ci].
Nigdy nie wysyla .env ani baz .db.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _default_deploy_dir() -> str:
    env_dir = os.environ.get("PERELKI_DEPLOY_DIR")
    if env_dir:
        return env_dir
    if os.name == "nt" and os.path.isdir(os.path.join(r"C:\pv3-deploy", ".git")):
        return r"C:\pv3-deploy"
    return SRC


DEPLOY = _default_deploy_dir()
CO_AUTHOR = "Co-authored-by: OpenBot <335604065+openbotgit[bot]@users.noreply.github.com>"
DEDUP_DAYS = 7
REMOTE_PICK_TTL_S = 6 * 3600


def _run(cmd: list[str], cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def _read_json(path: str):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _write_json(path: str, payload) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=parent,
            prefix=f".{os.path.basename(path)}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_name = f.name
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
        tmp_name = None
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _parse_iso_ts(val: str | None, fallback: float) -> float:
    if not val or not isinstance(val, str):
        return fallback
    try:
        from datetime import datetime, timezone
        s = val.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return fallback


def _merge_vinted_prices(local_data: dict | None, remote_data: dict | None) -> dict | None:
    if not isinstance(local_data, dict):
        return remote_data
    if not isinstance(remote_data, dict):
        return local_data
    merged_entries: dict = {}
    for src in (remote_data.get("entries") or {}, local_data.get("entries") or {}):
        if not isinstance(src, dict):
            continue
        for k, v in src.items():
            if not isinstance(v, dict):
                continue
            prev = merged_entries.get(k)
            if prev is None or float(v.get("ts") or 0) >= float(prev.get("ts") or 0):
                merged_entries[k] = v
    out = dict(remote_data)
    out.update(local_data)
    out["entries"] = merged_entries
    out["count"] = len(merged_entries)
    out["updated_at"] = max(str(remote_data.get("updated_at") or ""), str(local_data.get("updated_at") or ""))
    return out


def _merge_sent_alerts(local_data: dict | None, remote_data: dict | None, now: float | None = None) -> dict | None:
    if not isinstance(local_data, dict):
        return remote_data
    if not isinstance(remote_data, dict):
        return local_data
    now = now if now is not None else time.time()
    cutoff = now - DEDUP_DAYS * 86400
    merged: dict[str, float] = {}
    for raw in (remote_data, local_data):
        entries = raw.get("sent", raw) if isinstance(raw, dict) else {}
        if not isinstance(entries, dict):
            continue
        for k, v in entries.items():
            try:
                ts = float(v or 0)
            except (TypeError, ValueError):
                continue
            if ts >= cutoff and ts > merged.get(str(k), 0.0):
                merged[str(k)] = ts
    if "sent" in local_data or "sent" in remote_data:
        return {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "sent": merged}
    return merged


def _pick_key(item: dict) -> str:
    url = str(item.get("url") or "").strip().lower()
    if url:
        return f"{item.get('store_id', '')}|{url}"
    return f"{item.get('store_id', '')}|{str(item.get('title') or '').strip().lower()}|{item.get('price_pln')}"


def _merge_local_picks(local_data: dict | None, remote_data: dict | None, now: float | None = None) -> dict | None:
    if not isinstance(local_data, dict):
        return remote_data
    if not isinstance(remote_data, dict):
        return local_data
    now = now if now is not None else time.time()
    remote_default_ts = _parse_iso_ts(remote_data.get("generated_at"), now)
    out = dict(local_data)
    for section in ("active", "code_deals", "bundles", "near_miss"):
        by_key: dict[str, dict] = {}
        for item in (remote_data.get(section) or []):
            if not isinstance(item, dict):
                continue
            seen = float(item.get("_seen_at") or remote_default_ts)
            if now - seen <= REMOTE_PICK_TTL_S:
                copy = dict(item)
                copy["_seen_at"] = seen
                by_key[_pick_key(copy)] = copy
        for item in (local_data.get(section) or []):
            if not isinstance(item, dict):
                continue
            copy = dict(item)
            copy["_seen_at"] = now
            by_key[_pick_key(copy)] = copy
        items = list(by_key.values())
        items.sort(key=lambda d: float(d.get("profit_pln") or d.get("code_profit_pln") or 0), reverse=True)
        out[section] = items
    return out


def _merge_scanner_brain(local_data: dict | None, remote_data: dict | None) -> dict | None:
    if not isinstance(local_data, dict):
        return remote_data
    if not isinstance(remote_data, dict):
        return local_data
    l_tracked = int((local_data.get("summary") or {}).get("tracked_stores") or 0)
    r_tracked = int((remote_data.get("summary") or {}).get("tracked_stores") or 0)
    l_gold = int((local_data.get("summary") or {}).get("gold_stores") or 0)
    r_gold = int((remote_data.get("summary") or {}).get("gold_stores") or 0)
    # Jesli serwer z blokadami ma ubozszy obraz sklepow niz laptop, zachowaj bogatszy brain
    if (r_gold, r_tracked) > (l_gold, l_tracked):
        return remote_data
    return local_data


def merge_sync_file(fname: str, src_path: str, deploy_path: str, now: float | None = None) -> bool:
    """Laczy plik danych z SRC do DEPLOY bez nadpisywania swiezych danych z drugiej maszyny."""
    if not os.path.exists(src_path):
        return False
    if os.path.abspath(src_path) == os.path.abspath(deploy_path):
        return True
    local_data = _read_json(src_path)
    remote_data = _read_json(deploy_path)
    if fname == "vinted_prices.json":
        merged = _merge_vinted_prices(local_data, remote_data)
    elif fname == "sent_alerts.json":
        merged = _merge_sent_alerts(local_data, remote_data, now=now)
    elif fname == "local_picks.json":
        merged = _merge_local_picks(local_data, remote_data, now=now)
    elif fname == "scanner_brain.json":
        merged = _merge_scanner_brain(local_data, remote_data)
    else:
        merged = local_data
    if merged is None:
        shutil.copy2(src_path, deploy_path)
    else:
        _write_json(deploy_path, merged)
    return True


def _code_deal_key(d: dict) -> str:
    raw = f"code|{d.get('store_id','')}|{str(d.get('title','')).lower().strip()}|{d.get('promo_price_pln') or d.get('price_pln')}"
    return "code_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _filter_new_code_deals(code_deals: list[dict], sent_path: str) -> list[dict]:
    """Zwraca tylko nowe, zweryfikowane na Vinted okazje z aktywnym kodem (niezglaszane w ostatnich 7 dniach)."""
    verified = [d for d in (code_deals or []) if d.get("verified") and d.get("promo_code")]
    if not verified:
        return []
    now = time.time()
    cutoff = now - DEDUP_DAYS * 86400
    sent_map: dict[str, float] = {}
    if os.path.exists(sent_path):
        try:
            raw = json.load(open(sent_path, encoding="utf-8"))
            entries = raw.get("sent", raw) if isinstance(raw, dict) else {}
            if isinstance(entries, dict):
                sent_map = {str(k): float(v) for k, v in entries.items() if float(v or 0) >= cutoff}
        except Exception:
            sent_map = {}
    fresh = []
    dirty = False
    for d in verified:
        k = _code_deal_key(d)
        if k not in sent_map:
            fresh.append(d)
            sent_map[k] = now
            dirty = True
    if dirty:
        try:
            payload = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "sent": sent_map}
            _write_json(sent_path, payload)
        except Exception:
            pass
    return fresh


def main() -> int:
    t_total = time.perf_counter()
    # 1. Lokalny skan (laduje .env jesli istnieje, aktualizuje vinted_prices.json, local_picks.json i site)
    t_scan = time.perf_counter()
    scan_cmd = [sys.executable, os.path.join(SRC, "scripts", "run_local.py"), "--once"]
    if "--fast" in sys.argv:
        scan_cmd.append("--fast")
    scan_rc = subprocess.run(scan_cmd, cwd=SRC).returncode
    local_scan_s = round(time.perf_counter() - t_scan, 2)
    if scan_rc not in (0, 3):
        print(json.dumps({"ok": False, "stage": "local_scan", "rc": scan_rc}, ensure_ascii=False))
        return scan_rc

    deals_path = os.path.join(SRC, "data", "deals_local.json")
    sent_path = os.path.join(SRC, "data", "sent_alerts.json")
    summary = {}
    new_deals = []
    all_code_deals = []
    if os.path.exists(deals_path):
        try:
            with open(deals_path, encoding="utf-8") as f:
                data = json.load(f)
            summary = data.get("summary") or {}
            new_deals = data.get("deals") or []
            all_code_deals = data.get("code_deals") or []
        except Exception:
            pass

    new_code_deals = _filter_new_code_deals(all_code_deals, sent_path)

    # 2. Synchronizacja cennika, polskich okazji i wspolnej deduplikacji do C:\pv3-deploy -> GitHub
    t_git = time.perf_counter()
    pushed = False
    git_note = "brak zmian w cenniku"
    if os.path.isdir(os.path.join(DEPLOY, ".git")):
        pull = _run(["git", "pull", "--rebase", "origin", "main"], DEPLOY)
        if pull.returncode != 0:
            _run(["git", "rebase", "--abort"], DEPLOY)
            print(json.dumps({"ok": False, "stage": "git_pull", "err": (pull.stderr or pull.stdout)[-300:]}, ensure_ascii=False))
            return 2
        os.makedirs(os.path.join(DEPLOY, "data"), exist_ok=True)
        copied = []
        for fname in ("vinted_prices.json", "sent_alerts.json", "scanner_brain.json", "local_picks.json"):
            sp = os.path.join(SRC, "data", fname)
            dp = os.path.join(DEPLOY, "data", fname)
            if merge_sync_file(fname, sp, dp):
                copied.append(f"data/{fname}")
        if copied:
            _run(["git", "add"] + copied, DEPLOY)
            diff = _run(["git", "diff", "--cached", "--quiet"], DEPLOY)
            if diff.returncode != 0:
                pb_count = 0
                pb_file = os.path.join(SRC, "data", "vinted_prices.json")
                if os.path.exists(pb_file):
                    try:
                        with open(pb_file, encoding="utf-8") as f:
                            pb_count = int(json.load(f).get("count") or 0)
                    except Exception:
                        pass
                msg = f"v5: odswiezony cennik Vinted ({pb_count} modeli) i lokalne okazje PL [skip ci]\n\n{CO_AUTHOR}"
                cm = _run(["git", "commit", "-m", msg], DEPLOY)
                if cm.returncode != 0:
                    print(json.dumps({"ok": False, "stage": "git_commit", "err": (cm.stderr or cm.stdout)[-300:]}, ensure_ascii=False))
                    return 2
                last_err = ""
                for attempt in range(3):
                    pr = _run(["git", "pull", "--rebase", "origin", "main"], DEPLOY)
                    if pr.returncode != 0:
                        _run(["git", "rebase", "--abort"], DEPLOY)
                        last_err = (pr.stderr or pr.stdout)[-300:]
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    ps = _run(["git", "push", "origin", "HEAD:main"], DEPLOY)
                    if ps.returncode == 0:
                        pushed = True
                        git_note = f"wyslano cennik ({pb_count} modeli) i lokalne okazje PL"
                        break
                    last_err = (ps.stderr or ps.stdout)[-300:]
                    time.sleep(1.5 * (attempt + 1))
                if not pushed:
                    print(json.dumps({"ok": False, "stage": "git_push", "err": last_err}, ensure_ascii=False))
                    return 2
    else:
        git_note = f"brak repo git w {DEPLOY}"

    git_sync_s = round(time.perf_counter() - t_git, 2)
    total_s = round(time.perf_counter() - t_total, 2)
    out = {
        "ok": scan_rc == 0,
        "timings": {
            "total_s": total_s,
            "local_scan_s": local_scan_s,
            "git_sync_s": git_sync_s,
            "pipeline_stages": summary.get("timings") or {},
            "http_cache": summary.get("http_cache") or {},
        },
        "telegram_rc": scan_rc,
        "pushed": pushed,
        "git_note": git_note,
        "stores_ok": summary.get("stores_ok", 0),
        "vinted_enriched": summary.get("vinted_enriched", 0),
        "deals_count": len(new_deals),
        "new_code_deals_count": len(new_code_deals),
        "total_code_deals": len(all_code_deals),
        "bundles_count": summary.get("bundles", 0),
        "near_miss_count": summary.get("near_miss", 0),
        "deals": [
            {"title": d.get("title"), "store": d.get("store"), "profit_pln": d.get("profit_pln"), "url": d.get("url")}
            for d in new_deals[:5]
        ],
        "new_code_deals": [
            {
                "title": d.get("title"),
                "store": d.get("store"),
                "promo_code": d.get("promo_code"),
                "promo_price_pln": d.get("promo_price_pln"),
                "profit_pln": d.get("code_profit_pln") or d.get("profit_pln"),
                "url": d.get("url"),
            }
            for d in new_code_deals[:5]
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if scan_rc == 0 else scan_rc


if __name__ == "__main__":
    from run_v7 import main as run_v7
    raise SystemExit(run_v7(sync=True))
