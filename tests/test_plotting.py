"""Plots: Auswahl, Export (ohne matplotlib) und Zeichnen (mit matplotlib, sonst übersprungen)."""

from __future__ import annotations

import os

import pytest

from nucdb.cli import main
from nucdb.plotting import (PRESETS, PlotSpec, collect, decay_category, decay_share, even_odd, fields, fit_lines,
                            groups, linear_fit, main_decay, parse_range, separation_energy, write_table)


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


# --- Abgeleitete Größen, Filter, Gruppen, Ausgleichsgeraden ----------------------------------------
def test_decay_share_and_partial_half_life(db):
    fs = fields(db)
    po = db.nuclide("Po-218")
    assert decay_share(db, po, "α") == pytest.approx(0.9998)
    assert fs["branch_beta_minus"].get(db, po) == pytest.approx(0.02)
    assert fs["half_life_alpha_s"].get(db, po) == pytest.approx(3.098 * 60 / 0.9998)
    co = db.nuclide("Co-60")
    assert decay_share(db, co, "α") == 0 and fs["half_life_alpha_s"].get(db, co) is None
    assert decay_share(db, db.nuclide("Ni-60"), "β⁻") is None                 # stabil
    assert fs["decay_constant"].get(db, co) == pytest.approx(0.693147 / (5.2711 * 365.2422 * 86400), rel=1e-5)
    assert fs["lg_half_life"].get(db, db.nuclide("At-218")) == pytest.approx(0.176091, rel=1e-5)
    assert fs["z_minus_n"].get(db, co) == -6


def test_even_odd(db):
    assert even_odd(db.nuclide("Co-60")) == "uu"
    assert even_odd(db.nuclide("Ni-60")) == "gg"
    assert even_odd(db.nuclide("Na-22")) == "uu" and even_odd(db.nuclide("H-2")) == "uu"
    assert even_odd(db.nuclide("Po-218")) == "gg" and even_odd(db.nuclide("Bi-214")) == "uu"
    assert even_odd(db.nuclide("Tc-99")) == "ug"


def test_separation_energy_deuteron(db):
    db.user.add_value("H-1", "mass_excess_kev", 7288.971064, comment="Test")
    db.user.add_value("H-2", "mass_excess_kev", 13135.722895, comment="Test")
    h2 = db.nuclide("H-2")
    assert separation_energy(db, h2, 0, 1) == pytest.approx(2224.566, abs=1e-3)   # Bindung des Deuterons
    assert separation_energy(db, h2, 1, 0) == pytest.approx(2224.566, abs=1e-3)   # Rest ist das Neutron
    assert separation_energy(db, h2, 0, 2) is None                               # kein Rest „H-0“
    assert fields(db)["s_n_mev"].get(db, h2) == pytest.approx(2.224566, abs=1e-6)
    assert separation_energy(db, db.nuclide("Co-60"), 0, 1) is None             # ohne Massenexzess


def test_q_alpha_fields(db):
    db.user.add_value("Po-218", "q_alpha_kev", 6114.68, comment="Test")
    db.user.add_value("Co-60", "q_alpha_kev", -1000.0, comment="Test")
    fs = fields(db)
    po = db.nuclide("Po-218")
    assert fs["q_alpha_mev"].get(db, po) == pytest.approx(6.11468)
    assert fs["inv_sqrt_q_alpha"].get(db, po) == pytest.approx(6.11468 ** -0.5)
    assert fs["z_over_sqrt_q_alpha"].get(db, po) == pytest.approx(84 * 6.11468 ** -0.5)
    assert fs["inv_sqrt_q_alpha"].get(db, db.nuclide("Co-60")) is None          # Qα ≤ 0


def test_parse_range():
    assert parse_range("82-92") == (82, 92)
    assert parse_range(" 82 – 92 ") == (82, 92)
    assert parse_range("82..92") == (82, 92)
    assert parse_range("82-") == (82, None)
    assert parse_range("-20") == (None, 20)
    assert parse_range("50") == (50, 50)
    assert parse_range("") is None and parse_range(None) is None
    for bad in ("x", "92-82", "1-2-3"):
        with pytest.raises(ValueError):
            parse_range(bad)


