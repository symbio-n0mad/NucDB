"""Kernniveaus und Gammaübergänge (ENSDF, adoptierte Niveaus) aus dem Zwischenspeicher der LiveChart-API.

Schreibt ``levels.json`` und ``level_gammas.json`` (Spezifikation 4.7b und 4.7c). Quelle ist ``ENSDF-LEVELS``,
vorerst nicht weitergebbar; der Bauschritt läuft nur für lokale Datenbanken. Fehlt der Zwischenspeicher,
bleibt die Datenbank ohne Niveaus (holen mit ``nucdb fetch levels``).

Ein Kern steht unter dem Namen seines Grundzustands (``Ba-137``, auch für das Niveau von Ba-137m).
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from pathlib import Path

from .. import names
from . import common
from .livechart import _f
from .placement import SOURCE, SOURCE_RECORD

#: Höchstens so viele Zerfallsarten nennt die API je Niveau
MAX_DECAYS = 3


def read_csv(path: Path) -> list[dict]:
    """Antwort der API lesen; „0“ oder ein Fehlercode ergibt eine leere Liste. Doppelte Spalten: ``_2``."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("z,n,"):
        return []
    reader = csv.reader(io.StringIO(text))
    seen: Counter = Counter()
    cols = []
    for h in next(reader):
        seen[h] += 1
        cols.append(h if seen[h] == 1 else f"{h}_{seen[h]}")
    return [dict(zip(cols, row)) for row in reader if row]


def _text(x) -> str | None:
    x = (x or "").strip()
    return x or None


def _int(x) -> int | None:
    v = _f(x)
    return None if v is None else int(v)


def _put(rec: dict, key: str, value) -> None:
    if value is not None and value != "":
        rec[key] = value


def level_record(name: str, r: dict) -> dict | None:
    e = _f(r.get("energy"))
    idx = _int(r.get("idx"))
    if e is None or idx is None:
        return None
    rec: dict = {"nuclide": name, "index": idx, "energy_kev": e}
    _put(rec, "energy_kev_unc", _f(r.get("unc_e")))
    _put(rec, "energy_shift", _text(r.get("energy_shift")))       # Niveau über unbekanntem Niveau X, Y …
    _put(rec, "jp", _text(r.get("jp")))
    hl = _text(r.get("half_life"))
    if hl and hl.upper() == "STABLE":
        rec["stable"] = True
    else:
        _put(rec, "half_life_s", _f(r.get("half_life_sec")))
        _put(rec, "half_life_s_unc", _f(r.get("unc_hl_2")))
        _put(rec, "half_life_flag", _text(r.get("operator_hl")))   # GT, LT, AP … wie in der Quelle
        if hl and rec.get("half_life_s") is None:
            _put(rec, "half_life_text", " ".join(x for x in (hl, _text(r.get("unit_hl"))) if x))
    decays = []
    for i in range(1, MAX_DECAYS + 1):
        mode = _text(r.get(f"decay_{i}"))
        if not mode:
            continue
        d: dict = {"mode": mode}
        _put(d, "percent", _f(r.get(f"decay_{i}_%")))
        _put(d, "percent_unc", _f(r.get(f"unc_{i}")))
        decays.append(d)
    if decays:
        rec["decays"] = decays
    return rec


def gamma_record(name: str, r: dict) -> dict | None:
    e = _f(r.get("energy"))
    si, ei = _int(r.get("start_level_idx")), _int(r.get("end_level_idx"))
    if e is None or si is None or ei is None:
        return None
    rec: dict = {"nuclide": name, "start_index": si, "end_index": ei, "energy_kev": e}
    _put(rec, "energy_kev_unc", _f(r.get("unc_en")))
    _put(rec, "start_level_kev", _f(r.get("start_level_energy")))
    _put(rec, "end_level_kev", _f(r.get("end_level_energy")))
    _put(rec, "relative_intensity", _f(r.get("relative_intensity")))
    _put(rec, "relative_intensity_unc", _f(r.get("unc_ri")))
    _put(rec, "multipolarity", _text(r.get("multipolarity")))
    _put(rec, "mixing_ratio", _f(r.get("mixing_ratio")))
    _put(rec, "mixing_ratio_unc", _f(r.get("unc_mr")))
    _put(rec, "conversion_coeff", _f(r.get("tot_conv_coeff")))
    _put(rec, "conversion_coeff_unc", _f(r.get("tce_unc")))
    return rec


def run(root: Path, src_dir: Path) -> dict:
    root, src_dir = Path(root), Path(src_dir)
    if not src_dir.is_dir() or not any(src_dir.glob("*_levels.csv")):
        return {"levels": 0, "gammas": 0, "nuclei": 0,
                "summary": f"Niveaudaten (ENSDF-LEVELS): kein Zwischenspeicher in {src_dir}, übersprungen "
                           "(holen mit: nucdb fetch levels)"}
    levels: list[dict] = []
    gammas: list[dict] = []
    nuclei = 0
    evaluated: dict[str, str] = {}
    for p in sorted(src_dir.glob("*_levels.csv")):
        rows = read_csv(p)
        if not rows:
            continue
        try:
            name = names.canonical_name(int(rows[0]["z"]), int(rows[0]["z"]) + int(rows[0]["n"]), 0)
        except (KeyError, ValueError, names.NuclideNameError):
            continue
        nuclei += 1
        levels.extend(rec for r in rows if (rec := level_record(name, r)))
        cut = _text(rows[0].get("ENSDF_publication_cut-off"))
        if cut:
            evaluated[name] = cut
        g = p.with_name(p.name.replace("_levels.csv", "_gammas.csv"))
        if g.is_file():
            gammas.extend(rec for r in read_csv(g) if (rec := gamma_record(name, r)))
    nl = common.replace_records(root, "levels", SOURCE, levels)
    ng = common.replace_records(root, "level_gammas", SOURCE, gammas)
    common.upsert_source(root, {**SOURCE_RECORD, "file_name": "Zwischenspeicher der LiveChart-API "
                                "(*_g.csv; levels/*_levels.csv, *_gammas.csv)",
                                "retrieved_at": common.now()[:10]})
    summary = f"Niveaudaten (ENSDF-LEVELS): {nuclei} Kerne, {nl} Niveaus, {ng} Gammaübergänge"
    common.log_import(root, SOURCE, summary)
    return {"levels": nl, "gammas": ng, "nuclei": nuclei, "summary": summary}


def fetch(src_dir: Path) -> None:
    """Für ``nucdb build --download``: fehlende Antworten holen (Kerne aus der mitgelieferten Datenbank)."""
    from .levels_fetch import fetch as _fetch
    _fetch(src_dir)
