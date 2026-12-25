"""Unified Multi-Store Resell Master Orchestrator CLI.

Runs all enabled store adapters from config/stores.json, tracks HealthMonitor metrics,
computes Cross-Store SKU Arbitrage enriched with Resell Profit & Liquidity Engine,
Size Curve (HOT/MID/BRICK), Anti-Trap Filter, and SkuPriceCache, writes JSON outputs,
and renders the Mobile-First Fast Flip, Health & Flip Portfolio Dashboard.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable

from scanner.sku_cache import SkuPriceCache, default_cache_path

from .adapters import build_adapters, load_stores_config, resolve_enabled_brands
from .arbitrage import find_cross_store_arbitrage
from .base import NormalizedOffer
from .health import HealthMonitor, utc_now_iso
from .http_client import RateLimitedHttpClient
from .pricing_bridge import check_circuit_breaker, run_price_diff, update_circuit_breaker


def _diff_lookup_key(source: str, sku: str, url: str = "") -> str:
    src = str(source or "unknown").strip().lower()
    norm_sku = "".join(ch for ch in str(sku or "").upper() if ch.isalnum())
    if norm_sku:
        return f"{src}|{norm_sku}"
    clean_url = str(url or "").strip().lower().split("?")[0].split("#")[0]
    return f"{src}|url:{clean_url}"


def run_scan(
    *,
    config_path: str | Path | None = None,
    store_ids: Iterable[str] | None = None,
    layers: Iterable[str] | None = None,
    enabled_brands: Iterable[str] | None = None,
    client: RateLimitedHttpClient | None = None,
    health_path: str | Path | None = None,
    output_path: str | Path | None = None,
    sku_cache_path: str | Path | None = None,
    use_sku_cache: bool = True,
    exclude_risky: bool = False,
    snapshots_path: str | Path | None = None,
    save_snapshots: bool = False,
    mark_missing_oos: bool = False,
    run_diff: bool = False,
    diff_now_ms: int | None = None,
    circuit_breaker_path: str | Path | None = None,
    save_circuit_breaker: bool = False,
    circuit_now_ms: int | None = None,
    circuit_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = load_stores_config(config_path)
    adapters = build_adapters(
        cfg,
        only_enabled=True,
        store_ids=store_ids,
        layers=layers,
        enabled_brands=enabled_brands,
    )
    env_rate_floor = int(os.environ["SCRAPER_DEFAULT_RATE_LIMIT_MS"]) if "SCRAPER_DEFAULT_RATE_LIMIT_MS" in os.environ else 0
    http_client = client or RateLimitedHttpClient(
        default_rate_limit_ms=int(os.environ.get("SCRAPER_DEFAULT_RATE_LIMIT_MS", "900")),
        min_rate_limit_ms=env_rate_floor,
        timeout_sec=float(os.environ.get("SCRAPER_TIMEOUT_SEC", "18")),
        max_retries=int(os.environ.get("SCRAPER_MAX_RETRIES", "3")),
    )
    health = HealthMonitor.from_file(health_path) if health_path else HealthMonitor()

    sku_cache = None
    if use_sku_cache:
        cache_p = Path(sku_cache_path) if sku_cache_path else default_cache_path(Path(__file__).resolve().parents[1])
        sku_cache = SkuPriceCache(cache_p) if cache_p.exists() else SkuPriceCache()

    # Anchor timestamp once per run so Circuit Breaker check & post-scan update stay consistent (no mid-scan drift!)
    import time as _time
    scan_now_ms = int(circuit_now_ms) if circuit_now_ms is not None else int(_time.time() * 1000)

    # Per-Store Circuit Breaker check: OPEN stores skip in 0 ms without blocking the other 42 stores
    cb_enabled = circuit_breaker_path is not None
    cb_plan = (
        check_circuit_breaker(
            [a.store_id for a in adapters],
            state_path=circuit_breaker_path,
            config=circuit_config,
            now_ms=scan_now_ms,
        )
        if cb_enabled
        else {"decisions": {}, "active": [a.store_id for a in adapters], "probes": [], "skipped": []}
    )
    cb_decisions = cb_plan.get("decisions") or {}
    mass_outage_canary_mode = bool((cb_plan.get("summary") or {}).get("massOutageDetected"))

    all_offers: list[NormalizedOffer] = []
    skipped_ids: set[str] = set()
    canary_budget = 2 if mass_outage_canary_mode else 0
    for adapter in adapters:
        dec = cb_decisions.get(adapter.store_id)
        is_canary_probe = False
        if cb_enabled and dec and not dec.get("allow", True):
            if canary_budget > 0:
                canary_budget -= 1
                is_canary_probe = True
            else:
                skipped_ids.add(adapter.store_id)
                health.record_circuit_skipped(
                    store_id=adapter.store_id,
                    store_name=adapter.store_name,
                    layer=adapter.layer,
                    decision=dec,
                )
                continue

        # Graceful degradation: HALF_OPEN / mass-outage canary probes use 1 URL & 0 retries; every store is crash-isolated
        orig_urls = adapter.urls
        probe_client = http_client
        is_probe = is_canary_probe or bool(cb_enabled and dec and dec.get("isProbe"))
        if is_probe:
            max_urls = max(1, int((dec or {}).get("probeMaxUrls") or 1))
            adapter.urls = orig_urls[:max_urls]
            probe_client = RateLimitedHttpClient(
                default_rate_limit_ms=http_client.default_rate_limit_ms,
                min_rate_limit_ms=http_client.min_rate_limit_ms,
                timeout_sec=min(http_client.timeout_sec, 10.0),
                max_retries=int((dec or {}).get("probeMaxRetries") or 0),
                transport=http_client._transport,
                sleep_fn=http_client._sleep,
                clock_fn=http_client._clock,
            )

        try:
            fetched = adapter.fetch_offers(probe_client, health_monitor=health)
            all_offers.extend(fetched)
        except Exception as exc:
            # Never allow 1 broken store to crash or stall the remaining 42 stores
            health.record(
                store_id=adapter.store_id,
                store_name=adapter.store_name,
                layer=adapter.layer,
                http_status=0,
                offers_count=0,
                error_type="parse_error",
                error_message=f"Adapter isolated exception: {type(exc).__name__}: {exc}",
                urls_checked=len(adapter.urls),
                urls_ok=0,
            )
        finally:
            adapter.urls = orig_urls

    # Persist & attach updated Per-Store Circuit Breaker state
    circuit_summary: dict[str, Any] = {
        "enabled": cb_enabled,
        "trackedStores": 0,
        "closed": len(adapters),
        "open": 0,
        "halfOpen": 0,
        "skippedThisRun": 0,
        "totalSkippedScans": 0,
        "massOutageDetected": False,
        "massOutageAborted": False,
        "openStores": [],
        "halfOpenStores": [],
    }
    if cb_enabled:
        outcomes = [rec.to_dict() for rec in health.records.values()]
        cb_res = update_circuit_breaker(
            outcomes,
            state_path=circuit_breaker_path,
            save_state=save_circuit_breaker,
            total_configured=len(cfg.get("stores") or []),
            config=circuit_config,
            now_ms=scan_now_ms,
        )
        for sid, upd_dec in (cb_res.get("updated") or {}).items():
            if sid in skipped_ids and upd_dec.get("state") != "open":
                continue
            health.attach_circuit_info(sid, upd_dec)
        circuit_summary = {
            "enabled": True,
            "skippedThisRun": len(skipped_ids),
            "massOutageAborted": bool(cb_res.get("massOutageAborted")),
            **(cb_res.get("summary") or {}),
        }

    arb_cfg = cfg.get("arbitrage") or {}
    arbitrage = find_cross_store_arbitrage(
        all_offers,
        min_peer_stores=int(arb_cfg.get("minPeerStores", 1)),
        retail_benchmark_factor=float(arb_cfg.get("retailBenchmarkFactor", 0.85)),
        resale_fee_pct=float(arb_cfg.get("resaleFeePct", 0.12)),
        min_net_profit_pln=float(arb_cfg.get("minNetProfitPLN", 80.0)),
        min_roi_pct=float(arb_cfg.get("minRoiPct", 20.0)),
        min_price_gap_pct=float(arb_cfg.get("minPriceGapPct", 22.0)),
        sku_cache=sku_cache,
        exclude_risky=exclude_risky,
    )

    arbitrage_dicts = [a.to_dict() for a in arbitrage]
    offer_dicts = [o.to_dict() for o in all_offers]

    # Price-Drop (>=25% / PRICE_ERROR) & HOT Size Restock Diff Engine integration
    arb_by_key = {
        _diff_lookup_key(a.get("source", ""), a.get("sku", ""), a.get("url", "")): a
        for a in arbitrage_dicts
    }
    price_diff: dict[str, Any] = {
        "generatedAt": utc_now_iso(),
        "summary": {
            "scannedOffers": len(offer_dicts),
            "trackedTotal": 0,
            "totalEvents": 0,
            "priceErrors": 0,
            "sharpDrops24h": 0,
            "hotSizeRestocks": 0,
            "newDropDeals": 0,
            "p0CriticalCount": 0,
            "p1HighCount": 0,
            "sniperQueueCount": 0,
        },
        "events": [],
        "sniperQueue": [],
    }

    if snapshots_path or run_diff:
        diff_inputs: list[dict[str, Any]] = []
        for od in offer_dicts:
            k = _diff_lookup_key(od.get("source", ""), od.get("sku", ""), od.get("url", ""))
            enriched = dict(od)
            matched_arb = arb_by_key.get(k)
            if matched_arb:
                enriched["marketMedianPLN"] = matched_arb.get("marketMedianPLN") or enriched.get("originalPricePLN") or 0
                enriched["resellScore"] = matched_arb.get("resellScore", 0)
                enriched["antiFakeBlocked"] = matched_arb.get("antiFakeBlocked", False)
                enriched["antiFakeRiskScore"] = matched_arb.get("antiFakeRiskScore", 0)
                enriched["antiFakeVerdict"] = matched_arb.get("antiFakeVerdict", "SAFE")
                enriched["antiFakeScore"] = matched_arb.get("antiFakeScore", 100)
                enriched["bestPlatform"] = matched_arb.get("bestPlatform", "")
                enriched["bestPlatformLabel"] = matched_arb.get("bestPlatformLabel", "")
                enriched["bestNetProfitPLN"] = matched_arb.get("bestNetProfitPLN")
                enriched["bestRoiPct"] = matched_arb.get("bestRoiPct")
                enriched["isRisky"] = matched_arb.get("isRisky", False)
            diff_inputs.append(enriched)

        price_diff = run_price_diff(
            diff_inputs,
            snapshots_path=snapshots_path,
            save_snapshots=save_snapshots,
            mark_missing_oos=mark_missing_oos,
            now_ms=diff_now_ms,
        )

        # Propagate Anti-Fake / Optimal Platform guards into sniperQueue & map events onto deals/offers
        diff_by_key: dict[str, dict[str, Any]] = {}
        for sq in price_diff.get("sniperQueue") or []:
            sq_key = _diff_lookup_key(sq.get("source", ""), sq.get("sku", ""), sq.get("url", ""))
            matched_arb = arb_by_key.get(sq_key)
            if matched_arb:
                sq["antiFakeBlocked"] = bool(matched_arb.get("antiFakeBlocked"))
                sq["antiFakeRiskScore"] = matched_arb.get("antiFakeRiskScore", 0)
                sq["antiFakeVerdict"] = matched_arb.get("antiFakeVerdict", "SAFE")
                sq["antiFakeScore"] = matched_arb.get("antiFakeScore", 100)
                sq["isRisky"] = bool(matched_arb.get("isRisky"))
                if matched_arb.get("bestPlatformLabel"):
                    sq["bestPlatform"] = matched_arb.get("bestPlatform", "")
                    sq["bestPlatformLabel"] = matched_arb.get("bestPlatformLabel", "")
                if matched_arb.get("bestNetProfitPLN") is not None:
                    sq["bestNetProfitPLN"] = matched_arb.get("bestNetProfitPLN")
                    sq["bestRoiPct"] = matched_arb.get("bestRoiPct")
            diff_by_key[sq_key] = sq

        events_by_key: dict[str, list[dict[str, Any]]] = {}
        for ev in price_diff.get("events") or []:
            ek = _diff_lookup_key(ev.get("source", ""), ev.get("sku", ""), ev.get("url", ""))
            events_by_key.setdefault(ek, []).append(ev)

        for target_list in (arbitrage_dicts, offer_dicts):
            for rec in target_list:
                rk = _diff_lookup_key(rec.get("source", ""), rec.get("sku", ""), rec.get("url", ""))
                sq = diff_by_key.get(rk)
                evs = events_by_key.get(rk) or []
                if sq or evs:
                    primary_ev = evs[0] if evs else {}
                    drop_ev = next((e for e in evs if e.get("eventType") in ("PRICE_ERROR", "SHARP_DROP_24H")), None)
                    restock_ev = next((e for e in evs if e.get("eventType") == "HOT_SIZE_RESTOCK"), None)
                    rec["diffEventType"] = (sq or primary_ev).get("diffEventType") or primary_ev.get("eventType") or ""
                    rec["diffEventTypes"] = (sq or {}).get("diffEventTypes") or [e.get("eventType") for e in evs if e.get("eventType")]
                    rec["sniperPriority"] = (sq or primary_ev).get("sniperPriority") or primary_ev.get("priority") or ""
                    rec["sniperTag"] = (sq or primary_ev).get("sniperTag") or primary_ev.get("sniperTag") or ""
                    rec["priceDrop24hPct"] = float((drop_ev or {}).get("dropPct24h") or (sq or {}).get("priceDrop24hPct") or 0)
                    rec["priceDrop24hPLN"] = float((drop_ev or {}).get("dropPln24h") or 0)
                    rec["restockedHotSizes"] = list((restock_ev or {}).get("restockedHotSizes") or (sq or {}).get("restockedHotSizes") or [])
                    rec["diffSummaryPl"] = str(primary_ev.get("summaryPl") or (sq or {}).get("diffSummaryPl") or "")

    health_summary = health.summary()
    diff_sum = price_diff.get("summary") or {}
    resell_stats = {
        "topGems": sum(1 for a in arbitrage if not a.isRisky and not a.antiFakeBlocked and a.resellScore >= 65 and a.netProfitPLN >= 80),
        "hotSizes": sum(1 for a in arbitrage if a.sizeTier == "HOT" and not a.isRisky),
        "brickOnly": sum(1 for a in arbitrage if a.sizeTier == "BRICK"),
        "riskyBlocked": sum(1 for a in arbitrage if a.isRisky),
        "antiFakeBlocked": sum(1 for a in arbitrage if a.antiFakeBlocked),
        "antiFakeCaution": sum(1 for a in arbitrage if a.antiFakeVerdict == "CAUTION"),
        "skuCacheHits": sum(1 for a in arbitrage if a.skuCacheUsed),
        "benchmarkHits": sum(1 for a in arbitrage if a.benchmarkMatch is not None),
        "priceErrors": int(diff_sum.get("priceErrors", 0)),
        "sharpDrops24h": int(diff_sum.get("sharpDrops24h", 0)),
        "hotSizeRestocks": int(diff_sum.get("hotSizeRestocks", 0)),
        "newDropDeals": int(diff_sum.get("newDropDeals", 0)),
        "p0CriticalDiffs": int(diff_sum.get("p0CriticalCount", 0)),
        "circuitOpenStores": int(circuit_summary.get("open", 0)),
        "circuitSkippedThisRun": int(circuit_summary.get("skippedThisRun", 0)),
    }

    snapshot = {
        "version": "6.0.0",
        "generatedAt": utc_now_iso(),
        "enabledBrands": resolve_enabled_brands(cfg, override_brands=enabled_brands),
        "storesConfigured": len(cfg.get("stores") or []),
        "storesScanned": len(adapters),
        "offersCount": len(all_offers),
        "arbitrageCount": len(arbitrage),
        "resellStats": resell_stats,
        "arbitrage": arbitrage_dicts,
        "offers": offer_dicts,
        "priceDiff": price_diff,
        "circuitBreaker": circuit_summary,
        "health": health_summary,
    }

    if health_path:
        health.save(health_path)
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(snapshot, ensure_ascii=False, indent=2)
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=out.parent,
                prefix=f".{out.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = fh.name
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, out)
            tmp_path = None
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Perelki Unified Resell Master Scanner (43 Stores + Circuit Breaker)")
    parser.add_argument("--config", default="config/stores.json", help="Path to stores.json config")
    parser.add_argument("--stores", default="", help="Comma-separated store IDs to run")
    parser.add_argument("--layers", default="", help="Comma-separated layers (pl_retail,eu_retail,pl_resale)")
    parser.add_argument("--brands", default="", help="Comma-separated brands override")
    parser.add_argument("--output", default="data/multistore_deals.json", help="Deals & arbitrage output JSON")
    parser.add_argument("--health", default="data/store_health.json", help="Health monitor output JSON")
    parser.add_argument("--sku-cache", default="", help="Path to sku_price_cache.json")
    parser.add_argument("--snapshots", default="data/price_snapshots.json", help="Path to price_snapshots.json for Price-Drop & Restock diff")
    parser.add_argument("--save-snapshots", action="store_true", help="Persist updated price_snapshots.json after diff")
    parser.add_argument("--mark-missing-oos", action="store_true", help="Mark missing offers in scanned stores as OOS for restock detection")
    parser.add_argument("--circuit-breaker", default="data/circuit_breaker.json", help="Path to circuit_breaker.json state file")
    parser.add_argument("--save-circuit-breaker", action="store_true", help="Persist updated circuit_breaker.json state after scan")
    parser.add_argument("--no-circuit-breaker", action="store_true", help="Disable Per-Store Circuit Breaker checks for this run")
    parser.add_argument("--exclude-risky", action="store_true", help="Exclude risky/anti-trap flagged arbitrage deals")
    parser.add_argument("--html", default="", help="Optional output dir for Mobile-First Fast Flip & Portfolio Dashboard")
    parser.add_argument("--portfolio", default="", help="Optional flip_portfolio.json path to embed in Dashboard")
    args = parser.parse_args(argv)

    store_ids = [s.strip() for s in args.stores.split(",") if s.strip()] or None
    layers = [l.strip() for l in args.layers.split(",") if l.strip()] or None
    brands = [b.strip() for b in args.brands.split(",") if b.strip()] or None

    cb_path = None if args.no_circuit_breaker else (args.circuit_breaker or None)
    snapshot = run_scan(
        config_path=args.config,
        store_ids=store_ids,
        layers=layers,
        enabled_brands=brands,
        health_path=args.health,
        output_path=args.output,
        sku_cache_path=args.sku_cache or None,
        exclude_risky=args.exclude_risky,
        snapshots_path=args.snapshots or None,
        save_snapshots=args.save_snapshots,
        mark_missing_oos=args.mark_missing_oos,
        run_diff=bool(args.snapshots),
        circuit_breaker_path=cb_path,
        save_circuit_breaker=args.save_circuit_breaker,
    )
    if args.html:
        from .dashboard import render_dashboard
        render_dashboard(snapshot, args.html, portfolio_path=args.portfolio or None)

    rs = snapshot["resellStats"]
    print(
        f"Scan complete: {snapshot['storesScanned']} stores | "
        f"{snapshot['offersCount']} offers | "
        f"{snapshot['arbitrageCount']} arbitrage deals (TopGems:{rs['topGems']}, Risky:{rs['riskyBlocked']}, FakeBlk:{rs['antiFakeBlocked']}) | "
        f"diff Err:{rs['priceErrors']} Drop24h:{rs['sharpDrops24h']} Restock:{rs['hotSizeRestocks']} | "
        f"circuit Open:{rs['circuitOpenStores']} Skipped:{rs['circuitSkippedThisRun']} | "
        f"health G:{snapshot['health']['green']} Y:{snapshot['health']['yellow']} R:{snapshot['health']['red']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
