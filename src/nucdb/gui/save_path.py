"""Zieldatei erfragen, ohne dabei etwas ungefragt zu überschreiben.

Der Qt-Dialog fragt nur nach dem eingetippten Namen. Ergänzt das Programm danach die Endung, prüft
``ask_save_path`` selbst, was wirklich geschrieben wird.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox


def complete(path: str, chosen: str, known: tuple[str, ...]) -> Path:
    """Hängt die Endung des gewählten Filters an, wenn der Name keine bekannte hat; „Probe 1.2“ bleibt ganz."""
    if Path(path).suffix.lower() in known:
        return Path(path)
    match = re.search(r"\*(\.\w+)", chosen)
    return Path(path + (match[1] if match and match[1] in known else known[0]))


def confirm_overwrite(parent, path: Path) -> bool:
    answer = QMessageBox.question(
        parent, "Datei ersetzen?", f"„{path.name}“ gibt es schon. Ersetzen?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
    return answer == QMessageBox.StandardButton.Yes


def ask_save_path(
    parent, title: str, start: str, filters: str, known: tuple[str, ...],
) -> Path | None:
    """Zieldatei mit Endung, None bei Abbruch. ``known``: erlaubte Endungen."""
    while True:
        name, chosen = QFileDialog.getSaveFileName(
            parent, title, start, filters, options=QFileDialog.Option.DontConfirmOverwrite)
        if not name:
            return None
        path = complete(name, chosen, known)
        if not path.exists() or confirm_overwrite(parent, path):
            return path
        start = str(path)
