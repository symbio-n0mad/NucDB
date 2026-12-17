"""Quellen ein- und ausschalten: Einstellung, Filterung in der Lese-API, Folgen, Kommandozeile, Editor."""

import json
import os

import pytest

from nucdb import NucDB, selection
from nucdb.cli import main
from nucdb.curation import Curation
from nucdb.fileformat import read_file, write_file
from nucdb.locate import PACKAGE_DATA
from nucdb.maintenance import update_manifest
from nucdb.validate import validate


@pytest.fixture()
def two(dbdir):
    """Testdatenbank mit zwei Quellen: TEST-A ist überall bevorzugt, TEST-B hat nur einen Teil."""
    recs = read_file(dbdir / "nuclides.json")[1]
    co = next(r for r in recs if r["name"] == "Co-60")
    co["decay_source"] = "TEST-A"
    co["values"]["half_life_s"] = [{"value": 1.0, "source": "TEST-A", "preferred": True},
                                   {"value": 3.0, "source": "ZZZ"}, {"value": 2.0, "source": "TEST-B"}]
    next(r for r in recs if r["name"] == "Na-22")["decay_source"] = "TEST-A"
    write_file(dbdir / "nuclides.json", "nuclides", recs)
    write_file(dbdir / "isomer_feeding.json", "isomer_feeding",
               [{"parent": "Co-60", "isomer": "Ni-60m", "fraction": 0.5, "source": "TEST-A"}])
    update_manifest(dbdir)
    return dbdir


def off(*keys):
    selection.save_disabled(keys)


# --- Einstellung ------------------------------------------------------------------------------
def test_setting_file(_user_config):
    assert selection.load_disabled() == frozenset()                      # keine Datei: alles an
    selection.set_enabled("DDEP", False)
    selection.set_enabled("TEST-A", False)
    selection.set_enabled("DDEP", True)
    p = selection.selection_path()
    assert str(p).startswith(str(_user_config))
    assert json.loads(p.read_text(encoding="utf-8")) == {"format": "nucdb/source_selection", "disabled": ["TEST-A"]}
    with pytest.raises(ValueError, match="Grundlagen"):
        selection.set_enabled("CODATA2018", False)


@pytest.mark.parametrize("text", ["", "{kaputt", "[]", '{"disabled": "TEST-A"}', '{"disabled": null}', "\xff"])
def test_damaged_setting_means_all_on(dbdir, text):
    p = selection.selection_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("latin-1"))
    assert NucDB(dbdir, overlay=False).disabled_sources == ()


def test_foundations_and_junk_are_ignored(dbdir):
    p = selection.selection_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"disabled": ["NucDB", "user", 5, "GIBTSNICHT", "TEST-B"]}', encoding="utf-8")
    db = NucDB(dbdir, overlay=False)
    assert db.disabled_sources == ("TEST-B",)
    assert db.special_lines("annihilation")


# --- Lese-API ---------------------------------------------------------------------------------
def test_next_source_takes_over(two):
    off("TEST-A")
    db = NucDB(two, overlay=False)
    assert db.disabled_sources == ("TEST-A",)
    v = db.nuclide("Co-60").values("half_life_s")
    assert [(x.source, x.preferred) for x in v] == [("TEST-B", True), ("ZZZ", False)]
    assert db.nuclide("Co-60").decay_source == "TEST-B"                  # tatsächlich benutzte Quelle
    assert db.nuclide("Na-22").decay_source is None and db.gammas("Na-22") == []
    assert [g.energy_kev for g in db.gammas("Co-60")] == [1332.50]
    assert all(g.source == "TEST-B" for g in db.gammas("Co-60", all_sources=True))
    assert {m.line.source for m in db.find_gammas(1332.5, include_special=False)} == {"TEST-B"}
    assert db.prompt_gammas() == [] and db.decay_modes("Co-60") == []
    assert len(db.nuclides()) == len(NucDB(two, overlay=False, sources="all").nuclides())
    assert "TEST-A" in db.sources()                                      # bleibt für Anzeige und Zitat bekannt


