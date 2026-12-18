"""Nachschlagen im Editor: geteilter Knopf, Menüeinträge und Dialog „Ziele verwalten“.

Der Editor ruft selbst nichts ab, er übergibt die Adresse nur dem Browser.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QMenu, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from ..db import NucDB
from . import theme
from ..lookup import BUILTIN, LookupStore, Target, builtin, check_template, is_builtin, new_key, url_for

EXAMPLE = "Co-60"
#: In der Werkzeugleiste zeichnet Qt den Knopf sonst ohne Rand, er sähe aus wie eine Beschriftung
BUTTON_STYLE = (
    "QToolButton#lookupButton { border: 1px solid palette(mid); border-radius: 4px; padding: 3px 24px 3px 10px; "
    "margin: 1px 4px; background: palette(button); }"
    "QToolButton#lookupButton:hover { border-color: palette(highlight); }"
    "QToolButton#lookupButton::menu-button { border-left: 1px solid palette(mid); width: 18px; }")


def _menu_text(label: str) -> str:
    """``&`` in Namen des Benutzers ist kein Tastenkürzel."""
    return label.replace("&", "&&")


class Lookup(QObject):
    """Verbindet die Ziele mit Knopf und Menüs. ``nuclide()`` liefert das gerade gewählte Nuklid."""

    message = Signal(str, int)

    def __init__(self, db: NucDB, nuclide: Callable[[], str | None], parent: QWidget, store: LookupStore | None = None):
        super().__init__(parent)
        self.db = db
        self.nuclide = nuclide
        self.store = store if store is not None else LookupStore()
        self.default = QAction("Nachschlagen", self)
        self.default.setShortcut(QKeySequence("Ctrl+L"))
        self.default.triggered.connect(lambda _c=False: self.open_default())
        self.manage = QAction("Ziele verwalten …", self)
        self.manage.setStatusTip("Adressen ändern, eigene Ziele ergänzen, Ziele ausblenden und sortieren")
        self.manage.triggered.connect(lambda _c=False: self.manage_targets())

    def button(self) -> QToolButton:
        """Geteilter Knopf: Klick öffnet das zuletzt benutzte Ziel, der Pfeil das Menü."""
        b = QToolButton()
        b.setObjectName("lookupButton")
        b.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        b.setDefaultAction(self.default)
        b.setStyleSheet(BUTTON_STYLE)
        menu = QMenu(b)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(lambda: self.fill(menu))
        b.setMenu(menu)
        return b

    def fill(self, menu: QMenu) -> None:
        """Menü des Knopfs neu füllen."""
        menu.clear()
        self.add_to(menu, self.nuclide())

    def add_to(self, menu: QMenu, name: str | None) -> list[QAction]:
        """Alle Ziele zu ``name`` an ein Menü hängen, dazu „Ziele verwalten …“."""
        acts = []
        for t in self.store.available(self.db, name):
            a = QAction(_menu_text(t.label), menu)
            a.setEnabled(name is not None)
            a.setToolTip(t.tip or t.template)
            a.setStatusTip(t.tip or t.template)
            a.triggered.connect(lambda _c=False, t=t: self.open(t, name))
            menu.addAction(a)
            acts.append(a)
        menu.addSeparator()
        menu.addAction(self.manage)
        return acts

    def submenu(self, menu: QMenu, name: str | None) -> QMenu:
        sub = menu.addMenu(f"{name} nachschlagen" if name else "Nachschlagen")
        sub.setToolTipsVisible(True)
        sub.setEnabled(name is not None)
        self.add_to(sub, name)
        return sub

    def update(self) -> None:
        name = self.nuclide()
        t = self.store.default(self.db, name)
        self.default.setText(f"Nachschlagen: {_menu_text(t.label)}" if t else "Nachschlagen")
        self.default.setEnabled(name is not None and t is not None)
        self.default.setToolTip((f"{name} im Browser nachschlagen (Strg+L)" if name else "Erst ein Nuklid wählen")
                                + ". Der Pfeil zeigt weitere Ziele.")

    def open_default(self) -> None:
        name = self.nuclide()
        t = self.store.default(self.db, name)
        if name and t:
            self.open(t, name)

    def open(self, target: Target, name: str | None) -> None:
        """Adresse im Browser öffnen und das Ziel für den Knopf merken."""
        if name is None:
            return
        try:
            url = url_for(target.template, name)
        except ValueError as e:
            QMessageBox.warning(self.parent(), "NucDB", f"{target.label}: {e}")
            return
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.warning(self.parent(), "NucDB", f"Der Browser ließ sich nicht öffnen. Adresse:\n{url}")
            return
        self.message.emit(f"{name}: {target.label} im Browser geöffnet", 8000)
        if self.store.last != target.key:
            self.store.last = target.key
            try:
                self.store.save()
            except OSError:                     # nur das Merken geht verloren, das Öffnen hat geklappt
                pass
            self.update()

    def manage_targets(self) -> None:
        if TargetsDialog(self.store, self.nuclide() or EXAMPLE, self.parent()).exec():
            self.update()


class TargetsDialog(QDialog):
    """Ziele ein- und ausblenden, sortieren, ändern und ergänzen. Gespeichert wird erst mit „Speichern“."""

    def __init__(self, store: LookupStore, example: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.store, self.example = store, example
        self.setWindowTitle("Ziele zum Nachschlagen")
        self.resize(980, 440)
        lay = QVBoxLayout(self)
        intro = QLabel("Häkchen: im Menü zeigen. Name und Adresse lassen sich mit Doppelklick ändern. Platzhalter: "
                       "{A} Massenzahl, {Z} Ordnungszahl, {N} Neutronenzahl, {symbol} Element (Co), {name} Nuklid (Tc-99m).")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        mid = QHBoxLayout()
        lay.addLayout(mid, 1)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Name", "Adresse"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 260)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        mid.addWidget(self.table, 1)
        side = QVBoxLayout()
        mid.addLayout(side)
        self.btn_new = self._button(side, "Neues Ziel", self.add_target)
        self.btn_remove = self._button(side, "Löschen", self.remove_or_reset)
        self.btn_up = self._button(side, "Nach oben", lambda: self.move(-1))
        self.btn_down = self._button(side, "Nach unten", lambda: self.move(1))
        side.addStretch()
        self.btn_reset = self._button(side, "Standard wiederherstellen", self.restore_defaults)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.info)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        box.button(QDialogButtonBox.StandardButton.Save).setText("Speichern")
        box.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self._fill(store.targets, store.hidden)
        self.table.currentCellChanged.connect(lambda *_a: self._update())
        self.table.itemChanged.connect(lambda _i: self._update())
        self.table.selectRow(0)
        self._update()

    @staticmethod
    def _button(lay: QVBoxLayout, text: str, slot: Callable[[], None]) -> QPushButton:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda: slot())
        lay.addWidget(b)
        return b

    # --- Zeilen -----------------------------------------------------------------------------
    def _fill(self, targets: list[Target], hidden: set[str]) -> None:
        self.table.setRowCount(0)
        for t in targets:
            self._insert(self.table.rowCount(), t, t.key not in hidden)

    def _insert(self, row: int, t: Target, shown: bool) -> None:
        self.table.insertRow(row)
        name = QTableWidgetItem(t.label)
        name.setData(Qt.ItemDataRole.UserRole, t)
        name.setFlags(name.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        name.setCheckState(Qt.CheckState.Checked if shown else Qt.CheckState.Unchecked)
        self.table.setItem(row, 0, name)
        self.table.setItem(row, 1, QTableWidgetItem(t.template))

    def row(self, i: int) -> tuple[Target, bool]:
        """Ziel einer Zeile mit dem eingetippten Namen und der eingetippten Adresse; dazu, ob es sichtbar ist."""
        name, url = self.table.item(i, 0), self.table.item(i, 1)
        t: Target = name.data(Qt.ItemDataRole.UserRole)
        return (replace(t, label=name.text().strip(), template=url.text().strip()),
                name.checkState() == Qt.CheckState.Checked)

    def _problem(self, i: int) -> str | None:
        t, _shown = self.row(i)
        if not t.label:
            return "Der Name fehlt"
        try:
            check_template(t.template)
        except ValueError as e:
            return str(e)
        return None

    # --- Knöpfe -----------------------------------------------------------------------------
    def add_target(self) -> None:
        keys = {self.row(i)[0].key for i in range(self.table.rowCount())}
        row = self.table.rowCount()
        self._insert(row, Target(new_key(keys | {t.key for t in BUILTIN}), "Neues Ziel", "https://"), True)
        self.table.selectRow(row)
        self.table.editItem(self.table.item(row, 0))

    def remove_or_reset(self) -> None:
        i = self.table.currentRow()
        if i < 0:
            return
        t, shown = self.row(i)
        self.table.removeRow(i)
        if is_builtin(t.key):                   # mitgelieferte Ziele: nur auf den Auslieferungsstand zurück
            self._insert(i, builtin(t.key), shown)
        self.table.selectRow(min(i, self.table.rowCount() - 1))
        self._update()

    def move(self, step: int) -> None:
        i = self.table.currentRow()
        j = i + step
        if i < 0 or not 0 <= j < self.table.rowCount():
            return
        t, shown = self.row(i)
        self.table.removeRow(i)
        self._insert(j, t, shown)
        self.table.selectRow(j)
        self._update()

    def restore_defaults(self) -> None:
        """Mitgelieferte Ziele wie ausgeliefert; eigene bleiben am Ende stehen."""
        own = [self.row(i) for i in range(self.table.rowCount()) if not is_builtin(self.row(i)[0].key)]
        self._fill(list(BUILTIN) + [t for t, _s in own], {t.key for t, shown in own if not shown})
        self.table.selectRow(0)
        self._update()

    def _update(self) -> None:
        i = self.table.currentRow()
        if i < 0 or self.table.item(i, 0) is None or self.table.item(i, 1) is None:
            return
        t, _shown = self.row(i)
        self.btn_remove.setText("Zurücksetzen" if is_builtin(t.key) else "Löschen")
        self.btn_remove.setEnabled(not is_builtin(t.key) or t != builtin(t.key))
        self.btn_up.setEnabled(i > 0)
        self.btn_down.setEnabled(i < self.table.rowCount() - 1)
        problem = self._problem(i)
        self.info.setStyleSheet(f"color: {theme.color('error')}" if problem else "")
        self.info.setText(problem or f"Beispiel {self.example}: {url_for(t.template, self.example)}")

    def accept(self) -> None:
        for i in range(self.table.rowCount()):
            if problem := self._problem(i):
                self.table.selectRow(i)
                self._update()
                QMessageBox.warning(self, "NucDB", f"{self.row(i)[0].label or f'Zeile {i + 1}'}: {problem}")
                return
        rows = [self.row(i) for i in range(self.table.rowCount())]
        before = self.store.targets, self.store.hidden
        self.store.targets = [t for t, _s in rows]
        self.store.hidden = {t.key for t, shown in rows if not shown}
        try:
            self.store.save()
        except OSError as e:
            self.store.targets, self.store.hidden = before
            QMessageBox.warning(self, "NucDB", f"Die Ziele ließen sich nicht speichern:\n{e}")
            return
        super().accept()
