"""Lese-API der NucDB (Spezifikation Abschnitt 9).

>>> from nucdb import NucDB
>>> db = NucDB()                       # Fundort nach Spezifikation 2
>>> db.nuclide("60Co").half_life("a")
>>> db.find_gammas(609.3, tol_kev=1.5)

Dateien werden erst beim ersten Zugriff gelesen. Prompt-Gammas werden nur geladen, wenn
ausdrücklich nach ihnen gefragt wird.
"""

from __future__ import annotations

import bisect
import os
import threading
import warnings
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable

from . import elements as _elements
from . import lineindex, names, schema, selection
from .fileformat import FormatError, read_file, read_json
from .locate import MANIFEST, default_overlay_dir, find_database
from .models import (ActivationGamma, Chain, DecayMode, Element, Emission, Level, LevelGamma, LineMatch, Nuclide,
                     Placement, PromptGamma, Source, SpecialLine, Value)
from .physics import ELECTRON_MASS_KEV, PAIR_THRESHOLD_KEV


class IncompatibleSchemaError(RuntimeError):
    """Die Datenbank hat eine andere MAJOR-Version als diese Bibliothek."""


class UnknownNuclideError(KeyError):
    """Nuklid ist nicht in der Datenbank."""

    def __str__(self) -> str:  # KeyError setzt sonst Anführungszeichen
        return str(self.args[0]) if self.args else "Unbekanntes Nuklid"


_EMISSION_CORE = ("nuclide", "energy_kev", "energy_kev_unc", "intensity", "intensity_unc", "source")
_NUCLIDE_CORE = ("name", "z", "a", "isomer", "stable", "decay_source", "values")


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


_CANON: dict[str, str] = {}


def _canon(name: Any) -> str:
    """Nuklidname normalisieren; Unlesbares bleibt unverändert (der Validator meldet es). Gemerkt je Text:
    beim Laden großer Dateien kommt derselbe Name hunderttausendfach vor."""
    if isinstance(name, str):
        c = _CANON.get(name)
        if c is None:
            try:
                c = names.normalize(name)
            except names.NuclideNameError:
                c = name
            if len(_CANON) < 200_000:
                _CANON[name] = c
        return c
    try:
        return names.normalize(str(name))
    except names.NuclideNameError:
        return str(name)


