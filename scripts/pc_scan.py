"""Skan na komputerze bez udzialu AI. Wywoluje go co godzine skrypt sprawdzajacy rutyny OpenBot.

  python -B scripts/pc_scan.py --tick    startuje skan w tle, zaglada na strone i mowi, czy jest po co budzic asystenta
  python -B scripts/pc_scan.py --run     sam skan z wysylka migawki komputera (to startuje --tick)

Ostatnia linia --tick to {"wakeAgent": true|false}. Asystent wstaje tylko, gdy na stronie jest nowa sprawdzona okazja
(lista w data/runtime7/news.json) albo gdy skan sie psuje."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import engine7, http, valuation7

RUNTIME = ROOT / "data" / "runtime7"
STATE, LAST, NEWS = RUNTIME / "pc_scan_state.json", RUNTIME / "pc_scan_last.json", RUNTIME / "news.json"
SITE = "https://bezsnu1.github.io/perelki/data.json"
MAX_SCAN = 1800          # po tylu sekundach uznajemy, ze skan zawisl
REMEMBER = 7 * 86400
TELL_AGAIN = 6 * 3600    # o tej samej awarii mowimy najwyzej co 6 godzin


def load(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def worth_telling(d: dict) -> bool:
    if d.get("tier") != "verified" or d.get("brand") not in valuation7.HERO or d.get("shoe") or d.get("source_type") == "local":
        return False
    return (d.get("lens_profit") or 0) >= (35 if d.get("proof") == "code" else 50)


def pick_news(items: list[dict], seen: dict, now: int) -> tuple[list[dict], dict]:
    """Nowe okazje albo tansze o co najmniej 10%. Pierwsze uruchomienie tylko zapamietuje, co juz jest."""
    first = not seen
    seen = {k: v for k, v in seen.items() if now - v.get("at", 0) <= REMEMBER}
    fresh = []
    for d in items:
        if not worth_telling(d):
            continue
        old = seen.get(d["id"])
        if not old or d["price"] <= old["price"] * .9:
            fresh.append(d)
            seen[d["id"]] = dict(price=d["price"], at=now)
        else:
            old["at"] = now
    fresh.sort(key=lambda d: -(d.get("lens_profit") or 0))
    return ([] if first else fresh[:5]), seen


def problem(state: dict, last: dict, now: int) -> str:
    started, done = int(state.get("started") or 0), int(last.get("at") or 0)
    if started and done < started:
        return "Skan nie skonczyl sie w 30 minut" if now - started > MAX_SCAN else ""
    return "" if last.get("ok", True) else str(last.get("stage") or "Skan zakonczyl sie bledem")


def launch() -> None:
    cmd = [sys.executable, "-B", str(ROOT / "scripts" / "pc_scan.py"), "--run"]
    kw = dict(cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name != "nt":
        subprocess.Popen(cmd, start_new_session=True, **kw)
        return
    quiet = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(cmd, creationflags=quiet | 0x01000000, **kw)     # odlacz od zadania rodzica
    except OSError:
        subprocess.Popen(cmd, creationflags=quiet, **kw)


def tick(now: int | None = None, start=launch, fetch=None) -> dict:
    now = now or int(time.time())
    state, last = load(STATE), load(LAST)
    bad = problem(state, last, now)
    tell_bad = bool(bad) and now - int(state.get("told") or 0) > TELL_AGAIN
    news = []
    try:
        status, body = (fetch or (lambda: http.fetch(SITE, timeout=20, retries=1)))()[:2]
        if status == 200:
            data = json.loads(body)
            news, state["seen"] = pick_news(data.get("items") or [], state.get("seen") or {}, now)
    except Exception:
        pass                                    # strona chwilowo niedostepna: skan i tak startuje
    running = int(state.get("started") or 0) > int(last.get("at") or 0) and now - int(state.get("started") or 0) <= MAX_SCAN
    if not running:
        state["started"] = now
        start()
    if tell_bad:
        state["told"] = now
    if news or tell_bad:
        engine7.write_json(NEWS, dict(at=now, problem=bad if tell_bad else "", deals=news))
    engine7.write_json(STATE, state)
    return dict(news=len(news), problem=bad, started=not running, wakeAgent=bool(news or tell_bad))


def run_scan() -> int:
    start = time.time()
    out, rc, stage = "", 1, "Skan nie wystartowal"
    try:
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "run_v7.py"), "--node", "laptop", "--sync", "--once"],
                              cwd=ROOT, capture_output=True, timeout=MAX_SCAN - 60)
        out, rc = proc.stdout.decode("utf-8", "replace"), proc.returncode
        stage = {0: "", 2: "Zaden sklep nie odpowiedzial"}.get(rc, "Blad skanu albo wysylki na GitHuba")
    except subprocess.TimeoutExpired:
        stage = "Skan trwal za dlugo"
    except OSError:
        pass
    pushed = '"pushed": true' in out
    engine7.write_json(LAST, dict(ok=rc == 0, rc=rc, stage=stage, pushed=pushed, at=int(time.time()), seconds=round(time.time() - start)))
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    if args.run:
        return run_scan()
    try:
        res = tick()
    except Exception as e:                      # nie wiemy, co sie stalo: niech spojrzy asystent
        res = dict(problem=type(e).__name__, wakeAgent=True)
    print(json.dumps({k: v for k, v in res.items() if k != "wakeAgent"}, ensure_ascii=False))
    print(json.dumps({"wakeAgent": res["wakeAgent"]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
