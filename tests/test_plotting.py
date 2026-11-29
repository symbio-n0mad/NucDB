"""Plots: Auswahl, Export (ohne matplotlib) und Zeichnen (mit matplotlib, sonst übersprungen)."""

from __future__ import annotations

import os

import pytest

from nucdb.cli import main
from nucdb.plotting import PRESETS, PlotSpec, collect, decay_category, fields, main_decay, write_table


def test_decay_category():
    assert decay_category("B-n") == "β⁻"
    assert decay_category("2B-") == "β⁻"
    assert decay_category("EC+B+") == "β⁺/EC"
    assert decay_category("B+p") == "β⁺/EC"
    assert decay_category("A") == "α"
    assert decay_category("2p") == "p"
    assert decay_category("14C") == "andere"
    assert decay_category(None) == "unbekannt"


def test_main_decay(db):
    assert main_decay(db, db.nuclide("Po-218")) == "α"          # 99,98 % α vor 0,02 % β⁻
    assert main_decay(db, db.nuclide("Ni-60")) == "stabil"
    assert main_decay(db, db.nuclide("Tc-99")) == "unbekannt"


def test_fields_include_quantities(db):
    fs = fields(db)
    assert {"z", "n", "a", "b_a_mev", "decay", "half_life_s", "mass_u"} <= set(fs)
    assert fs["decay"].categorical and fs["n"].integer
    assert fs["half_life_s"].log
    assert "spin_parity" not in fs                                # Text, nicht plotbar


def test_collect_ground_states_and_filters(db):
    d = collect(db, PlotSpec("a", "z"))
    assert "Tc-99m" not in d.names and "Tc-99" in d.names        # nur Grundzustände
    assert len(collect(db, PlotSpec("a", "z", states="isomers"))) == 1
    assert len(collect(db, PlotSpec("a", "z", states="all"))) == len(d) + 1
    stable = collect(db, PlotSpec("a", "z", stable=True))
    assert set(stable.names) == {"Ni-60", "Ne-22", "H-1", "H-2"}


def test_collect_values_sources_and_skipped(db):
    d = collect(db, PlotSpec("a", "half_life_s", color="decay", logy=True))
    i = d.index("Co-60")
    assert d.y[i] == pytest.approx(5.2711 * 365.2422 * 86400)    # bevorzugter Wert
    assert d.c[i] == "β⁻"
    assert d.skipped == 4                                        # stabile ohne T½
    assert d.sources == ["TEST-A"]
    assert "TEST-A" in d.credit


def test_collect_errors(db):
    with pytest.raises(KeyError):
        collect(db, PlotSpec("a", "gibt_es_nicht"))
    with pytest.raises(ValueError):
        collect(db, PlotSpec("a", "half_life_s", kind="grid"))   # Raster nur mit ganzzahligen Achsen


def test_overlay_values_are_plotted(db):
    db.user.add_value("Ni-60", "binding_energy_per_nucleon_kev", 8780.774, comment="Test")
    d = collect(db, PRESETS["ba"].spec)
    assert d.names == ["Ni-60"] and d.y == [pytest.approx(8.780774)]


def test_write_table_csv_and_gnuplot(db, tmp_path):
    d = collect(db, PlotSpec("a", "half_life_s", color="decay", logy=True))
    csv_text = write_table(d, tmp_path / "t.csv").read_text(encoding="utf-8").splitlines()
    assert csv_text[0] == "name,z,n,a,half_life_s,decay"
    assert any(line.startswith("Co-60,27,33,60,") and line.endswith(",β⁻") for line in csv_text)
    dat = write_table(d, tmp_path / "t.dat").read_text(encoding="utf-8").splitlines()
    assert dat[0].startswith("# ") and "# Spalte 5: half_life_s = Halbwertszeit (s)" in dat
    rows = [line.split() for line in dat if not line.startswith("#")]
    assert len(rows) == len(d) and all(len(r) == 6 for r in rows)
    with pytest.raises(ValueError):
        write_table(d, tmp_path / "t.xlsx")


