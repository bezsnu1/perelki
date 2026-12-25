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
import random
import subprocess
import sys
import tempfile
import time

from datetime import datetime, timezone
import math

ROOT = Path(__file__).resolve().parents[1]
LENS, SHOPS = "data/lens_live.json", "data/store_prices.json"
TRAILER = "Co-authored-by: OpenBot <335604065+openbotgit[bot]@users.noreply.github.com>"
KEEP = 4 * 86400


def _ts_int(val) -> int:
    """Bezpiecznie parsuje timestamp (int/float/numeric str/ISO-8601) bez wyjatku."""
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


def git(root: Path, *args: str, data: bytes | None = None, env: dict | None = None, check: bool = True) -> str:
    proc = subprocess.run(["git", "-c", "user.name=Perelki", "-c", "user.email=bot@perelki.local", *args], cwd=root, input=data,
                          capture_output=True, timeout=120, env=dict(os.environ, GIT_TERMINAL_PROMPT="0", **(env or {})))
    if check and proc.returncode:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"Nie udal sie krok Git ({args[0]}): {err}" if err else "Nie udal sie krok Git: " + args[0])
    return proc.stdout.decode("utf-8", "replace") if not proc.returncode else ""


def _remote_blob_exists(root: Path, head: str, name: str) -> bool:
    listed = git(root, "ls-tree", "--name-only", head, "--", name, check=True).strip()
    return bool(listed)


