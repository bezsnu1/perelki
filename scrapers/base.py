"""Unified StoreAdapter interface and NormalizedOffer schema for Multi-Store Resell v2."""
from __future__ import annotations

import abc
import html as htmlmod
import json
import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse

from .currency import calculate_shipping_pln, convert_to_pln, resolve_fx_rates
from .health import HealthMonitor, utc_now_iso
from .http_client import FetchResult, RateLimitedHttpClient
from .sizes import (
    detect_condition_and_authenticity,
    extract_hot_sizes,
    is_kids_or_youth,
    normalize_sizes_list,
)
from .sku import DEFAULT_ENABLED_BRANDS, canonical_brand, extract_colorway, extract_sku

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
NUM_RE = re.compile(r"(?P<sign>^[-−]\s*|[-−](?=[€£$\d]))?(?:[€£$]\s*)?(?P<num>\d[\d\s\u00a0\u202f.,']*)")
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
NEXT_DATA_RE = re.compile(
    r'<script\b[^>]*id\s*=\s*["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
APPAREL_HINT_RE = re.compile(
    r"\b(?:hoodie|sweatshirt|bluza|kurtk\w*|jacket|coat|parka|t-?shirt|tee|koszul\w*|spodn\w*|pants?|joggers?|shorts?|szort\w*|fleece|polar|vest|kamizelk\w*|track\s*top|pullover|crewneck)\b",
    re.I,
)
WOMEN_HINT_RE = re.compile(r"\b(?:women'?s?|wmns|damski\w*|kobiety|female|dla\s+kobiet|\(w\))\b", re.I)


def clean_text(raw: Any) -> str:
    if raw is None:
        return ""
    s = str(raw).replace("\x00", "").lstrip("\ufeff")
    return WS_RE.sub(" ", htmlmod.unescape(TAG_RE.sub(" ", s))).strip()


def parse_price(raw: Any) -> float:
    """Parse prices like '329,99 zł', '€ 129,95', '1 299,00 PLN', '£89.99', '1.199,00'."""
    if isinstance(raw, bool):
        return 0.0
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v if (math.isfinite(v) and v > 0) else 0.0
    if not raw:
        return 0.0
    text = htmlmod.unescape(str(raw)).replace("\x00", "").lstrip("\ufeff").strip()
    m = NUM_RE.search(text)
    if not m:
        return 0.0
    if m.group("sign"):
        return 0.0
    s = re.sub(r"[\s\u00a0\u202f']", "", m.group("num")).rstrip(".,")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + ("." + tail if len(tail) != 3 else tail)
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3):
        s = s.replace(".", "")
    try:
        v = float(s)
        return v if (math.isfinite(v) and v > 0) else 0.0
    except ValueError:
        return 0.0


def extract_attr(tag: str, name: str) -> str:
    m = re.search(rf'\s{re.escape(name)}\s*=\s*"([^"]*)"', tag or "", re.I) or re.search(
        rf"\s{re.escape(name)}\s*=\s*'([^']*)'", tag or "", re.I
    )
    return htmlmod.unescape(m.group(1)).strip() if m else ""


def extract_json_ld(html_text: str) -> list[Any]:
    """Extract all valid JSON-LD payloads from HTML."""
    blocks: list[Any] = []
    safe_html = str(html_text or "").replace("\x00", "")
    for m in JSON_LD_RE.finditer(safe_html):
        raw = m.group(1).lstrip("\ufeff").strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except ValueError:
            try:
                parsed = json.loads(htmlmod.unescape(raw))
            except ValueError:
                continue
        if isinstance(parsed, list):
            blocks.extend(parsed)
        else:
            blocks.append(parsed)
    return blocks


