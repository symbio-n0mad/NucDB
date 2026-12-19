"""Eigene Data-Sheets (PDF): Erkennung der Massenzahl, Einlesen, Menü und Dialog. Die PDFs entstehen im Test."""

import os
from pathlib import Path

import pytest

from nucdb.datasheets import DatasheetStore, format_ranges, mass_from_name, mass_from_text, recognize, year_of


@pytest.mark.parametrize("name, a", [
    ("NDS_A60.pdf", 60), ("A=60 (2013).pdf", 60), ("a060.pdf", 60), ("A-137_2007.pdf", 137), ("mass_152.pdf", 152),
    ("Masse 3.pdf", 3), ("data60.pdf", None), ("1-s2.0-S0090375213000562-main.pdf", None),
    ("Nuclear Data Sheets 114 (2013).pdf", None), ("A60_A61.pdf", None), ("A=301.pdf", None),
])
def test_mass_from_name(name, a):
    assert mass_from_name(name)[0] == a


def test_mass_from_name_says_why():
    assert mass_from_name("A60_A61.pdf") == (None, "mehrere Massenzahlen im Namen: 60, 61")


def test_mass_from_title():
    page = ("Available online at www.sciencedirect.com\nNuclear Data Sheets 114 (2013) 1849–2022\n"
            "Nuclear Data Sheets for A = 60\nE. Browne and J.K. Tuli")
    assert mass_from_text(page) == (60, "") and year_of("x.pdf", page) == 2013
    assert mass_from_text("60Ni Adopted Levels, Gammas")[0] == 60
    assert mass_from_text("Nuclear Data Sheets for A = 60 … Nuclear Data Sheets for A = 61")[0] is None       # nicht raten
    assert mass_from_text("Inhalt")[1] == "keine Massenzahl in Name oder Titel"
    assert year_of("A60_2019.pdf") == 2019 and year_of("A60.pdf") is None


def test_format_ranges():
    assert format_ranges([1, 2, 3, 7, 9, 10]) == "1–3, 7, 9–10" and format_ranges([]) == ""