def test_filters(db):
    alpha = collect(db, PlotSpec("a", "z", decay="α"))
    assert set(alpha.names) == {"Rn-222", "Po-218", "At-218"}
    assert set(collect(db, PlotSpec("a", "z", decay="β⁻")).names) == {"Co-60", "Po-218", "Pb-214", "Bi-214"}
    assert set(collect(db, PlotSpec("a", "z", parity="gg")).names) == {"Ni-60", "Ne-22", "Rn-222", "Po-218",
                                                                        "Pb-214"}
    assert set(collect(db, PlotSpec("a", "z", z_range=(83, 85))).names) == {"Po-218", "At-218", "Bi-214"}
    assert set(collect(db, PlotSpec("a", "z", n_range=(None, 1))).names) == {"H-1", "H-2"}
    assert set(collect(db, PlotSpec("a", "z", a_range=(214, 214))).names) == {"Pb-214", "Bi-214"}
    assert "Zerfallsart α" in alpha.spec.selection()
    with pytest.raises(ValueError):
        collect(db, PlotSpec("a", "z", decay="beta"))
    with pytest.raises(ValueError):
        collect(db, PlotSpec("a", "z", connect="x"))


def test_groups_and_fits(db):
    d = collect(db, PlotSpec("z", "half_life_s", logy=True, connect="a", fit="all"))
    g = groups(d)
    assert [d.names[i] for i in g[218]] == ["Po-218", "At-218"]                 # nach X sortiert
    assert len(d.fits) == 1 and d.fits[0].n == len(d) and d.fits[0].logy
    f = d.fits[0]
    assert f(f.x_min) > 0 and "lg y" in f.formula()
    # je Gruppe: erst ab drei Punkten
    assert fit_lines(d.__class__(**{**d.__dict__, "spec": d.spec.with_(fit="groups")})) == []
    assert linear_fit([1, 2, 3], [3, 5, 7]) == pytest.approx((2.0, 1.0, 1.0))
    assert linear_fit([1, 1], [2, 3]) is None


def test_write_table_with_fit(db, tmp_path):
    d = collect(db, PlotSpec("a", "half_life_s", logy=True, decay="α", fit="all"))
    dat = write_table(d, tmp_path / "f.dat").read_text(encoding="utf-8")
    assert "# Ausgleichsgerade: lg half_life_s = " in dat and "Zerfallsart α" in dat


def test_cli_plot_filters(dbdir, tmp_path, capsys):
    out = tmp_path / "a.csv"
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--x", "a", "--y", "half_life_alpha_s", "--logy",
                 "--decay", "alpha", "--z", "84-86", "--fit", "all", "-o", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "3 Nuklide" in printed and "Ausgleichsgerade" in printed
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--x", "a", "--y", "z", "--z", "9-1",
                 "-o", str(out)]) == 2
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--x", "a", "--y", "z", "--decay", "quatsch",
                 "-o", str(out)]) == 2


# --- Histogramm und Kategorie-Achsen ---------------------------------------------------------------
def test_histogram_integer_and_categories(db):
    from nucdb.plotting import histogram
    d = collect(db, PlotSpec("a", "a", "even_odd", kind="hist"))
    h = histogram(d)
    assert h.edges[0] == 0.5 and h.edges[-1] == 222.5                        # je ganzer Zahl eine Klasse
    assert sum(h.total) == len(d) == 12
    assert list(h.counts) == ["gg", "ug", "uu"]                              # gu kommt nicht vor
    i218 = h.edges.index(217.5)
    assert h.total[i218] == 2 and h.counts["gg"][i218] == 1 and h.counts["uu"][i218] == 1   # Po-218, At-218
    c = histogram(collect(db, PlotSpec("decay", "decay", kind="hist")))
    assert c.labels == ["stabil", "β⁻", "β⁺/EC", "α", "unbekannt"]
    assert c.total == [4, 3, 1, 3, 1] and list(c.counts) == [""]


def test_histogram_bins_and_log(db):
    from nucdb.plotting import histogram
    d = collect(db, PlotSpec("half_life_s", "half_life_s", kind="hist", logx=True, bins=4))
    h = histogram(d)
    assert len(h.edges) == 5 and h.edges[0] == pytest.approx(1.5) and sum(h.total) == len(d) == 8
    assert h.edges[1] / h.edges[0] == pytest.approx(h.edges[2] / h.edges[1])            # log. Klassen
    auto = histogram(collect(db, PlotSpec("half_life_s", "half_life_s", kind="hist", logx=True)))
    assert sum(auto.total) == 8
    with pytest.raises(ValueError):
        collect(db, PlotSpec("a", "z", kind="balken"))


