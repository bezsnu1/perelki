"""Layer 3 — Polish secondary market / classifieds adapters (3 sources).

Adapters:
  1. VintedPlAdapter        (vinted.pl)
  2. OlxPlAdapter           (olx.pl)
  3. AllegroLokalnieAdapter (allegrolokalnie.pl)

All resale adapters enforce:
  - strict fake/replica/box-only rejection
  - strict kids / GS / TD / PS rejection
  - used/worn rejection (only new_with_tags / new_without_tags for fast clean flip)
  - cross-slot & promoted-ad deduplication by listing ID + normalized fingerprint
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..base import (
    NormalizedOffer,
    StoreAdapter,
    clean_text,
    extract_embedded_json,
    extract_next_data,
)


def _try_json(body: str) -> Any:
    s = (body or "").lstrip()
    if not s or s[0] not in "{[":
        return None
    try:
        return json.loads(s)
    except ValueError:
        return None


def _split_chunks(body: str, start_rx: re.Pattern[str], max_len: int = 16000) -> list[str]:
    starts = [m.start() for m in start_rx.finditer(body or "")]
    return [
        body[s:min(starts[i + 1] if i + 1 < len(starts) else len(body), s + max_len)]
        for i, s in enumerate(starts)
    ]


def _resale_deduplicate(offers: list[NormalizedOffer]) -> list[NormalizedOffer]:
    """Deduplicate resale offers across promoted/organic slots by canonical URL and (brand, sku/title, price, size)."""
    seen_url: set[str] = set()
    seen_fp: set[str] = set()
    out: list[NormalizedOffer] = []
    for of in offers:
        clean_url = of.url.split("?")[0].rstrip("/").lower()
        if clean_url in seen_url:
            continue
        title_fp = re.sub(r"[^a-z0-9]+", "", of.title.lower())[:48]
        size_fp = ",".join(of.sizesEU)
        fp = f"{of.source}|{of.brand}|{of.sku or title_fp}|{int(round(of.pricePLN))}|{size_fp}"
        if fp in seen_fp:
            continue
        seen_url.add(clean_url)
        seen_fp.add(fp)
        out.append(of)
    return out


# ---------------------------------------------------------------------------
# 1. Vinted.pl
# ---------------------------------------------------------------------------
class VintedPlAdapter(StoreAdapter):
    adapter_name = "vinted_pl"
    accept_json = True

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = raw_json.get("items") if isinstance(raw_json, dict) else None

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                price_node = it.get("price")
                if isinstance(price_node, dict):
                    p_val = price_node.get("amount") or price_node.get("numeric")
                    cur = price_node.get("currency_code") or self.currency
                else:
                    p_val = price_node or it.get("price_numeric")
                    cur = it.get("currency") or self.currency
                photo = it.get("photo") if isinstance(it.get("photo"), dict) else {}
                size_t = str(it.get("size_title") or it.get("size") or "")
                cond = str(it.get("status") or it.get("condition") or "")
                o = self.build_offer(
                    title=it.get("title") or "",
                    url=it.get("url") or f"https://www.vinted.pl/items/{it.get('id', '')}",
                    price=p_val,
                    currency=str(cur),
                    brand_hint=str(it.get("brand_title") or it.get("brand") or ""),
                    sku_hint=str(it.get("sku") or ""),
                    sizes=[size_t] if size_t else [],
                    image_url=photo.get("url") or it.get("image") or "",
                    condition_raw=cond,
                    description=str(it.get("description") or ""),
                    base_url=url,
                    reject_used=True,
                )
                if o:
                    offers.append(o)
            return _resale_deduplicate(offers)

        # Fallback: JSON-LD or HTML item tiles
        offers = self.parse_json_ld_offers(body, url)
        return _resale_deduplicate(offers)

    def deduplicate(self, offers: list[NormalizedOffer]) -> list[NormalizedOffer]:
        return _resale_deduplicate(offers)


# ---------------------------------------------------------------------------
# 2. OLX.pl
# ---------------------------------------------------------------------------
class OlxPlAdapter(StoreAdapter):
    adapter_name = "olx_pl"
    _PRERENDER_RX = re.compile(r'window\.__PRERENDERED_STATE__\s*=\s*')
    _CARD_RX = re.compile(r'<div\b[^>]*data-cy=["\']l-card["\']', re.I)

    def _extract_olx_param(self, params: Any, keys: tuple[str, ...]) -> str:
        if not isinstance(params, list):
            return ""
        for p in params:
            if not isinstance(p, dict):
                continue
            if str(p.get("key") or "").lower() in keys:
                val = p.get("value")
                if isinstance(val, dict):
                    return str(val.get("label") or val.get("key") or "")
                return str(val or "")
        return ""

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        ads: list[Any] | None = None
        if isinstance(raw_json, dict):
            ads = raw_json.get("data") or raw_json.get("ads")
        if ads is None:
            m = self._PRERENDER_RX.search(body or "")
            if m:
                # OLX sometimes stores __PRERENDERED_STATE__ as a JSON-encoded string literal
                rest = body[m.end():].lstrip()
                state = None
                if rest.startswith('"'):
                    end_q = re.search(r'(?<!\\)"\s*;', rest[1:])
                    if end_q:
                        try:
                            state = json.loads(json.loads(rest[: end_q.start() + 2]))
                        except ValueError:
                            state = None
                else:
                    state = extract_embedded_json(body, self._PRERENDER_RX)
                if isinstance(state, dict):
                    outer_listing = state.get("listing") if isinstance(state.get("listing"), dict) else {}
                    inner_listing = outer_listing.get("listing") if isinstance(outer_listing.get("listing"), dict) else outer_listing
                    ads = inner_listing.get("ads")

        if isinstance(ads, list):
            for ad in ads:
                if not isinstance(ad, dict):
                    continue
                params = ad.get("params") if isinstance(ad.get("params"), list) else []
                price_node = ad.get("price") if isinstance(ad.get("price"), dict) else {}
                reg_price = price_node.get("regularPrice") if isinstance(price_node.get("regularPrice"), dict) else {}
                p_val = reg_price.get("value") or price_node.get("displayValue") or self._extract_olx_param(params, ("price",))
                size_v = self._extract_olx_param(params, ("size", "shoe_size", "rozmiar"))
                state_v = self._extract_olx_param(params, ("state", "condition", "stan")) or str(ad.get("state") or "")
                raw_photos = ad.get("photos")
                photos = raw_photos if isinstance(raw_photos, list) else []
                img = ""
                if photos:
                    img = photos[0].get("link", "") if isinstance(photos[0], dict) else str(photos[0])
                o = self.build_offer(
                    title=ad.get("title") or "",
                    url=ad.get("url") or "",
                    price=p_val,
                    currency=str(reg_price.get("currencyCode") or self.currency),
                    brand_hint=self._extract_olx_param(params, ("brand", "marka")),
                    sizes=[size_v] if size_v else [],
                    image_url=img,
                    condition_raw=state_v,
                    description=str(ad.get("description") or ""),
                    base_url=url,
                    reject_used=True,
                )
                if o:
                    offers.append(o)
            return _resale_deduplicate(offers)

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return _resale_deduplicate(offers)

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            title_m = re.search(r'<h[46]\b[^>]*>(.*?)</h[46]>', card, re.I | re.S)
            price_m = re.search(r'data-testid="ad-price"[^>]*>([^<]+)<', card, re.I)
            cond_m = re.search(r'title="(Nowe|Używane)"', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            if href_m and title_m and price_m:
                o = self.build_offer(
                    title=title_m.group(1),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    image_url=img_m.group(1) if img_m else "",
                    condition_raw=cond_m.group(1) if cond_m else "",
                    base_url=url,
                    reject_used=True,
                )
                if o:
                    offers.append(o)
        return _resale_deduplicate(offers)

    def deduplicate(self, offers: list[NormalizedOffer]) -> list[NormalizedOffer]:
        return _resale_deduplicate(offers)


# ---------------------------------------------------------------------------
# 3. Allegro Lokalnie
# ---------------------------------------------------------------------------
class AllegroLokalnieAdapter(StoreAdapter):
    adapter_name = "allegro_lokalnie"
    _CARD_RX = re.compile(r'<article\b[^>]*(?:data-testid=["\']offer-card["\']|class="[^"]*mlc-itembox[^"]*")', re.I)

    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        offers: list[NormalizedOffer] = []
        raw_json = _try_json(body)
        items = None
        if isinstance(raw_json, dict):
            items = raw_json.get("items") or raw_json.get("offers")
        if items is None:
            nd = extract_next_data(body)
            if nd:
                pp = (nd.get("props") or {}).get("pageProps") or {}
                items = pp.get("offers") or pp.get("items")

        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                price_d = it.get("price") if isinstance(it.get("price"), dict) else {}
                o = self.build_offer(
                    title=it.get("title") or it.get("name") or "",
                    url=it.get("url") or "",
                    price=price_d.get("amount") or it.get("price"),
                    currency=str(price_d.get("currency") or self.currency),
                    brand_hint=str(it.get("brand") or ""),
                    sku_hint=str(it.get("sku") or ""),
                    sizes=[str(it.get("size"))] if it.get("size") else (it.get("sizes") or []),
                    image_url=it.get("image") or it.get("thumbnailUrl") or "",
                    condition_raw=str(it.get("condition") or it.get("state") or ""),
                    description=str(it.get("description") or ""),
                    base_url=url,
                    reject_used=True,
                )
                if o:
                    offers.append(o)
            return _resale_deduplicate(offers)

        offers = self.parse_json_ld_offers(body, url)
        if offers:
            return _resale_deduplicate(offers)

        for card in _split_chunks(body, self._CARD_RX):
            href_m = re.search(r'<a\b[^>]*href="([^"]+)"', card, re.I)
            title_m = re.search(r'<h3\b[^>]*>(.*?)</h3>', card, re.I | re.S)
            price_m = re.search(r'class="[^"]*ml-offer-price__dollars[^"]*"[^>]*>([^<]+)<', card, re.I) or re.search(
                r'(\d{1,4}(?:[ \u00a0]\d{3})*(?:[.,]\d{2})?)\s*z[łl]', card, re.I
            )
            cond_m = re.search(r'Stan:\s*</[^>]+>\s*<[^>]+>([^<]+)<', card, re.I) or re.search(
                r'data-condition="([^"]+)"', card, re.I
            )
            size_m = re.search(r'Rozmiar:\s*([0-9., ]+|XS|S|M|L|XL)', card, re.I)
            img_m = re.search(r'<img\b[^>]*(?:data-src|src)="([^"]+)"', card, re.I)
            if href_m and title_m and price_m:
                o = self.build_offer(
                    title=clean_text(title_m.group(1)),
                    url=href_m.group(1),
                    price=price_m.group(1),
                    sizes=[size_m.group(1).strip()] if size_m else [],
                    image_url=img_m.group(1) if img_m else "",
                    condition_raw=cond_m.group(1) if cond_m else "",
                    base_url=url,
                    reject_used=True,
                )
                if o:
                    offers.append(o)
        return _resale_deduplicate(offers)

    def deduplicate(self, offers: list[NormalizedOffer]) -> list[NormalizedOffer]:
        return _resale_deduplicate(offers)


RESALE_ADAPTERS: dict[str, type[StoreAdapter]] = {
    "vinted_pl": VintedPlAdapter,
    "olx_pl": OlxPlAdapter,
    "allegro_lokalnie": AllegroLokalnieAdapter,
}
