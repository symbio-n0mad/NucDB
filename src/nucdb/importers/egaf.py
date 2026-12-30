"""Prompt-Gammas aus EGAF (Evaluated Gamma-ray Activation File, IAEA/LBNL, Budapester Forschungsreaktor).

Liest die JSON-Dateien, die das Python-Paket ``pyEGAF`` mitbringt (``pip install pyEGAF``; importiert wird es
nicht, gelesen werden nur die Dateien), oder einen Ordner mit ``j_EGAF_*.json``. Schreibt nach
``prompt_gamma.json`` mit Quelle ``EGAF``, weiter strikt getrennt von den Zerfallslinien. Je Linie zusätzlich:
Kennzeichen ``primary``, Start- und Endniveau, Einfangniveau (Neutronenseparationsenergie), Intensität pro
Einfang, isotopischer Querschnitt, Multipolarität, Konversionskoeffizient. k0 nennt EGAF nicht; steht dieselbe Linie
in der Excel-Liste (PGAA-XLS, nach dem Linienvergleich ein Auszug aus EGAF), wird ihr k0 übernommen (``k0_source``).

Der Code von pyEGAF steht unter BSD-Lizenz; ob die Daten weitergegeben werden dürfen, ist nicht geklärt. Deshalb
``redistributable: false`` und nur in lokalen Datenbanken (KONZEPT Abschnitt 14 und 16).
"""

from __future__ import annotations

import importlib.util
import json
from collections import defaultdict
from pathlib import Path

from .. import names
from . import common

SOURCE = "EGAF"
#: Gilt ein Target in beiden Quellen, sind EGAF-Linien vorzuziehen (siehe NucDB.prompt_gammas)
PROMPT_PRIORITY = ("EGAF", "PGAA-XLS")

SOURCE_RECORD = {
    "key": SOURCE,
    "title": "Evaluated Gamma-ray Activation File (EGAF): Prompt-Gammas nach Einfang thermischer Neutronen, "
             "245 Targets, mit Niveauschema (über das Python-Paket pyEGAF)",
    "publisher": "IAEA Nuclear Data Section / Lawrence Berkeley National Laboratory",
    "url": "https://github.com/AaronMHurst/python_egaf",
    "license": "Code von pyEGAF: BSD. Weitergabe der Daten nicht geklärt, deshalb nur in lokalen Datenbanken",
    "redistributable": False,
    "citation": "R.B. Firestone et al., Database of Prompt Gamma Rays from Slow Thermal Neutron Capture for "
                "Elemental Analysis, IAEA STI/PUB/1263 (2007); A.M. Hurst, pyEGAF",
}


def data_dir(src_dir: Path | None = None) -> Path | None:
    """Ordner mit den EGAF-JSON-Dateien: ``src_dir``, wenn er welche enthält, sonst der aus pyEGAF."""
    if src_dir is not None and Path(src_dir).is_dir() and any(Path(src_dir).glob("j_EGAF_*.json")):
        return Path(src_dir)
    spec = importlib.util.find_spec("pyEGAF")
    if spec is None or not spec.submodule_search_locations:
        return None
    d = Path(next(iter(spec.submodule_search_locations))) / "EGAF_JSON"
    return d if d.is_dir() else None


def _put(rec: dict, key: str, value) -> None:
    if value is not None and value != "":
        rec[key] = value


