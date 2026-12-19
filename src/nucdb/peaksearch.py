"""Erweiterte Peak-Suche für den Editor (nur Standardbibliothek).

Durchsucht wählbare Linienlisten (γ, Röntgen, α, β⁻, β⁺, Konversions-/Auger-Elektronen, Sonderlinien,
Escape-Peaks, Prompt-Gammas, Aktivierungslinien) in einem Energiefenster (±, nur darüber, nur darunter,
Bereich) und filtert nach Eigenschaften des Kerns (T½, A, Z, N, Zustand, Zerfallsart, Gruppen, beliebige
Größen aus ``quantities.json``). Mehrere Peaks auf einmal: Nuklide, die mehrere Peaks erklären, kommen
nach oben.

Kein Teil der Lese-API der Spezifikation (``NucDB.find_gammas`` bleibt die zugesagte Schnittstelle).
Prompt-Gammas und Aktivierungslinien sind in jedem Treffer als eigene Liste gekennzeichnet
(``Hit.separate``) und werden nie als Zerfallslinie ausgegeben.
"""

from __future__ import annotations

import bisect
import math
import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Sequence

from . import names, series
from .db import NucDB
from .models import Nuclide
from .physics import ELECTRON_MASS_KEV, PAIR_THRESHOLD_KEV

# ----------------------------------------------------------------------------------------------
# Linienlisten
# ----------------------------------------------------------------------------------------------
#: Schlüssel → Anzeigename. Reihenfolge = Reihenfolge im Formular.
LISTS: dict[str, str] = {
    "gamma": "γ",
    "xray": "Röntgen",
    "annihilation": "511 keV je β⁺-Strahler",
    "special": "Sonderlinien",
    "escape": "Escape-Peaks",
    "alpha": "α",
    "beta-": "β⁻",
    "beta+": "β⁺",
    "ce": "Konversionselektronen",
    "auger": "Auger-Elektronen",
    "prompt": "Prompt-γ (n,γ)",
    "activation": "Aktivierungslinien (NAA)",
}
#: Standardauswahl (wie bisher: Gamma/Röntgen, Sonderlinien, Escape-Peaks)
DEFAULT_LISTS = frozenset({"gamma", "xray", "special", "escape"})
#: Listen, deren Linien keine Zerfallslinien sind – nie vermischen, immer gekennzeichnet zeigen
SEPARATE_LISTS = frozenset({"prompt", "activation"})

WINDOW_MODES = {"both": "±", "plus": "+ (nur größer)", "minus": "− (nur kleiner)", "range": "Bereich von–bis"}

ESCAPE_WEIGHT = dict(NucDB.ESCAPE_WEIGHT)
SPECIAL_WEIGHT = NucDB.SPECIAL_WEIGHT
UNKNOWN_INTENSITY = NucDB.UNKNOWN_INTENSITY

#: Feste Nuklidgruppen. Ketten werden aus den Zerfallswegen der Datenbank berechnet.
CHAIN_GROUPS = series.SERIES
PRIMORDIAL = ("K-40", "Rb-87", "La-138", "Sm-147", "Lu-176", "Re-187", "In-115", "Nd-144", "V-50")
COSMOGENIC = ("H-3", "Be-7", "Be-10", "C-14", "Na-22", "Al-26", "Cl-36")
FISSION_PRODUCTS = ("Kr-85", "Kr-88", "Sr-89", "Sr-90", "Y-90", "Y-91", "Zr-95", "Nb-95", "Mo-99", "Tc-99m",
                    "Ru-103", "Ru-106", "Rh-106", "Sb-125", "Te-129m", "Te-132", "I-129", "I-131", "I-132",
                    "I-133", "I-135", "Xe-133", "Xe-135", "Cs-134", "Cs-136", "Cs-137", "Ba-137m", "Ba-140",
                    "La-140", "Ce-141", "Ce-144", "Pr-144", "Nd-147", "Pm-147", "Eu-154", "Eu-155")
ACTIVATION_PRODUCTS = ("Na-24", "Al-28", "Ar-41", "K-42", "Sc-46", "Cr-51", "Mn-54", "Mn-56", "Fe-55", "Fe-59",
                       "Co-58", "Co-60", "Ni-63", "Cu-64", "Zn-65", "Br-82", "Ag-110m", "Sb-122", "Sb-124",
                       "Cs-134", "Eu-152", "Eu-154", "Ta-182", "Ir-192", "Au-198")