def test_categorical_axis_positions_and_export(db, tmp_path):
    d = collect(db, PlotSpec("decay", "half_life_s", logy=True))
    assert d.x_categories[0] == "β⁻" and "α" in d.x_categories
    i = d.index("Co-60")
    assert d.x_cat[i] == "β⁻" and abs(d.x[i] - d.x_categories.index("β⁻")) <= 0.3
    assert d.x == collect(db, PlotSpec("decay", "half_life_s", logy=True)).x          # Streuung fest
    rows = write_table(d, tmp_path / "c.csv").read_text(encoding="utf-8").splitlines()
    assert any(r.startswith("Co-60,27,33,60,β⁻,") for r in rows)
    hist = write_table(collect(db, PlotSpec("decay", "decay", "even_odd", kind="hist")), tmp_path / "h.dat")
    text = hist.read_text(encoding="utf-8")
    assert "# kategorie anzahl" in text and "\nstabil 4 " in text
    csvh = write_table(collect(db, PlotSpec("a", "a", kind="hist", bins=3)), tmp_path / "h.csv")
    assert csvh.read_text(encoding="utf-8").splitlines()[0] == "von,bis,anzahl"


def test_cli_histogram(dbdir, tmp_path, capsys):
    out = tmp_path / "h.csv"
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--kind", "hist", "--x", "half_life_s", "--logx",
                 "--bins", "5", "-o", str(out)]) == 0
    assert len(out.read_text(encoding="utf-8").splitlines()) == 6
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "--x", "a", "-o", str(out)]) == 2   # Y fehlt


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


def test_render_groups_and_fits(db, mpl, tmp_path):
    for color in (None, "decay"):
        spec = PlotSpec("z", "half_life_s", color, logy=True, connect="a", fit="all")
        p = mpl.save_figure(collect(db, spec), tmp_path / f"g{color}.png", size=(5, 4), dpi=50)
        assert p.stat().st_size > 1000


def test_render_hist_and_categories(db, mpl, tmp_path):
    from matplotlib.figure import Figure
    for spec in (PlotSpec("decay", "decay", "even_odd", kind="hist", logy=True),
                 PlotSpec("half_life_s", "half_life_s", "decay", kind="hist", logx=True),
                 PlotSpec("decay", "even_odd", "decay")):
        p = mpl.save_figure(collect(db, spec), tmp_path / "h.png", size=(5, 4), dpi=50)
        assert p.stat().st_size > 1000
    fig = Figure(figsize=(5, 4))
    d = collect(db, PlotSpec("decay", "half_life_s", logy=True))
    drawn = mpl.draw(fig, d, highlight="Co-60")
    assert [t.get_text() for t in drawn.ax.get_xticklabels()] == d.x_categories
    h = collect(db, PlotSpec("a", "a", kind="hist"))
    drawn = mpl.draw(fig, h, highlight="Co-60")
    assert drawn.highlight is not None and mpl.nearest(drawn, 10, 10) is None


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
    win.plot_tab.nuclide_activated.emit("Na-22")                 # „Im Editor öffnen“ im Datenfeld
    assert win.current == "Na-22" and win.tabs.currentIndex() == 0


def _scatter_tab(tab):
    tab.x.setCurrentIndex(tab.x.findData("a"))
    tab.y.setCurrentIndex(tab.y.findData("half_life_s"))
    tab.kind.setCurrentIndex(tab.kind.findData("scatter"))
    tab.canvas.draw()
    assert len(tab.data) > 2
    return tab.data


def _pixel(tab, i):
    px, py = tab.drawn.ax.transData.transform((tab.data.x[i], tab.data.y[i]))
    return px, py


def test_click_shows_nuclide_in_panel(tab):
    from matplotlib.backend_bases import MouseButton, MouseEvent
    d = _scatter_tab(tab)
    i = d.index("Co-60")
    px, py = _pixel(tab, i)
    got = []
    tab.nuclide_clicked.connect(got.append)
    for name in ("button_press_event", "button_release_event"):
        tab.canvas.callbacks.process(name, MouseEvent(name, tab.canvas, px, py, MouseButton.LEFT))
    assert got == ["Co-60"] and tab.current == "Co-60" and tab.panel.current == "Co-60"
    assert tab.drawn.extra["label"].get_text() == "Co-60"
    assert any(q == "half_life_s" for q, _v in tab.panel.model.rows)
    assert tab.panel.btn_edit.isEnabled()


