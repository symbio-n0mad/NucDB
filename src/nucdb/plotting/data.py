"""Plot-Daten: Größen der Nuklide als Spalten, Presets, Export als CSV/gnuplot (nur Standardbibliothek).

Die Darstellung (matplotlib) steckt in :mod:`nucdb.plotting.render`; hier wird nur ausgewählt und
berechnet, damit Skripte und Tests ohne matplotlib auskommen::

    from nucdb import NucDB
    from nucdb.plotting import PRESETS, collect, write_table
    data = collect(NucDB(), PRESETS["ba"].spec)
    write_table(data, "ba.dat")          # gnuplot: plot "ba.dat" using 5:6
"""

from __future__ import annotations

import bisect
import csv
import math
import zlib
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Iterable

from .. import elements
from ..db import NucDB
from ..models import Nuclide
from ..names import canonical_name
from ..physics import HYDROGEN_MASS_EXCESS_KEV, NEUTRON_MASS_EXCESS_KEV
from .formula import Expression, FormulaError, compile_expression

#: Magische Zahlen (abgeschlossene Schalen) für Hilfslinien in der Nuklidkarte
MAGIC_NUMBERS = (2, 8, 20, 28, 50, 82, 126)

# ----------------------------------------------------------------------------------------------
# Zerfallsart als Kategorie (Einfärbung der Nuklidkarte)
# ----------------------------------------------------------------------------------------------
#: Kategorien in Legendenreihenfolge mit Farbe
DECAY_CATEGORIES: dict[str, str] = {
    "stabil": "#000000",
    "β⁻": "#3b7dd8",
    "β⁺/EC": "#e0463e",
    "α": "#f5d127",
    "SF": "#2fa84f",
    "p": "#f28e2b",
    "n": "#8e5fd0",
    "IT": "#5fc7c7",
    "andere": "#8c564b",
    "unbekannt": "#cfcfcf",
}


def decay_category(mode: str | None) -> str:
    """Zerfallsart (Kürzel aus `decay_modes`, z. B. ``B-n``) → Kategorie für die Einfärbung."""
    m = (mode or "").strip()
    if not m:
        return "unbekannt"
    if m.startswith(("B-", "2B-")):
        return "β⁻"
    if m.startswith(("B+", "EC", "2B+", "2EC", "e+")):
        return "β⁺/EC"
    if m == "A":
        return "α"
    if m == "SF":
        return "SF"
    if m == "IT":
        return "IT"
    if m in ("p", "2p", "3p"):
        return "p"
    if m in ("n", "2n", "3n"):
        return "n"
    return "andere"


def main_decay(db: NucDB, n: Nuclide) -> str:
    """Kategorie der Hauptzerfallsart (größtes Verzweigungsverhältnis); „stabil“ bei stabilen Nukliden."""
    if n.stable:
        return "stabil"
    modes = db.decay_modes(n.name)
    if not modes:
        return "unbekannt"
    return decay_category(max(modes, key=lambda d: d.branching or 0.0).mode)


def has_decay(db: NucDB, n: Nuclide, category: str) -> bool:
    """Hat das Nuklid eine Zerfallsart der Kategorie (auch mit unbekanntem Anteil)?"""
    return any(not m.informational and decay_category(m.mode) == category for m in db.decay_modes(n.name))


def decay_share(db: NucDB, n: Nuclide, category: str) -> float | None:
    """Anteil (0–1) der Zerfälle in der Kategorie, z. B. α. Summe der wirksamen Verzweigungen, damit
    Teilzweige (β⁻n neben β⁻) nicht doppelt zählen. ``None``: stabil, keine Zerfallsdaten oder Anteil
    unbekannt; 0: zerfällt nur anders."""
    if n.stable:
        return None
    modes = [m for m in db.decay_modes(n.name) if not m.informational]
    if not modes:
        return None
    total, unknown = 0.0, False
    for m in modes:
        if decay_category(m.mode) != category:
            continue
        b = m.effective_branching if m.effective_branching is not None else m.branching
        if b is None:
            unknown = True
        else:
            total += b
    return None if unknown and total == 0 else total


#: Klassen gerade/ungerade (erster Buchstabe Z, zweiter N), Reihenfolge der Legende
EVEN_ODD = {"gg": "Z gerade, N gerade", "gu": "Z gerade, N ungerade", "ug": "Z ungerade, N gerade",
            "uu": "Z ungerade, N ungerade"}


def is_magic(v: int) -> bool:
    """Ist die Zahl magisch (abgeschlossene Schale, :data:``MAGIC_NUMBERS``)?"""
    return v in MAGIC_NUMBERS


def doubly_magic(n: Nuclide) -> bool:
    """Z und N beide magisch (z. B. He-4, O-16, Ca-40, Ca-48, Sn-132, Pb-208)."""
    return is_magic(n.z) and is_magic(n.n)


def even_odd(n: Nuclide) -> str:
    return ("g" if n.z % 2 == 0 else "u") + ("g" if n.n % 2 == 0 else "u")


def _mass_excess(db: NucDB, z: int, a: int) -> float | None:
    """Massenexzess (keV) des Grundzustands (Z, A); Neutron als Konstante."""
    if z < 0 or a < 1 or a < z:
        return None
    if (z, a) == (0, 1):
        return NEUTRON_MASS_EXCESS_KEV
    if z == 0 or z > elements.MAX_Z:
        return None
    name = canonical_name(z, a)
    if not db.has_nuclide(name):
        return None
    v = db.nuclide(name).value("mass_excess_kev")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def separation_energy(db: NucDB, n: Nuclide, dz: int, dn: int) -> float | None:
    """Separationsenergie in keV für das Abtrennen von ``dz`` Protonen und ``dn`` Neutronen, aus den
    Massenexzessen: S = Δ(Rest) + dz·Δ(¹H) + dn·Δ(n) − Δ(Nuklid)."""
    own = n.value("mass_excess_kev")
    if isinstance(own, bool) or not isinstance(own, (int, float)):
        return None
    rest = _mass_excess(db, n.z - dz, n.a - dz - dn)
    if rest is None:
        return None
    return rest + dz * HYDROGEN_MASS_EXCESS_KEV + dn * NEUTRON_MASS_EXCESS_KEV - own