STATIC_GROUPS = {"Spaltprodukte (häufig)": FISSION_PRODUCTS,
                 "Aktivierungsprodukte (häufig)": ACTIVATION_PRODUCTS,
                 "Primordiale Einzelnuklide": PRIMORDIAL, "Kosmogene Nuklide": COSMOGENIC}
NATURAL = "Natürliche Radionuklide (U/Th-Reihen, primordial, kosmogen)"
GROUPS = [*CHAIN_GROUPS, NATURAL, *STATIC_GROUPS]

DECAY_CATEGORIES = ("α", "β⁻", "β⁺/EC", "IT", "SF")
#: Kleinster effektiver Zweig, über den ein Mutternuklid als Nachlieferung zählt (0,01 %)
SUPPORT_MIN_BRANCHING = 1e-4
STATES = {"all": "alle Zustände", "ground": "nur Grundzustände", "isomer": "nur Isomere"}


def parse_energies(text: str) -> list[str]:
    """Mehrere Energien als Texte: getrennt durch Semikolon, Zeilenumbruch, Komma mit Leerzeichen
    oder Leerzeichen zwischen reinen Zahlen. ``609,3`` bleibt eine Zahl (Dezimalkomma),
    ``1,46 MeV`` ebenso; ``609, 1120`` und ``609 1120`` sind zwei."""
    out: list[str] = []
    for p in re.split(r";|\n|\t|,\s+", text.strip()):
        p = p.strip()
        if not p:
            continue
        toks = p.split()
        if len(toks) > 1 and all(re.fullmatch(r"[0-9.,eE+-]+", t) for t in toks):
            out.extend(toks)
        else:
            out.append(p)
    return out


def parse_nuclide_list(text: str) -> list[str]:
    """Nuklidnamen aus freiem Text (Komma, Semikolon, Leerzeichen, Zeilen, ``#``-Kommentare)."""
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0]
        for tok in re.split(r"[,;\s]+", line):
            if tok:
                try:
                    out.append(names.normalize(tok))
                except ValueError:
                    out.append(tok)
    return out


# ----------------------------------------------------------------------------------------------
# Suchanfrage und Treffer
# ----------------------------------------------------------------------------------------------
@dataclass
class Query:
    """Alle Einstellungen einer Suche. Energien in keV, Zeiten in s; ``None`` = keine Grenze."""
    energies: Sequence[float] = ()
    tol_kev: float = 1.0                     # bei ``range``: die zweite Grenze
    mode: str = "both"                       # both | plus | minus | range
    lists: frozenset[str] = DEFAULT_LISTS
    beta_energy: str = "endpoint"            # endpoint (E_max) | mean
    # Linienfilter
    min_intensity: float | None = None       # Anteil 0–1
    max_intensity: float | None = None
    hide_unknown_intensity: bool = False
    max_energy_unc_kev: float | None = None
    # Kernfilter
    half_life_s: tuple[float | None, float | None] = (None, None)
    #: T½-Filter mit der längsten Halbwertszeit der Mutternuklide (:meth:`PeakSearcher.supported_half_life`)
    half_life_parents: bool = False
    a: tuple[int | None, int | None] = (None, None)
    z: tuple[int | None, int | None] = (None, None)
    n: tuple[int | None, int | None] = (None, None)
    state: str = "all"
    decay: frozenset[str] = frozenset()      # leer = alle; sonst mindestens eine dieser Zerfallsarten
    user_only: bool = False                  # nur eigene Linien oder Nuklide (Ergänzungsdatenbank)
    group_nuclides: frozenset[str] | None = None   # None = keine Gruppe
    group_exclude: bool = False
    #: weitere Größen: (Field, von, bis), Field aus ``nucdb.plotting.data.fields``; bei kategorischen
    #: Größen ist ``von`` der gesuchte Text
    extra: Sequence[tuple[Any, Any, Any]] = ()

    def window(self, center: float) -> tuple[float, float]:
        t = self.tol_kev
        if self.mode == "plus":
            return center, center + t
        if self.mode == "minus":
            return center - t, center
        if self.mode == "range":
            return min(center, t), max(center, t)
        return center - t, center + t

    @property
    def width_kev(self) -> float:
        """Breite der Gauß-Bewertung (wie ``find_gammas``: halbe Toleranz); Bereich: keine."""
        if self.mode == "range" or math.isinf(self.tol_kev):
            return math.inf
        return max(self.tol_kev / 2.0, 1e-9)

    @property
    def needs_nuclide(self) -> bool:
        return (any(r != (None, None) for r in (self.half_life_s, self.a, self.z, self.n))
                or self.state != "all" or bool(self.decay) or bool(self.extra))


