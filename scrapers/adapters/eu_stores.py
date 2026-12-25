"""Layer 2 — EU stores shipping to Poland (8 stores, EUR/GBP -> PLN + shipping).

Adapters:
  1. BstnAdapter        (bstn.com — DE)
  2. EndClothingAdapter (endclothing.com — UK/EU, Algolia/Next.js)
  3. SnsAdapter         (sneakersnstuff.com — SE/EU, Shopify JSON)
  4. AsphaltgoldAdapter (asphaltgold.com — DE, Shopify JSON)
  5. SvdAdapter         (sivasdescalzo.com — ES)
  6. SoleboxAdapter     (solebox.com — DE, SFCC/Demandware)
  7. FootLockerEuAdapter(footlocker.eu / .de / .pl)
  8. AsosAdapter        (asos.com — Catalog API JSON)
"""
from __future__ import annotations

import html as htmlmod
import json
import re
from typing import Any

from ..base import (
    NormalizedOffer,
    StoreAdapter,
    clean_text,
    extract_attr,
    extract_embedded_json,
    extract_next_data,
)


def _as_list(val: Any) -> list[Any]:
    return val if isinstance(val, list) else []


def _as_dict(val: Any) -> dict[str, Any]:
    return val if isinstance(val, dict) else {}


def _try_json(body: str) -> Any:
    s = (body or "").replace("\x00", "").lstrip("\ufeff").lstrip()
    if not s or s[0] not in "{[":
        return None
    try:
        return json.loads(s)
    except ValueError:
        return None


def _split_chunks(body: str, start_rx: re.Pattern[str], max_len: int = 18000) -> list[str]:
    starts = [m.start() for m in start_rx.finditer(body or "")]
    return [
        body[s:min(starts[i + 1] if i + 1 < len(starts) else len(body), s + max_len)]
        for i, s in enumerate(starts)
    ]


