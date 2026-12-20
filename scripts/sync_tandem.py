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


def _run(cmd: list[str], cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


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
            with open(sent_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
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
        pull = _run(["git", "pull", "--rebase", "-X", "theirs", "origin", "main"], DEPLOY)
        if pull.returncode != 0:
            print(json.dumps({"ok": False, "stage": "git_pull", "err": (pull.stderr or pull.stdout)[-300:]}, ensure_ascii=False))
            return 2
        os.makedirs(os.path.join(DEPLOY, "data"), exist_ok=True)
        copied = []
        same_repo = os.path.abspath(DEPLOY) == os.path.abspath(SRC)
        for fname in ("vinted_prices.json", "sent_alerts.json", "scanner_brain.json", "local_picks.json"):
            sp = os.path.join(SRC, "data", fname)
            dp = os.path.join(DEPLOY, "data", fname)
            if os.path.exists(sp):
                if not same_repo:
                    shutil.copy2(sp, dp)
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
                for attempt in range(3):
                    pr = _run(["git", "pull", "--rebase", "-X", "theirs", "origin", "main"], DEPLOY)
                    ps = _run(["git", "push", "origin", "HEAD:main"], DEPLOY)
                    if pr.returncode == 0 and ps.returncode == 0:
                        pushed = True
                        git_note = f"wyslano cennik ({pb_count} modeli) i lokalne okazje PL"
                        break
                if not pushed:
                    print(json.dumps({"ok": False, "stage": "git_push", "err": (ps.stderr or ps.stdout)[-300:]}, ensure_ascii=False))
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
    raise SystemExit(main())
