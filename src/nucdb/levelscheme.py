"""Niveauschema eines Kerns: Auswahl der Niveaus und Übergänge, Fütterung aus einem Zerfall, Filter (nur Standardbibliothek).

Grundlage sind die adoptierten Niveaus (``levels.json``, ``level_gammas.json``) und die Niveauzuordnung der
Zerfallslinien (``decay_placement.json``); alle drei gibt es nur in lokalen Datenbanken (Spezifikation 4.7a–c).
Die Zeichnung macht :mod:`nucdb.gui.levels_tab`.

Zerfallsansicht: Mit einer Mutter (z. B. Co-60 für den Kern Ni-60) tragen die Übergänge ihre Intensität pro Zerfall
aus ``decay_gamma.json``, und Beta- und Alphazweige mit ``daughter_level_kev`` füttern die Niveaus.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field, fields
from typing import TYPE_CHECKING, Any

from . import names

if TYPE_CHECKING:  # pragma: no cover
    from .db import NucDB
    from .models import Emission, Level, LevelGamma

#: Spielraum beim Wiederfinden der Niveaus einer zugeordneten Zerfallslinie (keV, mindestens; sonst 0,1 %)
LEVEL_MATCH_KEV = 1.0
#: Spielraum beim Wiederfinden des adoptierten Übergangs zu einer Zerfallslinie (keV)
GAMMA_MATCH_KEV = 1.0
#: Standard: höchstens so viele Niveaus in der Kernansicht
DEFAULT_MAX_LEVELS = 60

FEED_TEXT = {"B-": "β⁻", "B+": "β⁺", "EC": "EC", "A": "α"}


@dataclass
class SchemeFilter:
    """Filter, kombinierbar. Energien in keV, ``min_intensity`` in Prozent: pro Zerfall, ohne Mutter relativ."""
    e_min: float | None = None
    e_max: float | None = None
    min_intensity: float | None = None
    jp: str = ""                    # Spin/Parität, mehrere durch Komma: "2+, 4+" (Klammern zählen mit)
    multipolarity: str = ""         # z. B. "E2" oder "M1, E2": Übergang enthält eine davon
    min_half_life_s: float | None = None    # nur Niveaus mit T½ ≥ (stabile zählen als unendlich)
    populated_only: bool = True     # mit Mutter: nur Niveaus, die im Zerfall vorkommen
    placed_only: bool = False       # nur Übergänge, die als Zerfallslinie beobachtet und zugeordnet sind
    max_levels: int = DEFAULT_MAX_LEVELS
    level: int | None = None        # Übergänge von/zu einem Niveau (Index)
    direction: str = "both"         # "from", "to", "both"
    cascade_kev: float | None = None    # nur Kaskaden durch die Linie bei dieser Energie

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "") and v != getattr(SchemeFilter(), k)}

    @classmethod
    def from_dict(cls, d: dict | None) -> SchemeFilter:
        names_ = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (d or {}).items() if k in names_})

    def transition_filters(self) -> bool:
        """Ist ein Filter auf Übergänge aktiv? Dann entfallen Niveaus ohne verbleibende Übergänge."""
        return bool(self.min_intensity or self.multipolarity or self.placed_only or self.level is not None
                    or self.cascade_kev is not None)


@dataclass
class Transition:
    """Pfeil im Schema: adoptierter Übergang und/oder zugeordnete Zerfallslinie."""
    start: Level
    end: Level
    energy_kev: float
    gamma: LevelGamma | None = None
    line: Emission | None = None
    intensity: float | None = None              # pro Zerfall (Bruchteil), nur mit Mutter
    relative_intensity: float | None = None     # zum stärksten Übergang aus demselben Niveau = 100

    @property
    def multipolarity(self) -> str | None:
        return self.gamma.multipolarity if self.gamma else (self.line.fields.get("multipolarity") if self.line else None)

    @property
    def placed(self) -> bool:
        return self.line is not None

    def strength(self) -> float:
        """Für Pfeildicke und Filter: Prozent pro Zerfall, sonst relativ."""
        if self.intensity is not None:
            return 100.0 * self.intensity
        return self.relative_intensity or 0.0


@dataclass
class Feeding:
    """Beta- oder Alphazweig der Mutter zu einem Niveau."""
    kind: str               # B-, B+, EC, A
    level: Level
    intensity: float | None     # pro Zerfall (Bruchteil)
    energy_kev: float | None = None
    source: str = ""


@dataclass
class Scheme:
    nucleus: str
    parent: str | None = None
    parent_level: Level | None = None   # Niveau der Mutter in ihrem Kern (bei IT: im selben Kern)
    q_value_kev: float | None = None
    levels: list[Level] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    feedings: list[Feeding] = field(default_factory=list)
    unplaced: list[Emission] = field(default_factory=list)   # Zerfallslinien ohne (eindeutiges) Niveau
    hidden_levels: int = 0              # durch max_levels weggelassen
    total_levels: int = 0
    total_transitions: int = 0
    capture: bool = False               # Einfangansicht: parent = "Fe-56(n,γ)", parent_level = Einfangzustand

    @property
    def same_nucleus(self) -> bool:
        """Mutter liegt im selben Kern (Isomerieübergang, z. B. Tc-99m → Tc-99)."""
        return self.parent is not None and not self.capture and nucleus_of(self.parent) == self.nucleus

    @property
    def target(self) -> str | None:
        """Target der Einfangansicht (``Fe-56``)."""
        return capture_target(self.parent) if self.capture else None

    def transition_at(self, energy_kev: float, tol_kev: float = 1.0) -> Transition | None:
        near = [(abs(t.energy_kev - energy_kev), i) for i, t in enumerate(self.transitions)
                if abs(t.energy_kev - energy_kev) <= tol_kev]
        if not near:
            near = [(abs(t.line.energy_kev - energy_kev), i) for i, t in enumerate(self.transitions)
                    if t.line is not None and abs(t.line.energy_kev - energy_kev) <= tol_kev]
        return self.transitions[min(near)[1]] if near else None

    def rows(self) -> list[list[Any]]:
        """Tabelle für den CSV-Export: Niveaus, Übergänge, Fütterung."""
        out: list[list[Any]] = [["type", "start_kev", "end_kev", "energy_kev", "intensity_percent",
                                 "relative_intensity", "multipolarity", "jp", "half_life_s", "state"]]
        for x in self.levels:
            out.append(["level", x.energy_text, "", "", "", "", "", x.jp or "", "" if x.half_life_s is None
                        else x.half_life_s, x.state or ""])
        for t in self.transitions:
            out.append(["gamma", t.start.energy_text, t.end.energy_text, t.energy_kev,
                        "" if t.intensity is None else 100 * t.intensity,
                        "" if t.relative_intensity is None else t.relative_intensity, t.multipolarity or "", "", "",
                        ""])
        for f in self.feedings:
            out.append([FEED_TEXT.get(f.kind, f.kind), self.parent or "", f.level.energy_text,
                        "" if f.energy_kev is None else f.energy_kev,
                        "" if f.intensity is None else 100 * f.intensity, "", "", "", "", ""])
        return out


CAPTURE_SUFFIX = "(n,γ)"
#: Index des Einfangzustands (gehört zu keinem Niveau in levels.json)
CAPTURE_INDEX = -1


def capture_name(target: str) -> str:
    return f"{names.normalize(target)}{CAPTURE_SUFFIX}"


def capture_target(text: str | None) -> str | None:
    """``"Fe-56(n,γ)"``, ``"Fe-56(n,g)"`` oder ``"fe56 (n,gamma)"`` → ``"Fe-56"``; sonst ``None``."""
    if not text:
        return None
    m = re.match(r"^\s*(.+?)\s*\(\s*n\s*,\s*(?:γ|g|gamma)\s*\)\s*$", text, re.IGNORECASE)
    if not m:
        return None
    try:
        return names.normalize(m.group(1))
    except names.NuclideNameError:
        return None


def nucleus_of(name: str) -> str:
    nid = names.parse(name)
    return names.canonical_name(nid.z, nid.a, 0)


def _tol(e: float) -> float:
    return max(LEVEL_MATCH_KEV, 1e-3 * e)


def _parents_index(db: NucDB) -> dict[str, list[str]]:
    key = "levelscheme_parents"
    cache = db._cache
    if key not in cache:
        cache[key] = {k: sorted(v, key=names.sort_key) for k, v in db._placement_daughters().items()}
    return cache[key]


def parents(db: NucDB, nucleus: str) -> list[str]:
    """Nuklide, deren zugeordnete Zerfallslinien in diesem Kern liegen."""
    return list(_parents_index(db).get(nucleus_of(nucleus), ()))


def daughters(db: NucDB, parent: str) -> list[str]:
    """Kerne mit zugeordneten Linien des Zerfalls von ``parent``, die meisten Linien zuerst."""
    count: dict[str, int] = {}
    for p in db.placements(parent):
        if p.daughter and p.placed:
            count[p.daughter] = count.get(p.daughter, 0) + 1
    return sorted(count, key=lambda d: (-count[d], names.sort_key(d)))


def _capture_index(db: NucDB) -> dict[str, list[str]]:
    key = "levelscheme_captures"
    if key not in db._cache:
        db._cache[key] = {k: sorted(v, key=names.sort_key) for k, v in db._capture_products().items()}
    return db._cache[key]


def captures(db: NucDB, nucleus: str) -> list[str]:
    """Einfangreaktionen mit Niveauschema, die in diesem Kern enden: ``["Fe-56(n,γ)"]`` für Fe-57."""
    return [capture_name(t) for t in _capture_index(db).get(nucleus_of(nucleus), ())]


def has_capture_data(db: NucDB) -> bool:
    return bool(_capture_index(db))


def default_view(db: NucDB, name: str, energy_kev: float | None = None) -> tuple[str, str | None]:
    """(Kern, Mutter) für ein Nuklid: Zerfällt es mit zugeordneten Linien, sein Zerfall, sonst sein Kern.

    Mit ``energy_kev`` die Tochter, in der die Linie liegt (Eu-152: 344 keV in Gd-152, 1408 keV in Sm-152)."""
    ds = daughters(db, name)
    if not ds:
        return nucleus_of(name), None
    if energy_kev is not None:
        near = [(abs(p.energy_kev - energy_kev), p.daughter) for p in db.placements(name)
                if p.placed and p.daughter and abs(p.energy_kev - energy_kev) <= 1.0]
        if near:
            return min(near)[1], names.normalize(name)
    return ds[0], names.normalize(name)


def _jp_tokens(text: str) -> list[str]:
    return [t.strip().replace(" ", "") for t in re.split(r"[,;]", text or "") if t.strip()]


def _jp_ok(level: Level, wanted: list[str]) -> bool:
    if not wanted:
        return True
    jp = (level.jp or "").replace(" ", "")
    bare = jp.strip("()[]")
    return any(w == jp or w.strip("()[]") == bare or w.strip("()[]") in re.split(r"[,()\[\]]", jp) for w in wanted)


def _mult_ok(t: Transition, wanted: list[str]) -> bool:
    if not wanted:
        return True
    m = (t.multipolarity or "").upper()
    parts = set(re.findall(r"[EM]\d", m))
    return any(w.upper() in parts or w.upper() == m.strip("()[]") for w in wanted)


def build(db: NucDB, nucleus: str, parent: str | None = None, flt: SchemeFilter | None = None) -> Scheme:
    """Niveaus und Übergänge eines Kerns, mit Mutter als Zerfallsansicht; Filter siehe :class:`SchemeFilter`."""
    flt = flt or SchemeFilter()
    nucleus = nucleus_of(nucleus)
    if capture_target(parent):
        return _build_capture(db, nucleus, capture_target(parent), flt)
    parent = names.normalize(parent) if parent else None
    all_levels = db.levels(nucleus)
    by_index = {x.index: x for x in all_levels}
    gammas = db.level_gammas(nucleus)
    sc = Scheme(nucleus=nucleus, parent=parent, total_levels=len(all_levels), total_transitions=len(gammas))
    if not all_levels:
        return sc

    def find_level(e: float | None) -> Level | None:
        if e is None:
            return None
        return db.level(nucleus, e, tol_kev=_tol(e))

    # --- Übergänge: adoptierte, dazu Intensitäten pro Zerfall aus den zugeordneten Linien ---------------
    trans: dict[tuple[int, int, float], Transition] = {}
    by_pair: dict[tuple[int, int], list[LevelGamma]] = {}
    for g in gammas:
        if g.start_index in by_index and g.end_index in by_index:
            by_pair.setdefault((g.start_index, g.end_index), []).append(g)
            trans[(g.start_index, g.end_index, g.energy_kev)] = Transition(
                by_index[g.start_index], by_index[g.end_index], g.energy_kev, gamma=g,
                relative_intensity=g.relative_intensity)
    populated: set[int] = set()
    placed_keys: set[tuple[int, int, float]] = set()
    lines: list[tuple[Emission, Any]] = []
    if parent:
        for line in db.gammas(parent, radiation="G"):
            p = db.placement_of(line)
            if p is None or not p.placed or (p.daughter and p.daughter != nucleus):
                if p is None or not p.placed:
                    sc.unplaced.append(line)
                continue
            lines.append((line, p))
    else:
        for par in parents(db, nucleus):            # nur für „nur platzierte Linien“
            for p in db.placements(par):
                if p.placed and p.daughter == nucleus:
                    lines.append((None, p))
    for line, p in lines:
        s, e = find_level(p.start_level_kev), find_level(p.end_level_kev)
        if s is None or e is None or s.index == e.index:
            if line is not None:
                sc.unplaced.append(line)
            continue
        cands = [g for g in by_pair.get((s.index, e.index), ()) if abs(g.energy_kev - p.energy_kev) <= GAMMA_MATCH_KEV]
        g = min(cands, key=lambda g: abs(g.energy_kev - p.energy_kev)) if cands else None
        key = (s.index, e.index, g.energy_kev if g else p.energy_kev)
        placed_keys.add(key)
        populated.update((s.index, e.index))
        if line is None:
            continue
        t = trans.get(key)
        if t is None:
            t = trans[key] = Transition(s, e, p.energy_kev)
        t.line = line
        t.intensity = (t.intensity or 0.0) + (line.intensity or 0.0) if line.intensity is not None else t.intensity

    # --- Mutter und Fütterung -----------------------------------------------------------------------
    if parent:
        try:
            pn = db.nuclide(parent)
        except KeyError:
            pn = None
        nz = names.parse(nucleus)
        if pn is not None:
            plv = db.levels(parent)
            e0 = pn.value("level_energy_kev") or 0.0
            sc.parent_level = next((x for x in plv if x.state == pn.name), None) or (
                db.level(parent, e0, tol_kev=_tol(e0)) if plv else None)
            q = {(1, 0): "q_beta_minus_kev", (-1, 0): "q_ec_kev", (-2, -4): "q_alpha_kev"}.get((nz.z - pn.z, nz.a - pn.a))
            qv = pn.value(q) if q else None
            if q and qv is None and pn.isomer:                  # Q steht beim Grundzustand
                try:
                    qv = db.nuclide(nucleus_of(parent)).value(q)
                except KeyError:
                    qv = None
            if q and qv is not None:
                sc.q_value_kev = qv + (e0 if pn.isomer else 0.0)    # Q der Grundzustände + Anregung
            elif sc.same_nucleus:
                sc.q_value_kev = e0
        dz = None if pn is None else (nz.z - pn.z, nz.a - pn.a)
        for b in _with_levels(db.betas(parent), db.betas(parent, all_sources=True)):
            kind = str(b.fields.get("type") or "B-")
            if (kind == "B-" and dz != (1, 0)) or (kind == "B+" and dz != (-1, 0)):
                continue                                   # Zweig in einen anderen Kern
            lv = find_level(b.fields.get("daughter_level_kev"))
            if lv is None:
                continue
            if b.intensity or kind == "B-":
                sc.feedings.append(Feeding(kind, lv, b.intensity, b.energy_kev, b.source))
            ec = b.fields.get("ec_intensity")
            if kind == "B+" and ec:
                sc.feedings.append(Feeding("EC", lv, ec, None, b.source))
            populated.add(lv.index)
        if dz == (-2, -4):
            for a in _with_levels(db.alphas(parent), db.alphas(parent, all_sources=True)):
                lv = find_level(a.fields.get("daughter_level_kev"))
                if lv is not None:
                    sc.feedings.append(Feeding("A", lv, a.intensity, a.energy_kev, a.source))
                    populated.add(lv.index)
        if sc.same_nucleus and sc.parent_level is not None:
            populated.add(sc.parent_level.index)
        sc.feedings = [f for f in sc.feedings if f.intensity is None or f.intensity > 0]

    keep_always = {x.index for x in all_levels if x.energy_kev == 0 and not x.energy_shift}
    if sc.same_nucleus and sc.parent_level is not None:
        keep_always.add(sc.parent_level.index)
    return _finish(sc, all_levels, trans, populated, placed_keys, keep_always, flt, bool(parent))


def _finish(sc: Scheme, all_levels: list, trans: dict, populated: set, placed_keys: set, keep_always: set,
            flt: SchemeFilter, parent: bool) -> Scheme:
    """Filter auf Niveaus und Übergänge anwenden (Zerfalls-, Kern- und Einfangansicht)."""
    # --- Niveaus filtern ----------------------------------------------------------------------------
    wanted_jp = _jp_tokens(flt.jp)

    def level_ok(x: Level) -> bool:
        if x.index in keep_always:
            return True
        if parent and flt.populated_only and x.index not in populated:
            return False
        if flt.e_min is not None and x.energy_kev < flt.e_min:
            return False
        if flt.e_max is not None and x.energy_kev > flt.e_max:
            return False
        if not _jp_ok(x, wanted_jp):
            return False
        if flt.min_half_life_s is not None:
            t = math.inf if x.stable else x.half_life_s
            if t is None or t < flt.min_half_life_s:
                return False
        return True
    shown = [x for x in all_levels if level_ok(x)]
    if not (parent and flt.populated_only) and flt.max_levels and len(shown) > flt.max_levels:
        sc.hidden_levels = len(shown) - flt.max_levels
        shown = shown[:flt.max_levels]
    ids = {x.index for x in shown}

    # --- Übergänge filtern ----------------------------------------------------------------------------
    wanted_m = _jp_tokens(flt.multipolarity)
    ts = [t for t in trans.values() if t.start.index in ids and t.end.index in ids]
    if parent and flt.populated_only:
        ts = [t for t in ts if t.placed]
    if flt.placed_only:
        ts = [t for t in ts if t.placed or (t.start.index, t.end.index, t.energy_kev) in placed_keys]
    if flt.min_intensity:
        ts = [t for t in ts if t.strength() >= flt.min_intensity]
    ts = [t for t in ts if _mult_ok(t, wanted_m)]
    if flt.level is not None:
        ts = [t for t in ts if (flt.direction in ("from", "both") and t.start.index == flt.level)
              or (flt.direction in ("to", "both") and t.end.index == flt.level)]
    if flt.cascade_kev is not None:
        ts = cascade_through(ts, flt.cascade_kev)
    if flt.transition_filters():
        used = {t.start.index for t in ts} | {t.end.index for t in ts} | keep_always
        used |= {f.level.index for f in sc.feedings} if not flt.cascade_kev and flt.level is None else set()
        if flt.level is not None:
            used.add(flt.level)
        shown = [x for x in shown if x.index in used]
        ids = {x.index for x in shown}
    sc.levels = shown
    sc.transitions = sorted(ts, key=lambda t: (-t.start.energy_kev, -t.energy_kev))
    sc.feedings = [f for f in sc.feedings if f.level.index in ids]
    return sc


def _capture_jp(db: NucDB, target: str) -> str | None:
    """Spin/Parität des Einfangzustands für s-Wellen-Einfang: I ± 1/2 mit der Parität des Targets."""
    gs = next((x for x in db.levels(target) if x.energy_kev == 0 and not x.energy_shift), None)
    jp = (gs.jp if gs else None) or ""
    m = re.fullmatch(r"\(?(\d+)(/2)?([+-])\)?", jp.replace(" ", ""))
    if not m:
        return None
    two_i = int(m.group(1)) * (1 if m.group(2) else 2)
    js = sorted({two_i + 1, two_i - 1} - {-1})
    text = ", ".join((f"{j // 2}" if j % 2 == 0 else f"{j}/2") + m.group(3) for j in js)
    return text


def _build_capture(db: NucDB, nucleus: str, target: str, flt: SchemeFilter) -> Scheme:
    """Einfangansicht: Primärgammas vom Einfangzustand, Sekundärgammas zwischen den Niveaus (EGAF), Intensität pro Einfang."""
    from .models import Level
    lines = [x for x in db.prompt_gammas(target=target) if x.product == nucleus]
    placed = [x for x in lines if x.fields.get("start_level_kev") is not None and x.fields.get("end_level_kev") is not None]
    sc = Scheme(nucleus=nucleus, parent=capture_name(target), capture=True,
                unplaced=[x for x in lines if x not in placed])
    if not placed:
        return sc
    sn = next((x.fields.get("capture_state_kev") for x in placed if x.fields.get("capture_state_kev")), None)
    sn = sn or max((x.fields["start_level_kev"] for x in placed if x.fields.get("primary")), default=None)
    if sn is None:                      # weder Einfangzustand noch Primärlinie: ohne Einfangniveau zeigen
        sc.unplaced = list(lines)
        return sc
    sc.q_value_kev = sn
    capture = Level(nuclide=nucleus, index=CAPTURE_INDEX, energy_kev=float(sn), source=placed[0].source,
                    jp=_capture_jp(db, target), fields={"capture": True, "target": target})
    sc.parent_level = capture
    adopted = db.levels(nucleus)
    by_e: dict[float, Level] = {}
    synthetic = 0

    def level_at(e: float) -> Level:
        nonlocal synthetic
        if abs(e - sn) <= 1e-3:
            return capture
        key = round(e, 3)
        if key not in by_e:
            lv = db.level(nucleus, e, tol_kev=_tol(e)) if adopted else None
            if lv is None or any(v.index == lv.index for v in by_e.values()):
                synthetic += 1
                lv = Level(nuclide=nucleus, index=-1 - synthetic, energy_kev=e, source=placed[0].source)
            by_e[key] = lv
        return by_e[key]
    trans: dict[tuple[int, int, float], Transition] = {}
    gam_by_pair: dict[tuple[int, int], list] = {}
    for g in db.level_gammas(nucleus):
        gam_by_pair.setdefault((g.start_index, g.end_index), []).append(g)
    for x in placed:
        s, e = level_at(x.fields["start_level_kev"]), level_at(x.fields["end_level_kev"])
        if s.index == e.index:
            continue
        cands = [g for g in gam_by_pair.get((s.index, e.index), ()) if abs(g.energy_kev - x.energy_kev) <= GAMMA_MATCH_KEV]
        g = min(cands, key=lambda g: abs(g.energy_kev - x.energy_kev)) if cands else None
        trans[(s.index, e.index, x.energy_kev)] = Transition(s, e, x.energy_kev, gamma=g, line=x,
                                                             intensity=x.fields.get("per_capture"),
                                                             relative_intensity=g.relative_intensity if g else None)
    all_levels = sorted({id(v): v for v in [capture, *by_e.values()]}.values(), key=lambda v: (v.energy_kev, v.index))
    sc.total_levels, sc.total_transitions = len(all_levels), len(trans)
    populated = {v.index for v in all_levels}
    keep = {v.index for v in all_levels if v.energy_kev == 0} | {CAPTURE_INDEX}
    return _finish(sc, all_levels, trans, populated, set(trans), keep, flt, True)


def _with_levels(preferred: list, every: list) -> list:
    """Zweige mit Tochterniveau: aus der bevorzugten Quelle, sonst aus einer anderen (DDEP nennt bei α keine Niveaus)."""
    own = [x for x in preferred if x.fields.get("daughter_level_kev") is not None]
    if own:
        return own
    other = [x for x in every if x.fields.get("daughter_level_kev") is not None]
    srcs = sorted({x.source for x in other})
    return [x for x in other if x.source == srcs[0]] if srcs else []


def cascade_through(ts: list[Transition], energy_kev: float, tol_kev: float = 1.0) -> list[Transition]:
    """Übergänge auf Wegen durch die Linie bei ``energy_kev``: alles, was in ihr Startniveau mündet, und
    alles, was von ihrem Endniveau weiterführt (rekursiv)."""
    near = [t for t in ts if abs(t.energy_kev - energy_kev) <= tol_kev
            or (t.line is not None and abs(t.line.energy_kev - energy_kev) <= tol_kev)]
    if not near:
        return []
    pivot = min(near, key=lambda t: abs(t.energy_kev - energy_kev))
    keep = {id(pivot)}
    up, down = [pivot.start.index], [pivot.end.index]
    seen_up, seen_down = set(up), set(down)
    while up:
        lv = up.pop()
        for t in ts:
            if t.end.index == lv and id(t) not in keep:
                keep.add(id(t))
                if t.start.index not in seen_up:
                    seen_up.add(t.start.index)
                    up.append(t.start.index)
    while down:
        lv = down.pop()
        for t in ts:
            if t.start.index == lv and id(t) not in keep:
                keep.add(id(t))
                if t.end.index not in seen_down:
                    seen_down.add(t.end.index)
                    down.append(t.end.index)
    return [t for t in ts if id(t) in keep]


def side_by_side(tops: list[float], height: float, columns: int = 2) -> list[int] | None:
    """Spalte je Beschriftung, damit sich keine überlagert: Oberkanten aufsteigend sortiert, alle gleich hoch.
    Jede kommt in die erste Spalte, in der über ihr Platz ist (für Intervalle in dieser Reihenfolge so wenige
    Spalten wie möglich); ``None``, wenn ``columns`` Spalten dafür nicht reichen."""
    bottoms = [-math.inf] * columns
    out: list[int] = []
    for t in tops:
        for c in range(columns):
            if t >= bottoms[c] - 1e-9:
                bottoms[c] = t + height
                out.append(c)
                break
        else:
            return None
    return out


def spread(wanted: list[float], gap: float, lo: float | None = None) -> list[float]:
    """Beschriftungen auseinanderziehen: Positionen (aufsteigend sortiert) mit Mindestabstand ``gap``,
    möglichst nah an den Wunschpositionen (Blöcke zusammenfassen und um ihren Mittelwert zentrieren)."""
    blocks: list[list[float]] = []      # [start, Anzahl, Summe der Wunschwerte minus Versatz]
    for i, w in enumerate(wanted):
        blocks.append([w, 1, w])
        while len(blocks) > 1:
            a, b = blocks[-2], blocks[-1]
            if a[0] + a[1] * gap <= b[0]:
                break
            n = a[1] + b[1]
            total = a[2] + b[2] - b[1] * a[1] * gap    # Wunsch-Start des vereinigten Blocks · n
            blocks[-2:] = [[total / n, n, total]]
        if lo is not None and blocks[0][0] < lo:
            blocks[0][0] = lo
    out: list[float] = []
    for start, n, _s in blocks:
        out.extend(start + k * gap for k in range(int(n)))
    # nach dem Verschieben an die Untergrenze können Blöcke wieder überlappen
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] + gap)
    return out