def _pdf(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 " + text.encode() + os.urandom(8))      # Inhalt egal: der Text kommt aus read_text
    return path


def test_scan_new_and_changed_only(tmp_path):
    d = tmp_path / "pdfs"
    _pdf(d / "NDS_A60.pdf")
    _pdf(d / "unter" / "download.pdf", "TITLE137")
    _pdf(d / "kaputt.pdf")
    (d / "notiz.txt").write_text("kein PDF")
    texts = {"download.pdf": "Nuclear Data Sheets 108 (2007) 2035\nNuclear Data Sheets for A = 137", "NDS_A60.pdf": ""}
    read = []

    def read_text(p):
        read.append(p.name)
        if p.name == "kaputt.pdf":
            raise ValueError("InvalidFileFormat")
        return texts[p.name]
    s = DatasheetStore(tmp_path / "cfg.json")
    s.add_folder(d)
    res = s.scan_all(read_text)
    assert sorted(x.name for x in res.found) == ["NDS_A60.pdf", "download.pdf"]
    assert [(x.name, x.problem) for x in res.unclear] == [("kaputt.pdf", "nicht lesbar (InvalidFileFormat)")]
    hit = s.for_mass(137)[0]
    assert (hit.how, hit.year) == ("title", 2007) and s.for_mass(60)[0].how == "name"
    s.save()
    s2 = DatasheetStore(tmp_path / "cfg.json")
    read.clear()
    res = s2.scan_all(read_text)
    assert res.unchanged == 3 and not res.found and not res.unclear and read == []
    _pdf(d / "NDS_A60.pdf", "neue Fassung")                                  # geändert: neu einlesen
    assert [x.name for x in s2.scan_all(read_text).found] == ["NDS_A60.pdf"]


def test_unclear_stays_open_and_manual_wins(tmp_path):
    d = tmp_path / "pdfs"
    p = _pdf(d / "scan0001.pdf")
    s = DatasheetStore(tmp_path / "cfg.json")
    s.add_folder(d)
    s.scan_all(lambda _p: "Inhaltsverzeichnis")
    assert [x.name for x in s.unclear()] == ["scan0001.pdf"] and s.for_mass(60) == []
    s.assign(p, 60)
    assert s.for_mass(60)[0].how == "manual" and not s.unclear()
    _pdf(p, "geändert")
    s.scan_all(lambda _p: "immer noch nichts")
    assert s.for_mass(60)[0].how == "manual"                                 # Erkennung findet nichts: bleibt
    with pytest.raises(ValueError):
        s.assign(p, 0)
    s.assign(p, None)
    assert s.unclear()[0].problem == "von Hand zurückgesetzt"


def test_editions_newest_first_gaps_and_moved_files(tmp_path):
    d = tmp_path / "pdfs"
    for n in ("A60_2003.pdf", "A60_2013.pdf", "A1.pdf", "A3.pdf"):
        _pdf(d / n)
    s = DatasheetStore(tmp_path / "cfg.json")
    s.add_folder(d)
    s.scan_all(None)
    assert [x.year for x in s.for_mass(60)] == [2013, 2003]
    assert format_ranges(s.gaps()) == "2, 4–59" and s.gaps({1, 2, 3}) == [2]
    (d / "A3.pdf").rename(tmp_path / "A3.pdf")
    assert [x.name for x in s.missing()] == ["A3.pdf"]
    s.forget([x.path for x in s.missing()])
    assert s.for_mass(3) == []
    s.remove_folder(str(d.resolve()))
    assert not s.sheets and not s.configured


def test_broken_config_is_kept(tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text("{kaputt")
    s = DatasheetStore(cfg)
    assert s.error and not s.configured
    s.add_folder(tmp_path)
    s.save()
    assert cfg.with_suffix(".defekt.json").read_text() == "{kaputt" and DatasheetStore(cfg).folders


def test_recognize_without_reader(tmp_path):
    assert recognize(_pdf(tmp_path / "x.pdf")).problem == "keine Massenzahl in Name oder Titel"


# --- Oberfläche ---------------------------------------------------------------------------
@pytest.fixture()
def qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtPdf")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _real_pdf(path: Path, lines: list[str]) -> Path:
    from PySide6.QtGui import QPainter, QPdfWriter
    path.parent.mkdir(parents=True, exist_ok=True)
    w = QPdfWriter(str(path))
    p = QPainter(w)
    for i, line in enumerate(lines):
        p.drawText(200, 400 + 300 * i, line)
    p.end()
    return path


def test_read_pdf_text(qt, tmp_path):
    from nucdb.gui.datasheets import read_pdf_text
    pdf = _real_pdf(tmp_path / "download.pdf", ["Nuclear Data Sheets 114 (2013) 1849", "Nuclear Data Sheets for A = 60"])
    text = read_pdf_text(pdf)
    assert mass_from_text(text)[0] == 60 and year_of("x", text) == 2013
    bad = tmp_path / "kaputt.pdf"
    bad.write_bytes(b"kein pdf")
    with pytest.raises(ValueError):
        read_pdf_text(bad)


def _texts(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_menu_entries(qt, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMenu, QWidget
    from nucdb.gui import datasheets as gd
    opened, urls = [], []
    monkeypatch.setattr(gd.QDesktopServices, "openUrl", lambda u: urls.append(u.toString()) or True)
    parent = QWidget()
    store = DatasheetStore(tmp_path / "cfg.json")
    ds = gd.Datasheets(parent, store, opener=lambda p: opened.append(p) or True)
    m = QMenu()
    ds.add_to(m, "Co-60")
    assert _texts(m) == ["PDF-Ordner festlegen …"]
    for n in ("A60_2003.pdf", "A60_2013.pdf"):
        store.assign(_pdf(tmp_path / n), 60)
    m.clear()
    acts = ds.add_to(m, "Ni-60")
    assert _texts(m) == ["Eigenes PDF für A = 60 (2013)", "Eigenes PDF für A = 60 (2003)", "Eigene PDFs verwalten …"]
    acts[0].trigger()
    assert opened == [str((tmp_path / "A60_2013.pdf").resolve())]
    m.clear()
    acts = ds.add_to(m, "Cs-137")
    assert _texts(m) == ["Eigenes PDF für A = 137: Datei zuordnen …", "Freies ENSDF-Datenblatt für Cs-137 (PDF)",
                         "Eigene PDFs verwalten …"]
    acts[1].trigger()
    assert urls == ["https://www.nndc.bnl.gov/ensnds/137/Cs/adopted.pdf"]
    ds.assign_file(137, str(_pdf(tmp_path / "irgendwas.pdf")))
    assert store.for_mass(137)[0].how == "manual" and DatasheetStore(tmp_path / "cfg.json").for_mass(137)
    m.clear()
    ds.add_to(m, None)
    assert not m.actions()[0].isEnabled()
    (tmp_path / "A60_2013.pdf").unlink()                                   # verschoben: Meldung statt Öffnen
    warned = []
    monkeypatch.setattr(gd.QMessageBox, "warning", lambda *a: warned.append(a[2]))
    ds.open(store.for_mass(60)[0])
    assert "nicht mehr da" in warned[0] and len(opened) == 2


def test_dialog_scan_cancel_and_assign(qt, tmp_path):
    from nucdb.gui.datasheets import DatasheetDialog
    d = tmp_path / "pdfs"
    _real_pdf(d / "download.pdf", ["Nuclear Data Sheets for A = 60"])
    _real_pdf(d / "scan.pdf", ["Seite 1"])
    _pdf(d / "A3.pdf")
    store = DatasheetStore(tmp_path / "cfg.json")
    dlg = DatasheetDialog(store)
    dlg.add_folder(str(d))                                                 # startet das Einlesen
    dlg.cancel_scan()
    assert "abgebrochen" in dlg.progress.format() and dlg.btn_scan.isEnabled()
    dlg.run_scan()                                                         # setzt fort
    assert {s.name: s.a for s in store.sheets.values()} == {"download.pdf": 60, "scan.pdf": None, "A3.pdf": 3}
    assert dlg.table.item(0, 0).text() == "scan.pdf"                      # Unklares zuerst, Pfad im Tooltip
    assert dlg.table.item(0, 0).toolTip() == str((d / "scan.pdf").resolve())
    assert "2 PDFs für 2 Massenzahlen, 1 unklar" in dlg.summary.text() and "A = 1–2, 4–59" in dlg.summary.text()
    dlg.assign(str((d / "scan.pdf").resolve()), 61)
    assert DatasheetStore(tmp_path / "cfg.json").for_mass(61)[0].how == "manual"
    (d / "A3.pdf").unlink()
    dlg.refresh()
    assert "1 nicht mehr vorhanden" in dlg.summary.text() and dlg.btn_forget.isEnabled()
    dlg.forget_missing()
    assert store.for_mass(3) == []
    dlg.close()


def test_cancel_before_first_file_is_reported(tmp_path):
    d = tmp_path / "pdfs"
    _pdf(d / "NDS_A60.pdf")
    s = DatasheetStore(tmp_path / "cfg.json")
    s.add_folder(d)
    assert s.scan_all(lambda _p: "", cancelled=lambda: True).cancelled
