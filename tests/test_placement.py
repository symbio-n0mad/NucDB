"""Niveauzuordnung der Gammalinien (decay_placement.json), Kaskaden und Summenpeaks.

Alle Zahlen sind erfunden: Die Niveauquelle ist vorerst nicht weitergebbar, deshalb keine Auszüge als Testdaten.
"""

from __future__ import annotations

import csv
import os

import pytest

from nucdb import NucDB, selection
from nucdb.fileformat import write_file
from nucdb.importers import placement
from nucdb.importers.common import upsert_source
from nucdb.locate import PACKAGE_DATA
from nucdb.maintenance import BUILD_STEPS, LOCAL_ONLY, create_base, update_manifest
from nucdb.peaksearch import PeakSearcher, transition_text
from nucdb.validate import validate

Y = 365.2422 * 86400
LC = "ENSDF-LiveChart"
OTHER = "TEST-L"            # steht für DDEP: eigene Energien, Tochter in "origin"

#: (Energie, Unsicherheit, Intensität %, Startniveau, Endniveau)
TRANSITIONS = [
    (1000.0, 0.01, 50.0, 3000.0, 2000.0),
    (2000.0, 0.01, 90.0, 2000.0, 0.0),
    (999.9, 0.01, 0.5, 2999.9, 2000.0),
    (1500.0, 0.01, 10.0, 3500.0, 2000.0),
    (1500.1, 0.01, 10.0, 1500.1, 0.0),
    (700.0, 0.01, 5.0, None, None),          # ohne Niveauangabe
]


