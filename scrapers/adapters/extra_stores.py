"""Wave 3 — 10 additional high-yield EU & PL resell store adapters.

Zero overlap with the existing 23 stores in config/stores.json.
Every adapter inherits from StoreAdapter and follows the cascade:
  API / Embedded JSON (Shopify / Mesh / SFCC / __NEXT_DATA__ / GTM) -> JSON-LD -> HTML fallback,
with automatic EUR/GBP -> PLN currency conversion, EU/PL shipping, UK/US/EU size normalization,
HOT size tagging, and 6-brand SKU extraction.

New EU Retail Adapters (8):
  1. FootpatrolAdapter          (footpatrol.com — UK, GBP -> PLN)
  2. SizeUkAdapter              (size.co.uk — UK, GBP -> PLN)
  3. CourirAdapter              (courir.com — FR/EU, EUR -> PLN)
  4. AfewStoreAdapter           (en.afew-store.com — DE, EUR -> PLN, Shopify JSON)
  5. FourtyThreeEinhalbAdapter  (43einhalb.com — DE, EUR -> PLN)
  6. OverkillAdapter            (overkillshop.com — DE, EUR -> PLN, Shopify JSON)
  7. NakedCphAdapter            (nakedcph.com — DK/EU, EUR -> PLN, Shopify JSON)
  8. KithEuAdapter              (eu.kith.com — EU, EUR -> PLN, Shopify JSON)

New PL Retail / Off-Price Adapters (2):
  9. IntersportPlAdapter        (intersport.pl — PL, PLN)
 10. HalfPricePlAdapter         (halfprice.eu/pl — PL, PLN)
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


def _as_dict(val: Any) -> dict[str, Any]:
    return val if isinstance(val, dict) else {}


def _try_json(body: str) -> Any:
    s = str(body or "").replace("\x00", "").lstrip("\ufeff").lstrip()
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


def _extract_sizes_from_node(raw: Any, *, default_prefix: str = "") -> list[str]:
    """Extract string size tokens from diverse JSON shapes (lists of strings/dicts)."""
    if not raw:
        return []
    out: list[str] = []
    items = raw if isinstance(raw, list) else [raw]
    for entry in items:
        if isinstance(entry, dict):
            if entry.get("available") is False or entry.get("inStock") is False or entry.get("in_stock") is False:
                continue
            if entry.get("stock") == 0 or entry.get("qty") == 0:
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
        if not tok:
            continue
        if default_prefix and re.match(r"^\d{1,2}(?:[.,]5)?$", tok):
            val = float(tok.replace(",", "."))
            if val <= 16.0:
                tok = f"{default_prefix} {tok}"
        out.append(tok)
    return out


class _ShopifyEuBoutiqueAdapter(StoreAdapter):
    """Shared base for EU Shopify boutiques (AFEW, Overkill, Naked CPH, Kith EU) with JSON + JSON-LD + HTML fallback."""

    accept_json = True
    _CARD_RX = re.compile(
        r'<(?:article|div|li)\b[^>]*class="(?:[^"]*\s)?(?:product-card|product-item|grid-product|product-grid-item|card-wrapper)(?=\s|")[^"]*"',
        re.I,
    )

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers = self.parse_shopify_json(body, url)
        if offers:
            return offers

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        # HTML card fallback (when Shopify collection HTML is served instead of products.json)
        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]*/products/[^"]+)"', card, re.I) or re.search(
                r'<a\b[^>]*href="([^"]+)"', card, re.I
            )
            title_m = (
                re.search(r'class="[^"]*(?:product-card__title|product-title|card__heading|grid-product__title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
                or re.search(r'<h[234]\b[^>]*>(.*?)</h[234]>', card, re.I | re.S)
            )
            vendor_m = re.search(r'class="[^"]*(?:product-card__vendor|product-vendor|grid-product__vendor|brand)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = (
                re.search(r'class="[^"]*(?:price-item--sale|price--sale|sale-price|current-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
                or re.search(r'class="[^"]*(?:price-item--regular|product-price|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            )
            old_m = re.search(r'class="[^"]*(?:price-item--compare|compare-at-price|price--compare|was-price|old-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:sku|style-code|product-sku)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)
            if href_m and title_m and price_m:
                o = self.build_offer(
                    title=title_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    brand_hint=vendor_m.group(1) if vendor_m else "",
                    sku_hint=sku_m.group(1) if sku_m else "",
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


class _JdMeshUkAdapter(StoreAdapter):
    """Shared JD Mesh UK storefront parser used by Footpatrol and size? (GBP -> PLN, UK -> EU sizes)."""

    _DATA_LAYER_RX = re.compile(r'(?:"products"|items)\s*:\s*(?=\[)')
    _CARD_RX = re.compile(r'<(?:li|div|article)\b[^>]*class="[^"]*(?:productListItem|itemContainer|product-tile)[^"]*"', re.I)

    def _parse_mesh_items(self, items: list[Any], url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            price_node = it.get("price") if isinstance(it.get("price"), dict) else {}
            cur_p = (
                price_node.get("now")
                or price_node.get("sale")
                or price_node.get("amount")
                or it.get("salePrice")
                or it.get("nowPrice")
                or it.get("price")
            )
            orig_p = (
                price_node.get("was")
                or price_node.get("previous")
                or price_node.get("rrp")
                or it.get("wasPrice")
                or it.get("previousPrice")
                or it.get("originalPrice")
            )
            cur = str(price_node.get("currency") or it.get("currency") or self.currency)
            raw_sizes = it.get("sizes") or it.get("availableSizes") or it.get("sizeOptions") or []
            sizes = _extract_sizes_from_node(raw_sizes, default_prefix="UK")
            img_raw = it.get("image") or it.get("mainImage") or it.get("imageUrl") or ""
            if isinstance(img_raw, dict):
                img_raw = img_raw.get("url") or img_raw.get("src") or ""
            o = self.build_offer(
                title=it.get("name") or it.get("title") or "",
                url=it.get("url") or it.get("productUrl") or it.get("href") or "",
                price=cur_p,
                original_price=orig_p,
                currency=cur,
                brand_hint=it.get("brand") if isinstance(it.get("brand"), str) else _as_dict(it.get("brand")).get("name", ""),
                sku_hint=str(it.get("styleCode") or it.get("manufacturerCode") or it.get("sku") or it.get("plu") or ""),
                colorway_hint=str(it.get("colour") or it.get("color") or ""),
                sizes=sizes,
                image_url=str(img_raw),
                base_url=url,
            )
            if o:
                offers.append(o)
        return offers

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        raw_json = _try_json(body)
        if isinstance(raw_json, dict):
            items = (
                raw_json.get("products")
                or raw_json.get("items")
                or _as_dict(raw_json.get("data")).get("products")
            )
            if items is None and isinstance(raw_json.get("results"), list) and raw_json["results"]:
                first = raw_json["results"][0]
                if isinstance(first, dict):
                    items = first.get("hits") or first.get("products")
            if isinstance(items, list):
                parsed = self._parse_mesh_items(items, url)
                if parsed:
                    return parsed

        embedded = extract_embedded_json(body, self._DATA_LAYER_RX)
        if isinstance(embedded, list):
            parsed = self._parse_mesh_items(embedded, url)
            if parsed:
                return parsed

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        # HTML fallback for JD Mesh PLP tiles (Footpatrol / size?)
        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*class="[^"]*(?:itemImage|itemTitle|product-link)[^"]*"[^>]*href="([^"]+)"', card, re.I) or re.search(
                r'<a\b[^>]*href="([^"]+)"', card, re.I
            )
            title_m = (
                re.search(r'class="[^"]*itemTitle[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
                or re.search(r'data-e2e="product-listing-name"[^>]*>(.*?)</', card, re.I | re.S)
            )
            now_m = (
                re.search(r'class="[^"]*(?:now|pri-now|price-sale)[^"]*"[^>]*>([^<]+)<', card, re.I)
                or re.search(r'class="[^"]*pri[^"]*"[^>]*>([^<]+)<', card, re.I)
            )
            was_m = re.search(r'class="[^"]*(?:was|pri-was|price-old)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:style-code|productsku|sku)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            raw_sz = re.findall(r'data-size="([^"]+)"', card, re.I)
            sizes = _extract_sizes_from_node(raw_sz, default_prefix="UK")
            if href_m and title_m and now_m:
                o = self.build_offer(
                    title=title_m.group(1),
                    url=href_m.group(1),
                    price=now_m.group(1),
                    original_price=was_m.group(1) if was_m else None,
                    sku_hint=sku_m.group(1) if sku_m else "",
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 1. Footpatrol (UK -> PL, GBP -> PLN)
# ---------------------------------------------------------------------------
class FootpatrolAdapter(_JdMeshUkAdapter):
    adapter_name = "footpatrol"


# ---------------------------------------------------------------------------
# 2. size? (UK -> PL, GBP -> PLN)
# ---------------------------------------------------------------------------
class SizeUkAdapter(_JdMeshUkAdapter):
    adapter_name = "size_uk"


# ---------------------------------------------------------------------------
# 3. Courir (FR/EU -> PL, SFCC / Demandware, EUR -> PLN)
# ---------------------------------------------------------------------------
class CourirAdapter(StoreAdapter):
    adapter_name = "courir"
    _CARD_RX = re.compile(r'<(?:li|div|article)\b[^>]*class="[^"]*(?:product-tile|grid-tile|product__tile)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        if isinstance(raw_json, dict):
            items = raw_json.get("products") or raw_json.get("hits") or raw_json.get("items")
            if isinstance(items, list):
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    price_node = it.get("price") if isinstance(it.get("price"), dict) else {}
                    cur_p = price_node.get("sales") or price_node.get("sale") or it.get("salePrice") or it.get("price")
                    orig_p = price_node.get("list") or price_node.get("regular") or it.get("listPrice") or it.get("oldPrice")
                    if isinstance(cur_p, dict):
                        cur_p = cur_p.get("value") or cur_p.get("decimalPrice")
                    if isinstance(orig_p, dict):
                        orig_p = orig_p.get("value") or orig_p.get("decimalPrice")
                    o = self.build_offer(
                        title=it.get("name") or it.get("productName") or "",
                        url=it.get("url") or it.get("pdpUrl") or "",
                        price=cur_p,
                        original_price=orig_p,
                        currency=str(it.get("currency") or self.currency),
                        brand_hint=it.get("brand") or "",
                        sku_hint=str(it.get("manufacturerSku") or it.get("styleCode") or it.get("sku") or it.get("id") or ""),
                        colorway_hint=str(it.get("color") or ""),
                        sizes=_extract_sizes_from_node(it.get("sizes") or it.get("availableSizes") or []),
                        image_url=it.get("image") or it.get("imageUrl") or "",
                        base_url=url,
                    )
                    if o:
                        offers.append(o)
        if offers:
            return offers

        # SFCC data-tc-product / HTML tiles
        for card in _split_chunks(body, self._CARD_RX):
            tag = card[:card.find(">") + 1]
            tc_raw = extract_attr(tag, "data-tc-product") or extract_attr(card[:700], "data-tc-product") or extract_attr(tag, "data-gtm")
            tc: dict[str, Any] = {}
            if tc_raw:
                try:
                    tc = _as_dict(json.loads(htmlmod.unescape(tc_raw)))
                except ValueError:
                    tc = {}
            href_m = re.search(r'<a\b[^>]*class="[^"]*(?:product__link|name-link|thumb-link)[^"]*"[^>]*href="([^"]+)"', card, re.I) or re.search(
                r'<a\b[^>]*href="([^"]+)"', card, re.I
            )
            name_m = re.search(r'class="[^"]*(?:product__name|product-name)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            brand_m = re.search(r'class="[^"]*(?:product__brand|product-brand)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            sale_m = re.search(r'class="[^"]*(?:price-sales|default-price|product__price--sale)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:price-standard|product__price--old|strike)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:sku|pid|reference)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)

            title = tc.get("name") or " ".join(
                p for p in [clean_text(brand_m.group(1)) if brand_m else "", clean_text(name_m.group(1)) if name_m else ""] if p
            )
            price = tc.get("price") or (sale_m.group(1) if sale_m else 0)
            orig = tc.get("original_price") or tc.get("oldPrice") or (old_m.group(1) if old_m else None)
            if title and price and href_m:
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1),
                    price=price,
                    original_price=orig,
                    brand_hint=tc.get("brand") or (brand_m.group(1) if brand_m else ""),
                    sku_hint=str(tc.get("sku") or tc.get("reference") or (sku_m.group(1) if sku_m else "")),
                    colorway_hint=str(tc.get("color") or ""),
                    sizes=sizes or _extract_sizes_from_node(tc.get("sizes") or []),
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 4. AFEW Store (DE -> PL, Shopify JSON + JSON-LD + HTML)
# ---------------------------------------------------------------------------
class AfewStoreAdapter(_ShopifyEuBoutiqueAdapter):
    adapter_name = "afew_store"


# ---------------------------------------------------------------------------
# 5. 43einhalb (DE -> PL, Catalog JSON / JSON-LD / HTML)
# ---------------------------------------------------------------------------
class FourtyThreeEinhalbAdapter(StoreAdapter):
    adapter_name = "43einhalb"
    _PRODUCTS_RX = re.compile(r'"products"\s*:\s*(?=\[)')
    _CARD_RX = re.compile(r'<(?:li|div|article)\b[^>]*class="[^"]*(?:product-box|productBox|product-tile|item-product)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = None
        if isinstance(raw_json, dict):
            items = raw_json.get("products") or raw_json.get("items") or _as_dict(raw_json.get("data")).get("products")
        if items is None:
            items = extract_embedded_json(body, self._PRODUCTS_RX)

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                price_d = _as_dict(it.get("price"))
                cur_p = price_d.get("current") or price_d.get("sale") or it.get("salePrice") or it.get("price")
                orig_p = price_d.get("regular") or price_d.get("old") or it.get("regularPrice") or it.get("oldPrice")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or it.get("href") or "",
                    price=cur_p,
                    original_price=orig_p,
                    currency=str(price_d.get("currency") or it.get("currency") or self.currency),
                    brand_hint=it.get("brand") if isinstance(it.get("brand"), str) else _as_dict(it.get("brand")).get("name", ""),
                    sku_hint=str(it.get("manufacturerNumber") or it.get("styleCode") or it.get("sku") or ""),
                    colorway_hint=str(it.get("color") or it.get("colorway") or ""),
                    sizes=_extract_sizes_from_node(it.get("sizes") or it.get("availableSizes") or []),
                    image_url=it.get("image") or it.get("imageUrl") or "",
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
            brand_m = re.search(r'class="[^"]*(?:product-brand|brand)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            name_m = re.search(r'class="[^"]*(?:product-name|productName|title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:price-sale|special-price|price--discounted|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:price-old|old-price|price--regular|strike)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:sku|mpn|article)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)
            title = " ".join(p for p in [clean_text(brand_m.group(1)) if brand_m else "", clean_text(name_m.group(1)) if name_m else ""] if p)
            if href_m and title and price_m:
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    brand_hint=brand_m.group(1) if brand_m else "",
                    sku_hint=sku_m.group(1) if sku_m else "",
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 6. Overkill Shop (DE -> PL, Shopify JSON + JSON-LD + HTML)
# ---------------------------------------------------------------------------
class OverkillAdapter(_ShopifyEuBoutiqueAdapter):
    adapter_name = "overkill"


# ---------------------------------------------------------------------------
# 7. Naked Copenhagen (DK/EU -> PL, Shopify JSON + JSON-LD + HTML)
# ---------------------------------------------------------------------------
class NakedCphAdapter(_ShopifyEuBoutiqueAdapter):
    adapter_name = "naked_cph"


# ---------------------------------------------------------------------------
# 8. Kith Europe (EU -> PL, Shopify JSON + JSON-LD + HTML)
# ---------------------------------------------------------------------------
class KithEuAdapter(_ShopifyEuBoutiqueAdapter):
    adapter_name = "kith_eu"


# ---------------------------------------------------------------------------
# 9. Intersport PL (PL, Magento/Catalog JSON + JSON-LD + HTML)
# ---------------------------------------------------------------------------
class IntersportPlAdapter(StoreAdapter):
    adapter_name = "intersport_pl"
    _CARD_RX = re.compile(r'<(?:li|div|article)\b[^>]*class="[^"]*(?:product-item|product-tile|listing-item)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        if "data-row=" in body:
            from scanner.connectors.cards import parse_intersport
            store = dict(id="intersport_pl", name="Intersport", currency="PLN")
            for row in parse_intersport(body, store, {"PLN": 1}, url):
                item = self.build_offer(title=row.title, url=row.url, price=row.price_pln,
                                        original_price=row.original_price_pln, currency="PLN",
                                        brand_hint=row.brand, sizes=row.sizes, image_url=row.image,
                                        base_url=url)
                if item:
                    offers.append(item)
            if offers:
                return offers
        raw_json = _try_json(body)
        if isinstance(raw_json, dict):
            items = raw_json.get("products") or raw_json.get("items") or _as_dict(raw_json.get("data")).get("items")
            if isinstance(items, list):
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    o = self.build_offer(
                        title=it.get("name") or it.get("title") or "",
                        url=it.get("url") or "",
                        price=it.get("finalPrice") or it.get("salePrice") or it.get("price"),
                        original_price=it.get("regularPrice") or it.get("oldPrice") or it.get("omnibusPrice"),
                        currency=str(it.get("currency") or self.currency),
                        brand_hint=it.get("brand") or it.get("manufacturer") or "",
                        sku_hint=str(it.get("manufacturerCode") or it.get("producerCode") or it.get("sku") or ""),
                        colorway_hint=str(it.get("color") or ""),
                        sizes=_extract_sizes_from_node(it.get("sizes") or it.get("availableSizes") or []),
                        image_url=it.get("image") or it.get("imageUrl") or "",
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
            tag = card[:card.find(">") + 1]
            gtm_raw = extract_attr(tag, "data-gtm-product") or extract_attr(card[:600], "data-gtm-product")
            gtm: dict[str, Any] = {}
            if gtm_raw:
                try:
                    gtm = _as_dict(json.loads(htmlmod.unescape(gtm_raw)))
                except ValueError:
                    gtm = {}
            href_m = re.search(r'<a\b[^>]*class="[^"]*(?:product-item-link|product-link)[^"]*"[^>]*href="([^"]+)"', card, re.I) or re.search(
                r'<a\b[^>]*href="([^"]+)"', card, re.I
            )
            name_m = re.search(r'class="[^"]*(?:product-item-link|product-name)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:special-price|price--sale|final-price)[^"]*"[^>]*>.*?(\d[\d\s.,]*\s*(?:zł|PLN))', card, re.I | re.S) or re.search(
                r'class="[^"]*price[^"]*"[^>]*>([^<]+)<', card, re.I
            )
            old_m = re.search(r'class="[^"]*(?:old-price|price--regular|price-crossed)[^"]*"[^>]*>.*?(\d[\d\s.,]*\s*(?:zł|PLN))', card, re.I | re.S)
            sku_m = re.search(r'data-(?:sku|producer-code|product-sku)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)

            title = gtm.get("name") or (clean_text(name_m.group(1)) if name_m else "")
            price = gtm.get("price") or (price_m.group(1) if price_m else 0)
            orig = gtm.get("regularPrice") or (old_m.group(1) if old_m else None)
            if title and price and href_m:
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1),
                    price=price,
                    original_price=orig,
                    brand_hint=gtm.get("brand") or "",
                    sku_hint=str(gtm.get("sku") or gtm.get("producerCode") or (sku_m.group(1) if sku_m else "")),
                    sizes=sizes or _extract_sizes_from_node(gtm.get("sizes") or []),
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 10. HalfPrice.eu PL (CCC Off-Price, __NEXT_DATA__ / JSON + JSON-LD + HTML)
# ---------------------------------------------------------------------------
class HalfPricePlAdapter(StoreAdapter):
    adapter_name = "halfprice_pl"
    _CARD_RX = re.compile(r'<(?:article|div|li)\b[^>]*class="[^"]*(?:product-tile|product-box|hp-product-card)[^"]*"', re.I)

    def _parse_hp_items(self, items: list[Any], url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            price_d = _as_dict(it.get("price"))
            cur_p = price_d.get("final") or price_d.get("current") or it.get("salePrice") or it.get("price")
            orig_p = price_d.get("regular") or price_d.get("retail") or it.get("retailPrice") or it.get("regularPrice") or it.get("oldPrice")
            o = self.build_offer(
                title=it.get("name") or it.get("title") or "",
                url=it.get("url") or it.get("slug") or "",
                price=cur_p,
                original_price=orig_p,
                currency=str(price_d.get("currency") or it.get("currency") or self.currency),
                brand_hint=it.get("brand") if isinstance(it.get("brand"), str) else _as_dict(it.get("brand")).get("name", ""),
                sku_hint=str(it.get("manufacturerCode") or it.get("modelCode") or it.get("sku") or ""),
                colorway_hint=str(it.get("color") or ""),
                sizes=_extract_sizes_from_node(it.get("sizes") or it.get("availableSizes") or []),
                image_url=it.get("image") or it.get("imageUrl") or "",
                base_url=url,
            )
            if o:
                offers.append(o)
        return offers

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        raw_json = _try_json(body)
        if isinstance(raw_json, dict):
            items = raw_json.get("products") or raw_json.get("items") or _as_dict(raw_json.get("data")).get("products")
            if isinstance(items, list):
                parsed = self._parse_hp_items(items, url)
                if parsed:
                    return parsed

        nd = extract_next_data(body)
        if nd:
            pp = _as_dict(_as_dict(nd.get("props")).get("pageProps"))
            items = pp.get("products") or pp.get("items") or _as_dict(pp.get("catalog")).get("products")
            if isinstance(items, list):
                parsed = self._parse_hp_items(items, url)
                if parsed:
                    return parsed

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            brand_m = re.search(r'class="[^"]*(?:product-brand|hp-brand)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            name_m = re.search(r'class="[^"]*(?:product-name|hp-name|product-title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:price-final|price--sale|hp-price-current|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:price-regular|price-retail|hp-price-old|old-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:sku|code|model-code)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)
            title = " ".join(p for p in [clean_text(brand_m.group(1)) if brand_m else "", clean_text(name_m.group(1)) if name_m else ""] if p)
            if href_m and title and price_m:
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    brand_hint=brand_m.group(1) if brand_m else "",
                    sku_hint=sku_m.group(1) if sku_m else "",
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


EXTRA_EU_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "footpatrol": FootpatrolAdapter,
    "size_uk": SizeUkAdapter,
    "courir": CourirAdapter,
    "afew_store": AfewStoreAdapter,
    "43einhalb": FourtyThreeEinhalbAdapter,
    "overkill": OverkillAdapter,
    "naked_cph": NakedCphAdapter,
    "kith_eu": KithEuAdapter,
}

EXTRA_PL_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "intersport_pl": IntersportPlAdapter,
    "halfprice_pl": HalfPricePlAdapter,
}

EXTRA_ADAPTERS: dict[str, type[StoreAdapter]] = {
    **EXTRA_PL_ADAPTERS,
    **EXTRA_EU_ADAPTERS,
}
