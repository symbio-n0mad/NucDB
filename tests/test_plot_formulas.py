"""Eigene Formeln, Ausdrücke als Achsen, Bedingungen, eigene Vorlagen (Etappe 6c, Teil B)."""

from __future__ import annotations

import json
import math
import os

import pytest

from nucdb.cli import main
from nucdb.plotting import (Formula, FormulaError, PlotSpec, PlotStore, collect, compile_expression, fields,
                            formula_errors)
from nucdb.plotting.formula import evaluate

KNOWN = ("a", "z", "n", "half_life_s", "even_odd")


def ev(text, **values):
    return evaluate(compile_expression(text, KNOWN), values)


def test_expression_arithmetic_and_functions():
    assert ev("z / sqrt(a)", z=92, a=238) == pytest.approx(92 / math.sqrt(238))
    assert ev("2 ^ 3 + 2 ** 3") == 16.0                                  # ^ ist Potenz
    assert ev("2 * 3 ^ 2") == 18.0 and ev("2 ^ 3 ^ 2") == 512.0          # Vorrang und rechtsassoziativ
    assert ev('even_odd == "g^g"', even_odd="g^g") is True               # ^ in Text bleibt
    assert ev("log10(half_life_s)", half_life_s=1000) == pytest.approx(3)
    assert ev("ln(e) + lg(100) + log2(8)") == pytest.approx(6)
    assert ev("max(a, z, 5) - min(a, z)", a=3, z=4) == 2
    assert ev("round(2.567, 2)") == pytest.approx(2.57)
    assert ev("cbrt(-8)") == pytest.approx(-2)
    assert ev("a % 2 == 0 and z > 80", a=238, z=92) is True
    assert ev('even_odd == "gg"', even_odd="gg") is True
    assert ev("1 if z > 50 else -1", z=20) == -1.0
    assert ev("not z", z=0) is True


def test_expression_undefined_results_are_none():
    assert ev("1 / (a - a)", a=5) is None
    assert ev("log10(z)", z=-1) is None
    assert ev("sqrt(z)", z=-4) is None
    assert ev("z ** 0.5", z=-4) is None                                 # komplex
    assert ev("9 ^ 9 ^ 9") is None                                      # Überlauf statt Hängen
    assert ev("a ^ a ^ a", a=238) is None
    assert ev("z + 1", z=None) is None                                   # Größe fehlt
    assert ev('even_odd + 1', even_odd="gg") is None                     # Text + Zahl


@pytest.mark.parametrize("bad", ['__import__("os")', "().__class__", "[1, 2]", "lambda: 1", "z[0]", "{}",
                                 "open('x')", "exec('1')", "f(1)", "x + 1", "sqrt", "sqrt(x=1)", "a if",
                                 "", "a := 1", "z.real", "1 in (1, 2)", "a << 2"])
def test_expression_rejects(bad):
    with pytest.raises(FormulaError):
        compile_expression(bad, KNOWN)


def test_unknown_name_suggests():
    with pytest.raises(FormulaError, match="half_life_s"):
        compile_expression("half_lif_s * 2", KNOWN)


def test_formula_fields_and_errors(db):
    fm = [Formula("twice", "gn * 2"), Formula("gn", "z / sqrt(a)", "Z/√A", "x", log=True),
          Formula("z", "1"), Formula("bad", "foo + 1"), Formula("1x", "z"), Formula("loop1", "loop2"),
          Formula("loop2", "loop1")]
    fs = fields(db, fm)
    assert fs["gn"].group == "Eigene Formeln" and fs["gn"].title == "Z/√A (x)" and fs["gn"].log
    co = db.nuclide("Co-60")
    assert fs["twice"].get(db, co) == pytest.approx(2 * 27 / math.sqrt(60))   # Formel benutzt spätere Formel
    errors = formula_errors(db, fm)
    assert set(errors) == {"z", "bad", "1x", "loop1", "loop2"}
    assert "eingebaute" in errors["z"] and "foo" in errors["bad"]


def test_collect_with_expressions_and_where(db):
    d = collect(db, PlotSpec("z / sqrt(a)", "half_life_s * 2", logy=True))
    i = d.index("Co-60")
    assert d.x[i] == pytest.approx(27 / math.sqrt(60)) and d.x_field.label == "z / sqrt(a)"
    assert d.y[i] == pytest.approx(2 * 5.2711 * 365.2422 * 86400)
    assert d.sources == ["TEST-A"]                                          # Quellen der benutzten Größen
    w = collect(db, PlotSpec("a", "z", where='a % 2 == 0 and even_odd == "gg"'))
    assert set(w.names) == {"Ni-60", "Ne-22", "Rn-222", "Po-218", "Pb-214"}
    assert "Bedingung" in w.spec.selection()
    w2 = collect(db, PlotSpec("a", "z", where="branch_alpha > 50"))         # fehlender Wert: Nuklid fällt weg
    assert set(w2.names) == {"Rn-222", "Po-218", "At-218"}
    with pytest.raises(KeyError, match="unbekannte Funktion"):
        collect(db, PlotSpec("a", "evil(z)"))
    with pytest.raises(KeyError, match="Unbekannte Größe"):
        collect(db, PlotSpec("a", "gibt_es_nicht"))
    with pytest.raises(ValueError, match="Bedingung"):
        collect(db, PlotSpec("a", "z", where="z >"))


