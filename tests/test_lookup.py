"""Nachschlagen: Adressen, Ziele des Benutzers, Knopf, Menüs und Dialog. Kein Test greift aufs Netz zu."""

import json
import os
import re

import pytest

from nucdb import NucDB, lookup
from nucdb.lookup import BUILTIN, LookupStore, Target, check_template, url_for

T = {t.key: t.template for t in BUILTIN}


@pytest.mark.parametrize("key, nuclide, url", [
    ("nudat_decay", "Co-60", "https://www.nndc.bnl.gov/nudat3/decaysearchdirect.jsp?nuc=60Co&unc=NDS"),
    ("nudat_decay", "Tc-99m", "https://www.nndc.bnl.gov/nudat3/decaysearchdirect.jsp?nuc=99Tc&unc=NDS"),
    ("nudat_levels", "n-1", "https://www.nndc.bnl.gov/nudat3/getdataset.jsp?nucleus=1n&unc=NDS"),
    ("ensdf_pdf", "Ba-137m", "https://www.nndc.bnl.gov/ensnds/137/Ba/adopted.pdf"),
    ("ensdf_pdf", "n-1", "https://www.nndc.bnl.gov/ensnds/1/n/adopted.pdf"),
    ("ensdf_pdf", "Og-294", "https://www.nndc.bnl.gov/ensnds/294/Og/adopted.pdf"),
    ("livechart", "60Co", "https://www-nds.iaea.org/relnsd/vcharthtml/VChartHTML.html#&showtype=0&lastnuc=60Co"),
    ("ddep_tables", "Ba-137m", "https://www.lnhb.fr/nuclides/Ba-137m_tables.pdf"),
    ("ddep_comments", "Co-60", "https://www.lnhb.fr/nuclides/Co-60_com.pdf"),
])
def test_addresses(key, nuclide, url):
    assert url_for(T[key], nuclide) == url


def test_builtin_targets_are_sound():
    assert len(T) == len(BUILTIN)
    for t in BUILTIN:
        check_template(t.template)
        assert t.template.startswith("https://") and t.label and t.tip


def test_all_placeholders():
    assert url_for("https://x.org/{Z}/{N}/{A}/{symbol}?q={name}", "tc99m") == "https://x.org/43/56/99/Tc?q=Tc-99m"


