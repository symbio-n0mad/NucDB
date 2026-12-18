"""Englische Oberfläche: Katalog vollständig, Übersetzung von Texten und Mustern, Editor auf Englisch (Qt offscreen)."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def test_catalog_complete():
    """Jeder Text der Oberfläche hat eine Übersetzung (sonst: python tools/i18n.py, dann übersetzen)."""
    import i18n as tool
    texts, pats = tool.extract()
    cat = tool.load()
    missing = [k for k in texts if not cat["text"].get(k)] + [k for k in pats if not cat["pattern"].get(k)]
    assert not missing, f"{len(missing)} ohne Übersetzung, z. B. {missing[:5]}"


def test_catalog_placeholders():
    cat = json.loads((ROOT / "src/nucdb/gui/i18n_en.json").read_text(encoding="utf-8"))
    import re
    for k, v in cat["pattern"].items():
        if v != "=":
            assert k.count("{}") == len(re.findall(r"\{\d*\}", v.replace("{{", "").replace("}}", ""))), k
            assert k.count("\n") == v.count("\n"), k
    for k, v in cat["text"].items():
        assert v == "=" or k.count("\n") == v.count("\n"), k


def _run(code: str, *args: str) -> str:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", NUCDB_CONFIG_DIR=os.environ.get("NUCDB_CONFIG_DIR", ""))
    r = subprocess.run([sys.executable, "-c", textwrap.dedent(code), *args], capture_output=True, text=True,
                       env=env, timeout=240)
    assert r.returncode == 0, r.stderr[-3000:]
    return r.stdout


def test_tr_texts_patterns_html():
    pytest.importorskip("PySide6")
    out = _run("""
        from nucdb.gui import i18n
        assert i18n.tr("Halbwertszeit") == "Halbwertszeit"        # Deutsch: unverändert
        i18n.install("en")
        for s in ["Halbwertszeit", "&Datei", "Filter (2 aktiv)", "<b>Zerfall:</b> B- → Ni-60",
                  "── Massen und Energien ──", "z. B. 0.1", "Ni-60", "12.5 keV"]:
            print(i18n.tr(s))
        print(i18n.comma())
    """).splitlines()
    assert out == ["Half-life", "&File", "Filter (2 active)", "<b>Decay:</b> B- → Ni-60",
                   "── Masses and energies ──", "e.g. 0.1", "Ni-60", "12.5 keV", "False"]


def test_editor_in_english(dbdir, tmp_path):
    """Menüs, Tabs und Kurzanleitung englisch, keine Umlaute; Deutsch ist der Standard."""
    pytest.importorskip("PySide6")
    out = _run("""
        import re, sys
        from PySide6.QtWidgets import QApplication, QWidget
        from PySide6.QtGui import QAction
        app = QApplication([])
        from nucdb.gui import i18n, help
        i18n.install("en")
        from nucdb import NucDB
        from nucdb.gui.main_window import MainWindow
        w = MainWindow(NucDB(sys.argv[1], overlay=sys.argv[2])); w.show(); app.processEvents()
        for i in range(w.tabs.count()):
            w.tabs.setCurrentIndex(i); app.processEvents()
        for a in w.menuBar().actions():
            if a.menu():
                a.menu().aboutToShow.emit()
        texts = [w.tabs.tabText(i) for i in range(w.tabs.count())]
        texts += [a.text() for a in w.findChildren(QAction)]
        texts += [x.toolTip() for x in w.findChildren(QWidget)]
        bad = [t for t in texts if re.search(r"[äöüÄÖÜß]", t)]
        print("MENUS", [a.text() for a in w.menuBar().actions()])
        print("BAD", bad[:10])
        print("GUIDE", "Quick guide" in help.quick_guide())
        print("CHECKED", w.act.language["en"].isChecked())
    """, str(dbdir), str(tmp_path / "overlay"))
    assert "MENUS ['&File', '&Edit', '&Look up', '&View', '&Help']" in out
    assert "BAD []" in out
    assert "GUIDE True" in out
    assert "CHECKED True" in out


def test_language_setting(qapp_settings, monkeypatch):
    from nucdb.gui import i18n
    monkeypatch.setattr(i18n, "system_language", lambda: "de")
    monkeypatch.delenv("NUCDB_LANG", raising=False)
    assert i18n.saved_language() == "de"              # ohne Wahl: Systemsprache
    i18n.save_language("en")
    assert i18n.saved_language() == "en"
    i18n.save_language("xx")
    assert i18n.saved_language() == "de"
    assert i18n.system_language() in i18n.LANGUAGES
    monkeypatch.setenv("NUCDB_LANG", "de")             # Umgebung übersteuert die gespeicherte Wahl
    i18n.save_language("en")
    assert i18n.saved_language() == "de"


@pytest.fixture()
def qapp_settings(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from nucdb.gui import i18n
    ini = str(tmp_path / "ui.ini")
    monkeypatch.setattr(i18n, "_settings", lambda: QSettings(ini, QSettings.Format.IniFormat))
    yield
