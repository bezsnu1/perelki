"""Cross-Store SKU Arbitrage Engine (works independently of Google Lens).

Groups NormalizedOffer objects across all PL retail, EU retail, and PL resale
sources by canonical SKU / Style Code to spot deep pricing anomalies
(e.g. 320 PLN on BSTN/eobuwie vs 650+ PLN across peer stores & resale).
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable
from urllib.parse import quote_plus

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
    matchType: str = "sku"
    peerOffers: list[dict[str, Any]] = field(default_factory=list)
    lookupLinks: dict[str, str] = field(default_factory=dict)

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


def _grade_for(net_profit: float, roi_pct: float, has_hot_size: bool) -> str:
    if net_profit >= 200 and roi_pct >= 45 and has_hot_size:
        return "S"
    if net_profit >= 120 and roi_pct >= 30:
        return "A"
    if net_profit >= 70 and roi_pct >= 20:
        return "B"
    return "C"


def find_cross_store_arbitrage(
    offers: Iterable[NormalizedOffer],
    *,
    min_peer_stores: int = 1,
    retail_benchmark_factor: float = 0.85,
    resale_fee_pct: float = 0.12,
    min_net_profit_pln: float = 80.0,
    min_roi_pct: float = 20.0,
    min_price_gap_pct: float = 20.0,
) -> list[ArbitrageOpportunity]:
    """Group offers across all stores by canonical SKU and detect resellable price gaps."""
    groups: dict[tuple[str, str], list[NormalizedOffer]] = defaultdict(list)
    for of in offers:
        if not of.sku:
            continue
        groups[(of.brand, of.sku)].append(of)

    opportunities: list[ArbitrageOpportunity] = []

    for (brand, sku), items in groups.items():
        # Keep the cheapest offer per distinct store source so one store doesn't dominate peer stats
        best_per_store: dict[str, NormalizedOffer] = {}
        resale_prices: list[float] = []

        for of in items:
            if of.layer == "pl_resale":
                resale_prices.append(of.pricePLN)
            prev = best_per_store.get(of.source)
            if prev is None or of.totalCostPLN < prev.totalCostPLN:
                best_per_store[of.source] = of

        if len(best_per_store) < (min_peer_stores + 1):
            continue

        ranked = sorted(best_per_store.values(), key=lambda x: x.totalCostPLN)
        cheapest = ranked[0]
        peers = ranked[1:]

        peer_prices = sorted(p.pricePLN for p in peers if p.pricePLN > 0)
        if not peer_prices:
            continue

        market_median = round(statistics.median(peer_prices), 2)
        market_high = round(max(peer_prices), 2)
        market_low_peer = round(min(peer_prices), 2)

        # Conservative resale reference:
        # - If secondary market (Vinted/OLX/Allegro Lokalnie) comps exist above buy cost, blend conservatively
        #   using 35th percentile of resale comps (or median when <=2 comps).
        # - Otherwise discount peer retail median by `retail_benchmark_factor` (e.g. 0.85).
        resale_above = sorted(p for p in resale_prices if p > cheapest.totalCostPLN)
        if resale_above:
            resale_ref = round(_quantile(resale_above, 0.35) if len(resale_above) >= 3 else statistics.median(resale_above), 2)
        else:
            resale_ref = round(market_median * float(retail_benchmark_factor), 2)

        fee_pln = round(resale_ref * float(resale_fee_pct), 2)
        net_profit = round(resale_ref - fee_pln - cheapest.totalCostPLN, 2)
        roi_pct = round((net_profit / cheapest.totalCostPLN) * 100.0, 1) if cheapest.totalCostPLN > 0 else 0.0
        price_gap_pct = round((1.0 - cheapest.totalCostPLN / market_median) * 100.0, 1) if market_median > 0 else 0.0

        if net_profit < min_net_profit_pln or roi_pct < min_roi_pct or price_gap_pct < min_price_gap_pct:
            continue

        # Enrich missing model/colorway/image from peer offers of the exact same SKU
        model = cheapest.model or next((p.model for p in peers if p.model), "")
        colorway = cheapest.colorway or next((p.colorway for p in peers if p.colorway), "")
        image_url = cheapest.imageUrl or next((p.imageUrl for p in peers if p.imageUrl), "")

        grade = _grade_for(net_profit, roi_pct, bool(cheapest.hotSizes))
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
                matchType="sku",
                peerOffers=peer_summary,
                lookupLinks=build_lookup_links(sku, brand, cheapest.title),
            )
        )

    opportunities.sort(key=lambda o: (-o.netProfitPLN, -o.roiPct, o.totalCostPLN))
    return opportunities