def test_collect_with_saved_formula(db, tmp_path):
    fm = [Formula("gn", "z / sqrt(a)")]
    d = collect(db, PlotSpec("gn", "z", color="gn"), fm)
    assert d.x == d.c and len(d) == 12
    dat = (tmp_path / "f.dat")
    from nucdb.plotting import write_table
    write_table(collect(db, PlotSpec("z / sqrt(a)", "z")), dat)
    header = [line for line in dat.read_text(encoding="utf-8").splitlines() if line.startswith("# name")][0]
    assert header.split()[-1] == "z/sqrt(a)"                                # Spaltenkopf ohne Leerzeichen


def test_spec_dict_roundtrip():
    s = PlotSpec("a", "z", "decay", logy=True, z_range=(52, None), decay="α", where="a > 1", fit="all")
    d = s.to_dict()
    assert d["z_range"] == [52, None] and "kind" not in d                   # Standardwerte weggelassen
    assert PlotSpec.from_dict(json.loads(json.dumps(d))) == s
    assert PlotSpec.from_dict({**d, "neu_in_spaeterer_version": 1}) == s


def test_store_roundtrip(tmp_path):
    path = tmp_path / "cfg" / "plots.json"
    st = PlotStore(path)
    assert st.formulas == [] and not path.exists()
    st.set_formula(Formula("gn", "z / sqrt(a)", "GN", "x"))
    st.set_formula(Formula("gn2", "gn * 2"))
    p = st.set_preset("Mein GN-Plot", PlotSpec("gn", "half_life_s", logy=True, where="a > 200"))
    assert p.key == "mein_gn_plot"
    assert st.set_preset("BA", PlotSpec("a", "z")).key == "eigene_ba"     # eingebaute Vorlage nicht überdecken
    st.save()
    st2 = PlotStore(path)
    assert st2.formulas == st.formulas
    assert st2.presets["mein_gn_plot"].spec == p.spec
    assert st2.users_of("gn") == ["Formel gn2", "Vorlage Mein GN-Plot"]
    st2.set_formula(Formula("gx", "z"), old_key="gn")                      # umbenennen
    assert [f.key for f in st2.formulas] == ["gx", "gn2"]
    assert st2.remove_formula("gx") and not st2.remove_formula("gx")
    assert st2.remove_preset("eigene_ba")


def test_store_corrupt_file_is_kept(tmp_path):
    path = tmp_path / "plots.json"
    path.write_text("{kaputt", encoding="utf-8")
    st = PlotStore(path)
    assert st.error and st.formulas == []
    st.set_formula(Formula("a2", "a * 2"))
    st.save()
    assert (tmp_path / "plots.defekt.json").read_text(encoding="utf-8") == "{kaputt"
    assert PlotStore(path).formulas[0].key == "a2"


def test_default_store_location(_user_config):
    assert PlotStore().path == _user_config / "nucdb" / "plots.json" or os.name == "nt"


def test_cli_formula_and_expressions(dbdir, tmp_path, capsys):
    base = ["--db", str(dbdir), "--no-overlay"]
    assert main([*base, "formula", "add", "gn", "z / sqrt(a)", "--unit", "x"]) == 0
    assert main([*base, "formula", "add", "bad", "foo + 1"]) == 2
    assert main([*base, "formula", "add", "z", "1"]) == 2                  # eingebaute Größe
    assert main([*base, "formula", "list"]) == 0
    assert "gn = z / sqrt(a) [x]" in capsys.readouterr().out
    out = tmp_path / "gn.csv"
    assert main([*base, "plot", "--x", "gn", "--y", "half_life_s * 2", "--where", "a > 200", "-o", str(out)]) == 0
    assert "5 Nuklide" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8").splitlines()[0] == "name,z,n,a,gn,half_life_s * 2"
    assert main([*base, "plot", "--list"]) == 0
    assert "[= z / sqrt(a)]" in capsys.readouterr().out
    assert main([*base, "plot", "--x", "a", "--y", "z", "--where", "z >", "-o", str(out)]) == 2
    assert main([*base, "plot", "--x", "a", "--y", "evil(z)", "-o", str(out)]) == 2
    assert main([*base, "formula", "remove", "gn"]) == 0
    assert main([*base, "formula", "remove", "gn"]) == 2


def test_cli_user_preset(dbdir, tmp_path, capsys):
    st = PlotStore()
    st.set_preset("Alpha", PlotSpec("a", "z", decay="α"))
    st.save()
    out = tmp_path / "p.csv"
    assert main(["--db", str(dbdir), "--no-overlay", "plot", "alpha", "-o", str(out)]) == 0
    assert "3 Nuklide" in capsys.readouterr().out


