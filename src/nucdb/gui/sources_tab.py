"""Tab „Quellen“: was jede Quelle liefert, Häkchen zum Ein- und Ausschalten und was dann passiert."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget

from .. import local_sources, selection
from . import theme
from ..db import NucDB
from ..models import Source
from .table import ROW_ROLE, Column, make_table, selected_row

INTRO = ("Abgeschaltete Quellen gelten für <b>alle Programme</b>, die NucDB nutzen. Die Datenbank selbst bleibt "
         "unverändert, und eigene Einträge bleiben sichtbar.")


@dataclass(frozen=True)
class SourceRow:
    source: Source
    enabled: bool
    effects: tuple[selection.Effect, ...]

    @property
    def user(self) -> bool:                     # färbt eigene Quellen wie in den anderen Tabellen
        return self.source.user

    @property
    def switchable(self) -> bool:
        return not self.source.user and self.source.key not in selection.ALWAYS_ON

    @property
    def provides(self) -> str:
        if self.source.user:
            return "eigene Einträge, immer an"
        if not self.switchable:
            return "Grundlagen, immer an"
        return ", ".join(e.label for e in self.effects) or "derzeit nichts"


class SourcesTab(QWidget):
    toggle_requested = Signal(str, bool)
    enable_all_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._index: tuple[tuple, selection.SourceIndex] | None = None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        intro = QLabel(INTRO)
        intro.setWordWrap(True)
        top.addWidget(intro, 1)
        self.btn_all = QPushButton("Alle einschalten")
        self.btn_all.clicked.connect(lambda: self.enable_all_requested.emit())
        top.addWidget(self.btn_all)
        lay.addLayout(top)
        # Umschalten erst nach dem Klick: Das Neuladen ersetzt die Zeilen der Tabelle
        cols = [Column("Quelle", lambda r: r.source.key, checked=lambda r: r.enabled if r.switchable else None,
                       toggled=lambda r, on: QTimer.singleShot(
                           0, self, lambda: self.toggle_requested.emit(r.source.key, on))),
                Column("Liefert", lambda r: r.provides, tooltip=lambda r: r.provides),
                Column("Titel", lambda r: r.source.get("title") or "", tooltip=lambda r: r.source.get("title")),
                Column("weitergebbar", lambda r: "ja" if r.source.redistributable else "nein"),
                Column("Zitierweise", lambda r: r.source.citation)]
        self.view, self.model, self.proxy = make_table(cols, self)
        self.view.selectionModel().selectionChanged.connect(lambda *_a: self._show_details())
        self.details = QTextBrowser()
        self.details.setOpenExternalLinks(True)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.view)
        split.addWidget(self.details)
        split.setSizes([330, 330])
        lay.addWidget(split, 1)

    def index(self, location: Path) -> selection.SourceIndex:
        """Beiträge der Quellen; nur neu gelesen, wenn sich die Datenbank geändert hat."""
        m = location / "manifest.json"
        sig = (str(location), m.stat().st_mtime_ns)
        if self._index is None or self._index[0] != sig:
            QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._index = (sig, selection.SourceIndex(location))
            finally:
                QGuiApplication.restoreOverrideCursor()
        return self._index[1]

    def refresh(self, db: NucDB) -> None:
        index, off = self.index(db.location), db.disabled_sources
        rows = [SourceRow(s, k not in off, () if s.user else tuple(index.effects(k, off)))
                for k, s in db.sources().items()]
        rows.sort(key=lambda r: (not r.switchable, r.source.user, r.source.key))
        self._feeding = index.feeding_sources
        current = selected_row(self.view)
        self.model.set_rows(rows)
        for i, width in enumerate((170, 380, 330, 110)):
            if not self.view.property("sized"):
                self.view.setColumnWidth(i, width)
        self.view.setProperty("sized", True)
        self.btn_all.setEnabled(bool(off))
        self.select(current.source.key if current is not None else rows[0].source.key if rows else "")
        self._show_details()

    def select(self, key: str) -> None:
        for r in range(self.proxy.rowCount()):
            if self.proxy.index(r, 0).data(ROW_ROLE).source.key == key:
                self.view.selectRow(r)
                return

    def _show_details(self) -> None:
        row: SourceRow | None = selected_row(self.view)
        self.details.setHtml("" if row is None else self._details(row))

    def _details(self, row: SourceRow) -> str:
        s = row.source
        out = [f"<h3>{escape(s.key)}</h3><p>{escape(str(s.get('title') or ''))}</p>"]
        if row.switchable:
            out.append("<p><b>" + ("Wenn abgeschaltet:" if row.enabled else
                                   f"<span style='color:{theme.color('off')}'>Abgeschaltet.</span> Dadurch:") + "</b></p>")
            out.append("<ul>" + "".join(f"<li>{escape(e.text)}</li>" for e in row.effects) + "</ul>" if row.effects
                       else "<p>Keine Änderung, die Quelle liefert derzeit nichts.</p>")
            if selection.breaks_chains(row.effects):
                out.append("<p>Zerfallsketten können an Nukliden ohne Zerfallsdaten abbrechen.</p>")
            if s.key in self._feeding:
                out.append("<p>Die Aufteilung auf Isomere bleibt aktiv (Cs-137 → Ba-137m), auch wenn die Quelle aus "
                           "ist; sonst wären die Zerfallsketten falsch.</p>")
        elif not s.user:
            out.append("<p>Konstanten, Elementdaten und Sonderlinien sind Grundlagen und immer an.</p>")
        out.append(f"<p><b>Zitierweise:</b> {escape(s.citation)}</p>")
        stand = [f"abgerufen {s.get('retrieved_at')}"] * bool(s.get("retrieved_at")) \
            + [f"bei der Herausgeberin {s.get('source_date')}"] * bool(s.get("source_date"))
        if stand:
            out.append(f"<p><b>Stand:</b> {escape(', '.join(stand))}</p>")
        if s.key in local_sources.SOURCES:
            out.append("<p>Nicht weitergebbar: für den eigenen Gebrauch selbst laden, vergleichen oder entfernen unter "
                       "<i>Datei → Quellen selbst laden …</i></p>")
        if s.get("license"):
            out.append(f"<p><b>Lizenz:</b> {escape(str(s.get('license')))}</p>")
        url = str(s.get("url") or (f"https://doi.org/{s.get('doi')}" if s.get("doi") else ""))
        if url.startswith(("https://", "http://")):
            out.append(f"<p><a href='{escape(url, quote=True)}'>{escape(url)}</a></p>")
        return "".join(out)


def warning_text(key: str, effects: list[selection.Effect]) -> str:
    """Rückfrage vor dem Abschalten einer Quelle, ohne die Halbwertszeiten oder Zerfallsarten fehlen."""
    return (f"{key} wirklich abschalten?\n\n" + "\n".join(f"• {e.text}" for e in effects)
            + "\n\nZerfallsketten können dann abbrechen. Das gilt für alle Programme, die NucDB nutzen. "
              "Die Quelle lässt sich jederzeit wieder einschalten.")