class NucDB:
    """Zugriff auf eine NucDB-Datenbank samt Ergänzungsdatenbank (Overlay).

    :param path: Datenbankordner. ``None`` = automatisch suchen (Spezifikation 2).
    :param overlay: ``True`` = gemeinsame Ergänzungsdatenbank im Benutzerordner verwenden,
        ``False`` = keine, oder ein eigener Pfad.
    :param sources: ``"selected"`` = vom Benutzer abgeschaltete Quellen weglassen (Spezifikation 8a),
        ``"all"`` = alle Quellen, unabhängig von der Einstellung (Pflege, Prüfung).
    """

    def __init__(self, path: str | os.PathLike | None = None, *, overlay: bool | str | os.PathLike = True,
                 sources: str = "selected"):
        if sources not in ("selected", "all"):
            raise ValueError(f"sources={sources!r}: erlaubt sind 'selected' und 'all'")
        self._all_sources = sources == "all"
        self.location: Path = find_database(path)
        self.manifest: dict = read_json(self.location / MANIFEST)
        self.schema_version: str = str(self.manifest.get("schema_version", "0.0.0"))
        if not schema.is_compatible(self.schema_version):
            raise IncompatibleSchemaError(
                f"Datenbank {self.location} hat Schema {self.schema_version}, diese Bibliothek "
                f"unterstützt {schema.SCHEMA_VERSION} (gleiche Hauptversion nötig). "
                "Bitte NucDB bzw. die Datenbank aktualisieren.")
        self.data_version: str | None = self.manifest.get("data_version")
        #: Lokale Datenbank des Nutzers (selbst geladene Quellen, Spezifikation 4.12): Grundlage, Quellen, ``stale``;
        #: sonst ``None``
        self.local_info: dict | None = None
        if isinstance(self.manifest.get("local"), dict):
            from . import local_sources
            self.local_info = local_sources.info(self.location, self.manifest)
            if self.local_info and self.local_info["stale"]:
                warnings.warn(f"Die lokale Datenbank {self.location} beruht auf einer älteren Grunddatenbank "
                              f"({self.local_info.get('base_data_version')}, jetzt "
                              f"{self.local_info.get('current_base_data_version') or '—'}); neu bauen mit "
                              "„nucdb local rebuild“ oder im Editor unter Datei → Quellen selbst laden …",
                              RuntimeWarning, stacklevel=2)

        if overlay is True:
            self.overlay_location: Path | None = default_overlay_dir()
        elif overlay in (False, None):
            self.overlay_location = None
        else:
            self.overlay_location = Path(overlay).expanduser()
        if self.overlay_location is not None:
            om = self.overlay_location / MANIFEST
            if om.is_file():
                try:
                    head = read_json(om)
                    if not isinstance(head, dict):
                        raise FormatError(f"{om}: kein JSON-Objekt")
                except FormatError:
                    warnings.warn(f"Ergänzungsdatenbank {self.overlay_location}: manifest.json ist beschädigt; "
                                  "sie wird ignoriert", RuntimeWarning, stacklevel=2)
                    head = None
                    self.overlay_location = None
                ov = str((head or {}).get("schema_version", schema.SCHEMA_VERSION))
                if head is not None and not schema.is_compatible(ov):
                    warnings.warn(f"Ergänzungsdatenbank {self.overlay_location} hat inkompatibles "
                                  f"Schema {ov} und wird ignoriert", RuntimeWarning, stacklevel=2)
                    self.overlay_location = None
        self._cache: dict[Any, Any] = {}
        self._index_lock = threading.RLock()
        self._overlay_sig = self._overlay_signature()
        self._selection = self._load_selection()

        from .overlay import UserDB  # zyklischen Import vermeiden
        self.user: UserDB | None = UserDB(self, self.overlay_location) if self.overlay_location else None

    def __repr__(self) -> str:
        return f"NucDB({str(self.location)!r}, data_version={self.data_version!r})"

    # ------------------------------------------------------------------------------------
    # Rohdaten
    # ------------------------------------------------------------------------------------
    def reload(self) -> None:
        """Alle zwischengespeicherten Daten verwerfen (z. B. nach Änderungen am Overlay oder an der Quellenwahl)."""
        self._cache.clear()
        self._overlay_sig = self._overlay_signature()
        self._selection = self._load_selection()

    def _load_selection(self) -> frozenset[str]:
        return frozenset() if self._all_sources else selection.load_disabled()

    def _effective(self, keys: frozenset[str]) -> tuple[str, ...]:
        """Nur Quellen, die es in dieser Datenbank gibt; die Einstellung gilt auch für andere Datenbanken."""
        return tuple(k for k, s in self.sources().items() if k in keys and not s.user)

    @property
    def disabled_sources(self) -> tuple[str, ...]:
        """Vom Benutzer abgeschaltete Quellen dieser Datenbank (leer: alle an). Im Bericht nennen."""
        if "disabled" not in self._cache:
            self._cache["disabled"] = self._effective(self._selection)
        return self._cache["disabled"]

    def sources_changed(self) -> bool:
        """``True``, wenn die Quellenwahl seit dem Laden geändert wurde (z. B. im Editor)."""
        return self._effective(self._load_selection()) != self.disabled_sources

    def _overlay_signature(self) -> tuple:
        base = self.overlay_location
        if base is None or not base.is_dir():
            return ()
        return tuple(sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in base.glob("*.json")))

    def overlay_changed(self) -> bool:
        """``True``, wenn ein anderes Programm die Ergänzungsdatenbank seit dem Laden geändert hat."""
        return self._overlay_signature() != getattr(self, "_overlay_sig", ())

    def reload_if_changed(self) -> bool:
        """Neu laden, falls Ergänzungsdatenbank oder Quellenwahl von außen geändert wurden. Liefert, ob neu geladen wurde.

        Gedacht für langlebige Programme (GUIs): z. B. beim Fokuswechsel aufrufen, damit ein in
        ActivityPartitioner angelegtes Nuklid auch in plotSPE erscheint.
        """
        if self.overlay_changed() or self.sources_changed():
            self.reload()
            return True
        return False

    def _raw(self, name: str) -> list[tuple[dict, bool]]:
        """Datensätze einer Datei: zentrale (ohne abgeschaltete Quellen), dann Overlay. Liefert (Datensatz, aus_overlay)."""
        key = ("raw", name)
        if key not in self._cache:
            out: list[tuple[dict, bool]] = []
            if self.location is not None:
                p = self.location / f"{name}.json"
                if p.is_file():
                    _head, recs = read_file(p)
                    out.extend((r, False) for r in self._selected(name, recs))
            out.extend((r, True) for r in self._overlay_raw(name))
            self._cache[key] = out
        return self._cache[key]

    def _selected(self, name: str, recs: list[dict]) -> list[dict]:
        """Zentrale Datensätze ohne abgeschaltete Quellen (``sources`` legt fest, was abschaltbar ist)."""
        if name == "sources":
            return recs
        return selection.filter_records(name, recs, frozenset(self.disabled_sources), self._source_priority())

    def _overlay_raw(self, name: str) -> list[dict]:
        """Datensätze einer Datei der Ergänzungsdatenbank (beschädigt: Warnung, leer)."""
        key = ("overlay_raw", name)
        if key not in self._cache:
            recs: list[dict] = []
            p = self.overlay_location / f"{name}.json" if self.overlay_location is not None else None
            if p is not None and p.is_file():
                try:
                    _head, recs = read_file(p)
                except FormatError:
                    warnings.warn(f"Ergänzungsdatei {p} ist beschädigt und wird ignoriert", RuntimeWarning, stacklevel=4)
                    recs = []
            self._cache[key] = recs
        return self._cache[key]

    # --- große, optionale Dateien stückweise (Zeilenindex, siehe nucdb.lineindex) ---------------
    #: Datei → Schlüsselfeld des Zeilenindex
    _INDEXED = {"levels": "nuclide", "level_gammas": "nuclide", "decay_placement": "nuclide", "prompt_gamma": "target"}

    def _index(self, name: str) -> lineindex.LineIndex | None:
        """Zeilenindex einer großen zentralen Datei, Schlüssel kanonisch; ``None``: Datei fehlt oder hat nicht
        die Zeilenform. Darf aus einem Hintergrund-Thread aufgerufen werden (:meth:`_prefetch_levels`)."""
        ck = ("index", name)
        with self._index_lock:
            idx = self._cache.get(ck)
            if ck not in self._cache or (idx is not None and not idx.fresh()):
                from .locate import user_cache_dir
                p = self.location / f"{name}.json" if self.location is not None else None
                idx = lineindex.open_index(p, self._INDEXED[name], user_cache_dir() / "index") \
                    if p is not None and p.is_file() else None
                if idx is not None:
                    merged: dict[Any, list[list[int]]] = {}
                    for k, ranges in idx.groups.items():
                        merged.setdefault(_canon(k), []).extend(ranges)
                    idx.groups = merged
                self._cache[ck] = idx
            return idx

    def _overview(self, name: str, what: str, compute) -> Any:
        """Übersicht über eine ganze zentrale Datei (alle Quellen), einmal berechnet und beim Index gespeichert."""
        with self._index_lock:
            idx = self._index(name)
            if idx is not None and what in idx.extra:
                return idx.extra[what]
            _head, recs = read_file(self.location / f"{name}.json")
            value = compute(recs)
            if idx is not None:
                idx.remember(what, value)
            return value

    def _raw_for(self, name: str, value: str) -> list[tuple[dict, bool]]:
        """Wie :meth:`_raw`, aber nur die Datensätze eines Nuklids (Schlüsselfeld aus :attr:`_INDEXED`, kanonisch).
        Ist die Datei noch nicht ganz geladen, liest der Zeilenindex nur diese Datensätze."""
        key = self._INDEXED[name]
        if ("raw", name) not in self._cache:
            idx = self._index(name)
            recs = idx.records(value) if idx is not None else None
            if recs is not None and all(_canon(r.get(key)) == value for r in recs):
                return [(r, False) for r in self._selected(name, recs)] + \
                    [(r, True) for r in self._overlay_raw(name) if _canon(r.get(key)) == value]
        return [(r, u) for r, u in self._raw(name) if _canon(r.get(key)) == value]

    def _has_records(self, name: str) -> bool:
        """Gibt es Daten in einer optionalen Datei (nach der Quellenwahl)? Lädt sie nicht ohne Not."""
        if ("raw", name) in self._cache:
            return bool(self._cache[("raw", name)])
        central = self.location is not None and (self.location / f"{name}.json").is_file()
        if not central and not (self.overlay_location and (self.overlay_location / f"{name}.json").is_file()):
            return False
        if not self.disabled_sources or self._overlay_raw(name):
            return True
        if not central:
            return False
        sources = self._overview(name, "sources", lambda recs: sorted({str(r.get("source", "")) for r in recs}))
        return any(s not in self.disabled_sources for s in sources)

    def _prefetch_levels(self) -> None:
        """Zeilenindizes und Übersichten für Niveauschemata vorab bauen (der Editor tut das im Hintergrund)."""
        for name in self._INDEXED:
            if self.location is not None and (self.location / f"{name}.json").is_file():
                self._index(name)
        if self.location is not None and (self.location / "decay_placement.json").is_file():
            self._placement_daughters()
        if self.location is not None and (self.location / "prompt_gamma.json").is_file():
            self._capture_products()

    def _source_priority(self) -> list[str]:
        prio = self.manifest.get("source_priority")
        return list(prio) if isinstance(prio, list) else []

    def _select_sources(self, items: list, decay_source: str | None) -> list:
        """Datensätze eines Nuklids auf die bevorzugte Quelle beschränken (Spezifikation 4.5).

        Overlay-Einträge sind immer dabei. Fehlt die bevorzugte Quelle für diese Datenart, wird die
        erste vorhandene Quelle nach ``manifest.source_priority`` (sonst alphabetisch) genommen.
        """
        user = [i for i in items if i.user]
        central = [i for i in items if not i.user]
        if not central:
            return user
        chosen = selection.best_source((i.source for i in central), self._source_priority(), decay_source)
        return [i for i in central if i.source == chosen] + user

    # ------------------------------------------------------------------------------------
    # Quellen, Größen, Elemente
    # ------------------------------------------------------------------------------------
    def sources(self) -> dict[str, Source]:
        if "sources" not in self._cache:
            out: dict[str, Source] = {}
            for rec, user in self._raw("sources"):
                key = str(rec.get("key", ""))
                if not key or (key in out and user):  # Overlay darf zentrale Quellen nicht umdefinieren
                    continue
                out[key] = Source(key=key, fields=dict(rec), user=user)
            self._cache["sources"] = out
        return self._cache["sources"]

    def source(self, key: str) -> Source:
        try:
            return self.sources()[key]
        except KeyError:
            raise KeyError(f"Unbekannte Quelle: {key!r}") from None

    def quantities(self) -> dict[str, dict]:
        """Registry der skalaren Größen: Name → Datensatz (unit, dtype, description)."""
        if "quantities" not in self._cache:
            out: dict[str, dict] = {}
            for rec, user in self._raw("quantities"):
                q = rec.get("quantity")
                if q and not (q in out and user):
                    out[q] = dict(rec)
            self._cache["quantities"] = out
        return self._cache["quantities"]

    def elements(self) -> dict[int, Element]:
        if "elements" not in self._cache:
            recs = {int(r["z"]): r for r, _u in self._raw("elements") if isinstance(r.get("z"), (int, float))}
            out = {}
            for z, sym, en, de in _elements.all_elements():
                rec = recs.get(z, {})
                extra = {k: v for k, v in rec.items() if k not in ("z", "symbol", "name_en", "name_de")}
                out[z] = Element(z, sym, rec.get("name_en", en), rec.get("name_de", de), extra)
            self._cache["elements"] = out
        return self._cache["elements"]

    def element(self, key: int | str) -> Element:
        z = key if isinstance(key, int) else _elements.z_of(str(key))
        try:
            return self.elements()[z]
        except KeyError:
            raise KeyError(f"Unbekanntes Element: {key!r}") from None

    # ------------------------------------------------------------------------------------
    # Nuklide
    # ------------------------------------------------------------------------------------
    def _nuclide_map(self) -> dict[str, Nuclide]:
        if "nuclides" in self._cache:
            return self._cache["nuclides"]
        acc: dict[str, dict] = {}
        for rec, user in self._raw("nuclides"):
            name = _canon(rec.get("name", ""))
            entry = acc.get(name)
            if entry is None:
                try:
                    nid = names.parse(name)
                    z, a, iso = nid
                except names.NuclideNameError:
                    z, a, iso = int(rec.get("z", -1)), int(rec.get("a", -1)), int(rec.get("isomer", 0))
                entry = acc[name] = {"z": z, "a": a, "isomer": iso, "stable": bool(rec.get("stable", False)),
                                     "decay_source": rec.get("decay_source"), "fields": {},
                                     "values": defaultdict(list), "user": user}
            else:
                # Overlay ergänzt bzw. übersteuert ausdrücklich angegebene Felder
                if "stable" in rec:
                    entry["stable"] = bool(rec["stable"])
                if "decay_source" in rec:
                    entry["decay_source"] = rec["decay_source"]
            entry["fields"].update({k: v for k, v in rec.items() if k not in _NUCLIDE_CORE})
            values = rec.get("values") or {}
            if not isinstance(values, dict):
                warnings.warn(f"{name}: unlesbare Werte ({type(values).__name__}) werden übersprungen",
                              RuntimeWarning, stacklevel=3)
                values = {}
            for q, vals in values.items():
                if isinstance(vals, dict):
                    vals = [vals]
                if not isinstance(vals, list):
                    continue
                for v in vals:
                    if not isinstance(v, dict):
                        continue
                    entry["values"][q].append(Value(
                        value=v.get("value"), source=str(v.get("source", "")), unc=_f(v.get("unc")),
                        preferred=bool(v.get("preferred", False)), text=v.get("text"), flag=v.get("flag"),
                        user=user))
        disabled = set(self.disabled_sources)
        if disabled and any(e["decay_source"] in disabled for e in acc.values()):
            present = self._emission_sources()
            for name, e in acc.items():
                if e["decay_source"] in disabled:
                    srcs = present.get(name)
                    e["decay_source"] = selection.best_source(srcs, self._source_priority()) if srcs else None
        out: dict[str, Nuclide] = {}
        for name, e in acc.items():
            vbq: dict[str, tuple[Value, ...]] = {}
            for q, vals in e["values"].items():
                pref_idx = next((i for i, v in enumerate(vals) if v.user and v.preferred), None)
                if pref_idx is None:
                    pref_idx = next((i for i, v in enumerate(vals) if v.preferred), 0)
                ordered = [vals[pref_idx]] + [v for i, v in enumerate(vals) if i != pref_idx]
                vbq[q] = tuple(Value(v.value, v.source, v.unc, i == 0, v.text, v.flag, v.user)
                               for i, v in enumerate(ordered))
            out[name] = Nuclide(name=name, z=e["z"], a=e["a"], isomer=e["isomer"], stable=e["stable"],
                                decay_source=e["decay_source"], values_by_quantity=vbq,
                                fields=e["fields"], user=e["user"])
        self._cache["nuclides"] = out
        return out

    def _emission_sources(self) -> dict[str, set[str]]:
        """Zentrale Quellen der Strahlungsdaten je Nuklid (Ersatz für eine abgeschaltete ``decay_source``)."""
        out: dict[str, set[str]] = defaultdict(set)
        for fname in schema.EMISSION_FILES.values():
            for rec, user in self._raw(fname):
                if not user:
                    out[_canon(rec.get("nuclide"))].add(str(rec.get("source", "")))
        return out

    def nuclide(self, name: str) -> Nuclide:
        """Nuklid nach Namen (beliebige gängige Schreibweise, z. B. ``"60Co"``)."""
        canon = names.normalize(name)
        try:
            return self._nuclide_map()[canon]
        except KeyError:
            raise UnknownNuclideError(f"Nuklid nicht in der Datenbank: {canon}") from None

    def has_nuclide(self, name: str) -> bool:
        try:
            return names.normalize(name) in self._nuclide_map()
        except names.NuclideNameError:
            return False

    def nuclides(self, *, z: int | None = None, a: int | None = None, stable: bool | None = None,
                 user: bool | None = None) -> list[Nuclide]:
        """Alle Nuklide (sortiert nach Z, A, Isomer), optional gefiltert."""
        res = [n for n in self._nuclide_map().values()
               if (z is None or n.z == z) and (a is None or n.a == a)
               and (stable is None or n.stable == stable) and (user is None or n.user == user)]
        res.sort(key=lambda n: (n.z, n.a, n.isomer))
        return res

    def _decay_source_of(self, name: str) -> str | None:
        n = self._nuclide_map().get(name)
        return n.decay_source if n else None

    # ------------------------------------------------------------------------------------
    # Zerfallsarten und Ketten
    # ------------------------------------------------------------------------------------
    def _modes_by_parent(self) -> dict[str, list[DecayMode]]:
        if "modes" not in self._cache:
            by: dict[str, list[DecayMode]] = defaultdict(list)
            for rec, user in self._raw("decay_modes"):
                parent = _canon(rec.get("parent"))
                daughter = rec.get("daughter")
                extra = {k: v for k, v in rec.items() if k not in
                         ("parent", "mode", "daughter", "branching", "branching_unc", "q_value_kev", "source")}
                by[parent].append(DecayMode(
                    parent=parent, mode=rec.get("mode"), daughter=None if daughter is None else _canon(daughter),
                    branching=_f(rec.get("branching")), source=str(rec.get("source", "")),
                    branching_unc=_f(rec.get("branching_unc")), q_value_kev=_f(rec.get("q_value_kev")),
                    fields=extra, user=user))
            self._cache["modes"] = dict(by)
        return self._cache["modes"]

    def decay_modes(self, name: str, *, all_sources: bool = False) -> list[DecayMode]:
        """Zerfallsarten eines Nuklids (aus seiner bevorzugten Quelle).

        Hat das Nuklid eigene Zerfallswege im Overlay (``DecayMode.user``), ersetzen sie **alle**
        zentralen Zweige dieses Nuklids (Spezifikation 8.3). ``all_sources=True`` liefert alles.
        Nennt die bevorzugte Quelle nur Hauptzweige (DDEP: keine Spontanspaltung), kommen die fehlenden aus
        den übrigen Quellen dazu (Spezifikation 4.6, seit 1.8); ``DecayMode.source`` nennt ihre Herkunft.

        Jede Zerfallsart trägt ``effective_branching``: den Anteil, der wirklich zu ihrer Tochter
        führt (Hauptzweig minus Teilzweige mit anderer Tochter, Spezifikation 4.6).
        """
        canon = names.normalize(name)
        items = self._modes_by_parent().get(canon, [])
        if all_sources:
            sel = list(items)
        elif any(m.user for m in items):
            sel = [m for m in items if m.user]
        else:
            chosen = self._select_sources(items, self._decay_source_of(canon))
            sel = chosen
            if len(chosen) < len(items) and all(self._partial_modes(m.source) for m in chosen):
                sel = _supplement_modes(chosen, items, self._source_priority())
            if sel is not chosen:
                return self._apply_isomer_feeding(canon, _with_effective_branching(sel, merged=True))
        return self._apply_isomer_feeding(canon, _with_effective_branching(sel))

    def _partial_modes(self, source: str) -> bool:
        """Nennt die Quelle nur die messbaren Hauptzweige (``decay_modes_partial`` in ``sources.json``)?"""
        s = self.sources().get(source)
        return bool(s and s.fields.get("decay_modes_partial"))

    def isomer_feedings(self, name: str) -> list[dict]:
        """Bevölkerung von Tochter-Isomeren je Mutter (Datei ``isomer_feeding.json``)."""
        if "feeding" not in self._cache:
            by: dict[str, list[dict]] = defaultdict(list)
            for rec, _u in self._raw("isomer_feeding"):
                by[_canon(rec.get("parent"))].append(dict(rec, isomer=_canon(rec.get("isomer"))))
            self._cache["feeding"] = dict(by)
        return list(self._cache["feeding"].get(names.normalize(name), []))

    def _apply_isomer_feeding(self, parent: str, modes: list[DecayMode]) -> list[DecayMode]:
        """Zweige zum Grundzustand der Tochter auf Isomer und Grundzustand aufteilen.

        NUBASE und DDEP nennen als Tochter nur den Grundzustand (Mo-99 → Tc-99). Ist bekannt, welcher
        Anteil der Zerfälle im Isomer landet (Mo-99 → Tc-99m 87,8 %), wird ein zusätzlicher Zweig zum
        Isomer erzeugt und der Zweig zum Grundzustand entsprechend verkleinert.
        """
        from dataclasses import replace
        feeds = self.isomer_feedings(parent)
        if not feeds or any(m.user for m in modes):
            return modes
        out = list(modes)
        for fd in feeds:
            iso = fd["isomer"]
            try:
                gs = names.canonical_name(*names.parse(iso)[:2], 0)
            except names.NuclideNameError:
                continue
            if any(m.daughter == iso for m in out):
                continue                                  # Quelle nennt das Isomer schon selbst
            idx = next((i for i, m in enumerate(out) if m.daughter == gs and not m.informational
                        and m.effective_branching is not None), None)
            if idx is None:
                continue
            main = out[idx]
            frac = min(float(fd["fraction"]), main.effective_branching)
            out[idx] = replace(main, effective_branching=round(max(main.effective_branching - frac, 0.0), 12))
            out.append(DecayMode(parent=parent, mode=main.mode, daughter=iso, branching=None,
                                 source=str(fd.get("source", "")), effective_branching=round(frac, 12),
                                 normalized=main.normalized, branching_sum=main.branching_sum,
                                 fields={"isomer_feeding": True, "method": fd.get("method")}))
        return out

    def chain(self, name: str, *, min_branching: float | None = None, include_unknown: bool = True,
              stable_above_s: float | None = None, max_nuclides: int = 1000) -> Chain:
        """Zerfallskette ab ``name`` bis zu den stabilen Endprodukten.

        ``Chain.nuclides`` ist so sortiert, dass jede Mutter vor ihren Töchtern steht.
        Töchter, die nicht in der Datenbank stehen, landen in ``Chain.unknown`` (Datenfehler, sie
        gelten nicht als stabil). Instabile Nuklide ohne Zerfallsdaten landen in ``Chain.open_ends``.

        :param min_branching: Zweige mit kleinerem effektivem Anteil weglassen, z. B. ``1e-4`` für
            eine übersichtliche Kette ohne extrem seltene Zweige (Clusterzerfälle, 2β …).
        :param include_unknown: Zweige mit unbekanntem Anteil (``?``) mitnehmen.
        :param stable_above_s: Nuklide mit T½ ≥ diesem Wert (in s) als Endprodukt behandeln
            („praktisch stabil“, z. B. Bi-209 mit 2·10¹⁹ a). Empfohlen: :data:`nucdb.PRACTICALLY_STABLE_S`
            (10¹⁵ a), damit alle Tools gleich rechnen. Sie stehen in ``Chain.practically_stable``.
            ``None`` (Standard) = nur echte stabile Nuklide beenden die Kette.
        """
        root = names.normalize(name)
        nucs = self._nuclide_map()
        if root not in nucs:
            raise UnknownNuclideError(f"Nuklid nicht in der Datenbank: {root}")
        seen: list[str] = []
        edges: list[DecayMode] = []
        unknown: list[str] = []
        ends: list[str] = []
        stack = [root]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.append(cur)
            if len(seen) > max_nuclides:
                raise RuntimeError(f"Kette ab {root} hat mehr als {max_nuclides} Nuklide")
            if nucs[cur].stable:                    # "stabil" mit nur vermuteten Zerfällen
                continue
            if cur != root and stable_above_s is not None and nucs[cur].practically_stable(stable_above_s):
                ends.append(cur)
                continue
            for m in self.decay_modes(cur):
                if m.informational:
                    continue
                eb = m.effective_branching
                if eb is None and not include_unknown:
                    continue
                if eb is not None and min_branching is not None and eb < min_branching:
                    continue
                edges.append(m)
                d = m.daughter
                if d is None:
                    continue
                if d not in nucs:
                    if d not in unknown:
                        unknown.append(d)
                    continue
                if d not in seen:
                    stack.append(d)
        # Topologisch sortieren (Kahn), bei Gleichstand in Entdeckungsreihenfolge
        indeg = {n: 0 for n in seen}
        for e in edges:
            if e.daughter in indeg and e.parent in indeg and e.daughter != e.parent:
                indeg[e.daughter] += 1
        order: list[str] = []
        ready = [n for n in seen if indeg[n] == 0]
        while ready:
            n = ready.pop(0)
            order.append(n)
            for e in edges:
                if e.parent == n and e.daughter in indeg and e.daughter != n:
                    indeg[e.daughter] -= 1
                    if indeg[e.daughter] == 0:
                        ready.append(e.daughter)
        if len(order) < len(seen):  # Zyklus (sollte es physikalisch nicht geben)
            order += [n for n in seen if n not in order]
        open_ends = [n for n in order if not nucs[n].stable and n not in ends
                     and not any(e.parent == n for e in edges)]
        return Chain(root=root, nuclides=tuple(order), edges=tuple(edges), unknown=tuple(unknown),
                     open_ends=tuple(open_ends), practically_stable=tuple(n for n in order if n in ends))

    # ------------------------------------------------------------------------------------
    # Zerfallsstrahlung
    # ------------------------------------------------------------------------------------
    def _emissions(self, kind: str) -> tuple[dict[str, list[Emission]], dict[str, list[Emission]],
                                             list[float], list[Emission]]:
        """(alle je Nuklid, bevorzugte je Nuklid, sortierte Energien, zugehörige Linien)."""
        key = ("emissions", kind)
        if key not in self._cache:
            fname = schema.EMISSION_FILES[kind]
            allby: dict[str, list[Emission]] = defaultdict(list)
            for rec, user in self._raw(fname):
                e_kev = _f(rec.get("energy_kev"))
                if e_kev is None:
                    continue
                allby[_canon(rec.get("nuclide"))].append(Emission(
                    kind=kind, nuclide=_canon(rec.get("nuclide")), energy_kev=e_kev,
                    source=str(rec.get("source", "")), energy_kev_unc=_f(rec.get("energy_kev_unc")),
                    intensity=_f(rec.get("intensity")), intensity_unc=_f(rec.get("intensity_unc")),
                    fields={k: v for k, v in rec.items() if k not in _EMISSION_CORE}, user=user))
            prefby: dict[str, list[Emission]] = {}
            flat: list[Emission] = []
            for nuc, items in allby.items():
                items.sort(key=lambda x: x.energy_kev)
                sel = self._select_sources(items, self._decay_source_of(nuc))
                sel.sort(key=lambda x: x.energy_kev)
                prefby[nuc] = sel
                flat.extend(sel)
            flat.sort(key=lambda x: x.energy_kev)
            self._cache[key] = (dict(allby), prefby, [x.energy_kev for x in flat], flat)
        return self._cache[key]

    def emissions(self, kind: str, name: str, *, min_intensity: float | None = None,
                  all_sources: bool = False, **filters: Any) -> list[Emission]:
        """Strahlung eines Nuklids. ``kind``: gamma, alpha, beta, electron.

        Weitere Schlüsselwörter filtern nach Feldern, z. B. ``radiation="G"`` oder ``type="B-"``.
        """
        if kind not in schema.EMISSION_FILES:
            raise ValueError(f"Unbekannte Strahlungsart {kind!r}")
        canon = names.normalize(name)
        allby, prefby, _e, _l = self._emissions(kind)
        items = allby.get(canon, []) if all_sources else prefby.get(canon, [])
        res = []
        for x in items:
            if min_intensity is not None and x.intensity is not None and x.intensity < min_intensity:
                continue
            if any(x.fields.get(k) != v for k, v in filters.items()):
                continue
            res.append(x)
        return res

    def gammas(self, name: str, *, min_intensity: float | None = None, all_sources: bool = False,
               radiation: str | None = None) -> list[Emission]:
        """Gamma-/Röntgenlinien eines Nuklids. ``radiation``: G, XK, XL, ANN (oder ``None`` = alle)."""
        f = {"radiation": radiation} if radiation else {}
        return self.emissions("gamma", name, min_intensity=min_intensity, all_sources=all_sources, **f)

    def alphas(self, name: str, *, min_intensity: float | None = None, all_sources: bool = False) -> list[Emission]:
        return self.emissions("alpha", name, min_intensity=min_intensity, all_sources=all_sources)

    def betas(self, name: str, *, type: str | None = None, min_intensity: float | None = None,
              all_sources: bool = False) -> list[Emission]:
        """Beta-Zweige (``energy_kev`` = Endpunktenergie, ``mean_energy_kev`` im Feld)."""
        f = {"type": type} if type else {}
        return self.emissions("beta", name, min_intensity=min_intensity, all_sources=all_sources, **f)

    def electrons(self, name: str, *, type: str | None = None, min_intensity: float | None = None,
                  all_sources: bool = False) -> list[Emission]:
        f = {"type": type} if type else {}
        return self.emissions("electron", name, min_intensity=min_intensity, all_sources=all_sources, **f)

    # ------------------------------------------------------------------------------------
    # Niveauzuordnung der Gammalinien (seit Spezifikation 1.5, nur lokale Datenbanken)
    # ------------------------------------------------------------------------------------
    @staticmethod
    def _placement_from(rec: dict) -> Placement | None:
        e = _f(rec.get("energy_kev"))
        if e is None:
            return None
        extra = {k: v for k, v in rec.items() if k not in (
            "nuclide", "energy_kev", "line_source", "match", "source", "start_level_kev", "end_level_kev",
            "daughter", "candidates")}
        cands = tuple((float(c[0]), float(c[1])) for c in rec.get("candidates") or []
                      if isinstance(c, (list, tuple)) and len(c) == 2)
        d = rec.get("daughter")
        return Placement(
            nuclide=_canon(rec.get("nuclide")), energy_kev=e, line_source=str(rec.get("line_source", "")),
            match=str(rec.get("match", "")), source=str(rec.get("source", "")),
            start_level_kev=_f(rec.get("start_level_kev")), end_level_kev=_f(rec.get("end_level_kev")),
            daughter=None if d is None else _canon(d), candidates=cands, fields=extra)

    def _placements_of(self, nuclide: str) -> dict[str, list[Placement]]:
        """Zuordnungen der Linien eines Nuklids, nach Quelle der Linien (je Nuklid gelesen und gemerkt)."""
        cache = self._cache.setdefault("placements_of", {})
        if nuclide not in cache:
            by: dict[str, list[Placement]] = defaultdict(list)
            for rec, _user in self._raw_for("decay_placement", nuclide):
                p = self._placement_from(rec)
                if p is not None:
                    by[p.line_source].append(p)
            cache[nuclide] = dict(by)
        return cache[nuclide]

    def _placement_daughters(self) -> dict[str, set[str]]:
        """Tochterkern → Nuklide mit zugeordneten Zerfallslinien dort (ohne die Zuordnungen ganz zu laden)."""
        if "placement_daughters" not in self._cache:
            def placed(recs: Iterable[dict]) -> list[list]:
                return sorted({(str(r.get("nuclide")), str(r.get("daughter")), str(r.get("source", ""))) for r in recs
                               if r.get("daughter") is not None and _f(r.get("start_level_kev")) is not None
                               and _f(r.get("end_level_kev")) is not None}, key=str)
            if ("raw", "decay_placement") in self._cache or self.location is None \
                    or not (self.location / "decay_placement.json").is_file():
                rows = placed(r for r, _u in self._raw("decay_placement"))
            else:
                off = set(self.disabled_sources)
                rows = [t for t in self._overview("decay_placement", "placed", lambda recs: [list(t) for t in placed(recs)])
                        if t[2] not in off] + placed(self._overlay_raw("decay_placement"))
            out: dict[str, set[str]] = defaultdict(set)
            for n, d, _src in rows:
                out[_canon(d)].add(_canon(n))
            self._cache["placement_daughters"] = dict(out)
        return self._cache["placement_daughters"]

    def has_placements(self) -> bool:
        """Gibt es Niveauzuordnungen (``decay_placement.json``, nur in lokalen Datenbanken)?"""
        return self._has_records("decay_placement")

    def placements(self, name: str) -> list[Placement]:
        """Niveauzuordnungen aller Gammalinien eines Nuklids (alle Quellen der Linien)."""
        return [p for ps in self._placements_of(names.normalize(name)).values() for p in ps]

    def placement_of(self, line: Emission) -> Placement | None:
        """Start- und Endniveau einer Gammalinie aus ``gammas()``; ``None``, wenn nicht zugeordnet."""
        if getattr(line, "kind", "gamma") != "gamma" or getattr(line, "user", False):
            return None
        cands = [p for p in self._placements_of(line.nuclide).get(line.source, ())
                 if abs(p.energy_kev - line.energy_kev) < 1e-6]
        if len(cands) > 1:
            mode = line.fields.get("decay_mode")
            cands = [p for p in cands if p.fields.get("decay_mode") == mode] or cands
        if len(cands) > 1:
            cands = [p for p in cands if p.fields.get("line_intensity") == line.intensity] or cands
        return cands[0] if len(cands) == 1 else None

    # ------------------------------------------------------------------------------------
    # Kernniveaus und Übergänge (seit Spezifikation 1.5, nur lokale Datenbanken)
    # ------------------------------------------------------------------------------------
    #: Spielraum beim Zuordnen von Niveaus zu Isomeren aus nuclides.json (keV, mindestens; sonst 0,1 %)
    STATE_TOL_KEV = 1.0

    def _nucleus(self, name: str) -> str:
        nid = names.parse(name)
        return names.canonical_name(nid.z, nid.a, 0)

    def _isomers(self) -> dict[str, list[Nuclide]]:
        if "isomers" not in self._cache:
            out: dict[str, list[Nuclide]] = defaultdict(list)
            for n in self._nuclide_map().values():
                if n.isomer:
                    out[names.canonical_name(n.z, n.a, 0)].append(n)
            self._cache["isomers"] = dict(out)
        return self._cache["isomers"]

    def _levels_of(self, nucleus: str) -> list[Level]:
        """Niveaus eines Kerns (je Kern gelesen und gemerkt), mit Zustandsnamen aus nuclides.json."""
        cache = self._cache.setdefault("levels_of", {})
        if nucleus not in cache:
            lv: list[Level] = []
            for rec, _user in self._raw_for("levels", nucleus):
                e, idx = _f(rec.get("energy_kev")), rec.get("index")
                if e is None or not isinstance(idx, int):
                    continue
                decays = tuple((str(d.get("mode")), _f(d.get("percent"))) for d in rec.get("decays") or []
                               if isinstance(d, dict) and d.get("mode"))
                extra = {k: v for k, v in rec.items() if k not in (
                    "nuclide", "index", "energy_kev", "source", "energy_kev_unc", "energy_shift", "jp", "half_life_s",
                    "half_life_s_unc", "half_life_flag", "stable", "decays")}
                lv.append(Level(
                    nuclide=nucleus, index=idx, energy_kev=e, source=str(rec.get("source", "")),
                    energy_kev_unc=_f(rec.get("energy_kev_unc")), energy_shift=rec.get("energy_shift"),
                    jp=rec.get("jp"), half_life_s=_f(rec.get("half_life_s")),
                    half_life_s_unc=_f(rec.get("half_life_s_unc")), half_life_flag=rec.get("half_life_flag"),
                    stable=bool(rec.get("stable")), decays=decays, fields=extra))
            lv.sort(key=lambda x: (x.energy_kev, x.index))
            if lv:
                known = self._nuclide_map()
                states = _match_states(lv, nucleus if nucleus in known else None, self._isomers().get(nucleus, ()),
                                       self.STATE_TOL_KEV)
                lv = [replace(x, state=states[x.index]) if x.index in states else x for x in lv]
            cache[nucleus] = lv
        return cache[nucleus]

    def has_levels(self) -> bool:
        """Gibt es Kernniveaus (``levels.json``, nur in lokalen Datenbanken)? Lädt die Datei nicht ohne Not."""
        return self._has_records("levels")

    def levels(self, name: str) -> list[Level]:
        """Niveaus des Kerns eines Nuklids, nach Energie (``"Ba-137m"`` und ``"Ba-137"`` liefern dieselben)."""
        return list(self._levels_of(self._nucleus(name)))

    def level(self, name: str, energy_kev: float, tol_kev: float = 0.5) -> Level | None:
        """Niveau nahe einer Energie (ohne Niveaus mit unbekanntem Bezug), sonst ``None``."""
        near = [(abs(x.energy_kev - energy_kev), x.index, x) for x in self._levels_of(self._nucleus(name))
                if not x.energy_shift and abs(x.energy_kev - energy_kev) <= tol_kev]
        return min(near)[2] if near else None

    def _level_gammas_of(self, nucleus: str) -> list[LevelGamma]:
        cache = self._cache.setdefault("level_gammas_of", {})
        if nucleus not in cache:
            out: list[LevelGamma] = []
            for rec, _user in self._raw_for("level_gammas", nucleus):
                e = _f(rec.get("energy_kev"))
                si, ei = rec.get("start_index"), rec.get("end_index")
                if e is None or not isinstance(si, int) or not isinstance(ei, int):
                    continue
                extra = {k: v for k, v in rec.items() if k not in (
                    "nuclide", "start_index", "end_index", "energy_kev", "source", "energy_kev_unc",
                    "start_level_kev", "end_level_kev", "relative_intensity", "relative_intensity_unc",
                    "multipolarity", "mixing_ratio", "conversion_coeff")}
                out.append(LevelGamma(
                    nuclide=nucleus, start_index=si, end_index=ei, energy_kev=e, source=str(rec.get("source", "")),
                    energy_kev_unc=_f(rec.get("energy_kev_unc")), start_level_kev=_f(rec.get("start_level_kev")),
                    end_level_kev=_f(rec.get("end_level_kev")), relative_intensity=_f(rec.get("relative_intensity")),
                    relative_intensity_unc=_f(rec.get("relative_intensity_unc")), multipolarity=rec.get("multipolarity"),
                    mixing_ratio=_f(rec.get("mixing_ratio")), conversion_coeff=_f(rec.get("conversion_coeff")),
                    fields=extra))
            out.sort(key=lambda g: (g.start_index, -(g.relative_intensity or 0.0), g.energy_kev))
            cache[nucleus] = out
        return cache[nucleus]

    def level_gammas(self, name: str, *, start: int | None = None, end: int | None = None) -> list[LevelGamma]:
        """Gammaübergänge im Kern eines Nuklids; ``start``/``end``: nur von bzw. zu einem Niveau (``Level.index``)."""
        return [g for g in self._level_gammas_of(self._nucleus(name))
                if (start is None or g.start_index == start) and (end is None or g.end_index == end)]

    def special_lines(self, kind: str | None = None) -> list[SpecialLine]:
        if "special" not in self._cache:
            out = []
            for rec, _user in self._raw("special_lines"):
                out.append(SpecialLine(
                    kind=str(rec.get("kind", "")), source=str(rec.get("source", "")),
                    energy_kev=_f(rec.get("energy_kev")), offset_kev=_f(rec.get("offset_kev")),
                    origin=rec.get("origin"), description=rec.get("description"),
                    fields={k: v for k, v in rec.items() if k not in
                            ("kind", "source", "energy_kev", "offset_kev", "origin", "description")}))
            self._cache["special"] = out
        return [s for s in self._cache["special"] if kind is None or s.kind == kind]

    #: Gewichte für die Bewertung von Escape-Peaks und Sonderlinien (grobe, detektorunabhängige Annahme)
    ESCAPE_WEIGHT = {"single_escape": 0.05, "double_escape": 0.02}
    SPECIAL_WEIGHT = 0.5
    UNKNOWN_INTENSITY = 1e-4

    def find_gammas(self, energy_kev: float, tol_kev: float = 1.0, *, min_intensity: float | None = None,
                    min_half_life_s: float | None = None, nuclides: Iterable[str] | None = None,
                    include_special: bool = True, include_escapes: bool = True,
                    include_annihilation: bool = False, sort: str = "score") -> list[LineMatch]:
        """Peak-Identifikation in **Zerfalls**spektren: Kandidaten bei ``energy_kev ± tol_kev``.

        Durchsucht Gamma-/Röntgenlinien (bevorzugte Quelle je Nuklid), feste Sonderlinien
        (511 keV, 1022 keV, Pb-Röntgen …) und – wenn ``include_escapes`` – Single-/Double-Escape-Peaks.
        Prompt-Gammas werden **nie** einbezogen.

        :param min_intensity: Linien mit kleinerer (bekannter) Intensität weglassen.
        :param min_half_life_s: Nuklide mit kürzerer Halbwertszeit weglassen, z. B. ``3600`` für
            Proben, die erst nach einer Stunde gemessen werden. Achtung: kurzlebige Folgeprodukte
            (Bi-214, Pb-214 …) fallen dann auch weg; dafür besser ``nuclides`` verwenden.
        :param nuclides: nur diese Nuklide berücksichtigen (z. B. die Bibliothek eines Tools).
        :param include_annihilation: auch die 511-keV-Linien (``ANN``) einzelner β⁺-Strahler liefern.
            Standard: nein, die Sonderlinie ``annihilation`` steht für alle.
        :param sort: ``"score"`` (Standard): nach Bewertung = Intensität × Gauß-Gewicht des Abstands
            (Breite ``tol_kev/2``); Escape-Peaks zählen schwächer, Linien ohne Intensität fast gar nicht.
            ``"delta"``: nur nach Abstand.
        Die Bewertung steht in ``LineMatch.score``.
        """
        import math
        _a, _p, energies, lines = self._emissions("gamma")
        nucs = self._nuclide_map()
        out: list[LineMatch] = []
        width = max(tol_kev / 2.0, 1e-9)
        allowed = None if nuclides is None else {names.normalize(n) for n in nuclides}

        def window(center: float):
            lo = bisect.bisect_left(energies, center - tol_kev)
            hi = bisect.bisect_right(energies, center + tol_kev)
            for x in lines[lo:hi]:
                if min_intensity is not None and x.intensity is not None and x.intensity < min_intensity:
                    continue
                if allowed is not None and x.nuclide not in allowed:
                    continue
                if not include_annihilation and x.fields.get("radiation") == "ANN":
                    continue
                if min_half_life_s is not None:
                    n = nucs.get(x.nuclide)
                    t = None if n is None else n.half_life_s
                    if t is None or t < min_half_life_s:
                        continue
                yield x

        def score(kind: str, delta: float, line) -> float:
            it = getattr(line, "intensity", None)
            base = self.SPECIAL_WEIGHT if kind == "special" else (it if it is not None else self.UNKNOWN_INTENSITY)
            return base * self.ESCAPE_WEIGHT.get(kind, 1.0) * math.exp(-0.5 * (delta / width) ** 2)

        def add(kind: str, peak: float, line) -> None:
            d = energy_kev - peak
            out.append(LineMatch(kind, peak, d, line, score(kind, d, line)))

        for x in window(energy_kev):
            add("decay", x.energy_kev, x)
        if include_escapes:
            for kind, off in (("single_escape", ELECTRON_MASS_KEV), ("double_escape", PAIR_THRESHOLD_KEV)):
                for x in window(energy_kev + off):
                    if x.energy_kev > PAIR_THRESHOLD_KEV and x.fields.get("radiation") in (None, "G"):
                        add(kind, x.energy_kev - off, x)
        if include_special:
            for s in self.special_lines():
                if s.energy_kev is not None and abs(s.energy_kev - energy_kev) <= tol_kev:
                    add("special", s.energy_kev, s)
        if sort == "delta":
            out.sort(key=lambda m: (abs(m.delta_kev), -(getattr(m.line, "intensity", None) or 0.0)))
        else:
            out.sort(key=lambda m: (-m.score, abs(m.delta_kev)))
        return out

    # ------------------------------------------------------------------------------------
    # Aktivierungslinien (NAA)
    # ------------------------------------------------------------------------------------
    def activation_gammas(self, *, element: str | None = None, target: str | None = None,
                          product: str | None = None) -> list[ActivationGamma]:
        """Zerfallslinien von Aktivierungsprodukten mit partiellem Querschnitt σγ und k0 (für NAA).

        Anders als ``gammas()`` beziehen sich die Werte auf das **Target** (Neutroneneinfang), nicht
        auf einen Zerfall. Nur in Datenbanken mit entsprechender Quelle vorhanden.
        """
        if "activation" not in self._cache:
            lines = [_activation_from(r, u) for r, u in self._raw("activation_gamma") if _f(r.get("energy_kev")) is not None]
            lines.sort(key=lambda x: x.energy_kev)
            self._cache["activation"] = lines
        sym = None if element is None else _elements.symbol(_elements.z_of(element))
        tgt = None if target is None else names.normalize(target)
        prd = None if product is None else names.normalize(product)
        return [x for x in self._cache["activation"] if (sym is None or x.element == sym)
                and (tgt is None or x.target == tgt) and (prd is None or x.product == prd)]


    # ------------------------------------------------------------------------------------
    # Prompt-Gammas (getrennt!)
    # ------------------------------------------------------------------------------------
    #: Gibt es ein Target in mehreren Quellen, gilt die erste dieser Liste (Spezifikation 4.9, seit 1.5)
    PROMPT_PRIORITY = ("EGAF", "PGAA-XLS")

    def _prompt(self, all_sources: bool = False) -> tuple[list[float], list[PromptGamma]]:
        if not all_sources:
            if "prompt_preferred" not in self._cache:
                keep = self._preferred_prompt(self._prompt(True)[1])
                self._cache["prompt_preferred"] = ([x.energy_kev for x in keep], keep)
            return self._cache["prompt_preferred"]
        if "prompt" not in self._cache:
            lines = [x for x in (_prompt_from(rec, user) for rec, user in self._raw("prompt_gamma")) if x is not None]
            lines.sort(key=lambda x: x.energy_kev)
            self._cache["prompt"] = ([x.energy_kev for x in lines], lines)
        return self._cache["prompt"]

    def _preferred_prompt(self, lines: list[PromptGamma]) -> list[PromptGamma]:
        """Je Target nur die bevorzugte Quelle (Overlay-Linien bleiben immer)."""
        rank = {s: i for i, s in enumerate(self.PROMPT_PRIORITY)}
        best: dict[str, tuple] = {}
        for x in lines:
            if not x.user:
                r = (rank.get(x.source, len(rank)), x.source)
                if x.target not in best or r < best[x.target]:
                    best[x.target] = r
        return [x for x in lines if x.user or (rank.get(x.source, len(rank)), x.source) == best[x.target]]

    def _prompt_of(self, target: str, all_sources: bool) -> list[PromptGamma]:
        """Prompt-Gammas eines Targets; ohne die ganze Datei, solange sie nicht ohnehin geladen ist."""
        if ("prompt" if all_sources else "prompt_preferred") in self._cache:
            return [x for x in self._prompt(all_sources)[1] if x.target == target]
        cache = self._cache.setdefault("prompt_of", {})
        if target not in cache:
            lines = [x for x in (_prompt_from(rec, user) for rec, user in self._raw_for("prompt_gamma", target))
                     if x is not None]
            lines.sort(key=lambda x: x.energy_kev)
            cache[target] = lines
        return cache[target] if all_sources else self._preferred_prompt(cache[target])

    def _capture_products(self) -> dict[str, set[str]]:
        """Produktkern → Targets, deren Prompt-Gammas Startniveaus haben (Einfang-Niveauschema), bevorzugte Quelle;
        ohne die Prompt-Gammas ganz zu laden."""
        if "capture_products" not in self._cache:
            def triples(recs: Iterable[tuple[dict, bool]]) -> list[list]:
                # (Target, Produkt oder "", Quelle, mit Startniveau, aus Overlay) je Kombination einmal
                return sorted({(str(r.get("target")), str(r.get("product") or ""), str(r.get("source", "")),
                                bool(r.get("product")) and _f(r.get("start_level_kev")) is not None, u)
                               for r, u in recs}, key=str)
            if ("raw", "prompt_gamma") in self._cache or self.location is None \
                    or not (self.location / "prompt_gamma.json").is_file():
                rows = triples(self._raw("prompt_gamma"))
            else:
                off = set(self.disabled_sources)
                rows = [t for t in self._overview("prompt_gamma", "capture",
                                                  lambda recs: [list(t) for t in triples((r, False) for r in recs)])
                        if t[2] not in off] + triples((r, True) for r in self._overlay_raw("prompt_gamma"))
            rank = {s: i for i, s in enumerate(self.PROMPT_PRIORITY)}
            best: dict[str, tuple] = {}
            for t, _p, src, _lv, user in rows:
                r = (rank.get(src, len(rank)), src)
                if not user and (_canon(t) not in best or r < best[_canon(t)]):
                    best[_canon(t)] = r
            out: dict[str, set[str]] = defaultdict(set)
            for t, p, src, with_level, user in rows:
                if with_level and (user or (rank.get(src, len(rank)), src) == best[_canon(t)]):
                    out[_canon(p)].add(_canon(t))
            self._cache["capture_products"] = dict(out)
        return self._cache["capture_products"]

    def prompt_gammas(self, *, element: str | None = None, target: str | None = None,
                      all_sources: bool = False) -> list[PromptGamma]:
        """Prompt-Gammas (n,γ), optional nach Element oder Target-Nuklid gefiltert.

        Je Target nur die bevorzugte Quelle (EGAF vor PGAA-XLS, :attr:`PROMPT_PRIORITY`); ``all_sources=True``: alle."""
        sym = None if element is None else _elements.symbol(_elements.z_of(element))
        tgt = None if target is None else names.normalize(target)
        if tgt is not None:
            return [x for x in self._prompt_of(tgt, all_sources) if sym is None or x.element == sym]
        _e, lines = self._prompt(all_sources)
        return [x for x in lines if (sym is None or x.element == sym) and (tgt is None or x.target == tgt)]

    def find_prompt_gammas(self, energy_kev: float, tol_kev: float = 1.0, *,
                           all_sources: bool = False) -> list[LineMatch]:
        energies, lines = self._prompt(all_sources)
        lo = bisect.bisect_left(energies, energy_kev - tol_kev)
        hi = bisect.bisect_right(energies, energy_kev + tol_kev)
        out = [LineMatch("prompt", x.energy_kev, energy_kev - x.energy_kev, x) for x in lines[lo:hi]]
        out.sort(key=lambda m: (abs(m.delta_kev), -(m.line.sigma_partial_b or 0.0)))
        return out


