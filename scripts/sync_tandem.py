"""Synchronizacja Darmowego Tandemu (uruchamiana przez rutyne OpenBot co 2 h):
1. Odpala lokalny skan w C:\perelki-v3 (sklepy PL+UE + Vinted PL Nowe P25).
2. Aktualizuje data/vinted_prices.json (cennik 24/7 dla chmury) i data/sent_alerts.json.
3. Kopiuje te dwa lekkie pliki do C:\pv3-deploy i wysyla na GitHub z [skip ci].
Nigdy nie wysyla .env ani baz .db.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPLOY = os.environ.get("PERELKI_DEPLOY_DIR", r"C:\pv3-deploy")
CO_AUTHOR = "Co-authored-by: OpenBot <335604065+openbotgit[bot]@users.noreply.github.com>"


def _run(cmd: list[str], cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def main() -> int:
    # 1. Lokalny skan (laduje .env jesli istnieje, aktualizuje vinted_prices.json i site)
    scan_rc = subprocess.run([sys.executable, os.path.join(SRC, "scripts", "run_local.py"), "--once"], cwd=SRC).returncode
    if scan_rc not in (0, 3):
        print(json.dumps({"ok": False, "stage": "local_scan", "rc": scan_rc}, ensure_ascii=False))
        return scan_rc

    deals_path = os.path.join(SRC, "data", "deals_local.json")
    summary = {}
    new_deals = []
    if os.path.exists(deals_path):
        try:
            with open(deals_path, encoding="utf-8") as f:
                data = json.load(f)
            summary = data.get("summary") or {}
            new_deals = data.get("deals") or []
        except Exception:
            pass

    # 2. Synchronizacja cennika i wspolnej deduplikacji do C:\pv3-deploy -> GitHub
    pushed = False
    git_note = "brak zmian w cenniku"
    if os.path.isdir(os.path.join(DEPLOY, ".git")):
        pull = _run(["git", "pull", "--rebase", "-X", "theirs", "origin", "main"], DEPLOY)
        if pull.returncode != 0:
            print(json.dumps({"ok": False, "stage": "git_pull", "err": (pull.stderr or pull.stdout)[-300:]}, ensure_ascii=False))
            return 2
        os.makedirs(os.path.join(DEPLOY, "data"), exist_ok=True)
        copied = []
        for fname in ("vinted_prices.json", "sent_alerts.json", "scanner_brain.json"):
            sp = os.path.join(SRC, "data", fname)
            dp = os.path.join(DEPLOY, "data", fname)
            if os.path.exists(sp):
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
                msg = f"v4: odswiezony cennik Vinted ({pb_count} modeli) [skip ci]\n\n{CO_AUTHOR}"
                cm = _run(["git", "commit", "-m", msg], DEPLOY)
                if cm.returncode != 0:
                    print(json.dumps({"ok": False, "stage": "git_commit", "err": (cm.stderr or cm.stdout)[-300:]}, ensure_ascii=False))
                    return 2
                for attempt in range(3):
                    pr = _run(["git", "pull", "--rebase", "-X", "theirs", "origin", "main"], DEPLOY)
                    ps = _run(["git", "push", "origin", "HEAD:main"], DEPLOY)
                    if pr.returncode == 0 and ps.returncode == 0:
                        pushed = True
                        git_note = f"wyslano cennik ({pb_count} modeli)"
                        break
                if not pushed:
                    print(json.dumps({"ok": False, "stage": "git_push", "err": (ps.stderr or ps.stdout)[-300:]}, ensure_ascii=False))
                    return 2
    else:
        git_note = "brak repo C:\pv3-deploy"

    out = {
        "ok": scan_rc == 0,
        "telegram_rc": scan_rc,
        "pushed": pushed,
        "git_note": git_note,
        "stores_ok": summary.get("stores_ok", 0),
        "vinted_enriched": summary.get("vinted_enriched", 0),
        "deals_count": len(new_deals),
        "bundles_count": summary.get("bundles", 0),
        "near_miss_count": summary.get("near_miss", 0),
        "deals": [{"title": d.get("title"), "store": d.get("store"), "profit_pln": d.get("profit_pln"), "url": d.get("url")} for d in new_deals[:5]],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if scan_rc == 0 else scan_rc


if __name__ == "__main__":
    raise SystemExit(main())
