"""Niveauzuordnung der Gammalinien aus ENSDF (Start- und Endniveau), nur für lokale Datenbanken.

Liest denselben Zwischenspeicher der LiveChart-API wie :mod:`nucdb.importers.livechart` (kein Download)
und schreibt ``decay_placement.json``, getrennt von ``decay_gamma.json``. Die Quelle ``ENSDF-LEVELS`` ist
vorerst nicht weitergebbar (``redistributable: false``, KONZEPT Abschnitt 14).

Zuordnung:

* **ENSDF-Linien** (Quelle ``ENSDF-LiveChart``): dieselbe Zeile der Quelle, erkannt an Nuklid, Energie,
  Zerfallsart und Intensität (``match: "exact"``).
* **Linien anderer Quellen** (DDEP): über Nuklid, Tochter (``origin``) und Energie innerhalb von
  max(0,2 keV, 3σ). Gibt es mehrere Übergänge, entscheidet eine verträgliche Intensität (Faktor 2,
  ``energy_intensity``); sonst bleibt die Linie ``ambiguous`` mit allen Möglichkeiten in ``candidates``.
  Geraten wird nicht.

Etwa ein Viertel der ENSDF-Zeilen hat keine Niveauangabe; diese Linien bekommen keinen Eintrag.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .. import names
from ..fileformat import read_file
from . import common, livechart
from .livechart_fetch import code

SOURCE = "ENSDF-LEVELS"
MIN_TOL_KEV = 0.2
SIGMAS = 3.0
INTENSITY_FACTOR = 2.0
MAX_CANDIDATES = 6

SOURCE_RECORD = {
    "key": SOURCE,
    "title": "Kernniveaus und Gammaübergänge aus ENSDF (Niveauzuordnung der Linien, adoptierte Niveaus), "
             "abgerufen über die IAEA LiveChart of Nuclides API",
    "publisher": livechart.SOURCE_RECORD["publisher"],
    "url": livechart.SOURCE_RECORD["url"],
    "license": livechart.SOURCE_RECORD["license"] + ". Vorerst nur in lokalen Datenbanken (KONZEPT Abschnitt 14)",
    "redistributable": False,
    "citation": "ENSDF via IAEA LiveChart of Nuclides, https://www-nds.iaea.org/livechart/ (Niveaus)",
}


@dataclass(frozen=True)
class Transition:
    """Eine Gammazeile der Quelle mit Niveaus."""
    energy_kev: float
    energy_kev_unc: float | None
    start_level_kev: float | None
    end_level_kev: float | None
    decay_mode: str
    daughter: tuple[int, int] | None          # (Z, A) des aussendenden Kerns
    intensity: float | None

    @property
    def placed(self) -> bool:
        return self.start_level_kev is not None and self.end_level_kev is not None

    @property
    def levels(self) -> tuple[float, float]:
        return (self.start_level_kev, self.end_level_kev)


def transitions(db, src_dir: Path) -> dict[str, list[Transition]]:
    """Alle Gammazeilen des Zwischenspeichers je zerfallendem Nuklid."""
    states = livechart._StateMap(db)
    by_code = {code(n.z, n.a): (n.z, n.a) for n in db.nuclides()}
    out: dict[str, list[Transition]] = defaultdict(list)
    for p in sorted(Path(src_dir).glob("*_g.csv")):
        za = by_code.get(p.stem.rpartition("_")[0])
        if za is None:
            continue
        for r in livechart._rows(p):
            e = livechart._f(r.get("energy"))
            if e is None:
                continue
            name = states.lookup(*za, r.get("p_energy", ""), r.get("p_energy_shift", ""), r.get("half_life_sec", ""))
            if name is None:
                continue
            dz, dn = livechart._f(r.get("d_z")), livechart._f(r.get("d_n"))
            out[name].append(Transition(
                e, livechart._f(r.get("unc_en")), livechart._f(r.get("start_level_energy")),
                livechart._f(r.get("end_level_energy")), (r.get("decay") or "").strip(),
                None if dz is None or dn is None else (int(dz), int(dz + dn)), livechart._pct(r.get("intensity"))))
    return out


def _daughter_name(za: tuple[int, int] | None) -> str | None:
    if za is None:
        return None
    try:
        return names.canonical_name(za[0], za[1], 0)
    except (KeyError, ValueError, names.NuclideNameError):
        return None


def _record(line: dict, match: str, cands: list[Transition]) -> dict:
    rec = {"nuclide": line["nuclide"], "energy_kev": line["energy_kev"], "line_source": line["source"],
           "match": match}
    if line.get("decay_mode"):
        rec["decay_mode"] = line["decay_mode"]
    if line.get("intensity") is not None:
        rec["line_intensity"] = line["intensity"]
    daughter = _daughter_name(cands[0].daughter)
    if daughter:
        rec["daughter"] = daughter
    pairs = list(dict.fromkeys(c.levels for c in cands))
    if match == "ambiguous":
        rec["candidates"] = [list(p) for p in pairs[:MAX_CANDIDATES]]
    else:
        rec["start_level_kev"], rec["end_level_kev"] = pairs[0]
    return rec


def place_exact(line: dict, trans: list[Transition]) -> dict | None:
    """ENSDF-Linie: ihre eigene Zeile (Energie, Zerfallsart, notfalls Intensität)."""
    e, mode = line["energy_kev"], line.get("decay_mode") or ""
    cands = [t for t in trans if abs(t.energy_kev - e) < 1e-6 and (not mode or t.decay_mode == mode)]
    if len({c.levels for c in cands}) > 1:
        same = [c for c in cands if c.intensity == line.get("intensity")]
        cands = same or cands
    cands = [c for c in cands if c.placed]
    if not cands:
        return None
    return _record(line, "exact" if len({c.levels for c in cands}) == 1 else "ambiguous", cands)


def place_by_energy(line: dict, trans: list[Transition]) -> dict | None:
    """Linie einer anderen Quelle: Übergang derselben Tochter mit passender Energie, sonst mehrdeutig."""
    e, u = line["energy_kev"], line.get("energy_kev_unc") or 0.0
    daughter = None
    if line.get("origin"):
        try:
            z, a, _iso = names.parse(str(line["origin"]))
            daughter = (z, a)
        except names.NuclideNameError:
            daughter = None

    def tol(t: Transition) -> float:
        return max(MIN_TOL_KEV, SIGMAS * math.hypot(u, t.energy_kev_unc or 0.0))
    cands = [t for t in trans if t.placed and (daughter is None or t.daughter == daughter)
             and abs(t.energy_kev - e) <= tol(t)]
    if not cands:
        return None
    cands.sort(key=lambda t: abs(t.energy_kev - e))
    if len({c.levels for c in cands}) == 1:
        return _record(line, "energy", cands)
    it = line.get("intensity")
    fit = [c for c in cands if it and c.intensity and 1 / INTENSITY_FACTOR <= c.intensity / it <= INTENSITY_FACTOR]
    if len({c.levels for c in fit}) == 1:
        return _record(line, "energy_intensity", fit)
    return _record(line, "ambiguous", cands)


def run(root: Path, src_dir: Path) -> dict:
    root, src_dir = Path(root), Path(src_dir)
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Zwischenspeicher fehlt: {src_dir} (python -m nucdb.importers.livechart_fetch)")
    from ..db import NucDB
    db = NucDB(root, overlay=False, sources="all")
    trans = transitions(db, src_dir)
    lines = [r for r in read_file(root / "decay_gamma.json")[1] if r.get("radiation") == "G"]
    out: list[dict] = []
    counts: Counter = Counter()
    for line in lines:
        t = trans.get(line["nuclide"], [])
        rec = place_exact(line, t) if line.get("source") == livechart.SOURCE else place_by_energy(line, t)
        counts[(line.get("source"), rec["match"] if rec else "none")] += 1
        if rec:
            out.append(rec)
    n = common.replace_records(root, "decay_placement", SOURCE, out)
    common.upsert_source(root, {**SOURCE_RECORD, "file_name": "Zwischenspeicher der LiveChart-API (*_g.csv)",
                                "retrieved_at": common.now()[:10]})
    by_src: dict[str, Counter] = defaultdict(Counter)
    for (src, match), k in counts.items():
        by_src[src][match] += k
    detail = "; ".join(f"{src}: " + ", ".join(f"{m} {k}" for m, k in sorted(c.items())) for src, c in sorted(by_src.items()))
    summary = f"Niveauzuordnung (ENSDF-LEVELS): {n} Gammalinien zugeordnet ({detail})"
    common.log_import(root, SOURCE, summary)
    return {"counts": dict(counts), "records": n, "summary": summary}