# ----------------------------------------------------------------------------------------------
# Spalten (Größen, die sich auf eine Achse oder als Farbe legen lassen)
# ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Field:
    """Eine plotbare Größe. ``quantity`` = zugrunde liegende Größe der Datenbank (für die Quellenangabe)."""
    key: str
    label: str
    get: Callable[[NucDB, Nuclide], Any] = field(repr=False, compare=False)
    unit: str = ""
    categorical: bool = False
    integer: bool = False
    quantity: str | None = None
    log: bool = False              # logarithmische Achse empfohlen
    uses_decay: bool = False       # beruht auf Zerfallsarten (deren Quellen nennen)
    group: str = ""                # Gruppe in der Auswahlliste (GROUPS)
    depends: tuple[str, ...] = ()  # Formel: benutzte Größen (für die Quellenangabe)
    formula: str | None = None     # Formel: Ausdruck

    @property
    def title(self) -> str:
        return f"{self.label} ({self.unit})" if self.unit else self.label


def _scaled(quantity: str, divisor: float = 1.0) -> Callable[[NucDB, Nuclide], Any]:
    # Teilen statt mit 1e-3 malnehmen: 1112.2831 / 1000 ergibt 1.1122831 ohne Rundungsrauschen
    def get(_db: NucDB, n: Nuclide) -> Any:
        v = n.value(quantity)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        return v / divisor if divisor != 1.0 else v
    return get


def _half_life(_db: NucDB, n: Nuclide) -> float | None:
    t = n.value("half_life_s")          # stabile Nuklide ohne Wert: keine Zahl (statt ∞)
    return t if isinstance(t, (int, float)) else None


def _share(category: str) -> Callable[[NucDB, Nuclide], Any]:
    def get(db: NucDB, n: Nuclide) -> Any:
        b = decay_share(db, n, category)
        return None if b is None else 100.0 * b
    return get


def _partial_half_life(category: str) -> Callable[[NucDB, Nuclide], Any]:
    """T½ / Anteil: Halbwertszeit, die das Nuklid hätte, wenn es nur so zerfiele."""
    def get(db: NucDB, n: Nuclide) -> Any:
        t = _half_life(db, n)
        b = decay_share(db, n, category) if t is not None else None
        return t / b if b else None
    return get


def _q_alpha_mev(n: Nuclide) -> float | None:
    q = n.value("q_alpha_kev")
    if isinstance(q, bool) or not isinstance(q, (int, float)) or q <= 0:
        return None
    return q / 1000.0


def _separation(dz: int, dn: int) -> Callable[[NucDB, Nuclide], Any]:
    def get(db: NucDB, n: Nuclide) -> Any:
        s = separation_energy(db, n, dz, dn)
        return None if s is None else s / 1000.0
    return get


def _lg_half_life(db: NucDB, n: Nuclide) -> float | None:
    t = _half_life(db, n)
    return math.log10(t) if t and t > 0 else None


def _decay_constant(db: NucDB, n: Nuclide) -> float | None:
    t = _half_life(db, n)
    return math.log(2) / t if t and t > 0 else None


def _inv_sqrt_q_alpha(_db: NucDB, n: Nuclide) -> float | None:
    q = _q_alpha_mev(n)
    return q ** -0.5 if q else None


def _z_over_sqrt_q_alpha(_db: NucDB, n: Nuclide) -> float | None:
    q = _q_alpha_mev(n)
    return n.z * q ** -0.5 if q else None


_SQRT_MEV = "MeV⁻¹ᐟ²"

_BUILTIN: list[Field] = [
    Field("z", "Protonenzahl Z", lambda _d, n: n.z, integer=True),
    Field("n", "Neutronenzahl N", lambda _d, n: n.n, integer=True),
    Field("a", "Massenzahl A", lambda _d, n: n.a, integer=True),
    Field("n_minus_z", "Neutronenüberschuss N − Z", lambda _d, n: n.n - n.z, integer=True),
    Field("z_minus_n", "Protonenüberschuss Z − N", lambda _d, n: n.z - n.n, integer=True),
    Field("n_over_z", "N/Z", lambda _d, n: n.n / n.z if n.z else None),
    Field("isomer", "Isomerzustand", lambda _d, n: n.isomer, integer=True),
    Field("stable", "Stabil (1 = ja, 0 = nein)", lambda _d, n: int(n.stable), integer=True),
    Field("z_magic", "Z magisch (1 = ja, 0 = nein)", lambda _d, n: int(is_magic(n.z)), integer=True),
    Field("n_magic", "N magisch (1 = ja, 0 = nein)", lambda _d, n: int(is_magic(n.n)), integer=True),
    Field("a_magic", "A magisch (1 = ja, 0 = nein)", lambda _d, n: int(is_magic(n.a)), integer=True),
    Field("doubly_magic", "Doppelt magisch (Z und N, 1 = ja)", lambda _d, n: int(doubly_magic(n)), integer=True),
    Field("even_odd", "Gerade/ungerade (Z, N)", lambda _d, n: even_odd(n), categorical=True),
    Field("b_a_mev", "Bindungsenergie pro Nukleon B/A", _scaled("binding_energy_per_nucleon_kev", 1000.0), "MeV",
          quantity="binding_energy_per_nucleon_kev"),
    Field("mass_excess_mev", "Massenexzess", _scaled("mass_excess_kev", 1000.0), "MeV", quantity="mass_excess_kev"),
    Field("half_life_s", "Halbwertszeit", _half_life, "s", quantity="half_life_s", log=True),
    Field("lg_half_life", "lg(T½/s)", _lg_half_life, quantity="half_life_s"),
    Field("decay_constant", "Zerfallskonstante λ", _decay_constant, "1/s", quantity="half_life_s", log=True),
    Field("branch_alpha", "α-Anteil", _share("α"), "%", uses_decay=True),
    Field("branch_beta_minus", "β⁻-Anteil", _share("β⁻"), "%", uses_decay=True),
    Field("branch_beta_plus", "β⁺/EC-Anteil", _share("β⁺/EC"), "%", uses_decay=True),
    Field("branch_sf", "SF-Anteil (Spontanspaltung)", _share("SF"), "%", uses_decay=True),
    Field("half_life_alpha_s", "Partielle Halbwertszeit α", _partial_half_life("α"), "s",
          quantity="half_life_s", log=True, uses_decay=True),
    Field("half_life_beta_minus_s", "Partielle Halbwertszeit β⁻", _partial_half_life("β⁻"), "s",
          quantity="half_life_s", log=True, uses_decay=True),
    Field("half_life_beta_plus_s", "Partielle Halbwertszeit β⁺/EC", _partial_half_life("β⁺/EC"), "s",
          quantity="half_life_s", log=True, uses_decay=True),
    Field("half_life_sf_s", "Partielle Halbwertszeit SF", _partial_half_life("SF"), "s",
          quantity="half_life_s", log=True, uses_decay=True),
    Field("q_alpha_mev", "Q-Wert α (nur Qα > 0)", lambda _d, n: _q_alpha_mev(n), "MeV", quantity="q_alpha_kev"),
    Field("inv_sqrt_q_alpha", "1/√Qα", _inv_sqrt_q_alpha, _SQRT_MEV, quantity="q_alpha_kev"),
    Field("z_over_sqrt_q_alpha", "Z/√Qα", _z_over_sqrt_q_alpha, _SQRT_MEV, quantity="q_alpha_kev"),
    Field("s_n_mev", "Neutronen-Separationsenergie Sₙ", _separation(0, 1), "MeV", quantity="mass_excess_kev"),
    Field("s_2n_mev", "Zwei-Neutronen-Separationsenergie S₂ₙ", _separation(0, 2), "MeV",
          quantity="mass_excess_kev"),
    Field("s_p_mev", "Protonen-Separationsenergie Sₚ", _separation(1, 0), "MeV", quantity="mass_excess_kev"),
    Field("s_2p_mev", "Zwei-Protonen-Separationsenergie S₂ₚ", _separation(2, 0), "MeV",
          quantity="mass_excess_kev"),
    # stabile Nuklide (0 Bq/g) ohne Zahl, damit die logarithmische Achse funktioniert
    Field("specific_activity", "Spezifische Aktivität (reines Nuklid)",
          lambda _d, n: n.specific_activity() or None, "Bq/g", quantity="half_life_s", log=True),
    Field("decay", "Hauptzerfallsart", main_decay, categorical=True),
]


