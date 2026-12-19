"""Nachschlagen in externen Quellen: Adressen zu einem Nuklid (NuDat, ENSDF, DDEP, LiveChart, eigene).

Hier entstehen nur Adressen, abgerufen wird nichts; der Editor öffnet sie im Browser. Adressen sind Vorlagen mit
den Platzhaltern ``{A} {Z} {N} {symbol} {name}`` und lassen sich ändern, falls ein Anbieter umzieht. Nur
Standardbibliothek, nicht Teil der zugesagten Lese-API.
"""

from __future__ import annotations

import json
import os
import string
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlsplit

from . import names
from .fileformat import atomic_write_text
from .locate import user_config_dir

if TYPE_CHECKING:  # pragma: no cover
    from .db import NucDB

FILENAME = "lookup_targets.json"
FORMAT = "nucdb/lookup_targets"
PLACEHOLDERS = ("A", "Z", "N", "symbol", "name")


@dataclass(frozen=True)
class Target:
    """Ein Ziel. ``when``: ``"ddep"`` = nur Nuklide mit DDEP-Auswertung, ``"no_ddep"`` = nur ohne DDEP in der Datenbank."""
    key: str
    label: str
    template: str
    tip: str = ""
    when: str = ""


_NNDC = "https://www.nndc.bnl.gov"
#: Mitgelieferte Ziele, Adressen geprüft am 2026-12-17. NuDat und ENSDF führen Isomere beim Grundzustand
#: (``99mTc`` findet nichts), deshalb steht dort ``{A}{symbol}`` und nicht ``{name}``.
BUILTIN: tuple[Target, ...] = (
    Target("nudat_decay", "NuDat 3, Zerfallsstrahlung", _NNDC + "/nudat3/decaysearchdirect.jsp?nuc={A}{symbol}&unc=NDS",
           "Zerfallsdaten aus ENSDF (NNDC, Brookhaven); Isomere stehen beim Grundzustand"),
    Target("nudat_levels", "NuDat 3, Niveaus und Gammas", _NNDC + "/nudat3/getdataset.jsp?nucleus={A}{symbol}&unc=NDS",
           "Alle Niveaus mit ihren Gammaübergängen"),
    Target("ensdf_pdf", "ENSDF-Datenblatt (PDF)", _NNDC + "/ensnds/{A}/{symbol}/adopted.pdf",
           "Adopted Levels, Gammas: die Auswertung hinter den Nuclear Data Sheets, frei zugänglich"),
    Target("livechart", "LiveChart of Nuclides (IAEA)",
           "https://www-nds.iaea.org/relnsd/vcharthtml/VChartHTML.html#&showtype=0&lastnuc={A}{symbol}",
           "Interaktive Nuklidkarte der IAEA mit Niveaus, Zerfall und Spaltausbeuten"),
    Target("ddep_tables", "DDEP-Tabelle (PDF)", "https://www.lnhb.fr/nuclides/{name}_tables.pdf",
           "Empfohlene Zerfallsdaten des Decay Data Evaluation Project (LNHB)", "ddep"),
    Target("ddep_comments", "DDEP-Kommentar (PDF)", "https://www.lnhb.fr/nuclides/{name}_com.pdf",
           "Begründung der Auswertung (LNHB)", "ddep"),
    Target("ddep_list", "DDEP, Liste der Nuklide", "https://www.lnhb.fr/nuclear-data/nuclear-data-table/",
           "Übersicht beim LNHB; von dort Tabellen und Kommentare als PDF", "no_ddep"),
)
_BUILTIN = {t.key: t for t in BUILTIN}


def check_template(template: str) -> None:
    """Vorlage prüfen; ``ValueError`` mit verständlicher Meldung."""
    try:
        fields = [(f, spec, conv) for _t, f, spec, conv in string.Formatter().parse(template) if f is not None]
    except ValueError:
        raise ValueError("Geschweifte Klammern nur für Platzhalter verwenden, z. B. {A}") from None
    for f, spec, conv in fields:
        if f not in PLACEHOLDERS or spec or conv:
            raise ValueError(f"Unbekannter Platzhalter {{{f}}}; möglich sind "
                             + ", ".join(f"{{{p}}}" for p in PLACEHOLDERS))
    try:
        parts = urlsplit(template)
        host = parts.hostname
    except ValueError:
        parts, host = None, None
    if parts is None or parts.scheme.lower() not in ("http", "https") or not host:
        raise ValueError("Die Adresse muss mit https:// oder http:// beginnen")
    if "{" in parts.netloc or any(c.isspace() for c in template):
        raise ValueError("Platzhalter im Servernamen und Leerzeichen sind nicht erlaubt")


