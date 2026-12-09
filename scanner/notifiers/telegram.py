"""Telegram - alerty do grupy. Wlaczony, gdy sa zmienne srodowiskowe
TELEGRAM_BOT_TOKEN i TELEGRAM_CHAT_ID (GitHub Secrets w chmurze, plik .env
lokalnie). Bez nich skaner dziala normalnie i nic nie wysyla.
Format alertu: tylko fakty - cena, stara cena, znizka, koszt calkowity,
mediana Vinted (jak jest), zysk, rozmiary, link. Bez ozdobnikow.
Blad wysylki NIE jest cichy: send() zwraca opis bledu (bez tokenu).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

TIER_LABEL = {
    "VERIFIED": "ZWERYFIKOWANE VINTED",
    "PRICE_ERROR": "MOZLIWY BLAD CENOWY",
    "MEGA_DEAL": "MEGA OKAZJA",
    "MARKET": "OKAZJA (mediana sklepow)",
}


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
        f"Koszt calkowity: {deal['total_cost_pln']:.0f} zl",
    ]
    if deal.get("vinted_median_pln"):
        lines.append(f"Vinted: mediana {deal['vinted_median_pln']:.0f} zl ({deal['vinted_offers']} ofert)")
    if deal.get("profit_pln"):
        lines.append(f"Zysk: {deal['profit_pln']:.0f} zl (x{deal['multiplier']})")
    if deal.get("sizes"):
        lines.append("Rozmiary: " + ", ".join(deal["sizes"][:8]))
    lines.append(deal["url"])
    if deal.get("note"):
        lines.append(deal["note"])
    return "\n".join(lines)


def send_text(text: str) -> tuple[bool, str]:
    """(True, "") albo (False, opis bledu). Opis nigdy nie zawiera tokenu."""
    if not enabled():
        return False, "brak TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID"
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    payload = json.dumps({"chat_id": chat_id, "text": text,
                          "disable_web_page_preview": False}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return (True, "") if resp.status == 200 else (False, f"HTTP {resp.status}")
    except urllib.error.HTTPError as e:
        try:
            desc = json.loads(e.read().decode("utf-8", "replace")).get("description", "")
        except Exception:
            desc = ""
        return False, f"HTTP {e.code} {desc}".strip()
    except Exception as e:  # siec, timeout - bez URL-a, bo URL zawiera token
        return False, type(e).__name__


def send(deal: dict) -> tuple[bool, str]:
    return send_text(format_deal(deal))
