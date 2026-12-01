"""Plot-Daten: Größen der Nuklide als Spalten, Presets, Export als CSV/gnuplot (nur Standardbibliothek).

Die Darstellung (matplotlib) steckt in :mod:`nucdb.plotting.render`; hier wird nur ausgewählt und
berechnet, damit Skripte und Tests ohne matplotlib auskommen::

    from nucdb import NucDB
    from nucdb.plotting import PRESETS, collect, write_table
    data = collect(NucDB(), PRESETS["ba"].spec)
    write_table(data, "ba.dat")          # gnuplot: plot "ba.dat" using 5:6
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from ..db import NucDB
from ..models import Nuclide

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


_BUILTIN: list[Field] = [
    Field("z", "Protonenzahl Z", lambda _d, n: n.z, integer=True),
    Field("n", "Neutronenzahl N", lambda _d, n: n.n, integer=True),
    Field("a", "Massenzahl A", lambda _d, n: n.a, integer=True),
    Field("n_minus_z", "Neutronenüberschuss N − Z", lambda _d, n: n.n - n.z, integer=True),
    Field("n_over_z", "N/Z", lambda _d, n: n.n / n.z if n.z else None),
    Field("isomer", "Isomerzustand", lambda _d, n: n.isomer, integer=True),
    Field("b_a_mev", "Bindungsenergie pro Nukleon B/A", _scaled("binding_energy_per_nucleon_kev", 1000.0), "MeV",
          quantity="binding_energy_per_nucleon_kev"),
    Field("mass_excess_mev", "Massenexzess", _scaled("mass_excess_kev", 1000.0), "MeV", quantity="mass_excess_kev"),
    Field("half_life_s", "Halbwertszeit", _half_life, "s", quantity="half_life_s", log=True),
    # stabile Nuklide (0 Bq/g) ohne Zahl, damit die logarithmische Achse funktioniert
    Field("specific_activity", "Spezifische Aktivität (reines Nuklid)",
          lambda _d, n: n.specific_activity() or None, "Bq/g", quantity="half_life_s", log=True),
    Field("decay", "Hauptzerfallsart", main_decay, categorical=True),
]


def fields(db: NucDB) -> dict[str, Field]:
    """Alle plotbaren Größen: feste Spalten plus jede Zahlengröße aus ``quantities.json`` (Basiseinheit)."""
    res = {f.key: f for f in _BUILTIN}
    for q, info in sorted(db.quantities().items()):
        if q in res or info.get("dtype") not in ("real", "integer", "int"):
            continue
        res[q] = Field(q, info.get("description") or q, _scaled(q), info.get("unit") or "", quantity=q,
                       integer=info.get("dtype") != "real",
                       log=q.endswith(("_b", "_s")))
    return res


# ----------------------------------------------------------------------------------------------
# Plotbeschreibung und Presets
# ----------------------------------------------------------------------------------------------
STATES = {"ground": "nur Grundzustände", "all": "alle Zustände", "isomers": "nur Isomere"}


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

    def __len__(self) -> int:
        return len(self.names)

    def index(self, name: str) -> int | None:
        try:
            return self.names.index(name)
        except ValueError:
            return None

    @property
    def credit(self) -> str:
        """Quellenvermerk (Daten CC BY 4.0), z. B. für die Bildunterschrift."""
        src = ", ".join(self.sources)
        return f"Daten: NucDB {self.data_version}" + (f" ({src})" if src else "")


def _number(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def collect(db: NucDB, spec: PlotSpec) -> PlotData:
    """Nuklide nach ``spec`` auswählen und die Werte berechnen."""
    fs = fields(db)
    for key in (spec.x, spec.y, spec.color):
        if key is not None and key not in fs:
            raise KeyError(f"Unbekannte Größe: {key} (verfügbar: {', '.join(fs)})")
    if spec.states not in STATES:
        raise ValueError(f"states muss eines von {', '.join(STATES)} sein")
    fx, fy, fc = fs[spec.x], fs[spec.y], fs[spec.color] if spec.color else None
    if spec.kind == "grid" and not (fx.integer and fy.integer):
        raise ValueError("Rasterdarstellung braucht ganzzahlige Achsen (z. B. N und Z)")
    data = PlotData(spec, fx, fy, fc, data_version=str(db.data_version or ""))
    used_sources: set[str] = set()
    for n in db.nuclides():
        if spec.states == "ground" and n.isomer != 0 or spec.states == "isomers" and n.isomer == 0:
            continue
        if spec.stable is not None and n.stable != spec.stable:
            continue
        x, y = _number(fx.get(db, n)), _number(fy.get(db, n))
        if x is None or y is None or (spec.logx and x <= 0) or (spec.logy and y <= 0):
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
            if f is None:
                continue
            if f.quantity:
                v = n.preferred(f.quantity)
                if v is not None and v.source:
                    used_sources.add(v.source)
            elif f.key == "decay" and not n.stable:
                used_sources.update(m.source for m in db.decay_modes(n.name) if m.source)
    data.sources = sorted(used_sources)
    return data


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
        vals = {"name": n.name, "z": n.z, "n": n.n, "a": n.a, data.x_field.key: data.x[i],
                data.y_field.key: data.y[i]}
        if data.c_field is not None:
            vals[data.c_field.key] = data.c[i]
        rows.append([vals.get(k) for k in keys])
    return rows


def write_table(data: PlotData, path: str | Path, fmt: str | None = None) -> Path:
    """Daten schreiben: ``.csv`` (Komma, Kopfzeile) oder ``.dat``/``.txt`` (gnuplot: Leerraum, ``#``-Kopf).

    Fehlende Werte: leeres Feld (CSV) bzw. ``NaN`` (gnuplot).
    """
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".") or "csv").lower()
    cols = table_columns(data)
    rows = table_rows(data)
    if fmt == "csv":
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow([k for k, _ in cols])
            for r in rows:
                w.writerow([_fmt(v) for v in r])
        return path
    if fmt not in ("dat", "txt", "gnuplot"):
        raise ValueError(f"Unbekanntes Datenformat: {fmt} (csv, dat)")
    with path.open("w", encoding="utf-8") as fh:
        title = data.spec.title or f"{data.y_field.label} gegen {data.x_field.label}"
        fh.write(f"# {title}\n# {data.credit}\n# Auswahl: {STATES[data.spec.states]}"
                 + ("" if data.spec.stable is None else ", nur stabile" if data.spec.stable else ", nur radioaktive")
                 + f"; {len(data)} Nuklide\n")
        for i, (k, t) in enumerate(cols, 1):
            fh.write(f"# Spalte {i}: {k} = {t}\n")
        fh.write("# " + " ".join(k for k, _ in cols) + "\n")
        for r in rows:
            fh.write(" ".join("NaN" if v is None else str(v).replace(" ", "_") if isinstance(v, str) else _fmt(v)
                              for v in r) + "\n")
    return path