def url_for(template: str, nuclide: str) -> str:
    """Adresse zu einem Nuklid, z. B. ``url_for(".../{A}{symbol}", "60Co")``. Eingesetztes wird maskiert."""
    check_template(template)
    n = names.parse(nuclide)
    values = {"A": n.a, "Z": n.z, "N": n.n, "symbol": n.symbol, "name": n.name}
    return template.format(**{k: quote(str(v), safe="") for k, v in values.items()})


class LookupStore:
    """Ziele mit Reihenfolge, Ausblendungen und Änderungen des Benutzers (``lookup_targets.json``).

    Gespeichert werden nur eigene und geänderte Ziele; unveränderte folgen also neuen Programmversionen.
    """

    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path is not None else user_config_dir() / FILENAME
        self.error: str | None = None           # Datei war nicht lesbar (wird beim Speichern gesichert)
        self.targets: list[Target] = list(BUILTIN)
        self.hidden: set[str] = set()
        self.last: str = BUILTIN[0].key
        self.load()

    def load(self) -> None:
        self.targets, self.hidden, self.last, self.error = list(BUILTIN), set(), BUILTIN[0].key, None
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("kein JSON-Objekt")
        except (OSError, ValueError) as e:
            self.error = f"{self.path}: nicht lesbar ({e})"
            return
        found = dict(_BUILTIN)
        for t in _list(raw.get("targets")):
            if isinstance(t, dict) and t.get("key") and t.get("label") and t.get("template"):
                try:
                    check_template(str(t["template"]))
                except ValueError:
                    continue
                key = str(t["key"])
                found[key] = replace(found.get(key, Target(key, "", "")), label=str(t["label"]),
                                     template=str(t["template"]))
        order = {str(k): i for i, k in enumerate(_list(raw.get("order")))}
        self.targets = sorted(found.values(), key=lambda t: order.get(t.key, len(order)))      # Neues ans Ende
        self.hidden = {str(k) for k in _list(raw.get("hidden"))} & set(found)
        if isinstance(raw.get("last"), str) and raw["last"] in found:
            self.last = raw["last"]

    def save(self) -> None:
        if self.error and self.path.is_file():           # unlesbare Datei nicht stillschweigend überschreiben
            os.replace(self.path, self.path.with_suffix(".defekt.json"))
            self.error = None
        data: dict[str, Any] = {
            "format": FORMAT, "version": 1, "last": self.last, "hidden": sorted(self.hidden),
            "order": [t.key for t in self.targets],
            "targets": [{"key": t.key, "label": t.label, "template": t.template} for t in self.targets
                        if t != _BUILTIN.get(t.key)]}
        atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")

    def get(self, key: str) -> Target | None:
        return next((t for t in self.targets if t.key == key), None)

    def available(self, db: "NucDB", nuclide: str | None) -> list[Target]:
        """Sichtbare Ziele, die für dieses Nuklid (``None`` = ohne Auswahl) sinnvoll sind."""
        has_ddep = "DDEP" in db.sources()
        ref = str(db.nuclide(nuclide).fields.get("ddep_reference") or "") \
            if nuclide is not None and db.has_nuclide(nuclide) else ""
        # „… (keine eigene Datei)“: Linien stammen aus der Datei eines anderen Nuklids, die PDF fehlt
        evaluated = bool(ref) and "keine eigene Datei" not in ref
        show = {"": True, "ddep": evaluated, "no_ddep": not has_ddep}
        return [t for t in self.targets if t.key not in self.hidden and show.get(t.when, True)]

    def default(self, db: "NucDB", nuclide: str | None) -> Target | None:
        """Ziel des Knopfs: das zuletzt benutzte, sonst das erste verfügbare."""
        avail = self.available(db, nuclide)
        return next((t for t in avail if t.key == self.last), avail[0] if avail else None)


def _list(x: Any) -> list:
    return x if isinstance(x, list) else []


def new_key(existing: set[str]) -> str:
    i = 1
    while f"own_{i}" in existing:
        i += 1
    return f"own_{i}"


def is_builtin(key: str) -> bool:
    return key in _BUILTIN


def builtin(key: str) -> Target | None:
    return _BUILTIN.get(key)
