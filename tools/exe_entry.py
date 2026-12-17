"""Einstieg der Programmdatei (PyInstaller): startet den Editor.

``NucDB-Editor --selftest`` prüft ohne Fenster, ob Datenbank und Nuklidkarten-Module da sind.
"""
import sys


def selftest() -> int:
    from nucdb import NucDB
    from nucdb.gui.chartviewer import missing_build_modules
    from nucdb.locate import nucoffice_database, packaged_database
    db = NucDB(sources="all")
    missing = missing_build_modules()
    lines = [f"Datenbank: {db.location} (Daten {db.data_version}, {len(db.nuclides())} Nuklide)",
             f"mitgeliefert: {packaged_database()}", f"NucOffice: {nucoffice_database()}",
             "Nuklidkarte: " + ("ok" if not missing else "fehlt " + ", ".join(missing))]
    if not missing:                             # einmal wirklich kacheln (prüft libvips)
        import tempfile
        from pathlib import Path

        import pymupdf

        from nucdb.gui.chartviewer import build_tiles
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pdf = Path(tmp) / "t.pdf"
            doc = pymupdf.open()
            doc.new_page(width=200, height=100).insert_text((20, 50), "NucDB")
            doc.save(str(pdf))
            try:
                build_tiles(pdf, Path(tmp) / "tiles", progress=lambda *_: None)
                lines[-1] += " (Kacheln erzeugt)"
            except Exception as e:  # noqa: BLE001
                lines[-1] = f"Nuklidkarte: Fehler beim Kacheln: {e}"
                missing = ["Kacheln"]
    text = "\n".join(lines)
    if sys.stdout is None:                      # --windowed unter Windows: keine Konsole
        from PySide6.QtWidgets import QApplication, QMessageBox
        QApplication(sys.argv[:1])
        QMessageBox.information(None, "NucDB Selbsttest", text)
    else:
        print(text)
    return 1 if missing else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from nucdb.gui.app import main
    sys.exit(main())
