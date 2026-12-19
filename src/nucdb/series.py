"""Die vier Zerfallsreihen und Ketten mit allen Zerfallswegen (Standardbibliothek).

Nicht Teil der zugesagten Lese-API (wie :mod:`nucdb.peaksearch`). Grundlage für den Tab „Zerfallsreihen“
des Editors, die Gruppen der Peak-Suche und ``nucdb chain --all-paths``.

Zerfallswege in drei Stufen:

* **Hauptwege** (``MAIN``): Zweige der bevorzugten Quelle mit bekanntem Anteil, wie in ``db.chain()``.
* **Seltene Wege** (``RARE``): nachgewiesene Zweige, die nur eine andere Quelle nennt.
* **Vermutete Wege** (``SUSPECTED``): Zweige ohne bekannten Anteil.

Cluster-Emission, Spaltung und Doppel-Beta werden nicht weiterverfolgt, sondern als Marke am Mutternuklid
geführt (``Branch.marker``): sie führen in andere Reihen bzw. aus ihnen heraus. Innerhalb einer der vier
Reihen gilt das auch für Zweige, die die Massenzahl-Klasse A mod 4 verlassen (β⁻n von Tl-210).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import names
from .models import PRACTICALLY_STABLE_S, DecayMode

#: Anzeigename → Mutternuklid (Namen der Gruppen in der Peak-Suche, werden in Voreinstellungen gespeichert)
SERIES = {"U-238-Reihe": "U-238", "U-235-Reihe": "U-235", "Th-232-Reihe": "Th-232", "Np-237-Reihe": "Np-237"}

#: Stufen der Zerfallswege, in dieser Rangfolge
MAIN, RARE, SUSPECTED = "main", "rare", "suspected"
TIERS = (MAIN, RARE, SUSPECTED)
TIER_TEXT = {MAIN: "Hauptweg", RARE: "seltener Weg", SUSPECTED: "vermuteter Weg"}

#: Marken für Zweige, denen die Ansicht nicht folgt
CLUSTER, FISSION, DOUBLE_BETA, OTHER_SERIES = "cluster", "fission", "double_beta", "other_series"
MARKER_TEXT = {CLUSTER: "Cluster-Emission", FISSION: "Spaltung", DOUBLE_BETA: "Doppel-Beta-Zerfall",
               OTHER_SERIES: "führt in eine andere Reihe"}

_CLUSTER_RE = re.compile(r"^\d+[A-Z][a-z]?(\+\d+[A-Z][a-z]?)*$")       # 14C, 24Ne, 24Ne+26Ne, 30Mg


@dataclass(frozen=True)
class SeriesInfo:
    key: str                  # Schlüssel in SERIES
    label: str                # Thorium-Reihe …
    root: str
    a_class: int              # A mod 4
    end: str                  # stabiles Endprodukt
    note: str = ""

    @property
    def a_text(self) -> str:
        return "4n" if self.a_class == 0 else f"4n+{self.a_class}"


#: Die vier Reihen in der üblichen Reihenfolge (4n, 4n+1, 4n+2, 4n+3)
SERIES_INFO = (
    SeriesInfo("Th-232-Reihe", "Thorium-Reihe", "Th-232", 0, "Pb-208"),
    SeriesInfo("Np-237-Reihe", "Neptunium-Reihe", "Np-237", 1, "Tl-205",
               "In der Natur praktisch ausgestorben; Bi-209 (T½ ≈ 2·10¹⁹ a) gilt als praktisch stabil."),
    SeriesInfo("U-238-Reihe", "Uran-Radium-Reihe", "U-238", 2, "Pb-206"),
    SeriesInfo("U-235-Reihe", "Uran-Actinium-Reihe", "U-235", 3, "Pb-207"),
)

#: Historische Namen der Reihenglieder (Rutherford, Soddy, Hahn …); die Neptunium-Reihe hat keine.
HISTORICAL = {
    # Uran-Radium-Reihe
    "U-238": "UI", "Th-234": "UX₁", "Pa-234m": "UX₂", "Pa-234": "UZ", "U-234": "UII", "Th-230": "Io",
    "Ra-226": "Ra", "Rn-222": "Rn", "Po-218": "RaA", "Pb-214": "RaB", "Bi-214": "RaC", "Po-214": "RaC′",
    "Tl-210": "RaC″", "Pb-210": "RaD", "Bi-210": "RaE", "Po-210": "RaF", "Tl-206": "RaE″", "Pb-206": "RaG",
    # Thorium-Reihe
    "Th-232": "Th", "Ra-228": "MsTh₁", "Ac-228": "MsTh₂", "Th-228": "RdTh", "Ra-224": "ThX", "Rn-220": "Tn",
    "Po-216": "ThA", "Pb-212": "ThB", "Bi-212": "ThC", "Po-212": "ThC′", "Tl-208": "ThC″", "Pb-208": "ThD",
    # Uran-Actinium-Reihe
    "U-235": "AcU", "Th-231": "UY", "Pa-231": "Pa", "Ac-227": "Ac", "Th-227": "RdAc", "Fr-223": "AcK",
    "Ra-223": "AcX", "Rn-219": "An", "Po-215": "AcA", "Pb-211": "AcB", "Bi-211": "AcC", "Po-211": "AcC′",
    "Tl-207": "AcC″", "Pb-207": "AcD",
}


def info(key_or_root: str) -> SeriesInfo | None:
    """Reihe nach Schlüssel (``U-238-Reihe``), Name (``Uran-Radium-Reihe``) oder Mutternuklid."""
    for s in SERIES_INFO:
        if key_or_root in (s.key, s.label, s.root):
            return s
    return None


# ---------------------------------------------------------------------------------------------------
# Datenmodell
# ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Branch:
    """Ein Zerfallsweg in der Ansicht."""
    parent: str
    daughter: str | None
    mode: str | None
    #: Anteil, der zur Tochter führt (``effective_branching``); ``None`` = unbekannt
    branching: float | None
    tier: str
    source: str
    q_value_kev: float | None = None
    #: ``None`` = Pfeil, dem die Kette folgt; sonst Grund, warum nur eine Marke erscheint (MARKER_TEXT)
    marker: str | None = None
    #: Die bevorzugte Quelle nennt einen auf 0 gerundeten Anteil
    very_rare: bool = False
    #: Bei ``very_rare``: Wert einer anderen Quelle (Anteil, Quelle)
    other_value: tuple[float, str] | None = None
    mode_obj: DecayMode | None = field(default=None, compare=False, repr=False)

    @property
    def followed(self) -> bool:
        return self.marker is None and self.daughter is not None

    @property
    def target_text(self) -> str:
        """Tochter für die Anzeige; ohne Tochter „Spaltprodukte“ bzw. „—“ (Cluster ohne genannte Tochter)."""
        return self.daughter or (_tr("Spaltprodukte") if self.marker == FISSION else "—")

    def branching_text(self) -> str:
        """Anteil für die Anzeige: 35,94 %, 1,9·10⁻⁸, „sehr selten“, „?“."""
        if self.very_rare:
            return _tr("sehr selten") + (f" ({format_fraction(self.other_value[0])}, {self.other_value[1]})"
                                         if self.other_value else "")
        return "?" if self.branching is None else format_fraction(self.branching)


@dataclass
class SeriesView:
    """Kette ab ``root`` mit allen Wegen, Rasterplätzen und Anteilen."""
    root: str
    info: SeriesInfo | None
    #: alle erreichbaren Nuklide (Mutter vor Töchtern); Stufe, über die ein Nuklid frühestens erreicht wird
    nuclides: tuple[str, ...]
    tier_of: dict[str, str]
    branches: tuple[Branch, ...]
    #: Platz im Raster: Spalte (nach Z), Zeile (nach A, oben die größte), Teil der Zelle und Anzahl Teile
    places: dict[str, tuple[int, int, int, int]]
    #: Anteil der Zerfälle der Mutter, der über das Nuklid läuft (nur Hauptwege)
    fractions: dict[str, float]
    stable: tuple[str, ...] = ()
    practically_stable: tuple[str, ...] = ()
    #: instabile Nuklide ohne bekannte Zerfallsart → Grund
    open_ends: dict[str, str] = field(default_factory=dict)
    #: Töchter, die nicht in der Datenbank stehen
    unknown: tuple[str, ...] = ()
    #: Folgt die Ansicht der Massenzahl-Klasse einer Reihe (A mod 4)?
    a_class: int | None = None
    columns: tuple[int, ...] = ()          # Z je Spalte
    rows: tuple[int, ...] = ()             # A je Zeile

    def members(self, tiers=(MAIN,)) -> tuple[str, ...]:
        return tuple(n for n in self.nuclides if self.tier_of[n] in tiers)

    def out(self, name: str, tiers=TIERS) -> list[Branch]:
        return [b for b in self.branches if b.parent == name and b.tier in tiers]

    def into(self, name: str, tiers=TIERS) -> list[Branch]:
        return [b for b in self.branches if b.daughter == name and b.followed and b.tier in tiers]

    def ends(self) -> tuple[str, ...]:
        """Stabile Endprodukte der Hauptwege."""
        return tuple(n for n in self.stable if self.tier_of[n] == MAIN)

    def upstream(self, name: str, tiers=TIERS) -> set[str]:
        """Alle Nuklide, von denen aus ``name`` erreichbar ist (ohne ``name``)."""
        return self._walk(name, tiers, up=True)

    def downstream(self, name: str, tiers=TIERS) -> set[str]:
        """Alle Nuklide, die von ``name`` aus erreichbar sind (ohne ``name``)."""
        return self._walk(name, tiers, up=False)

    def _walk(self, start: str, tiers, *, up: bool) -> set[str]:
        seen: set[str] = set()
        stack = [start]
        while stack:
            cur = stack.pop()
            for b in self.branches:
                if not b.followed or b.tier not in tiers or self.tier_of.get(b.daughter) not in tiers:
                    continue
                a, d = (b.daughter, b.parent) if up else (b.parent, b.daughter)
                if a == cur and d not in seen and d != start:
                    seen.add(d)
                    stack.append(d)
        return seen


# ---------------------------------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------------------------------
_SUP = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


def format_fraction(x: float) -> str:
    """Anteil als Prozent (ab 0,01 %) oder als Zehnerpotenz: 35,94 %, 1,4·10⁻⁴."""
    if x >= 1e-4:
        return _dec(f"{100 * x:.4g} %")
    mant, exp = f"{x:.1e}".split("e")              # immer mit Exponent (9,96·10⁻⁵ nicht als 0,0001)
    mant = mant.rstrip("0").rstrip(".")
    return f"{_dec(mant)}·10{str(int(exp)).translate(_SUP)}"


def _dec(s: str) -> str:
    """Dezimalkomma nur in der deutschen Oberfläche bzw. Ausgabe."""
    from .gui import i18n
    return s.replace(".", ",") if i18n.comma() else s


def _tr(s: str) -> str:
    from .gui import i18n
    return i18n.tr(s)


def mode_text(mode: str | None) -> str:
    """Zerfallsart für die Anzeige: A → α, B- → β⁻, EC+B+ → EC/β⁺ …"""
    if not mode:
        return "?"
    if _CLUSTER_RE.match(mode):
        return "+".join(_superscript_mass(p) for p in mode.split("+"))
    t = mode.replace("EC+B+", "EC/β⁺").replace("B+", "β⁺").replace("B-", "β⁻").replace("A", "α")
    return t


def _superscript_mass(p: str) -> str:
    m = re.match(r"^(\d+)(.*)$", p)
    return m.group(1).translate(_SUP) + m.group(2) if m else p


def marker_of(m: DecayMode) -> str | None:
    """Grund, einem Zweig nicht zu folgen (Cluster, Spaltung, 2β), sonst ``None``."""
    mode = (m.mode or "").strip()
    if mode.startswith(("2B", "2EC", "2e")):
        return DOUBLE_BETA
    if _CLUSTER_RE.match(mode):
        return CLUSTER
    if mode == "SF" or m.daughter is None:
        return FISSION
    return None


def _az(name: str | None) -> tuple[int, int] | None:
    if name is None:
        return None
    try:
        z, a, _iso = names.parse(name)
    except (names.NuclideNameError, ValueError):
        return None
    return z, a


def _key(m: DecayMode) -> tuple:
    """Zweige verschiedener Quellen gelten als gleich bei gleicher Art und Tochter (Isomere zählen zum Grundzustand)."""
    return (m.mode or "").strip(), _az(m.daughter)


# ---------------------------------------------------------------------------------------------------
# Aufbau
# ---------------------------------------------------------------------------------------------------
def _branches_of(db, name: str, a_class: int | None) -> list[Branch]:
    preferred = [m for m in db.decay_modes(name) if not m.informational]
    out: list[Branch] = []
    keys = {_key(m) for m in preferred}
    others = [] if any(m.user for m in preferred) else [
        m for m in db.decay_modes(name, all_sources=True) if not m.informational and _key(m) not in keys
        and not m.fields.get("isomer_feeding")]

    def marker(m: DecayMode) -> str | None:
        mk = marker_of(m)
        if mk is None and a_class is not None:
            az = _az(m.daughter)
            if az is not None and az[1] % 4 != a_class:
                return OTHER_SERIES
        return mk

    for m in preferred:
        eb = m.effective_branching
        very_rare = eb is not None and eb == 0
        other = None
        if very_rare:
            vals = [(x.effective_branching, x.source) for x in db.decay_modes(name, all_sources=True)
                    if _key(x) == _key(m) and x.source != m.source and x.effective_branching]
            other = max(vals) if vals else None
        out.append(Branch(m.parent, m.daughter, m.mode, eb, MAIN if eb is not None else SUSPECTED, m.source,
                          m.q_value_kev, marker(m), very_rare, other, m))
    seen: set[tuple] = set()
    for m in others:                                       # andere Quellen: je Art und Tochter nur einmal
        k = _key(m)
        eb = m.effective_branching
        if k in seen or (eb is not None and eb <= 0):
            continue
        seen.add(k)
        out.append(Branch(m.parent, m.daughter, m.mode, eb, RARE if eb is not None else SUSPECTED, m.source,
                          m.q_value_kev, marker(m), mode_obj=m))
    return out


def _series_class(db, root: str) -> int | None:
    """A mod 4, wenn ``root`` zu einer der vier Reihen gehört (dann bleibt die Kette in ihr)."""
    az = _az(root)
    if az is None:
        return None
    s = next(s for s in SERIES_INFO if s.a_class == az[1] % 4)
    if root == s.root:
        return s.a_class
    if not db.has_nuclide(s.root):
        return None
    return s.a_class if root in _build(db, s.root, s.a_class).members() else None


def build(db, root: str) -> SeriesView:
    """Reihe bzw. Kette ab ``root`` mit allen drei Stufen der Wege.

    Gehört ``root`` zu einer der vier Reihen, bleibt die Kette in ihrer Massenzahl-Klasse.
    """
    root = names.normalize(root)
    if not db.has_nuclide(root):
        from .db import UnknownNuclideError
        raise UnknownNuclideError(f"Nuklid nicht in der Datenbank: {root}")
    return _build(db, root, _series_class(db, root))


def _build(db, root: str, a_class: int | None) -> SeriesView:
    nucs = db._nuclide_map()
    by_parent: dict[str, list[Branch]] = {}
    tier_of: dict[str, str] = {root: MAIN}
    unknown: list[str] = []
    order: list[str] = [root]
    # Je Stufe erweitern: erst Hauptwege, dann seltene, dann vermutete
    for level, tiers in enumerate(((MAIN,), (MAIN, RARE), TIERS)):
        stack = [n for n in order]
        done: set[str] = set()
        while stack:
            cur = stack.pop(0)
            if cur in done:
                continue
            done.add(cur)
            n = nucs.get(cur)
            if n is None or n.stable:
                continue
            if cur not in by_parent:
                by_parent[cur] = _branches_of(db, cur, a_class)
            for b in by_parent[cur]:
                if not b.followed or b.tier not in tiers:
                    continue
                d = b.daughter
                if d not in nucs:
                    if d not in unknown:
                        unknown.append(d)
                    continue
                if d not in tier_of:
                    tier_of[d] = TIERS[level]
                    order.append(d)
                if d not in done:
                    stack.append(d)
    branches = tuple(b for n in order for b in by_parent.get(n, ()))
    order = _topological(order, branches)
    fractions = _fractions(root, order, branches)
    stable = tuple(n for n in order if nucs[n].stable)
    pstable = tuple(n for n in order if n != root and not nucs[n].stable
                    and nucs[n].practically_stable(PRACTICALLY_STABLE_S))
    has_out = {b.parent for b in branches}
    open_ends = {n: "" for n in order if not nucs[n].stable and n not in has_out}
    if open_ends:
        _explain_open_ends(db, open_ends)
    columns, rows, places = _layout(nucs, order)
    return SeriesView(root=root, info=info(root), nuclides=tuple(order), tier_of=tier_of, branches=branches,
                      places=places, fractions=fractions, stable=stable, practically_stable=pstable,
                      open_ends=open_ends, unknown=tuple(unknown), a_class=a_class, columns=columns, rows=rows)


def _topological(order: list[str], branches: tuple[Branch, ...]) -> list[str]:
    edges = [(b.parent, b.daughter) for b in branches if b.followed and b.daughter in order and b.daughter != b.parent]
    indeg = {n: 0 for n in order}
    for _p, d in edges:
        indeg[d] += 1
    out: list[str] = []
    ready = [n for n in order if indeg[n] == 0]
    while ready:
        n = ready.pop(0)
        out.append(n)
        for p, d in edges:
            if p == n:
                indeg[d] -= 1
                if indeg[d] == 0:
                    ready.append(d)
    return out + [n for n in order if n not in out]           # Zyklus: sollte es nicht geben


def _fractions(root: str, order: list[str], branches: tuple[Branch, ...]) -> dict[str, float]:
    """Anteil der Zerfälle von ``root``, der über jedes Nuklid läuft (nur Hauptwege).

    Ergeben die Zweige eines Nuklids wegen Rundung mehr als 100 % (NUBASE: Pa-234m β⁻ ~100 %, IT 0,16 %),
    werden sie auf 100 % gekürzt.
    """
    frac = {n: 0.0 for n in order}
    frac[root] = 1.0
    for n in order:
        out = [b for b in branches if b.parent == n and b.tier == MAIN and b.branching]
        total = sum(b.branching for b in out)
        scale = 1.0 / total if total > 1.0 else 1.0
        for b in out:
            if b.followed and b.daughter in frac:
                frac[b.daughter] += frac[n] * b.branching * scale
    return frac


def _explain_open_ends(db, open_ends: dict[str, str]) -> None:
    """Grund für fehlende Zerfallsdaten, z. B. eine abgeschaltete Quelle."""
    off = tuple(getattr(db, "disabled_sources", ()) or ())
    full = None
    if off:
        try:
            from .db import NucDB
            full = NucDB(db.location, overlay=False, sources="all")
        except Exception:                                     # nur die Begründung fehlt dann
            full = None
    for n in open_ends:
        srcs = sorted({m.source for m in full.decay_modes(n, all_sources=True)} & set(off)) if full else []
        open_ends[n] = (f"Zerfallsdaten nur in abgeschalteter Quelle {', '.join(srcs)}" if srcs
                        else "Zerfallsart unbekannt")


def _layout(nucs, order: list[str]):
    """Raster: Spalten nach Z (lückenlos), Zeilen nach A (nur vorkommende, oben die größte).

    α geht damit eine Zeile nach unten und zwei Spalten nach links, β⁻ eine Spalte nach rechts. Isomer und
    Grundzustand teilen sich eine Zelle (Isomer oben).
    """
    zs = [nucs[n].z for n in order]
    columns = tuple(range(min(zs), max(zs) + 1))
    rows = tuple(sorted({nucs[n].a for n in order}, reverse=True))
    cells: dict[tuple[int, int], list[str]] = {}
    for n in order:
        cells.setdefault((nucs[n].z - columns[0], rows.index(nucs[n].a)), []).append(n)
    places = {}
    for (c, r), group in cells.items():
        group.sort(key=lambda n: -nucs[n].isomer)
        for i, n in enumerate(group):
            places[n] = (c, r, i, len(group))
    return columns, rows, places


# ---------------------------------------------------------------------------------------------------
# Kurzformen
# ---------------------------------------------------------------------------------------------------
def members(db, root: str) -> tuple[str, ...]:
    """Nuklide der Reihe bzw. Kette ab ``root`` über Hauptwege (ohne Cluster-, Spalt- und 2β-Zweige)."""
    return build(db, root).members()


def containing(db, name: str) -> SeriesInfo | None:
    """Reihe, zu der ``name`` über Hauptwege gehört (sonst ``None``)."""
    az = _az(names.normalize(name))
    if az is None:
        return None
    s = next(s for s in SERIES_INFO if s.a_class == az[1] % 4)
    if not db.has_nuclide(s.root):
        return None
    return s if names.normalize(name) in members(db, s.root) else None