@dataclass(frozen=True)
class Hit:
    """Ein Treffer. ``list_key`` aus LISTS; ``kind``: decay, single_escape, double_escape, special,
    prompt, activation. ``delta_kev`` = gesuchte Energie − erwartete Lage (Bereich: gegen die Mitte)."""
    query_kev: float
    list_key: str
    kind: str
    energy_kev: float
    delta_kev: float
    line: Any
    score: float
    nuclide: str | None
    peaks_explained: int = 1        # wie viele der gesuchten Peaks dieses Nuklid erklärt
    nuclide_score: float = 0.0      # Summe der besten Bewertung je Peak

    @property
    def intensity(self) -> float | None:
        return getattr(self.line, "intensity", None)

    @property
    def separate(self) -> bool:
        return self.list_key in SEPARATE_LISTS


@dataclass
class NuclideSummary:
    """Ein Nuklid mit seinen Treffern und den stärksten weiteren Linien (Gegenprobe)."""
    nuclide: str
    hits: list[Hit]
    peaks_explained: int
    score: float
    others: list[tuple[str, Any]] = field(default_factory=list)   # (Liste, Linie)


def energy_of(line: Any, key: str, beta_energy: str = "endpoint") -> float:
    """Vergleichsenergie einer Linie (bei β wahlweise Mittelenergie)."""
    if key.startswith("beta") and beta_energy == "mean":
        v = line.fields.get("mean_energy_kev")
        if isinstance(v, (int, float)):
            return float(v)
    return line.energy_kev


def strength(line: Any) -> float:
    it = getattr(line, "intensity", None)
    if it is None:
        it = getattr(line, "sigma_partial_b", None)
    return -1.0 if it is None else float(it)


# ----------------------------------------------------------------------------------------------
# Suche
# ----------------------------------------------------------------------------------------------
#: Zwei Niveaus gelten als gleich, wenn sie so nah beieinander liegen (keV)
LEVEL_TOL_KEV = 0.05


@dataclass(frozen=True)
class CascadePartner:
    """Gammalinie, die mit einer anderen in Kaskade steht (gleiche Tochter, gemeinsames Niveau).

    ``position``: ``before`` = endet am Startniveau der Linie (wird vorher ausgesandt), ``after`` = beginnt
    an ihrem Endniveau. ``sum_kev`` ist die Lage eines möglichen Summenpeaks (echte Koinzidenz).
    """
    line: Any
    position: str
    sum_kev: float
    start_level_kev: float
    end_level_kev: float


def _is_prompt(line: Any) -> bool:
    return hasattr(line, "target") and hasattr(line, "sigma_partial_b") and not hasattr(line, "half_life_s")


def _line_key(line: Any) -> tuple:
    return (getattr(line, "nuclide", None) or getattr(line, "target", None), line.source, line.energy_kev,
            getattr(line, "intensity", None), line.fields.get("decay_mode"))


def _strength_of(line: Any) -> float:
    return (line.fields.get("per_capture") if _is_prompt(line) else getattr(line, "intensity", None)) or 0.0


def transition_text(p: Any) -> str:
    """Übergang für die Anzeige: ``2505.7 → 1332.5``, bei mehrdeutiger Zuordnung ``mehrdeutig (3)``."""
    if p is None:
        return ""
    if p.placed:
        return f"{p.start_level_kev:.1f} → {p.end_level_kev:.1f}"
    return f"mehrdeutig ({len(p.candidates)})" if p.ambiguous else ""


