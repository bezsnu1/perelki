"""Plugin registry & dynamic loader for all 43 PL, EU, and resale store adapters."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterable

from ..base import StoreAdapter
from ..currency import resolve_fx_rates
from .eu_stores import EU_ADAPTERS as _BASE_EU_ADAPTERS
from .extra_stores import EXTRA_ADAPTERS, EXTRA_EU_ADAPTERS, EXTRA_PL_ADAPTERS
from .pl_stores import PL_ADAPTERS as _BASE_PL_ADAPTERS
from .resale_pl import RESALE_ADAPTERS
from .wave8_stores import WAVE8_ADAPTERS, WAVE8_EU_ADAPTERS, WAVE8_PL_ADAPTERS

PL_ADAPTERS: dict[str, type[StoreAdapter]] = {**_BASE_PL_ADAPTERS, **EXTRA_PL_ADAPTERS, **WAVE8_PL_ADAPTERS}
EU_ADAPTERS: dict[str, type[StoreAdapter]] = {**_BASE_EU_ADAPTERS, **EXTRA_EU_ADAPTERS, **WAVE8_EU_ADAPTERS}

ADAPTER_REGISTRY: dict[str, type[StoreAdapter]] = {
    **PL_ADAPTERS,
    **EU_ADAPTERS,
    **RESALE_ADAPTERS,
}

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "stores.json"


def load_stores_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def resolve_enabled_brands(
    config: dict[str, Any],
    override_brands: Iterable[str] | None = None,
    env: dict[str, str] | None = None,
) -> list[str]:
    if override_brands is not None:
        return [b.strip() for b in override_brands if b and b.strip()]
    env_map = os.environ if env is None else env
    env_val = env_map.get("ENABLED_BRANDS")
    if env_val:
        return [b.strip() for b in env_val.split(",") if b.strip()]
    brands_cfg = config.get("enabledBrands") or {}
    if isinstance(brands_cfg, dict):
        return [name for name, meta in brands_cfg.items() if not isinstance(meta, dict) or meta.get("enabled", True)]
    if isinstance(brands_cfg, list):
        return [str(b) for b in brands_cfg]
    return ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"]


def create_adapter(
    store_cfg: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    fx_rates: dict[str, float] | None = None,
    enabled_brands: Iterable[str] | None = None,
) -> StoreAdapter:
    adapter_key = str(store_cfg.get("adapter") or store_cfg.get("id") or "")
    cls = ADAPTER_REGISTRY.get(adapter_key)
    if cls is None:
        raise KeyError(f"Unknown store adapter: {adapter_key!r}. Available: {sorted(ADAPTER_REGISTRY)}")
    cfg = config or {}
    hot = cfg.get("hotSizes") or {}
    rates = resolve_fx_rates(fx_rates if fx_rates is not None else cfg.get("fxRates"))
    brands = resolve_enabled_brands(cfg, override_brands=enabled_brands)
    return cls(
        store_cfg,
        fx_rates=rates,
        enabled_brands=brands,
        hot_footwear=hot.get("footwearEU"),
        hot_apparel=hot.get("apparel"),
    )


def build_adapters(
    config: dict[str, Any] | None = None,
    *,
    only_enabled: bool = True,
    store_ids: Iterable[str] | None = None,
    layers: Iterable[str] | None = None,
    enabled_brands: Iterable[str] | None = None,
) -> list[StoreAdapter]:
    cfg = config if config is not None else load_stores_config()
    id_filter = {s.strip() for s in store_ids if s.strip()} if store_ids else None
    layer_filter = {l.strip() for l in layers if l.strip()} if layers else None

    out: list[StoreAdapter] = []
    for st in cfg.get("stores") or []:
        if only_enabled and not st.get("enabled", True):
            continue
        if id_filter is not None and st.get("id") not in id_filter:
            continue
        if layer_filter is not None and st.get("layer") not in layer_filter:
            continue
        out.append(create_adapter(st, config=cfg, enabled_brands=enabled_brands))
    return out


__all__ = [
    "ADAPTER_REGISTRY",
    "EU_ADAPTERS",
    "EXTRA_ADAPTERS",
    "EXTRA_EU_ADAPTERS",
    "EXTRA_PL_ADAPTERS",
    "PL_ADAPTERS",
    "RESALE_ADAPTERS",
    "WAVE8_ADAPTERS",
    "WAVE8_EU_ADAPTERS",
    "WAVE8_PL_ADAPTERS",
    "build_adapters",
    "create_adapter",
    "load_stores_config",
    "resolve_enabled_brands",
]
