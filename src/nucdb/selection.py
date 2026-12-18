"""Quellenwahl: welche Quellen der Benutzer abgeschaltet hat (Spezifikation 8a).

Die Einstellung gilt für alle Tools gemeinsam und liegt als ``source_selection.json`` im
Benutzer-Konfigurationsordner. Gespeichert sind die **abgeschalteten** Quellen; neue Quellen sind also
von selbst an. Die Datenbankdateien bleiben unverändert, gefiltert wird beim Laden in ``NucDB``.

Nur Standardbibliothek. Für Tools zugesagt sind ``NucDB(sources=…)``, ``db.disabled_sources`` und das
Dateiformat, nicht die Funktionen dieses Moduls.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import schema
from .fileformat import atomic_write_text, read_file, read_json
from .locate import MANIFEST, user_config_dir

FILENAME = "source_selection.json"
FORMAT = "nucdb/source_selection"

#: Grundlagen (Konstanten, Elementdaten, Sonderlinien) und eigene Einträge lassen sich nicht abschalten
ALWAYS_ON = frozenset({"CIAAW2021", "CODATA2018", "NucDB", "XDB2009", "user"})

#: Dateien, deren Datensätze nach ``source`` gefiltert werden. ``isomer_feeding`` gehört bewusst nicht dazu:
#: Ohne sie führte Cs-137 direkt zu Ba-137 statt über Ba-137m.
_BY_SOURCE = frozenset({"decay_modes", "prompt_gamma", "activation_gamma", "decay_placement", "levels", "level_gammas",
                        *schema.EMISSION_FILES.values()})


# ------------------------------------------------------------------------------------------
# Einstellung lesen und schreiben
# ------------------------------------------------------------------------------------------
def selection_path() -> Path:
    return user_config_dir() / FILENAME


def load_disabled(path: str | Path | None = None) -> frozenset[str]:
    """Abgeschaltete Quellen. Fehlt die Datei oder ist sie unbrauchbar, sind alle Quellen an."""
    p = selection_path() if path is None else Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    keys = raw.get("disabled") if isinstance(raw, dict) else None
    return frozenset(k for k in keys if isinstance(k, str)) - ALWAYS_ON if isinstance(keys, list) else frozenset()


def save_disabled(keys: Iterable[str], path: str | Path | None = None) -> Path:
    p = selection_path() if path is None else Path(path)
    atomic_write_text(p, json.dumps({"format": FORMAT, "disabled": sorted(set(keys) - ALWAYS_ON)},
                                    ensure_ascii=False, indent=1) + "\n")
    return p


def set_enabled(key: str, enabled: bool, path: str | Path | None = None) -> None:
    """Eine Quelle umschalten. Einträge zu Quellen, die in dieser Datenbank fehlen, bleiben erhalten."""
    if key in ALWAYS_ON:
        raise ValueError(f"{key} gehört zu den Grundlagen und lässt sich nicht abschalten")
    disabled = load_disabled(path)
    save_disabled(disabled - {key} if enabled else disabled | {key}, path)


# ------------------------------------------------------------------------------------------
# Filtern (benutzt von NucDB)
# ------------------------------------------------------------------------------------------
def best_source(sources: Iterable[str], priority: Sequence[str], preferred: str | None = None) -> str:
    """Bevorzugte Quelle, sonst die erste nach Rangfolge, sonst alphabetisch (Spezifikation 4.5)."""
    srcs = set(sources)
    if preferred in srcs:
        return preferred
    return min(srcs, key=lambda s: (priority.index(s) if s in priority else len(priority), s))


def filter_records(name: str, records: list[dict], disabled: frozenset[str], priority: Sequence[str]) -> list[dict]:
    """Datensätze einer zentralen Datei ohne die Angaben abgeschalteter Quellen. Das Original bleibt unverändert."""
    if not disabled:
        return records
    if name in _BY_SOURCE:
        return [r for r in records if r.get("source") not in disabled]
    if name == "nuclides":
        return [_filter_values(r, disabled, priority) for r in records]
    if name == "elements":
        return [_filter_element(r, disabled) for r in records]
    return records


def _filter_values(rec: dict, disabled: frozenset[str], priority: Sequence[str]) -> dict:
    """Nuklid ohne abgeschaltete Werte; fällt der bevorzugte weg, rückt der nächste nach."""
    out: dict[str, list[dict]] = {}
    for q, vals in (rec.get("values") or {}).items():
        vals = [v for v in ([vals] if isinstance(vals, dict) else vals or []) if isinstance(v, dict)]
        keep = [v for v in vals if v.get("source") not in disabled]
        if keep and len(keep) < len(vals) and not any(v.get("preferred") for v in keep):
            best = best_source((str(v.get("source", "")) for v in keep), priority)
            i = next(i for i, v in enumerate(keep) if str(v.get("source", "")) == best)
            keep[i] = dict(keep[i], preferred=True)
        if keep:
            out[q] = keep
    return dict(rec, values=out)


def _element_groups(rec: dict) -> dict[str, str]:
    """Wertgruppen eines Elements mit eigener Quelle, z. B. ``{"atomic_weight": "CIAAW2021"}``."""
    return {k[:-len("_source")]: str(v) for k, v in rec.items() if k.endswith("_source")}


def _filter_element(rec: dict, disabled: frozenset[str]) -> dict:
    off = tuple(f"{g}_" for g, src in _element_groups(rec).items() if src in disabled)
    return {k: v for k, v in rec.items() if not k.startswith(off)} if off else rec


# ------------------------------------------------------------------------------------------
# Folgen des Abschaltens
# ------------------------------------------------------------------------------------------
_MASSES = "Massen"
_Q_VALUES = "Q-Werte"
_HALF_LIVES = "Halbwertszeiten"
_MODES = "Zerfallsarten"
#: Größe bzw. Datei → Bezeichnung; mehrere Größen können zu einer Gruppe gehören
LABELS = {
    "half_life_s": _HALF_LIVES, "decay_modes": _MODES,
    "decay_gamma": "Gamma- und Röntgenlinien", "decay_alpha": "Alphalinien", "decay_beta": "Betazweige",
    "decay_electron": "Elektronenlinien", "prompt_gamma": "Prompt-Gammas", "activation_gamma": "Aktivierungslinien",
    "decay_placement": "Niveauzuordnung der Gammalinien",
    "levels": "Kernniveaus", "level_gammas": "Gammaübergänge zwischen Niveaus",
    "mass_u": _MASSES, "mass_excess_kev": _MASSES, "binding_energy_per_nucleon_kev": "Bindungsenergien",
    "q_alpha_kev": _Q_VALUES, "q_beta_minus_kev": _Q_VALUES, "q_ec_kev": _Q_VALUES,
    "abundance_percent": "Isotopenhäufigkeiten", "level_energy_kev": "Anregungsenergien",
    "spin_parity": "Spin und Parität", "sigma_capture_b": "Einfangquerschnitte",
    "g_factor_westcott": "Westcott-Faktoren", "resonance_integral_b": "Resonanzintegrale",
    "element:atomic_weight": "Atomgewichte", "element:sigma_capture": "Einfangquerschnitte der Elemente",
}


@dataclass(frozen=True)
class Effect:
    """Was eine Quelle zu einer Datenart beiträgt und was ohne sie passiert (Anzahl Nuklide bzw. Elemente)."""
    label: str
    total: int                      # hat Daten aus dieser Quelle
    lost: int                       # hätte ohne sie keine mehr
    replaced: tuple[tuple[str, int], ...]   # nähme sie aus einer anderen: (Quelle, Anzahl)
    unit: str = "Nuklide"

    @property
    def text(self) -> str:
        def count(n: int) -> str:
            return f"{n} {self.unit[:-1] if n == 1 else self.unit}"
        parts = [f"{count(n)} aus {src}" for src, n in self.replaced]
        if self.lost:
            parts.append(f"{count(self.lost)} ohne Angabe")
        return f"{self.label}: " + (", ".join(parts) or "keine Änderung, nur zum Vergleich gespeichert")


class SourceIndex:
    """Welche Quelle zu welchem Nuklid was liefert; unabhängig von der Einstellung aus den Dateien gelesen."""

    def __init__(self, location: str | Path):
        root = Path(location)
        self.priority: list[str] = list(read_json(root / MANIFEST).get("source_priority") or [])
        #: Größe/Datei → Nuklid (oder Element) → (bevorzugte Quelle, alle Quellen)
        self._data: dict[str, dict[str, tuple[str | None, set[str]]]] = {}
        nuclides = self._read(root, "nuclides")
        decay_source = {str(r.get("name")): r.get("decay_source") for r in nuclides}
        for r in nuclides:
            for q, vals in (r.get("values") or {}).items():
                vals = [v for v in ([vals] if isinstance(vals, dict) else vals or []) if isinstance(v, dict)]
                if vals:
                    pref = next((v for v in vals if v.get("preferred")), vals[0])
                    self._data.setdefault(q, {})[str(r.get("name"))] = (
                        pref.get("source"), {str(v.get("source", "")) for v in vals})
        for r in self._read(root, "elements"):
            for group, src in _element_groups(r).items():
                self._data.setdefault(f"element:{group}", {})[str(r.get("symbol"))] = (src, {src})
        for name in sorted(_BY_SOURCE):
            key = {"decay_modes": "parent", "prompt_gamma": "target", "activation_gamma": "target"}.get(name, "nuclide")
            found: dict[str, set[str]] = {}
            for r in self._read(root, name):
                found.setdefault(str(r.get(key)), set()).add(str(r.get("source", "")))
            self._data[name] = {n: (decay_source.get(n), srcs) for n, srcs in found.items()}
        #: Quellen der Isomer-Aufteilung; sie bleibt auch ohne diese Quellen aktiv
        self.feeding_sources = {str(r.get("source", "")) for r in self._read(root, "isomer_feeding")}

    @staticmethod
    def _read(root: Path, name: str) -> list[dict]:
        p = root / f"{name}.json"
        return read_file(p)[1] if p.is_file() else []

    def effects(self, key: str, disabled: Iterable[str] = ()) -> list[Effect]:
        """Beiträge der Quelle ``key``, wenn die Quellen ``disabled`` (ohne ``key``) schon aus sind."""
        others = set(disabled) - {key}
        groups: dict[str, dict[str, Any]] = {}
        for q in sorted(self._data, key=lambda q: (list(LABELS).index(q) if q in LABELS else len(LABELS), q)):
            g = groups.setdefault(LABELS.get(q, q), {"total": set(), "lost": set(), "replaced": {},
                                                     "unit": "Elemente" if q.startswith("element:") else "Nuklide"})
            for name, (preferred, sources) in self._data[q].items():
                if key not in sources:
                    continue
                g["total"].add(name)
                rest = sources - others - {key}
                if not rest:
                    g["lost"].add(name)
                elif best_source(rest | {key}, self.priority, preferred) == key:
                    g["replaced"].setdefault(name, best_source(rest, self.priority, preferred))
        return [Effect(label, len(g["total"]), len(g["lost"]),
                       tuple(Counter(src for n, src in g["replaced"].items() if n not in g["lost"]).most_common()),
                       g["unit"])
                for label, g in groups.items() if g["total"]]


def breaks_chains(effects: Iterable[Effect]) -> bool:
    """``True``, wenn ohne die Quelle Halbwertszeiten oder Zerfallsarten fehlen; dann vor dem Abschalten warnen."""
    return any(e.lost and e.label in (_HALF_LIVES, _MODES) for e in effects)
