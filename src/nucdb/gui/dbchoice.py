"""Welche Datenbank der Editor öffnet: automatisch, mitgeliefert, NucOffice oder eigener Ordner.

Die Wahl wird gemerkt (QSettings) und gilt ab dem nächsten Start; ein Ordner auf der Kommandozeile
hat Vorrang. "Automatisch" ist die Reihenfolge der Spezifikation (lokale Datenbank mit selbst geladenen Quellen, NucOffice, sonst mitgeliefert) –
ohne NucOffice läuft also alles mit der mitgelieferten Datenbank, auch im Programmpaket.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QRadioButton, QVBoxLayout)

from ..locate import find_database, is_database, nucoffice_database, packaged_database, user_local_database
from . import theme

KEY_MODE, KEY_PATH = "database/mode", "database/path"
MODES = ("auto", "bundled", "nucoffice", "folder")


def _settings() -> QSettings:
    return QSettings("NucOffice", "NucDB")


def saved_choice() -> tuple[str, str]:
    s = _settings()
    mode = str(s.value(KEY_MODE, "auto"))
    return (mode if mode in MODES else "auto"), str(s.value(KEY_PATH, "") or "")


def save_choice(mode: str, path: str = "") -> None:
    s = _settings()
    s.setValue(KEY_MODE, mode)
    s.setValue(KEY_PATH, path)


def resolve(mode: str, path: str = "") -> Path | None:
    """Ordner zur Wahl oder None, wenn er (nicht mehr) da ist."""
    if mode == "bundled":
        return packaged_database()
    if mode == "nucoffice":
        return nucoffice_database()
    if mode == "folder":
        return Path(path) if path and is_database(Path(path)) else None
    try:
        return find_database()
    except FileNotFoundError:
        return None


def startup_database() -> tuple[Path | None, str]:
    """Ordner für den Start und ggf. eine Warnung (gemerkte Wahl nicht verfügbar -> automatisch)."""
    mode, path = saved_choice()
    p = resolve(mode, path)
    if p is not None or mode == "auto":
        return p, ""
    return resolve("auto"), "Die gewählte Datenbank ist nicht verfügbar; es wird automatisch gesucht."


def describe(location: Path) -> str:
    loc = Path(location).resolve()
    if packaged_database() and loc == packaged_database().resolve():
        return "mitgeliefert"
    if nucoffice_database() and loc == nucoffice_database().resolve():
        return "NucOffice"
    if loc == user_local_database().resolve():
        return "lokal, mit selbst geladenen Quellen"
    return str(loc)


class DatabaseDialog(QDialog):
    def __init__(self, current: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Datenbank wählen")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Geöffnet: {current}"))
        mode, path = saved_choice()
        self.group = QButtonGroup(self)
        bundled, nucoffice = packaged_database(), nucoffice_database()
        opts = [("auto", "Automatisch (lokale Datenbank mit selbst geladenen Quellen, sonst NucOffice, sonst mitgeliefert)",
                 True),
                ("bundled", f"Mitgelieferte Datenbank{'' if bundled else ' (nicht vorhanden)'}", bundled is not None),
                ("nucoffice", f"NucOffice-Datenordner: {nucoffice}" if nucoffice else
                 "NucOffice-Datenordner (NucOffice nicht installiert)", nucoffice is not None),
                ("folder", "Eigener Ordner:", True)]
        self.buttons = {}
        for key, text, ok in opts:
            b = QRadioButton(text)
            b.setEnabled(ok)
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        row = QHBoxLayout()
        self.path = QLineEdit(path)
        self.path.setPlaceholderText("Ordner mit manifest.json")
        browse = QPushButton("Durchsuchen …")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path)
        row.addWidget(browse)
        lay.addLayout(row)
        (self.buttons[mode] if self.buttons[mode].isEnabled() else self.buttons["auto"]).setChecked(True)
        lay.addWidget(QLabel("Die Wahl gilt ab dem nächsten Start des Editors."))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.msg = QLabel()
        self.msg.setStyleSheet(f"color: {theme.color('error')}")
        lay.addWidget(self.msg)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Datenbankordner wählen", self.path.text())
        if d:
            self.path.setText(d)
            self.buttons["folder"].setChecked(True)

    def mode(self) -> str:
        return next(k for k, b in self.buttons.items() if b.isChecked())

    def _accept(self) -> None:
        mode, path = self.mode(), self.path.text().strip()
        if mode == "folder" and not is_database(Path(path)):
            self.msg.setText("Kein Datenbankordner (manifest.json fehlt).")
            return
        save_choice(mode, path if mode == "folder" else "")
        self.accept()
