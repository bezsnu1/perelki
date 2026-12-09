"""Lokalny runner v3 (Windows / Linux). Ten sam kod co chmura, inny config.
Uruchomienie:  python scripts/run_local.py --once
               python scripts/run_local.py --once --dry-run   (bez zapisu dedup)
Wymaga: pip install -r requirements.txt (raz). Python 3.10+.
Po skonczeniu mozna wylaczyc komputer - GitHub robi reszte sam.
"""
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    args = ["--mode", "local", "--out", os.path.join(BASE, "data"),
            "--site", os.path.join(BASE, "site")]
    if "--dry-run" in sys.argv:
        args.append("--dry-run")
    print("v3 local: wszystkie sklepy PL + Europa (jak chmura) + sklepy tylko z polskiego IP"
          " + weryfikacja Vinted. To potrwa ok. 10-20 minut.", flush=True)
    r = subprocess.run([sys.executable, "-m", "scanner"] + args, cwd=BASE)
    print("Koniec. Wyniki: data/deals_local.json, strona: site/index.html")
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
