"""Menüleiste, Kontextmenüs, Statusleiste und Hilfe des Editors (Qt offscreen)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox, QToolBar  # noqa: E402

from nucdb import __version__  # noqa: E402
from nucdb.curation import Curation  # noqa: E402
from nucdb.gui import help as help_  # noqa: E402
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
def win(qapp, db):
    """Wie beim gewöhnlichen Nutzer: ohne Kurationsordner."""
    w = MainWindow(db)
    yield w
    w.close()


@pytest.fixture()
def curated(qapp, db, dbdir, tmp_path):
    w = MainWindow(db, Curation(tmp_path / "curation", dbdir))
    yield w
    w.close()


def menu_tree(menu) -> dict:
    return {a.text().replace("&", ""): menu_tree(a.menu()) if a.menu() else a
            for a in menu.actions() if not a.isSeparator()}


def overlay_visible(w) -> bool:
    return w.tabs.isTabVisible(w.tabs.indexOf(w.overlay_tab))


def test_every_function_is_in_the_menu(curated):
    menus = menu_tree(curated.menuBar())
    assert list(menus) == ["Datei", "Bearbeiten", "Nachschlagen", "Ansicht", "Hilfe"]
    flat = {}
    for m in menus.values():
        flat.update(m)
    act = curated.act
    for a in (act.database, act.local_sources, act.reload, act.quit, act.new_nuclide, act.add_value, act.add_decay, act.edit, act.remove,
              act.own_entries, act.adopt, act.new_source, act.chart, act.chart_nuclide, act.chart_follow,
              act.all_sources, act.series, act.show_series, act.peak_lines, act.levels, act.show_levels,
              act.sources, act.guide, act.docs, act.about, *act.add_emission.values()):
        assert a in flat.values(), a.text()
    assert list(flat["Ziel"].values()) == [act.target["overlay"], act.target["central"]]
    (bar,) = [t for t in curated.findChildren(QToolBar) if t.parent() is curated]     # ohne die des Plot-Tabs
    assert bar.actions()[0] is act.chart and len(bar.actions()) == 2
    assert bar.widgetForAction(bar.actions()[1]) is curated.lookup_button


def test_curation_entries_only_with_curation(win):
    edit = menu_tree(win.menuBar())["Bearbeiten"]
    assert "Neue Quelle …" not in edit and "Ziel" not in edit
    assert win.act.adopt not in edit.values() and win.act.adopt not in win.act.table_menu("overlay").actions()
    with pytest.raises(ValueError):
        win.set_target("central")
    assert not win.central and win.status_target.isHidden()


def test_shortcuts_are_unique(curated):
    keys = [a.shortcut().toString() for a in [*curated.act.findChildren(type(curated.act.chart)),
                                               curated.act.lookup.default] if not a.shortcut().isEmpty()]
    assert len(keys) == len(set(keys)) and {"F1", "F2", "F5", "Del", "Ctrl+N", "Ctrl+K", "Ctrl+L", "Ctrl+Q"} == set(keys)


def test_actions_follow_selection(win):
    act = win.act
    assert not act.add_value.isEnabled() and not act.remove.isEnabled() and not act.chart_nuclide.isEnabled()
    win.select_nuclide("Co-60")
    assert act.add_value.isEnabled() and act.chart_nuclide.isEnabled()
    assert not act.edit.isEnabled() and not act.remove.isEnabled()      # noch keine Zeile gewählt
    win.val_view.selectRow(0)
    assert act.edit.isEnabled() and act.remove.isEnabled()
    win.detail.setCurrentWidget(win.dec_view)
    assert not act.edit.isEnabled() and not act.remove.isEnabled()
    win.dec_view.selectRow(0)
    assert act.remove.isEnabled() and act.open_daughter.isEnabled()
    act.open_daughter.trigger()
    assert win.current == "Ni-60" and not act.remove.isEnabled()        # andere Zeilen, keine Auswahl mehr
    win.tabs.setCurrentWidget(win.peak_tab)                             # Entf darf hier nichts löschen
    assert not act.remove.isEnabled()


def test_target_is_shown_when_central(curated):
    assert curated.status_target.isHidden() and "festlegen" in curated.act.add_decay.text()
    curated.act.target["central"].trigger()
    assert curated.central and not curated.status_target.isHidden() and "hinzufügen" in curated.act.add_decay.text()
    curated.act.target["overlay"].trigger()
    assert not curated.central and curated.status_target.isHidden()


def test_without_overlay(qapp, dbdir, tmp_path):
    from nucdb import NucDB
    db = NucDB(dbdir, overlay=False)
    w = MainWindow(db)
    w.select_nuclide("Co-60")
    assert not w.act.new_nuclide.isEnabled() and not w.act.add_value.isEnabled() and not w.act.own_entries.isEnabled()
    w.close()
    w = MainWindow(db, Curation(tmp_path / "curation", dbdir))          # dann bleibt nur die zentrale Datenbank
    assert w.central and w.act.new_nuclide.isEnabled() and not w.act.target["overlay"].isEnabled()
    w.close()


def test_own_entries_tab_only_when_needed(win, db, monkeypatch):
    assert not overlay_visible(win)
    win.act.own_entries.trigger()                                       # leer, aber über das Menü erreichbar
    assert overlay_visible(win) and win.tabs.currentWidget() is win.overlay_tab
    win.tabs.setCurrentIndex(0)
    assert not overlay_visible(win)

    db.user.add_gamma("Bi-214", "1120.29 keV", intensity=0.149)
    win.reload()
    assert overlay_visible(win) and win.tabs.currentIndex() == 0
    win.act.own_entries.trigger()
    win.ov_view.selectRow(0)
    assert win.act.open_entry.isEnabled() and win.act.remove.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    win.act.remove.trigger()
    assert win.ov_model.rowCount() == 0 and overlay_visible(win)        # nicht unter dem Nutzer wegziehen
    win.tabs.setCurrentIndex(0)
    assert not overlay_visible(win)


def test_remove_acts_on_visible_table(win, db, monkeypatch):
    db.user.add_gamma("Bi-214", "1120.29 keV", intensity=0.149)
    win.reload()
    win.select_nuclide("Bi-214")
    view = win.em_views["gamma"][0]
    win.detail.setCurrentWidget(view)
    row = next(r for r in range(view.model().rowCount()) if view.model().index(r, 0).data().startswith("1120"))
    view.selectRow(row)
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _p, _t, text, *a: asked.append(text) or QMessageBox.StandardButton.Yes)
    win.act.remove.trigger()
    assert len(asked) == 1 and "1120.29" in asked[0]
    assert not any(g.user for g in db.gammas("Bi-214"))


def test_context_menus(curated):
    act = curated.act
    assert set(curated.tables) == {"nuclides", "value", "decay", "gamma", "alpha", "beta", "electron", "overlay"}
    assert {act.edit, act.remove, act.add_value} <= set(act.table_menu("value").actions())
    assert {act.remove, act.add_decay, act.open_daughter} <= set(act.table_menu("decay").actions())
    for kind in ("gamma", "alpha", "beta", "electron"):
        assert {act.remove, act.add_emission[kind]} <= set(act.table_menu(kind).actions())
    assert {act.open_entry, act.remove, act.adopt} <= set(act.table_menu("overlay").actions())


def test_help(win, monkeypatch):
    about = help_.about_html(win.db)
    assert __version__ in about and win.db.data_version in about and "GPL-3.0" in about and "TEST-A" in about
    assert "<b>Peak-Suche</b>" in help_.QUICK_GUIDE
    opened = []
    monkeypatch.setattr("nucdb.gui.main_window.QDesktopServices.openUrl", lambda url: opened.append(url) or True)
    win.act.docs.trigger()
    assert opened[0].isLocalFile() and opened[0].toLocalFile().endswith("nucdb/docs/index.html")
    win.act.physics_docs.trigger()
    assert opened[1].toLocalFile().endswith("nucdb/docs/physik.html")
    monkeypatch.setattr(help_, "local_docs", lambda page="index.html": None)   # ohne gebaute Doku: Online-Fassung
    win.act.docs.trigger()
    assert opened[2].toString() == f"https://github.com/symbio-n0mad/NucDB/blob/v{__version__}/docs/HANDBUCH.md"
    win.act.physics_docs.trigger()
    assert opened[3].toString().endswith("/docs/PHYSIK.md")
