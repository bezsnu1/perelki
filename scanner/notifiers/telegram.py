"""Telegram - alerty do grupy. Wlaczony, gdy sa zmienne srodowiskowe
TELEGRAM_BOT_TOKEN i TELEGRAM_CHAT_ID (GitHub Secrets w chmurze, plik .env
lokalnie). Bez nich skaner dziala normalnie i nic nie wysyla.
Format alertu: tylko fakty - cena, stara cena, znizka, najnizsza cena
z 30 dni (gdy sklep ja podaje), koszt calkowity, mediana Vinted (jak jest),
zysk, rozmiary, link do sklepu i do wyszukiwania na Vinted. Bez ozdobnikow.
Blad wysylki NIE jest cichy: send() zwraca opis bledu (bez tokenu).
Limit Telegrama (HTTP 429): czekamy tyle, ile kaze Telegram (max 60 s),
i probujemy jeszcze raz.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

TIER_LABEL = {
    "VERIFIED": "ZWERYFIKOWANE VINTED",
    "PRICE_ERROR": "MOZLIWY BLAD CENOWY",
    "MEGA_DEAL": "MEGA OKAZJA",
    "MARKET": "OKAZJA (mediana sklepow)",
}
MAX_RETRY_AFTER = 60


def enabled() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def format_deal(deal: dict) -> str:
    lines = []
    if deal.get("tier") in TIER_LABEL:
        lines.append(TIER_LABEL[deal["tier"]])
    lines += [
        f"{deal['brand']} - {deal['title']}",
        f"Sklep: {deal['store']}",
        f"Cena: {deal['price_pln']:.0f} zl (bylo {deal['original_price_pln']:.0f} zl, -{deal['discount_pct']:.0f}%)"
        if deal.get("original_price_pln") else f"Cena: {deal['price_pln']:.0f} zl",
    ]
    omni = deal.get("omnibus_pln")
    if omni:
        real = deal.get("real_discount_pct") or 0
        lines.append(f"Najnizsza cena z 30 dni: {omni:.0f} zl (realnie -{real:.0f}%)")
    ship = deal.get("shipping_pln") or 0
    lines.append(f"Koszt calkowity: {deal['total_cost_pln']:.0f} zl"
                 + (f" (w tym wysylka {ship:.0f} zl)" if ship else ""))
    if deal.get("fresh_drop") and deal.get("prev_price_pln"):
        lines.append(f"FRESH DROP: spadlo z {deal['prev_price_pln']:.0f} zl na {deal['price_pln']:.0f} zl")
    if deal.get("vinted_median_pln"):
        src_map = {"live_sku": "po kodzie SKU", "price_book": "z cennika 24/7", "cache": "z pamieci"}
        src_tag = src_map.get(deal.get("vinted_source") or "", "Nowe")
        lines.append(f"Vinted ({src_tag}, P25): {deal['vinted_median_pln']:.0f} zl ({deal['vinted_offers']} ofert)")
    if deal.get("profit_pln"):
        lines.append(f"Zysk: {deal['profit_pln']:.0f} zl (x{deal['multiplier']})")
    if deal.get("bundle_profit_pln") and deal.get("bundle_profit_pln") > (deal.get("profit_pln") or 0) + 10:
        lines.append(f"Przy 2 szt. w sklepie: koszt {deal['bundle_cost_pln']:.0f} zl, zysk +{deal['bundle_profit_pln']:.0f} zl")
    if deal.get("sizes"):
        sz_warn = " [UWAGA: tylko 1 rozmiar]" if deal.get("size_status") == "single" else ""
        lines.append("Rozmiary: " + ", ".join(deal["sizes"][:8]) + sz_warn)
    if deal.get("return_risk"):
        lines.append(f"Ryzyko zwrotu: {deal['return_risk']}")
    lines.append(deal["url"])
    if deal.get("note"):
        lines.append(deal["note"])
    if deal.get("vinted_url"):
        label = "Wyniki Vinted" if deal.get("verified") else "Sprawdz na Vinted"
        lines.append(f"{label}: {deal['vinted_url']}")
    return "\n".join(lines)


def _post(token: str, payload: bytes) -> tuple[bool, str, float]:
    """(ok, blad, retry_after w s albo 0)."""
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return (True, "", 0) if resp.status == 200 else (False, f"HTTP {resp.status}", 0)
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            body = {}
        finally:
            e.close()
        desc = body.get("description", "") if isinstance(body, dict) else ""
        retry = 0.0
        if e.code == 429 and isinstance(body, dict):
            try:
                retry = float((body.get("parameters") or {}).get("retry_after") or 5)
            except (TypeError, ValueError):
                retry = 5.0
        return False, f"HTTP {e.code} {desc}".strip(), retry
    except Exception as e:  # siec, timeout - bez URL-a, bo URL zawiera token
        return False, type(e).__name__, 0


def send_text(text: str) -> tuple[bool, str]:
    """(True, "") albo (False, opis bledu). Opis nigdy nie zawiera tokenu."""
    if not enabled():
        return False, "brak TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID"
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    payload = json.dumps({"chat_id": chat_id, "text": text[:4000],
                          "disable_web_page_preview": False}).encode()
    ok, err, retry = _post(token, payload)
    if not ok and retry:
        time.sleep(min(retry, MAX_RETRY_AFTER) + 1)
        ok, err, _ = _post(token, payload)
    return ok, err


def send(deal: dict) -> tuple[bool, str]:
    return send_text(format_deal(deal))
