"""Tab „Zerfallsreihen“ (Qt offscreen) und seine Einbindung ins Hauptfenster."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QGraphicsSimpleTextItem  # noqa: E402

from nucdb import NucDB  # noqa: E402
from nucdb.gui.main_window import MainWindow  # noqa: E402
from nucdb.gui.series_tab import SeriesTab  # noqa: E402
from nucdb.locate import PACKAGE_DATA  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def packaged():
    return NucDB(PACKAGE_DATA, overlay=False, sources="all")


@pytest.fixture()
def tab(qapp, packaged):
    t = SeriesTab(packaged)
    t.resize(1400, 900)
    t.show()
    qapp.processEvents()
    yield t
    t.close()


@pytest.fixture(autouse=True)
def _peak_settings(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from nucdb.gui.peak_tab import PeakTab
    ini = str(tmp_path / "peak.ini")
    monkeypatch.setattr(PeakTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))


def texts(item) -> list[str]:
    return [c.text() for c in item.childItems() if isinstance(c, QGraphicsSimpleTextItem)]


def click(tab, name, double=False):
    pos = tab.view.mapFromScene(tab.tiles[name].rect().center())
    (QTest.mouseDClick if double else QTest.mouseClick)(tab.view.viewport(), Qt.MouseButton.LeftButton,
                                                         Qt.KeyboardModifier.NoModifier, pos)


def test_four_series_buttons(tab):
    assert tab.root == "U-238" and tab.buttons["U-238"].isChecked()
    for root, end in (("Th-232", "Pb-208"), ("Np-237", "Tl-205"), ("U-235", "Pb-207"), ("U-238", "Pb-206")):
        tab.buttons[root].click()
        assert tab.root == root and end in tab.tiles and tab.buttons[root].isChecked()
        assert set(tab.tiles) == {n for n in tab.data.nuclides if tab.data.tier_of[n] in tab.visible_tiers()}
        rects = [t.sceneBoundingRect() for t in tab.tiles.values()]
        assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])   # nichts überlappt
    assert "ausgestorben" in tab.buttons["Np-237"].toolTip()


def test_click_highlights_and_shows_details(tab, qapp):
    tab.show_chain("Th-232")
    got = []
    tab.nuclide_selected.connect(got.append)
    click(tab, "Tl-208")
    assert got == ["Tl-208"] and tab.current_nuclide() == "Tl-208"
    info = tab.info.toPlainText()
    assert "35,94 %" in info and "Stärkste Linien" in info and "2614" in info
    assert tab.tiles["Th-232"].opacity() == 1.0 and tab.tiles["Pb-208"].opacity() == 1.0     # Mutter und Ende
    assert tab.tiles["Po-212"].opacity() < 1.0                                                 # anderer Zweig
    activated = []
    tab.nuclide_activated.connect(activated.append)
    click(tab, "Bi-212", double=True)
    assert activated == ["Bi-212"]


def test_arrow_and_marker_details(tab):
    tab.show_chain("U-238")
    b, item = next((b, i) for b, i in tab.arrows if b.parent == "Bi-214" and b.daughter == "Tl-210")
    tab.clicked(item)
    assert tab.selected == ("branch", b) and "Quelle" in tab.info.toPlainText() and "0,021 %" in item.toolTip()
    b, item = next((b, i) for b, i in tab.markers if b.parent == "Ra-226" and b.mode == "14C")
    tab.clicked(item)
    assert "Cluster-Emission" in tab.info.toPlainText()
    tab.clicked(None)
    assert tab.selected is None and all(t.opacity() == 1.0 for t in tab.tiles.values())


def test_tiers_and_names(tab):
    tab.show_chain("U-238")
    assert "Ra-230" not in tab.tiles                                 # nur über einen vermuteten Weg (Th-234 α ?)
    tab.show_suspected.setChecked(True)
    assert "Ra-230" in tab.tiles
    tab.show_suspected.setChecked(False)
    assert not any("RaA" in t for t in texts(tab.tiles["Po-218"]))
    tab.show_historic.setChecked(True)
    assert any("RaA" in t for t in texts(tab.tiles["Po-218"]))
    tab.show_historic.setChecked(False)


def test_keyboard_follows_decay(tab, qapp):
    tab.show_chain("U-238")
    tab.view.setFocus()
    QTest.keyClick(tab.view, Qt.Key.Key_Down)
    assert tab.current_nuclide() == "U-238"                          # erste Taste wählt die Mutter
    QTest.keyClick(tab.view, Qt.Key.Key_Down)
    assert tab.current_nuclide() == "Th-234"                         # α: nach unten links
    QTest.keyClick(tab.view, Qt.Key.Key_Right)
    assert tab.current_nuclide() in ("Pa-234m", "Pa-234")            # β⁻: nach rechts
    QTest.keyClick(tab.view, Qt.Key.Key_Left)
    assert tab.current_nuclide() == "Th-234"
    activated = []
    tab.nuclide_activated.connect(activated.append)
    QTest.keyClick(tab.view, Qt.Key.Key_Return)
    assert activated == ["Th-234"]


def test_own_chain_and_show_for(tab):
    tab.chain_edit.setText("cs137")
    tab._chain_entered()
    assert tab.root == "Cs-137" and set(tab.tiles) == {"Cs-137", "Ba-137m", "Ba-137"}
    assert not any(b.isChecked() for b in tab.buttons.values())
    tab.show_for("Po-214")
    assert tab.root == "U-238" and tab.current_nuclide() == "Po-214"
    assert not tab.show_chain("Xx-999") and tab.root == "U-238"


def test_export(tab, tmp_path):
    tab.show_chain("U-235")
    svg = tab.export(tmp_path / "u235.svg")
    png = tab.export(tmp_path / "u235.png")
    assert svg.read_text(encoding="utf-8").lstrip().startswith("<?xml") and "Pb-207" in svg.read_text(encoding="utf-8")
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_dark_palette(tab, qapp):
    pal = QPalette(tab.palette())
    for role, color in ((QPalette.ColorRole.Window, "#202124"), (QPalette.ColorRole.Base, "#202124"),
                        (QPalette.ColorRole.Text, "#e8eaed")):
        pal.setColor(role, QColor(color))
    tab.setPalette(pal)
    qapp.processEvents()
    assert tab.scene.backgroundBrush().color().name() == "#202124"
    b, item = tab.arrows[0]
    if b.tier == "main":
        assert item.pen().color().name() == "#e8eaed"


# --- Hauptfenster (Testdatenbank) ----------------------------------------------------------------
@pytest.fixture()
def win(qapp, db):
    w = MainWindow(db)
    yield w
    w.close()


def test_tab_order_and_menu(win):
    assert [win.tabs.tabText(i) for i in range(win.tabs.count())] == [
        "Nuklide", "Peak-Suche", "Zerfallsreihen", "Niveauschema", "Plots", "Eigene Einträge", "Quellen",
        "Änderungsprotokoll"]
    win.select_nuclide("Rn-222")
    menu = win.act.table_menu("nuclides")
    assert win.act.show_series in menu.actions() and win.act.peak_lines in menu.actions()
    win.act.show_series.trigger()
    assert win.tabs.currentWidget() is win.series_tab
    assert win.series_tab.root == "Rn-222" and win.selected_nuclide() == "Rn-222"     # keine der vier Reihen
    assert "Pb-214" in win.series_tab.tiles and "Bi-214" in win.series_tab.tiles


def test_selection_is_shared(win, qapp):
    win.show_in_series("Rn-222")
    win.series_tab.select("Pb-214")
    assert win.current == "Pb-214" and win.selected_nuclide() == "Pb-214"
    win.tabs.setCurrentIndex(0)
    win.select_nuclide("Bi-214")
    win.tabs.setCurrentWidget(win.series_tab)
    assert win.series_tab.current_nuclide() == "Bi-214"


def test_lines_in_peak_search(win):
    win.show_peak_lines("Bi-214")
    assert win.tabs.currentWidget() is win.peak_tab
    energies = sorted(round(h.line.energy_kev) for h in win.peak_tab.hits if h.nuclide == "Bi-214")
    assert {609, 1764} <= set(energies)
    assert {h.nuclide for h in win.peak_tab.hits} == {"Bi-214"}


def test_series_follow_reload(win, qapp):
    win.show_in_series("Rn-222")
    old = win.series_tab.data
    win.reload()                               # Fenster nicht sichtbar: neu gezeichnet wird erst beim Zeigen
    assert win.series_tab._dirty and win.series_tab.data is old
    win.show()
    qapp.processEvents()
    assert not win.series_tab._dirty and win.series_tab.data is not old and win.series_tab.root == "Rn-222"


def test_hidden_selected_tile_is_dropped(tab):
    tab.show_chain("U-238")
    tab.show_suspected.setChecked(True)
    tab.select("Ra-230")
    tab.show_suspected.setChecked(False)
    assert tab.current_nuclide() is None
    tab.reload(tab.db)                                  # vorher KeyError
    tab.show_suspected.setChecked(False)


def test_wheel_zoom_is_clamped(tab, qapp):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from nucdb.gui.graphics import ZOOM_RANGE
    v = tab.view
    v.resetTransform()
    v.scale(ZOOM_RANGE[0] / 2, ZOOM_RANGE[0] / 2)       # „Einpassen“ unter die Grenze
    before = v.zoom()
    ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    v.wheelEvent(ev)
    assert v.zoom() > before


def test_path_checkboxes_remembered(qapp, packaged):
    t = SeriesTab(packaged)
    assert t.show_rare.isChecked() and not t.show_suspected.isChecked() and not t.show_historic.isChecked()
    t.show_suspected.setChecked(True)
    t.show_rare.setChecked(False)
    t2 = SeriesTab(packaged)
    assert t2.show_suspected.isChecked() and not t2.show_rare.isChecked() and not t2.show_historic.isChecked()
    t.close()
    t2.close()
