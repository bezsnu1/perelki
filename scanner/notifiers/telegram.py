"""Telegram - NA SAM KONIEC. Domyslnie WYLACZONY.

Zeby wlaczyc: ustaw zmienne srodowiskowe TELEGRAM_BOT_TOKEN i TELEGRAM_CHAT_ID.
Bez nich notifier nic nie wysyla i skaner dziala normalnie (dry-run / strona).
Format alertu: tylko fakty - cena, stara cena, znizka, koszt calkowity,
mediana Vinted (jak jest), zysk, rozmiary, link. Bez ozdobnikow.
"""
from __future__ import annotations

import json
import os
import urllib.request


def enabled() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def format_deal(deal: dict) -> str:
    lines = [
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


def send(deal: dict) -> bool:
    if not enabled():
        return False
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    payload = json.dumps({"chat_id": chat_id, "text": format_deal(deal)}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception:
        return False