def _prompt_from(rec: dict, user: bool) -> PromptGamma | None:
    e = _f(rec.get("energy_kev"))
    if e is None:
        return None
    return PromptGamma(
        target=_canon(rec.get("target")), energy_kev=e, source=str(rec.get("source", "")),
        product=None if rec.get("product") is None else _canon(rec.get("product")),
        element=rec.get("element"), energy_kev_unc=_f(rec.get("energy_kev_unc")),
        sigma_partial_b=_f(rec.get("sigma_partial_b")), sigma_partial_b_unc=_f(rec.get("sigma_partial_b_unc")),
        k0=_f(rec.get("k0")), k0_unc=_f(rec.get("k0_unc")),
        fields={k: v for k, v in rec.items() if k not in PromptGamma.__dataclass_fields__}, user=user)


def _activation_from(rec: dict, user: bool) -> "ActivationGamma":
    core = ("target", "product", "element", "energy_kev", "energy_kev_unc", "sigma_partial_b",
            "sigma_partial_b_unc", "k0", "k0_unc", "half_life_s", "source")
    return ActivationGamma(
        target=_canon(rec.get("target")), energy_kev=float(rec["energy_kev"]), source=str(rec.get("source", "")),
        product=None if rec.get("product") is None else _canon(rec.get("product")), element=rec.get("element"),
        energy_kev_unc=_f(rec.get("energy_kev_unc")), sigma_partial_b=_f(rec.get("sigma_partial_b")),
        sigma_partial_b_unc=_f(rec.get("sigma_partial_b_unc")), k0=_f(rec.get("k0")), k0_unc=_f(rec.get("k0_unc")),
        half_life_s=_f(rec.get("half_life_s")),
        fields={k: v for k, v in rec.items() if k not in core}, user=user)


