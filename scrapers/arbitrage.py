"""Unified Cross-Store SKU Arbitrage + Resell Profit & Liquidity Engine.

Combines:
  - Cross-store SKU grouping across all 23 PL retail, EU retail, and PL resale adapters
    (independent of Google Lens),
  - Historical SkuPriceCache fallback when a SKU appears on only 1 store,
  - scanner.resell_engine Size Curve (HOT / MID / BRICK), Anti-Trap Filter (GS/TD/PS SKU
    prefixes, fake risk, condition grading), multi-platform profit comparison (Vinted,
    OLX, Allegro Lokalnie, Allegro, StockX, GOAT, Klekt), and Composite Resell Score (0-100).
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable
from urllib.parse import quote_plus, urlparse

from scanner import resell_engine

from .base import NormalizedOffer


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
    matchType: str = "sku"  # sku | sku_cache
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
        "proof": "code" if match_type == "sku" else "sku_cache",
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
    exclude_risky: bool = False,
    now: int | None = None,
) -> list[ArbitrageOpportunity]:
    """Group offers across all stores by canonical SKU and enrich via Resell Profit & Liquidity Engine."""
    groups: dict[tuple[str, str], list[NormalizedOffer]] = defaultdict(list)
    for of in offers:
        if not of.sku:
            continue
        groups[(of.brand, of.sku)].append(of)

    opportunities: list[ArbitrageOpportunity] = []

    for (brand, sku), items in groups.items():
        best_per_store: dict[str, NormalizedOffer] = {}
        resale_prices: list[float] = []

        for of in items:
            if of.layer == "pl_resale":
                resale_prices.append(of.pricePLN)
            prev = best_per_store.get(of.source)
            if prev is None or of.totalCostPLN < prev.totalCostPLN:
                best_per_store[of.source] = of

        ranked = sorted(best_per_store.values(), key=lambda x: x.totalCostPLN)
        cheapest = ranked[0]
        peers = ranked[1:]
        match_type = "sku"
        sku_cache_used = False

        if len(peers) >= min_peer_stores:
            peer_prices = sorted(p.pricePLN for p in peers if p.pricePLN > 0)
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
        elif sku_cache is not None:
            # Single-store offer rescued by verified historical SKU Price Cache!
            hit = sku_cache.lookup(brand, sku, now=now)
            if (
                not hit
                or hit.get("match_type") != "exact_sku"
                or hit.get("confidence") not in ("high", "medium")
                or float(hit.get("est_resale_pln") or 0) <= cheapest.totalCostPLN
            ):
                continue
            match_type = "sku_cache"
            sku_cache_used = True
            resale_ref = round(float(hit["est_resale_pln"]), 2)
            market_median = round(float(hit.get("retail_med") or hit.get("retail_low") or resale_ref), 2)
            market_high = round(float(hit.get("retail_med") or market_median), 2)
            market_low_peer = round(float(hit.get("retail_low") or market_median), 2)
            resale_above = []
        else:
            continue

        fee_pln = round(resale_ref * float(resale_fee_pct), 2)
        net_profit = round(resale_ref - fee_pln - cheapest.totalCostPLN, 2)
        roi_pct = round((net_profit / cheapest.totalCostPLN) * 100.0, 1) if cheapest.totalCostPLN > 0 else 0.0
        price_gap_pct = round((1.0 - cheapest.totalCostPLN / market_median) * 100.0, 1) if market_median > 0 else 0.0

        if net_profit < min_net_profit_pln or roi_pct < min_roi_pct or price_gap_pct < min_price_gap_pct:
            continue

        # Run full Unified Resell Engine (Size Curve HOT/MID/BRICK + Anti-Trap Filter + Multi-Platform Profit)
        eng = _evaluate_with_resell_engine(
            cheapest,
            resale_ref=resale_ref,
            market_median=market_median,
            peer_count=len(peers),
            match_type=match_type,
            sku_cache=sku_cache,
            now=now,
        )
        if exclude_risky and eng["is_risky"]:
            continue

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
            for p in peers
        ]

        opportunities.append(
            ArbitrageOpportunity(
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
                peerStoresCount=len(peers),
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
                platformProfits=dict(eng.get("platform_profits") or {}),
                skuCacheUsed=bool(sku_cache_used or eng.get("sku_cache_used")),
            )
        )

    opportunities.sort(key=lambda o: (o.isRisky, -o.resellScore, -o.netProfitPLN, -o.roiPct, o.totalCostPLN))
    return opportunities
