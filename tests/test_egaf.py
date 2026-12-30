"""EGAF-Import (Prompt-Gammas mit Niveaus), Vorrang vor PGAA-XLS, Linienvergleich, Einfang-Niveauschema.

Die EGAF-Dateien hier sind erfunden und nur im Aufbau echt (Weitergabe der Daten ungeklärt).
"""

from __future__ import annotations

import json

import pytest

from nucdb import NucDB, levelscheme
from nucdb.fileformat import write_file
from nucdb.importers import egaf
from nucdb.importers.common import upsert_source
from nucdb.locate import PACKAGE_DATA
from nucdb.maintenance import BUILD_STEPS, LOCAL_ONLY, create_base, update_manifest
from nucdb.peaksearch import PeakSearcher
from nucdb.validate import validate


def _gamma(e, si, ei, es, ee, sig, pop, kind, mult=None):
    return {"gammaEnergy": e, "dGammaEnergy": 0.01, "levelIndexInitial": si, "levelIndexFinal": ei,
            "levelEnergyInitial": es, "levelEnergyFinal": ee, "gammaTransitionType": kind,
            "gammaAbsoluteIntensities": [{"partialElementalCrossSection": sig, "dPartialElementalCrossSection": sig / 50,
                                          "partialIsotopicCrossSection": sig * 1.1, "populationPerNeutronCapture": pop}],
            "multipolarity": mult, "multipolarityIsTentative": mult == "E1",
            "calculatedTotalInternalConversionCoefficient": 0.002 if mult else 0.0}


def _dataset():
    """Erfundenes X-100(n,γ)X-101 – Ag-109 → Ag-110 als Kerne, Zahlen ausgedacht."""
    levels = [
        {"levelIndex": 0, "levelEnergy": 0.0, "gammaDecay": []},
        {"levelIndex": 1, "levelEnergy": 100.0, "gammaDecay": [_gamma(100.0, 1, 0, 100.0, 0.0, 1.5, 0.5, "secondary", "M1")]},
        {"levelIndex": 2, "levelEnergy": 600.0, "gammaDecay": [_gamma(500.0, 2, 1, 600.0, 100.0, 0.9, 0.3, "secondary", "E1"),
                                                             _gamma(600.0, 2, 0, 600.0, 0.0, 0.3, 0.1, "secondary")]},
        {"levelIndex": 3, "levelEnergy": 6800.0, "gammaDecay": [_gamma(6199.9, 3, 2, 6800.0, 600.0, 1.2, 0.4, "primary"),
                                                              _gamma(6700.0, 3, 1, 6800.0, 100.0, 0.5, 0.15, "primary")]},
    ]
    return {"nucleusID": "Ag110", "nucleusZ": 47, "nucleusA": 110, "nucleusTargetZ": 47, "nucleusTargetA": 109,
            "nucleusTargetElement": "Ag", "recordQ": [{"energyNeutronSeparationEGAF": 6800.0}],
            "neutronCaptureNormalization": [{"normalizationRecord": [{"adoptedTotalThermalCaptureCrossSection": 3.0}]}],
            "levelScheme": levels}


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    src = tmp_path_factory.mktemp("egaf")
    (src / "j_EGAF_Ag109_NG_Ag110.json").write_text(json.dumps(_dataset()), encoding="utf-8")
    r = create_base(tmp_path_factory.mktemp("egafdb") / "db")
    upsert_source(r, {"key": "OLD", "title": "ältere Liste", "redistributable": True})
    write_file(r / "nuclides.json", "nuclides", [
        {"name": "Ag-109", "z": 47, "a": 109, "stable": True}, {"name": "Ag-110", "z": 47, "a": 110},
        {"name": "Ag-107", "z": 47, "a": 107, "stable": True}])
    write_file(r / "prompt_gamma.json", "prompt_gamma", [
        {"target": "Ag-109", "product": "Ag-110", "element": "Ag", "energy_kev": 500.02, "sigma_partial_b": 0.93,
         "k0": 0.042, "k0_unc": 0.001, "source": "PGAA-XLS"},
        {"target": "Ag-109", "product": "Ag-110", "element": "Ag", "energy_kev": 4321.0, "sigma_partial_b": 0.01,
         "source": "PGAA-XLS"},
        {"target": "Ag-107", "product": "Ag-108", "element": "Ag", "energy_kev": 198.7, "sigma_partial_b": 0.2,
         "source": "PGAA-XLS"}])
    upsert_source(r, {"key": "PGAA-XLS", "title": "Excel", "redistributable": False})
    res = egaf.run(r, src)
    update_manifest(r)
    r.joinpath("_summary.txt").write_text(res["summary"], encoding="utf-8")
    return r


@pytest.fixture()
def db(root):
    return NucDB(root, overlay=False, sources="all")


def test_import(root, db):
    assert root.joinpath("_summary.txt").read_text(encoding="utf-8") == \
        "EGAF (lokal): 5 Prompt-Gammas für 1 Targets, davon 2 primär, k0 aus PGAA-XLS für 1"
    p = next(x for x in db.prompt_gammas(target="Ag-109") if x.energy_kev == 6199.9)
    assert (p.source, p.product, p.element, p.sigma_partial_b) == ("EGAF", "Ag-110", "Ag", 1.2)
    f = p.fields
    assert f["primary"] is True and f["start_level_kev"] == 6800.0 and f["end_level_kev"] == 600.0
    assert f["capture_state_kev"] == 6800.0 and f["per_capture"] == 0.4 and f["sigma_isotopic_b"] == pytest.approx(1.32)
    s = next(x for x in db.prompt_gammas(target="Ag-109") if x.energy_kev == 500.0)
    assert s.fields["primary"] is False and s.fields["multipolarity"] == "(E1)" and s.fields["conversion_coeff"] == 0.002
    assert (s.k0, s.k0_unc, s.fields["k0_source"]) == (0.042, 0.001, "PGAA-XLS") and p.k0 is None
    assert db.source("EGAF").get("redistributable") is False


