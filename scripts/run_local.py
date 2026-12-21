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


def load_env_file(path: str) -> list[str]:
    """Wczytaj KEY=VALUE z pliku .env (np. TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID).
    Plik jest w .gitignore - token nigdy nie trafia do repo."""
    loaded = []
    if not os.path.exists(path):
        return loaded
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v
                loaded.append(k)
    return loaded


def main():
    load_env_file(os.path.join(BASE, ".env"))
    if "TELEGRAM_BOT_TOKEN" in os.environ and "TELEGRAM_CHAT_ID" in os.environ:
        print("Telegram: wlaczony (alerty pojda do grupy).", flush=True)
    else:
        print("Telegram: wylaczony lokalnie - brak TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID w pliku .env.", flush=True)
    args =["--mode", "local", "--out", os.path.join(BASE, "data"),
            "--site", os.path.join(BASE, "site")]
    if "--dry-run" in sys.argv:
        args.append("--dry-run")
    if "--fast" in sys.argv:
        args.append("--fast")
    print("v3 local: wszystkie sklepy PL + Europa (jak chmura) + sklepy tylko z polskiego IP"
          " + weryfikacja Vinted. Odswieza cennik Vinted (Nowe P25 -> data/vinted_prices.json) i buduje Kokpit. Czas: ok. 2-4 min.", flush=True)
    r = subprocess.run([sys.executable, "-m", "scanner"] + args, cwd=BASE)
    print("Koniec. Wyniki: data/deals_local.json, strona: site/index.html")
    return r.returncode


if __name__ == "__main__":
    from run_v7 import main as run_v7
    raise SystemExit(run_v7(sync='--fast' in sys.argv and os.environ.get('PERELKI_SYNC_FAST')=='1'))
