"""Jednolity format oferty wspólny dla wszystkich źródeł."""


def to_float(x):
    try:
        if isinstance(x, dict):
            x = x.get("amount", x.get("value"))
        return float(str(x).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def make_offer(source, oid, title, price, url, desc="", currency="PLN", image=None, city=None,
               shipping=None, condition_raw=None, seller=None, created=None):
    """Oferta w ujednoliconym formacie. Pola opcjonalne mogą być None.

    price – cena w PLN; condition_raw – stan tak, jak podaje źródło (np. „Nowy z metką”, „new”) albo None;
    seller – {"name", "rating" (0–5 albo None), "reviews" (int albo None)}."""
    return {
        "key": f"{source}:{oid}", "source": source, "id": str(oid),
        "title": str(title or "").strip(), "desc": str(desc or "").strip()[:600],
        "price": float(price), "currency": currency, "url": url, "image": image,
        "city": city, "shipping": shipping, "condition_raw": condition_raw,
        "seller": seller or {"name": None, "rating": None, "reviews": None}, "created": created,
    }
