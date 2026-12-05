"""Wycena (mediana aktywnych ofert × haircut), odrzucanie wartości skrajnych, zysk po kosztach i ROI."""
import statistics


def trimmed(prices, vcfg):
    """Odrzuca wartości skrajne: poza [outlier_low, outlier_high] × mediana, a przy ≥8 ofertach także poza płotkami IQR."""
    p = sorted(x for x in prices if x and x > 0)
    if len(p) < 3:
        return p
    med = statistics.median(p)
    p = [x for x in p if vcfg["outlier_low"] * med <= x <= vcfg["outlier_high"] * med]
    if len(p) >= 8:
        q = statistics.quantiles(p, n=4)
        iqr = q[2] - q[0]
        lo, hi = q[0] - vcfg["iqr_k"] * iqr, q[2] + vcfg["iqr_k"] * iqr
        p = [x for x in p if lo <= x <= hi]
    return p


def build_sample(entries, vcfg):
    """entries: [(cena, 'new'|'used'|'unknown'), …] (aktywne oferty tego samego modelu).

    Z oferty tego samego stanu (nowe), jeśli jest ich dość; inaczej ze wszystkich (mixed=True – niższa pewność)."""
    need = vcfg["min_sample"]
    if vcfg["prefer_same_condition"]:
        same = trimmed([p for p, c in entries if c == "new"], vcfg)
        if len(same) >= need:
            return same, False
    mixed = trimmed([p for p, _ in entries], vcfg)
    return mixed, True


def estimate(entries, vcfg, ref_price=None):
    """{'median','n','sale','mixed','capped'} albo None, gdy próbka < min_sample."""
    sample, mixed = build_sample(entries, vcfg)
    if len(sample) < vcfg["min_sample"]:
        return None
    med = statistics.median(sample)
    sale = med * vcfg["haircut"]
    capped = False
    if ref_price and sale > ref_price * vcfg["ref_cap_factor"]:      # ochrona przed zawyżoną próbką
        sale, capped = ref_price * vcfg["ref_cap_factor"], True
    return {"median": med, "n": len(sample), "sale": sale, "mixed": mixed, "capped": capped}


def buy_cost(price, source, ecfg):
    """Koszt zakupu: cena + opłata kupującego (Vinted) + wysyłka do nas (config.costs[źródło])."""
    c = ecfg["costs"][source]
    fee = price * c["buyer_fee_pct"] + c["buyer_fee_fixed_pln"]
    return price + fee + c["ship_pln"], fee, c["ship_pln"]


def profit(price, source, est, ecfg, repair_cost=0.0):
    """Zysk po wysyłce i kosztach sprzedaży; ROI względem całkowitego kosztu zakupu (z naprawą)."""
    cost, fee, ship = buy_cost(price, source, ecfg)
    cost += repair_cost
    gain = est["sale"] - cost - ecfg["valuation"]["sell_costs_pln"]
    return {"cost": cost, "fee": fee, "ship": ship, "profit": gain, "roi": gain / cost if cost else 0.0}


def suspicious(price, median, ecfg):
    """Podejrzanie tanio: cena więcej niż suspicious_below (domyślnie 60%) poniżej mediany."""
    return bool(median) and price < median * (1 - ecfg["suspicious_below"])
