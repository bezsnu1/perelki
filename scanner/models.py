"""Modele danych v3/v4. Zero zaleznosci - zwykle dataclasses."""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote_plus

BRANDS = [
    "Nike", "Jordan", "adidas", "New Balance", "The North Face",
    "Carhartt WIP", "Asics", "Salomon", "Puma", "Ralph Lauren",
    "Stüssy", "Patagonia",
    "Birkenstock", "Dickies", "Timberland", "Hoka", "On Running",
    "Levi's", "Columbia", "Helly Hansen", "Vans", "Converse",
    "Lacoste", "Oakley",
]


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
    # Najnizsza cena z 30 dni przed obnizka (dyrektywa Omnibus), jesli sklep ja
    # podaje. "Bylo 400 zl" przy najnizszej cenie z 30 dni 150 zl to nie -70%.
    omnibus_pln: float | None = None
    ptype: str = ""  # typ produktu ze sklepu (np. Shopify product_type)
    promo_code: str = ""  # aktywny kod / rabat koszykowy wykryty na zywo w sklepie
    promo_price_pln: float | None = None  # cena produktu po zastosowaniu aktywnego kodu
    promo_min_cart_pln: float = 0.0  # prog koszyka dla kodu (0 = dziala od 1 szt. bez progu)
    out_of_stock: bool = False  # potwierdzony brak dostepnych rozmiarow na podstronie produktu

    detail_status: str = "unknown"

    @property
    def discount_pct(self) -> float:
        if not self.original_price_pln or self.original_price_pln <= self.price_pln:
            return 0.0
        return round(100.0 * (1 - self.price_pln / self.original_price_pln), 1)

    @property
    def real_discount_pct(self) -> float:
        """Znizka liczona od najnizszej ceny z 30 dni (Omnibus), gdy sklep ja
        podaje i jest nizsza od ceny "bylo". Inaczej zwykla znizka."""
        base = self.original_price_pln
        if self.omnibus_pln and base and 0 < self.omnibus_pln < base:
            base = self.omnibus_pln
        if not base or base <= self.price_pln:
            return 0.0
        return round(100.0 * (1 - self.price_pln / base), 1)

    @property
    def total_cost_pln(self) -> float:
        return round(self.price_pln + self.shipping_pln, 2)

    @property
    def bundle_2x_cost_pln(self) -> float:
        """Koszt 1 sztuki przy zamowieniu 2 sztuk w tym samym sklepie (wysylka na pol)."""
        return round(self.price_pln + (self.shipping_pln / 2.0), 2)

    @property
    def promo_discount_pct(self) -> float:
        """Laczna znizka z aktywnym kodem wzgledem ceny katalogowej (lub biezacej)."""
        if not self.promo_price_pln or self.promo_price_pln <= 0:
            return 0.0
        ref = self.original_price_pln if (self.original_price_pln and self.original_price_pln > self.promo_price_pln) else self.price_pln
        if not ref or ref <= self.promo_price_pln:
            return 0.0
        return round(100.0 * (1 - self.promo_price_pln / ref), 1)

    @property
    def promo_needs_2x(self) -> bool:
        return bool(self.promo_price_pln and self.promo_min_cart_pln > self.price_pln + 0.01)

    @property
    def effective_promo_cost_pln(self) -> float:
        """Realny koszt 1 sztuki po wpisaniu aktywnego kodu (z podzialem wysylki jesli prog koszyka wymaga 2 szt.)."""
        if not self.promo_price_pln or self.promo_price_pln <= 0:
            return self.total_cost_pln
        ship = (self.shipping_pln / 2.0) if self.promo_needs_2x else self.shipping_pln
        return round(self.promo_price_pln + ship, 2)


_VINTED_URL_CATALOG_IDS: dict[str, tuple[int, ...]] = {
    "shoes": (1231, 16),
    "shorts": (80, 15),
    "pants": (34, 9),
    "sweat": (79, 13),
    "jacket": (1206, 1037),
    "top": (76, 12),
    "jersey": (76, 12),
    "dress": (10,),
    "skirt": (11,),
}


def vinted_search_url(query: str, new_only: bool = True, kind: str = "") -> str:
    if not query:
        return ""
    base = "https://www.vinted.pl/catalog?search_text=" + quote_plus(query)
    if new_only:
        base += "&status_ids[]=6&status_ids[]=1"
    base += "&order=price_low_to_high"
    for cid in _VINTED_URL_CATALOG_IDS.get(kind, ()):
        base += f"&catalog_ids[]={cid}"
    return base


@dataclass
class Deal:
    offer: Offer
    tier: str = ""  # VERIFIED | PRICE_ERROR | MEGA_DEAL | MARKET | BUNDLE_2X | NEAR_MISS
    vinted_median_pln: float | None = None
    vinted_offers: int = 0
    market_median_pln: float | None = None
    market_stores: int = 0
    estimated_profit_pln: float = 0.0
    multiplier: float = 0.0
    watchlist_match: str = ""
    rising_match: str = ""
    verified: bool = False
    note: str = ""
    vinted_query: str = ""  # zapytanie, ktore dalo wycene (albo proponowane)
    vinted_source: str = ""  # live_sku | live_model | cache | price_book | ""
    vinted_kind: str = ""    # shoes | shorts | sweat | jacket | pants | top | ...
    size_status: str = "unknown"  # good | single | extreme | unknown
    return_risk: str = ""  # niskie (PL) | srednie (DE/CZ) | wysokie (UE)
    fresh_drop: bool = False
    prev_price_pln: float | None = None
    bundle_cost_pln: float | None = None
    bundle_profit_pln: float | None = None
    bundle_multiplier: float | None = None
    code_cost_pln: float | None = None
    code_profit_pln: float | None = None
    code_multiplier: float | None = None

    def to_dict(self) -> dict:
        o = self.offer
        return {
            "tier": self.tier, "verified": self.verified,
            "store": o.store_name, "store_id": o.store_id,
            "title": o.title, "brand": o.brand, "category": o.category,
            "url": o.url, "image": o.image, "sizes": o.sizes, "sku": o.sku,
            "price_pln": o.price_pln, "original_price_pln": o.original_price_pln,
            "discount_pct": o.discount_pct,
            "omnibus_pln": o.omnibus_pln, "real_discount_pct": o.real_discount_pct,
            "shipping_pln": o.shipping_pln,
            "total_cost_pln": o.total_cost_pln,
            "vinted_median_pln": self.vinted_median_pln,
            "vinted_offers": self.vinted_offers,
            "vinted_url": vinted_search_url(self.vinted_query, new_only=True, kind=self.vinted_kind),
            "vinted_source": self.vinted_source,
            "market_median_pln": self.market_median_pln,
            "market_stores": self.market_stores,
            "profit_pln": self.estimated_profit_pln,
            "multiplier": self.multiplier,
            "watchlist_match": self.watchlist_match, "rising_match": self.rising_match, "note": self.note,
            "size_status": self.size_status,
            "return_risk": self.return_risk,
            "fresh_drop": self.fresh_drop,
            "prev_price_pln": self.prev_price_pln,
            "bundle_cost_pln": self.bundle_cost_pln,
            "bundle_profit_pln": self.bundle_profit_pln,
            "bundle_multiplier": self.bundle_multiplier,
            "promo_code": o.promo_code,
            "promo_price_pln": o.promo_price_pln,
            "promo_min_cart_pln": o.promo_min_cart_pln,
            "promo_discount_pct": o.promo_discount_pct,
            "code_cost_pln": self.code_cost_pln,
            "code_profit_pln": self.code_profit_pln,
            "code_multiplier": self.code_multiplier,
        }