# --- Editor ----------------------------------------------------------------------------------------
@pytest.fixture()
def tab(db, tmp_path):
    pytest.importorskip("matplotlib")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from nucdb.gui.plot_tab import PlotTab
    store = PlotStore(tmp_path / "plots.json")
    store.set_formula(Formula("gn", "z / sqrt(a)", "Z/√A"))
    t = PlotTab(db, store=store)
    t.resize(900, 700)
    t.show()
    yield t
    t.close()


def _enter(combo, text):
    combo.lineEdit().setText(text)
    combo.lineEdit().returnPressed.emit()
    combo.lineEdit().editingFinished.emit()


def test_field_combo_groups_search_and_expression(tab):
    x = tab.x
    headers = [x.itemText(i) for i in range(x.count()) if str(x.itemData(i)).startswith("__group__")]
    assert headers[0] == "── Kern ──" and "── Eigene Formeln ──" in headers
    assert x.findData("decay") >= 0 and tab.color.findData("decay") >= 0  # Kategorien auch als Achse
    _enter(x, "s_2n")                                                       # einziger Treffer
    assert x.currentData() == "s_2n_mev"
    _enter(x, "Halbwertszeit")                                              # mehrdeutig → als Ausdruck: Fehler
    assert x.currentData() == "s_2n_mev" and "b00020" in tab.info.text()
    _enter(x, "a * 2")
    assert x.currentData() == "a * 2" and tab.data.x_field.key == "a * 2"
    assert tab.preset.currentData() == "__custom__"
    _enter(tab.y, "gn")
    assert tab.data.y_field.label == "Z/√A"


def test_where_and_presets(tab):
    tab.x.set_key("a")
    tab.y.set_key("z")
    tab.where.setText("a > 200")
    tab.where.editingFinished.emit()
    assert set(tab.data.names) == {"Rn-222", "Po-218", "At-218", "Pb-214", "Bi-214"}
    tab.where.setText("a >")
    tab.where.editingFinished.emit()
    assert "b00020" in tab.where.styleSheet() and tab.spec().where == "a >"     # bleibt, Plot meldet den Fehler
    tab.where.setText("a > 200")
    tab.where.editingFinished.emit()
    _enter(tab.x, "a / 2")
    key = tab.save_preset("Schwere halbe")
    assert key == "schwere_halbe" and tab.preset.currentData() == "user:schwere_halbe"
    assert tab.btn_del_preset.isEnabled()
    assert PlotStore(tab.store.path).presets[key].spec.x == "a / 2"
    tab.select_preset("ba")
    assert tab.spec().where is None and not tab.btn_del_preset.isEnabled()
    tab.select_preset(key)                                                  # Ausdruck wird wieder aufgenommen
    assert tab.x.currentData() == "a / 2" and tab.spec().where == "a > 200" and len(tab.data) == 5
    assert tab.export_data(str(tab.store.path.parent / "x.csv")).name == "x.csv"
    assert tab._default_name() == "schwere_halbe"
    assert tab.delete_preset(confirm=False)
    assert key not in PlotStore(tab.store.path).presets and tab.preset.currentData() == "__custom__"


def test_formula_dialogs(tab, db):
    from nucdb.gui.formula_dialog import FormulaEditor, FormulaManager
    m = FormulaManager(db, tab.store)
    assert m.list.count() == 1
    ed = FormulaEditor(db, tab.store)
    ed.key.setText("gn")
    ed.expr.setText("a * 2")
    assert not ed.try_accept() and "gibt es schon" in ed.preview.text()
    ed.key.setText("z")
    assert not ed.try_accept() and "eingebaute" in ed.preview.text()
    ed.key.setText("doppelt")
    ed.expr.setText("gn * 2 +")
    assert not ed.try_accept()
    ed.expr.setText("gn * 2")
    ed.update_preview()
    assert "Werte für" in ed.preview.text() and "Co-60" in ed.preview.text()
    assert ed.try_accept()
    m.apply(ed.result_formula)
    assert m.changed and m.list.count() == 2
    old = tab.store.formula("gn")
    ed2 = FormulaEditor(db, tab.store, old)                                 # eigenen Namen behalten ist erlaubt
    ed2.expr.setText("z / a")
    assert ed2.try_accept()
    m.apply(ed2.result_formula, "gn")
    tab.formulas_changed()
    assert tab.x.findData("doppelt") >= 0
    m.list.setCurrentRow(0)
    assert m.delete(confirm=False) and [f.key for f in tab.store.formulas] == ["doppelt"]
    tab.formulas_changed()
    assert tab.x.findData("gn") < 0


def test_store_with_wrong_types(tmp_path):
    path = tmp_path / "plots.json"
    path.write_text('{"formulas": 5, "presets": "x"}', encoding="utf-8")
    st = PlotStore(path)
    assert st.formulas == [] and st.presets == {}
