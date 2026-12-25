"""Perelki Multi-Store Resell v2 modular scraper & cross-store arbitrage package."""

from .base import NormalizedOffer, StoreAdapter
from .currency import calculate_shipping_pln, convert_to_pln, resolve_fx_rates
from .health import HealthMonitor, StoreHealthRecord
from .http_client import FetchResult, RateLimitedHttpClient
from .sizes import (
    detect_condition_and_authenticity,
    extract_hot_sizes,
    is_kids_or_youth,
    normalize_size_to_eu,
    normalize_sizes_list,
)
from .sku import detect_brand, detect_model, extract_all_skus, extract_sku, normalize_sku

__all__ = [
    "FetchResult",
    "HealthMonitor",
    "NormalizedOffer",
    "RateLimitedHttpClient",
    "StoreAdapter",
    "StoreHealthRecord",
    "calculate_shipping_pln",
    "convert_to_pln",
    "detect_brand",
    "detect_condition_and_authenticity",
    "detect_model",
    "extract_all_skus",
    "extract_hot_sizes",
    "extract_sku",
    "is_kids_or_youth",
    "normalize_size_to_eu",
    "normalize_sizes_list",
    "normalize_sku",
    "resolve_fx_rates",
]
