"""Einstieg des Programmpakets (PyInstaller, TOOL-SPEC 12.4).

Ohne Argumente öffnet sich der Editor, mit Argumenten läuft die Kommandozeile (``NucDB info``, ``NucDB find 609.3``,
``NucDB editor ORDNER``). ``--selftest`` prüft ohne Fenster Start, Datenbank, Doku, Übersetzungen, Kommandozeile
und Nuklidkarten-Module; Rückgabewert 0 = alles in Ordnung.
"""
import sys


def selftest() -> int:
    import io
    import os
    from contextlib import redirect_stdout

    from nucdb import NucDB, __version__
    from nucdb.locate import nucoffice_database, packaged_database
    ok = True
    lines = [f"NucDB {__version__}"]

    def check(label, fn):
        nonlocal ok
        try:
            lines.append(f"{label}: {fn()}")
        except Exception as e:  # noqa: BLE001 - jeder Fehler ist ein Befund
            ok = False
            lines.append(f"{label}: FEHLER {type(e).__name__}: {e}")

    def database():
        db = NucDB(sources="all")
        return f"{db.location} (Daten {db.data_version}, {len(db.nuclides())} Nuklide)"
    check("Datenbank", database)
    lines.append(f"  mitgeliefert: {packaged_database()}  NucOffice: {nucoffice_database()}")

    def docs():
        from nucdb.gui.help import local_docs
        p = local_docs("index.html")
        if p is None:
            raise FileNotFoundError("index.html fehlt")
        return f"ok ({len(list(p.parent.glob('*.html')))} Seiten)"
    check("Doku", docs)

    def translations():
        from nucdb.gui import i18n
        i18n.activate("en")
        try:
            if i18n.tr("Datei") == "Datei":
                raise ValueError("Katalog nicht geladen")
            return f"ok ({len(i18n._text)} Texte, {len(i18n._patterns)} Muster)"
        finally:
            i18n.activate("de")
    check("Übersetzungen", translations)

    def cli():
        from nucdb.cli import main
        from nucdb.gui import i18n
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc = main(["--lang", "en", "show", "Co-60"])
        finally:
            i18n.activate("de")                     # die Fensterprüfung danach wieder auf Deutsch
        if rc != 0 or "Half-life" not in buf.getvalue():
            raise RuntimeError(f"Rückgabe {rc}")
        return "ok"
    check("Kommandozeile", cli)

    def start():
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from nucdb.gui import theme
        from nucdb.gui.main_window import MainWindow
        app = QApplication.instance() or QApplication(sys.argv[:1])
        theme.apply("dark")
        w = MainWindow(NucDB())
        w.show()
        app.processEvents()
        w.close()
        theme.apply("system")
        return "ok (Editor-Fenster offscreen)"
    check("Start", start)

    def chart():
        from nucdb.gui.chartviewer import missing_build_modules
        missing = missing_build_modules()
        if missing:
            return "ohne Kachel-Module (" + ", ".join(missing) + ")"
        import tempfile
        from pathlib import Path

        import pymupdf

        from nucdb.gui.chartviewer import build_tiles
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pdf = Path(tmp) / "t.pdf"
            doc = pymupdf.open()
            doc.new_page(width=200, height=100).insert_text((20, 50), "NucDB")
            doc.save(str(pdf))
            build_tiles(pdf, Path(tmp) / "tiles", progress=lambda *_: None)
        return "ok (Kacheln erzeugt)"
    check("Nuklidkarte", chart)

    text = "\n".join(lines + ["Selbsttest: " + ("bestanden" if ok else "FEHLGESCHLAGEN")])
    if sys.stdout is None:                      # Fenster-Programm unter Windows: keine Konsole
        from PySide6.QtWidgets import QApplication, QMessageBox
        QApplication.instance() or QApplication(sys.argv[:1])
        QMessageBox.information(None, "NucDB Selbsttest", text)
    else:
        print(text)
    return 0 if ok else 1


def run(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    if argv:                                     # mit Argumenten: Kommandozeile
        from nucdb.cli import main as cli_main
        return cli_main(argv)
    from nucdb.gui.app import main as gui_main
    return gui_main([])


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