def test_all_sources_ignores_setting(two):
    before = NucDB(two, overlay=False)
    off("TEST-A")
    db = NucDB(two, overlay=False, sources="all")
    assert db.disabled_sources == () and not db.sources_changed()
    assert db.nuclides() == before.nuclides() and db.gammas("Co-60") == before.gammas("Co-60")
    with pytest.raises(ValueError):
        NucDB(two, sources="TEST-A")


def test_unrelated_setting_changes_nothing(two):
    plain = NucDB(two, overlay=False)
    data = plain.nuclides(), plain.gammas("Co-60"), plain.decay_modes("Co-60")
    off("DDEP")                                                          # gibt es in dieser Datenbank nicht
    assert not plain.sources_changed() and not plain.reload_if_changed()
    db = NucDB(two, overlay=False)
    assert db.disabled_sources == () and (db.nuclides(), db.gammas("Co-60"), db.decay_modes("Co-60")) == data


def test_reload_if_changed(two):
    db = NucDB(two, overlay=False)
    assert db.nuclide("Co-60").half_life_s == 1.0
    off("TEST-A")
    assert db.sources_changed() and db.nuclide("Co-60").half_life_s == 1.0
    assert db.reload_if_changed() is True and db.nuclide("Co-60").half_life_s == 2.0
    assert db.reload_if_changed() is False
    off()
    assert db.reload_if_changed() is True and db.nuclide("Co-60").half_life_s == 1.0


def test_own_entries_stay(two, tmp_path):
    db = NucDB(two, overlay=tmp_path / "ov")
    db.user.add_gamma("Na-22", "1274.6 keV", intensity=0.9)
    db.user.add_value("Na-22", "half_life_s", "2.6 a")
    off("TEST-A", "TEST-B")
    assert db.reload_if_changed()
    assert [g.user for g in db.gammas("Na-22")] == [True] and db.nuclide("Na-22").preferred("half_life_s").user


def test_element_values_by_group():
    rec = {"z": 1, "symbol": "H", "source": "NucDB", "atomic_weight_u": 1.008, "atomic_weight_source": "CIAAW2021",
           "sigma_capture_b": 0.33, "sigma_capture_source": "PGAA-XLS"}
    out, = selection.filter_records("elements", [rec], frozenset({"PGAA-XLS"}), [])
    assert out == {"z": 1, "symbol": "H", "source": "NucDB", "atomic_weight_u": 1.008,
                   "atomic_weight_source": "CIAAW2021"}
    assert "sigma_capture_b" in rec                                      # Original unverändert


def test_packaged_database_without_ensdf():
    off("ENSDF-LiveChart")
    db = NucDB(PACKAGE_DATA, overlay=False)
    assert {m.daughter for m in db.decay_modes("Cs-137")} == {"Ba-137", "Ba-137m"}      # Aufteilung bleibt
    assert "Pa-234m" in db.chain("U-238", min_branching=1e-9, include_unknown=False).nuclides
    assert db.gammas("Co-60") == [] and db.nuclide("Co-60").decay_source is None
    assert db.find_gammas(511.0)                                         # Sonderlinien bleiben


@pytest.mark.parametrize("key", ["AME2020", "ENDF-B-VIII.1", "ENSDF-LiveChart", "NUBASE2020"])
def test_packaged_database_each_source_off(key):
    off(key)
    db = NucDB(PACKAGE_DATA, overlay=False)
    assert len(db.nuclides()) == 4454
    assert not any(v.source == key for n in db.nuclides() for q in n.quantities for v in n.values(q))
    assert db.chain("U-238", min_branching=1e-9, include_unknown=False).nuclides[0] == "U-238"
    db.nuclide("U-238").molar_mass(), db.nuclide("U-238").specific_activity(), db.nuclide("U-238").format_half_life()


def test_maintenance_ignores_setting(two, tmp_path):
    before = [str(i) for i in validate(two)]
    off("TEST-A", "TEST-B")
    assert [str(i) for i in validate(two)] == before
    cur = Curation(tmp_path / "curation", two)
    assert cur.central.disabled_sources == () and cur.central.gammas("Na-22")
    cur.add_value("Na-22", "half_life_s", "2.6 a", source="TEST-B", comment="Test")
    assert any(r["source"] == "TEST-A" for r in read_file(two / "decay_gamma.json")[1])


