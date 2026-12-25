"""Currency conversion (EUR/GBP/USD -> PLN) and EU shipping cost calculator."""
from __future__ import annotations

import os
from typing import Mapping

DEFAULT_FX_RATES: dict[str, float] = {
    "PLN": 1.0,
    "EUR": 4.30,
    "GBP": 5.05,
    "USD": 4.00,
    "CZK": 0.17,
    "SEK": 0.39,
    "DKK": 0.58,
}

_ENV_FX_KEYS: dict[str, str] = {
    "EUR": "FX_EUR_PLN",
    "GBP": "FX_GBP_PLN",
    "USD": "FX_USD_PLN",
    "CZK": "FX_CZK_PLN",
    "SEK": "FX_SEK_PLN",
    "DKK": "FX_DKK_PLN",
}


def resolve_fx_rates(
    config_rates: Mapping[str, float] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, float]:
    """Merge default FX rates <- config/stores.json <- environment variables."""
    rates = dict(DEFAULT_FX_RATES)
    if config_rates:
        for cur, val in config_rates.items():
            try:
                f = float(val)
                if f > 0:
                    rates[str(cur).upper()] = f
            except (TypeError, ValueError):
                continue
    source_env = os.environ if env is None else env
    for cur, key in _ENV_FX_KEYS.items():
        raw = source_env.get(key)
        if raw:
            try:
                f = float(str(raw).replace(",", "."))
                if f > 0:
                    rates[cur] = f
            except ValueError:
                continue
    rates["PLN"] = 1.0
    return rates


def convert_to_pln(
    amount: float | int | None,
    currency: str,
    fx_rates: Mapping[str, float] | None = None,
) -> float:
    if amount is None:
        return 0.0
    val = float(amount)
    if val <= 0:
        return 0.0
    cur = (currency or "PLN").strip().upper()
    if cur in ("ZŁ", "ZL"):
        cur = "PLN"
    elif cur == "€":
        cur = "EUR"
    elif cur == "£":
        cur = "GBP"
    elif cur == "$":
        cur = "USD"
    rates = fx_rates if fx_rates is not None else DEFAULT_FX_RATES
    rate = float(rates.get(cur, 0.0))
    if rate <= 0:
        raise ValueError(f"Unsupported currency or invalid FX rate for: {cur}")
    return round(val * rate, 2)


def calculate_shipping_pln(
    price_native: float,
    currency: str,
    shipping_cost_native: float | None = 0.0,
    free_shipping_from_native: float | None = None,
    fx_rates: Mapping[str, float] | None = None,
) -> float:
    """Compute estimated shipping to Poland in PLN, respecting free-shipping thresholds."""
    ship = float(shipping_cost_native or 0.0)
    if ship <= 0:
        return 0.0
    if free_shipping_from_native is not None:
        threshold = float(free_shipping_from_native)
        if threshold >= 0 and float(price_native or 0.0) >= threshold:
            return 0.0
    return convert_to_pln(ship, currency, fx_rates)