def extract_next_data(html_text: str) -> dict[str, Any]:
    m = NEXT_DATA_RE.search(html_text or "")
    if not m:
        return {}
    try:
        data = json.loads(m.group(1).strip())
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def extract_embedded_json(html_text: str, marker_rx: re.Pattern[str]) -> Any:
    """Extract a balanced JSON object or array immediately following a marker regex."""
    m = marker_rx.search(html_text or "")
    if not m:
        return None
    start = m.end()
    n = len(html_text)
    while start < n and html_text[start] not in "{[":
        start += 1
    if start >= n:
        return None
    open_ch = html_text[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_str = False
    esc = False
    for idx in range(start, min(n, start + 1_500_000)):
        ch = html_text[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html_text[start: idx + 1])
                    except ValueError:
                        return None
    return None


@dataclass
class NormalizedOffer:
    """Standardized multi-store offer schema shared across all adapters, arbitrage, alerts & UI."""

    sku: str
    styleCode: str
    brand: str
    model: str
    colorway: str
    pricePLN: float
    originalPricePLN: float | None
    discountPct: float
    sizesEU: list[str]
    condition: str
    source: str
    url: str
    imageUrl: str
    fetchedAt: str
    # Enriched operational fields
    title: str = ""
    sourceName: str = ""
    layer: str = "pl_retail"
    currency: str = "PLN"
    rawPrice: float = 0.0
    shippingPLN: float = 0.0
    totalCostPLN: float = 0.0
    category: str = "footwear"
    hotSizes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StoreAdapter(abc.ABC):
    """Base plugin class for every store adapter (PL retail, EU retail, PL resale)."""

    adapter_name: str = "base"
    accept_json: bool = False
    extra_headers: dict[str, str] = {}

    def __init__(
        self,
        store_config: dict[str, Any],
        *,
        fx_rates: dict[str, float] | None = None,
        enabled_brands: Iterable[str] | None = None,
        hot_footwear: Iterable[str] | None = None,
        hot_apparel: Iterable[str] | None = None,
    ) -> None:
        self.config = dict(store_config)
        self.store_id: str = str(store_config["id"])
        self.store_name: str = str(store_config.get("name") or self.store_id)
        self.layer: str = str(store_config.get("layer") or "pl_retail")
        self.currency: str = str(store_config.get("currency") or "PLN").upper()
        self.shipping_cost: float = float(store_config.get("shippingCost") or 0.0)
        raw_free = store_config.get("freeShippingFrom")
        self.free_shipping_from: float | None = None if raw_free is None else float(raw_free)
        self.rate_limit_ms: int = int(store_config.get("rateLimitMs") or 1000)
        self.urls: list[str] = list(store_config.get("urls") or [])
        self.fx_rates: dict[str, float] = resolve_fx_rates(fx_rates)
        if enabled_brands is not None:
            self.enabled_brands: set[str] = {canonical_brand(b) for b in enabled_brands if canonical_brand(b)}
        else:
            self.enabled_brands = set(DEFAULT_ENABLED_BRANDS)
        self.extra_headers: dict[str, str] = dict(type(self).extra_headers)
        self.hot_footwear = list(hot_footwear) if hot_footwear else None
        self.hot_apparel = list(hot_apparel) if hot_apparel else None
        self.is_resale = self.layer == "pl_resale"

    def build_offer(
        self,
        *,
        title: str,
        url: str,
        price: float | str,
        original_price: float | str | None = None,
        currency: str | None = None,
        brand_hint: str = "",
        sku_hint: str = "",
        colorway_hint: str = "",
        sizes: Iterable[str] | None = None,
        image_url: str = "",
        condition_raw: str = "",
        description: str = "",
        base_url: str = "",
        fetched_at: str | None = None,
        reject_used: bool = True,
    ) -> NormalizedOffer | None:
        clean_title = clean_text(title)
        if not clean_title or not url:
            return None

        raw_price = parse_price(price)
        if raw_price <= 0:
            return None

        raw_orig = parse_price(original_price) if original_price is not None else 0.0
        if raw_orig <= raw_price * 1.005:
            raw_orig = 0.0

        full_url = urljoin(base_url, htmlmod.unescape(str(url).strip())) if base_url else htmlmod.unescape(str(url).strip())
        if urlparse(full_url).scheme.lower() not in ("http", "https"):
            return None
        full_img = urljoin(base_url, htmlmod.unescape(str(image_url).strip())) if (base_url and image_url) else htmlmod.unescape(str(image_url or "").strip())
        if full_img and urlparse(full_img).scheme.lower() not in ("http", "https"):
            full_img = ""

        # Kids / GS / TD / PS guard
        raw_sizes_list = [clean_text(s) for s in (sizes or []) if clean_text(s)]
        is_kids, _ = is_kids_or_youth(clean_title, full_url, raw_sizes_list)
        if is_kids:
            return None

        # Condition & fake/replica guard (crucial for Vinted/OLX/Allegro Lokalnie)
        condition, is_fake, _ = detect_condition_and_authenticity(
            clean_title, description, condition_raw, is_resale=self.is_resale
        )
        if is_fake:
            return None
        if self.is_resale and reject_used and condition == "used":
            return None

        # Brand, SKU, Model extraction
        sku_info = extract_sku(
            title=clean_title,
            sku=clean_text(sku_hint),
            url=full_url,
            brand=clean_text(brand_hint),
            description=clean_text(description),
            enabled_brands=self.enabled_brands,
        )
        brand = sku_info["brand"]
        if not brand or brand not in self.enabled_brands:
            return None

        sku = sku_info["sku"]
        model = sku_info["model"]
        colorway = extract_colorway(clean_title, clean_text(colorway_hint))

        # Category & Gender detection for accurate US/UK/CM -> EU mapping
        category = "apparel" if APPAREL_HINT_RE.search(clean_title) else "footwear"
        gender = "w" if WOMEN_HINT_RE.search(clean_title) else "u"
        sizes_eu = normalize_sizes_list(raw_sizes_list, gender=gender, brand=brand, category=category)
        hot_sizes = extract_hot_sizes(
            sizes_eu,
            hot_footwear=self.hot_footwear,
            hot_apparel=self.hot_apparel,
            category=category,
        )

        # Currency -> PLN + EU/PL shipping
        cur = (currency or self.currency or "PLN").strip().upper()
        try:
            price_pln = convert_to_pln(raw_price, cur, self.fx_rates)
            orig_pln = convert_to_pln(raw_orig, cur, self.fx_rates) if raw_orig > 0 else None
            shipping_pln = calculate_shipping_pln(
                raw_price,
                cur,
                self.shipping_cost,
                self.free_shipping_from,
                self.fx_rates,
            )
        except ValueError:
            return None

        discount_pct = round((1.0 - price_pln / orig_pln) * 100.0, 1) if (orig_pln and orig_pln > price_pln) else 0.0
        total_cost_pln = round(price_pln + shipping_pln, 2)

        return NormalizedOffer(
            sku=sku,
            styleCode=sku,
            brand=brand,
            model=model,
            colorway=colorway,
            pricePLN=price_pln,
            originalPricePLN=orig_pln,
            discountPct=discount_pct,
            sizesEU=sizes_eu,
            condition=condition if condition != "unknown" else ("new" if not self.is_resale else "new_without_tags"),
            source=self.store_id,
            url=full_url,
            imageUrl=full_img,
            fetchedAt=fetched_at or utc_now_iso(),
            title=clean_title,
            sourceName=self.store_name,
            layer=self.layer,
            currency=cur,
            rawPrice=round(raw_price, 2),
            shippingPLN=shipping_pln,
            totalCostPLN=total_cost_pln,
            category=category,
            hotSizes=hot_sizes,
        )

    def parse_json_ld_offers(self, html_text: str, base_url: str) -> list[NormalizedOffer]:
        """Generic JSON-LD Product / ItemList fallback parser available to all adapters."""
        offers: list[NormalizedOffer] = []
        products: list[dict[str, Any]] = []

        def _collect(node: Any) -> None:
            if isinstance(node, list):
                for x in node:
                    _collect(x)
                return
            if not isinstance(node, dict):
                return
            t = str(node.get("@type") or "").lower()
            if t == "product":
                products.append(node)
            elif t == "itemlist":
                elems = node.get("itemListElement")
                if isinstance(elems, list):
                    for el in elems:
                        if isinstance(el, dict):
                            _collect(el.get("item") or el)
            if "@graph" in node:
                _collect(node["@graph"])

        for blk in extract_json_ld(html_text):
            _collect(blk)

        for prod in products:
            name = prod.get("name") or ""
            brand_obj = prod.get("brand")
            brand_hint = brand_obj.get("name", "") if isinstance(brand_obj, dict) else str(brand_obj or "")
            sku_hint = str(prod.get("sku") or prod.get("mpn") or prod.get("productID") or "")
            img_raw = prod.get("image")
            if isinstance(img_raw, list) and img_raw:
                first_img = img_raw[0]
                image_url = first_img.get("url", "") if isinstance(first_img, dict) else (first_img if isinstance(first_img, str) else "")
            elif isinstance(img_raw, dict):
                image_url = str(img_raw.get("url") or "")
            else:
                image_url = img_raw if isinstance(img_raw, str) else ""
            color = str(prod.get("color") or "")
            desc = str(prod.get("description") or "")

            offer_node = prod.get("offers")
            offer_list = offer_node if isinstance(offer_node, list) else ([offer_node] if isinstance(offer_node, dict) else [])
            sizes: list[str] = []
            best_price = 0.0
            best_orig = 0.0
            cur = self.currency
            offer_url = str(prod.get("url") or "")
            cond_raw = ""

            for of in offer_list:
                if not isinstance(of, dict):
                    continue
                avail = str(of.get("availability") or "")
                if "outofstock" in avail.lower():
                    continue
                p = parse_price(of.get("price") or of.get("lowPrice"))
                hi = parse_price(of.get("highPrice"))
                if p > 0 and (best_price == 0.0 or p < best_price):
                    best_price = p
                    cur = str(of.get("priceCurrency") or cur)
                if hi > best_orig:
                    best_orig = hi
                if of.get("url") and not offer_url:
                    offer_url = str(of["url"])
                if of.get("size"):
                    sizes.append(str(of["size"]))
                if of.get("itemCondition") and not cond_raw:
                    ic = str(of["itemCondition"]).lower()
                    cond_raw = "used" if "used" in ic else ("new" if "new" in ic else "")

            if prod.get("size"):
                raw_sz = prod["size"]
                if isinstance(raw_sz, list):
                    sizes.extend(str(s) for s in raw_sz if s is not None)
                else:
                    sizes.append(str(raw_sz))

            offer = self.build_offer(
                title=name,
                url=offer_url or base_url,
                price=best_price,
                original_price=best_orig or None,
                currency=cur,
                brand_hint=brand_hint,
                sku_hint=sku_hint,
                colorway_hint=color,
                sizes=sizes,
                image_url=image_url,
                condition_raw=cond_raw,
                description=desc,
                base_url=base_url,
            )
            if offer:
                offers.append(offer)
        return offers

    def parse_shopify_json(self, body: str, base_url: str) -> list[NormalizedOffer]:
        """Standard Shopify /products.json parser shared by EU boutique adapters (SNS, Asphaltgold, etc.)."""
        if not isinstance(body, str) or not body.strip():
            return []
        try:
            data = json.loads(body.replace("\x00", "").lstrip("\ufeff"))
        except ValueError:
            return []
        products = data.get("products") if isinstance(data, dict) else None
        if not isinstance(products, list):
            return []
        offers: list[NormalizedOffer] = []
        for prod in products:
            if not isinstance(prod, dict):
                continue
            title = str(prod.get("title") or "")
            vendor = str(prod.get("vendor") or "")
            handle = str(prod.get("handle") or "")
            raw_variants = prod.get("variants")
            variants = [v for v in (raw_variants if isinstance(raw_variants, list) else []) if isinstance(v, dict)]
            avail_variants = [v for v in variants if v.get("available", True)]
            if not avail_variants:
                continue
            prices = [parse_price(v.get("price")) for v in avail_variants if parse_price(v.get("price")) > 0]
            if not prices:
                continue
            price = min(prices)
            compares = [parse_price(v.get("compare_at_price")) for v in avail_variants if parse_price(v.get("compare_at_price")) > price]
            orig = max(compares) if compares else None
            sizes = [str(v.get("option1") or v.get("title") or "") for v in avail_variants]
            sku_hint = " ".join(
                str(x) for x in [
                    prod.get("sku") or "",
                    *(v.get("sku") or "" for v in avail_variants[:3]),
                    handle,
                    prod.get("body_html") or "",
                ] if x
            )
            raw_images = prod.get("images")
            images = raw_images if isinstance(raw_images, list) else []
            img = images[0].get("src", "") if images and isinstance(images[0], dict) else ""
            offer = self.build_offer(
                title=title,
                url=urljoin(base_url, f"/products/{handle}") if handle else base_url,
                price=price,
                original_price=orig,
                currency=self.currency,
                brand_hint=vendor,
                sku_hint=sku_hint,
                sizes=sizes,
                image_url=img,
                description=clean_text(prod.get("body_html") or "")[:300],
                base_url=base_url,
            )
            if offer:
                offers.append(offer)
        return offers

    @abc.abstractmethod
    def parse(self, body: str, url: str) -> list[NormalizedOffer]:
        """Parse HTTP response text (JSON or HTML) into NormalizedOffer objects."""

    def deduplicate(self, offers: list[NormalizedOffer]) -> list[NormalizedOffer]:
        """Deduplicate offers within a single store keeping the cheapest / richest entry."""
        by_key: dict[str, NormalizedOffer] = {}
        for of in offers:
            key = f"{of.source}|{of.sku}|{of.url}" if of.sku else f"{of.source}|{of.url}"
            prev = by_key.get(key)
            if prev is None:
                by_key[key] = of
            else:
                # Merge sizes and keep lower price
                merged_sizes = list(dict.fromkeys([*prev.sizesEU, *of.sizesEU]))
                if of.pricePLN < prev.pricePLN:
                    of.sizesEU = merged_sizes
                    by_key[key] = of
                else:
                    prev.sizesEU = merged_sizes
        return list(by_key.values())

    def fetch_offers(
        self,
        client: RateLimitedHttpClient,
        health_monitor: HealthMonitor | None = None,
    ) -> list[NormalizedOffer]:
        """Fetch all configured URLs, apply rate limiting/retries, parse, deduplicate & report health."""
        collected: list[NormalizedOffer] = []
        raw_total = 0
        urls_ok = 0
        urls_checked = 0
        last_status = 0
        last_err_type = "none"
        last_err_msg = ""
        total_latency = 0
        total_retries = 0

        for url in self.urls:
            urls_checked += 1
            res: FetchResult = client.get(
                url,
                rate_limit_ms=self.rate_limit_ms,
                extra_headers=self.extra_headers or None,
                accept_json=self.accept_json,
            )
            total_latency += res.latency_ms
            total_retries += res.retries
            if not res.ok:
                last_status = res.status
                last_err_type = res.error_type
                last_err_msg = res.error_message
                # A block or unresolved rate limit applies to the whole store, not just this category.
                if res.blocked or res.status in (401, 403, 429):
                    break
                continue
            if last_status == 0:
                last_status = res.status
            try:
                parsed = self.parse(res.text, url)
                urls_ok += 1
                raw_total += len(parsed)
                collected.extend(parsed)
            except Exception as exc:
                last_status = res.status
                last_err_type = "parse_error"
                last_err_msg = str(exc)

        deduped = self.deduplicate(collected)
        avg_latency = int(total_latency / max(1, urls_checked))
        if health_monitor is not None:
            health_monitor.record(
                store_id=self.store_id,
                store_name=self.store_name,
                layer=self.layer,
                http_status=last_status,
                offers_count=len(deduped),
                raw_count=raw_total,
                latency_ms=avg_latency,
                error_type=last_err_type if (urls_ok < len(self.urls) or not deduped) else "none",
                error_message=last_err_msg if (urls_ok < len(self.urls) or not deduped) else "",
                urls_checked=urls_checked,
                urls_ok=urls_ok,
                retries=total_retries,
            )
        return deduped
