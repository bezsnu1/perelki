"""Modele danych v3. Zero zaleznosci - zwykle dataclasses."""
from __future__ import annotations

from dataclasses import dataclass, field

BRANDS = ["Nike", "Jordan", "adidas", "New Balance", "The North Face",
          "Carhartt WIP", "Asics", "Salomon", "Puma", "Ralph Lauren",
          "Stüssy", "Patagonia"]


@dataclass
class Offer:
    store_id: str
    store_name: str
    title: str
    brand: str
    url: str
    price_pln: float
    original_price_pln: float | None = None
    currency: str = "PLN"
    raw_price: float = 0.0
    shipping_pln: float = 0.0
    image: str = ""
    sizes: list[str] = field(default_factory=list)
    category: str = "apparel"  # apparel | footwear
    sku: str = ""

    @property
    def discount_pct(self) -> float:
        if not self.original_price_pln or self.original_price_pln <= self.price_pln:
            return 0.0
        return round(100.0 * (1 - self.price_pln / self.original_price_pln), 1)

    @property
    def total_cost_pln(self) -> float:
        return round(self.price_pln + self.shipping_pln, 2)


@dataclass
class Deal:
    offer: Offer
    tier: str = ""  # VERIFIED | PRICE_ERROR | MEGA_DEAL | MARKET
    vinted_median_pln: float | None = None
    vinted_offers: int = 0
    market_median_pln: float | None = None
    market_stores: int = 0
    estimated_profit_pln: float = 0.0
    multiplier: float = 0.0
    watchlist_match: str = ""
    verified: bool = False
    note: str = ""

    def to_dict(self) -> dict:
        o = self.offer
        return {
            "tier": self.tier, "verified": self.verified,
            "store": o.store_name, "store_id": o.store_id,
            "title": o.title, "brand": o.brand, "category": o.category,
            "url": o.url, "image": o.image, "sizes": o.sizes,
            "price_pln": o.price_pln, "original_price_pln": o.original_price_pln,
            "discount_pct": o.discount_pct, "shipping_pln": o.shipping_pln,
            "total_cost_pln": o.total_cost_pln,
            "vinted_median_pln": self.vinted_median_pln,
            "vinted_offers": self.vinted_offers,
            "market_median_pln": self.market_median_pln,
            "market_stores": self.market_stores,
            "profit_pln": self.estimated_profit_pln,
            "multiplier": self.multiplier,
            "watchlist_match": self.watchlist_match, "note": self.note,
        }
