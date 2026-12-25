"""Unified Cross-Store SKU Arbitrage + Resell Profit & Liquidity Engine + Anti-Fake + Top 50 Benchmarks.

Combines ALL four waves in a single deterministic pipeline:
  1. Cross-store SKU grouping across all 23 PL retail, EU retail, and PL resale adapters
     (independent of Google Lens),
  2. Historical SkuPriceCache + Top 50 Resell Benchmarks (`data/resell_benchmarks.json`)
     single-store valuation rescue,
  3. scanner.resell_engine Size Curve (HOT / MID / BRICK), Anti-Trap Filter (GS/TD/PS SKU
     prefixes, condition grading), and Composite Resell Score (0-100),
  4. Canonical 5-pillar Anti-Fake Detector (`scripts/antifake_detector.js`) +
     6-platform PL/EU Fee & Tax Engine (`scripts/platform_fees.js`) picking the optimal
     sell platform (`bestPlatform`, `bestNetProfitPLN`, `bestRoiPct`, `platformRanking`).
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable
from urllib.parse import quote_plus, urlparse

from scanner import resell_engine

from .base import NormalizedOffer
from .pricing_bridge import (
    evaluate_batch_antifake_and_platforms,
    find_benchmark_by_sku,
    infer_platform_hint,
    infer_return_origin,
    load_resell_benchmarks,
)


def build_lookup_links(sku: str, brand: str = "", title: str = "") -> dict[str, str]:
    """Generate 1-click resell research links (StockX, Vinted PL, GOAT, Klekt)."""
    q_sku = (sku or "").strip()
    q_vinted = f"{brand} {q_sku}".strip() if q_sku else (title or brand).strip()
    q_market = q_sku or f"{brand} {title}".strip()
    return {
        "stockx": f"https://stockx.com/search?s={quote_plus(q_market)}",
        "vinted": f"https://www.vinted.pl/catalog?search_text={quote_plus(q_vinted)}&status_ids[]=6&status_ids[]=1",
        "goat": f"https://www.goat.com/search?query={quote_plus(q_market)}",
        "klekt": f"https://www.klekt.com/search?q={quote_plus(q_market)}",
    }


@dataclass
class ArbitrageOpportunity:
    sku: str
    styleCode: str
    brand: str
    model: str
    colorway: str
    title: str
    # Best buy leg
    source: str
    sourceName: str
    layer: str
    url: str
    imageUrl: str
    buyPricePLN: float
    shippingPLN: float
    totalCostPLN: float
    originalPricePLN: float | None
    discountPct: float
    sizesEU: list[str]
    hotSizes: list[str]
    condition: str
    fetchedAt: str
    # Cross-store benchmark
    marketMedianPLN: float
    marketHighPLN: float
    marketLowPeerPLN: float
    resaleReferencePLN: float
    resaleFeePLN: float
    netProfitPLN: float
    roiPct: float
    priceGapPct: float
    peerStoresCount: int
    resaleCompsCount: int
    grade: str  # S | A | B | C
    matchType: str = "sku"  # sku | sku_cache | benchmark
    peerOffers: list[dict[str, Any]] = field(default_factory=list)
    lookupLinks: dict[str, str] = field(default_factory=dict)
    # Unified Resell Profit & Liquidity Engine enrichments
    resellScore: int = 0
    sizeTier: str = "UNKNOWN"  # HOT | MID | BRICK | UNKNOWN
    sizeScore: int = 0
    midSizes: list[str] = field(default_factory=list)
    brickSizes: list[str] = field(default_factory=list)
    sizeNote: str = ""
    conditionGrade: str = "DS"
    traps: list[dict[str, str]] = field(default_factory=list)
    trapCodes: list[str] = field(default_factory=list)
    riskLevel: str = "low"
    isRisky: bool = False
    confidenceScore: int = 0
    confidenceLabel: str = "Średnia"
    resellLabel: str = ""
    platformProfits: dict[str, dict[str, Any]] = field(default_factory=dict)
    skuCacheUsed: bool = False
    # Wave 4 — Anti-Fake Score + Optimal Sell Platform + Top 50 Benchmarks
    antiFakeRiskScore: int = 0
    antiFakeScore: int = 100  # 100 - riskScore (higher = safer)
    antiFakeVerdict: str = "SAFE"  # SAFE | CAUTION | HIGH_RISK | LIKELY_FAKE
    antiFakeBlocked: bool = False
    antiFakeFlags: list[dict[str, Any]] = field(default_factory=list)
    antiFakeChecks: list[str] = field(default_factory=list)
    antiFakeSummary: str = ""
    bestPlatform: str = "vinted"
    bestPlatformLabel: str = "Vinted PL"
    bestNetProfitPLN: float = 0.0
    bestRoiPct: float = 0.0
    platformRanking: list[dict[str, Any]] = field(default_factory=list)
    benchmarkMatch: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def _grade_for(net_profit: float, roi_pct: float, size_tier: str, is_risky: bool) -> str:
    if is_risky or size_tier == "BRICK":
        return "C"
    if net_profit >= 200 and roi_pct >= 45 and size_tier == "HOT":
        return "S"
    if net_profit >= 120 and roi_pct >= 30:
        return "A"
    if net_profit >= 70 and roi_pct >= 20:
        return "B"
    return "C"


def _evaluate_with_resell_engine(
    offer: NormalizedOffer,
    *,
    resale_ref: float,
    market_median: float,
    peer_count: int,
    match_type: str,
    sku_cache: Any = None,
    now: int | None = None,
) -> dict[str, Any]:
    domain = (urlparse(offer.url).hostname or "").lower().removeprefix("www.")
    is_shoe = offer.category != "apparel"
    deal_payload: dict[str, Any] = {
        "brand": offer.brand,
        "title": offer.title or f"{offer.brand} {offer.model} {offer.sku}".strip(),
        "sku": offer.sku,
        "url": offer.url,
        "domain": domain,
        "price": offer.pricePLN,
        "original": offer.originalPricePLN or market_median,
        "fee": offer.shippingPLN,
        "basket_fee": offer.shippingPLN,
        "basket_cost": offer.totalCostPLN,
        "currency": offer.currency,
        "shoe": is_shoe,
        "category": offer.category,
        "sizes": list(offer.sizesEU),
        "source_type": "local" if offer.layer == "pl_resale" else "store",
        "proof": "code" if match_type == "sku" else ("benchmark" if match_type == "benchmark" else "sku_cache"),
        "exact_n": peer_count if match_type == "sku" else 0,
        "est_resale_pln": resale_ref,
        "market_ref_pln": market_median,
        "shipping_unknown": False,
    }
    return resell_engine.evaluate_offer(
        deal_payload,
        platform="vinted",
        single_mode=True,
        sku_cache=sku_cache,
        now=now,
    )


def find_cross_store_arbitrage(
    offers: Iterable[NormalizedOffer],
    *,
    min_peer_stores: int = 1,
    retail_benchmark_factor: float = 0.85,
    resale_fee_pct: float = 0.12,
    min_net_profit_pln: float = 80.0,
    min_roi_pct: float = 20.0,
    min_price_gap_pct: float = 20.0,
    sku_cache: Any = None,
    use_benchmarks: bool = True,
    use_antifake_and_fees: bool = True,
    tax_mode: str = "ryczalt_3",
    exclude_risky: bool = False,
    now: int | None = None,
) -> list[ArbitrageOpportunity]:
    """Group offers across all stores by canonical SKU and enrich with Resell Engine + Anti-Fake + Optimal Platform."""
    groups: dict[tuple[str, str], list[NormalizedOffer]] = defaultdict(list)
    for of in offers:
        if not of.sku:
            continue
        groups[(of.brand, of.sku)].append(of)

    benchmarks_data = load_resell_benchmarks() if use_benchmarks else None
    opportunities: list[ArbitrageOpportunity] = []
    batch_inputs: list[dict[str, Any]] = []

    for (brand, sku), items in groups.items():
        best_per_store: dict[str, NormalizedOffer] = {}
        resale_prices: list[float] = []

        for of in items:
            if of.layer == "pl_resale":
                resale_prices.append(of.pricePLN)
            # Chmielna20 redirects to Warsaw Sneaker Store. Never count the same shop twice.
            seller = "ws2_pl" if of.source == "chmielna20_pl" else of.source
            prev = best_per_store.get(seller)
            if prev is None or of.totalCostPLN < prev.totalCostPLN:
                best_per_store[seller] = of

        ranked = sorted(best_per_store.values(), key=lambda x: x.totalCostPLN)
        candidates: list[NormalizedOffer] = [ranked[0]]
        if len(ranked) >= 2 and (ranked[0].layer == "pl_resale" or not ranked[0].hotSizes):
            for alt in ranked[1:]:
                if alt.layer != "pl_resale" or (not ranked[0].hotSizes and bool(alt.hotSizes)):
                    candidates.append(alt)
                    # Stop after finding the best clean retail/HOT alternative per SKU
                    if alt.layer != "pl_resale" and alt.hotSizes:
                        break

        for cheapest in candidates:
            peers = [p for p in ranked if p.source != cheapest.source]
            # Exclude only cheaper P2P resale outliers (potential fakes) when computing retail peer benchmarks;
            # keep legitimate higher-priced resale comps in peerStoresCount.
            clean_peers = [p for p in peers if p.layer != "pl_resale" or p.pricePLN >= cheapest.totalCostPLN]
            benchmark_peers = clean_peers if (cheapest.layer != "pl_resale" and len(clean_peers) >= min_peer_stores) else peers
            match_type = "sku"
            sku_cache_used = False
            resale_above: list[float] = []

            if len(benchmark_peers) >= min_peer_stores:
                peer_prices = sorted(p.pricePLN for p in benchmark_peers if p.pricePLN > 0)
                if not peer_prices:
                    continue
                market_median = round(statistics.median(peer_prices), 2)
                market_high = round(max(peer_prices), 2)
                market_low_peer = round(min(peer_prices), 2)
                resale_above = sorted(p for p in resale_prices if p > cheapest.totalCostPLN)
                if resale_above:
                    resale_ref = round(
                        _quantile(resale_above, 0.35) if len(resale_above) >= 3 else statistics.median(resale_above), 2
                    )
                else:
                    resale_ref = round(market_median * float(retail_benchmark_factor), 2)
                    if benchmarks_data is not None:
                        bench = find_benchmark_by_sku(sku, benchmarks_data)
                        if bench:
                            sz_tier_hint = "HOT" if cheapest.hotSizes else "MID"
                            b_resale = float(((bench.get("sizes") or {}).get(sz_tier_hint) or {}).get("market_resale_pln") or 0)
                            b_retail = float(bench.get("retail_pln") or 0)
                            if b_resale > b_retail > 0 and b_resale > resale_ref:
                                resale_ref = round(b_resale, 2)
            elif sku_cache is not None:
                hit = sku_cache.lookup(brand, sku, now=now)
                if (
                    not hit
                    or hit.get("match_type") != "exact_sku"
                    or hit.get("confidence") not in ("high", "medium")
                    or float(hit.get("est_resale_pln") or 0) <= cheapest.totalCostPLN
                ):
                    hit = None
                if hit:
                    match_type = "sku_cache"
                    sku_cache_used = True
                    resale_ref = round(float(hit["est_resale_pln"]), 2)
                    market_median = round(float(hit.get("retail_med") or hit.get("retail_low") or resale_ref), 2)
                    market_high = round(float(hit.get("retail_med") or market_median), 2)
                    market_low_peer = round(float(hit.get("retail_low") or market_median), 2)
                else:
                    # Fallback to Top 50 Resell Benchmarks (exact SKU)
                    bench = find_benchmark_by_sku(sku, benchmarks_data) if benchmarks_data else None
                    if not bench:
                        continue
                    sz_tier_hint = "HOT" if cheapest.hotSizes else "MID"
                    tier_info = (bench.get("sizes") or {}).get(sz_tier_hint) or {}
                    b_resale = float(tier_info.get("market_resale_pln") or 0)
                    if b_resale <= cheapest.totalCostPLN:
                        continue
                    match_type = "benchmark"
                    resale_ref = round(b_resale, 2)
                    market_median = round(max(float(bench.get("retail_pln") or 0), b_resale), 2)
                    market_high = market_median
                    market_low_peer = round(b_resale, 2)
            elif benchmarks_data is not None:
                bench = find_benchmark_by_sku(sku, benchmarks_data)
                if not bench:
                    continue
                sz_tier_hint = "HOT" if cheapest.hotSizes else "MID"
                tier_info = (bench.get("sizes") or {}).get(sz_tier_hint) or {}
                b_resale = float(tier_info.get("market_resale_pln") or 0)
                if b_resale <= cheapest.totalCostPLN:
                    continue
                match_type = "benchmark"
                resale_ref = round(b_resale, 2)
                market_median = round(max(float(bench.get("retail_pln") or 0), b_resale), 2)
                market_high = market_median
                market_low_peer = round(b_resale, 2)
            else:
                continue

            fee_pln = round(resale_ref * float(resale_fee_pct), 2)
            net_profit = round(resale_ref - fee_pln - cheapest.totalCostPLN, 2)
            roi_pct = round((net_profit / cheapest.totalCostPLN) * 100.0, 1) if cheapest.totalCostPLN > 0 else 0.0
            price_gap_pct = round((1.0 - cheapest.totalCostPLN / market_median) * 100.0, 1) if market_median > 0 else 0.0

            if net_profit < min_net_profit_pln or roi_pct < min_roi_pct or price_gap_pct < min_price_gap_pct:
                continue

            eng = _evaluate_with_resell_engine(
                cheapest,
                resale_ref=resale_ref,
                market_median=market_median,
                peer_count=len(benchmark_peers),
                match_type=match_type,
                sku_cache=sku_cache,
                now=now,
            )

            model = cheapest.model or next((p.model for p in peers if p.model), "")
            colorway = cheapest.colorway or next((p.colorway for p in peers if p.colorway), "")
            image_url = cheapest.imageUrl or next((p.imageUrl for p in peers if p.imageUrl), "")

            size_tier = str(eng.get("size_tier") or ("HOT" if cheapest.hotSizes else "UNKNOWN"))
            is_risky = bool(eng.get("is_risky"))
            grade = _grade_for(net_profit, roi_pct, size_tier, is_risky)

            peer_summary = [
                {
                    "source": p.source,
                    "sourceName": p.sourceName,
                    "layer": p.layer,
                    "pricePLN": p.pricePLN,
                    "totalCostPLN": p.totalCostPLN,
                    "url": p.url,
                }
                for p in benchmark_peers
            ]

            # Pick initial best platform from resell_engine platform_profits (refined below by platform_fees.js)
            plat_profits = dict(eng.get("platform_profits") or {})
            best_plat_key = "vinted"
            best_plat_net = net_profit
            best_plat_roi = roi_pct
            if plat_profits:
                eligible_plats = [(k, v) for k, v in plat_profits.items() if v.get("eligible", True)]
                if eligible_plats:
                    best_plat_key, best_v = max(eligible_plats, key=lambda kv: float(kv[1].get("net_profit_pln", -1e9)))
                    best_plat_net = float(best_v.get("net_profit_pln", net_profit))
                    best_plat_roi = float(best_v.get("roi_pct", roi_pct))
            best_plat_label = (resell_engine.PLATFORMS.get(best_plat_key) or {}).get("label", best_plat_key)

            opp = ArbitrageOpportunity(
                sku=sku,
                styleCode=sku,
                brand=brand,
                model=model,
                colorway=colorway,
                title=cheapest.title or f"{brand} {model} {sku}".strip(),
                source=cheapest.source,
                sourceName=cheapest.sourceName,
                layer=cheapest.layer,
                url=cheapest.url,
                imageUrl=image_url,
                buyPricePLN=cheapest.pricePLN,
                shippingPLN=cheapest.shippingPLN,
                totalCostPLN=cheapest.totalCostPLN,
                originalPricePLN=cheapest.originalPricePLN,
                discountPct=cheapest.discountPct,
                sizesEU=list(cheapest.sizesEU),
                hotSizes=list(cheapest.hotSizes),
                condition=cheapest.condition,
                fetchedAt=cheapest.fetchedAt,
                marketMedianPLN=market_median,
                marketHighPLN=market_high,
                marketLowPeerPLN=market_low_peer,
                resaleReferencePLN=resale_ref,
                resaleFeePLN=fee_pln,
                netProfitPLN=net_profit,
                roiPct=roi_pct,
                priceGapPct=price_gap_pct,
                peerStoresCount=len(benchmark_peers),
                resaleCompsCount=len(resale_above),
                grade=grade,
                matchType=match_type,
                peerOffers=peer_summary,
                lookupLinks=build_lookup_links(sku, brand, cheapest.title),
                resellScore=int(eng.get("resell_score") or 0),
                sizeTier=size_tier,
                sizeScore=int(eng.get("size_score") or 0),
                midSizes=list(eng.get("mid_sizes") or []),
                brickSizes=list(eng.get("brick_sizes") or []),
                sizeNote=str(eng.get("size_note") or ""),
                conditionGrade=str(eng.get("condition_grade") or "DS"),
                traps=list(eng.get("traps") or []),
                trapCodes=list(eng.get("trap_codes") or []),
                riskLevel=str(eng.get("risk_level") or "low"),
                isRisky=is_risky,
                confidenceScore=int(eng.get("confidence_score") or 0),
                confidenceLabel=str(eng.get("confidence_label") or "Średnia"),
                resellLabel=str(eng.get("resell_label") or ""),
                platformProfits=plat_profits,
                skuCacheUsed=bool(sku_cache_used or eng.get("sku_cache_used")),
                bestPlatform=best_plat_key,
                bestPlatformLabel=best_plat_label,
                bestNetProfitPLN=round(best_plat_net, 2),
                bestRoiPct=round(best_plat_roi, 1),
            )
            opportunities.append(opp)
            batch_inputs.append({
                "title": opp.title,
                "description": "",
                "buyPricePLN": opp.buyPricePLN,
                "shippingPLN": opp.shippingPLN,
                "totalCostPLN": opp.totalCostPLN,
                "marketMedianPLN": opp.marketMedianPLN,
                "resaleRefPLN": opp.resaleReferencePLN,
                "sku": opp.sku,
                "brand": opp.brand,
                "sizeSample": (opp.hotSizes or opp.sizesEU or [""])[0],
                "sizeTier": opp.sizeTier,
                "category": cheapest.category,
                "currency": cheapest.currency,
                "conditionGrade": opp.conditionGrade,
                "platformHint": infer_platform_hint(opp.layer, opp.source),
                "returnRiskOrigin": infer_return_origin(opp.layer, opp.source, opp.url),
                "url": opp.url,
            })

    # Batched Wave 4 Anti-Fake Score + 6-Platform Optimal Seller + Top 50 Benchmark enrichment
    if use_antifake_and_fees and opportunities:
        enrichments = evaluate_batch_antifake_and_platforms(batch_inputs, tax_mode=tax_mode)
        for opp, info in zip(opportunities, enrichments):
            af = info.get("antiFake") or {}
            opp.antiFakeRiskScore = int(af.get("riskScore") or 0)
            opp.antiFakeScore = int(af.get("safetyScore") if af.get("safetyScore") is not None else 100)
            opp.antiFakeVerdict = str(af.get("verdict") or "SAFE")
            opp.antiFakeBlocked = bool(af.get("isBlocked"))
            opp.antiFakeFlags = list(af.get("flags") or [])
            opp.antiFakeChecks = list(af.get("recommendedChecks") or [])
            opp.antiFakeSummary = str(af.get("summaryPl") or "")

            best_p = info.get("bestPlatform")
            if isinstance(best_p, dict) and best_p.get("platform"):
                opp.bestPlatform = str(best_p["platform"])
                opp.bestPlatformLabel = str(best_p.get("label") or opp.bestPlatform)
                opp.bestNetProfitPLN = round(float(best_p.get("netProfitPLN") or 0.0), 2)
                opp.bestRoiPct = round(float(best_p.get("roiPct") or 0.0), 1)
            ranking = info.get("platformRanking") or []
            if ranking:
                opp.platformRanking = ranking
                # Synchronize platformProfits keys cleanly for UI selector
                for row in ranking:
                    pk = row["platform"]
                    mapped_key = "klekt" if pk == "klekt_restocks" else pk
                    opp.platformProfits[mapped_key] = {
                        "net_profit_pln": row["netProfitPLN"],
                        "roi_pct": row["roiPct"],
                        "selling_costs_pln": row["sellingCostsPLN"],
                        "tax_pln": row.get("taxPLN", 0.0),
                        "eligible": row["eligible"],
                    }

            bench = info.get("benchmark")
            if isinstance(bench, dict):
                opp.benchmarkMatch = bench
                if bench.get("targetBuyPLN") and opp.totalCostPLN <= float(bench["targetBuyPLN"]) and not opp.isRisky:
                    opp.resellScore = min(100, opp.resellScore + 5)

            # Integrate Anti-Fake verdict directly into main scoring & risk guardrails!
            if opp.antiFakeBlocked or opp.antiFakeVerdict in ("HIGH_RISK", "LIKELY_FAKE"):
                opp.isRisky = True
                opp.riskLevel = "critical" if opp.antiFakeVerdict == "LIKELY_FAKE" else "high"
                opp.resellScore = min(opp.resellScore, 20)
                opp.grade = "C"
                code = f"ANTIFAKE_{opp.antiFakeVerdict}"
                if code not in opp.trapCodes:
                    opp.trapCodes.append(code)
                    opp.traps.append({
                        "code": code,
                        "category": "fake_risk",
                        "severity": "critical" if opp.antiFakeVerdict == "LIKELY_FAKE" else "high",
                        "reason": opp.antiFakeSummary or "Wysokie ryzyko repliki wg Anti-Fake Engine",
                    })
            elif opp.antiFakeVerdict == "CAUTION":
                opp.resellScore = max(0, opp.resellScore - 10)
                if opp.riskLevel == "low":
                    opp.riskLevel = "medium"

    if exclude_risky:
        opportunities = [o for o in opportunities if not o.isRisky and not o.antiFakeBlocked]

    opportunities.sort(
        key=lambda o: (o.isRisky, o.antiFakeBlocked, -o.resellScore, -o.bestNetProfitPLN, -o.netProfitPLN, o.totalCostPLN)
    )
    return opportunities
