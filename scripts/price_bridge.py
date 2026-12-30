"""Mostek miedzy przegladarka OpenBot a skanerem (Google po kodzie i Google Lens).

Dziala tylko na tym komputerze (127.0.0.1) i tylko pod losowym adresem, ktory sam wypisuje.
Przegladarka pobiera stad liste ofert i czytnik stron, a wyniki odsyla prosto do pliku.
Dzieki temu asystent AI niczego nie przepisuje recznie: mniej zuzytych tokenow i zero literowek w cenach.

  python -B scripts/price_bridge.py --pick 12 --push   wypisuje adres, czeka na wyniki, sprawdza sklepy i wysyla
  python -B scripts/price_bridge.py --check            samo odswiezenie sklepow, bez Google i bez AI
"""
from __future__ import annotations

import argparse
import http.server
import json
from pathlib import Path
import secrets
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import lens_live_helper, price_recheck, push_prices

MAX_BODY = 4_000_000
CAPTCHA_FILE = ROOT / "data" / "runtime7" / "captcha.json"
CAPTCHA_BREAK = 3 * 3600        # Google poprosil o potwierdzenie: nie obchodzimy tego, tylko robimy przerwe
RUNNER = """const BASE = '%s';
const ask = async (path, body) => {
  for (let n = 1; ; n++) {            // Google potrafi jeszcze sam przeladowac strone i przerwac przejscie
    try { await navigate(BASE + '/'); break; } catch (e) { if (n === 4) throw e; await sleep(1500); }
  }
  const post = body ? ", { method: 'POST', body: " + JSON.stringify(JSON.stringify(body)) + " }" : '';
  return await evaluate("fetch('" + path + "'" + post + ").then(r => r.json())");
};
const job = await ask('job');
let state = { saved: job.saved, left: job.items.length, stop: '' };
for (const it of job.items) {
  let r = null;
  try {
    await navigate(it.url);
    if (it.mode === 'lens') {
      for (let w = 0; w < 24; w++) {
        const ready = await evaluate(() => /\\/search|\\/sorry/.test(location.pathname) && document.readyState === 'complete' && /PLN\\s*\\d|\\d\\s*zł|W magazynie|captcha|nie jestem robotem/i.test(document.body?.innerText || ''));
        if (ready) break;
        await sleep(500);
      }
    }
    await sleep(it.mode === 'lens' ? 1400 : 1100);
    r = await evaluate('(() => {' + (it.mode === 'code' ? job.code_js : job.lens_js) + '; return ' + it.call + '; })()');
  } catch (e) { log(it.key, String(e).slice(0, 120)); }
  state = await ask('save', r && r.captcha ? { stop: 'captcha' } : r ? { out: { [it.key]: r } } : { skip: it.key });
  if (state.stop || !state.left) break;
  await sleep(1800);
}
return state;
"""


class Bridge:
    """Kazdy wynik zapisuje sie od razu. Gdy karta przegladarki padnie, ten sam skrypt uruchomiony jeszcze raz
    zaczyna od miejsca przerwania. Oferta, przy ktorej padla, idzie na koniec, a po drugim razie odpada do jutra."""

    def __init__(self, items: list[dict], batch: int):
        self.token = secrets.token_urlsafe(12)
        self.known = {it["key"]: it for it in items}
        self.queue, self.batch = list(self.known), batch
        self.open: list[str] = []            # wydane i jeszcze bez odpowiedzi
        self.lost: set[str] = set()
        self.results: dict[str, dict] = {}
        self.stop = ""
        self.finished = threading.Event()
        self.lock = threading.Lock()
        self.touched = time.monotonic()

    def _done(self, key: str) -> None:
        self.queue = [k for k in self.queue if k != key]
        self.open = [k for k in self.open if k != key]

    def _failed(self, key: str) -> None:
        if key not in self.queue:
            return
        self._done(key)
        if key in self.lost:
            it = self.known[key]             # pusty zapis: stara cena zostaje, a proba sie liczy
            self.results[key] = dict(source=it["mode"], count=0, brand=it["brand"], garment=it["garment"])
        else:
            self.lost.add(key)
            self.queue.append(key)

    def _state(self) -> dict:
        left = 0 if self.stop else len(self.queue)
        if not left:
            self.finished.set()
        return dict(saved=len(self.results), left=left, stop=self.stop)

    def job(self) -> dict:
        with self.lock:
            if self.open:                    # poprzednie uruchomienie urwalo sie na pierwszej nieoddanej ofercie
                self._failed(self.open[0])
            self.open = [] if self.stop else self.queue[:self.batch]
            items = []
            for key in self.open:
                it = self.known[key]
                args = ([it["sku"]] if it["mode"] == "code" else [it["brand"], it["domain"], False, it["garment"], it["sku"], it.get("title", "")])
                fn = "perelkiByCode" if it["mode"] == "code" else "extractPerelkiMarket"
                items.append(dict(key=key, mode=it["mode"], url=it["url"], call=fn + "(" + ",".join(json.dumps(a) for a in args) + ")"))
            state = self._state()
        read = lambda name: (ROOT / "scripts" / name).read_text(encoding="utf-8")
        return dict(items=items, saved=state["saved"], code_js=read("code_extractor.js"), lens_js=read("lens_extractor.js"))

    def save(self, payload: dict) -> dict:
        with self.lock:
            for key, rec in (payload.get("out") or {}).items():
                if key in self.known and isinstance(rec, dict):
                    self.results[key] = dict(rec, brand=self.known[key]["brand"], garment=self.known[key]["garment"])
                    self._done(key)
            if isinstance(payload.get("skip"), str):
                self._failed(payload["skip"])
            self.stop = self.stop or str(payload.get("stop") or "")
            return self._state()


