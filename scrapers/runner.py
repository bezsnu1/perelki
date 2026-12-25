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
from pathlib import Path
from typing import Any, Iterable

from scanner.sku_cache import SkuPriceCache, default_cache_path

from .adapters import build_adapters, load_stores_config, resolve_enabled_brands
from .arbitrage import find_cross_store_arbitrage
from .base import NormalizedOffer
from .health import HealthMonitor, utc_now_iso
from .http_client import RateLimitedHttpClient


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
) -> dict[str, Any]:
    cfg = load_stores_config(config_path)
    adapters = build_adapters(
        cfg,
        only_enabled=True,
        store_ids=store_ids,
        layers=layers,
        enabled_brands=enabled_brands,
    )
    http_client = client or RateLimitedHttpClient(
        default_rate_limit_ms=int(os.environ.get("SCRAPER_DEFAULT_RATE_LIMIT_MS", "900")),
        timeout_sec=float(os.environ.get("SCRAPER_TIMEOUT_SEC", "18")),
        max_retries=int(os.environ.get("SCRAPER_MAX_RETRIES", "3")),
    )
    health = HealthMonitor.from_file(health_path) if health_path else HealthMonitor()

    sku_cache = None
    if use_sku_cache:
        cache_p = Path(sku_cache_path) if sku_cache_path else default_cache_path(Path(__file__).resolve().parents[1])
        sku_cache = SkuPriceCache(cache_p) if cache_p.exists() else SkuPriceCache()

    all_offers: list[NormalizedOffer] = []
    for adapter in adapters:
        all_offers.extend(adapter.fetch_offers(http_client, health_monitor=health))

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

    health_summary = health.summary()
    resell_stats = {
        "topGems": sum(1 for a in arbitrage if not a.isRisky and not a.antiFakeBlocked and a.resellScore >= 65 and a.netProfitPLN >= 80),
        "hotSizes": sum(1 for a in arbitrage if a.sizeTier == "HOT" and not a.isRisky),
        "brickOnly": sum(1 for a in arbitrage if a.sizeTier == "BRICK"),
        "riskyBlocked": sum(1 for a in arbitrage if a.isRisky),
        "antiFakeBlocked": sum(1 for a in arbitrage if a.antiFakeBlocked),
        "antiFakeCaution": sum(1 for a in arbitrage if a.antiFakeVerdict == "CAUTION"),
        "skuCacheHits": sum(1 for a in arbitrage if a.skuCacheUsed),
        "benchmarkHits": sum(1 for a in arbitrage if a.benchmarkMatch is not None),
    }

    snapshot = {
        "version": "4.0.0",
        "generatedAt": utc_now_iso(),
        "enabledBrands": resolve_enabled_brands(cfg, override_brands=enabled_brands),
        "storesConfigured": len(cfg.get("stores") or []),
        "storesScanned": len(adapters),
        "offersCount": len(all_offers),
        "arbitrageCount": len(arbitrage),
        "resellStats": resell_stats,
        "arbitrage": [a.to_dict() for a in arbitrage],
        "offers": [o.to_dict() for o in all_offers],
        "health": health_summary,
    }

    if health_path:
        health.save(health_path)
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(out.suffix + ".tmp")
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, out)

    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Perelki Unified Resell Master Scanner")
    parser.add_argument("--config", default="config/stores.json", help="Path to stores.json config")
    parser.add_argument("--stores", default="", help="Comma-separated store IDs to run")
    parser.add_argument("--layers", default="", help="Comma-separated layers (pl_retail,eu_retail,pl_resale)")
    parser.add_argument("--brands", default="", help="Comma-separated brands override")
    parser.add_argument("--output", default="data/multistore_deals.json", help="Deals & arbitrage output JSON")
    parser.add_argument("--health", default="data/store_health.json", help="Health monitor output JSON")
    parser.add_argument("--sku-cache", default="", help="Path to sku_price_cache.json")
    parser.add_argument("--exclude-risky", action="store_true", help="Exclude risky/anti-trap flagged arbitrage deals")
    parser.add_argument("--html", default="", help="Optional output dir for Mobile-First Fast Flip & Portfolio Dashboard")
    parser.add_argument("--portfolio", default="", help="Optional flip_portfolio.json path to embed in Dashboard")
    args = parser.parse_args(argv)

    store_ids = [s.strip() for s in args.stores.split(",") if s.strip()] or None
    layers = [l.strip() for l in args.layers.split(",") if l.strip()] or None
    brands = [b.strip() for b in args.brands.split(",") if b.strip()] or None

    snapshot = run_scan(
        config_path=args.config,
        store_ids=store_ids,
        layers=layers,
        enabled_brands=brands,
        health_path=args.health,
        output_path=args.output,
        sku_cache_path=args.sku_cache or None,
        exclude_risky=args.exclude_risky,
    )
    if args.html:
        from .dashboard import render_dashboard
        render_dashboard(snapshot, args.html, portfolio_path=args.portfolio or None)

    print(
        f"Scan complete: {snapshot['storesScanned']} stores | "
        f"{snapshot['offersCount']} offers | "
        f"{snapshot['arbitrageCount']} arbitrage deals (TopGems:{snapshot['resellStats']['topGems']}, Risky:{snapshot['resellStats']['riskyBlocked']}) | "
        f"health G:{snapshot['health']['green']} Y:{snapshot['health']['yellow']} R:{snapshot['health']['red']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