class PeakSearcher:
    """Hält sortierte Linienlisten einer Datenbank; nach ``db.reload()`` :meth:`reset` aufrufen."""

    def __init__(self, db: NucDB):
        self.db = db
        self._index: dict[tuple, tuple[list[float], list[tuple[Any, str | None]]]] = {}
        self._groups: dict[str, frozenset[str]] = {}
        self._cascades: dict[tuple, list[CascadePartner]] = {}
        self._parents: dict[str, list[str]] | None = None
        self._supported: dict[str, float | None] = {}

    def reset(self) -> None:
        self._index.clear()
        self._groups.clear()
        self._cascades.clear()
        self._parents = None
        self._supported.clear()

    # --- Nachlieferung durch Mutternuklide -----------------------------------------------------
    def parents_of(self, name: str) -> list[str]:
        """Nuklide, die mit einem effektiven Anteil ab :data:`SUPPORT_MIN_BRANCHING` zu ``name`` zerfallen."""
        if self._parents is None:
            out: dict[str, list[str]] = {}
            for n in self.db.nuclides():
                for m in self.db.decay_modes(n.name):
                    if (m.daughter and not m.informational and m.effective_branching is not None
                            and m.effective_branching >= SUPPORT_MIN_BRANCHING):
                        out.setdefault(m.daughter, []).append(n.name)
            self._parents = out
        return list(self._parents.get(name, []))

    def supported_half_life(self, name: str) -> float | None:
        """Längste Halbwertszeit von ``name`` und allen seinen Vorfahren in den Zerfallswegen.

        So zählt ein kurzlebiges Kettenglied wie Tl-208 (3 min) mit der Halbwertszeit, mit der es
        nachgeliefert wird (Th-232 über Th-228); Cl-40 (1,4 min) hat keine langlebige Mutter.
        ``None``, wenn keine Halbwertszeit bekannt ist.
        """
        if name in self._supported:
            return self._supported[name]
        nucs = self.db._nuclide_map()
        best: float | None = None
        seen: set[str] = set()
        todo = [name]
        while todo:
            cur = todo.pop()
            if cur in seen:
                continue
            seen.add(cur)
            if cur != name and cur in self._supported:          # schon bekannt: ganze Vorfahrenkette
                hl = self._supported[cur]
            else:
                n = nucs.get(cur)
                hl = None if n is None else n.half_life_s
                todo.extend(self.parents_of(cur))
            if hl is not None and (best is None or hl > best):
                best = hl
        self._supported[name] = best
        return best

    # --- Niveaus und Kaskaden (nur mit decay_placement.json, also lokalen Datenbanken) -------
    def placement(self, line: Any) -> Any:
        """Niveauzuordnung einer Gammalinie oder ``None`` (andere Linienarten, nicht zugeordnet)."""
        if _is_prompt(line):                        # EGAF nennt die Niveaus selbst
            s, e = line.fields.get("start_level_kev"), line.fields.get("end_level_kev")
            if s is None or e is None:
                return None
            from .models import Placement
            return Placement(nuclide=line.target, energy_kev=line.energy_kev, line_source=line.source, match="exact",
                             source=line.source, start_level_kev=float(s), end_level_kev=float(e), daughter=line.product)
        if getattr(line, "kind", None) != "gamma":
            return None
        return self.db.placement_of(line)

    def cascade(self, line: Any) -> list[CascadePartner]:
        """Kaskadenpartner einer Gammalinie, stärkste zuerst (Linien derselben Quelle und Tochter)."""
        p = self.placement(line)
        if p is None or not p.placed:
            return []
        key = _line_key(line)
        if key not in self._cascades:
            out: list[CascadePartner] = []
            partners = (self.db.prompt_gammas(target=line.target) if _is_prompt(line)
                        else self.db.gammas(line.nuclide, radiation="G"))
            for other in partners:
                if other.source != line.source or _line_key(other) == key:
                    continue
                q = self.placement(other)
                if q is None or not q.placed or q.daughter != p.daughter:
                    continue
                if abs(q.end_level_kev - p.start_level_kev) <= LEVEL_TOL_KEV:
                    pos = "before"
                elif abs(q.start_level_kev - p.end_level_kev) <= LEVEL_TOL_KEV:
                    pos = "after"
                else:
                    continue
                out.append(CascadePartner(other, pos, line.energy_kev + other.energy_kev,
                                          q.start_level_kev, q.end_level_kev))
            out.sort(key=lambda c: (-_strength_of(c.line), c.line.energy_kev))
            self._cascades[key] = out
        return self._cascades[key]

    def cascade_text(self, line: Any, limit: int = 3) -> str:
        """Kurzform für die Tabelle: ``1173.2 (Σ 2505.7); 826.1 (Σ 2158.6)``."""
        parts = self.cascade(line)
        text = "; ".join(f"{c.line.energy_kev:.1f} (Σ {c.sum_kev:.1f})" for c in parts[:limit])
        return text + (f"; +{len(parts) - limit}" if len(parts) > limit else "")

    # --- Listen ----------------------------------------------------------------------------
    def _build(self, key: str, beta_energy: str) -> tuple[list[float], list[tuple[Any, str | None]]]:
        db = self.db
        items: list[tuple[float, Any, str | None]] = []
        if key in ("gamma", "xray", "annihilation"):
            for x in db._emissions("gamma")[3]:
                rad = x.fields.get("radiation")
                kind = ("annihilation" if rad == "ANN" else
                        "xray" if isinstance(rad, str) and rad.startswith("X") else "gamma")
                if kind == key:
                    items.append((x.energy_kev, x, x.nuclide))
        elif key == "alpha":
            items = [(x.energy_kev, x, x.nuclide) for x in db._emissions("alpha")[3]]
        elif key in ("beta-", "beta+"):
            plus = key == "beta+"
            for x in db._emissions("beta")[3]:
                typ = str(x.fields.get("type") or x.fields.get("decay_mode") or "")
                if typ.startswith(("B+", "EC", "e+")) == plus:
                    items.append((energy_of(x, key, beta_energy), x, x.nuclide))
            if beta_energy == "mean":
                items = [t for t in items if isinstance(t[1].fields.get("mean_energy_kev"), (int, float))]
        elif key in ("ce", "auger"):
            typ = "CE" if key == "ce" else "AU"
            items = [(x.energy_kev, x, x.nuclide) for x in db._emissions("electron")[3]
                     if x.fields.get("type") == typ]
        elif key == "prompt":
            # Kern einer Prompt-Linie = Target (dort findet der Einfang statt)
            items = [(x.energy_kev, x, x.target) for x in db._prompt()[1]]
        elif key == "activation":
            # Kern einer Aktivierungslinie = Produkt (es zerfällt), sonst Target
            items = [(x.energy_kev, x, x.product or x.target) for x in db.activation_gammas()]
        items.sort(key=lambda t: t[0])
        return [t[0] for t in items], [(t[1], t[2]) for t in items]

    def index(self, key: str, beta_energy: str = "endpoint"):
        k = (key, beta_energy if key.startswith("beta") else "")
        if k not in self._index:
            self._index[k] = self._build(key, beta_energy)
        return self._index[k]

    def count(self, key: str) -> int:
        """Anzahl Linien einer Liste (Escape-Peaks: Gammalinien über 1022 keV)."""
        if key == "escape":
            return sum(1 for e in self.index("gamma")[0] if e > PAIR_THRESHOLD_KEV)
        if key == "special":
            return sum(1 for s in self.db.special_lines() if s.energy_kev is not None)
        return len(self.index(key)[0])

    # --- Gruppen ---------------------------------------------------------------------------
    def chain_nuclides(self, root: str) -> frozenset[str]:
        """Alle Nuklide der Zerfallskette ab ``root`` (leer, wenn unbekannt)."""
        try:
            root = names.normalize(root)
        except ValueError:
            return frozenset()
        key = "chain:" + root
        if key not in self._groups:
            try:
                self._groups[key] = frozenset(series.members(self.db, root))
            except (KeyError, ValueError):
                self._groups[key] = frozenset()
        return self._groups[key]

    def group(self, name: str) -> frozenset[str]:
        """Nuklide einer festen Gruppe (GROUPS)."""
        if name in CHAIN_GROUPS:
            return self.chain_nuclides(CHAIN_GROUPS[name])
        if name == NATURAL:
            out: set[str] = set(PRIMORDIAL) | set(COSMOGENIC)
            for root in ("U-238", "U-235", "Th-232"):
                out |= self.chain_nuclides(root)
            return frozenset(out)
        if name in STATIC_GROUPS:
            return frozenset(STATIC_GROUPS[name])
        raise KeyError(name)

    # --- Filter ----------------------------------------------------------------------------
    def nuclide_filter(self, q: Query) -> Callable[[str | None], bool]:
        """Prüffunktion für den Kern einer Linie (mit Zwischenspeicher)."""
        from .plotting.data import decay_category      # Standardbibliothek
        db = self.db
        nucs = db._nuclide_map()
        cache: dict[str | None, bool] = {}
        needs = q.needs_nuclide

        def in_range(v, rng) -> bool:
            lo, hi = rng
            if lo is None and hi is None:
                return True
            if v is None:
                return False
            return (lo is None or v >= lo) and (hi is None or v <= hi)

        def ok(name: str | None) -> bool:
            if q.group_nuclides is not None and (name in q.group_nuclides) == q.group_exclude:
                return False
            n = None if name is None else nucs.get(name)
            if n is None:
                return not needs
            hl = self.supported_half_life(n.name) if q.half_life_parents else n.half_life_s
            if not (in_range(hl, q.half_life_s) and in_range(n.a, q.a) and in_range(n.z, q.z)
                    and in_range(n.n, q.n)):
                return False
            if q.state == "ground" and n.isomer:
                return False
            if q.state == "isomer" and not n.isomer:
                return False
            if q.decay:
                cats = {decay_category(m.mode) for m in db.decay_modes(n.name) if not m.informational}
                if not cats & set(q.decay):
                    return False
            for f, lo, hi in q.extra:
                if not _extra_ok(db, n, f, lo, hi, in_range):
                    return False
            return True

        def check(name: str | None) -> bool:
            if name not in cache:
                cache[name] = ok(name)
            return cache[name]
        return check

    @staticmethod
    def line_ok(q: Query, line: Any) -> bool:
        if hasattr(line, "intensity"):
            it = line.intensity
            if it is None:
                if q.hide_unknown_intensity:
                    return False
            else:
                if q.min_intensity is not None and it < q.min_intensity:
                    return False
                if q.max_intensity is not None and it > q.max_intensity:
                    return False
        if q.max_energy_unc_kev is not None:
            u = getattr(line, "energy_kev_unc", None)
            if u is not None and u > q.max_energy_unc_kev:
                return False
        return True

    # --- Suche -----------------------------------------------------------------------------
    def search(self, q: Query) -> list[Hit]:
        """Treffer für alle Energien; sortiert nach erklärten Peaks, dann Bewertung."""
        nuc_ok = self.nuclide_filter(q)
        user_nucs: set[str] = set()
        if q.user_only and self.db.user is not None:
            user_nucs = set(self.db.user.nuclide_names())
        width = q.width_kev
        hits: list[Hit] = []

        def weight(d: float) -> float:
            return 1.0 if math.isinf(width) else math.exp(-0.5 * (d / width) ** 2)

        def base_of(key: str, line: Any) -> float:
            if key in SEPARATE_LISTS:
                s = getattr(line, "sigma_partial_b", None)
                return UNKNOWN_INTENSITY if s is None else s / (s + 1.0)
            it = getattr(line, "intensity", None)
            if it is None:
                return UNKNOWN_INTENSITY
            return it / 2.0 if key == "annihilation" else min(it, 1.0)

        def accept(line: Any, nuc: str | None) -> bool:
            if q.user_only and not (getattr(line, "user", False) or nuc in user_nucs):
                return False
            return self.line_ok(q, line) and nuc_ok(nuc)

        for e in q.energies:
            lo, hi = q.window(e)
            center = (lo + hi) / 2 if q.mode == "range" else e
            for key in LISTS:
                if key not in q.lists or key in ("escape", "special"):
                    continue
                energies, entries = self.index(key, q.beta_energy)
                kind = key if key in SEPARATE_LISTS else "decay"
                for x, nuc in entries[bisect.bisect_left(energies, lo):bisect.bisect_right(energies, hi)]:
                    if accept(x, nuc):
                        pos = energy_of(x, key, q.beta_energy)
                        d = center - pos
                        hits.append(Hit(e, key, kind, pos, d, x, base_of(key, x) * weight(d), nuc))
            if "escape" in q.lists:
                energies, entries = self.index("gamma")
                for kind, off in (("single_escape", ELECTRON_MASS_KEV), ("double_escape", PAIR_THRESHOLD_KEV)):
                    a, b = bisect.bisect_left(energies, lo + off), bisect.bisect_right(energies, hi + off)
                    for x, nuc in entries[a:b]:
                        if x.energy_kev > PAIR_THRESHOLD_KEV and accept(x, nuc):
                            pos = x.energy_kev - off
                            d = center - pos
                            hits.append(Hit(e, "escape", kind, pos, d, x,
                                            base_of("gamma", x) * ESCAPE_WEIGHT[kind] * weight(d), nuc))
            # Sonderlinien gehören zu keinem Kern: nur ohne Gruppe/„nur eigene“/Kernfilter
            if "special" in q.lists and q.group_nuclides is None and not q.user_only and not q.needs_nuclide:
                for s in self.db.special_lines():
                    if s.energy_kev is not None and lo <= s.energy_kev <= hi:
                        d = center - s.energy_kev
                        hits.append(Hit(e, "special", "special", s.energy_kev, d, s,
                                        SPECIAL_WEIGHT * weight(d), None))
        return rank(hits)

    # --- Gegenprobe ------------------------------------------------------------------------
    def strongest_lines(self, nuclide: str, key: str, *, n: int = 5, beta_energy: str = "endpoint",
                        exclude: Iterable[float] = (), tol_kev: float = 0.5) -> list[Any]:
        """Die ``n`` intensivsten Linien eines Nuklids in einer Liste, ohne die schon gefundenen."""
        if key == "escape":
            key = "gamma"
        if key == "special":
            return []
        ex = list(exclude)
        _e, entries = self.index(key, beta_energy)
        own = [x for x, nuc in entries if nuc == nuclide
               and all(abs(energy_of(x, key, beta_energy) - e) > tol_kev for e in ex)]
        own.sort(key=strength, reverse=True)
        return own[:n]

    def summarize(self, hits: Sequence[Hit], q: Query, *, others: int = 5) -> list[NuclideSummary]:
        """Treffer nach Nuklid gruppieren (Sonderlinien unter „—“), mit Gegenprobe je Liste."""
        by: dict[str, list[Hit]] = {}
        for h in hits:
            by.setdefault(h.nuclide or "—", []).append(h)
        tol = 0.5 if q.mode == "range" or math.isinf(q.tol_kev) else max(q.tol_kev, 0.5)
        out = []
        for nuc, hs in by.items():
            hs = sorted(hs, key=lambda h: (h.query_kev, -h.score))
            extra: list[tuple[str, Any]] = []
            if nuc != "—" and others > 0:
                seen = [h.energy_kev for h in hs] + list(q.energies)
                for key in dict.fromkeys(h.list_key for h in hs):
                    extra.extend((key, x) for x in self.strongest_lines(
                        nuc, key, n=others, beta_energy=q.beta_energy, exclude=seen, tol_kev=tol))
            best = max(hs, key=lambda h: h.nuclide_score)
            out.append(NuclideSummary(nuc, hs, best.peaks_explained, best.nuclide_score, extra))
        out.sort(key=lambda s: (s.nuclide == "—", -s.peaks_explained, -s.score, s.nuclide))
        return out