@pytest.mark.parametrize("template, message", [
    ("", "https"), ("https://", "https"), ("file:///etc/passwd", "https"), ("javascript:alert(1)", "https"),
    ("ftp://x.org/{A}", "https"), ("x.org/{A}", "https"), ("https://[kaputt/{A}", "https"),
    ("https://x.org/{B}", "{B}"), ("https://x.org/{}", "{}"), ("https://x.org/{A.real}", "Platzhalter"),
    ("https://x.org/{A:>9999}", "Platzhalter"), ("https://x.org/{name!r}", "Platzhalter"),
    ("https://x.org/{A", "Klammern"), ("https://{symbol}.org/", "Servernamen"), ("https://x.org/a b", "Leerzeichen"),
])
def test_bad_templates(template, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        check_template(template)


# --- Einstellung ------------------------------------------------------------------------------
def test_store_keeps_only_changes(_user_config):
    s = LookupStore()
    assert s.targets == list(BUILTIN) and s.last == "nudat_decay" and str(s.path).startswith(str(_user_config))
    own = Target("own_1", "Wikipedia", "https://de.wikipedia.org/w/index.php?search={name}")
    changed = Target("livechart", "LC", "https://example.org/{A}{symbol}", BUILTIN[3].tip)
    s.targets = [own, changed] + [t for t in BUILTIN if t.key != "livechart"]
    s.hidden, s.last = {"nudat_levels"}, "own_1"
    s.save()
    assert [t["key"] for t in json.loads(s.path.read_text(encoding="utf-8"))["targets"]] == ["own_1", "livechart"]
    r = LookupStore()
    assert (r.targets, r.hidden, r.last) == (s.targets, {"nudat_levels"}, "own_1")


def test_new_builtin_target_appears(monkeypatch):
    s = LookupStore()
    s.targets.reverse()
    s.save()
    new = Target("neu", "Neu", "https://example.org/{A}")
    monkeypatch.setattr(lookup, "_BUILTIN", {**lookup._BUILTIN, "neu": new})
    assert LookupStore().targets == [*reversed(BUILTIN), new]


def test_damaged_file_is_kept():
    s = LookupStore()
    s.path.parent.mkdir(parents=True, exist_ok=True)
    s.path.write_text("{kaputt", encoding="utf-8")
    s = LookupStore()
    assert s.error and s.targets == list(BUILTIN)
    s.save()
    assert s.path.with_suffix(".defekt.json").read_text(encoding="utf-8") == "{kaputt"
    assert LookupStore().error is None


def test_unusable_entries_are_skipped():
    s = LookupStore()
    s.path.parent.mkdir(parents=True, exist_ok=True)
    s.path.write_text(json.dumps({"last": "fehlt", "hidden": "x", "order": 5, "targets": [
        7, {"key": "a"}, {"key": "b", "label": "B", "template": "file:///etc/passwd"}]}), encoding="utf-8")
    s = LookupStore()
    assert s.error is None and s.targets == list(BUILTIN) and not s.hidden and s.last == "nudat_decay"


def test_ddep_only_where_evaluated(dbdir):
    from nucdb.fileformat import read_file, write_file
    s = LookupStore()
    db = NucDB(dbdir, overlay=False)
    assert [t.key for t in s.available(db, "Co-60") if "ddep" in t.key] == ["ddep_list"]
    recs = read_file(dbdir / "nuclides.json")[1]
    next(r for r in recs if r["name"] == "Co-60")["ddep_reference"] = "erfunden"
    write_file(dbdir / "nuclides.json", "nuclides", recs)
    write_file(dbdir / "sources.json", "sources", read_file(dbdir / "sources.json")[1] + [{"key": "DDEP"}])
    db = NucDB(dbdir, overlay=False)
    assert [t.key for t in s.available(db, "Co-60") if "ddep" in t.key] == ["ddep_tables", "ddep_comments"]
    assert not [t for t in s.available(db, "Na-22") if "ddep" in t.key]
    s.last = "ddep_tables"
    assert s.default(db, "Co-60").key == "ddep_tables" and s.default(db, "Na-22").key == "nudat_decay"
    s.hidden = {t.key for t in BUILTIN}
    assert s.default(db, "Co-60") is None


# --- Editor -----------------------------------------------------------------------------------
@pytest.fixture()
def opened(monkeypatch):
    """Geöffnete Adressen; der Browser startet nie."""
    pytest.importorskip("PySide6")
    urls = []
    monkeypatch.setattr("nucdb.gui.lookup_menu.QDesktopServices.openUrl",
                        lambda u: urls.append(u.toString(u.ComponentFormattingOption.FullyEncoded)) or True)
    return urls


@pytest.fixture()
def win(db, tmp_path, monkeypatch, opened):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from nucdb.gui.main_window import MainWindow
    from nucdb.gui.peak_tab import PeakTab
    app = QApplication.instance() or QApplication([])
    ini = str(tmp_path / "peak.ini")
    monkeypatch.setattr(PeakTab, "settings", staticmethod(lambda: QSettings(ini, QSettings.Format.IniFormat)))
    w = MainWindow(db)
    w.app = app
    yield w
    w.close()


def entries(menu):
    return {a.text(): a for a in menu.actions() if not a.isSeparator()}


def test_button_opens_and_remembers(win, opened):
    act = win.act.lookup
    assert not act.default.isEnabled()                                   # noch kein Nuklid
    win.select_nuclide("Tc-99m")
    assert act.default.isEnabled() and act.default.text() == "Nachschlagen: NuDat 3, Zerfallsstrahlung"
    assert "Tc-99m" in act.default.toolTip()
    win.lookup_button.click()
    assert opened == ["https://www.nndc.bnl.gov/nudat3/decaysearchdirect.jsp?nuc=99Tc&unc=NDS"]
    menu = win.lookup_button.menu()
    menu.aboutToShow.emit()
    entries(menu)["LiveChart of Nuclides (IAEA)"].trigger()
    assert opened[-1].endswith("VChartHTML.html#&showtype=0&lastnuc=99Tc")
    assert act.default.text().endswith("LiveChart of Nuclides (IAEA)") and LookupStore().last == "livechart"
    act.default.trigger()
    assert len(opened) == 3 and opened[2] == opened[1]


def test_menu_bar_lists_targets(win, opened):
    m = win.act.lookup_menu
    m.aboutToShow.emit()
    assert not entries(m)["ENSDF-Datenblatt (PDF)"].isEnabled() and entries(m)["Ziele verwalten …"].isEnabled()
    win.select_nuclide("Co-60")
    m.aboutToShow.emit()
    assert list(entries(m))[:2] == ["Externe Nuklidkarte", "Gewähltes Nuklid in der Nuklidkarte zeigen"]
    entries(m)["ENSDF-Datenblatt (PDF)"].trigger()
    assert opened == ["https://www.nndc.bnl.gov/ensnds/60/Co/adopted.pdf"]


def test_menu_bar_offers_own_pdfs(win, opened):
    m = win.act.lookup_menu
    win.select_nuclide("Co-60")
    m.aboutToShow.emit()
    assert list(entries(m))[-1] == "PDF-Ordner festlegen …"                # ohne Ordner nur das
    win.act.datasheets.store.assign(__file__, 60)
    m.aboutToShow.emit()
    assert list(entries(m))[-2:] == ["Eigenes PDF für A = 60", "Eigene PDFs verwalten …"]


def test_follows_visible_tab(win, opened):
    """Nachgeschlagen wird, was im sichtbaren Tab gewählt ist, nicht die alte Auswahl der Nuklidliste."""
    win.select_nuclide("Co-60")
    win.tabs.setCurrentWidget(win.peak_tab)
    assert win.selected_nuclide() is None and not win.act.lookup.default.isEnabled()
    win.peak_tab.energy.setText("609.3")
    win.peak_tab.search()
    win.peak_tab.view.selectRow(0)
    assert win.selected_nuclide() == "Bi-214" and win.act.lookup.default.isEnabled()
    win.act.lookup.default.trigger()
    assert "nuc=214Bi" in opened[-1]
    win.peak_tab.energy.setText("5")                                     # nichts gefunden: keine Auswahl mehr
    win.peak_tab.search()
    assert win.selected_nuclide() is None and not win.act.lookup.default.isEnabled()
    win.tabs.setCurrentWidget(win.plot_tab)
    win.plot_tab.panel.show_nuclide("Na-22")
    assert win.selected_nuclide() == "Na-22" and "Na-22" in win.act.lookup.default.toolTip()
    win.tabs.setCurrentIndex(0)
    assert win.selected_nuclide() == "Co-60"


def test_context_menus(win, opened):
    win.select_nuclide("Co-60")
    sub = entries(win.act.table_menu("nuclides"))["Co-60 nachschlagen"].menu()
    assert "Ziele verwalten …" in entries(sub)
    menu = win.act.nuclide_menu("Bi-214")
    assert list(entries(menu)) == ["Bi-214 öffnen", "Bi-214 in der Nuklidkarte zeigen", "Bi-214 in der Zerfallsreihe zeigen",
                                   "Linien von Bi-214 in der Peak-Suche", "Bi-214 im Niveauschema zeigen",
                                   "Bi-214 nachschlagen"]
    entries(entries(menu)["Bi-214 nachschlagen"].menu())["NuDat 3, Niveaus und Gammas"].trigger()
    assert opened == ["https://www.nndc.bnl.gov/nudat3/getdataset.jsp?nucleus=214Bi&unc=NDS"]
    entries(menu)["Bi-214 öffnen"].trigger()
    assert win.current == "Bi-214"


def test_right_click_in_peak_search(win, monkeypatch):
    asked = []
    monkeypatch.setattr(win, "_nuclide_context", lambda name, pos: asked.append(name))
    pk = win.peak_tab
    pk.context_requested.disconnect()
    pk.context_requested.connect(win._nuclide_context)
    pk.energy.setText("609.3")
    pk.search()
    pk.view.customContextMenuRequested.emit(pk.view.visualRect(pk.view.model().index(0, 0)).center())
    assert asked == ["Bi-214"]
    win.plot_tab.panel.context_requested.disconnect()
    win.plot_tab.panel.context_requested.connect(win._nuclide_context)
    win.plot_tab.panel.show_nuclide("Na-22")
    win.plot_tab.panel.view.customContextMenuRequested.emit(win.plot_tab.panel.view.rect().center())
    assert asked == ["Bi-214", "Na-22"]


def test_browser_failure_is_reported(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text, *a: shown.append(text))
    monkeypatch.setattr("nucdb.gui.lookup_menu.QDesktopServices.openUrl", lambda u: False)
    win.select_nuclide("Co-60")
    win.act.lookup.default.trigger()
    assert "nuc=60Co" in shown[0]                                        # Adresse zum Abschreiben


def test_manage_dialog(win, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox
    from nucdb.gui.lookup_menu import TargetsDialog
    store = win.act.lookup.store
    d = TargetsDialog(store, "Co-60", win)
    assert "nuc=60Co" in d.info.text() and d.btn_remove.text() == "Zurücksetzen" and not d.btn_remove.isEnabled()
    d.add_target()
    row = d.table.rowCount() - 1
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text, *a: warned.append(text))
    d.accept()                                                           # Adresse fehlt noch
    assert len(warned) == 1 and d.result() == 0 and store.targets == list(BUILTIN)
    d.table.item(row, 0).setText("Suche & Co")
    d.table.item(row, 1).setText("https://example.org/?q={name}")
    assert d.info.text().endswith("https://example.org/?q=Co-60") and d.btn_remove.text() == "Löschen"
    for _ in range(row):
        d.move(-1)
    assert d.table.currentRow() == 0 and not d.btn_up.isEnabled()
    d.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
    d.table.item(2, 0).setText("Niveaus")
    d.accept()
    assert [t.label for t in store.targets][:3] == ["Suche & Co", "NuDat 3, Zerfallsstrahlung", "Niveaus"]
    assert store.hidden == {"nudat_decay"} and LookupStore().targets == store.targets
    win.select_nuclide("Co-60")
    assert win.act.lookup.default.text() == "Nachschlagen: Suche && Co"        # bisheriges Ziel ist ausgeblendet

    d = TargetsDialog(store, "Co-60", win)
    d.table.selectRow(2)
    d.remove_or_reset()                                                  # geändertes mitgeliefertes Ziel
    assert d.row(2)[0] == BUILTIN[1]
    d.table.selectRow(0)
    d.remove_or_reset()                                                  # eigenes Ziel
    d.restore_defaults()
    d.accept()
    assert store.targets == list(BUILTIN) and not store.hidden


def test_cancel_changes_nothing(win):
    from nucdb.gui.lookup_menu import TargetsDialog
    store = win.act.lookup.store
    d = TargetsDialog(store, "Co-60", win)
    d.table.selectRow(2)
    d.remove_or_reset()
    d.move(1)
    d.reject()
    assert store.targets == list(BUILTIN) and not store.path.exists()


def test_wrong_types_do_not_crash():
    s = LookupStore()
    s.path.parent.mkdir(parents=True, exist_ok=True)
    s.path.write_text(json.dumps({"last": [], "order": []}), encoding="utf-8")
    assert LookupStore().last == "nudat_decay"


def test_no_ddep_pdf_for_nuclides_without_own_file(_user_config):
    class _N:
        def __init__(self, ref):
            self.fields = {"ddep_reference": ref}

    class _DB:
        def __init__(self, ref):
            self.ref = ref

        def sources(self):
            return ["DDEP"]

        def has_nuclide(self, name):
            return True

        def nuclide(self, name):
            return _N(self.ref)

    s = LookupStore()
    with_pdf = {t.key for t in s.available(_DB("DDEP 2019"), "Co-60")}
    without = {t.key for t in s.available(_DB("Linien aus der DDEP-Datei von Te-129m (keine eigene Datei)"), "Te-129")}
    assert with_pdf - without and all(t.when != "ddep" for t in s.targets if t.key in without)