# --- Folgen -----------------------------------------------------------------------------------
def test_effects(two):
    ix = selection.SourceIndex(two)
    eff = {e.label: e for e in ix.effects("TEST-A")}
    g = eff["Gamma- und Röntgenlinien"]
    assert (g.total, g.lost, g.replaced) == (3, 2, (("TEST-B", 1),))     # Co-60 hat Ersatz, Na-22 und Bi-214 nicht
    assert g.text == "Gamma- und Röntgenlinien: 1 Nuklid aus TEST-B, 2 Nuklide ohne Angabe"
    assert selection.breaks_chains(eff.values())
    b = {e.label: e for e in ix.effects("TEST-B")}
    assert b["Massen"].lost == 1 and b["Massen"].text == "Massen: 1 Nuklid ohne Angabe"    # nur TEST-B hat eine
    g = b["Gamma- und Röntgenlinien"]                                    # nicht bevorzugt: nur zum Vergleich da
    assert (g.lost, g.replaced) == (0, ()) and "keine Änderung" in g.text
    assert not selection.breaks_chains(b.values())
    b2 = {e.label: e for e in ix.effects("TEST-B", ["TEST-A"])}          # ist A schon aus, hängt mehr an B
    assert b2["Gamma- und Röntgenlinien"].lost == 1


def test_effects_match_reading_api(two):
    """Die angekündigten Folgen treffen genau ein."""
    eff = {e.label: e for e in selection.SourceIndex(two).effects("TEST-A")}
    full = NucDB(two, overlay=False, sources="all")
    off("TEST-A")
    db = NucDB(two, overlay=False)
    lost = [n.name for n in full.nuclides() if full.gammas(n.name) and not db.gammas(n.name)]
    assert len(lost) == eff["Gamma- und Röntgenlinien"].lost
    lost = [n.name for n in full.nuclides() if full.nuclide(n.name).values("half_life_s")
            and not db.nuclide(n.name).values("half_life_s")]
    assert len(lost) == eff["Halbwertszeiten"].lost


def test_plot_names_disabled_sources(two):
    from nucdb.plotting import PlotSpec, collect
    off("TEST-B")
    assert "abgeschaltet: TEST-B" in collect(NucDB(two, overlay=False), PlotSpec("a", "z")).credit
    off()
    assert "abgeschaltet" not in collect(NucDB(two, overlay=False), PlotSpec("a", "z")).credit


# --- Kommandozeile ----------------------------------------------------------------------------
def run(capsys, *args):
    code = main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli(two, capsys):
    code, out, _ = run(capsys, "--db", two, "sources")
    assert code == 0 and "immer an  CODATA2018" in out and "ohne sie" not in out
    code, out, _ = run(capsys, "--db", two, "sources", "--disable", "test-a")
    assert code == 0 and "ohne sie: Gamma- und Röntgenlinien: 1 Nuklid aus TEST-B" in out and "ACHTUNG" in out
    assert selection.load_disabled() == {"TEST-A"}
    code, out, err = run(capsys, "--db", two, "--no-overlay", "show", "Na-22")
    assert code == 0 and "1274" not in out and "abgeschaltete Quellen: TEST-A" in err
    code, out, err = run(capsys, "--db", two, "--no-overlay", "--all-sources", "show", "Na-22")
    assert "1274" in out and err == ""
    assert "[abgeschaltet]" in run(capsys, "--db", two, "--no-overlay", "info")[1]
    selection.set_enabled("DDEP", False)                                 # fehlt hier, steht aber in der Einstellung
    assert run(capsys, "--db", two, "sources", "--enable", "DDEP", "--disable", "TEST-B")[0] == 0
    assert selection.load_disabled() == {"TEST-A", "TEST-B"}
    assert run(capsys, "--db", two, "sources", "--enable-all")[0] == 0 and not selection.load_disabled()


