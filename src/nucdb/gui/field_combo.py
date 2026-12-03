"""Auswahlliste für Plot-Größen: nach Gruppen geordnet, durch Tippen durchsuchbar, Ausdrücke erlaubt.

Tippen filtert (Teilwort, auch im Schlüssel, z. B. „s_2n“ oder „Halbwert“). Enter wählt den einzigen
Treffer; passt nichts, gilt der Text als Ausdruck (Signal ``expression_entered``), z. B.
``log10(half_life_s) * n``.
"""

from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QComboBox, QCompleter

from ..plotting.data import GROUPS, Field

HEADER = "__group__"
EXPR_GROUP = "Ausdrücke"


class FieldCombo(QComboBox):
    expression_entered = Signal(str)

    def __init__(self, none_label: str | None = None, parent=None):
        super().__init__(parent)
        self.none_label = none_label
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(30)
        self.lineEdit().setPlaceholderText("Suchen oder Ausdruck …")
        self._rows: dict[str, int] = {}             # Text (Titel oder Schlüssel) → Zeile
        self._titles = QStringListModel(self)
        comp = QCompleter(self._titles, self)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        comp.setMaxVisibleItems(20)
        self.lineEdit().setCompleter(comp)           # eigenes Modell, Auswahl über _choose
        comp.activated[str].connect(self._choose)
        self._completer = comp
        self._keep_text = False
        self.lineEdit().returnPressed.connect(self._return)
        self.lineEdit().editingFinished.connect(self._restore)
        self.currentIndexChanged.connect(lambda _i: self._show_current())

    # ------------------------------------------------------------------------------------
    def set_fields(self, fields: Iterable[Field]) -> None:
        """Liste neu füllen; Auswahl und eingegebene Ausdrücke bleiben erhalten."""
        keep = self.currentData()
        exprs = self.expressions()
        self.blockSignals(True)
        self.clear()
        if self.none_label is not None:
            self.addItem(self.none_label, None)
        by_group: dict[str, list[Field]] = {}
        for f in fields:
            by_group.setdefault(f.group or "Weitere", []).append(f)
        for g in [*GROUPS, *sorted(set(by_group) - set(GROUPS))]:
            if g in by_group:
                self._header(g)
                for f in by_group[g]:
                    self.addItem(f.title, f.key)
                    self.setItemData(self.count() - 1, self._tooltip(f), Qt.ItemDataRole.ToolTipRole)
        for e in exprs:
            self._add_expr_item(e)
        self._index_rows()
        i = self.findData(keep)
        self.setCurrentIndex(i if i >= 0 else self._first_selectable())
        self.blockSignals(False)
        self._show_current()

    @staticmethod
    def _tooltip(f: Field) -> str:
        tip = f"Schlüssel: {f.key}"
        if f.formula:
            tip += f"\nFormel: {f.formula}"
        return tip

    def _header(self, text: str) -> None:
        self.addItem(f"── {text} ──", f"{HEADER}{text}")
        item = self.model().item(self.count() - 1)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = QFont(item.font())
        font.setBold(True)
        item.setFont(font)

    def _add_expr_item(self, text: str) -> int:
        if self.findData(f"{HEADER}{EXPR_GROUP}") < 0:
            self._header(EXPR_GROUP)
        self.addItem(f"ƒ {text}", text)
        self.setItemData(self.count() - 1, f"Ausdruck: {text}", Qt.ItemDataRole.ToolTipRole)
        return self.count() - 1

    def _index_rows(self) -> None:
        self._rows = {}
        titles = []
        for i in range(self.count()):
            key = self.itemData(i)
            if isinstance(key, str) and key.startswith(HEADER):
                continue
            self._rows.setdefault(self.itemText(i), i)
            if key is not None:
                self._rows.setdefault(key, i)
            titles.append(self.itemText(i))
        self._titles.setStringList(titles)

    def _first_selectable(self) -> int:
        for i in range(self.count()):
            key = self.itemData(i)
            if not (isinstance(key, str) and key.startswith(HEADER)):
                return i
        return -1

    def expressions(self) -> list[str]:
        """Eingegebene Ausdrücke (Gruppe „Ausdrücke“)."""
        start = self.findData(f"{HEADER}{EXPR_GROUP}")
        return [] if start < 0 else [self.itemData(i) for i in range(start + 1, self.count())]

    def add_expression(self, text: str) -> None:
        """Ausdruck in die Liste aufnehmen (falls neu) und auswählen."""
        i = self.findData(text)
        if i < 0:
            self.blockSignals(True)
            i = self._add_expr_item(text)
            self._index_rows()
            self.blockSignals(False)
        self.setCurrentIndex(i)
        self._show_current()

    def set_key(self, key) -> bool:
        i = self.findData(key)
        if i >= 0:
            self.setCurrentIndex(i)
        return i >= 0

    # ------------------------------------------------------------------------------------
    def _show_current(self) -> None:
        self.lineEdit().setText(self.itemText(self.currentIndex()))
        self.lineEdit().setCursorPosition(0)

    def _choose(self, text: str) -> None:
        i = self._rows.get(text)
        if i is not None:
            self.setCurrentIndex(i)
            self._show_current()

    def match(self, text: str) -> int | None:
        """Zeile für eingegebenen Text: genauer Titel oder Schlüssel, sonst einziger Teilwort-Treffer."""
        t = text.strip()
        if t in self._rows:
            return self._rows[t]
        low = t.casefold()
        hits = {i for s, i in self._rows.items() if low in s.casefold()}
        return hits.pop() if len(hits) == 1 else None

    def _return(self) -> None:
        text = self.lineEdit().text().strip()
        if not text or text == self.itemText(self.currentIndex()):
            return
        i = self.match(text)
        if i is not None:
            self.setCurrentIndex(i)
            self._show_current()
            return
        self._keep_text = True                       # Fehler im Ausdruck: Text zum Korrigieren stehen lassen
        self.expression_entered.emit(text)

    def _restore(self) -> None:
        if self._keep_text:
            self._keep_text = False
            return
        if self.lineEdit().text() != self.itemText(self.currentIndex()):
            self._show_current()