# ---------------------------------------------------------------------------
# 1. BSTN (DE -> PL)
# ---------------------------------------------------------------------------
class BstnAdapter(StoreAdapter):
    adapter_name = "bstn"
    _HITS_RX = re.compile(r'"hits"\s*:\s*(?=\[)')
    _CARD_RX = re.compile(r'<(?:li|div|article)\b[^>]*class="[^"]*(?:product-item|bstn-product-tile)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        hits = None
        if isinstance(raw_json, dict):
            hits = raw_json.get("hits") or raw_json.get("items") or raw_json.get("products")
            if hits is None and isinstance(raw_json.get("results"), list) and raw_json["results"]:
                hits = _as_dict(raw_json["results"][0]).get("hits")
        if hits is None:
            hits = extract_embedded_json(body, self._HITS_RX)

        if isinstance(hits, list):
            for it in hits:
                if not isinstance(it, dict):
                    continue
                price_node = _as_dict(it.get("price"))
                eur_node = _as_dict(price_node.get("EUR")) or price_node
                cur_p = eur_node.get("default") or eur_node.get("special") or it.get("special_price") or it.get("price")
                orig_p = eur_node.get("default_original_formated") or eur_node.get("original") or it.get("regular_price") or it.get("old_price")
                raw_sizes = _as_list(it.get("eu_sizes")) or _as_list(it.get("sizes")) or _as_list(it.get("available_sizes"))
                sizes = [str(s) for s in raw_sizes]
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or "",
                    price=cur_p,
                    original_price=orig_p,
                    currency=str(it.get("currency") or self.currency),
                    brand_hint=it.get("manufacturer") or it.get("brand") or "",
                    sku_hint=str(it.get("manufacturer_sku") or it.get("sku") or it.get("style_code") or ""),
                    colorway_hint=str(it.get("color") or it.get("colorway") or ""),
                    sizes=sizes,
                    image_url=it.get("image_url") or it.get("thumbnail_url") or it.get("image") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*product-item-link[^"]*"[^>]*>(.*?)</a>', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*special-price[^"]*"[^>]*>.*?class="price"[^>]*>([^<]+)<', card, re.I | re.S) or re.search(
                r'class="price"[^>]*>([^<]+)<', card, re.I
            )
            old_m = re.search(r'class="[^"]*old-price[^"]*"[^>]*>.*?class="price"[^>]*>([^<]+)<', card, re.I | re.S)
            sku_m = re.search(r'data-sku="([^"]+)"', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    sku_hint=sku_m.group(1) if sku_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 2. END. Clothing (Sale -> PL) — Algolia / __NEXT_DATA__ (NOT Shopify!)
# ---------------------------------------------------------------------------
class EndClothingAdapter(StoreAdapter):
    adapter_name = "end_clothing"

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        hits = None
        if isinstance(raw_json, dict):
            hits = raw_json.get("hits") or raw_json.get("products")
            if hits is None and isinstance(raw_json.get("results"), list) and raw_json["results"]:
                hits = _as_dict(raw_json["results"][0]).get("hits")
        if hits is None:
            nd = extract_next_data(body)
            if nd:
                pp = _as_dict(_as_dict(nd.get("props")).get("pageProps"))
                hits = pp.get("hits") or pp.get("products") or _as_dict(pp.get("initialResults")).get("hits")

        if isinstance(hits, list):
            for it in hits:
                if not isinstance(it, dict):
                    continue
                cur_p = it.get("final_price_eur") or it.get("final_price") or it.get("sale_price") or it.get("price")
                orig_p = it.get("full_price_eur") or it.get("full_price") or it.get("original_price")
                raw_sizes = _as_list(it.get("size_options")) or _as_list(it.get("sizes")) or _as_list(it.get("available_sizes"))
                sizes = [
                    str(s.get("label") or s.get("size") or s) if isinstance(s, dict) else str(s)
                    for s in raw_sizes
                ]
                slug = it.get("url_key") or it.get("slug") or ""
                p_url = it.get("url") or (f"https://www.endclothing.com/eu/{slug}.html" if slug else "")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=p_url,
                    price=cur_p,
                    original_price=orig_p,
                    currency=str(it.get("currency") or self.currency),
                    brand_hint=it.get("brand") or "",
                    sku_hint=str(it.get("sku") or it.get("supplier_sku") or it.get("model_code") or ""),
                    colorway_hint=str(it.get("colour") or it.get("color") or ""),
                    sizes=sizes,
                    image_url=it.get("small_image") or it.get("image") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 3. SNS (Sneakersnstuff) — Shopify JSON + JSON-LD fallback
# ---------------------------------------------------------------------------
class SnsAdapter(StoreAdapter):
    adapter_name = "sns"
    accept_json = True

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers = self.parse_shopify_json(body, url)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 4. Asphaltgold (DE -> PL) — Shopify JSON + JSON-LD fallback
# ---------------------------------------------------------------------------
class AsphaltgoldAdapter(StoreAdapter):
    adapter_name = "asphaltgold"
    accept_json = True

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers = self.parse_shopify_json(body, url)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 5. SVD (Sivasdescalzo — ES -> PL)
# ---------------------------------------------------------------------------
class SvdAdapter(StoreAdapter):
    adapter_name = "svd"
    _CARD_RX = re.compile(r'<(?:article|div|li)\b[^>]*class="[^"]*(?:product-card|product-item)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = None
        if isinstance(raw_json, dict):
            items = raw_json.get("products") or raw_json.get("items") or _as_dict(raw_json.get("data")).get("products")
        if items is None:
            nd = extract_next_data(body)
            if nd:
                pp = _as_dict(_as_dict(nd.get("props")).get("pageProps"))
                items = pp.get("products") or pp.get("items")

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                price_node = _as_dict(it.get("price"))
                brand_v = it.get("brand")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or it.get("url_key") or "",
                    price=price_node.get("final") or it.get("finalPrice") or it.get("salePrice") or it.get("price"),
                    original_price=price_node.get("regular") or it.get("regularPrice") or it.get("oldPrice"),
                    currency=str(price_node.get("currency") or it.get("currency") or self.currency),
                    brand_hint=brand_v if isinstance(brand_v, str) else _as_dict(brand_v).get("name", ""),
                    sku_hint=str(it.get("sku") or it.get("manufacturerCode") or ""),
                    colorway_hint=str(it.get("color") or ""),
                    sizes=[str(s.get("eu") or s.get("label") or s) if isinstance(s, dict) else str(s) for s in _as_list(it.get("sizes"))],
                    image_url=it.get("image") or it.get("thumbnail") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*(?:product-name|product-card__title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:price--sale|final-price|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:price--old|regular-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 6. Solebox (DE -> PL, SFCC / Demandware)
# ---------------------------------------------------------------------------
class SoleboxAdapter(StoreAdapter):
    adapter_name = "solebox"
    _CARD_RX = re.compile(r'<(?:div|article)\b[^>]*(?:class="[^"]*b-product-tile[^"]*"|data-pid="[^"]+")', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for card in _split_chunks(body, self._CARD_RX):
            tag = card[:card.find(">") + 1]
            gtm_raw = extract_attr(tag, "data-gtm") or extract_attr(card[:600], "data-gtm")
            gtm: dict[str, Any] = {}
            if gtm_raw:
                try:
                    gtm = _as_dict(json.loads(htmlmod.unescape(gtm_raw)))
                except ValueError:
                    gtm = {}
            pid = extract_attr(tag, "data-pid")
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*(?:b-product-tile-name|product-name)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            brand_m = re.search(r'class="[^"]*(?:b-product-tile-brand|product-brand)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:b-product-tile-price-sale|sales|price-sale)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:b-product-tile-price-regular|strike-through|price-old)[^"]*"[^>]*>([^<]+)<', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)

            title = gtm.get("name") or (
                " ".join(p for p in [clean_text(brand_m.group(1)) if brand_m else "", clean_text(name_m.group(1)) if name_m else ""] if p)
            )
            price = gtm.get("price") or (price_m.group(1) if price_m else 0)
            orig = gtm.get("originalPrice") or (old_m.group(1) if old_m else None)
            if title and price and href_m:
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1),
                    price=price,
                    original_price=orig,
                    brand_hint=gtm.get("brand") or (brand_m.group(1) if brand_m else ""),
                    sku_hint=str(gtm.get("variant") or gtm.get("sku") or pid),
                    sizes=sizes or _as_list(gtm.get("sizes")),
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 7. Foot Locker EU (.eu / .de / .pl)
# ---------------------------------------------------------------------------
class FootLockerEuAdapter(StoreAdapter):
    adapter_name = "footlocker_eu"
    _CARD_RX = re.compile(r'<(?:li|div)\b[^>]*class="[^"]*product-container[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        products = None
        if isinstance(raw_json, dict):
            products = raw_json.get("products") or raw_json.get("items")
        if isinstance(products, list):
            for it in products:
                if not isinstance(it, dict):
                    continue
                price_d = _as_dict(it.get("price"))
                orig_d = _as_dict(it.get("originalPrice"))
                cur_p = price_d.get("value") if price_d else it.get("price")
                orig_p = orig_d.get("value") if orig_d else it.get("originalPrice")
                cur = price_d.get("currencyIso") or it.get("currency") or self.currency
                o = self.build_offer(
                    title=it.get("name") or "",
                    url=it.get("url") or "",
                    price=cur_p,
                    original_price=orig_p,
                    currency=str(cur),
                    brand_hint=it.get("brand") or "",
                    sku_hint=str(it.get("sku") or it.get("vendorCode") or it.get("styleCode") or ""),
                    colorway_hint=str(it.get("color") or ""),
                    sizes=[str(s.get("name") or s) if isinstance(s, dict) else str(s) for s in _as_list(it.get("sizes"))],
                    image_url=it.get("image") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*class="[^"]*ProductCard-link[^"]*"[^>]*href="([^"]+)"', card, re.I) or re.search(
                r'<a\b[^>]*href="([^"]+)"', card, re.I
            )
            name_m = re.search(r'class="[^"]*ProductName-primary[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*ProductPrice-final[^"]*"[^>]*>([^<]+)<', card, re.I) or re.search(
                r'class="[^"]*ProductPrice[^"]*"[^>]*>([^<]+)<', card, re.I
            )
            old_m = re.search(r'class="[^"]*ProductPrice-original[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-sku="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    sku_hint=sku_m.group(1) if sku_m else "",
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 8. ASOS (EU -> PL, Catalog Search API JSON + HTML fallback)
# ---------------------------------------------------------------------------
class AsosAdapter(StoreAdapter):
    adapter_name = "asos"
    _CARD_RX = re.compile(r'<article\b[^>]*data-auto-id=["\']productTile["\']', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        if isinstance(raw_json, dict) and isinstance(raw_json.get("products"), list):
            for it in raw_json["products"]:
                if not isinstance(it, dict):
                    continue
                price_d = it.get("price") if isinstance(it.get("price"), dict) else {}
                cur_val = (price_d.get("current") or {}).get("value") if isinstance(price_d.get("current"), dict) else price_d.get("current")
                prev_val = (price_d.get("previous") or {}).get("value") if isinstance(price_d.get("previous"), dict) else price_d.get("previous")
                cur_code = price_d.get("currency") or self.currency
                img = str(it.get("imageUrl") or "")
                if img and not img.startswith("http"):
                    img = "https://" + img.lstrip("/")
                p_url = str(it.get("url") or "")
                if p_url and not p_url.startswith("http"):
                    p_url = "https://www.asos.com/" + p_url.lstrip("/")
                o = self.build_offer(
                    title=it.get("name") or "",
                    url=p_url,
                    price=cur_val,
                    original_price=prev_val,
                    currency=str(cur_code),
                    brand_hint=it.get("brandName") or "",
                    sku_hint=str(it.get("productCode") or it.get("styleCode") or it.get("sku") or ""),
                    colorway_hint=str(it.get("colour") or ""),
                    sizes=[str(s) for s in _as_list(it.get("sizes"))],
                    image_url=img,
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'<h2\b[^>]*>(.*?)</h2>', card, re.I | re.S)
            price_m = re.search(r'data-auto-id="productTileSaleAmount"[^>]*>([^<]+)<', card, re.I) or re.search(
                r'data-auto-id="productTilePrice"[^>]*>([^<]+)<', card, re.I
            )
            old_m = re.search(r'data-auto-id="productTilePrice"[^>]*>([^<]+)<', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if (old_m and old_m.group(1) != price_m.group(1)) else None,
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


EU_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "bstn": BstnAdapter,
    "end_clothing": EndClothingAdapter,
    "sns": SnsAdapter,
    "asphaltgold": AsphaltgoldAdapter,
    "svd": SvdAdapter,
    "solebox": SoleboxAdapter,
    "footlocker_eu": FootLockerEuAdapter,
    "asos": AsosAdapter,
}