def _mode_family(mode: str | None) -> str | None:
    """β⁺ und EC gelten als eine Zerfallsart: Die Quellen fassen sie verschieden zusammen (B+, EC, e+, EC+B+)."""
    return "EC" if mode in ("B+", "e+", "EC", "EC+B+") else mode


def _supplement_modes(chosen: list[DecayMode], items: list[DecayMode], priority: list[str]) -> list[DecayMode]:
    """Zweige ergänzen, die der bevorzugten Quelle fehlen oder deren Anteil sie nicht kennt (Spezifikation 4.6).

    Nur Zweige mit bekanntem Anteil, keine Obergrenzen. Je Zerfallsart zählt die erste Quelle nach ``priority``.
    Ohne Ergänzung kommt ``chosen`` selbst zurück.
    """
    if not chosen or any(m.mode is None for m in chosen):
        return chosen
    rank = {s: i for i, s in enumerate(priority)}
    main = {_mode_family(m.mode): m for m in chosen if not m.parent_mode}
    known = {_mode_family(m.mode) for m in chosen if m.branching}
    used = {m.source for m in chosen}
    extra: dict[str | None, list[DecayMode]] = {}
    for m in sorted(items, key=lambda m: (rank.get(m.source, len(rank)), m.source)):
        fam = _mode_family(m.mode)
        if m.source in used or m.mode is None or fam in known or not m.branching or m.fields.get("branching_flag") in ("<", "?"):
            continue
        if m.parent_mode:                                  # Teilzweig: nur mit Hauptzweig und anderer Tochter
            parent = main.get(_mode_family(m.parent_mode))
            if parent is None or parent.daughter == m.daughter:
                continue
        if not extra.get(fam) or extra[fam][0].source == m.source:
            extra.setdefault(fam, []).append(m)
    if not extra:
        return chosen
    return [m for m in chosen if m.branching or _mode_family(m.mode) not in extra] + [m for v in extra.values() for m in v]


