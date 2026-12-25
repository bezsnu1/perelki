"""Wave 8 — 10 additional high-yield PL & EU resell store adapters (33 -> 43 stores!).

Zero overlap with the existing 33 stores in config/stores.json.
Every adapter inherits from StoreAdapter, is chaos/fuzz-hardened (`_as_dict`, `_as_list`,
null-byte/BOM safe), and implements the full cascade:
  API / Embedded JSON (Shopify / __NEXT_DATA__ / Catalog API / GTM) -> JSON-LD -> HTML fallback,
with automatic EUR -> PLN conversion, free-shipping thresholds, 6-brand SKU extraction,
and brand-specific US/UK/CM -> EU size normalization.

New PL Retail & Basketball/Sneaker Boutiques (5 -> 19 PL retail total):
  1. SkstorePlAdapter     (skstore.eu — Sklep Koszykarza, PL, PLN)
  2. AtafPlAdapter        (ataf.pl — ATAF, PL, PLN)
  3. Chmielna20PlAdapter  (chmielna20.pl — Chmielna20 Lab, PL, PLN)
  4. RunColorsPlAdapter   (runcolors.pl — RunColors, PL, PLN)
  5. BasketZonePlAdapter  (basketzone.pl — BasketZone, PL, PLN)

New EU -> PL Sneaker Boutiques (5 -> 21 EU retail total):
  6. FootshopEuAdapter    (footshop.eu — CZ/EU -> PL, EUR, 0% duty)
  7. QueensEuAdapter      (queens.global — CZ/EU -> PL, EUR, 0% duty)
  8. SneakerbaasEuAdapter (sneakerbaas.com — NL/EU -> PL, EUR, Shopify JSON)
  9. ShinzoEuAdapter      (shinzo.paris — FR/EU -> PL, EUR, 0% duty)
 10. SlamJamEuAdapter     (slamjam.com — IT/EU -> PL, EUR, Shopify/Catalog JSON)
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
    parse_price,
)


def _as_dict(val: Any) -> dict[str, Any]:
    return val if isinstance(val, dict) else {}


def _as_list(val: Any) -> list[Any]:
    return val if isinstance(val, list) else []


def _try_json(body: str) -> Any:
    s = str(body or "").replace("\x00", "").lstrip("\ufeff").lstrip()
    if not s or s[0] not in "{[":
        return None
    try:
        return json.loads(s)
    except ValueError:
        return None


def _split_chunks(body: str, start_rx: re.Pattern[str], max_len: int = 18000) -> list[str]:
    safe_body = str(body or "").replace("\x00", "")
    starts = [m.start() for m in start_rx.finditer(safe_body)]
    return [
        safe_body[s:min(starts[i + 1] if i + 1 < len(starts) else len(safe_body), s + max_len)]
        for i, s in enumerate(starts)
    ]


def _extract_sizes(raw: Any) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    items = raw if isinstance(raw, list) else [raw]
    for entry in items:
        if isinstance(entry, dict):
            if entry.get("available") is False or entry.get("inStock") is False or entry.get("in_stock") is False:
                continue
            if entry.get("stock") == 0 or entry.get("quantity") == 0:
                continue
            tok = str(
                entry.get("eu")
                or entry.get("sizeEU")
                or entry.get("label")
                or entry.get("size")
                or entry.get("name")
                or entry.get("value")
                or ""
            ).strip()
        else:
            tok = str(entry).strip()
        if tok:
            out.append(tok)
    return out


class _CatalogAndHtmlAdapter(StoreAdapter):
    """Chaos-hardened base supporting Catalog JSON / __NEXT_DATA__ -> JSON-LD -> HTML tiles."""

    _CARD_RX = re.compile(
        r'<(?:article|div|li)\b[^>]*class="(?:[^"]*\s)?(?:product-item|product-tile|product-card|product-box|product|item-product|grid-product|product-miniature)(?=\s|")[^"]*"',
        re.I,
    )
    _EMBEDDED_RX = re.compile(r'"(?:products|items)"\s*:\s*(?=\[)')

    def _parse_items_list(self, items: list[Any], url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            price_d = _as_dict(it.get("price"))
            prices_d = _as_dict(it.get("prices"))
            cur_p = (
                price_d.get("final")
                or price_d.get("current")
                or price_d.get("sale")
                or price_d.get("amount")
                or price_d.get("value")
                or prices_d.get("sale")
                or prices_d.get("final")
                or it.get("salePrice")
                or it.get("finalPrice")
                or it.get("promoPrice")
                or it.get("price")
            )
            orig_p = (
                price_d.get("regular")
                or price_d.get("old")
                or price_d.get("compareAt")
                or price_d.get("was")
                or prices_d.get("regular")
                or it.get("regularPrice")
                or it.get("oldPrice")
                or it.get("compareAtPrice")
                or it.get("retailPrice")
            )
            cur_code = str(
                price_d.get("currency")
                or prices_d.get("currency")
                or it.get("currency")
                or self.currency
            )
            brand_v = it.get("brand") or it.get("manufacturer") or it.get("vendor")
            brand_hint = brand_v if isinstance(brand_v, str) else _as_dict(brand_v).get("name", "")
            img_v = it.get("image") or it.get("imageUrl") or it.get("thumbnail") or ""
            if isinstance(img_v, dict):
                img_v = img_v.get("url") or img_v.get("src") or ""
            elif isinstance(img_v, list) and img_v:
                first_img = img_v[0]
                img_v = first_img.get("url") or first_img.get("src") or "" if isinstance(first_img, dict) else str(first_img)

            o = self.build_offer(
                title=it.get("name") or it.get("title") or "",
                url=it.get("url") or it.get("href") or it.get("slug") or "",
                price=cur_p,
                original_price=orig_p,
                currency=cur_code,
                brand_hint=brand_hint,
                sku_hint=str(
                    it.get("styleCode")
                    or it.get("manufacturerCode")
                    or it.get("producerCode")
                    or it.get("mpn")
                    or it.get("sku")
                    or it.get("code")
                    or ""
                ),
                colorway_hint=str(it.get("colorway") or it.get("color") or ""),
                sizes=_extract_sizes(it.get("sizes") or it.get("availableSizes") or it.get("variants") or []),
                image_url=str(img_v),
                base_url=url,
            )
            if o:
                offers.append(o)
        return offers

    def _parse_html_cards(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for card in _split_chunks(body, self._CARD_RX):
            tag = card[:card.find(">") + 1]
            gtm_raw = (
                extract_attr(tag, "data-gtm")
                or extract_attr(tag, "data-gtm-product")
                or extract_attr(card[:600], "data-gtm-product")
            )
            gtm: dict[str, Any] = {}
            if gtm_raw:
                try:
                    gtm = _as_dict(json.loads(htmlmod.unescape(gtm_raw)))
                except ValueError:
                    gtm = {}
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            brand_m = re.search(
                r'class="[^"]*(?:product-brand|brand|manufacturer|vendor)[^"]*"[^>]*>(.*?)</',
                card,
                re.I | re.S,
            )
            name_m = (
                re.search(
                    r'class="[^"]*(?:product-name|product-title|product__title|title|name)[^"]*"[^>]*>(.*?)</',
                    card,
                    re.I | re.S,
                )
                or re.search(r'<h[234]\b[^>]*>(.*?)</h[234]>', card, re.I | re.S)
            )
            price_m = (
                re.search(
                    r'class="[^"]*(?:price--sale|sale-price|special-price|price-current|final-price|promo-price|current-price)[^"]*"[^>]*>([^<]+)<',
                    card,
                    re.I,
                )
                or re.search(r'class="[^"]*(?:price|product-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            )
            old_m = re.search(
                r'class="[^"]*(?:price--old|old-price|regular-price|compare-at-price|price-regular|strike|was-price)[^"]*"[^>]*>([^<]+)<',
                card,
                re.I,
            )
            sku_m = re.search(r'data-(?:sku|mpn|style-code|product-code|code)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)

            title = str(gtm.get("name") or "") or " ".join(
                p for p in [clean_text(brand_m.group(1)) if brand_m else "", clean_text(name_m.group(1)) if name_m else ""] if p
            )
            price = gtm.get("price") or (price_m.group(1) if price_m else 0)
            orig = gtm.get("oldPrice") or gtm.get("regularPrice") or (old_m.group(1) if old_m else None)
            if title and price and href_m:
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1),
                    price=price,
                    original_price=orig,
                    brand_hint=str(gtm.get("brand") or (brand_m.group(1) if brand_m else "")),
                    sku_hint=str(gtm.get("sku") or gtm.get("mpn") or (sku_m.group(1) if sku_m else "")),
                    sizes=sizes or _extract_sizes(gtm.get("sizes") or []),
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        raw_json = _try_json(body)
        if isinstance(raw_json, dict):
            # Support Shopify JSON directly if served
            if isinstance(raw_json.get("products"), list) and raw_json["products"] and isinstance(raw_json["products"][0], dict) and "variants" in raw_json["products"][0]:
                sh = self.parse_shopify_json(body, url)
                if sh:
                    return sh
            items = (
                raw_json.get("products")
                or raw_json.get("items")
                or raw_json.get("hits")
                or _as_dict(raw_json.get("data")).get("products")
                or _as_dict(raw_json.get("data")).get("items")
            )
            if isinstance(items, list):
                parsed = self._parse_items_list(items, url)
                if parsed:
                    return parsed

        nd = extract_next_data(body)
        if nd:
            pp = _as_dict(_as_dict(nd.get("props")).get("pageProps"))
            items = (
                pp.get("products")
                or pp.get("items")
                or _as_dict(pp.get("catalog")).get("products")
                or _as_dict(pp.get("catalog")).get("items")
                or _as_dict(pp.get("initialState")).get("products")
            )
            if isinstance(items, list):
                parsed = self._parse_items_list(items, url)
                if parsed:
                    return parsed

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        embedded = extract_embedded_json(body, self._EMBEDDED_RX)
        if isinstance(embedded, list):
            parsed = self._parse_items_list(embedded, url)
            if parsed:
                return parsed

        return self._parse_html_cards(body, url)


# ---------------------------------------------------------------------------
# PL Retail / Basketball & Sneaker Boutiques (5 new -> 19 PL retail total)
# ---------------------------------------------------------------------------
class _PolishListingAdapter(_CatalogAndHtmlAdapter):
    """SK Store and Warsaw Sneaker Store attach product data to the main link, not colour swatches."""

    _LISTING = re.compile(r'<div\b[^>]*\sclass="listing-product(?:\s[^"]*)?"', re.I)

    def _parse_html_cards(self, body: str, url: str) -> list[NormalizedOffer]:
        cards = _split_chunks(body, self._LISTING, 48000)
        if not cards:
            return super()._parse_html_cards(body, url)
        offers = []
        for card in cards:
            link = re.search(r'<a\b[^>]*\sclass="listing-product__link(?:\s[^"]*)?"[^>]*>', card, re.I)
            if not link:
                continue
            href = extract_attr(link.group(), "href")
            item = _as_dict(_try_json(extract_attr(link.group(), "data-ga")))
            price = parse_price(item.get("price"))
            if not href or not price or item.get("currency", "PLN") != "PLN":
                continue
            sizes = re.findall(r'<li class="listing-product__size">\s*([\d.,]+)\s*</li>', card)
            discount = parse_price(item.get("discount"))
            offer = self.build_offer(
                title=item.get("item_name") or extract_attr(link.group(), "title"),
                url=href, base_url=url, price=price,
                original_price=price + discount if discount else None,
                brand_hint=item.get("item_brand") or "", sku_hint=str(item.get("item_id") or ""),
                sizes=sizes, image_url=extract_attr(card, "data-src"),
            )
            if offer:
                offers.append(offer)
        return offers


class SkstorePlAdapter(_PolishListingAdapter):
    """Sklep Koszykarza (skstore.eu) — PL basketball & Jordan/Nike retro drops & sale."""
    adapter_name = "skstore_pl"


class AtafPlAdapter(_CatalogAndHtmlAdapter):
    """ATAF (ataf.pl) — Polish hyped sneaker boutique (Nike/Jordan/NB/Asics/adidas)."""
    adapter_name = "ataf_pl"

    def _parse_html_cards(self, body: str, url: str) -> list[NormalizedOffer]:
        cards = _split_chunks(body, re.compile(r'<div\b[^>]*\sdata-producer="[^"]*"[^>]*\bproduct-main-wrap\b', re.I))
        if not cards:
            return super()._parse_html_cards(body, url)
        offers = []
        for card in cards:
            link = re.search(r'<a\b[^>]*\sclass="prodimage\b[^"]*"[^>]*>', card, re.I)
            # Ignore prices requiring a coupon, delivery fees and the 30-day reference price.
            price = re.search(r'<div class="price f-row"[^>]*>.{0,400}?<em[^>]*>([^<]+)<', card, re.S)
            if not link or not price or not extract_attr(link.group(), "href"):
                continue
            offer = self.build_offer(
                title=extract_attr(link.group(), "title"), brand_hint=extract_attr(card, "data-producer"),
                price=price[1], url=extract_attr(link.group(), "href"), base_url=url,
                image_url=extract_attr(card, "data-src"),
            )
            if offer:
                offers.append(offer)
        return offers


class Chmielna20PlAdapter(_PolishListingAdapter):
    """Chmielna20 Lab (chmielna20.pl) — Warsaw flagship streetwear & sneaker boutique."""
    adapter_name = "chmielna20_pl"


class RunColorsPlAdapter(_CatalogAndHtmlAdapter):
    """RunColors (runcolors.pl) — Polish runner & sneaker specialist (NB/Asics/adidas/Nike)."""
    adapter_name = "runcolors_pl"


class BasketZonePlAdapter(_CatalogAndHtmlAdapter):
    """BasketZone (basketzone.pl) — Polish Air Jordan & Nike Basketball specialist."""
    adapter_name = "basketzone_pl"


# ---------------------------------------------------------------------------
# EU -> PL Sneaker Boutiques (5 new -> 21 EU retail total, EUR 0% duty)
# ---------------------------------------------------------------------------
class FootshopEuAdapter(_CatalogAndHtmlAdapter):
    """Footshop (footshop.eu) — CZ/EU -> PL flagship with frequent flash sales (EUR, 0% duty)."""
    adapter_name = "footshop_eu"
    accept_json = True


class QueensEuAdapter(_CatalogAndHtmlAdapter):
    """Queens (queens.global) — CZ/EU -> PL streetwear & sneaker store (EUR, 0% duty)."""
    adapter_name = "queens_eu"
    accept_json = False

    _MICRODATA = re.compile(r'<div\b[^>]*itemtype="[^"]*schema\.org/Product\b[^"]*"', re.I)

    def _parse_html_cards(self, body: str, url: str) -> list[NormalizedOffer]:
        cards = _split_chunks(body, self._MICRODATA, 32000)
        if not cards:
            return super()._parse_html_cards(body, url)
        offers = []
        for card in cards:
            tags = re.findall(r'<(?:meta|link)\b[^>]*\sitemprop="[^"]+"[^>]*>', card, re.I)
            data = {extract_attr(t, "itemprop"): extract_attr(t, "content") or extract_attr(t, "href") for t in tags}
            if not data.get("url") or not data.get("availability", "").lower().endswith("/instock"):
                continue
            original = re.search(r'class="ProductPrice_oldPrice_[^"]*">([^<]+)<', card)
            offer = self.build_offer(
                title=data.get("name", ""), sku_hint=data.get("sku", ""), brand_hint=data.get("brand", ""),
                price=data.get("price"), currency=data.get("priceCurrency", "EUR"),
                original_price=original[1] if original else None, image_url=data.get("image", ""),
                url=data["url"], base_url=url,
            )
            if offer:
                offers.append(offer)
        return offers


class SneakerbaasEuAdapter(_CatalogAndHtmlAdapter):
    """Sneakerbaas (sneakerbaas.com) — NL/EU -> PL sneaker boutique (EUR, 0% duty)."""
    adapter_name = "sneakerbaas_eu"

    _THUMB = re.compile(r'<div class="product-overview__product(?:\s[^"]*)?"', re.I)

    def _parse_html_cards(self, body: str, url: str) -> list[NormalizedOffer]:
        cards = _split_chunks(body, self._THUMB)
        if not cards:
            return super()._parse_html_cards(body, url)
        offers = []
        for card in cards:
            link = re.search(r'<a\b[^>]*class="thumbnail__anchor"[^>]*>', card)
            price = re.search(r'class="thumbnail__special-price">([^<]+)<', card)
            regular = re.search(r'class="thumbnail__price(?:\s[^"]*)?">([^<]+)<', card)
            if not link or not price or not extract_attr(link.group(), "href"):
                continue
            offer = self.build_offer(
                title=extract_attr(link.group(), "title"), price=price[1],
                original_price=regular[1] if regular else None,
                url=extract_attr(link.group(), "href"), base_url=url, image_url=extract_attr(card, "src"),
            )
            if offer:
                offers.append(offer)
        return offers


class ShinzoEuAdapter(_CatalogAndHtmlAdapter):
    """Shinzo Paris (shinzo.paris) — FR/EU -> PL Tier-0 hoops & sneaker boutique (EUR, 0% duty)."""
    adapter_name = "shinzo_eu"

    def _parse_html_cards(self, body: str, url: str) -> list[NormalizedOffer]:
        if "product_img_link" not in body:
            return super()._parse_html_cards(body, url)
        offers = []
        for card in _split_chunks(body, self._CARD_RX):
            link = re.search(r'<a\b[^>]*class="product_img_link\b[^"]*"[^>]*>', card)
            price = re.search(r'<span class="price product-price\b[^"]*"[^>]*>([^<]+)<', card)
            old = re.search(r'<span class="old-price product-price\b[^"]*"[^>]*>([^<]+)<', card)
            if not link or not price or not extract_attr(link.group(), "href"):
                continue
            offer = self.build_offer(
                title=extract_attr(link.group(), "title"), price=price[1], original_price=old[1] if old else None,
                url=extract_attr(link.group(), "href"), base_url=url, image_url=extract_attr(card, "src"),
            )
            if offer:
                offers.append(offer)
        return offers


class SlamJamEuAdapter(_CatalogAndHtmlAdapter):
    """Slam Jam (slamjam.com) — IT/EU -> PL Milan Tier-0 streetwear & Salomon/Asics/NB (EUR, 0% duty)."""
    adapter_name = "slamjam_eu"
    accept_json = True


WAVE8_PL_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "skstore_pl": SkstorePlAdapter,
    "ataf_pl": AtafPlAdapter,
    "chmielna20_pl": Chmielna20PlAdapter,
    "runcolors_pl": RunColorsPlAdapter,
    "basketzone_pl": BasketZonePlAdapter,
}

WAVE8_EU_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "footshop_eu": FootshopEuAdapter,
    "queens_eu": QueensEuAdapter,
    "sneakerbaas_eu": SneakerbaasEuAdapter,
    "shinzo_eu": ShinzoEuAdapter,
    "slamjam_eu": SlamJamEuAdapter,
}

WAVE8_ADAPTERS: dict[str, type[StoreAdapter]] = {
    **WAVE8_PL_ADAPTERS,
    **WAVE8_EU_ADAPTERS,
}
