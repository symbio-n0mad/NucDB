"""Dialoge für eigene Plot-Größen (Formeln): Bearbeiten mit Live-Prüfung und Verwaltung der Liste."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from ..db import NucDB
from . import theme
from ..plotting.data import fields, formula_errors, formula_field
from ..plotting.formula import CONSTANTS, FUNCTIONS, PRECEDENCE_NOTE, FormulaError
from ..plotting.store import Formula, PlotStore

EXAMPLES = ("U-238", "Pb-208", "Co-60", "Po-210")


class FormulaEditor(QDialog):
    """Eine Formel anlegen oder ändern. Prüft Namen und Ausdruck und zeigt Beispielwerte."""

    def __init__(self, db: NucDB, store: PlotStore, formula: Formula | None = None, parent=None):
        super().__init__(parent)
        self.db, self.store, self.old = db, store, formula
        self.setWindowTitle("Eigene Größe bearbeiten" if formula else "Neue eigene Größe")
        self.resize(720, 560)
        others = [f for f in store.formulas if formula is None or f.key != formula.key]
        self._known = fields(db, others)
        self.result_formula: Formula | None = None

        lay = QVBoxLayout(self)
        form = QFormLayout()
        lay.addLayout(form)
        self.key = QLineEdit(formula.key if formula else "")
        self.key.setPlaceholderText("z. B. gn_x (Buchstaben, Ziffern, _)")
        self.key.setToolTip("Schlüssel: damit lässt sich die Größe in anderen Formeln und in der "
                            "Kommandozeile (nucdb plot --x …) benutzen")
        form.addRow("Name (Schlüssel):", self.key)
        self.label = QLineEdit(formula.label if formula else "")
        self.label.setPlaceholderText("Beschriftung der Achse, leer: Name")
        form.addRow("Beschriftung:", self.label)
        self.unit = QLineEdit(formula.unit if formula else "")
        self.unit.setPlaceholderText("z. B. MeV, s, leer: ohne Einheit")
        form.addRow("Einheit:", self.unit)
        self.expr = QLineEdit(formula.expr if formula else "")
        self.expr.setPlaceholderText("z. B. log10(half_life_alpha_s) oder z / sqrt(q_alpha_mev)")
        form.addRow("Ausdruck:", self.expr)
        self.log = QCheckBox("logarithmische Achse vorschlagen")
        self.log.setChecked(bool(formula and formula.log))
        form.addRow("", self.log)

        help_ = QLabel(
            "Rechenzeichen: + − * / // % ** (oder ^), Vergleiche == != &lt; &lt;= &gt; &gt;=, and, or, not, "
            "<i>a</i> if <i>Bedingung</i> else <i>b</i>. Funktionen: " + ", ".join(FUNCTIONS)
            + ". Konstanten: " + ", ".join(CONSTANTS) + ". Kategorien als Text vergleichen, z. B. "
            "even_odd == \"gg\" oder decay == \"α\". Fehlt eine benutzte Größe, fällt das Nuklid weg.<br>"
            + _esc(PRECEDENCE_NOTE))
        help_.setWordWrap(True)
        help_.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(help_)

        row = QHBoxLayout()
        lay.addLayout(row)
        row.addWidget(QLabel("Größen (Doppelklick fügt ein):"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("suchen …")
        self.search.textChanged.connect(self._filter_vars)
        row.addWidget(self.search, 1)
        self.vars = QListWidget()
        for f in self._known.values():
            it = QListWidgetItem(f"{f.key}   –   {f.title}" + ("   [Kategorie]" if f.categorical else ""))
            it.setData(Qt.ItemDataRole.UserRole, f.key)
            self.vars.addItem(it)
        self.vars.itemDoubleClicked.connect(self._insert_var)
        lay.addWidget(self.vars, 1)

        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.preview)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.try_accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.update_preview)
        self.expr.textChanged.connect(lambda _t: self._timer.start())
        self.update_preview()

    # ------------------------------------------------------------------------------------
    def _filter_vars(self, text: str) -> None:
        low = text.casefold()
        for i in range(self.vars.count()):
            it = self.vars.item(i)
            it.setHidden(bool(low) and low not in it.text().casefold())

    def _insert_var(self, item: QListWidgetItem) -> None:
        self.expr.insert(item.data(Qt.ItemDataRole.UserRole))
        self.expr.setFocus()

    def check(self) -> str | None:
        """Fehlermeldung oder None."""
        key = self.key.text().strip()
        if not key:
            return "Name fehlt"
        if not key.isidentifier():
            return f"Name {key!r}: nur Buchstaben, Ziffern und _, nicht mit Ziffer beginnen"
        if key in FUNCTIONS or key in CONSTANTS:
            return f"Name {key} ist schon eine Funktion bzw. Konstante"
        if key in self._known:
            what = "eigene Größe" if self._known[key].group == "Eigene Formeln" else "eingebaute Größe"
            return f"Name {key} gibt es schon ({what})"
        try:
            f = formula_field(self.expr.text(), self._known)
        except FormulaError as e:
            return str(e)
        if key in f.depends:
            return "Die Formel darf sich nicht selbst benutzen"
        return None

    def update_preview(self) -> None:
        try:
            f = formula_field(self.expr.text(), self._known)
        except FormulaError as e:
            self.preview.setText(f"<span style='color:{theme.color('error')}'>{_esc(str(e))}</span>")
            return
        vals, examples = [], []
        for n in self.db.nuclides():
            if n.isomer:
                continue
            v = f.get(self.db, n)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals.append(v)
            if n.name in EXAMPLES:
                examples.append(f"{n.name} = {'–' if v is None else f'{v:.6g}' if isinstance(v, float) else v}")
        txt = f"Werte für {len(vals)} Grundzustände"
        if vals:
            txt += f", von {min(vals):.4g} bis {max(vals):.4g}"
        if examples:
            txt += " · " + ", ".join(examples)
        self.preview.setText(_esc(txt))

    def try_accept(self) -> bool:
        err = self.check()
        if err:
            self.preview.setText(f"<span style='color:{theme.color('error')}'>{_esc(err)}</span>")
            return False
        self.result_formula = Formula(self.key.text().strip(), self.expr.text().strip(), self.label.text().strip(),
                                      self.unit.text().strip(), self.log.isChecked())
        self.accept()
        return True


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class FormulaManager(QDialog):
    """Liste der eigenen Größen mit Neu/Bearbeiten/Löschen; speichert sofort."""

    def __init__(self, db: NucDB, store: PlotStore, parent=None):
        super().__init__(parent)
        self.db, self.store = db, store
        self.changed = False
        self.setWindowTitle("Eigene Größen (Formeln)")
        self.resize(640, 400)
        lay = QVBoxLayout(self)
        info = QLabel(f"Gespeichert in {store.path}. Die Größen erscheinen in den Auswahllisten unter "
                      "„Eigene Formeln“ und gelten auch für nucdb plot.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.edit())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        lay.addLayout(row)
        self.btn_new = QPushButton("Neu …")
        self.btn_edit = QPushButton("Bearbeiten …")
        self.btn_del = QPushButton("Löschen")
        close = QPushButton("Schließen")
        for b in (self.btn_new, self.btn_edit, self.btn_del):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(close)
        self.btn_new.clicked.connect(lambda: self.edit(new=True))
        self.btn_edit.clicked.connect(lambda: self.edit())
        self.btn_del.clicked.connect(lambda: self.delete())
        close.clicked.connect(self.accept)
        self.list.currentRowChanged.connect(self._update_buttons)
        self.refresh()

    def refresh(self) -> None:
        errors = formula_errors(self.db, self.store.formulas)
        self.list.clear()
        for f in self.store.formulas:
            text = f"{f.key} = {f.expr}" + (f"   ({f.label}{', ' + f.unit if f.unit else ''})" if f.label else "")
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, f.key)
            if f.key in errors:
                it.setForeground(QColor(theme.color("error")))
                it.setToolTip(errors[f.key])
            self.list.addItem(it)
        self._update_buttons()

    def _update_buttons(self, *_a) -> None:
        sel = self.list.currentItem() is not None
        self.btn_edit.setEnabled(sel)
        self.btn_del.setEnabled(sel)

    def current_key(self) -> str | None:
        it = self.list.currentItem()
        return None if it is None else it.data(Qt.ItemDataRole.UserRole)

    def editor(self, formula: Formula | None) -> FormulaEditor:
        return FormulaEditor(self.db, self.store, formula, self)

    def edit(self, new: bool = False) -> None:
        old = None if new else self.store.formula(self.current_key() or "")
        if not new and old is None:
            return
        d = self.editor(old)
        if d.exec() and d.result_formula is not None:
            self.apply(d.result_formula, old.key if old else None)

    def _save(self) -> None:
        try:
            self.store.save()
        except OSError as e:
            QMessageBox.warning(self, "NucDB", f"Die eigenen Größen ließen sich nicht speichern:\n{e}")

    def apply(self, formula: Formula, old_key: str | None = None) -> None:
        self.store.set_formula(formula, old_key)
        self._save()
        self.changed = True
        self.refresh()

    def delete(self, confirm: bool = True) -> bool:
        key = self.current_key()
        if key is None:
            return False
        users = self.store.users_of(key)
        if confirm:
            msg = f"Eigene Größe {key} löschen?"
            if users:
                msg += "\n\nSie wird noch benutzt von: " + ", ".join(users)
            if QMessageBox.question(self, "Löschen", msg) != QMessageBox.StandardButton.Yes:
                return False
        self.store.remove_formula(key)
        self._save()
        self.changed = True
        self.refresh()
        return True
