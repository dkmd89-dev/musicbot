# services/bpm/reference_provider.py
# -*- coding: utf-8 -*-
"""
Quellen fuer externe BPM-Referenzen.

Aktiv ist nur der manuelle CSV-Import: er liefert die Eintraege, die der
Benutzer selbst bereitgestellt hat (Referenzspeicher). Eine Beatport-API-Anbindung
ist NICHT vorhanden: die offizielle API setzt eine Genehmigung voraus, die fuer
dieses Projekt nicht vorliegt. Der Provider ist deshalb ein deaktivierter
Platzhalter ohne jeden Netzwerkzugriff; er kennt weder Client-IDs noch
Zugangsdaten und laesst sich nicht per Konfiguration einschalten.

Eine spaeter genehmigte Anbindung implementiert `ReferenceProvider`, schreibt ihre
Ergebnisse in denselben Referenzspeicher (mit eigenem `source`) und ersetzt nur
diesen Platzhalter. Matching, Vergleich, Analyse und Executor bleiben unveraendert.
"""

from __future__ import annotations

from typing import Optional, Protocol

from services.bpm import reference_store as rstore

KIND_MANUAL = "manual_csv"
KIND_OFFICIAL_API = "official_api"


class ProviderUnavailableError(Exception):
    """Der Provider darf bzw. kann derzeit nicht verwendet werden."""


class ReferenceProvider(Protocol):
    name: str
    label: str
    kind: str

    def available(self) -> bool: ...
    def unavailable_reason(self) -> Optional[str]: ...
    def entries(self) -> dict: ...


class ManualCsvProvider:
    name = "manual_csv"
    label = "CSV-Import (manuell)"
    kind = KIND_MANUAL

    def __init__(self, store: Optional[dict] = None):
        self._store = store

    def available(self) -> bool:
        return True

    def unavailable_reason(self) -> Optional[str]:
        return None

    def entries(self) -> dict:
        return (self._store if self._store is not None else rstore.load_store())["entries"]


class BeatportApiProvider:
    """Deaktivierter Platzhalter: keine Anfragen, keine Zugangsdaten."""

    name = "beatport_api"
    label = "Beatport API (offiziell)"
    kind = KIND_OFFICIAL_API
    REASON = (
        "Nicht freigeschaltet: Die offizielle Beatport-API erfordert eine vorherige Genehmigung, "
        "private Hobbyprojekte werden derzeit nicht zugelassen. Es gibt keine automatische Suche, "
        "kein Scraping und keine inoffizielle Anbindung."
    )

    def available(self) -> bool:
        return False

    def unavailable_reason(self) -> Optional[str]:
        return self.REASON

    def entries(self) -> dict:
        raise ProviderUnavailableError(self.REASON)


def all_providers() -> list:
    return [ManualCsvProvider(), BeatportApiProvider()]


def provider_status() -> list:
    return [
        {"name": p.name, "label": p.label, "kind": p.kind, "available": p.available(),
         "reason": p.unavailable_reason()}
        for p in all_providers()
    ]


def active_entries(store: Optional[dict] = None) -> dict:
    """Eintraege aller verfuegbaren Provider (derzeit nur der manuelle Import)."""
    merged: dict = {}
    for provider in all_providers():
        if not provider.available():
            continue
        if isinstance(provider, ManualCsvProvider) and store is not None:
            provider = ManualCsvProvider(store)
        merged.update(provider.entries())
    return merged