def _read_remote_json_strict(root: Path, head: str, name: str) -> dict | None:
    """Czyta JSON ze zdalnego commita. Zwraca None tylko gdy plik faktycznie nie istnieje w commicie.

    Jesli plik istnieje, ale git show zawiedzie lub JSON jest uszkodzony — rzuca RuntimeError
    zamiast cicho zwracac {} i nadpisywac zdalne dane pustym slownikiem!
    """
    if not _remote_blob_exists(root, head, name):
        return None
    text = git(root, "show", f"{head}:{name}", check=True)
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise RuntimeError(f"Uszkodzony zdalny JSON {head}:{name}: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"Zdalny plik {head}:{name} nie jest obiektem JSON")
    return raw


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


def _has_price(rec: dict | None) -> bool:
    if not isinstance(rec, dict):
        return False
    return bool((rec.get("low") or 0) > 0 or (rec.get("median") or 0) > 0 or rec.get("cheapest_live") or rec.get("live_stores"))


def _age_key(rec: dict, now: int) -> tuple:
    """Rekord z cena wygrywa z pustym; cena znaleziona po kodzie produktu wygrywa ze zdjeciem, dalej liczy sie swiezosc."""
    priced = _has_price(rec)
    stamp = _ts_int(rec.get("stamp"))
    by_code = priced and rec.get("source") == "code" and bool(rec.get("live_stores")) and (now - stamp) < 3 * 86400
    return priced, by_code, stamp, max(_ts_int(rec.get("code_try")), _ts_int(rec.get("lens_try")))


def _merge_shop_entry(old: dict, rec: dict) -> dict:
    at_old, at_rec = _ts_int(old.get("at")), _ts_int(rec.get("at"))
    winner, loser = (rec, old) if at_rec > at_old else (old, rec)
    if at_rec == at_old and rec.get("ok") and not old.get("ok"):
        winner, loser = rec, old
    merged = dict(winner)
    if winner.get("ok") and loser.get("ok"):
        m = {}
        if isinstance(loser.get("m"), dict):
            m.update(loser["m"])
        if isinstance(winner.get("m"), dict):
            m.update(winner["m"])
        if m:
            merged["m"] = m
    return merged


def merge(name: str, theirs: dict, mine: dict, now: int | None = None) -> dict:
    """Suma obu plikow. Dla tego samego klucza zostaje lepszy zapis, a daty prob sa zachowane z obu."""
    now = _ts_int(now) if now is not None else int(time.time())
    out = dict(theirs)
    for key, rec in mine.items():
        old = out.get(key)
        if not old:
            out[key] = rec
        elif name == LENS:
            best = max((old, rec), key=lambda r: _age_key(r, now))
            tries = {k: max(_ts_int(old.get(k)), _ts_int(rec.get(k))) for k in ("code_try", "lens_try")}
            out[key] = dict(best, **{k: v for k, v in tries.items() if v})
        else:
            out[key] = _merge_shop_entry(old, rec)
    field = "stamp" if name == LENS else "at"
    return {k: v for k, v in out.items() if now - max(_ts_int(v.get(f)) for f in (field, "code_try", "lens_try")) <= KEEP}


def dump(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _write_atomic(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", delete=False, dir=path.parent, prefix=f".{path.name}.", suffix=".tmp") as tmp:
            tmp_name = tmp.name
            tmp.write(body)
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


def _is_non_retriable_push_error(stderr: str) -> bool:
    low = (stderr or "").lower()
    permanent_markers = (
        "authentication failed",
        "permission denied",
        "permission to ",
        "403",
        "protected branch",
        "repository not found",
        "invalid username or password",
        "gh006",
        "gh009",
        "gh013",
    )
    return any(m in low for m in permanent_markers)


def _commit_and_push_blobs(root: Path, head: str, blobs: dict[str, bytes], message: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="perelki-index-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git(root, "read-tree", head, env=env)
        for name, body in blobs.items():
            blob = git(root, "hash-object", "-w", "--stdin", data=body).strip()
            git(root, "update-index", "--add", "--cacheinfo", "100644," + blob + "," + name, env=env)
        tree = git(root, "write-tree", env=env).strip()
    commit = git(root, "commit-tree", tree, "-p", head, data=(message + "\n\n" + TRAILER + "\n").encode("utf-8")).strip()
    proc = subprocess.run(["git", "push", "-q", "origin", commit + ":refs/heads/main"], cwd=root, capture_output=True, timeout=120,
                          env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    return proc.returncode == 0, proc.stderr.decode("utf-8", "replace").strip()


def push(root: Path = ROOT, message: str = "Perełki · sprawdzone ceny", tries: int = 6) -> bool:
    """True, gdy cos wyslano. Przy wyscigu z inna maszyna sklada zapis od nowa na nowszej wersji."""
    mine = {name: read(root, name) for name in (LENS, SHOPS)}
    last_err = ""
    for i in range(tries):
        git(root, "fetch", "-q", "origin", "main")
        head = git(root, "rev-parse", "FETCH_HEAD").strip()
        merged = {}
        for name, own in mine.items():
            remote_raw = _read_remote_json_strict(root, head, name)
            theirs = {k: v for k, v in remote_raw.items() if isinstance(v, dict)} if remote_raw is not None else {}
            new = merge(name, theirs, own)
            if new and new != theirs:
                merged[name] = dump(new)
        if not merged:
            return False
        ok, err = _commit_and_push_blobs(root, head, merged, message)
        if ok:
            return True
        last_err = err
        if _is_non_retriable_push_error(err):
            raise RuntimeError(f"Staly blad git push: {err}")
        time.sleep(1.5 + 1.5 * i + random.uniform(0.2, 1.0))
    raise RuntimeError(f"Nie udalo sie wyslac cen po {tries} probach: {last_err}")


def push_feed(feed_path: Path | str, message: str = "Perełki · skan z GitHuba", root: Path = ROOT, tries: int = 6) -> bool:
    """Bezkonfliktowo publikuje pojedyncza migawke feedu (data/feeds7/*.json) na wierzch origin/main.

    Nie uzywa rebase w katalogu roboczym i nigdy nie nadpisuje nowszego stampu starszym.
    """
    src = Path(feed_path)
    if not src.is_absolute():
        src = root / src
    if not src.exists():
        return False
    raw = src.read_bytes()
    local_obj = json.loads(raw)
    if not isinstance(local_obj, dict) or local_obj.get("format") != 7:
        raise ValueError(f"Nieprawidlowy format feedu: {src}")
    local_stamp = _ts_int(local_obj.get("stamp"))
    try:
        rel = src.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        rel = "data/feeds7/" + src.name
    last_err = ""
    for i in range(tries):
        git(root, "fetch", "-q", "origin", "main")
        head = git(root, "rev-parse", "FETCH_HEAD").strip()
        remote_obj = _read_remote_json_strict(root, head, rel)
        if remote_obj is not None and _ts_int(remote_obj.get("stamp")) >= local_stamp:
            return False
        ok, err = _commit_and_push_blobs(root, head, {rel: raw}, message)
        if ok:
            return True
        last_err = err
        if _is_non_retriable_push_error(err):
            raise RuntimeError(f"Staly blad git push feedu: {err}")
        time.sleep(1.5 + 1.5 * i + random.uniform(0.2, 1.0))
    raise RuntimeError(f"Nie udalo sie wyslac feedu po {tries} probach: {last_err}")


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
            _write_atomic(root / name, body)
        raise
    for name, own in mine.items():
        theirs = read(root, name)
        new = merge(name, theirs, own)
        if new and new != theirs:
            _write_atomic(root / name, dump(new))
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pull", action="store_true")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--feed", default="", help="Sciezka do migawki feedu (data/feeds7/*.json) do bezkonfliktowej publikacji")
    ap.add_argument("--message", default="Perełki · sprawdzone ceny")
    args = ap.parse_args()
    out = {}
    if args.pull:
        out["pulled"] = pull()
    if args.feed:
        out["pushed_feed"] = push_feed(args.feed, message=args.message)
    if args.push:
        out["pushed"] = push(message=args.message)
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