def test_cli_plot_data(dbdir, tmp_path, capsys):
    out = tmp_path / "me.dat"
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--x", "a", "--y", "z", "--color", "decay",
                 "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").count("\n") > 5
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--list"]) == 0
    assert "chart_decay" in capsys.readouterr().out
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "gibtsnicht", "-o", str(out)]) == 2
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "ba"]) == 2          # -o fehlt


# --- Zeichnen ------------------------------------------------------------------------------------
@pytest.fixture()
def mpl():
    pytest.importorskip("matplotlib")
    from nucdb.plotting import render
    return render


@pytest.mark.parametrize("key", list(PRESETS))
def test_presets_render(db, mpl, key, tmp_path):
    d = collect(db, PRESETS[key].spec)
    p = mpl.save_figure(d, tmp_path / f"{key}.png", size=(5, 4), dpi=50)
    assert p.stat().st_size > 1000                               # auch „keine Daten“ ergibt ein Bild


def test_highlight_and_nearest(db, mpl):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=(5, 4))
    FigureCanvasAgg(fig)
    d = collect(db, PRESETS["chart_decay"].spec)
    drawn = mpl.draw(fig, d, highlight="Co-60")
    assert drawn.highlight is not None
    fig.canvas.draw()
    i = d.index("Co-60")
    px, py = drawn.ax.transData.transform((d.x[i], d.y[i]))
    assert mpl.nearest(drawn, px, py) == i
    assert not mpl.set_highlight(drawn, "Tc-99m")                 # Isomer ist nicht im Plot
    assert drawn.highlight is None
    with pytest.raises(ValueError):
        mpl.save_figure(d, "x.bmp")


def test_cli_plot_image(dbdir, tmp_path, mpl):
    out = tmp_path / "karte.svg"
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "chart_halflife", "-o", str(out),
                 "--width", "4", "--height", "3"]) == 0
    assert out.read_text(encoding="utf-8").lstrip().startswith("<?xml")


# --- Editor-Tab ----------------------------------------------------------------------------------
@pytest.fixture()
def tab(db, mpl):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from nucdb.gui.plot_tab import PlotTab
    t = PlotTab(db)
    t.resize(800, 600)
    t.show()
    yield t
    t.close()


def test_plot_tab(tab, tmp_path):
    assert tab.data is not None and tab.data.spec.y == "b_a_mev"   # Vorlage beim Anzeigen gezeichnet
    assert len(tab.data) == 0 and not tab.btn_image.isEnabled()     # Testdaten haben kein B/A
    tab.select_preset("chart_decay")
    assert tab.spec().kind == "grid" and tab.data.spec.kind == "grid"
    tab.y.setCurrentIndex(tab.y.findData("half_life_s"))          # eigene Auswahl, log vorgeschlagen
    assert tab.preset.currentData() == "__custom__"
    assert tab.logy.isChecked()
    assert tab.info.text().startswith("<span")                    # Raster mit T½-Achse geht nicht
    tab.kind.setCurrentIndex(tab.kind.findData("scatter"))
    assert tab.data.y_field.key == "half_life_s"
    tab.set_current("Co-60")
    assert tab.drawn.highlight is not None
    assert tab.export_image(str(tmp_path / "p.pdf")).stat().st_size > 1000
    assert tab.export_data(str(tmp_path / "p.dat")).read_text(encoding="utf-8").startswith("#")


def test_main_window_has_plot_tab(qtbot_free_window):
    win = qtbot_free_window
    titles = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    assert "Plots" in titles
    win.select_nuclide("Co-60")
    assert win.plot_tab.current == "Co-60"
    win.plot_tab.nuclide_activated.emit("Na-22")                 # Doppelklick im Plot
    assert win.current == "Na-22" and win.tabs.currentIndex() == 0


@pytest.fixture()
def qtbot_free_window(db, dbdir, tmp_path, mpl):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from nucdb.curation import Curation
    from nucdb.gui.main_window import MainWindow
    w = MainWindow(db, Curation(tmp_path / "curation", dbdir))
    yield w
    w.close()
