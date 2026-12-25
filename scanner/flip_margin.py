"""Vinted PL. Wynik jednej sztuki przy cenie bazowej i po obniżce o 15%."""
from __future__ import annotations

import math
from typing import Any

from . import resell_engine


def _amount(value: Any) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return round(amount, 2) if math.isfinite(amount) and amount > 0 else 0.0


def margin(d: dict[str, Any], *, min_net=0, min_roi=0) -> dict[str, float]:
    """Kwoty w PLN. Próg oznacza cenę wystawienia przed negocjacjami."""
    buy = _amount(d.get("price", d.get("price_pln")))
    if not buy:
        return dict(cost=0.0, net=0.0, stress_net=0.0, stress_roi=0.0, stress_sell=0.0, break_even=0.0)

    free = _amount(d.get("free"))
    free_shipping = bool(free and buy >= free)
    fee = _amount(d.get("base_fee", d.get("fee", d.get("shipping_pln"))))
    shoe = bool(d.get("shoe") or d.get("category") == "footwear")
    # resell_gross_pln zawiera już korektę za stan. Brakujący wynik odtwarzamy z ceny DS.
    if d.get("resell_gross_pln") is not None:
        sell = _amount(d["resell_gross_pln"])
    else:
        base = _amount(d.get("resell_base_pln") or d.get("est_resale_pln") or d.get("lens_resale"))
        sell = round(base * resell_engine.condition_multiplier(d.get("condition_grade") or "DS", shoe), 2)

    def quote(listing: float) -> dict[str, Any]:
        return resell_engine.calculate_profit(
            buy, listing, platform="vinted", is_shoe=shoe,
            inbound_shipping_pln=0.0 if free_shipping else fee,
            shipping_unknown=bool(d.get("shipping_unknown") and not free_shipping),
            currency=str(d.get("currency") or "PLN"), domain=str(d.get("domain") or ""),
            url=str(d.get("url") or ""), source_type=str(d.get("source_type") or "store"),
        )

    regular = quote(sell)
    stress_sell = round(sell * 0.85, 2)
    stress = quote(stress_sell)
    cost = regular["total_buy_cost_pln"]
    def required_listing(target):
        # Pierwszy grosz spełniający cel przy zaokrągleniach stosowanych w silniku.
        low, high = 0, math.ceil((cost + regular["selling_costs_pln"] + target + 1) * 200)
        while high - low > 1:
            mid = (low + high) // 2
            if quote(mid / 100)["net_profit_pln"] >= target:
                high = mid
            else:
                low = mid
        return high / 100

    result = dict(cost=cost, net=regular["net_profit_pln"], stress_net=stress["net_profit_pln"],
                  stress_roi=stress["roi_pct"], stress_sell=stress_sell, break_even=required_listing(0))
    if min_net or min_roi:
        # Interactive Vinted quote for a user's own asking price. Never infer a sale from a listing.
        result["fixed_cost"] = round(cost + quote(0)["selling_costs_pln"], 2)
        result["negotiation_pct"] = resell_engine.PLATFORMS["vinted"]["negotiation_pct"]
        result["target_sell"] = required_listing(max(min_net, cost * min_roi / 100))
    return result