@pytest.mark.parametrize("args", [("--disable", "GIBTSNICHT"), ("--disable", "CODATA2018"),
                                  ("--disable", "TEST-A", "--enable", "TEST-A")])
def test_cli_rejects(two, capsys, args):
    code, _, err = run(capsys, "--db", two, "sources", *args)
    assert code == 2 and err.startswith("Fehler") and not selection.load_disabled()


# --- Editor -----------------------------------------------------------------------------------
@pytest.fixture()
def win(two, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from nucdb.gui.main_window import MainWindow
    from nucdb.gui.peak_tab import PeakTab
    app = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "peak.ini")
    monkeypatch.setattr(PeakTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))
    w = MainWindow(NucDB(two, overlay=tmp_path / "ov"))
    w.app = app
    yield w
    w.close()


def click(win, key, on):
    """Häkchen setzen wie mit der Maus (über das Modell, danach die Ereignisse abarbeiten)."""
    from PySide6.QtCore import Qt
    view = win.sources_tab.view
    proxy = view.model()
    idx = next(proxy.index(r, 0) for r in range(proxy.rowCount()) if proxy.index(r, 0).data() == key)
    proxy.setData(idx, (Qt.CheckState.Checked if on else Qt.CheckState.Unchecked).value, Qt.ItemDataRole.CheckStateRole)
    for _ in range(3):
        win.app.processEvents()


def test_editor_toggles(win, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox
    asked = []
    answer = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QMessageBox, "question", lambda _p, _t, text, *a: asked.append(text) or answer[0])
    win.select_nuclide("Co-60")
    assert win.status_sources.isHidden()
    win.act.sources.trigger()
    tab = win.sources_tab
    assert win.tabs.currentWidget() is tab and not tab.btn_all.isEnabled()
    states = {tab.proxy.index(r, 0).data(): tab.proxy.index(r, 0).data(Qt.ItemDataRole.CheckStateRole)
              for r in range(tab.proxy.rowCount())}
    assert states["TEST-A"] == Qt.CheckState.Checked and states["CODATA2018"] is None       # Grundlagen ohne Häkchen

    click(win, "TEST-B", False)                                          # ohne Folgen: keine Rückfrage
    assert not asked and win.db.disabled_sources == ("TEST-B",) and "TEST-B" in win.status_sources.text()
    assert not win.status_sources.isHidden() and tab.btn_all.isEnabled()
    click(win, "TEST-A", False)                                          # abgelehnt
    assert len(asked) == 1 and "Zerfallsketten" in asked[0] and win.db.disabled_sources == ("TEST-B",)
    answer[0] = QMessageBox.StandardButton.Yes
    click(win, "TEST-A", False)
    assert set(win.db.disabled_sources) == {"TEST-A", "TEST-B"} and win.em_views["gamma"][1].rowCount() == 0
    tab.select("TEST-A")
    assert "Abgeschaltet." in tab.details.toPlainText() and "Isomere" in tab.details.toPlainText()
    tab.btn_all.click()
    assert win.db.disabled_sources == () and win.em_views["gamma"][1].rowCount() == 2 and win.status_sources.isHidden()


def test_editor_notices_other_programs(win):
    win.select_nuclide("Co-60")
    off("TEST-A")
    win._check_external()
    assert win.db.disabled_sources == ("TEST-A",) and win.em_views["gamma"][1].rowCount() == 1
    assert not win.status_sources.isHidden()


def test_editor_reports_write_error(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text, *a: shown.append(text))
    monkeypatch.setattr(selection, "atomic_write_text", lambda *a: (_ for _ in ()).throw(OSError("voll")))
    win.set_source_enabled("TEST-B", False)
    assert "voll" in shown[0] and win.db.disabled_sources == ()


def test_own_entries_list_ignores_setting(win, two):
    """Abgeschaltete zentrale Werte dürfen nicht wie eigene Einträge aussehen."""
    win.db.user.add_gamma("Na-22", "1300 keV", intensity=0.1)
    before = [e.description for e in win._overlay_entries()]
    off("TEST-A", "TEST-B")
    win.reload()
    assert [e.description for e in win._overlay_entries()] == before and len(before) == 1
