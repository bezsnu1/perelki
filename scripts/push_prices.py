"""Bezpieczne wysylanie sprawdzonych cen do repozytorium, z kilku maszyn naraz i bez konfliktow.

  python -B scripts/push_prices.py --pull     pobiera najnowszy kod i ceny, zachowuje wyniki jeszcze niewyslane
  python -B scripts/push_prices.py --push     dokleja swoje wyniki do najnowszej wersji i wysyla

Wysyla WYLACZNIE dwa pliki z cenami. Nie rusza galezi, plikow roboczych ani niczyich zmian:
gotowy zapis powstaje obok (osobny indeks Gita) i trafia prosto na wierzch najnowszego main."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LENS, SHOPS = "data/lens_live.json", "data/store_prices.json"
TRAILER = "Co-authored-by: OpenBot <335604065+openbotgit[bot]@users.noreply.github.com>"
KEEP = 4 * 86400


def git(root: Path, *args: str, data: bytes | None = None, env: dict | None = None, check: bool = True) -> str:
    proc = subprocess.run(["git", "-c", "user.name=Perelki", "-c", "user.email=bot@perelki.local", *args], cwd=root, input=data,
                          capture_output=True, timeout=120, env=dict(os.environ, GIT_TERMINAL_PROMPT="0", **(env or {})))
    if check and proc.returncode:
        raise RuntimeError("Nie udal sie krok Git: " + args[0])
    return proc.stdout.decode("utf-8", "replace") if not proc.returncode else ""


def parse(text: str) -> dict:
    try:
        raw = json.loads(text)
    except ValueError:
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}


def read(root: Path, name: str) -> dict:
    try:
        return parse((root / name).read_text(encoding="utf-8"))
    except OSError:
        return {}


def _age_key(rec: dict) -> tuple:
    """Cena znaleziona po kodzie produktu wygrywa z cena ze zdjecia, dalej liczy sie swiezosc."""
    stamp = int(rec.get("stamp") or 0)
    by_code = rec.get("source") == "code" and bool(rec.get("live_stores")) and time.time() - stamp < 3 * 86400
    return by_code, stamp, max(int(rec.get("code_try") or 0), int(rec.get("lens_try") or 0))


def merge(name: str, theirs: dict, mine: dict, now: int | None = None) -> dict:
    """Suma obu plikow. Dla tego samego klucza zostaje lepszy zapis, a daty prob sa zachowane z obu."""
    now = now or int(time.time())
    out = dict(theirs)
    for key, rec in mine.items():
        old = out.get(key)
        if not old:
            out[key] = rec
        elif name == LENS:
            best = max((old, rec), key=_age_key)
            tries = {k: max(int(old.get(k) or 0), int(rec.get(k) or 0)) for k in ("code_try", "lens_try")}
            out[key] = dict(best, **{k: v for k, v in tries.items() if v})
        elif int(rec.get("at") or 0) > int(old.get("at") or 0):
            out[key] = rec
    field = "stamp" if name == LENS else "at"
    return {k: v for k, v in out.items() if now - max(int(v.get(f) or 0) for f in (field, "code_try", "lens_try")) <= KEEP}


def dump(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def push(root: Path = ROOT, message: str = "Perełki · sprawdzone ceny", tries: int = 4) -> bool:
    """True, gdy cos wyslano. Przy wyscigu z inna maszyna sklada zapis od nowa na nowszej wersji."""
    mine = {name: read(root, name) for name in (LENS, SHOPS)}
    for i in range(tries):
        git(root, "fetch", "-q", "origin", "main")
        head = git(root, "rev-parse", "FETCH_HEAD").strip()
        merged = {}
        for name, own in mine.items():
            theirs = parse(git(root, "show", head + ":" + name, check=False))
            new = merge(name, theirs, own)
            if new and new != theirs:
                merged[name] = dump(new)
        if not merged:
            return False
        with tempfile.TemporaryDirectory(prefix="perelki-index-") as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            git(root, "read-tree", head, env=env)
            for name, body in merged.items():
                blob = git(root, "hash-object", "-w", "--stdin", data=body).strip()
                git(root, "update-index", "--add", "--cacheinfo", "100644," + blob + "," + name, env=env)
            tree = git(root, "write-tree", env=env).strip()
        commit = git(root, "commit-tree", tree, "-p", head, data=(message + "\n\n" + TRAILER + "\n").encode("utf-8")).strip()
        proc = subprocess.run(["git", "push", "-q", "origin", commit + ":refs/heads/main"], cwd=root, capture_output=True, timeout=120,
                              env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        if not proc.returncode:
            return True
        time.sleep(2 + 2 * i)
    raise RuntimeError("Nie udalo sie wyslac cen po " + str(tries) + " probach")


def pull(root: Path = ROOT) -> bool:
    """Aktualizuje kod i ceny. Wyniki, ktorych poprzednio nie udalo sie wyslac, zostaja doklejone."""
    mine = {name: read(root, name) for name in (LENS, SHOPS)}
    kept = {name: (root / name).read_bytes() for name in mine if (root / name).exists()}
    try:
        for name in kept:
            if git(root, "ls-files", "--", name).strip():
                git(root, "checkout", "--", name)
            else:
                (root / name).unlink()           # nowy plik bylby przeszkoda, tresc jest w pamieci
        git(root, "pull", "-q", "--ff-only", "origin", "main")
    except Exception:
        for name, body in kept.items():
            (root / name).write_bytes(body)
        raise
    for name, own in mine.items():
        theirs = read(root, name)
        new = merge(name, theirs, own)
        if new and new != theirs:
            (root / name).write_bytes(dump(new))
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pull", action="store_true")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--message", default="Perełki · sprawdzone ceny")
    args = ap.parse_args()
    out = {}
    if args.pull:
        out["pulled"] = pull()
    if args.push:
        out["pushed"] = push(message=args.message)
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