def test_scroll_zooms_and_drag_pans(tab):
    from matplotlib.backend_bases import MouseButton, MouseEvent
    _scatter_tab(tab)
    ax = tab.drawn.ax
    b = ax.bbox
    cx, cy = (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2
    x0 = ax.get_xlim()
    y0 = ax.get_ylim()
    tab.canvas.callbacks.process("scroll_event", MouseEvent("scroll_event", tab.canvas, cx, cy, step=1))
    assert ax.get_xlim()[1] - ax.get_xlim()[0] < x0[1] - x0[0]
    assert ax.get_ylim()[1] / ax.get_ylim()[0] < y0[1] / y0[0]        # log. Achse: Verhältnis schrumpft
    xz = ax.get_xlim()
    tab.canvas.callbacks.process("scroll_event", MouseEvent("scroll_event", tab.canvas, cx, cy, step=1,
                                                            modifiers={"ctrl"}))
    assert ax.get_xlim() == pytest.approx(xz)                         # Strg: nur Y
    got = []
    tab.nuclide_clicked.connect(got.append)
    for name, x in (("button_press_event", cx), ("motion_notify_event", cx + 40),
                    ("button_release_event", cx + 40)):
        kw = {"buttons": {MouseButton.LEFT}} if name == "motion_notify_event" else {}
        tab.canvas.callbacks.process(name, MouseEvent(name, tab.canvas, x, cy, MouseButton.LEFT, **kw))
    assert ax.get_xlim()[0] < xz[0] and not got                       # verschoben, kein Klick
    tab.toolbar.home()
    assert ax.get_xlim() == pytest.approx(x0)


def test_plot_tab_filters(tab):
    tab.select_preset("geiger_nuttall")
    s = tab.spec()
    assert (s.decay, s.parity, s.z_range, s.connect, s.fit) == ("α", "gg", (52, None), "z", "groups")
    assert tab.ranges["z"].text() == "52–"
    tab.x.setCurrentIndex(tab.x.findData("a"))
    tab.y.setCurrentIndex(tab.y.findData("half_life_s"))
    tab.parity.setCurrentIndex(tab.parity.findData(None))
    tab.ranges["z"].setText("84-86")
    tab.ranges["z"].editingFinished.emit()
    assert set(tab.data.names) == {"Po-218", "Rn-222", "At-218"}
    tab.fit.setCurrentIndex(tab.fit.findData("all"))
    assert len(tab.data.fits) == 1 and "Ausgleichsgerade" in tab.info.text()
    tab.ranges["z"].setText("quatsch")
    tab.ranges["z"].editingFinished.emit()
    assert "b00020" in tab.ranges["z"].styleSheet() and tab.spec().z_range is None


def test_plot_tab_histogram(tab):
    tab.select_preset("decay_count")
    assert tab.spec().kind == "hist" and not tab.y.isEnabled() and tab.bins.isVisibleTo(tab)
    assert tab.data.x_categories[0] == "stabil"
    tab.kind.setCurrentIndex(tab.kind.findData("scatter"))
    assert tab.y.isEnabled() and not tab.bins.isVisibleTo(tab)
    tab.select_preset("halflife_hist")
    tab.bins.setValue(7)
    assert tab.data.spec.bins == 7
    tab.select_preset("halflife_by_decay")
    assert tab.data.x_categories is not None and "β⁻" in tab._point_text(tab.data.index("Co-60"))


def test_empty_quantity_hint(tab):
    tab.select_preset("sigma")
    assert len(tab.data) == 0 and "keine Werte" in tab.info.text()


def test_edit_value_from_panel(qtbot_free_window, db):
    win = qtbot_free_window
    win.plot_tab.panel.show_nuclide("Co-60")
    q, v = next(r for r in win.plot_tab.panel.model.rows if r[0] == "half_life_s")
    d = win.make_value_dialog(q, v, "Co-60")                       # zentraler Wert, Ziel Overlay
    assert d.value.text() and not d.quantity.isEnabled() and "übersteuert" in d.findChild(type(d.error)).text()
    d.value.setText("1925.3 d")
    assert d.try_accept()
    win._after_write("ok")
    own = next(v for v in db.nuclide("Co-60").values("half_life_s") if v.user)
    d = win.make_value_dialog("half_life_s", own, "Co-60")         # eigener Wert → ersetzen
    assert d.value.text() == "1925.3 d"
    d.value.setText("1925.4 d")
    assert d.try_accept()
    win._after_write("ok")
    mine = [v for v in db.nuclide("Co-60").values("half_life_s") if v.user]
    assert len(mine) == 1 and mine[0].text == "1925.4 d"
    assert win.plot_tab.panel.current == "Co-60"


def test_half_life_filter(qtbot_free_window):
    win = qtbot_free_window
    total = win.nuc_proxy.rowCount()
    win.min_half_life.setCurrentText("≥ 1 a")
    n_year = win.nuc_proxy.rowCount()
    assert 0 < n_year < total
    win.min_half_life.setEditText("10 min")
    assert n_year <= win.nuc_proxy.rowCount() <= total
    win.min_half_life.setEditText("quatsch")
    assert "b00020" in win.min_half_life.styleSheet() and win.nuc_proxy.rowCount() == total
    win.min_half_life.setCurrentText("alle")
    assert win.nuc_proxy.rowCount() == total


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


# ----------------------------------------------------------------------------------------------
# Magische Zahlen, neue Verbindungen, Mehrfachauswahl (Etappe 6c, Teil D)
# ----------------------------------------------------------------------------------------------
def test_magic_fields_and_conditions(db):
    from nucdb.plotting import PlotSpec, collect, fields
    from nucdb.plotting.data import doubly_magic
    fs = fields(db)
    for k in ("z_magic", "n_magic", "a_magic", "doubly_magic"):
        assert fs[k].group == "Kern"
    co = db.nuclide("Co-60")              # Z = 27, N = 33, A = 60
    pb = db.nuclide("Pb-214")             # Z = 82
    assert fs["z_magic"].get(db, co) == 0 and fs["z_magic"].get(db, pb) == 1
    assert not doubly_magic(pb)
    d = collect(db, PlotSpec("a", "z", where="z_magic or n_magic"))
    assert "Pb-214" in d.names and "Co-60" not in d.names
    # Klammern und Rangfolge: and bindet stärker als or
    a = collect(db, PlotSpec("a", "z", where="z_magic or stable and z < 5"))
    b = collect(db, PlotSpec("a", "z", where="(z_magic or stable) and z < 5"))
    assert "Pb-214" in a.names and "Pb-214" not in b.names
    assert set(b.names) == {"H-1", "H-2"}


def test_magic_in_own_formula(db):
    from nucdb.plotting import collect, PlotSpec
    from nucdb.plotting.store import Formula
    fm = [Formula("magic_any", "z_magic + n_magic + a_magic", "magisch")]
    d = collect(db, PlotSpec("a", "magic_any"), fm)
    assert d.y[d.index("Pb-214")] == 1.0


def test_new_connect_groups(db):
    from fractions import Fraction
    from nucdb.plotting import CONNECT, PlotSpec, collect
    from nucdb.plotting.data import group_label, groups
    from nucdb.cli import CONNECT_CHOICES
    assert tuple(CONNECT) == CONNECT_CHOICES
    d = collect(db, PlotSpec("n", "z", connect="stable"))
    g = groups(d)
    assert list(g) == [0] and {d.names[i] for i in g[0]} == {"H-1", "H-2", "Ne-22", "Ni-60"}
    assert group_label(0, "stable") == "stabil"
    d = collect(db, PlotSpec("n", "z", connect="n_minus_z"))
    assert {d.names[i] for i in groups(d)[0]} == {"H-2", "Na-22"}
    assert {d.names[i] for i in groups(d)[6]} == {"Co-60"}
    nz = groups(d, "n_over_z")
    assert {d.names[i] for i in nz[Fraction(1)]} == {"H-2", "Na-22"}
    assert group_label(Fraction(6, 5), "n_over_z") == "N/Z = 6/5"
    zn = groups(d, "z_minus_n")
    assert {d.names[i] for i in zn[0]} == {"H-2", "Na-22"}
    m = groups(d, "magic")
    assert {d.names[i] for i in m[(0, 82)]} == {"Pb-214"}
    assert group_label((0, 82), "magic") == "Z = 82 (Pb)" and group_label((1, 126), "magic") == "N = 126"
    # Ausgleichsgerade je Gruppe funktioniert auch mit den neuen Gruppen
    d = collect(db, PlotSpec("a", "z", connect="stable", fit="groups"))
    assert len(d.fits) == 1 and d.fits[0].label == "stabil"


@pytest.mark.parametrize("kind", ["scatter", "grid", "hist"])
def test_render_doubly_magic_and_new_connects(db, mpl, kind, tmp_path):
    from matplotlib.figure import Figure
    from nucdb.plotting import PlotSpec, collect
    from nucdb.plotting.render import draw
    db.user.add_nuclide("O-16", stable=True)                 # doppelt magisch (Z = N = 8)
    spec = PlotSpec("n", "z", "decay", kind=kind, magic=True)
    for connect in (None, "magic", "stable", "n_over_z") if kind == "scatter" else (None,):
        d = collect(db, spec.with_(connect=connect))
        assert [d.names[i] for i in d.doubly_magic()] == ["O-16"]
        fig = Figure()
        draw(fig, d, highlight="Co-60", marked=["Co-60", "Na-22", "Rn-222"])
        fig.savefig(tmp_path / f"{kind}_{connect}.png")


def test_set_highlight_marks(db, mpl):
    from matplotlib.figure import Figure
    from nucdb.plotting import PlotSpec, collect
    from nucdb.plotting.render import draw, set_highlight
    d = collect(db, PlotSpec("a", "z"))
    drawn = draw(Figure(), d, highlight="Co-60", marked=["Co-60", "Na-22", "Pb-214"])
    assert drawn.highlight is not None and len(drawn.extra["marks"]) == 4     # 2 weitere × (Ring, Name)
    assert not set_highlight(drawn, "Tc-99m", ["Na-22"])                       # Isomer nicht im Plot
    assert drawn.highlight is None and len(drawn.extra["marks"]) == 2


def test_plot_tab_selection_list(tab):
    tab.select_preset("ba")
    tab.refresh()
    with pytest.raises(ValueError, match="xx"):
        tab.change_selection("Co-60, xx")
    assert tab.change_selection("co60; Na-22 Pb-214")
    assert tab.marked == ["Co-60", "Na-22", "Pb-214"]
    assert tab.current == "Co-60" and tab.panel.current == "Co-60"
    assert "(1/3)" in tab.sel_label.text()
    tab.step_selection(1)
    assert tab.current == "Na-22" and tab.panel.current == "Na-22"
    tab.step_selection(-1)
    tab.step_selection(-1)
    assert tab.current == "Pb-214"
    tab.select_preset("chart_decay")                                   # Auswahl bleibt beim Plotwechsel
    tab.refresh()
    assert tab.marked == ["Co-60", "Na-22", "Pb-214"] and tab.current == "Pb-214"
    tab.set_current("Na-22")                                           # aus dem Editor, gehört zur Auswahl
    assert tab.marked == ["Co-60", "Na-22", "Pb-214"]
    tab.show_point("Co-60", add=True)                                  # Strg+Klick: wieder heraus
    assert tab.marked == ["Na-22", "Pb-214"]
    tab.show_point("Rn-222", add=True)
    assert tab.marked == ["Na-22", "Pb-214", "Rn-222"] and tab.current == "Rn-222"
    tab.set_current("Ni-60")                                           # fremdes Nuklid: neue Auswahl
    assert tab.marked == ["Ni-60"]
    assert not tab.btn_next.isEnabled()
    tab.select_preset("halflife")                                       # stabiles Ni-60 fehlt dort
    tab.refresh()
    assert "nicht im Plot" in tab.sel_label.text()
    tab.change_selection("")
    assert tab.marked == [] and tab.current is None


def test_no_fit_on_category_axis():
    from nucdb import NucDB
    d = collect(NucDB(), PlotSpec("decay", "half_life_s", logx=True, logy=True, fit="all"))
    assert d.fits == []


def test_invalid_condition_is_not_dropped(tab, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    tab.where.setText("z >> ")
    tab._where_changed()
    tab.logx.toggle()                                   # andere Einstellung ändern
    tab.refresh()
    assert tab.data is None and "Bedingung" in tab.info.text()
    assert tab.save_preset("x") is None
    tab.where.setText("")
    tab._where_changed()
