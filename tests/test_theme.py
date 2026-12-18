"""Farbschema (Hell/Dunkel/System): Paletten, Farbtabelle, Menü, Plots (Qt offscreen)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from nucdb.gui import theme  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    ini = str(tmp_path / "ui.ini")
    monkeypatch.setattr(theme, "_settings", lambda: QSettings(ini, QSettings.Format.IniFormat))


@pytest.fixture()
def restore(qapp):
    yield
    theme.apply("system")


def test_saved_theme(settings):
    assert theme.saved_theme() == "system"
    theme.save_theme("dark")
    assert theme.saved_theme() == "dark"
    theme.save_theme("lila")
    assert theme.saved_theme() == "system"


def test_apply_and_colors(qapp, restore):
    theme.apply("dark")
    assert theme.current() == "dark" and theme.is_dark()
    assert theme.color("error") == theme.COLORS["error"][1]
    assert qapp.style().name().lower() == "fusion"
    theme.apply("light")
    assert not theme.is_dark() and theme.color("error") == theme.COLORS["error"][0]
    theme.apply("system")
    assert theme.current() == "system"


def test_menu_switches_live(qapp, db, restore, settings, monkeypatch):
    from nucdb.gui.main_window import MainWindow
    from nucdb.gui.peak_tab import PeakTab
    monkeypatch.setattr(PeakTab, "settings", staticmethod(lambda: QSettings(str(theme._settings().fileName()),
                                                                            QSettings.Format.IniFormat)))
    w = MainWindow(db)
    try:
        view = w.menuBar().actions()[3].menu()
        names = [a.text() for a in view.actions()]
        assert "Farbschema" in names
        w.act.theme["dark"].trigger()
        qapp.processEvents()
        assert theme.is_dark(w) and theme.saved_theme() == "dark" and w.act.theme["dark"].isChecked()
        w.act.theme["light"].trigger()
        qapp.processEvents()
        assert not theme.is_dark(w)
    finally:
        w.close()


def test_plot_theme_colors(qapp):
    pytest.importorskip("matplotlib")
    from matplotlib.colors import to_hex
    from matplotlib.figure import Figure
    from nucdb.plotting import render
    fig = Figure()
    assert render.THEMES["dark"]["bg"] != render.THEMES["light"]["bg"]
    assert set(render.THEMES["dark"]) == set(render.THEMES["light"])
    rc = render._rc(render.THEMES["dark"])
    assert rc["axes.facecolor"] == render.THEMES["dark"]["bg"]
    render._T = render.THEMES["dark"]
    assert render.STABLE_COLOR == render.THEMES["dark"]["stable"]       # alte Konstanten folgen dem Schema
    render._T = render.THEMES["light"]
    assert render.STABLE_COLOR == "#000000"
    fig.set_facecolor(render.THEMES["dark"]["bg"])
    assert to_hex(fig.get_facecolor()) == render.THEMES["dark"]["bg"]
