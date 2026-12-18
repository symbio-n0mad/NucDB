"""Eigene Data-Sheets (PDF) im Menü „Nachschlagen“ und Dialog zum Einlesen (KONZEPT 15, Schritt 6).

Text der ersten Seiten liest QtPdf aus PySide6, keine weitere Abhängigkeit. Geöffnet wird im PDF-Programm des Systems.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QListWidget, QMenu, QMessageBox, QProgressBar, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import names
from . import theme
from ..datasheets import MAX_A, DatasheetStore, Sheet, format_ranges
from ..lookup import builtin, url_for

HOW_TEXT = {"name": "Dateiname", "title": "Titel", "manual": "von Hand", "": "unklar"}
PAGES = 2


def read_pdf_text(path: Path, pages: int = PAGES) -> str:
    """Text der ersten Seiten über QtPdf; ``ValueError``, wenn die Datei nicht lesbar ist."""
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument()
    err = doc.load(str(path))
    if err != QPdfDocument.Error.None_:
        raise ValueError(str(err).rpartition(".")[2])
    try:
        return "\n".join(doc.getAllText(i).text() for i in range(min(pages, doc.pageCount())))
    finally:
        doc.close()


def mass_of(nuclide: str | None) -> int | None:
    try:
        return names.parse(nuclide).a if nuclide else None
    except names.NuclideNameError:
        return None


def open_file(path: str) -> bool:
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class Datasheets(QObject):
    """Abschnitt im Menü „Nachschlagen“. ``message``: Statuszeile."""
    message = Signal(str, int)

    def __init__(self, parent: QWidget, store: DatasheetStore | None = None,
                 opener: Callable[[str], bool] = open_file):
        super().__init__(parent)
        self.store = store if store is not None else DatasheetStore()
        self.opener = opener
        self.manage = QAction("Eigene PDFs verwalten …", self)
        self.manage.setStatusTip("Ordner mit Data Sheets festlegen und einlesen, Unklares zuordnen")
        self.manage.triggered.connect(lambda _c=False: self.manage_dialog())

    def add_to(self, menu: QMenu, nuclide: str | None) -> list[QAction]:
        """Einträge für die Massenzahl des Nuklids; ohne Ordner nur „PDF-Ordner festlegen …“."""
        acts: list[QAction] = []

        def add(text: str, slot, tip: str = "", enabled: bool = True) -> None:
            a = QAction(text, menu)
            a.setToolTip(tip or text)
            a.setStatusTip(tip or text)
            a.setEnabled(enabled)
            a.triggered.connect(lambda _c=False: slot())
            menu.addAction(a)
            acts.append(a)
        if not self.store.configured:
            add("PDF-Ordner festlegen …", self.manage_dialog,
                "Ordner mit eigenen Data Sheets (PDF) einlesen; sie werden nach Massenzahl A zugeordnet")
            return acts
        a = mass_of(nuclide)
        if a is None:
            add("Eigenes PDF (erst ein Nuklid wählen)", lambda: None, enabled=False)
        else:
            sheets = self.store.for_mass(a)
            for s in sheets:
                extra = f" ({s.year})" if s.year and len(sheets) > 1 else ""
                add(f"Eigenes PDF für A = {a}{extra}", lambda s=s: self.open(s),
                    s.path + ("" if s.exists() else " – Datei fehlt"))
            if not sheets:
                add(f"Eigenes PDF für A = {a}: Datei zuordnen …", lambda: self.assign_file(a),
                    "Für diese Massenzahl ist kein PDF eingelesen")
                ensdf = builtin("ensdf_pdf")
                if ensdf is not None:
                    add(f"Freies ENSDF-Datenblatt für {nuclide} (PDF)", lambda: self._open_url(url_for(ensdf.template, nuclide)),
                        ensdf.tip)
        menu.addAction(self.manage)
        acts.append(self.manage)
        return acts

    def open(self, sheet: Sheet) -> None:
        if not sheet.exists():
            QMessageBox.warning(self.parent(), "NucDB",
                                f"Die Datei ist nicht mehr da (verschoben oder gelöscht):\n{sheet.path}\n\n"
                                "Unter „Eigene PDFs verwalten …“ neu einlesen oder neu zuordnen.")
            return
        if not self.opener(sheet.path):
            QMessageBox.warning(self.parent(), "NucDB", f"Das PDF-Programm ließ sich nicht öffnen:\n{sheet.path}")
            return
        self.message.emit(f"A = {sheet.a}: {sheet.name} geöffnet", 6000)

    def _open_url(self, url: str) -> None:
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.warning(self.parent(), "NucDB", f"Der Browser ließ sich nicht öffnen. Adresse:\n{url}")

    def assign_file(self, a: int, path: str | None = None) -> Sheet | None:
        if path is None:
            start = self.store.folders[0] if self.store.folders else str(Path.home())
            path, _f = QFileDialog.getOpenFileName(self.parent(), f"PDF für A = {a}", start, "PDF (*.pdf)")
        if not path:
            return None
        sheet = self.store.assign(path, a)
        self._save()
        self.open(sheet)
        return sheet

    def _save(self) -> None:
        try:
            self.store.save()
        except OSError as e:
            QMessageBox.warning(self.parent(), "NucDB", f"Die Zuordnung ließ sich nicht speichern:\n{e}")

    def manage_dialog(self) -> None:
        DatasheetDialog(self.store, self.parent()).exec()


class DatasheetDialog(QDialog):
    """Ordner, Einlesen im Hintergrund mit Abbruch, Treffer, Unklares, Lücken, verschwundene Dateien."""

    def __init__(self, store: DatasheetStore, parent: QWidget | None = None,
                 read_text: Callable[[Path], str] = read_pdf_text):
        super().__init__(parent)
        self.store, self.read_text = store, read_text
        self._iter = None
        self._stop = False
        self.setWindowTitle("Eigene Data Sheets (PDF)")
        self.resize(980, 600)
        lay = QVBoxLayout(self)
        intro = QLabel("Ordner mit Nuclear Data Sheets oder anderen PDFs je Massenkette. Erkannt wird A aus dem Dateinamen "
                       "(<code>A60</code>, <code>A=60</code>, <code>mass-60</code>), sonst aus dem Titel der ersten Seite "
                       "(„Nuclear Data Sheets for A = 60“). Unklares bleibt offen: Doppelklick in die Spalte A ordnet zu. "
                       "Die Dateien bleiben, wo sie sind.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        lay.addLayout(row)
        self.folder_list = QListWidget()
        self.folder_list.setMaximumHeight(70)
        row.addWidget(self.folder_list, 1)
        side = QVBoxLayout()
        row.addLayout(side)
        self.btn_add = self._button(side, "Ordner hinzufügen …", self.add_folder)
        self.btn_remove = self._button(side, "Ordner entfernen", self.remove_folder)
        row2 = QHBoxLayout()
        lay.addLayout(row2)
        self.btn_scan = self._button(row2, "Einlesen", self.start_scan)
        self.btn_cancel = self._button(row2, "Abbrechen", self.cancel_scan)
        self.progress = QProgressBar()
        row2.addWidget(self.progress, 1)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Datei", "A", "erkannt über", "Ausgabe", "Hinweis"])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for c, w in ((1, 50), (2, 100), (3, 70)):
            self.table.setColumnWidth(c, w)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self._double_click)
        lay.addWidget(self.table, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.summary)
        row3 = QHBoxLayout()
        lay.addLayout(row3)
        self.btn_forget = self._button(row3, "Fehlende Dateien vergessen", self.forget_missing)
        row3.addStretch()
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.button(QDialogButtonBox.StandardButton.Close).setText("Schließen")
        box.rejected.connect(self.reject)
        row3.addWidget(box)
        self.timer = QTimer(self)
        self.timer.setInterval(0)
        self.timer.timeout.connect(self._step)
        self.refresh()

    @staticmethod
    def _button(lay, text: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda: slot())
        lay.addWidget(b)
        return b

    # --- Anzeige ----------------------------------------------------------------------------
    def rows(self) -> list[Sheet]:
        """Unklar zuerst, dann fehlende Dateien, dann nach A."""
        return sorted(self.store.sheets.values(), key=lambda s: (s.clear, s.exists(), s.a or 0, -(s.year or 0), s.path))

    def _short(self, path: str) -> str:
        """Pfad relativ zum Ordner, sonst vollständig."""
        for f in self.store.folders:
            try:
                return str(Path(path).relative_to(f))
            except ValueError:
                continue
        return path

    def refresh(self) -> None:
        self.folder_list.clear()
        self.folder_list.addItems(self.store.folders)
        self.table.setRowCount(0)
        for s in self.rows():
            i = self.table.rowCount()
            self.table.insertRow(i)
            hint = s.problem if not s.clear else ("" if s.exists() else "Datei fehlt (verschoben oder gelöscht)")
            for c, text in enumerate((self._short(s.path), "" if s.a is None else str(s.a), HOW_TEXT.get(s.how, s.how),
                                      "" if s.year is None else str(s.year), hint)):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, s.path)
                item.setToolTip(s.path if c == 0 else text)
                if c == 4 and hint:
                    item.setForeground(QColor(theme.color("error")) if not s.exists() else item.foreground())
                self.table.setItem(i, c, item)
        found = [s for s in self.store.sheets.values() if s.clear]
        gaps = self.store.gaps()
        missing = self.store.missing()
        parts = [f"{len(found)} PDFs für {len({s.a for s in found})} Massenzahlen",
                 f"{len(self.store.unclear())} unklar"]
        if missing:
            parts.append(f"{len(missing)} nicht mehr vorhanden")
        text = ", ".join(parts) + "."
        if found and gaps:
            text += f" Ohne PDF (bis A = {max(s.a for s in found)}): A = {format_ranges(gaps)}."
        self.summary.setText(text)
        busy = self._iter is not None
        self.btn_scan.setEnabled(not busy and bool(self.store.folders))
        self.btn_cancel.setEnabled(busy)
        self.btn_add.setEnabled(not busy)
        self.btn_remove.setEnabled(not busy and self.folder_list.count() > 0)
        self.btn_forget.setEnabled(not busy and bool(missing))

    # --- Ordner -----------------------------------------------------------------------------
    def add_folder(self, folder: str | None = None) -> None:
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, "Ordner mit Data Sheets", str(Path.home()))
        if not folder:
            return
        self.store.add_folder(folder)
        self._save()
        self.start_scan()

    def remove_folder(self) -> None:
        item = self.folder_list.currentItem() or self.folder_list.item(0)
        if item is None:
            return
        self.store.remove_folder(item.text())
        self._save()
        self.refresh()

    def forget_missing(self) -> None:
        self.store.forget([s.path for s in self.store.missing()])
        self._save()
        self.refresh()

    # --- Einlesen ---------------------------------------------------------------------------
    def start_scan(self) -> None:
        if self._iter is not None:
            return
        todo, same = self.store.pending()
        self._stop = False
        self._done = 0
        self.progress.setRange(0, max(1, len(todo)))
        self.progress.setValue(0)
        self.progress.setFormat(f"%v von {len(todo)} neu oder geändert, {same} unverändert")
        self._iter = self.store.scan(self.read_text, lambda: self._stop)
        self.refresh()
        self.timer.start()

    def _step(self) -> None:
        try:
            i, _n, _s = next(self._iter)
            self.progress.setValue(i)
            self._done = i
        except StopIteration:
            self._finish()

    def cancel_scan(self) -> None:
        self._stop = True
        if self._iter is not None:
            self._finish(cancelled=True)

    def _finish(self, cancelled: bool = False) -> None:
        self.timer.stop()
        self._iter = None
        self._save()
        if cancelled:
            self.progress.setFormat(f"abgebrochen nach {self._done} Dateien; Einlesen setzt fort")
        else:
            self.progress.setFormat("fertig")
            self.progress.setValue(self.progress.maximum())
        self.refresh()

    def run_scan(self) -> None:
        """Ohne Ereignisschleife bis zum Ende einlesen (Tests)."""
        self.start_scan()
        while self._iter is not None:
            self._step()

    # --- Von Hand ---------------------------------------------------------------------------
    def _double_click(self, row: int, _col: int) -> None:
        path = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        s = self.store.sheets.get(path)
        if s is None:
            return
        a, ok = QInputDialog.getInt(self, "Massenzahl zuordnen", f"{s.name}\n\nMassenzahl A (0 = unklar):",
                                    s.a or 0, 0, MAX_A)
        if ok:
            self.assign(path, a or None)

    def assign(self, path: str, a: int | None) -> None:
        self.store.assign(path, a)
        self._save()
        self.refresh()

    def _save(self) -> None:
        try:
            self.store.save()
        except OSError as e:
            QMessageBox.warning(self, "NucDB", f"Die Zuordnung ließ sich nicht speichern:\n{e}")

    def reject(self) -> None:
        if self._iter is not None:
            self.cancel_scan()
        super().reject()