#: Gruppen der Auswahlliste in Reihenfolge
GROUPS = ("Kern", "Massen und Energien", "Zerfall", "Neutronen", "Weitere", "Eigene Formeln", "Ausdrücke")
_GROUP_OF = {
    **dict.fromkeys(("z", "n", "a", "n_minus_z", "z_minus_n", "n_over_z", "isomer", "stable", "even_odd",
                     "z_magic", "n_magic", "a_magic", "doubly_magic",
                     "abundance_percent", "level_energy_kev"), "Kern"),
    **dict.fromkeys(("b_a_mev", "mass_excess_mev", "q_alpha_mev", "inv_sqrt_q_alpha", "z_over_sqrt_q_alpha",
                     "s_n_mev", "s_2n_mev", "s_p_mev", "s_2p_mev", "mass_u", "mass_excess_kev",
                     "binding_energy_per_nucleon_kev", "q_alpha_kev", "q_beta_minus_kev", "q_ec_kev"),
                    "Massen und Energien"),
    **dict.fromkeys(("half_life_s", "lg_half_life", "decay_constant", "specific_activity", "decay"), "Zerfall"),
    **dict.fromkeys(("sigma_capture_b", "resonance_integral_b"), "Neutronen"),
}


def _group_of(key: str) -> str:
    if key in _GROUP_OF:
        return _GROUP_OF[key]
    if key.startswith(("branch_", "half_life_")):
        return "Zerfall"
    if key.endswith("_b"):
        return "Neutronen"
    if key.endswith(("_kev", "_mev", "_u")):
        return "Massen und Energien"
    return "Weitere"


def fields(db: NucDB, formulas: Iterable[Any] = ()) -> dict[str, Field]:
    """Alle plotbaren Größen: feste Spalten, jede Zahlengröße aus ``quantities.json`` (Basiseinheit) und
    die eigenen Formeln (Objekte mit ``key, expr, label, unit, log``, z. B. :class:``nucdb.plotting.store.Formula``).
    Ungültige Formeln fehlen; :func:``formula_errors`` nennt den Grund."""
    res = {f.key: f for f in _BUILTIN}
    for q, info in sorted(db.quantities().items()):
        if q in res or info.get("dtype") not in ("real", "integer", "int"):
            continue
        res[q] = Field(q, info.get("description") or q, _scaled(q), info.get("unit") or "", quantity=q,
                       integer=info.get("dtype") != "real",
                       log=q.endswith(("_b", "_s")))
    res = {k: replace(f, group=_group_of(k)) for k, f in res.items()}
    res.update(_formula_fields(res, formulas)[0])
    return res


def _formula_fields(base: dict[str, Field], formulas: Iterable[Any]) -> tuple[dict[str, Field], dict[str, str]]:
    """Formeln übersetzen; eine Formel darf frühere Formeln benutzen (in beliebiger Reihenfolge, ohne Kreise)."""
    known = dict(base)
    out: dict[str, Field] = {}
    errors: dict[str, str] = {}
    pending = list(formulas)
    for fm in pending:
        if fm.key in base:
            errors[fm.key] = f"Name {fm.key} ist schon eine eingebaute Größe"
        elif not str(fm.key).isidentifier():
            errors[fm.key] = f"Name {fm.key!r} ist kein gültiger Bezeichner (Buchstaben, Ziffern, _)"
    pending = [fm for fm in pending if fm.key not in errors]
    while pending:
        rest = []
        for fm in pending:
            try:
                f = formula_field(fm.expr, known, key=fm.key, label=fm.label or fm.key, unit=fm.unit or "",
                                  log=bool(fm.log), group="Eigene Formeln")
            except FormulaError as e:
                rest.append((fm, str(e)))
                continue
            known[fm.key] = out[fm.key] = f
        if len(rest) == len(pending):
            errors.update({fm.key: msg for fm, msg in rest})
            break
        pending = [fm for fm, _msg in rest]
    return out, errors


