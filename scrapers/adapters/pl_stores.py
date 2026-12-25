"""Layer 1 — Polish retail & outlet store adapters (12 stores).

Adapters:
  1. EobuwieAdapter    (eobuwie.pl / eobuwie.com.pl)
  2. ModivoAdapter     (modivo.pl)
  3. SizeerAdapter     (sklep.sizeer.com)
  4. JdSportsPlAdapter (jdsports.pl)
  5. DistancePlAdapter (distance.pl)
  6. PrmAdapter        (prm.com)
  7. Ws2Adapter        (ws2.pl — Warsaw Sneaker Store)
  8. WorldboxAdapter   (worldbox.pl)
  9. ZalandoPlAdapter  (zalando.pl & zalando-lounge.pl)
 10. NikePlAdapter     (nike.com/pl Sale)
 11. AdidasPlAdapter   (adidas.pl Outlet)
 12. SportanoPlAdapter (sportano.pl)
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


def _split_chunks(body: str, start_rx: re.Pattern[str], max_len: int = 18000) -> list[str]:
    starts = [m.start() for m in start_rx.finditer(body or "")]
    out: list[str] = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else min(len(body), s + max_len)
        out.append(body[s:min(e, s + max_len)])
    return out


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


# ---------------------------------------------------------------------------
# 1. eobuwie.pl
# ---------------------------------------------------------------------------
class EobuwieAdapter(StoreAdapter):
    adapter_name = "eobuwie"
    _NUXT_PRODUCTS_RX = re.compile(r'"products"\s*:\s*(?=\[)')
    _CARD_START_RX = re.compile(r'<(?:li|div|article)\b[^>]*data-testid=["\']product-card["\']', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = None
        if isinstance(raw_json, dict):
            items = raw_json.get("products") or raw_json.get("items")
        if items is None:
            items = extract_embedded_json(body, self._NUXT_PRODUCTS_RX)

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                price_obj = it.get("price") if isinstance(it.get("price"), dict) else {}
                final_p = price_obj.get("final") or price_obj.get("current") or it.get("finalPrice") or it.get("price")
                orig_p = price_obj.get("regular") or price_obj.get("original") or it.get("regularPrice") or it.get("oldPrice")
                sizes = [
                    str(s.get("label") or s.get("size") or s.get("eu") or s) if isinstance(s, dict) else str(s)
                    for s in (_as_list(it.get("sizes")) or _as_list(it.get("availableSizes")))
                    if not (isinstance(s, dict) and s.get("available") is False)
                ]
                brand_v = it.get("brand")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or it.get("slug") or "",
                    price=final_p,
                    original_price=orig_p,
                    brand_hint=brand_v if isinstance(brand_v, str) else _as_dict(brand_v).get("name", ""),
                    sku_hint=str(it.get("sku") or it.get("manufacturerCode") or it.get("producerCode") or ""),
                    colorway_hint=str(it.get("color") or ""),
                    sizes=sizes,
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

        # HTML fallback
        for card in _split_chunks(body, self._CARD_START_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*(?:product-name|title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:final-price|price-current|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:regular-price|old-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sku_m = re.search(r'data-sku="([^"]+)"', card, re.I)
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
        return offers


# ---------------------------------------------------------------------------
# 2. MODIVO
# ---------------------------------------------------------------------------
class ModivoAdapter(StoreAdapter):
    adapter_name = "modivo"
    _CARD_RX = re.compile(r'<li\b[^>]*data-product-card[^>]*>', re.I)
    _PRODUCTS_RX = re.compile(r'"products"\s*:\s*(?=\[)')

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = raw_json.get("products") if isinstance(raw_json, dict) else extract_embedded_json(body, self._PRODUCTS_RX)
        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                price_d = _as_dict(it.get("price"))
                brand_v = it.get("brand")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or "",
                    price=price_d.get("final") or it.get("finalPrice") or it.get("price"),
                    original_price=price_d.get("regular") or it.get("regularPrice") or it.get("oldPrice"),
                    brand_hint=brand_v if isinstance(brand_v, str) else _as_dict(brand_v).get("name", ""),
                    sku_hint=str(it.get("sku") or it.get("manufacturerCode") or ""),
                    colorway_hint=str(it.get("color") or ""),
                    sizes=[str(s.get("name") or s) if isinstance(s, dict) else str(s) for s in _as_list(it.get("sizes"))],
                    image_url=it.get("image") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        # MODIVO HTML cards (<li data-product-card>)
        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="(/p/[^"]+)"', card, re.I) or re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            brand_m = re.search(r'class="[^"]*brand[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            name_m = re.search(r'class="[^"]*(?:product-name|name|title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:final-price|price--special|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:regular-price|price--old|old-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:sku|code)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'class="[^"]*size[^"]*"[^>]*>([^<]+)<', card, re.I)
            if href_m and (name_m or brand_m) and price_m:
                title = " ".join(p for p in [clean_text(brand_m.group(1)) if brand_m else "", clean_text(name_m.group(1)) if name_m else ""] if p)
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
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 3. Sizeer (sklep.sizeer.com)
# ---------------------------------------------------------------------------
class SizeerAdapter(StoreAdapter):
    adapter_name = "sizeer"
    _CARD_RX = re.compile(r'<(?:div|article|li)\b[^>]*class="[^"]*(?:b-itemList_item|js-offer-item|product-tile)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        if isinstance(raw_json, dict) and isinstance(raw_json.get("products"), list):
            for it in raw_json["products"]:
                if not isinstance(it, dict):
                    continue
                raw_sizes = it.get("sizes")
                o = self.build_offer(
                    title=it.get("name") or "",
                    url=it.get("url") or "",
                    price=it.get("price") or it.get("salePrice"),
                    original_price=it.get("oldPrice") or it.get("regularPrice"),
                    brand_hint=it.get("brand") or "",
                    sku_hint=str(it.get("mpn") or it.get("sku") or it.get("code") or ""),
                    sizes=raw_sizes if isinstance(raw_sizes, list) else [],
                    image_url=it.get("image") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            open_tag = card[: card.find(">") + 1] if ">" in card else card[:500]
            gtm_raw = (
                extract_attr(open_tag, "data-ga-offer")
                or extract_attr(open_tag, "data-gtm-product")
                or extract_attr(card[:1200], "data-ga-offer")
                or extract_attr(card[:1200], "data-gtm-product")
            )
            gtm: dict[str, Any] = {}
            if gtm_raw:
                try:
                    parsed_gtm = json.loads(htmlmod.unescape(gtm_raw))
                    gtm = parsed_gtm if isinstance(parsed_gtm, dict) else {}
                except ValueError:
                    gtm = {}
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*(?:b-itemList_name|product-name|title)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:is-promo|price-current|b-itemList_price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:is-old|old-price|price-old)[^"]*"[^>]*>([^<]+)<', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)
            title = gtm.get("name") or (name_m.group(1) if name_m else "")
            price = gtm.get("price") or (price_m.group(1) if price_m else 0)
            orig = gtm.get("oldPrice") or (old_m.group(1) if old_m else None)
            if title and price and (href_m or gtm.get("url")):
                gtm_sizes = gtm.get("sizes")
                o = self.build_offer(
                    title=title,
                    url=href_m.group(1) if href_m else gtm.get("url", ""),
                    price=price,
                    original_price=orig,
                    brand_hint=gtm.get("brand") or "",
                    sku_hint=str(gtm.get("mpn") or gtm.get("sku") or extract_attr(card[:400], "data-mpn")),
                    sizes=sizes or (gtm_sizes if isinstance(gtm_sizes, list) else []),
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 4. JD Sports PL
# ---------------------------------------------------------------------------
class JdSportsPlAdapter(StoreAdapter):
    adapter_name = "jdsports_pl"
    _CARD_RX = re.compile(r'<(?:div|li|article)\b[^>]*(?:data-offer-id=|class="[^"]*productListItem[^"]*")', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        if isinstance(raw_json, dict) and isinstance(raw_json.get("products"), list):
            for it in raw_json["products"]:
                if not isinstance(it, dict):
                    continue
                raw_sizes = it.get("sizes")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or "",
                    price=it.get("price"),
                    original_price=it.get("wasPrice") or it.get("originalPrice"),
                    brand_hint=it.get("brand") or "",
                    sku_hint=str(it.get("mpn") or it.get("sku") or ""),
                    sizes=raw_sizes if isinstance(raw_sizes, list) else [],
                    image_url=it.get("image") or "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            tag = card[:card.find(">") + 1]
            mpn = extract_attr(tag, "data-mpn") or extract_attr(tag, "data-sku")
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*(?:itemTitle|b-itemList_name|product-name)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:now|is-promo|price-current)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:was|is-old|price-old)[^"]*"[^>]*>([^<]+)<', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    sku_hint=mpn,
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 5. Distance.pl (Polish Magento / sneaker store)
# ---------------------------------------------------------------------------
class DistancePlAdapter(StoreAdapter):
    adapter_name = "distance_pl"
    _CARD_RX = re.compile(r'<(?:li|div)\b[^>]*class="[^"]*product-item-info[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return offers

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*class="[^"]*product-item-link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', card, re.I | re.S)
            if not href_m:
                href_m = re.search(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', card, re.I | re.S)
            sku_m = re.search(r'data-product-sku="([^"]+)"', card, re.I)
            price_m = re.search(r'data-price-type="finalPrice"[^>]*data-price-amount="([^"]+)"', card, re.I) or re.search(
                r'class="[^"]*special-price[^"]*"[^>]*>.*?class="price"[^>]*>([^<]+)<', card, re.I | re.S
            )
            old_m = re.search(r'data-price-type="oldPrice"[^>]*data-price-amount="([^"]+)"', card, re.I) or re.search(
                r'class="[^"]*old-price[^"]*"[^>]*>.*?class="price"[^>]*>([^<]+)<', card, re.I | re.S
            )
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'class="[^"]*size-option[^"]*"[^>]*>([^<]+)<', card, re.I)
            if href_m and price_m:
                o = self.build_offer(
                    title=href_m.group(2),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    sku_hint=sku_m.group(1) if sku_m else "",
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 6. PRM.com (Answear / PRM high-end streetwear)
# ---------------------------------------------------------------------------
class PrmAdapter(StoreAdapter):
    adapter_name = "prm"
    _STATE_RX = re.compile(r'"items"\s*:\s*(?=\[)')
    _CARD_RX = re.compile(r'<(?:div|article)\b[^>]*class="[^"]*ProductItem[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = None
        if isinstance(raw_json, dict):
            items = raw_json.get("items") or raw_json.get("products")
        if items is None:
            items = extract_embedded_json(body, self._STATE_RX)

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                prices_d = _as_dict(it.get("prices"))
                price_val = it.get("price") or prices_d.get("sale")
                orig_val = it.get("priceRegular") or it.get("regularPrice") or prices_d.get("regular")
                sizes = [
                    str(s.get("name") or s.get("eu") or s) if isinstance(s, dict) else str(s)
                    for s in _as_list(it.get("sizes"))
                    if not (isinstance(s, dict) and s.get("available") is False)
                ]
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or it.get("slug") or "",
                    price=price_val,
                    original_price=orig_val,
                    brand_hint=it.get("brandName") or it.get("brand") or "",
                    sku_hint=str(it.get("productCode") or it.get("sku") or it.get("manufacturerCode") or ""),
                    colorway_hint=str(it.get("colorName") or it.get("color") or ""),
                    sizes=sizes,
                    image_url=it.get("image") or it.get("photoUrl") or "",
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
            name_m = re.search(r'class="[^"]*ProductItem__name[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*ProductItem__priceSale[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*ProductItem__priceRegular[^"]*"[^>]*>([^<]+)<', card, re.I)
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
# 7. Warsaw Sneaker Store (ws2.pl)
# ---------------------------------------------------------------------------
class Ws2Adapter(StoreAdapter):
    adapter_name = "ws2"
    _CARD_RX = re.compile(r'<(?:article|div|li)\b[^>]*class="[^"]*(?:product-tile|product-card|ws2-product)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        next_data = extract_next_data(body)
        products = None
        if isinstance(raw_json, dict):
            products = raw_json.get("products") or raw_json.get("items")
        elif next_data:
            pp = _as_dict(_as_dict(next_data.get("props")).get("pageProps"))
            products = pp.get("products") or _as_dict(pp.get("catalog")).get("items")

        if isinstance(products, list):
            for it in products:
                if not isinstance(it, dict):
                    continue
                brand_v = it.get("brand")
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url") or it.get("slug") or "",
                    price=it.get("salePrice") or it.get("price"),
                    original_price=it.get("regularPrice") or it.get("oldPrice"),
                    brand_hint=brand_v if isinstance(brand_v, str) else _as_dict(brand_v).get("name", ""),
                    sku_hint=str(it.get("sku") or it.get("styleCode") or it.get("code") or ""),
                    colorway_hint=str(it.get("colorway") or it.get("color") or ""),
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
            name_m = re.search(r'class="[^"]*(?:product-title|product-name|name)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:price--sale|sale-price|price)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:price--old|old-price)[^"]*"[^>]*>([^<]+)<', card, re.I)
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
# 8. Worldbox (CCC Angular SSR <o-product-box> + JSON-LD)
# ---------------------------------------------------------------------------
class WorldboxAdapter(StoreAdapter):
    adapter_name = "worldbox"
    _CARD_RX = re.compile(r'<o-product-box\b|<div\b[^>]*class="[^"]*c-offerBox[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            name_m = re.search(r'class="[^"]*(?:c-offerBox_title|product-name)[^"]*"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*(?:a-price_new|price--current|is-promo)[^"]*"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="[^"]*(?:a-price_old|price--old)[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-(?:sku|code|product-code)="([^"]+)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            sizes = re.findall(r'class="[^"]*size-item[^"]*"[^>]*>([^<]+)<', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    sku_hint=sku_m.group(1) if sku_m else "",
                    sizes=sizes,
                    image_url=img_m.group(1) if img_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 9. Zalando PL & Zalando Lounge
# ---------------------------------------------------------------------------
class ZalandoPlAdapter(StoreAdapter):
    adapter_name = "zalando_pl"
    _ARTICLES_RX = re.compile(r'"articles"\s*:\s*(?=\[)')
    _CARD_RX = re.compile(r'<article\b[^>]*data-testid=["\'][^"\']*product[^"\']*["\']|<article\b[^>]*class="[^"]*z-nvg-cognac[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        articles = None
        if isinstance(raw_json, dict):
            articles = raw_json.get("articles") or raw_json.get("products") or raw_json.get("items")
        if articles is None:
            articles = extract_embedded_json(body, self._ARTICLES_RX)

        if isinstance(articles, list):
            for it in articles:
                if not isinstance(it, dict):
                    continue
                price_obj = _as_dict(it.get("price"))
                cur_p = price_obj.get("promotional") or price_obj.get("current") or price_obj.get("original") or it.get("price")
                orig_p = price_obj.get("original") or price_obj.get("previous") or it.get("originalPrice")
                sizes = [
                    str(s.get("size") or s.get("eu") or s) if isinstance(s, dict) else str(s)
                    for s in (_as_list(it.get("sizes")) or _as_list(it.get("simples")))
                    if not (isinstance(s, dict) and s.get("available") is False)
                ]
                brand_v = it.get("brand")
                brand_hint = it.get("brand_name") or (_as_dict(brand_v).get("name", "") if isinstance(brand_v, dict) else str(brand_v or ""))
                o = self.build_offer(
                    title=it.get("name") or it.get("title") or "",
                    url=it.get("url_key") or it.get("url") or it.get("uri") or "",
                    price=cur_p,
                    original_price=orig_p,
                    brand_hint=brand_hint,
                    sku_hint=str(it.get("supplier_sku") or it.get("sku") or ""),
                    colorway_hint=str(it.get("color") or ""),
                    sizes=sizes,
                    image_url=it.get("media_url") or it.get("image") or "",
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
            h3_m = re.search(r'<h3\b[^>]*>(.*?)</h3>', card, re.I | re.S)
            prices = re.findall(r'(\d{1,4}(?:[.,]\d{2})?)\s*z[łl]', card, re.I)
            if href_m and h3_m and prices:
                p_vals = sorted(parse_price(p) for p in prices if parse_price(p) > 0)
                if p_vals:
                    o = self.build_offer(
                        title=h3_m.group(1),
                        url=href_m.group(1),
                        price=p_vals[0],
                        original_price=p_vals[-1] if len(p_vals) > 1 else None,
                        base_url=url,
                    )
                    if o:
                        offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 10. Nike.com PL (Sale)
# ---------------------------------------------------------------------------
class NikePlAdapter(StoreAdapter):
    adapter_name = "nike_pl"

    def _parse_groupings(self, groupings: list[Any], base_url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for grp in groupings:
            if not isinstance(grp, dict):
                continue
            prods = grp.get("products") if isinstance(grp.get("products"), list) else [grp]
            for prod in prods:
                if not isinstance(prod, dict):
                    continue
                copy = _as_dict(prod.get("copy"))
                prices = _as_dict(prod.get("prices"))
                title = copy.get("title") or prod.get("title") or ""
                subtitle = copy.get("subTitle") or prod.get("subtitle") or ""
                full_title = f"{title} {subtitle}".strip()
                pdp = prod.get("pdpUrl")
                p_url = pdp.get("url") if isinstance(pdp, dict) else (prod.get("url") or "")
                img_obj = _as_dict(prod.get("colorwayImages"))
                img = img_obj.get("squarishURL") or img_obj.get("portraitURL") or prod.get("image") or ""
                cur_p = prices.get("currentPrice") or prices.get("discountedPrice") or prod.get("currentPrice")
                orig_p = prices.get("initialPrice") or prices.get("fullPrice") or prod.get("fullPrice")
                sku = str(prod.get("productCode") or prod.get("styleColor") or prod.get("sku") or "")
                sizes = [str(s) for s in (_as_list(prod.get("sizes")) or _as_list(prod.get("availableSizes")))]
                o = self.build_offer(
                    title=full_title,
                    url=p_url,
                    price=cur_p,
                    original_price=orig_p,
                    currency=str(prices.get("currency") or self.currency),
                    brand_hint="Jordan" if "jordan" in full_title.lower() else "Nike",
                    sku_hint=sku,
                    colorway_hint=str(prod.get("colorDescription") or ""),
                    sizes=sizes,
                    image_url=img,
                    base_url=base_url,
                )
                if o:
                    offers.append(o)
        return offers

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        raw_json = _try_json(body)
        if isinstance(raw_json, dict):
            if isinstance(raw_json.get("productGroupings"), list):
                res = self._parse_groupings(raw_json["productGroupings"], url)
                if res:
                    return res
            if isinstance(raw_json.get("objects"), list):
                offers: list[NormalizedOffer] = []
                for obj in raw_json["objects"]:
                    if not isinstance(obj, dict):
                        continue
                    for pi in _as_list(obj.get("productInfo")):
                        if not isinstance(pi, dict):
                            continue
                        mp = _as_dict(pi.get("merchProduct"))
                        mp_price = _as_dict(pi.get("merchPrice"))
                        pc = _as_dict(pi.get("productContent"))
                        sizes: list[str] = []
                        for sk in _as_list(pi.get("skus")):
                            if not isinstance(sk, dict) or not sk.get("available", True):
                                continue
                            cs = _as_list(sk.get("countrySpecifications"))
                            loc = _as_dict(cs[0]).get("localizedSize", "") if cs else ""
                            sizes.append(str(sk.get("nikeSize") or loc))
                        title = pc.get("fullTitle") or pc.get("title") or ""
                        o = self.build_offer(
                            title=title,
                            url=f"https://www.nike.com/pl/t/{pc.get('slug', '')}/{mp.get('styleColor', '')}",
                            price=mp_price.get("currentPrice"),
                            original_price=mp_price.get("fullPrice"),
                            currency=str(mp_price.get("currency") or self.currency),
                            brand_hint="Jordan" if "jordan" in title.lower() else "Nike",
                            sku_hint=str(mp.get("styleColor") or ""),
                            colorway_hint=str(pc.get("colorDescription") or ""),
                            sizes=sizes,
                            image_url=_as_dict(pi.get("imageUrls")).get("productImageUrl", ""),
                            base_url=url,
                        )
                        if o:
                            offers.append(o)
                if offers:
                    return offers

        next_data = extract_next_data(body)
        if next_data:
            pp = _as_dict(_as_dict(next_data.get("props")).get("pageProps"))
            init_state = _as_dict(pp.get("initialState"))
            wall = _as_dict(init_state.get("Wall")) or _as_dict(pp.get("wall"))
            groupings = wall.get("productGroupings") or pp.get("productGroupings") or []
            if isinstance(groupings, list) and groupings:
                res = self._parse_groupings(groupings, url)
                if res:
                    return res

        return self.parse_json_ld_offers(body, url)


# ---------------------------------------------------------------------------
# 11. adidas.pl (Outlet)
# ---------------------------------------------------------------------------
class AdidasPlAdapter(StoreAdapter):
    adapter_name = "adidas_pl"
    _CARD_RX = re.compile(r'<(?:div|article)\b[^>]*class="[^"]*(?:glass-product-card|product-card)[^"]*"', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = None
        if isinstance(raw_json, dict):
            raw_node = raw_json.get("raw") if isinstance(raw_json.get("raw"), dict) else raw_json
            item_list = raw_node.get("itemList") if isinstance(raw_node.get("itemList"), dict) else {}
            items = item_list.get("items") or raw_json.get("items") or raw_json.get("products")

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                o = self.build_offer(
                    title=it.get("displayName") or it.get("name") or it.get("title") or "",
                    url=it.get("link") or it.get("url") or "",
                    price=it.get("salePrice") or it.get("price"),
                    original_price=it.get("price") if it.get("salePrice") else it.get("originalPrice"),
                    brand_hint="adidas",
                    sku_hint=str(it.get("productId") or it.get("article") or it.get("sku") or ""),
                    colorway_hint=str(it.get("color") or it.get("subTitle") or ""),
                    sizes=[str(s) for s in (_as_list(it.get("sizes")) or _as_list(it.get("availableSizes")))],
                    image_url=_as_dict(it.get("image")).get("src", "") if isinstance(it.get("image"), dict) else str(it.get("image") or ""),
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
            name_m = re.search(r'data-auto-id="product-card-title"[^>]*>(.*?)</', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*gl-price-item--sale[^"]*"[^>]*>([^<]+)<', card, re.I) or re.search(
                r'class="[^"]*gl-price-item[^"]*"[^>]*>([^<]+)<', card, re.I
            )
            old_m = re.search(r'class="[^"]*gl-price-item--crossed[^"]*"[^>]*>([^<]+)<', card, re.I)
            sku_m = re.search(r'data-product-id="([^"]+)"', card, re.I)
            if href_m and name_m and price_m:
                o = self.build_offer(
                    title=name_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    original_price=old_m.group(1) if old_m else None,
                    brand_hint="adidas",
                    sku_hint=sku_m.group(1) if sku_m else "",
                    base_url=url,
                )
                if o:
                    offers.append(o)
        return offers


# ---------------------------------------------------------------------------
# 12. Sportano.pl
# ---------------------------------------------------------------------------
class SportanoPlAdapter(StoreAdapter):
    adapter_name = "sportano_pl"
    _CARD_RX = re.compile(r'<div\b[^>]*\sdata-product=["\'](?:&#x7B;|&#123;|\{)', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        for card in _split_chunks(body, self._CARD_RX):
            tag = card[:card.find(">", card.find("data-product=")) + 1]
            try:
                data = json.loads(extract_attr(tag, "data-product"))
            except ValueError:
                continue
            if not isinstance(data, dict) or data.get("stockStatus") is False:
                continue
            attrs = _as_dict(data.get("attributes"))
            link = re.search(r'<a\b[^>]*\bclass="[^"]*\bproduct-card__name\b[^"]*"[^>]*>', card, re.I)
            href = (extract_attr(link.group(), "href") if link else "") or data.get("url")
            if not href:
                continue
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            cur_m = re.search(r'class="c-price__current"[^>]*>([^<]+)<', card, re.I)
            old_m = re.search(r'class="c-price__old"[^>]*>([^<]+)<', card, re.I)
            sizes = re.findall(r'data-size="([^"]+)"', card, re.I)
            o = self.build_offer(
                title=data.get("name") or attrs.get("name") or "",
                url=href,
                price=data.get("finalPrice") or (cur_m.group(1) if cur_m else data.get("price")),
                original_price=old_m.group(1) if old_m else (data.get("regularPrice") or data.get("oldPrice") or data.get("price")),
                brand_hint=data.get("brand") or attrs.get("brand") or "",
                sku_hint=str(data.get("sku") or data.get("mpn") or ""),
                colorway_hint=str(data.get("color") or ""),
                sizes=sizes or data.get("sizes") or [],
                image_url=img_m.group(1) if img_m else (data.get("image") or ""),
                base_url=url,
            )
            if o:
                offers.append(o)
        if offers:
            return offers
        return self.parse_json_ld_offers(body, url)


PL_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "eobuwie": EobuwieAdapter,
    "modivo": ModivoAdapter,
    "sizeer": SizeerAdapter,
    "jdsports_pl": JdSportsPlAdapter,
    "distance_pl": DistancePlAdapter,
    "prm": PrmAdapter,
    "ws2": Ws2Adapter,
    "worldbox": WorldboxAdapter,
    "zalando_pl": ZalandoPlAdapter,
    "nike_pl": NikePlAdapter,
    "adidas_pl": AdidasPlAdapter,
    "sportano_pl": SportanoPlAdapter,
}
