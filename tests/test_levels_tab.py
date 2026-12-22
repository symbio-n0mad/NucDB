"""Tab „Niveauschema“ (Qt offscreen) und Datenteil nucdb.levelscheme, mit erfundenen Daten.

Die Niveauquelle ist nicht weitergebbar, deshalb keine echten Auszüge: Kern Sn-120 mit erfundenen Niveaus, als
Mutter ein erfundenes In-120 (β⁻) mit zugeordneten Linien.
"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from nucdb import NucDB, levelscheme  # noqa: E402
from nucdb.fileformat import write_file  # noqa: E402
from nucdb.gui.levels_tab import LevelSchemeTab, mult_class  # noqa: E402
from nucdb.importers.common import upsert_source  # noqa: E402
from nucdb.importers.placement import SOURCE_RECORD  # noqa: E402
from nucdb.levelscheme import SchemeFilter  # noqa: E402
from nucdb.locate import PACKAGE_DATA  # noqa: E402
from nucdb.maintenance import create_base, update_manifest  # noqa: E402

LV = "ENSDF-LEVELS"
LEVELS = [(0, 0.0, "0+", None), (1, 1000.0, "2+", 1e-12), (2, 2500.0, "4+", 2e-12), (3, 3000.0, "6+", 5e-9),
          (4, 3200.0, "(1,2)+", None), (5, 50.0, None, None)]
GAMMAS = [(1, 0, 1000.0, 100, "E2"), (2, 1, 1500.0, 100, "E2"), (2, 0, 2500.0, 3.5, "[E4]"),
          (3, 2, 500.0, 100, "M1+E2"), (4, 1, 2200.0, 100, "M1")]
LINES = [(1500.0, 0.9, (2500.0, 1000.0)), (1000.0, 0.95, (1000.0, 0.0)), (500.0, 0.04, (3000.0, 2500.0)),
         (777.0, 0.01, None)]


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    r = create_base(tmp_path_factory.mktemp("scheme") / "db")
    upsert_source(r, {"key": "TEST", "title": "Test", "redistributable": True})
    upsert_source(r, dict(SOURCE_RECORD))
    write_file(r / "nuclides.json", "nuclides", [
        {"name": "In-120", "z": 49, "a": 120, "decay_source": "TEST",
         "values": {"half_life_s": [{"value": 3.0, "source": "TEST"}],
                    "q_beta_minus_kev": [{"value": 5370.0, "source": "TEST"}]}},
        {"name": "Sn-120", "z": 50, "a": 120, "stable": True},
        {"name": "Sn-120m", "z": 50, "a": 120, "isomer": 1,
         "values": {"level_energy_kev": [{"value": 3000.2, "source": "TEST"}],
                    "half_life_s": [{"value": 5e-9, "source": "TEST"}]}}])
    write_file(r / "decay_modes.json", "decay_modes", [
        {"parent": "In-120", "mode": "B-", "daughter": "Sn-120", "branching": 1.0, "source": "TEST"}])
    write_file(r / "decay_gamma.json", "decay_gamma", [
        {"nuclide": "In-120", "energy_kev": e, "intensity": i, "radiation": "G", "source": "TEST"} for e, i, _l in LINES])
    write_file(r / "decay_beta.json", "decay_beta", [
        {"nuclide": "In-120", "type": "B-", "energy_kev": 5370.0 - lv, "intensity": i, "daughter_level_kev": lv,
         "source": "TEST"} for lv, i in ((2500.0, 0.9), (3000.0, 0.05), (1000.0, 0.05))])
    write_file(r / "decay_placement.json", "decay_placement", [
        {"nuclide": "In-120", "energy_kev": e, "line_source": "TEST", "match": "exact", "daughter": "Sn-120",
         "start_level_kev": lv[0], "end_level_kev": lv[1], "source": LV} for e, _i, lv in LINES if lv])
    write_file(r / "levels.json", "levels", [
        dict({"nuclide": "Sn-120", "index": i, "energy_kev": e, "source": LV}, **({"jp": jp} if jp else {}),
             **({"half_life_s": t} if t else {}), **({"stable": True} if i == 0 else {}),
             **({"energy_shift": "X"} if i == 5 else {})) for i, e, jp, t in LEVELS])
    write_file(r / "level_gammas.json", "level_gammas", [
        {"nuclide": "Sn-120", "start_index": s, "end_index": e, "energy_kev": en, "relative_intensity": ri,
         "multipolarity": m, "start_level_kev": LEVELS[s][1], "end_level_kev": LEVELS[e][1], "source": LV}
        for s, e, en, ri, m in GAMMAS])
    update_manifest(r)
    return r


@pytest.fixture(scope="module")
def db(root):
    return NucDB(root, overlay=False, sources="all")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def tab(qapp, db, tmp_path, monkeypatch):
    ini = str(tmp_path / "levels.ini")
    monkeypatch.setattr(LevelSchemeTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))
    t = LevelSchemeTab(db)
    t.resize(1400, 900)
    t.show()
    qapp.processEvents()
    yield t
    t.close()


# --- Datenteil ---------------------------------------------------------------------------------
def test_decay_view(db):
    assert levelscheme.default_view(db, "In-120") == ("Sn-120", "In-120")
    assert levelscheme.default_view(db, "Sn-120m") == ("Sn-120", None)
    assert levelscheme.parents(db, "Sn-120") == ["In-120"]
    sc = levelscheme.build(db, "Sn-120", "In-120")
    assert [x.energy_kev for x in sc.levels] == [0.0, 1000.0, 2500.0, 3000.0]       # nur bevölkerte
    assert sc.q_value_kev == 5370.0 and sc.parent_level is None
    assert [(t.energy_kev, t.intensity) for t in sc.transitions] == [(500.0, 0.04), (1500.0, 0.9), (1000.0, 0.95)]
    assert sorted((f.kind, f.level.energy_kev, f.intensity) for f in sc.feedings) == [
        ("B-", 1000.0, 0.05), ("B-", 2500.0, 0.9), ("B-", 3000.0, 0.05)]
    assert [x.energy_kev for x in sc.unplaced] == [777.0]
    assert sc.levels[3].state == "Sn-120m" and sc.levels[0].state == "Sn-120"
    rows = sc.rows()
    assert rows[0][0] == "type" and ["gamma", "2500", "1000", 1500.0, 90.0, 100, "E2", "", "", ""] in rows


def test_nucleus_view_and_filters(db):
    sc = levelscheme.build(db, "Sn-120")
    assert len(sc.levels) == 6 and len(sc.transitions) == 5 and sc.parent is None
    assert levelscheme.build(db, "Sn-120", flt=SchemeFilter(max_levels=3)).hidden_levels == 3
    e2 = levelscheme.build(db, "Sn-120", flt=SchemeFilter(multipolarity="E2"))
    assert sorted(t.energy_kev for t in e2.transitions) == [500.0, 1000.0, 1500.0]   # M1+E2 enthält E2
    assert [x.energy_kev for x in levelscheme.build(db, "Sn-120", flt=SchemeFilter(jp="2+, 4+")).levels] == \
        [0.0, 1000.0, 2500.0]
    assert [x.jp for x in levelscheme.build(db, "Sn-120", flt=SchemeFilter(jp="2+")).levels] == ["0+", "2+"]
    hl = levelscheme.build(db, "Sn-120", flt=SchemeFilter(min_half_life_s=1e-9))
    assert [x.energy_kev for x in hl.levels] == [0.0, 3000.0]
    lv = levelscheme.build(db, "Sn-120", flt=SchemeFilter(level=1, direction="to"))
    assert sorted(t.energy_kev for t in lv.transitions) == [1500.0, 2200.0]
    casc = levelscheme.build(db, "Sn-120", flt=SchemeFilter(cascade_kev=1500.0))
    assert sorted(t.energy_kev for t in casc.transitions) == [500.0, 1000.0, 1500.0]
    assert 3200.0 not in [x.energy_kev for x in casc.levels]
    placed = levelscheme.build(db, "Sn-120", flt=SchemeFilter(placed_only=True))
    assert sorted(t.energy_kev for t in placed.transitions) == [500.0, 1000.0, 1500.0]
    rel = levelscheme.build(db, "Sn-120", flt=SchemeFilter(min_intensity=50))
    assert 2500.0 not in [t.energy_kev for t in rel.transitions]
    f = SchemeFilter(jp="2+", max_levels=10)
    assert SchemeFilter.from_dict(f.to_dict()) == f and f.to_dict() == {"jp": "2+", "max_levels": 10}


def test_side_by_side():
    assert levelscheme.side_by_side([0, 20, 40], 15, 1) == [0, 0, 0]
    assert levelscheme.side_by_side([0, 10, 20], 15, 1) is None
    assert levelscheme.side_by_side([0, 10, 20], 15, 2) == [0, 1, 0]
    assert levelscheme.side_by_side([0, 5, 10], 15, 2) is None


def test_feed_label_placement(tab):
    from PySide6.QtWidgets import QGraphicsSimpleTextItem

    from nucdb.gui.graphics import scheme

    def place(ys):
        items = [(QGraphicsSimpleTextItem("β⁻ 1.0 %"), y) for y in ys]
        shifted = tab._place_feed_labels(items, scheme(tab))
        return shifted, [(t.pos().x(), t.pos().y()) for t, _y in items], items[0][0].boundingRect().height()

    shifted, pos, h = place([0.0, 200.0])                    # Platz genug: über dem eigenen Pfeil
    assert not shifted and [y for _x, y in pos] == [pytest.approx(-h - 1), pytest.approx(200 - h - 1)]
    shifted, pos, h = place([0.0, 0.6 * h, 1.2 * h])         # eng: auf dem eigenen Pfeil, zwei nebeneinander
    assert not shifted
    assert pos[0][1] == pytest.approx(-h - 1) and pos[1][1] == pytest.approx(0.1 * h)
    assert pos[2][1] == pytest.approx(0.7 * h) and pos[2][0] > pos[1][0] == pos[0][0]
    shifted, pos, h = place([0.0, 2.0, 4.0, 6.0, 8.0])       # viel zu eng: auseinandergezogen, Reihenfolge bleibt
    assert shifted and [y for _x, y in pos] == sorted(y for _x, y in pos)
    assert all(b - a >= h - 3 - 1e-6 for (_x, a), (_x2, b) in zip(pos, pos[1:]))


def test_feed_labels_can_be_hidden(tab):
    from PySide6.QtWidgets import QGraphicsSimpleTextItem
    tab.show_scheme("Sn-120", "In-120")

    def texts():
        return [c.text() for it in tab.scene.items() if it.data(0) == "feed" for c in it.childItems()
                if isinstance(c, QGraphicsSimpleTextItem)]
    assert len(texts()) == 3
    tab.feed_labels.setChecked(False)
    assert texts() == [] and tab.settings().value(tab.SETTINGS_FEED_LABELS, type=bool) is False
    assert any(it.data(0) == "feed" for it in tab.scene.items())     # Pfeile und Tooltips bleiben
    tab.feed_labels.setChecked(True)
    assert len(texts()) == 3


def test_spread_labels():
    assert levelscheme.spread([0, 1, 2], 5) == [-4.0, 1.0, 6.0]
    assert levelscheme.spread([0, 100], 5) == [0, 100]
    out = levelscheme.spread([0.0, 0.5, 1.0, 1.5, 30.0], 10)
    assert all(b - a >= 10 - 1e-9 for a, b in zip(out, out[1:]))


def test_mult_class():
    assert [mult_class(m) for m in ("E2", "M1+E2", "(M1)", "[E1]", "E3", "D+Q", None)] == \
        ["E2", "M1+E2", "M1", "E1", "höher", "?", "?"]


# --- Tab ---------------------------------------------------------------------------------------
def test_no_data_explains(qapp, tmp_path, monkeypatch):
    ini = str(tmp_path / "x.ini")
    monkeypatch.setattr(LevelSchemeTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))
    t = LevelSchemeTab(NucDB(PACKAGE_DATA, overlay=False, sources="all"))
    t.show()
    qapp.processEvents()
    assert t.stack.currentWidget() is t.no_data and "nucdb fetch levels" in t.no_data.toPlainText()
    assert not t.show_for("Co-60")
    t.close()


def test_decay_scheme_drawn(tab):
    assert tab.show_for("In-120")
    assert tab.nucleus == "Sn-120" and tab.parent_combo.currentData() == "In-120"
    assert sorted(tab.level_items) == [0, 1, 2, 3] and len(tab.arrow_items) == 3
    texts = [i.text() for i in tab.scene.items() if hasattr(i, "text") and callable(i.text)]
    assert "In-120 → Sn-120" in texts and "β⁻ 90 %" in texts and "1500.0  90 %" in texts
    assert any("nicht maßstäblich" in s for s in texts)          # Q 5370 keV ≫ 3000 keV
    assert "777 keV" in tab.info.toPlainText()                   # Linie ohne Niveau


def test_highlight_from_peak_search_and_click(tab, qapp):
    tab.show_for("In-120", 1500.0)
    kind, t = tab.selected
    assert kind == "transition" and t.energy_kev == 1500.0
    hl = {tab.data.transitions[i].energy_kev for i in tab.highlighted()}
    assert hl == {500.0, 1000.0, 1500.0}
    assert "Σ 2500" in tab.info.toPlainText()                    # Summenpeak 1500 + 1000
    picked = []
    tab.nuclide_selected.connect(picked.append)
    item = tab.level_items[3]
    pos = tab.view.mapFromScene(item.path().pointAtPercent(0.4))
    QTest.mouseClick(tab.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    assert tab.selected == ("level", 3) and picked == ["Sn-120m"] and tab.current_nuclide() == "Sn-120m"
    opened = []
    tab.nuclide_activated.connect(opened.append)
    QTest.mouseDClick(tab.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    assert opened == ["Sn-120m"]


def test_filters_chips_presets(tab):
    tab.show_for("Sn-120")
    assert tab.parent_name is None and not tab.populated.isEnabled() and len(tab.level_items) == 6
    tab.mult.setText("M1")
    tab.apply_filters()
    assert [t.energy_kev for t in tab.data.transitions] == [2200.0, 500.0]      # M1 trifft auch M1+E2
    tab.save_preset("nur M1")
    tab.reset_filters()
    assert tab.mult.text() == "" and len(tab.data.transitions) == 5
    tab.apply_preset("nur M1")
    assert tab.mult.text() == "M1" and list(tab.presets()) == ["nur M1"]
    tab.delete_preset("nur M1")
    assert tab.presets() == {}
    tab.reset_filters()
    tab.set_cascade_filter(1500.0)
    chips = [tab.chips.itemAt(i).widget() for i in range(tab.chips.count()) if tab.chips.itemAt(i).widget()]
    assert [c.text() for c in chips] == ["✕ Kaskaden durch 1500.0 keV"]
    chips[0].click()
    assert tab.flt.cascade_kev is None and len(tab.data.transitions) == 5
    tab.set_level_filter(2, "from")
    assert sorted(t.energy_kev for t in tab.data.transitions) == [1500.0, 2500.0]
    tab.hl_min.setText("1 ns")
    tab.apply_filters()
    assert tab.flt.min_half_life_s == pytest.approx(1e-9)


def test_color_modes_dark_and_export(tab, qapp, tmp_path):
    tab.show_for("In-120")
    for i in range(tab.color_mode.count()):
        tab.color_mode.setCurrentIndex(i)
        assert len(tab.arrow_items) == 3
    assert tab.settings().value(tab.SETTINGS_COLOR) == "mult"
    pal = QPalette(tab.palette())
    pal.setColor(QPalette.ColorRole.Window, QColor("#202124"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#202124"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#e8eaed"))
    tab.setPalette(pal)
    qapp.processEvents()
    assert tab.arrow_items[0][1].pen().color() == QColor("#6fe3d4")     # 500 keV M1+E2 im Dunkeln
    assert tab.arrow_items[1][1].pen().color() == QColor("#ffb86c")     # 1500 keV E2
    for suffix in (".svg", ".png", ".csv"):
        p = tab.export(tmp_path / f"s{suffix}")
        assert p is not None and p.stat().st_size > 100
    assert "ENSDF-LEVELS" in (tmp_path / "s.csv").read_text(encoding="utf-8")


def test_main_window_jump(qapp, db, tmp_path, monkeypatch):
    from nucdb.gui.main_window import MainWindow
    from nucdb.gui.peak_tab import PeakTab
    for cls, name in ((LevelSchemeTab, "l.ini"), (PeakTab, "p.ini")):
        ini = str(tmp_path / name)
        monkeypatch.setattr(cls, "settings", staticmethod(lambda ini=ini: QSettings(ini, QSettings.Format.IniFormat)))
    w = MainWindow(db)
    try:
        w.select_nuclide("In-120")
        assert w.act.show_levels.isEnabled()
        menu = w.act.nuclide_menu("In-120", line_kev=1500.0)
        acts = {a.text(): a for a in menu.actions()}
        assert "In-120 im Niveauschema zeigen" in acts
        acts["Linie 1500 keV im Niveauschema"].trigger()
        assert w.tabs.currentWidget() is w.levels_tab and w.levels_tab.selected[1].energy_kev == 1500.0
        assert w.selected_nuclide() == "In-120"
        w.tabs.setCurrentWidget(w.peak_tab)
        w.peak_tab.energy.setText("1500")
        w.peak_tab.search()
        w.peak_tab.view.selectRow(0)
        assert w.peak_tab.current_hit().line.energy_kev == 1500.0
    finally:
        w.close()


def test_old_level_selection_is_reset(tab):
    tab.show_for("In-120")
    line = tab.level_items[1].pen().color().name()
    tab.selected = ("level", 1)
    tab._apply_selection()
    tab.selected = ("level", 2)
    tab._apply_selection()
    tab.selected = None
    tab._apply_selection()
    assert tab.level_items[1].pen().color().name() == line
    tab.e_max.setText("1.5k")
    tab.read_filters()
    assert tab.e_max.styleSheet()
    tab.e_max.setText("")
    tab.read_filters()
    assert not tab.e_max.styleSheet()


def test_q_value_of_isomer_parent_from_ground_state(tmp_path):
    from nucdb import levelscheme
    r = create_base(tmp_path / "db")
    upsert_source(r, {"key": "TEST", "title": "Test", "redistributable": True})
    upsert_source(r, dict(SOURCE_RECORD))
    write_file(r / "nuclides.json", "nuclides", [
        {"name": "In-120", "z": 49, "a": 120, "decay_source": "TEST",
         "values": {"half_life_s": [{"value": 3.0, "source": "TEST"}],
                    "q_beta_minus_kev": [{"value": 5370.0, "source": "TEST"}]}},
        {"name": "In-120m", "z": 49, "a": 120, "isomer": 1, "decay_source": "TEST",
         "values": {"half_life_s": [{"value": 46.0, "source": "TEST"}],
                    "level_energy_kev": [{"value": 300.0, "source": "TEST"}]}},
        {"name": "Sn-120", "z": 50, "a": 120, "stable": True}])
    write_file(r / "decay_modes.json", "decay_modes", [
        {"parent": "In-120m", "mode": "B-", "daughter": "Sn-120", "branching": 1.0, "source": "TEST"}])
    write_file(r / "levels.json", "levels", [{"nuclide": "Sn-120", "index": 0, "energy_kev": 0.0, "source": LV,
                                              "stable": True}])
    update_manifest(r)
    sc = levelscheme.build(NucDB(r, overlay=False, sources="all"), "Sn-120", "In-120m")
    assert sc.q_value_kev == pytest.approx(5670.0)