def formula_errors(db: NucDB, formulas: Iterable[Any]) -> dict[str, str]:
    """Fehler je Formel (Schlüssel → Meldung); leer, wenn alle Formeln gültig sind."""
    base = {k: f for k, f in fields(db).items()}
    return _formula_fields(base, formulas)[1]


def formula_field(text: str, known: dict[str, Field], *, key: str | None = None, label: str | None = None,
                  unit: str = "", log: bool = False, group: str = "Ausdrücke") -> Field:
    """Größe aus einem Ausdruck über die Größen in ``known`` (wirft :class:``FormulaError``)."""
    expr: Expression = compile_expression(text, known)
    used = [known[k] for k in expr.names]

    def get(db: NucDB, n: Nuclide) -> Any:
        return expr({f.key: f.get(db, n) for f in used})

    return Field(key or expr.text, label or expr.text, get, unit, log=log, group=group,
                 depends=expr.names, formula=expr.text, uses_decay=any(f.uses_decay for f in used))


def resolve_field(fs: dict[str, Field], key: str) -> Field:
    """Größe nach Schlüssel oder, falls es keiner ist, als Ausdruck (z. B. ``z/sqrt(q_alpha_mev)``)."""
    if key in fs:
        return fs[key]
    try:
        return formula_field(key, fs)
    except FormulaError as e:
        if key.isidentifier():
            msg = str(e)
            if msg.lower().startswith("unbekannte größe"):           # Meldung nicht doppelt
                raise KeyError(msg[:1].upper() + msg[1:]) from None
            raise KeyError(f"Unbekannte Größe: {key} ({e})") from None
        raise KeyError(f"Ausdruck {key!r}: {e}") from None


# ----------------------------------------------------------------------------------------------
# Plotbeschreibung und Presets
# ----------------------------------------------------------------------------------------------
STATES = {"ground": "nur Grundzustände", "all": "alle Zustände", "isomers": "nur Isomere"}
#: Darstellungsarten
KINDS = {"scatter": "Punkte", "grid": "Raster (Nuklidkarte)", "hist": "Histogramm"}
#: Streuung der Punkte auf einer Kategorie-Achse (± Anteil des Abstands), damit sie sich nicht verdecken
JITTER = 0.3


def category_order(key: str, values: Iterable[Any]) -> list[str]:
    """Reihenfolge der Kategorien: Zerfallsarten und gerade/ungerade fest, sonst alphabetisch."""
    present = {str(v) for v in values if v is not None}
    if key == "decay":
        return [k for k in DECAY_CATEGORIES if k in present] + sorted(present - set(DECAY_CATEGORIES))
    if key == "even_odd":
        return [k for k in EVEN_ODD if k in present] + sorted(present - set(EVEN_ODD))
    return sorted(present)


def _jitter(name: str) -> float:
    """Feste (vom Namen abhängige) Verschiebung in [−JITTER, JITTER]: gleiche Lage bei jedem Zeichnen."""
    return (zlib.crc32(name.encode()) / 0xFFFFFFFF * 2 - 1) * JITTER
#: Filter "hat Zerfallsart" (Kategorien wie bei der Einfärbung)
DECAY_FILTERS = [k for k in DECAY_CATEGORIES if k not in ("stabil", "unbekannt")]
#: Linien zwischen Nukliden mit gleichem Z, N oder A
CONNECT = {"z": "Isotope (gleiches Z)", "n": "Isotone (gleiches N)", "a": "Isobare (gleiches A)",
           "magic": "magische Zahlen (Isotope mit magischem Z, Isotone mit magischem N)",
           "stable": "stabile Nuklide", "z_minus_n": "gleicher Protonenüberschuss Z − N",
           "n_minus_z": "gleicher Neutronenüberschuss N − Z", "n_over_z": "gleiches N/Z"}
#: Ausgleichsgerade über alle Punkte oder je Gruppe (Gruppen wie bei ``connect``)
FITS = {"all": "über alle Punkte", "groups": "je Gruppe"}

Range = tuple[int | None, int | None]


def parse_range(text: str | None) -> Range | None:
    """Bereich aus Text: ``82``, ``82-92`` (auch – oder ..), ``82-`` (ab 82), ``-92`` (bis 92); leer: ``None``."""
    t = (text or "").strip().replace("–", "-").replace("..", "-").replace(" ", "")
    if not t:
        return None
    try:
        if "-" not in t:
            v = int(t)
            return (v, v)
        lo, hi = t.split("-", 1)
        r = (int(lo) if lo else None, int(hi) if hi else None)
    except ValueError:
        raise ValueError(f"Bereich nicht lesbar: {text!r} (z. B. 82-92, 82-, -92)") from None
    if r[0] is not None and r[1] is not None and r[0] > r[1]:
        raise ValueError(f"Bereich verkehrt herum: {text!r}")
    return r


def format_range(r: Range | None) -> str:
    if r is None:
        return ""
    lo, hi = r
    if lo is not None and lo == hi:
        return str(lo)
    return f"{'' if lo is None else lo}–{'' if hi is None else hi}"


def _in_range(v: int, r: Range | None) -> bool:
    return r is None or ((r[0] is None or v >= r[0]) and (r[1] is None or v <= r[1]))


def group_keys(n: Nuclide, connect: str) -> list[Any]:
    """Gruppen, zu denen ein Nuklid beim Verbinden gehört (keine, eine oder – bei "magic" – zwei)."""
    if connect in ("z", "n", "a"):
        return [{"z": n.z, "n": n.n, "a": n.a}[connect]]
    if connect == "z_minus_n":
        return [n.z - n.n]
    if connect == "n_minus_z":
        return [n.n - n.z]
    if connect == "n_over_z":
        return [Fraction(n.n, n.z)] if n.z else []
    if connect == "stable":
        return [0] if n.stable else []
    if connect == "magic":
        return ([(0, n.z)] if is_magic(n.z) else []) + ([(1, n.n)] if is_magic(n.n) else [])
    raise KeyError(connect)


def group_key(n: Nuclide, connect: str) -> Any:
    """Erste Gruppe des Nuklids (None: gehört zu keiner)."""
    keys = group_keys(n, connect)
    return keys[0] if keys else None


