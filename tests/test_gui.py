"""Editor-Oberfläche, ohne Bildschirm (Qt offscreen). Übersprungen, wenn PySide6 fehlt."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from nucdb import NucDB  # noqa: E402
from nucdb.curation import Curation  # noqa: E402
from nucdb.gui.dialogs import parse_decays  # noqa: E402
from nucdb.gui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _peak_settings(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from nucdb.gui.peak_tab import PeakTab
    ini = str(tmp_path / "peak.ini")
    monkeypatch.setattr(PeakTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))


@pytest.fixture()
def win(qapp, db, dbdir, tmp_path):
    w = MainWindow(db, Curation(tmp_path / "curation", dbdir))
    yield w
    w.close()


def test_browse_and_search(win):
    assert win.nuc_model.rowCount() == 13
    win.search.setText("60Co")
    assert win.current == "Co-60"
    assert win.val_model.rowCount() == 2                     # T½ und Masse (bevorzugt)
    assert win.em_views["gamma"][1].rowCount() == 2
    win.all_sources.setChecked(True)
    assert win.val_model.rowCount() == 3
    win.search.setText("z=1")
    assert win.nuc_proxy.rowCount() == 2


def test_peak_search(win):
    t = win.peak_tab
    t.energy.setText("609,3")
    t.search()
    assert any(h.nuclide == "Bi-214" for h in t.model.rows)


def test_peak_search_multi_filters_tree_export(win, tmp_path):
    t = win.peak_tab
    t.energy.setText("609.3; 1764.5; 1332.5")
    t.search()
    assert t.model.rows[0].nuclide == "Bi-214" and t.model.rows[0].peaks_explained == 2
    t.z_hi.setText("Co")
    t.search()
    assert {h.nuclide for h in t.model.rows} == {"Co-60"}
    assert "aktiv" in t.toggle.text()
    t.z_hi.setText("xyz")                       # ungültig: rot markiert, Filter ignoriert
    t.search()
    assert t.z_hi.styleSheet()
    t.z_hi.clear()
    t.search()
    t.view_mode.setCurrentIndex(1)
    assert t.tree.topLevelItem(0).text(0) == "Bi-214"
    rows = t.current_rows()
    assert rows[0][0] == "Nuklid / Linie" and any("Gegenprobe" in r[0] for r in rows)
    out = tmp_path / "x.csv"
    t.export_csv(str(out))
    assert "Bi-214" in out.read_text(encoding="utf-8-sig")
    t.copy_results()


def test_peak_search_modes_lists_presets(win):
    t = win.peak_tab
    t.energy.setText("1170")
    t.mode.setCurrentIndex(t.mode.findData("plus"))
    t.tol.setText("5")
    t.search()
    assert {h.nuclide for h in t.model.rows} == {"Co-60"}
    t.mode.setCurrentIndex(t.mode.findData("minus"))
    t.search()
    assert t.model.rows == []
    t.mode.setCurrentIndex(t.mode.findData("both"))
    t.energy.setText("2223")
    t.tol_unit.setCurrentIndex(t.tol_unit.findData("%"))
    t.tol.setText("0.1")
    t.list_checks["prompt"].setChecked(True)
    t.search()
    assert [h.list_key for h in t.model.rows] == ["prompt"]
    t.save_preset("NAA", include_energy=False)
    t.reset_filters()
    assert not t.list_checks["prompt"].isChecked() and t.energy.text() == "2223"
    t.apply_preset("NAA")
    assert t.list_checks["prompt"].isChecked() and t.energy.text() == "2223"
    t.delete_preset("NAA")
    assert "NAA" not in t.presets()
    t.add_extra_row("z", "20", "")
    st = t.get_state()
    assert st["extra"] == [["z", "20", ""]]
    t.set_state(st)
    assert len(t._extra_rows) == 1


def test_builtin_preset_long_lived(win):
    from nucdb.gui.peak_tab import BUILTIN_PRESETS
    t = win.peak_tab
    name = next(iter(BUILTIN_PRESETS))
    assert t.preset.findData(name) > 0
    t.energy.setText("609.3")
    t.a_lo.setText("200")
    t.preset.setCurrentIndex(t.preset.findData(name))
    t._preset_chosen()
    assert t.hl_lo.text() == "1 h" and t.hl_parents.isChecked() and t.a_lo.text() == ""
    assert t.energy.text() == "609.3"
    assert not t.btn_del_preset.isEnabled()             # mitgeliefert: nicht löschbar
    assert t.get_state()["hl_parents"] is True
    q = t.build_query()[1]
    assert q.half_life_parents and q.half_life_s[0] == pytest.approx(3600.0)


def test_peak_search_restores_last_state(qapp, db, dbdir, tmp_path):
    w = MainWindow(db, Curation(tmp_path / "curation", dbdir))
    w.peak_tab.energy.setText("609.3")
    w.peak_tab.a_lo.setText("200")
    w.peak_tab.search()
    w.close()
    w2 = MainWindow(db, Curation(tmp_path / "curation", dbdir))
    assert w2.peak_tab.energy.text() == "609.3" and w2.peak_tab.a_lo.text() == "200"
    w2.close()


def test_add_own_gamma_via_dialog(win, db):
    win.select_nuclide("Bi-214")
    d = win.make_emission_dialog("gamma", "1120.29(1) keV")
    d.intensity.setText("45.5")                               # Prozent als Zahl → Fehler bleibt im Dialog
    assert not d.try_accept() and "Bruchteil" in d.error.text()
    d.intensity.setText("14,9 %")
    assert d.try_accept()
    win._after_write("ok")
    assert [e.kind for e in win.ov_model.rows] == ["gamma"]
    assert any(g.user for g in db.gammas("Bi-214"))


def test_central_value_requires_source(win, dbdir):
    win.act.target["central"].trigger()
    assert win.central
    win.select_nuclide("Co-60")
    d = win.make_value_dialog("half_life_s")
    d.value.setText("1925.3(3) d")
    assert not d.try_accept() and "Quelle" in d.error.text()
    d.source.set_key("TEST-B")
    assert d.try_accept()
    win._after_write("ok")
    assert NucDB(dbdir, overlay=False).nuclide("Co-60").preferred("half_life_s").source == "TEST-B"
    assert any(r[0] == "zentral" for r in win.log_model.rows)


def test_parse_decays():
    assert parse_decays("Tc-99m 0.8773 B-\nTc-99 12,27 %\n") == [("Tc-99m", 0.8773, "B-"),
                                                                ("Tc-99", pytest.approx(0.1227))]
    with pytest.raises(ValueError):
        parse_decays("nur-ein-feld")


def test_own_decays_via_dialog(win, db):
    win.act.target["overlay"].trigger()                          # Ziel: Overlay
    assert not win.central
    win.select_nuclide("Po-218")
    d = win.make_own_decays_dialog()
    assert "Pb-214" in d.decays.toPlainText() and "At-218" in d.decays.toPlainText()
    d.decays.setPlainText("Pb-214 100 % A")
    assert d.try_accept()
    win._after_write("ok")
    assert [(m.daughter, m.user) for m in db.decay_modes("Po-218")] == [("Pb-214", True)]
    assert [e.kind for e in win.ov_model.rows] == ["decays"]
    assert win.dec_model.rowCount() == 1


def test_parse_decays_unknown_fraction():
    assert parse_decays("At-218 ? B-") == [("At-218", None, "B-")]


def test_chart_mark_nuclides_without_map(qapp):
    from nucdb.gui.chartviewer import ChartWindow
    cw = ChartWindow(None)
    assert cw.mark_nuclides(["Co-60", "Bi-214"]) == 0      # ohne Karte: gemerkt, später nachgeholt
    assert cw._mark_names == ["Co-60", "Bi-214"]
    cw.close()


def test_every_element_and_neutron_can_be_shown(qapp):
    """Das Neutron (Z = 0) steht nicht in ``db.elements()``; die Anzeige brach dort mit KeyError ab."""
    db = NucDB(overlay=False)
    w = MainWindow(db)
    try:
        first = {}
        for n in db.nuclides():
            first.setdefault(n.z, n.name)
        assert first[0] == "n-1"
        for name in first.values():
            w.show_nuclide(name)
            assert name in w.header.text()
            if w.plot_tab is not None:
                w.plot_tab.panel.show_nuclide(name)
                assert name in w.plot_tab.panel.header.text()
        w.search.setText("Neutron")
        assert w.current == "n-1" and "Neutron" in w.header.text()
        assert [m.daughter for m in w.dec_model.rows] == ["H-1"]
        assert w.em_views["beta"][1].rowCount() == 1
    finally:
        w.close()


def test_decay_lines_with_digit_modes_and_edit_prefill(tmp_path):
    pytest.importorskip("PySide6")
    from nucdb import NucDB
    from nucdb.gui.dialogs import parse_decays
    from nucdb.gui.nuclide_panel import edit_text
    from nucdb.models import Value
    assert parse_decays("Kr-82 1 2B-\nNe-24 ? 24Ne\nSn-132 ? B-") == [
        ("Kr-82", 1.0, "2B-"), ("Ne-24", None, "24Ne"), ("Sn-132", None, "B-")]
    db = NucDB()
    v = Value(value=609.8, source="X", unc=0.6, text="609.8 s 0.6")       # NUBASE-Text: nicht lesbar
    assert edit_text(db, "half_life_s", v) == ("609.8 s", "0.6 s")
    v = Value(value=166339713.06, source="X", unc=25245.5, text="5.2711(0.0008) a")
    assert edit_text(db, "half_life_s", v)[0] == "5.2711(0.0008) a"


def test_search_falls_back_and_hides_stale_selection(win, qapp):
    win.show_nuclide("Co-60")
    win.search.setText("Na")
    win._apply_filter()
    assert win.current != "Co-60"
    win.search.setText("n")                             # n-1 fehlt in den Testdaten: Teilwortsuche
    win._apply_filter()
    assert win.nuc_proxy.rowCount() > 0


def test_restart_command_in_package(monkeypatch):
    import sys
    from types import SimpleNamespace
    from nucdb.gui.app import _restart_command
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    a = SimpleNamespace(db="X", no_overlay=False, curation=None)
    assert _restart_command(a, ["X"])[1:] == ["--db", "X", "editor"]
    assert _restart_command(a, []) == [sys.executable]