def records(path: Path) -> list[dict]:
    """Prompt-Gammas eines EGAF-Datensatzes (ein Target)."""
    d = json.loads(path.read_text(encoding="utf-8"))
    target = names.canonical_name(int(d["nucleusTargetZ"]), int(d["nucleusTargetA"]), 0)
    product = names.canonical_name(int(d["nucleusZ"]), int(d["nucleusA"]), 0)
    q = (d.get("recordQ") or [{}])[0]
    sn = q.get("energyNeutronSeparationEGAF") or q.get("energyNeutronSeparationAME2020")
    norm = ((d.get("neutronCaptureNormalization") or [{}])[0].get("normalizationRecord") or [{}])[0]
    out = []
    for lv in d.get("levelScheme") or []:
        for g in lv.get("gammaDecay") or []:
            e = g.get("gammaEnergy")
            if e is None:
                continue
            ai = (g.get("gammaAbsoluteIntensities") or [{}])[0]
            rec: dict = {"target": target, "product": product, "element": d.get("nucleusTargetElement"),
                         "energy_kev": float(e)}
            _put(rec, "energy_kev_unc", g.get("dGammaEnergy"))
            _put(rec, "sigma_partial_b", ai.get("partialElementalCrossSection"))
            _put(rec, "sigma_partial_b_unc", ai.get("dPartialElementalCrossSection"))
            _put(rec, "sigma_isotopic_b", ai.get("partialIsotopicCrossSection"))
            _put(rec, "sigma_isotopic_b_unc", ai.get("dPartialIsotopicCrossSection"))
            _put(rec, "per_capture", ai.get("populationPerNeutronCapture"))
            _put(rec, "per_capture_unc", ai.get("dPopulationPerNeutronCapture"))
            rec["primary"] = g.get("gammaTransitionType") == "primary"
            _put(rec, "start_level_kev", g.get("levelEnergyInitial"))
            _put(rec, "end_level_kev", g.get("levelEnergyFinal"))
            _put(rec, "capture_state_kev", sn)
            m = g.get("multipolarity")
            if m:
                rec["multipolarity"] = f"({m})" if g.get("multipolarityIsTentative") else m
            _put(rec, "mixing_ratio", g.get("mixingRatio"))
            icc = g.get("calculatedTotalInternalConversionCoefficient")
            if icc:
                rec["conversion_coeff"] = icc
            _put(rec, "sigma_capture_b", norm.get("adoptedTotalThermalCaptureCrossSection"))
            out.append(rec)
    return out


def match_lines(a: list[tuple[float, float | None]], b: list[tuple[float, float | None]],
                tol_kev: float = 0.3) -> dict[int, int]:
    """Linien zweier Listen eines Targets paaren: (Energie, Unsicherheit) je Liste → {Index a: Index b}.

    Nächster Partner innerhalb max(tol, 3σ), jede Linie höchstens einmal."""
    import math
    out: dict[int, int] = {}
    used: set[int] = set()
    for i, (ea, ua) in enumerate(a):
        best = None
        for j, (eb, ub) in enumerate(b):
            if j in used:
                continue
            d = abs(ea - eb)
            if d <= max(tol_kev, 3 * math.hypot(ua or 0, ub or 0)) and (best is None or d < best[0]):
                best = (d, j)
        if best is not None:
            used.add(best[1])
            out[i] = best[1]
    return out


def _add_k0(root: Path, recs: list[dict]) -> int:
    """k0 (Bezug H, Komparator) aus der Excel-Liste übernehmen; EGAF selbst nennt keinen. Gekennzeichnet mit k0_source."""
    from ..fileformat import read_file
    p = root / "prompt_gamma.json"
    if not p.is_file():
        return 0
    xls: dict[str, list[dict]] = defaultdict(list)
    for r in read_file(p)[1]:
        if r.get("source") == "PGAA-XLS" and r.get("k0") is not None:
            xls[r.get("target")].append(r)
    mine: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        mine[r["target"]].append(r)
    n = 0
    for t, la in mine.items():
        lb = xls.get(t)
        if not lb:
            continue
        pairs = match_lines([(r["energy_kev"], r.get("energy_kev_unc")) for r in la],
                            [(r["energy_kev"], r.get("energy_kev_unc")) for r in lb])
        for i, j in pairs.items():
            la[i]["k0"] = lb[j]["k0"]
            if lb[j].get("k0_unc") is not None:
                la[i]["k0_unc"] = lb[j]["k0_unc"]
            la[i]["k0_source"] = "PGAA-XLS"
            n += 1
    return n


#: Energie der Gammas je Einfang höchstens Neutronenseparationsenergie × Faktor (Spielraum für Messfehler)
MAX_ENERGY_SUM = 1.15
#: σγ gilt als falsch, wenn es um mehr als diesen Faktor von ENDF/B abweicht (EGAF verwechselt teils b und mb)
MAX_SIGMA_RATIO = 10.0


def flag_implausible(recs: list[dict], sigma_ref: dict[str, float]) -> tuple[list[str], list[str]]:
    """Unmögliche Werte mit ``…_flag: "?"`` kennzeichnen (sie bleiben stehen). Liefert die betroffenen Targets.

    * ``per_capture``: Summe E·I aller Gammas eines Targets über der Neutronenseparationsenergie;
    * ``sigma_capture_b``: mehr als Faktor 10 neben ENDF/B (``sigma_ref``).
    """
    by: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        by[r["target"]].append(r)
    bad_i, bad_s = [], []
    for t, lines in by.items():
        sn = lines[0].get("capture_state_kev")
        if sn and sum((r.get("per_capture") or 0.0) * r["energy_kev"] for r in lines) > MAX_ENERGY_SUM * sn:
            bad_i.append(t)
            for r in lines:
                if r.get("per_capture") is not None:
                    r["per_capture_flag"] = "?"
        s, ref = lines[0].get("sigma_capture_b"), sigma_ref.get(t)
        if s and ref and not 1 / MAX_SIGMA_RATIO <= s / ref <= MAX_SIGMA_RATIO:
            bad_s.append(t)
            for r in lines:
                r["sigma_capture_b_flag"] = "?"
    return sorted(bad_i, key=names.sort_key), sorted(bad_s, key=names.sort_key)


