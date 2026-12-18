"""Prompt-Gammas aus EGAF (Evaluated Gamma-ray Activation File, IAEA/LBNL, Budapester Forschungsreaktor).

Liest die JSON-Dateien, die das Python-Paket ``pyEGAF`` mitbringt (``pip install pyEGAF``; importiert wird es
nicht, gelesen werden nur die Dateien), oder einen Ordner mit ``j_EGAF_*.json``. Schreibt nach
``prompt_gamma.json`` mit Quelle ``EGAF``, weiter strikt getrennt von den Zerfallslinien. Je Linie zusätzlich:
Kennzeichen ``primary``, Start- und Endniveau, Einfangniveau (Neutronenseparationsenergie), Intensität pro
Einfang, isotopischer Querschnitt, Multipolarität, Konversionskoeffizient.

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
    n = common.replace_records(root, "prompt_gamma", SOURCE, recs)
    common.upsert_source(root, {**SOURCE_RECORD, "file_name": f"{d.name}/j_EGAF_*.json ({len(targets)} Dateien)",
                                "retrieved_at": common.now()[:10]})
    prim = sum(1 for r in recs if r.get("primary"))
    summary = f"EGAF (lokal): {n} Prompt-Gammas für {len(targets)} Targets, davon {prim} primär"
    common.log_import(root, SOURCE, summary)
    return {"lines": n, "targets": len(targets), "primary": prim, "summary": summary}


def fetch(src_dir: Path) -> None:
    """Für ``build --download``: Daten kommen mit pyEGAF, nichts herunterzuladen."""
    if data_dir(src_dir) is None:
        print("EGAF: pyEGAF ist nicht installiert (pip install pyEGAF)")


def compare(db, a: str = SOURCE, b: str = "PGAA-XLS", tol_kev: float = 0.3) -> dict:
    """Linienvergleich zweier Prompt-Quellen: gleiche Targets, Energie innerhalb max(tol, 3σ), Verhältnis σγ."""
    import math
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
        used: set[int] = set()
        for x in la:
            best = None
            for i, y in enumerate(lb):
                if i in used:
                    continue
                tol = max(tol_kev, 3 * math.hypot(x.energy_kev_unc or 0, y.energy_kev_unc or 0))
                d = abs(x.energy_kev - y.energy_kev)
                if d <= tol and (best is None or d < best[0]):
                    best = (d, i)
            if best is None:
                only_a += 1
                continue
            used.add(best[1])
            matched += 1
            y = lb[best[1]]
            if x.sigma_partial_b and y.sigma_partial_b:
                ratios.append(x.sigma_partial_b / y.sigma_partial_b)
        only_b += len(lb) - len(used)
    ratios.sort()
    med = ratios[len(ratios) // 2] if ratios else None
    within = sum(1 for r in ratios if abs(r - 1) <= 0.05)
    return {"targets_a": len(ta), "targets_b": len(tb), "targets_both": len(both), "matched": matched,
            "only_a": only_a, "only_b": only_b, "median_ratio": med, "within_5_percent": within,
            "compared": len(ratios)}
