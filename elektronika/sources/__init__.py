"""Źródła ofert. Każde ma `name`, `fetch(model) -> [oferta]` i rzuca `Blocked`/`SourceError` z elektronika.http."""
from .allegro_lokalnie import AllegroLokalnie
from .olx import Olx
from .vinted_src import VintedSource

REGISTRY = {"vinted": VintedSource, "olx": Olx, "allegro_lokalnie": AllegroLokalnie}