def _endf_sigma(root: Path) -> dict[str, float]:
    from ..fileformat import read_file
    out = {}
    for n in read_file(root / "nuclides.json")[1]:
        for v in (n.get("values") or {}).get("sigma_capture_b") or []:
            if str(v.get("source", "")).startswith("ENDF") and v.get("value"):
                out[n["name"]] = float(v["value"])
    return out


def run(root: Path, src_dir: Path | None = None) -> dict:
    root = Path(root)
    d = data_dir(src_dir)
    if d is None:
        return {"lines": 0, "targets": 0,
                "summary": "EGAF: keine Daten gefunden, übersprungen (pip install pyEGAF)"}
    recs: list[dict] = []
    targets = set()
    for p in sorted(d.glob("j_EGAF_*.json")):
        r = records(p)
        recs.extend(r)
        if r:
            targets.add(r[0]["target"])
    n_k0 = _add_k0(root, recs)
    bad_i, bad_s = flag_implausible(recs, _endf_sigma(root))
    n = common.replace_records(root, "prompt_gamma", SOURCE, recs)
    common.upsert_source(root, {**SOURCE_RECORD, "file_name": f"{d.name}/j_EGAF_*.json ({len(targets)} Dateien)",
                                "retrieved_at": common.now()[:10]})
    prim = sum(1 for r in recs if r.get("primary"))
    summary = f"EGAF (lokal): {n} Prompt-Gammas für {len(targets)} Targets, davon {prim} primär" + \
        (f", k0 aus PGAA-XLS für {n_k0}" if n_k0 else "") + \
        (f"; unplausibel: Intensität je Einfang bei {len(bad_i)}, σγ bei {len(bad_s)} Targets" if bad_i or bad_s else "")
    common.log_import(root, SOURCE, summary)
    return {"lines": n, "targets": len(targets), "primary": prim, "k0": n_k0, "summary": summary}


def fetch(src_dir: Path) -> None:
    """Für ``build --download``: Daten kommen mit pyEGAF, nichts herunterzuladen."""
    if data_dir(src_dir) is None:
        print("EGAF: pyEGAF ist nicht installiert (pip install pyEGAF)")


def compare(db, a: str = SOURCE, b: str = "PGAA-XLS", tol_kev: float = 0.3) -> dict:
    """Linienvergleich zweier Prompt-Quellen: gleiche Targets, Energie innerhalb max(tol, 3σ), Verhältnis σγ."""
    by: dict[tuple[str, str], list] = defaultdict(list)
    for x in db.prompt_gammas(all_sources=True):
        if x.source in (a, b):
            by[(x.source, x.target)].append(x)
    ta = {t for s, t in by if s == a}
    tb = {t for s, t in by if s == b}
    both = sorted(ta & tb, key=names.sort_key)
    matched = only_a = only_b = 0
    ratios: list[float] = []
    for t in both:
        la = sorted(by[(a, t)], key=lambda x: x.energy_kev)
        lb = sorted(by[(b, t)], key=lambda x: x.energy_kev)
        pairs = match_lines([(x.energy_kev, x.energy_kev_unc) for x in la], [(y.energy_kev, y.energy_kev_unc) for y in lb],
                            tol_kev)
        matched += len(pairs)
        only_a += len(la) - len(pairs)
        only_b += len(lb) - len(pairs)
        for i, j in pairs.items():
            if la[i].sigma_partial_b and lb[j].sigma_partial_b:
                ratios.append(la[i].sigma_partial_b / lb[j].sigma_partial_b)
    ratios.sort()
    med = ratios[len(ratios) // 2] if ratios else None
    within = sum(1 for r in ratios if abs(r - 1) <= 0.05)
    return {"targets_a": len(ta), "targets_b": len(tb), "targets_both": len(both), "matched": matched,
            "only_a": only_a, "only_b": only_b, "median_ratio": med, "within_5_percent": within,
            "compared": len(ratios)}
