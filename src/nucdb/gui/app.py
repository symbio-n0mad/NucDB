"""Start des Editors: ``nucdb editor [--db ORDNER] [--curation ORDNER]`` bzw. ``nucdb-editor``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="nucdb-editor", description="NucDB-Editor")
    p.add_argument("db", nargs="?", help="Datenbankordner (Standard: automatisch suchen)")
    p.add_argument("--curation", help="Kurationsordner für Änderungen an der zentralen Datenbank")
    p.add_argument("--no-overlay", action="store_true")
    p.add_argument("--lang", choices=("de", "en"), help="Sprache der Oberfläche (übersteuert Einstellung und NUCDB_LANG)")
    args = p.parse_args(sys.argv[1:] if argv is None else argv)

    from PySide6.QtWidgets import QApplication

    from ..curation import Curation, default_curation_dir
    from ..db import NucDB
    from .main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    from PySide6.QtWidgets import QMessageBox

    from . import i18n, theme
    i18n.install(args.lang or i18n.saved_language())
    _quit_on_sigterm(app)
    theme.apply(theme.saved_theme())
    theme.set_plot_theme(theme.saved_plot_theme())

    from .dbchoice import startup_database
    location, warning = (args.db, "") if args.db else startup_database()
    if warning:
        QMessageBox.warning(None, "NucDB", warning)
    db = NucDB(location, overlay=not args.no_overlay)
    cur_dir = Path(args.curation) if args.curation else default_curation_dir()
    curation = Curation(cur_dir, db.location) if cur_dir and os.access(db.location, os.W_OK) else None
    if args.curation and curation is None:
        QMessageBox.warning(None, "NucDB", f"Die Datenbank {db.location} ist schreibgeschützt; der Kurationsordner "
                                           f"{args.curation} wird nicht benutzt (keine Änderungen an der zentralen "
                                           "Datenbank möglich).")
    w = MainWindow(db, curation)
    raw = _without_lang(sys.argv[1:] if argv is None else argv)      # nach dem Sprachwechsel gilt die neue Wahl
    w.restart_command = _restart_command(args, raw)
    from .error_report import ErrorReporter
    reporter = ErrorReporter(lambda: (i18n.tr("Unerwarteter Programmfehler"), i18n.tr(
        "Im Programm ist ein unerwarteter Fehler aufgetreten. Die letzte Aktion wurde vielleicht nicht vollständig "
        "ausgeführt.")), app)
    reporter.install()
    w.show()
    return app.exec()


def _restart_command(args, raw: list[str]) -> list[str]:
    """Befehl für den Neustart. Im Programmpaket gehen Argumente an die Kommandozeile, also dort
    die Form „NucDB [--db X] [--no-overlay] editor [--curation K]“."""
    if not getattr(sys, "frozen", False):
        return [sys.executable, "-m", "nucdb.gui.app", *raw]
    if not raw:
        return [sys.executable]
    return ([sys.executable] + (["--db", str(args.db)] if args.db else []) + (["--no-overlay"] if args.no_overlay else [])
            + ["editor"] + (["--curation", str(args.curation)] if args.curation else []))


def _without_lang(argv: list[str]) -> list[str]:
    out, skip = [], False
    for a in argv:
        if skip:
            skip = False
        elif a == "--lang":
            skip = True
        elif not a.startswith("--lang="):
            out.append(a)
    return out


def _quit_on_sigterm(app) -> None:
    """SIGTERM (z. B. „Stoppen“ in NucOffice) beendet sauber statt hart (TOOL-SPEC 2.3); Änderungen sind schon gespeichert."""
    import signal

    from PySide6.QtCore import QTimer
    try:
        signal.signal(signal.SIGTERM, lambda *_a: app.closeAllWindows() or app.quit())
    except (ValueError, OSError, AttributeError):  # nicht im Hauptthread bzw. kein SIGTERM
        return
    timer = QTimer(app)                         # Python bekommt Signale nur, wenn es gelegentlich läuft
    timer.timeout.connect(lambda: None)
    timer.start(500)
    app._nucdb_sigterm_timer = timer


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