def _csv(path):
    cols = ["energy", "unc_en", "intensity", "unc_i", "start_level_energy", "end_level_energy", "p_z", "p_n",
            "p_energy_shift", "p_energy", "half_life_sec", "decay", "d_z", "d_n"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for e, u, i, s, t in TRANSITIONS:
            w.writerow([e, u, i, "", "" if s is None else s, "" if t is None else t, 27, 33, "", 0, 1.6e8, "B-",
                        28, 32])


def _lc(e, i):
    return {"nuclide": "Co-60", "energy_kev": e, "energy_kev_unc": 0.01, "intensity": i, "radiation": "G",
            "decay_mode": "B-", "source": LC}


def _other(e, i, unc=0.02):
    return {"nuclide": "Co-60", "energy_kev": e, "energy_kev_unc": unc, "intensity": i, "radiation": "G",
            "origin": "Ni-60", "source": OTHER}


LINES = [_lc(1000.0, 0.5), _lc(2000.0, 0.9), _lc(1500.0, 0.1), _lc(1500.1, 0.1), _lc(700.0, 0.05),
         _other(1000.05, 0.5), _other(2000.02, 0.9), _other(1500.05, 0.1), _other(1234.0, 0.2),
         {"nuclide": "Co-60", "energy_kev": 7.5, "intensity": 0.2, "radiation": "XK", "source": LC}]


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    r = create_base(tmp_path_factory.mktemp("placement") / "db")
    for key in (LC, OTHER):
        upsert_source(r, {"key": key, "title": "Test", "redistributable": True})
    write_file(r / "nuclides.json", "nuclides", [
        {"name": "Co-60", "z": 27, "a": 60, "decay_source": LC, "values": {"half_life_s": [{"value": 5.27 * Y, "source": LC}]}},
        {"name": "Ni-60", "z": 28, "a": 60, "stable": True}])
    write_file(r / "decay_gamma.json", "decay_gamma", LINES)
    src = tmp_path_factory.mktemp("cache")
    _csv(src / "60co_g.csv")
    res = placement.run(r, src)
    update_manifest(r)
    r.joinpath("_summary.txt").write_text(res["summary"], encoding="utf-8")
    return r


@pytest.fixture()
def db(root):
    return NucDB(root, overlay=False, sources="all")


def line(db, energy, source=LC):
    return next(x for x in db.gammas("Co-60", all_sources=True) if x.source == source and x.energy_kev == energy)


def test_lines_of_the_source_itself(db):
    p = db.placement_of(line(db, 1000.0))
    assert (p.match, p.start_level_kev, p.end_level_kev, p.daughter) == ("exact", 3000.0, 2000.0, "Ni-60")
    assert p.source == "ENSDF-LEVELS" and p.line_source == LC and p.placed
    assert db.placement_of(line(db, 700.0)) is None                        # Quelle nennt keine Niveaus


def test_other_sources_by_energy_never_guessed(db):
    p = db.placement_of(line(db, 2000.02, OTHER))
    assert (p.match, p.start_level_kev, p.end_level_kev) == ("energy", 2000.0, 0.0)
    p = db.placement_of(line(db, 1000.05, OTHER))                          # 1000,0 und 999,9 passen
    assert (p.match, p.start_level_kev) == ("energy_intensity", 3000.0)    # nur 1000,0 hat eine passende Intensität
    p = db.placement_of(line(db, 1500.05, OTHER))                          # beide gleich stark: mehrdeutig
    assert p.ambiguous and not p.placed and set(p.candidates) == {(3500.0, 2000.0), (1500.1, 0.0)}
    assert transition_text(p) == "mehrdeutig (2)"
    assert db.placement_of(line(db, 1234.0, OTHER)) is None
    xk = next(x for x in db.gammas("Co-60") if x.fields.get("radiation") == "XK")
    assert db.placement_of(xk) is None


def test_cascade_and_sum_peaks(db):
    s = PeakSearcher(db)
    g2000 = line(db, 2000.0)
    parts = s.cascade(g2000)
    assert [(c.line.energy_kev, c.position, c.sum_kev) for c in parts] == [(1000.0, "before", 3000.0),
                                                                          (1500.0, "before", 3500.0)]
    assert s.cascade_text(g2000) == "1000.0 (Σ 3000.0); 1500.0 (Σ 3500.0)"
    assert [(c.line.energy_kev, c.position) for c in s.cascade(line(db, 1000.0))] == [(2000.0, "after")]
    assert transition_text(s.placement(g2000)) == "2000.0 → 0.0"
    assert s.cascade(line(db, 700.0)) == []


def test_only_local(root, db):
    assert db.source("ENSDF-LEVELS").get("redistributable") is False
    errs = [i for i in validate(root, distributable=True) if i.level == "error"]
    assert errs and any("ENSDF-LEVELS" in str(i) for i in errs)
    assert not [i for i in validate(root) if i.level == "error"]
    assert "placement" in LOCAL_ONLY and [s[0] for s in BUILD_STEPS].index("placement") > \
        [s[0] for s in BUILD_STEPS].index("ddep")
    packaged = NucDB(PACKAGE_DATA, overlay=False, sources="all")
    assert not (PACKAGE_DATA / "decay_placement.json").exists() and not packaged.has_placements()


def test_source_can_be_disabled(root):
    selection.save_disabled(["ENSDF-LEVELS"])
    db = NucDB(root, overlay=False)
    assert not db.has_placements() and db.placement_of(line(db, 1000.0)) is None
    effects = selection.SourceIndex(root).effects("ENSDF-LEVELS")
    assert [e.label for e in effects] == ["Niveauzuordnung der Gammalinien"]


def test_summary(root):
    text = root.joinpath("_summary.txt").read_text(encoding="utf-8")
    assert "ENSDF-LiveChart: exact 4, none 1" in text and "TEST-L: ambiguous 1, energy 1, energy_intensity 1, none 1" in text


# --- Peak-Suche (Qt offscreen) ------------------------------------------------------------------
@pytest.fixture()
def qt(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from nucdb.gui.peak_tab import PeakTab
    app = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "peak.ini")
    monkeypatch.setattr(PeakTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))
    return app, PeakTab


def test_peak_columns_off_by_default_and_remembered(qt, db):
    _app, PeakTab = qt
    t = PeakTab(db)
    assert t.level_columns_shown() == {"transition": False, "cascade": False}
    t.energy.setText("2000")
    t.search()
    before = t.table_rows()
    assert "Übergang keV" not in before[0]                                 # ausgeschaltet wie bisher
    t.level_checks["transition"].setChecked(True)
    t.level_checks["cascade"].setChecked(True)
    rows = t.table_rows()
    head = rows[0]
    row = next(r for r in rows[1:] if r[head.index("Quelle")] == LC and r[head.index("erwartet keV")] == "2000")
    assert row[head.index("Übergang keV")] == "2000.0 → 0.0"
    assert row[head.index("Kaskade keV (Σ Summenpeak)")] == "1000.0 (Σ 3000.0); 1500.0 (Σ 3500.0)"
    assert PeakTab(db).level_columns_shown() == {"transition": True, "cascade": True}


def test_peak_columns_need_local_database(qt):
    _app, PeakTab = qt
    t = PeakTab(NucDB(PACKAGE_DATA, overlay=False, sources="all"))
    assert not any(cb.isEnabled() for cb in t.level_checks.values())
    assert "--local" in t.level_checks["transition"].toolTip()
    assert t.level_columns_shown() == {"transition": False, "cascade": False}