def group_label(key: Any, connect: str) -> str:
    if connect == "z":
        return elements.symbol(key) if 0 < key <= elements.MAX_Z else f"Z = {key}"
    if connect == "magic":
        axis, m = key
        if axis == 0:
            return f"Z = {m}" + (f" ({elements.symbol(m)})" if 0 < m <= elements.MAX_Z else "")
        return f"N = {m}"
    if connect == "stable":
        return "stabil"
    if connect == "z_minus_n":
        return f"Z − N = {key}"
    if connect == "n_minus_z":
        return f"N − Z = {key}"
    if connect == "n_over_z":
        return f"N/Z = {key}"
    return f"{connect.upper()} = {key}"


@dataclass(frozen=True)
class PlotSpec:
    """Was geplottet wird. ``kind``: ``"scatter"`` (Punkte) oder ``"grid"`` (Kästchen je ganzzahliger
    Koordinate, z. B. Nuklidkarte N–Z). ``stable``: ``None`` alle, ``True`` nur stabile, ``False`` nur
    radioaktive."""
    x: str
    y: str
    color: str | None = None
    kind: str = "scatter"
    logx: bool = False
    logy: bool = False
    logc: bool = False
    states: str = "ground"
    stable: bool | None = None
    magic: bool = False
    title: str = ""
    decay: str | None = None           # nur Nuklide mit dieser Zerfallsart (DECAY_FILTERS)
    parity: str | None = None          # nur diese Klasse gerade/ungerade (EVEN_ODD)
    z_range: Range | None = None
    n_range: Range | None = None
    a_range: Range | None = None
    connect: str | None = None         # Linien je Gruppe (CONNECT)
    fit: str | None = None             # Ausgleichsgerade (FITS), in den geplotteten Koordinaten
    where: str | None = None           # Bedingung als Ausdruck, z. B. "q_alpha_kev > 0 and a % 4 == 0"
    bins: int | None = None            # Histogramm: Zahl der Klassen (None: automatisch)

    def selection(self) -> str:
        """Auswahl als Text (Bildvermerk, Kopf der Datendatei)."""
        parts = [STATES.get(self.states, self.states)]
        if self.stable is not None:
            parts.append("nur stabile" if self.stable else "nur radioaktive")
        if self.decay:
            parts.append(f"Zerfallsart {self.decay}")
        if self.parity:
            parts.append(self.parity)
        for key, r in (("Z", self.z_range), ("N", self.n_range), ("A", self.a_range)):
            if r is not None:
                parts.append(f"{key} {format_range(r)}")
        if self.where:
            parts.append(f"Bedingung {self.where}")
        return ", ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """Für JSON (eigene Vorlagen); Bereiche als Listen, Standardwerte weggelassen."""
        default = PlotSpec("", "")
        out: dict[str, Any] = {}
        for k in self.__dataclass_fields__:
            v = getattr(self, k)
            if k in ("x", "y") or v != getattr(default, k):
                out[k] = list(v) if isinstance(v, tuple) else v
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PlotSpec":
        """Gegenstück zu :meth:``to_dict``; unbekannte Schlüssel (neuere Versionen) werden ignoriert."""
        kw = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        for k in ("z_range", "n_range", "a_range"):
            if kw.get(k) is not None:
                kw[k] = tuple(kw[k])
        return cls(**kw)

    def with_(self, **kw) -> "PlotSpec":
        return replace(self, **kw)


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    spec: PlotSpec


PRESETS: dict[str, Preset] = {p.key: p for p in [
    Preset("ba", "Bindungsenergie pro Nukleon B/A gegen A",
           PlotSpec("a", "b_a_mev", "decay", title="Bindungsenergie pro Nukleon")),
    Preset("mass_excess", "Massenexzess gegen A",
           PlotSpec("a", "mass_excess_mev", "decay", title="Massenexzess")),
    Preset("chart_decay", "Nuklidkarte (N–Z) nach Zerfallsart",
           PlotSpec("n", "z", "decay", kind="grid", magic=True, title="Nuklidkarte nach Hauptzerfallsart")),
    Preset("chart_halflife", "Nuklidkarte (N–Z) nach Halbwertszeit",
           PlotSpec("n", "z", "half_life_s", kind="grid", logc=True, magic=True,
                    title="Nuklidkarte nach Halbwertszeit")),
    Preset("halflife", "Halbwertszeit gegen A",
           PlotSpec("a", "half_life_s", "decay", logy=True, stable=False, title="Halbwertszeiten")),
    Preset("abundance", "Natürliche Häufigkeit gegen A",
           PlotSpec("a", "abundance_percent", "z", title="Natürliche Isotopenhäufigkeit")),
    Preset("sigma", "Einfangquerschnitt σ gegen A",
           PlotSpec("a", "sigma_capture_b", "z", logy=True, title="Thermischer Neutroneneinfangquerschnitt")),
    Preset("sigma_n", "Einfangquerschnitt σ gegen N (gerade/ungerade)",
           PlotSpec("n", "sigma_capture_b", "even_odd", logy=True, magic=True,
                    title="Thermischer Neutroneneinfangquerschnitt gegen N")),
    Preset("geiger_nuttall", "Geiger-Nuttall: T½(α) gegen 1/√Qα je Element (gg-Kerne)",
           PlotSpec("inv_sqrt_q_alpha", "half_life_alpha_s", logy=True, decay="α", parity="gg",
                    z_range=(52, None), connect="z", fit="groups",
                    title="Geiger-Nuttall-Regel (gerade-gerade α-Strahler, Z ≥ 52)")),
    Preset("geiger_nuttall_z", "Geiger-Nuttall mit Z/√Qα (alle α-Strahler)",
           PlotSpec("z_over_sqrt_q_alpha", "half_life_alpha_s", "even_odd", logy=True, decay="α",
                    z_range=(52, None), fit="all", title="Partielle α-Halbwertszeit gegen Z/√Qα (Z ≥ 52)")),
    Preset("q_alpha", "Qα gegen A je Element",
           PlotSpec("a", "q_alpha_mev", "decay", connect="z", title="Q-Wert des α-Zerfalls")),
    Preset("halflife_nz", "Halbwertszeit gegen Neutronenüberschuss N − Z",
           PlotSpec("n_minus_z", "half_life_s", "decay", logy=True, stable=False,
                    title="Halbwertszeit gegen N − Z")),
    Preset("s2n", "Zwei-Neutronen-Separationsenergie S₂ₙ gegen N",
           PlotSpec("n", "s_2n_mev", connect="z", magic=True, title="S₂ₙ gegen N (Schalenabschlüsse)")),
    Preset("halflife_hist", "Verteilung der Halbwertszeiten (Histogramm nach Zerfallsart)",
           PlotSpec("half_life_s", "half_life_s", "decay", kind="hist", logx=True, stable=False,
                    title="Verteilung der Halbwertszeiten")),
    Preset("decay_count", "Anzahl Nuklide je Hauptzerfallsart (gerade/ungerade gestapelt)",
           PlotSpec("decay", "decay", "even_odd", kind="hist", title="Nuklide je Hauptzerfallsart")),
    Preset("halflife_by_decay", "Halbwertszeit je Hauptzerfallsart (Streifen)",
           PlotSpec("decay", "half_life_s", "even_odd", logy=True, stable=False,
                    title="Halbwertszeit je Hauptzerfallsart")),
]}


# ----------------------------------------------------------------------------------------------
# Daten sammeln
# ----------------------------------------------------------------------------------------------
@dataclass
class PlotData:
    """Ausgewählte Punkte. ``c`` ist leer, wenn nicht eingefärbt wird."""
    spec: PlotSpec
    x_field: Field
    y_field: Field
    c_field: Field | None
    names: list[str] = field(default_factory=list)
    nuclides: list[Nuclide] = field(default_factory=list, repr=False)
    x: list[Any] = field(default_factory=list)
    y: list[Any] = field(default_factory=list)
    c: list[Any] = field(default_factory=list)
    skipped: int = 0               # passende Nuklide ohne Wert (bzw. ≤ 0 bei log. Achse)
    sources: list[str] = field(default_factory=list)
    data_version: str = ""
    disabled_sources: tuple[str, ...] = ()  # vom Benutzer abgeschaltet
    fits: list["Fit"] = field(default_factory=list)
    x_categories: list[str] | None = None   # Kategorie-Achse: Namen; x ist dann Position (+ Streuung)
    y_categories: list[str] | None = None
    x_cat: list[str] | None = None          # Kategorie je Punkt (für Export und Anzeige)
    y_cat: list[str] | None = None

    def __len__(self) -> int:
        return len(self.names)

    def doubly_magic(self) -> list[int]:
        """Indizes der doppelt magischen Nuklide (Hervorhebung bei „Magische Zahlen“)."""
        return [i for i, n in enumerate(self.nuclides) if doubly_magic(n)]

    def index(self, name: str) -> int | None:
        try:
            return self.names.index(name)
        except ValueError:
            return None

    @property
    def credit(self) -> str:
        """Quellenvermerk (Pflicht laut DATA-LICENSE.md), z. B. für die Bildunterschrift."""
        notes = [", ".join(self.sources)] if self.sources else []
        if self.disabled_sources:
            notes.append("abgeschaltet: " + ", ".join(self.disabled_sources))
        return f"Daten: NucDB {self.data_version}" + (f" ({'; '.join(notes)})" if notes else "")


def _number(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def collect(db: NucDB, spec: PlotSpec, formulas: Iterable[Any] = ()) -> PlotData:
    """Nuklide nach ``spec`` auswählen und die Werte berechnen. Achsen und Farbe dürfen Schlüssel von
    Größen oder Ausdrücke sein; ``formulas``: eigene Formeln (siehe :func:``fields``)."""
    fs = fields(db, formulas)
    resolved = {key: resolve_field(fs, key) for key in (spec.x, spec.y, spec.color) if key is not None}
    where = None
    if spec.where and spec.where.strip():
        try:
            where = formula_field(spec.where, fs, label="Bedingung")
        except FormulaError as e:
            raise ValueError(f"Bedingung: {e}") from None
    if spec.states not in STATES:
        raise ValueError(f"states muss eines von {', '.join(STATES)} sein")
    fx, fy, fc = resolved[spec.x], resolved[spec.y], resolved[spec.color] if spec.color else None
    if spec.kind not in KINDS:
        raise ValueError(f"Darstellung muss eine von {', '.join(KINDS)} sein")
    hist = spec.kind == "hist"
    if hist:
        fy = fx                           # Histogramm: nur X zählt
    if spec.kind == "grid" and not (fx.integer and fy.integer):
        raise ValueError("Rasterdarstellung braucht ganzzahlige Achsen (z. B. N und Z)")
    if spec.decay is not None and spec.decay not in DECAY_FILTERS:
        raise ValueError(f"Zerfallsart muss eine von {', '.join(DECAY_FILTERS)} sein")
    if spec.parity is not None and spec.parity not in EVEN_ODD:
        raise ValueError(f"gerade/ungerade muss eines von {', '.join(EVEN_ODD)} sein")
    if spec.connect is not None and spec.connect not in CONNECT:
        raise ValueError(f"Verbinden: eines von {', '.join(CONNECT)}")
    if spec.fit is not None and spec.fit not in FITS:
        raise ValueError(f"Ausgleichsgerade: eines von {', '.join(FITS)}")
    data = PlotData(spec, fx, fy, fc, data_version=str(db.data_version or ""),
                    disabled_sources=db.disabled_sources)
    used_sources: set[str] = set()
    for n in db.nuclides():
        if spec.states == "ground" and n.isomer != 0 or spec.states == "isomers" and n.isomer == 0:
            continue
        if spec.stable is not None and n.stable != spec.stable:
            continue
        if not (_in_range(n.z, spec.z_range) and _in_range(n.n, spec.n_range) and _in_range(n.a, spec.a_range)):
            continue
        if spec.parity is not None and even_odd(n) != spec.parity:
            continue
        if spec.decay is not None and not has_decay(db, n, spec.decay):
            continue
        if where is not None and not where.get(db, n):
            continue
        x = _category(fx.get(db, n)) if fx.categorical else _number(fx.get(db, n))
        y = x if hist else _category(fy.get(db, n)) if fy.categorical else _number(fy.get(db, n))
        if x is None or y is None or (spec.logx and not fx.categorical and x <= 0) \
                or (spec.logy and not hist and not fy.categorical and y <= 0):
            data.skipped += 1
            continue
        c: Any = None
        if fc is not None:
            raw = fc.get(db, n)
            c = raw if fc.categorical else _number(raw)
            if c is not None and spec.logc and not fc.categorical and c <= 0:
                c = None
            data.c.append(c)              # None: Punkt ohne Farbwert (grau, stabile schwarz)
        data.names.append(n.name)
        data.nuclides.append(n)
        data.x.append(x)
        data.y.append(y)
        for f in (fx, fy, fc):
            if f is not None:
                _add_sources(db, n, f, fs, used_sources)
    data.sources = sorted(used_sources)
    if fx.categorical:
        _to_positions(data, "x", fx, jitter=not hist)
    if fy.categorical and not hist:
        _to_positions(data, "y", fy, jitter=True)
    if spec.fit and spec.kind == "scatter" and not (fx.categorical or fy.categorical):
        data.fits = fit_lines(data)             # auf Kategorie-Achsen gäbe es keine sinnvolle Gerade
    return data


def _category(v: Any) -> str | None:
    return None if v is None else str(v)


def _to_positions(data: PlotData, axis: str, f: Field, jitter: bool) -> None:
    """Kategorien einer Achse durch Positionen 0, 1, 2 … (mit fester Streuung) ersetzen."""
    cats = list(getattr(data, axis))
    order = category_order(f.key, cats)
    pos = {c: i for i, c in enumerate(order)}
    setattr(data, f"{axis}_categories", order)
    setattr(data, f"{axis}_cat", cats)
    setattr(data, axis, [pos[c] + (_jitter(n) if jitter else 0.0) for c, n in zip(cats, data.names)])


def _add_sources(db: NucDB, n: Nuclide, f: Field, fs: dict[str, Field], out: set[str]) -> None:
    if f.quantity:
        v = n.preferred(f.quantity)
        if v is not None and v.source:
            out.add(v.source)
    if (f.key == "decay" or f.uses_decay) and not n.stable:
        out.update(m.source for m in db.decay_modes(n.name) if m.source)
    for k in f.depends:
        if k in fs and fs[k] is not f:
            _add_sources(db, n, fs[k], fs, out)


# ----------------------------------------------------------------------------------------------
# Gruppen und Ausgleichsgeraden
# ----------------------------------------------------------------------------------------------
def groups(data: PlotData, connect: str | None = None) -> dict[Any, list[int]]:
    """Indizes der Punkte je Gruppe (z. B. gleiches Z, N oder A, siehe :data:``CONNECT``), innerhalb der
    Gruppe nach X (dann Y) sortiert. Ein Nuklid kann in keiner oder mehreren Gruppen stehen."""
    connect = connect or data.spec.connect
    if not connect:
        return {}
    res: dict[Any, list[int]] = {}
    for i, n in enumerate(data.nuclides):
        for k in group_keys(n, connect):
            res.setdefault(k, []).append(i)
    for idx in res.values():
        idx.sort(key=lambda i: (data.x[i], data.y[i]))
    return dict(sorted(res.items()))


@dataclass(frozen=True)
class Fit:
    """Gerade Y = slope·X + intercept in den geplotteten Koordinaten (X = lg x bei log. Achse)."""
    label: str                     # Gruppe, leer bei "über alle Punkte"
    slope: float
    intercept: float
    r2: float | None
    n: int
    x_min: float
    x_max: float
    logx: bool = False
    logy: bool = False

    def __call__(self, x: float) -> float:
        xx = math.log10(x) if self.logx else x
        y = self.slope * xx + self.intercept
        return 10.0 ** y if self.logy else y

    def formula(self, x: str = "x", y: str = "y") -> str:
        xs = f"lg {x}" if self.logx else x
        ys = f"lg {y}" if self.logy else y
        sign = "−" if self.intercept < 0 else "+"
        r2 = "" if self.r2 is None else f", R² = {self.r2:.4f}"
        return f"{ys} = {self.slope:.4g}·{xs} {sign} {abs(self.intercept):.4g}{r2} ({self.n} Punkte)"


def linear_fit(xs: list[float], ys: list[float]) -> tuple[float, float, float | None] | None:
    """Kleinste Quadrate: (Steigung, Achsenabschnitt, R²); None bei weniger als zwei verschiedenen X."""
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx
    return slope, my - slope * mx, (sxy * sxy / (sxx * syy) if syy else None)


def fit_lines(data: PlotData) -> list[Fit]:
    """Ausgleichsgeraden nach data.spec.fit; je Gruppe erst ab drei Punkten."""
    spec = data.spec
    if spec.fit == "groups" and spec.connect:
        sets = [(group_label(k, spec.connect), idx) for k, idx in groups(data).items() if len(idx) >= 3]
    else:
        sets = [("", list(range(len(data))))]
    res = []
    for label, idx in sets:
        if spec.logx or spec.logy:              # nicht positive Werte haben keinen Logarithmus
            idx = [i for i in idx if (not spec.logx or data.x[i] > 0) and (not spec.logy or data.y[i] > 0)]
        xs = [math.log10(data.x[i]) if spec.logx else data.x[i] for i in idx]
        ys = [math.log10(data.y[i]) if spec.logy else data.y[i] for i in idx]
        f = linear_fit(xs, ys)
        if f is None:
            continue
        res.append(Fit(label, f[0], f[1], f[2], len(idx), min(data.x[i] for i in idx),
                       max(data.x[i] for i in idx), spec.logx, spec.logy))
    return res


# ----------------------------------------------------------------------------------------------
# Export der Daten
# ----------------------------------------------------------------------------------------------
def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return repr(v) if isinstance(v, float) else str(v)


def table_columns(data: PlotData) -> list[tuple[str, str]]:
    """(Schlüssel, Überschrift) der exportierten Spalten."""
    cols = [("name", "Nuklid"), ("z", "Z"), ("n", "N"), ("a", "A")]
    for f in (data.x_field, data.y_field, data.c_field):
        if f is not None and f.key not in [k for k, _ in cols]:
            cols.append((f.key, f.title))
    return cols


def table_rows(data: PlotData) -> list[list[Any]]:
    keys = [k for k, _ in table_columns(data)]
    rows = []
    for i, n in enumerate(data.nuclides):
        vals = {"name": n.name, "z": n.z, "n": n.n, "a": n.a,
                data.x_field.key: data.x_cat[i] if data.x_cat else data.x[i],
                data.y_field.key: data.y_cat[i] if data.y_cat else data.y[i]}
        if data.c_field is not None:
            vals[data.c_field.key] = data.c[i]
        rows.append([vals.get(k) for k in keys])
    return rows


# ----------------------------------------------------------------------------------------------
# Histogramm
# ----------------------------------------------------------------------------------------------
@dataclass
class Histogram:
    """Klassen mit Anzahl je Farbkategorie. ``edges``: Klassengrenzen (n + 1 Werte); bei einer
    Kategorie-Achse liegen die Klassen bei 0, 1, 2 … mit Namen in ``labels``."""
    edges: list[float]
    labels: list[str] | None
    counts: dict[str, list[int]]          # Farbkategorie ("" ohne Einfärbung) → Anzahl je Klasse

    @property
    def total(self) -> list[int]:
        return [sum(c) for c in zip(*self.counts.values())] if self.counts else []


MAX_BINS = 500


def histogram(data: PlotData) -> Histogram:
    """Klassen für die X-Werte: Kategorien einzeln, ganze Zahlen je Wert (bis 400 Werte Spannweite),
    sonst ``spec.bins`` bzw. automatisch nach Freedman–Diaconis (bei log. Achse über lg x)."""
    spec = data.spec
    xs = list(data.x)
    labels = None
    if data.x_categories is not None:
        labels = list(data.x_categories)
        edges = [i - 0.5 for i in range(len(labels) + 1)]
    elif not xs:
        edges = [0.0, 1.0]
    elif data.x_field.integer and not spec.logx and not spec.bins and max(xs) - min(xs) <= 400:
        edges = [v - 0.5 for v in range(int(min(xs)), int(max(xs)) + 2)]
    else:
        tv = [math.log10(v) for v in xs] if spec.logx else xs
        lo, hi = min(tv), max(tv)
        if hi == lo:
            lo, hi = lo - 0.5, hi + 0.5
        k = spec.bins or _auto_bins(tv)
        k = max(1, min(MAX_BINS, k))
        edges = [lo + (hi - lo) * i / k for i in range(k + 1)]
        if spec.logx:
            edges = [10.0 ** e for e in edges]
    nb = len(edges) - 1
    colored = data.c_field is not None and data.c_field.categorical
    keys = category_order(data.c_field.key, data.c) if colored else [""]
    if colored and any(c is None for c in data.c):
        keys.append("unbekannt" if "unbekannt" not in keys else "–")
    counts = {k: [0] * nb for k in keys}
    for i, x in enumerate(xs):
        b = min(max(bisect.bisect_right(edges, x) - 1, 0), nb - 1)
        key = (str(data.c[i]) if data.c[i] is not None else keys[-1]) if colored else ""
        counts[key][b] += 1
    return Histogram(edges, labels, counts)


def _auto_bins(values: list[float]) -> int:
    n = len(values)
    if n < 2:
        return 1
    v = sorted(values)
    iqr = v[(3 * (n - 1)) // 4] - v[(n - 1) // 4]
    span = v[-1] - v[0]
    if iqr <= 0 or span <= 0:
        return max(1, round(math.sqrt(n)))
    width = 2 * iqr / n ** (1 / 3)
    return max(5, min(200, math.ceil(span / width)))


def _write_histogram(data: PlotData, path: Path, fmt: str) -> Path:
    h = histogram(data)
    cats = [k for k in h.counts if k]
    head = (["kategorie"] if h.labels else ["von", "bis"]) + ["anzahl"] + cats
    rows = []
    for i, total in enumerate(h.total):
        first = [h.labels[i]] if h.labels else [h.edges[i], h.edges[i + 1]]
        rows.append(first + [total] + [h.counts[c][i] for c in cats])
    if fmt == "csv":
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            for r in rows:
                w.writerow([_fmt(v) for v in r])
        return path
    with path.open("w", encoding="utf-8") as fh:
        fh.write(f"# Histogramm: {data.x_field.title}\n# {data.credit}\n"
                 f"# Auswahl: {data.spec.selection()}; {len(data)} Nuklide\n")
        for i, k in enumerate(head, 1):
            fh.write(f"# Spalte {i}: {k}\n")
        fh.write("# " + " ".join(k.replace(" ", "_") for k in head) + "\n")
        for r in rows:
            fh.write(" ".join(str(v).replace(" ", "_") if isinstance(v, str) else _fmt(v) for v in r) + "\n")
    return path


def write_table(data: PlotData, path: str | Path, fmt: str | None = None) -> Path:
    """Daten schreiben: ``.csv`` (Komma, Kopfzeile) oder ``.dat``/``.txt`` (gnuplot: Leerraum, ``#``-Kopf).

    Fehlende Werte: leeres Feld (CSV) bzw. ``NaN`` (gnuplot).
    """
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".") or "csv").lower()
    if fmt not in ("csv", "dat", "txt", "gnuplot"):
        raise ValueError(f"Unbekanntes Datenformat: {fmt} (csv, dat)")
    if data.spec.kind == "hist":
        return _write_histogram(data, path, fmt)
    cols = table_columns(data)
    rows = table_rows(data)
    if fmt == "csv":
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow([k for k, _ in cols])
            for r in rows:
                w.writerow([_fmt(v) for v in r])
        return path
    with path.open("w", encoding="utf-8") as fh:
        title = data.spec.title or f"{data.y_field.label} gegen {data.x_field.label}"
        fh.write(f"# {title}\n# {data.credit}\n# Auswahl: {data.spec.selection()}; {len(data)} Nuklide\n")
        for f in data.fits:
            fh.write(f"# Ausgleichsgerade{' ' + f.label if f.label else ''}: "
                     f"{f.formula(data.x_field.key, data.y_field.key)}\n")
        for i, (k, t) in enumerate(cols, 1):
            fh.write(f"# Spalte {i}: {k} = {t}\n")
        fh.write("# " + " ".join(k.replace(" ", "") for k, _ in cols) + "\n")
        for r in rows:
            fh.write(" ".join("NaN" if v is None else str(v).replace(" ", "_") if isinstance(v, str) else _fmt(v)
                              for v in r) + "\n")
    return path
