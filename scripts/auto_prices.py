"""Bounded local Google price checks for a full laptop scan. No login or CAPTCHA handling."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import subprocess
import time
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import lens_live_helper as helper, price_bridge as bridge, lens_merchants
from scanner import engine7, match7, valuation7

CACHE = ROOT / "data/runtime7/auto_prices.json"
# Treat third-party snippets as previews even when the primary catalogue is unavailable.
BOUTIQUES = ("sneakersnstuff.com", "afew-store.com", "asphaltgold.com", "overkillshop.com",
             "nakedcph.com", "kith.com", "slamjam.com", "43einhalb.com")


def allowed(job):
    try:
        p = urlsplit(job["url"])
        if p.scheme != "https" or job.get("source_type") != "store":
            return False
        if job["mode"] == "code":
            return p.netloc == "www.google.com" and p.path == "/search"
        if p.netloc != "lens.google.com" or p.path != "/uploadbyurl":
            return False
        image = urlsplit(parse_qs(p.query).get("url", [""])[0])
        return (image.scheme == "https" and not image.username and not image.password
                and image.port is None and bool(re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", image.hostname or ""))
                and not (image.hostname or "").endswith((".internal", ".local", ".localhost"))
                and not re.search(r"auth|token|key|sign|session|secret", image.query, re.I))
    except (ValueError, KeyError):
        return False


def preview(job, raw, now):
    """Keep only public fields. Merchant checks run separately on allowed routes."""
    if job["mode"] == "code":
        shops = {}
        for x in raw.get("matched_urls") or []:
            try:
                p = urlsplit(x["url"])
                host = (p.hostname or "").removeprefix("www.")
                price = float(x["lens_price"])
            except (ValueError, KeyError, TypeError):
                continue
            if (not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host) or p.scheme != "https"
                    or p.netloc != p.hostname or p.fragment or not 15 <= price <= 5000 or x.get("gone")
                    or not re.fullmatch(r"/[a-zA-Z0-9._%/-]+", p.path)
                    or not match7.has_code(job["brand"], job["sku"], match7.url_text(p.path))
                    or valuation7.seller(host) == valuation7.seller(job["domain"])
                    or match7.second_hand(host)):
                continue
            url = "https://" + p.netloc + p.path
            if not valuation7.sells_in_poland(url) and not any(host == h or host.endswith("."+h) for h in BOUTIQUES):
                continue
            if host not in shops or price < shops[host]["price"]:
                shops[host] = dict(store=host, url=url, price=price, live=False, at=now, code=job["sku"], auto=True)
        return dict(source="code", live_stores=list(shops.values())[:8], count=len(shops))
    shops = {}
    for x in raw.get("stores") or []:
        label, price = str(x.get("store", "")).strip(), x.get("price")
        if (not re.fullmatch(r"[\w .&'’-]{2,52}", label) or not isinstance(price, (float, int))
                or not 15 <= price <= 2500):
            continue
        key = re.sub(r"\W", "", re.sub(r"\.(?:com|pl|eu|de)$", "", label.lower()))
        own = re.sub(r"\W", "", valuation7.seller(job["domain"]).split(".")[0])
        if key and key not in (own, "sklep", "google", "vinted", "olx") and (key not in shops or price < shops[key]["price"]):
            shops[key] = dict(store=label, price=price, trusted=x.get("trusted") is True)
    rows = sorted(shops.values(), key=lambda x: x["price"])[:12]
    n = len(rows)
    rec = dict(source="lens", stores=rows, count=n, confidence="low")
    if n:
        trusted = [x["price"] for x in rows if x["trusted"]]
        rec.update(trusted_count=len(trusted))
        if trusted:
            rec.update(trusted_p25=trusted[len(trusted)//4], trusted_med=trusted[(len(trusted)-1)//2])
        rec.update(low=rows[0]["price"], p25=rows[n//4]["price"], median=rows[(n-1)//2]["price"])
        if (n >= 3 and sum(x["trusted"] for x in rows) >= 2 and rec["median"] <= rec["low"] * 1.8
                and raw.get("confidence") in ("high", "medium")):
            rec["confidence"] = "medium"
    if re.fullmatch(r"[a-zA-Z0-9-]{5,24}", str(raw.get("sku") or "")):
        rec.update(sku=raw["sku"], sku_votes=int(raw.get("sku_votes") or 0))
    return rec


def is_consent(url, body):
    p = urlsplit(url)
    return (p.hostname == "consent.google.com"
            or bool(re.search(r"before you continue to Google|zanim przejdziesz do Google", body or "", re.I)))


def blocked(url, status, body):
    p = urlsplit(url)
    return (p.hostname not in ("www.google.com", "lens.google.com", "www.google.pl", "google.com")
            or p.path.startswith("/sorry") or status in (401, 403, 429)
            or is_consent(url, body)
            or bool(re.search(r"captcha|nietypowy ruch|unusual traffic|nie jestem robotem", body, re.I)))


def batch(candidates, limit):
    """Preserve priority, reserving one slot for each available search mode."""
    eligible = [x for x in candidates if allowed(x)]
    jobs = eligible[:max(0, min(limit, 5))]
    if len(jobs) > 1 and len({j["mode"] for j in jobs}) == 1:
        other = next((x for x in eligible if x["mode"] != jobs[0]["mode"]), None)
        if other:
            jobs[-1] = other
    return jobs


def scan(limit=3, dry=False):
    wait = bridge.captcha_until()
    if wait and not dry:
        return dict(status="cooldown", until=wait, checked=0)
    jobs = batch(helper.pick_candidates(36), limit)
    if dry or not jobs:
        return dict(status="dry" if dry else "empty", queued=len(jobs), photos=sum(j["mode"] == "lens" for j in jobs), checked=0)
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
    records = helper._load_lens(CACHE, int(time.time()))
    visited = set()
    result = dict(status="ok", checked=0, priced=0, lens_checked=0, direct=0, exact=0)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, **({"channel": "chrome"} if sys.platform == "win32" else {}))
        try:
            page = browser.new_page(locale="pl-PL")
            page.set_default_timeout(12000)
            # Do not navigate to a merchant, an ad or a login flow.
            page.route("**/*", lambda r: r.abort() if r.request.is_navigation_request()
                       and urlsplit(r.request.url).hostname not in ("www.google.com", "lens.google.com",
                          "www.google.pl", "google.com", "consent.google.com")
                       else r.continue_())
            for job in jobs:
                if result["checked"]:
                    time.sleep(4)
                task = bridge.Bridge([job], 1).job()
                response = page.goto(job["url"], wait_until="domcontentloaded")
                try:
                    page.wait_for_function("""() => /captcha|unusual traffic|nietypowy ruch|Dopasowania wizualne|Visual matches|Dokładne dopasowania|Exact matches|zł|PLN/i.test(document.body?.innerText || '')""", timeout=5500)
                except PlaywrightTimeout:
                    pass
                page.wait_for_timeout(1000)
                body_text = page.locator("body").inner_text()
                hit = blocked(page.url, response.status if response else 0, body_text)
                if not hit and (response is None or response.status != 200):
                    result.update(status="unavailable")
                    break
                js = task[job["mode"]+"_js"]
                raw = {} if hit else page.evaluate("()=>{" + js + ";return " + task["items"][0]["call"] + "}") or {}
                if not hit and job["mode"] == "lens" and not raw.get("captcha") and not raw.get("count") and not raw.get("matched_urls"):
                    result.update(status="no_visual_results")
                    break
                now = int(time.time())
                if hit or raw.get("captcha"):
                    if hit and not raw.get("captcha") and is_consent(page.url, body_text) and (not response or response.status not in (401, 403, 429)):
                        result.update(status="consent")
                    else:
                        engine7.write_json(bridge.CAPTCHA_FILE, {"at": now})
                        result.update(status="cooldown", until=now + bridge.CAPTCHA_BREAK)
                    break
                key = job["key"]
                rec = lens_merchants.enrich(job, raw, preview(job, raw, now), visited)
                result["lens_checked"] += int(job["mode"] == "lens")
                live = [x for x in rec.get("live_stores") or [] if x.get("live")]
                result["direct"] += len(live)
                result["exact"] += sum(x["match"] == "exact" for x in live)
                observation = helper.merge_record(None, rec, now)
                engine7.merge_previews(records, {key: observation}, now)
                engine7.write_json(CACHE, records)
                result["checked"] += 1
                result["priced"] += int(bool(rec["count"] or live))
        finally:
            browser.close()
    if result["status"] == "ok" and not result["priced"]:
        result["status"] = "no_prices"
    return result


def run(limit=3, dry=False):
    try:
        return scan(limit, dry)
    except ImportError:
        # Keep browser dependencies local. Never install packages during a scan.
        python = ROOT / "data/runtime7/lens-env/Scripts/python.exe"
        if sys.platform == "win32" and python.is_file() and Path(sys.executable).resolve() != python.resolve():
            try:
                args = [str(python), "-B", str(Path(__file__).resolve()), "--limit", str(limit)]
                proc = subprocess.run(args + (["--dry-run"] if dry else []), cwd=ROOT, timeout=100,
                                      capture_output=True, check=True)
                return json.loads(proc.stdout)
            except (subprocess.SubprocessError, OSError, ValueError):
                return dict(status="browser_error")
        return dict(status="playwright_missing")
    except Exception as exc:
        # A browser failure must not discard the store scan or expose query URLs.
        return dict(status="error", reason=type(exc).__name__)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=3)
    args = ap.parse_args()
    print(json.dumps(run(args.limit, args.dry_run)))
