"""Datenfeld zu einem Nuklid (im Plot-Tab): alle Werte mit Quelle, Zerfall, stärkste Linien.

Von hier aus lassen sich Werte bearbeiten oder hinzufügen und das Nuklid im Editor öffnen. Das Feld
schreibt selbst nichts, sondern meldet Wünsche über Signale; das Hauptfenster öffnet die Dialoge
(Ziel Overlay oder zentrale Datenbank wie im Editor).
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import elements, units
from . import i18n, theme
from ..db import NucDB
from ..models import Element, Value
from .table import Column, make_table, selected_row

TOP_LINES = 6


def format_value(db: NucDB, quantity: str, v: Value) -> str:
    """Wert mit Einheit (Halbwertszeit in passender Zeiteinheit)."""
    if quantity == "half_life_s" and isinstance(v.value, (int, float)):
        return "stabil" if v.value == math.inf else units.format_time(v.value, "auto", v.unc, decimal_comma=i18n.comma())
    unit = (db.quantities().get(quantity) or {}).get("unit") or ""
    val = f"{v.value:.10g}" if isinstance(v.value, float) else str(v.value)
    return f"{val} {unit}".strip()


def element_of(db: NucDB, z: int) -> Element:
    """Element zur Anzeige. Z = 0 (Neutron) steht nicht in ``db.elements()``, hat aber einen Namen."""
    try:
        return db.element(z)
    except KeyError:
        return Element(z, elements.symbol(z), elements.name_en(z), elements.name_de(z), {})


def mass_text(n, el=None) -> str:
    """Kurzzeile Molmasse/spezifische Aktivität (und Atomgewicht des Elements) für Kopfzeilen."""
    parts = []
    mm = n.molar_mass()
    if mm is not None:
        parts.append(i18n.decimal(f"M = {mm:.9g} g/mol"))
        sa = n.specific_activity()
        if sa:
            parts.append(f"spez. Aktivität {units.format_quantity(sa, 'Bq/g', decimal_comma=i18n.comma())}")
    if el is not None and el.atomic_weight is not None:
        parts.append(i18n.decimal(f"A<sub>r</sub>({el.symbol}) = {el.atomic_weight}"))
    return " · ".join(parts)


def _g(x: float | None) -> str:
    return "" if x is None else f"{x:.6g}"


class NuclidePanel(QWidget):
    """Zeigt ein Nuklid. Signale: ``open_requested(name)``, ``edit_requested(name, quantity, value)``
    (``value`` = vorhandener :class:`Value` zum Bearbeiten oder ``None`` für einen neuen Wert)."""

    open_requested = Signal(str)
    edit_requested = Signal(str, object, object)
    current_changed = Signal()
    context_requested = Signal(str, QPoint)     # Rechtsklick in die Tabelle: Name, Bildschirmposition

    def __init__(self, db: NucDB, parent=None):
        super().__init__(parent)
        self.db = db
        self.current: str | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 0, 0)
        self.header = QLabel()
        self.header.setTextFormat(Qt.TextFormat.RichText)
        self.header.setWordWrap(True)
        self.header.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.header)
        cols = [Column("Größe", lambda r: self._label(r[0]), tooltip=lambda r: r[0]),
                Column("Wert", lambda r: format_value(self.db, r[0], r[1]),
                       lambda r: r[1].value if isinstance(r[1].value, (int, float)) else str(r[1].value)),
                Column("±", lambda r: "" if r[0] == "half_life_s" else _g(r[1].unc)),
                Column("Quelle", lambda r: r[1].source),
                Column("", lambda r: "✓" if r[1].preferred else "",
                       tooltip=lambda r: "bevorzugter Wert" if r[1].preferred else None),
                Column("Herkunft", lambda r: "eigen" if r[1].user else "zentral")]
        self.view, self.model, _ = make_table(cols, self)
        self.view.setToolTip("Doppelklick: Wert bearbeiten. Blau = eigene Einträge (Ergänzungsdatenbank)")
        self.view.doubleClicked.connect(lambda _i: self.edit_selected())
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(
            lambda pos: self.current and self.context_requested.emit(self.current, self.view.viewport().mapToGlobal(pos)))
        lay.addWidget(self.view, 1)
        self.extra = QLabel()
        self.extra.setTextFormat(Qt.TextFormat.RichText)
        self.extra.setWordWrap(True)
        self.extra.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.extra)
        row = QHBoxLayout()
        self.btn_edit = QPushButton("Bearbeiten …")
        self.btn_edit.setToolTip("Gewählten Wert ändern")
        self.btn_edit.clicked.connect(self.edit_selected)
        self.btn_add = QPushButton("Wert hinzufügen …")
        self.btn_add.clicked.connect(lambda: self.current and self.edit_requested.emit(self.current, None, None))
        self.btn_open = QPushButton("Im Editor öffnen")
        self.btn_open.setToolTip("Zum Reiter „Nuklide“ mit Zerfallswegen und allen Linien")
        self.btn_open.clicked.connect(lambda: self.current and self.open_requested.emit(self.current))
        for b in (self.btn_edit, self.btn_add, self.btn_open):
            row.addWidget(b)
        lay.addLayout(row)
        self.show_nuclide(None)

    def _label(self, q: str) -> str:
        return (self.db.quantities().get(q) or {}).get("description") or q

    def selected(self) -> tuple[str, Value] | None:
        return selected_row(self.view)

    def edit_selected(self) -> None:
        r = self.selected()
        if self.current and r is not None:
            self.edit_requested.emit(self.current, r[0], r[1])

    def refresh(self) -> None:
        self.show_nuclide(self.current)

    def show_nuclide(self, name: str | None) -> None:
        self.current = name if name and self.db.has_nuclide(name) else None
        self.current_changed.emit()
        for b in (self.btn_edit, self.btn_add, self.btn_open):
            b.setEnabled(self.current is not None)
        if self.current is None:
            self.header.setText("<i>Punkt im Plot anklicken, um alle Daten des Nuklids zu sehen.</i>")
            self.model.set_rows([])
            self.extra.setText("")
            return
        n = self.db.nuclide(self.current)
        element = element_of(self.db, n.z)
        el = i18n.element_name(element)
        mt = mass_text(n, element)
        self.header.setText(
            f"<b style='font-size:14pt'>{n.name}</b> &nbsp;{el}<br>Z={n.z} N={n.n} A={n.a}"
            + (f" · Isomer {n.isomer}" if n.isomer else "")
            + f"<br>T½ = {n.format_half_life(decimal_comma=i18n.comma())}"
            + (f"<br>{mt}" if mt else "")
            + (f"<br><span style='color:{theme.color('user')}'>eigenes Nuklid (Overlay)</span>" if n.user else ""))
        self.model.set_rows([(q, v) for q in n.quantities for v in n.values(q)])
        self.view.resizeColumnsToContents()
        self.extra.setText(self._extra_text(n.name))

    def _extra_text(self, name: str) -> str:
        parts = []
        modes = [m for m in self.db.decay_modes(name) if not m.informational]
        if modes:
            parts.append("<b>Zerfall:</b> " + ", ".join(
                f"{m.mode or '?'} → {m.daughter or '?'}"
                + ("" if m.effective_branching is None else f" ({m.effective_branching * 100:.4g} %"
                   + (f", {i18n.tr('gekürzt')})" if m.normalized else ")"))
                for m in modes))
            cut = next((m for m in modes if m.normalized and m.branching_sum), None)
            if cut is not None:
                parts.append(i18n.decimal(f"Anteile laut {cut.source} zusammen {cut.branching_sum * 100:.4g} %, "
                                          "auf 100 % gekürzt"))
        counts = []
        for kind, title in (("gamma", "γ/X"), ("alpha", "α"), ("beta", "β"), ("electron", "e⁻")):
            k = len(self.db.emissions(kind, name))
            if k:
                counts.append(f"{k} {title}")
        if counts:
            parts.append("<b>Linien:</b> " + ", ".join(counts))
        gam = sorted((g for g in self.db.emissions("gamma", name) if g.intensity), key=lambda g: -g.intensity)
        if gam:
            parts.append("<b>Stärkste γ:</b> " + ", ".join(
                f"{g.energy_kev:.6g} keV ({g.intensity * 100:.3g} %)" for g in gam[:TOP_LINES]))
        return "<br>".join(parts)


def edit_text(db: NucDB, quantity: str, v: Value) -> tuple[str, str]:
    """Vorbelegung für den Bearbeiten-Dialog: (Wert, Unsicherheit) als Eingabetext."""
    if v.text and _reads_back(db, quantity, v):
        unc = "" if "(" in v.text or v.unc is None else _input(quantity, v.unc)
        return v.text, unc
    return _input(quantity, v.value), "" if v.unc is None else _input(quantity, v.unc)


def _reads_back(db: NucDB, quantity: str, v: Value) -> bool:
    """Originaltext nur vorbelegen, wenn er sich wieder speichern lässt (NUBASE-Texte wie
    „609.8 s 0.6“ nicht) und denselben Wert ergibt."""
    from ..overlay import UserDB
    try:
        got = UserDB._parse_value(quantity, v.text, None, db.quantities().get(quantity))[0]
    except (ValueError, TypeError):
        return False
    if isinstance(got, str) or isinstance(v.value, str):
        return got == v.value
    try:
        return abs(got - float(v.value)) <= 1e-9 * max(abs(got), abs(float(v.value)), 1e-300)
    except (TypeError, ValueError):
        return False


def _input(quantity: str, x: Any) -> str:
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        return str(x)
    return f"{x:.10g} s" if quantity == "half_life_s" else f"{x:.10g}"