def _with_effective_branching(modes: list[DecayMode], *, merged: bool = False) -> list[DecayMode]:
    """Effektive Anteile je Quelle; ``merged``: Zweige verschiedener Quellen gehören zu einem Zerfallsschema."""
    from dataclasses import replace

    def part_of(sub: DecayMode, main: DecayMode) -> bool:
        if merged:
            return _mode_family(main.mode) == _mode_family(sub.parent_mode)
        return main.mode == sub.parent_mode and main.source == sub.source
    out = []
    for m in modes:
        pm = m.parent_mode
        if pm:
            main = next((x for x in modes if not x.parent_mode and part_of(m, x)), None)
            same = main is not None and main.daughter == m.daughter
            out.append(replace(m, effective_branching=None if same else m.branching, informational=same))
            continue
        # ohne Zerfallsart keine Teilzweige: sonst träfe None == None auf alle Hauptzweige der Quelle zu
        subs = [x for x in modes if x.parent_mode and part_of(x, m) and x.daughter != m.daughter] if m.mode else []
        eff = m.branching
        if eff is not None and subs:
            eff = round(max(eff - sum(x.branching or 0.0 for x in subs), 0.0), 12)
        out.append(replace(m, effective_branching=eff))
    return _normalize_sums(out, merged=merged)