def _extra_ok(db: NucDB, n: Nuclide, f: Any, lo: Any, hi: Any, in_range) -> bool:
    try:
        v = f.get(db, n)
    except Exception:       # noqa: BLE001 – abgeleitete Größe für dieses Nuklid nicht berechenbar
        v = None
    if getattr(f, "categorical", False):
        return lo in (None, "") or (v is not None and str(v).casefold() == str(lo).casefold())
    if isinstance(v, bool):
        v = float(v)
    if not isinstance(v, (int, float)) or (isinstance(v, float) and math.isnan(v)):
        v = None
    return in_range(v, (lo, hi))


def rank(hits: list[Hit]) -> list[Hit]:
    """Nuklid-Bewertung eintragen (erklärte Peaks, Summe der besten Bewertung je Peak) und sortieren."""
    best: dict[tuple[str | None, float], float] = {}
    for h in hits:
        k = (h.nuclide, h.query_kev)
        best[k] = max(best.get(k, 0.0), h.score)
    count: dict[str | None, int] = {}
    total: dict[str | None, float] = {}
    for (nuc, _e), s in best.items():
        count[nuc] = count.get(nuc, 0) + 1
        total[nuc] = total.get(nuc, 0.0) + s
    out = [replace(h, peaks_explained=1, nuclide_score=h.score) if h.nuclide is None else
           replace(h, peaks_explained=count[h.nuclide], nuclide_score=total[h.nuclide]) for h in hits]
    out.sort(key=lambda h: (-h.peaks_explained, -h.score, abs(h.delta_kev)))
    return out