def captcha_until(now: float | None = None) -> int:
    try:
        at = int(json.loads(CAPTCHA_FILE.read_text(encoding="utf-8")).get("at") or 0)
    except (OSError, ValueError, AttributeError):
        return 0
    return at + CAPTCHA_BREAK if at + CAPTCHA_BREAK > (now or time.time()) else 0


def make_handler(bridge: Bridge):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code: int, body: str, kind: str = "application/json"):
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _route(self) -> str:
            parts = self.path.split("?")[0].strip("/").split("/")
            if not secrets.compare_digest(parts[0], bridge.token):
                return ""
            bridge.touched = time.monotonic()
            return parts[1] if len(parts) > 1 else "home"

        def do_GET(self):
            route = self._route()
            if route == "home":
                self._send(200, "<!doctype html><title>Perełki · mostek cen</title><p>Mostek działa.</p>", "text/html")
            elif route == "job":
                self._send(200, json.dumps(bridge.job(), ensure_ascii=False))
            else:
                self._send(404, "{}")

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if self._route() != "save" or not 0 < size <= MAX_BODY:
                return self._send(404, "{}")
            try:
                payload = json.loads(self.rfile.read(size).decode("utf-8"))
            except ValueError:
                return self._send(400, "{}")
            self._send(200, json.dumps(bridge.save(payload if isinstance(payload, dict) else {})))
    return Handler


def check() -> bool:
    """Czesc bez AI i bez Google: odswieza ceny na znanych stronach sklepow, wysyla je i mowi, czy jest co szukac."""
    try:
        # krotko, bo rutyna czeka na ten skrypt; pelne odswiezenie robi GitHub co godzine
        report = price_recheck.run(15)
        report["pushed"] = push_prices.push(message="Perełki · odświeżone ceny w sklepach") if report["checked"] else False
        print(json.dumps(report, ensure_ascii=False), flush=True)
    except Exception as e:
        print(json.dumps({"problem": type(e).__name__}), flush=True)      # brak sieci: szukanie w Google i tak sprobuje
    if captcha_until():
        print(json.dumps({"note": "przerwa po pytaniu Google o potwierdzenie"}))
        return False
    return bool(lens_live_helper.pick_candidates(1))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="skrypt sprawdzajacy rutyny: konczy linia wakeAgent")
    ap.add_argument("--push", action="store_true", help="na koncu wyslij wyniki do repozytorium")
    ap.add_argument("--pick", type=int, default=12)
    ap.add_argument("--batch", type=int, default=6, help="ile ofert w jednym uruchomieniu skryptu (limit to 2 minuty)")
    ap.add_argument("--idle", type=int, default=420, help="po tylu sekundach ciszy koncz z tym, co jest")
    ap.add_argument("--no-store-check", action="store_true")
    args = ap.parse_args()
    if args.check:
        wake = check()
        print(json.dumps({"wakeAgent": wake}), flush=True)
        return 0
    wait = captcha_until()
    if wait:
        print(json.dumps({"queue": 0, "note": "Google poprosil o potwierdzenie, przerwa do " + time.strftime("%H:%M", time.localtime(wait))}), flush=True)
        return 0
    items = lens_live_helper.pick_candidates(args.pick)
    if not items:
        print(json.dumps({"queue": 0, "note": "nic do sprawdzenia"}), flush=True)
        return 0
    bridge = Bridge(items, args.batch)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(bridge))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/{bridge.token}"
    script = ROOT / "data" / "runtime7" / "bridge_script.js"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(RUNNER % base, encoding="utf-8")
    print(json.dumps({"queue": len(items), "runs": -(-len(items) // args.batch) + 3, "script": str(script), "base": base}), flush=True)
    while not bridge.finished.wait(2):
        if time.monotonic() - bridge.touched > args.idle:
            break
    time.sleep(0.5)
    server.shutdown()
    if bridge.stop == "captcha":
        CAPTCHA_FILE.write_text(json.dumps({"at": int(time.time())}), encoding="utf-8")
    merged = lens_live_helper.merge_results(json.dumps(bridge.results), check_stores=not args.no_store_check) if bridge.results else 0
    pushed = False
    if merged and args.push:
        try:
            pushed = push_prices.push(message=f"Perełki · {merged} ofert sprawdzonych w Google")
        except Exception as e:
            print(json.dumps({"push_problem": str(e)[:200]}, ensure_ascii=False), flush=True)    # wyniki zostaja na dysku
    status = lens_live_helper.coverage_status()
    status.pop("pending_sample", None)
    print(json.dumps({"merged": merged, "pushed": pushed, "stop": bridge.stop, **status}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