#: Überschuss der Summe über 1, bis zu dem nicht gekürzt wird (Rundung der Quellen)
BRANCHING_SUM_TOLERANCE = 1e-6


def _normalize_sums(modes: list[DecayMode], *, merged: bool = False) -> list[DecayMode]:
    """Effektive Anteile je Quelle auf höchstens 1 kürzen (Spezifikation 4.6, seit 1.6).

    NUBASE schreibt einen beherrschenden Zweig oft als 100 % („≈ 100“, der Rest) und nennt kleine
    Zweige dazu (Co-60m: IT 100 %, β⁻ 0,25 %). Gibt es genau einen Zweig mit 100 %, verliert er den
    Überschuss; sonst werden alle Zweige der Quelle anteilig verkleinert. Gekürzte Zweige tragen
    ``normalized`` und ``branching_sum``.
    """
    from dataclasses import replace
    groups: dict[str, list[int]] = defaultdict(list)
    for i, m in enumerate(modes):
        if not m.informational and m.effective_branching is not None:
            groups["" if merged else m.source].append(i)
    out = list(modes)
    for idx in groups.values():
        total = sum(out[i].effective_branching for i in idx)
        if total <= 1.0 + BRANCHING_SUM_TOLERANCE:
            continue
        excess = total - 1.0
        full = [i for i in idx if out[i].effective_branching >= 1.0 - 1e-12]
        if len(full) == 1 and out[full[0]].effective_branching - excess >= 0.0:
            new = {full[0]: out[full[0]].effective_branching - excess}
        else:
            new = {i: out[i].effective_branching / total for i in idx}
        s = round(total, 12)
        for i, v in new.items():
            out[i] = replace(out[i], effective_branching=round(v, 12), normalized=True, branching_sum=s)
    return out