def test_egaf_preferred_over_excel(db):
    assert {x.source for x in db.prompt_gammas(target="Ag-109")} == {"EGAF"}
    assert {x.source for x in db.prompt_gammas(target="Ag-107")} == {"PGAA-XLS"}      # nur dort vorhanden
    assert len(db.prompt_gammas(all_sources=True)) == 8
    assert [m.line.source for m in db.find_prompt_gammas(500.0, 0.1)] == ["EGAF"]
    assert sorted(m.line.source for m in db.find_prompt_gammas(500.0, 0.1, all_sources=True)) == ["EGAF", "PGAA-XLS"]


def test_compare(db):
    c = egaf.compare(db)
    assert (c["targets_both"], c["matched"], c["only_a"], c["only_b"]) == (1, 1, 4, 1)
    assert c["median_ratio"] == pytest.approx(0.9 / 0.93)


def test_only_local(root):
    errs = [i for i in validate(root, distributable=True) if i.level == "error"]
    assert any("prompt_gamma.json" in str(i) and "EGAF" in str(i) for i in errs)
    assert "egaf" in LOCAL_ONLY and BUILD_STEPS[-1][0] == "egaf"
    assert not [x for x in NucDB(PACKAGE_DATA, overlay=False, sources="all").prompt_gammas(all_sources=True)
                if x.source == "EGAF"]


def test_missing_data_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(egaf.importlib.util, "find_spec", lambda name: None)
    r = create_base(tmp_path / "db")
    assert "pip install pyEGAF" in egaf.run(r, tmp_path / "leer")["summary"]


def test_capture_scheme(db):
    assert levelscheme.captures(db, "Ag-110") == ["Ag-109(n,γ)"]
    assert levelscheme.capture_target("ag109 (n,g)") == "Ag-109" and levelscheme.capture_target("Ag-109") is None
    sc = levelscheme.build(db, "Ag-110", "Ag-109(n,γ)")
    assert sc.capture and sc.target == "Ag-109" and sc.q_value_kev == 6800.0
    assert [x.energy_kev for x in sc.levels] == [0.0, 100.0, 600.0, 6800.0]
    assert sc.parent_level.index == levelscheme.CAPTURE_INDEX and sc.parent_level.fields["capture"]
    prim = [t for t in sc.transitions if t.start is sc.parent_level]
    assert sorted((t.energy_kev, t.intensity) for t in prim) == [(6199.9, 0.4), (6700.0, 0.15)]
    casc = levelscheme.build(db, "Ag-110", "Ag-109(n,γ)", levelscheme.SchemeFilter(cascade_kev=500.0))
    assert sorted(t.energy_kev for t in casc.transitions) == [100.0, 500.0, 6199.9]
    s = PeakSearcher(db)
    line = next(x for x in db.prompt_gammas(target="Ag-109") if x.energy_kev == 500.0)
    p = s.placement(line)
    assert (p.start_level_kev, p.end_level_kev) == (600.0, 100.0)
    assert s.cascade_text(line) == "100.0 (Σ 600.0); 6199.9 (Σ 6699.9)"      # nach Intensität pro Einfang


def test_capture_in_tab(db, tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from nucdb.gui.levels_tab import LevelSchemeTab
    app = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "l.ini")
    monkeypatch.setattr(LevelSchemeTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))
    t = LevelSchemeTab(db)                      # ohne levels.json, nur EGAF
    t.show()
    app.processEvents()
    assert t.has_data() and t.show_for("Ag-109", 6199.9, capture=True)
    assert t.data.capture and t.selected[1].energy_kev == 6199.9
    assert [t.parent_combo.itemData(i) for i in range(t.parent_combo.count())] == [None, "Ag-109(n,γ)"]
    assert "pro Einfang" in t.info.toPlainText() and "EGAF" in t.note.text()
    texts = [i.text() for i in t.scene.items() if hasattr(i, "text") and callable(i.text)]
    assert "Einfangzustand" in texts and "Ag-109(n,γ)Ag-110: Einfang thermischer Neutronen" in texts
    assert t.show_for("Ag-109(n,γ)") and not t.show_for("Ag-107(n,γ)")   # Excel-Liste hat keine Niveaus
    t.close()


def test_implausible_values_are_flagged():
    def rec(t, e, i, s):
        return {"target": t, "energy_kev": e, "per_capture": i, "sigma_capture_b": s, "capture_state_kev": 6000.0}
    recs = [rec("Ag-109", 6000.0, 0.9, 3.0), rec("Ag-107", 6000.0, 1.5, 0.04), rec("Ag-107", 100.0, 0.1, 0.04)]
    assert egaf.flag_implausible(recs, {"Ag-109": 2.5, "Ag-107": 40.0}) == (["Ag-107"], ["Ag-107"])
    assert "per_capture_flag" not in recs[0] and "sigma_capture_b_flag" not in recs[0]
    assert all(r["per_capture_flag"] == "?" and r["sigma_capture_b_flag"] == "?" for r in recs[1:])
    assert recs[1]["per_capture"] == 1.5                                    # der Wert der Quelle bleibt