def open_database(path: str | os.PathLike | None = None, **kw: Any) -> NucDB:
    """Kurzform für :class:`NucDB`."""
    return NucDB(path, **kw)


__all__: Iterable[str] = ("NucDB", "IncompatibleSchemaError", "UnknownNuclideError", "open_database")


#: Halbwertszeiten gelten beim Zuordnen von Niveaus zu Isomeren als gleich, wenn sie höchstens um diesen Faktor abweichen
STATE_HL_FACTOR = 1.5


def _match_states(levels: list[Level], ground: str | None, isomers: Iterable[Nuclide], tol_kev: float) -> dict[int, str]:
    """Niveau-Index → Name in nuclides.json (Grundzustand, Isomere); jedes Isomer höchstens einmal.

    1. Energie: Niveau ohne unbekannten Bezug innerhalb max(tol_kev, 0,1 %) der Anregungsenergie (NUBASE).
    2. Sonst Halbwertszeit (höchstens Faktor 1,5) bei Energie innerhalb max(50 keV, 20 %); Niveaus mit
       unbekanntem Bezug (+X) zählen hier mit, NUBASE schätzt deren Energie oft nur.
    """
    import math
    out: dict[int, str] = {}
    if ground:
        g = next((x for x in levels if x.energy_kev == 0 and not x.energy_shift), None)
        if g is not None:
            out[g.index] = ground
    pending = []
    for n in sorted(isomers, key=lambda n: n.isomer):
        e = n.value("level_energy_kev")
        if e is None:
            continue
        tol = max(tol_kev, 1e-3 * e)
        near = [(abs(x.energy_kev - e), x.index) for x in levels
                if not x.energy_shift and x.index not in out and abs(x.energy_kev - e) <= tol]
        if near:
            out[min(near)[1]] = n.name
        else:
            pending.append((n, e))
    for n, e in pending:
        t = n.half_life_s
        if not t or not math.isfinite(t):
            continue
        cands = [(abs(x.energy_kev - e), x.index) for x in levels
                 if x.index not in out and x.half_life_s and x.energy_kev > 0
                 and abs(math.log(x.half_life_s / t)) <= math.log(STATE_HL_FACTOR)
                 and (x.energy_shift or abs(x.energy_kev - e) <= max(50.0, 0.2 * e))]
        if cands:
            out[min(cands)[1]] = n.name
    return out
