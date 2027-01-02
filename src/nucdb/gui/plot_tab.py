"""Tab „Plots“ im Editor: Presets, freie X/Y-Wahl, Hervorheben des gewählten Nuklids, Export.

Maus: Klick auf einen Punkt zeigt alle Daten des Nuklids im Datenfeld rechts, Mausrad zoomt
(Umschalt: nur X, Strg: nur Y), Ziehen verschiebt. „Home“ in der Werkzeugleiste stellt die
Ausgangsansicht wieder her.
"""

from __future__ import annotations

from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import QEvent, Qt, Signal
import re

from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from ..db import NucDB
from . import theme
from ..names import NuclideNameError, normalize
from ..plotting import (CONNECT, DECAY_FILTERS, EVEN_ODD, FITS, KINDS, PRESETS, STATES, PlotData, PlotSpec, collect, fields,
                        format_range, parse_range, resolve_field, write_table)
from ..plotting.data import formula_field
from ..plotting.formula import PRECEDENCE_NOTE, FormulaError
from ..plotting.store import PlotStore
from ..plotting.render import IMAGE_FORMATS, Drawn, draw, nearest, set_highlight
from .field_combo import FieldCombo
from .formula_dialog import FormulaManager
from .nuclide_panel import NuclidePanel
from .number_fields import IntegerSpinBox
from .save_path import ask_save_path

CUSTOM = "__custom__"
USER = "user:"            # Präfix der eigenen Vorlagen in der Vorlagenliste
STABILITY = [("alle Nuklide", None), ("nur stabile", True), ("nur radioaktive", False)]
ZOOM_STEP = 1.25          # Faktor je Rasterschritt des Mausrads
DRAG_PX = 4               # ab so vielen Pixeln Bewegung ist ein Klick ein Verschieben
def error_style() -> str:
    return f"QLineEdit {{ border: 1px solid {theme.color('error')}; }}"
WHERE_TIP = ("Nur Nuklide, für die der Ausdruck wahr ist (Formeln wie bei „Eigene Größen“); fehlt eine benutzte "
             "Größe, fällt das Nuklid weg.\n" + PRECEDENCE_NOTE)
HINT_HIST = "Rote Linie: gewähltes Nuklid · Mausrad: zoomen (Umschalt: nur X, Strg: nur Y) · Ziehen: verschieben"
HINT = "Klick: Daten des Nuklids · Strg+Klick: zur Auswahl hinzu/weg · Mausrad: zoomen (Umschalt: nur X, Strg: nur Y) · Ziehen: verschieben"


class PlotTab(QWidget):
    """Plot-Ansicht. Ein Klick auf einen Punkt zeigt das Nuklid im Datenfeld (``panel``) und meldet es
    (``nuclide_clicked``); ``nuclide_activated`` kommt aus dem Datenfeld („Im Editor öffnen“)."""

    nuclide_clicked = Signal(str)
    nuclide_activated = Signal(str)

    def __init__(self, db: NucDB, parent=None, store: PlotStore | None = None):
        super().__init__(parent)
        self.db = db
        self.store = store if store is not None else PlotStore()
        self.data: PlotData | None = None
        self.drawn: Drawn | None = None
        self.current: str | None = None
        self.marked: list[str] = []            # Auswahl (mehrere Nuklide); current ist eines davon
        self._dirty = True
        self._updating = False

        lay = QVBoxLayout(self)
        row1 = QHBoxLayout()
        lay.addLayout(row1)
        row1.addWidget(QLabel("Vorlage:"))
        self.preset = QComboBox()
        self.preset.setMaxVisibleItems(30)
        self._fill_presets()
        row1.addWidget(self.preset, 1)
        self.kind = QComboBox()
        for k, label in KINDS.items():
            self.kind.addItem(label, k)
        self.kind.setToolTip("Raster: ein Kästchen je ganzzahliger Koordinate, z. B. N–Z. Histogramm: zählt die "
                             "Nuklide je Klasse von X (Y wird nicht gebraucht), gestapelt nach einer Kategorie "
                             "als Farbe")
        row1.addWidget(self.kind)
        self.bins = IntegerSpinBox()
        self.bins.setRange(0, 500)
        self.bins.setSpecialValueText("Klassen: auto")
        self.bins.setPrefix("Klassen: ")
        self.bins.setToolTip("Zahl der Klassen im Histogramm; auto: ganze Zahlen einzeln, sonst nach "
                             "Freedman–Diaconis")
        row1.addWidget(self.bins)
        self.states = QComboBox()
        for k, label in STATES.items():
            self.states.addItem(label, k)
        row1.addWidget(self.states)
        self.stable = QComboBox()
        for label, val in STABILITY:
            self.stable.addItem(label, val)
        row1.addWidget(self.stable)

        row2 = QHBoxLayout()
        lay.addLayout(row2)
        self.x, self.y, self.color = FieldCombo(), FieldCombo(), FieldCombo("(keine)")
        for combo in (self.x, self.y, self.color):
            combo.setToolTip("Tippen sucht (auch nach Schlüssel); Enter mit einer Formel, z. B. "
                             "log10(half_life_s) * n, plottet den Ausdruck")
            combo.expression_entered.connect(lambda text, c=combo: self._expression_entered(c, text))
        self.logx, self.logy, self.logc = QCheckBox("log"), QCheckBox("log"), QCheckBox("log")
        for label, combo, log in (("X:", self.x, self.logx), ("Y:", self.y, self.logy),
                                  ("Farbe:", self.color, self.logc)):
            row2.addWidget(QLabel(label))
            row2.addWidget(combo, 1)
            row2.addWidget(log)
        self.magic = QCheckBox("Magische Zahlen")
        self.magic.setToolTip("Hilfslinien bei 2, 8, 20, 28, 50, 82, 126 (für Achsen N oder Z) und doppelt "
                              "magische Nuklide hervorheben (Stern, im Raster Rahmen, im Histogramm Dreieck)")
        row2.addWidget(self.magic)
        self._fill_fields()

        row_f = QHBoxLayout()
        lay.addLayout(row_f)
        row_f.addWidget(QLabel("Zerfallsart:"))
        self.decay = QComboBox()
        self.decay.addItem("alle", None)
        for k in DECAY_FILTERS:
            self.decay.addItem(k, k)
        self.decay.setToolTip("Nur Nuklide, die (auch) so zerfallen – unabhängig vom Anteil")
        row_f.addWidget(self.decay)
        row_f.addWidget(QLabel("Gerade/ungerade:"))
        self.parity = QComboBox()
        self.parity.addItem("alle", None)
        for k, label in EVEN_ODD.items():
            self.parity.addItem(f"{k} ({label})", k)
        row_f.addWidget(self.parity)
        self.ranges: dict[str, QLineEdit] = {}
        for key in ("z", "n", "a"):
            row_f.addWidget(QLabel(f"{key.upper()}:"))
            e = QLineEdit()
            e.setPlaceholderText("von-bis")
            e.setToolTip(f"Bereich für {key.upper()}, z. B. 82-92, 82- (ab 82), -20 (bis 20) oder 50")
            e.setMaximumWidth(80)
            e.editingFinished.connect(lambda e=e: self._range_finished(e))
            self.ranges[key] = e
            row_f.addWidget(e)
        row_f.addSpacing(12)
        row_f.addWidget(QLabel("Verbinden:"))
        self.connect = QComboBox()
        self.connect.addItem("nicht", None)
        for k, label in CONNECT.items():
            self.connect.addItem(label, k)
        self.connect.setToolTip("Linien zwischen Nukliden mit gleichem Z, N oder A (nach X sortiert); ohne "
                                "Farbgröße bekommt jede Gruppe eine eigene Farbe")
        row_f.addWidget(self.connect)
        row_f.addWidget(QLabel("Ausgleichsgerade:"))
        self.fit = QComboBox()
        self.fit.addItem("keine", None)
        for k, label in FITS.items():
            self.fit.addItem(label, k)
        self.fit.setToolTip("Gerade nach kleinsten Quadraten in den geplotteten Koordinaten (bei log. Achse "
                            "über lg); „je Gruppe“ braucht „Verbinden“ und mindestens drei Punkte je Gruppe")
        row_f.addWidget(self.fit)
        row_f.addStretch(1)

        row_w = QHBoxLayout()
        lay.addLayout(row_w)
        row_w.addWidget(QLabel("Bedingung:"))
        self.where = QLineEdit()
        self.where.setPlaceholderText('Ausdruck, z. B. q_alpha_kev > 0 and a % 4 == 0 or even_odd == "gg"')
        self.where.setToolTip(WHERE_TIP)
        self.where.editingFinished.connect(self._where_changed)
        row_w.addWidget(self.where, 1)
        self.btn_formulas = QPushButton("Eigene Größen …")
        self.btn_formulas.setToolTip("Formeln als neue Größen anlegen, ändern oder löschen")
        self.btn_formulas.clicked.connect(self.manage_formulas)
        self.btn_save_preset = QPushButton("Als Vorlage speichern …")
        self.btn_save_preset.clicked.connect(lambda: self.save_preset())
        self.btn_del_preset = QPushButton("Vorlage löschen")
        self.btn_del_preset.clicked.connect(lambda: self.delete_preset())
        for b in (self.btn_formulas, self.btn_save_preset, self.btn_del_preset):
            row_w.addWidget(b)

        self.figure = Figure(figsize=(9, 6))
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        lay.addWidget(self.toolbar)
        self.panel = NuclidePanel(db)
        self.panel.open_requested.connect(self.nuclide_activated)
        side = QWidget()
        side_lay = QVBoxLayout(side)
        side_lay.setContentsMargins(0, 0, 0, 0)
        sel = QHBoxLayout()
        side_lay.addLayout(sel)
        self.btn_prev, self.btn_next = QPushButton("◀"), QPushButton("▶")
        for b, step, tip in ((self.btn_prev, -1, "Vorheriges Nuklid der Auswahl"),
                             (self.btn_next, 1, "Nächstes Nuklid der Auswahl")):
            b.setFixedWidth(32)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, s=step: self.step_selection(s))
        self.sel_label = QLabel()
        self.sel_label.setTextFormat(Qt.TextFormat.RichText)
        self.btn_select = QPushButton("Auswahl …")
        self.btn_select.setToolTip("Nuklide eingeben, z. B. C-12 oder eine Liste: Sn-132, Pb-208, Ca-48. "
                                   "Alle werden im Plot markiert, das Datenfeld zeigt eines davon (◀ ▶ wechselt).")
        self.btn_select.clicked.connect(lambda: self.change_selection())
        sel.addWidget(self.btn_prev)
        sel.addWidget(self.sel_label, 1)
        sel.addWidget(self.btn_next)
        sel.addWidget(self.btn_select)
        side_lay.addWidget(self.panel, 1)
        split = QSplitter()
        split.addWidget(self.canvas)
        split.addWidget(side)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 380])
        lay.addWidget(split, 1)
        self._press: tuple | None = None        # (x, y, Transformation, xlim, ylim) beim Drücken
        self._dragged = False

        row3 = QHBoxLayout()
        lay.addLayout(row3)
        self.info = QLabel()
        self.info.setWordWrap(True)
        row3.addWidget(self.info, 1)
        self.btn_image = QPushButton("Bild exportieren …")
        self.btn_image.clicked.connect(self.export_image)
        self.btn_data = QPushButton("Daten exportieren …")
        self.btn_data.setToolTip("CSV oder gnuplot-Datei (.dat) mit Nuklid, Z, N, A und den geplotteten Größen")
        self.btn_data.clicked.connect(self.export_data)
        row3.addWidget(self.btn_image)
        row3.addWidget(self.btn_data)

        self.preset.currentIndexChanged.connect(self._preset_changed)
        for combo, log in ((self.x, self.logx), (self.y, self.logy), (self.color, self.logc)):
            combo.currentIndexChanged.connect(lambda _i, c=combo, lg=log: self._field_changed(c, lg))
        for w in (self.kind, self.states, self.stable, self.x, self.y, self.color, self.decay, self.parity,
                  self.connect, self.fit):
            w.currentIndexChanged.connect(self._control_changed)
        for w in (self.logx, self.logy, self.logc, self.magic):
            w.toggled.connect(self._control_changed)
        self.bins.valueChanged.connect(self._control_changed)
        self.kind.currentIndexChanged.connect(lambda _i: self._kind_changed())
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("motion_notify_event", self._on_move)
        self.canvas.mpl_connect("scroll_event", self._on_scroll)
        if self.store.error:
            self.info.setText(f"<span style='color:{theme.color('error')}'>Eigene Formeln/Vorlagen: {self.store.error}</span>")
        self._update_preset_buttons()
        self._apply_spec(PRESETS[self.preset.currentData()].spec)

    # ---------------------------------------------------------------------------------------
    def _fill_presets(self) -> None:
        keep = self.preset.currentData()
        self.preset.blockSignals(True)
        self.preset.clear()
        for p in PRESETS.values():
            self.preset.addItem(p.label, p.key)
        if self.store.presets:
            self.preset.insertSeparator(self.preset.count())
            for p in self.store.presets.values():
                self.preset.addItem(f"★ {p.label}", USER + p.key)
        self.preset.insertSeparator(self.preset.count())
        self.preset.addItem("Eigene Auswahl", CUSTOM)
        i = self.preset.findData(keep) if keep else -1          # Trennlinien haben auch Daten None
        self.preset.setCurrentIndex(max(i, 0))
        self.preset.blockSignals(False)

    def _preset_spec(self, key: str) -> PlotSpec | None:
        if key.startswith(USER):
            p = self.store.presets.get(key[len(USER):])
            return p.spec if p else None
        p = PRESETS.get(key)
        return p.spec if p else None

    def _update_preset_buttons(self) -> None:
        key = self.preset.currentData() or ""
        self.btn_del_preset.setEnabled(key.startswith(USER))

    def _fill_fields(self) -> None:
        self._fields = fields(self.db, self.store.formulas)
        for combo in (self.x, self.y, self.color):            # Kategorien auch als Achse (Streifen)
            combo.set_fields(self._fields.values())

    def _expression_entered(self, combo: FieldCombo, text: str) -> None:
        """Formel in einer Achsenauswahl: prüfen, aufnehmen und plotten (Fehler unter dem Plot)."""
        try:
            formula_field(text, self._fields)
        except FormulaError as e:
            self.info.setText(f"<span style='color:{theme.color('error')}'>Ausdruck {_esc(text)}: {_esc(str(e))}</span>")
            combo.lineEdit().setStyleSheet(error_style())
            return
        combo.lineEdit().setStyleSheet("")
        combo.add_expression(text)

    def _where_changed(self) -> None:
        text = self.where.text().strip()
        if text:
            try:
                formula_field(text, self._fields)
            except FormulaError as e:
                self.where.setStyleSheet(error_style())
                self.where.setToolTip(str(e))
                self.info.setText(f"<span style='color:{theme.color('error')}'>Bedingung: {_esc(str(e))}</span>")
                return
        self.where.setStyleSheet("")
        self.where.setToolTip(WHERE_TIP)
        self._control_changed()

    def _where(self) -> str | None:
        text = self.where.text().strip()
        if not text:
            return None
        return text                     # auch ungültig: collect meldet den Fehler, statt still ohne Filter zu zeichnen

    def _apply_spec(self, spec: PlotSpec) -> None:
        self._updating = True
        try:
            for combo, val in ((self.x, spec.x), (self.y, spec.y), (self.color, spec.color)):
                if val is not None and combo.findData(val) < 0:
                    try:
                        resolve_field(self._fields, val)
                    except KeyError:
                        continue
                    combo.add_expression(val)
            self.where.setText(spec.where or "")
            self.where.setStyleSheet("")
            for combo, val in ((self.x, spec.x), (self.y, spec.y), (self.color, spec.color), (self.kind, spec.kind),
                               (self.states, spec.states), (self.stable, spec.stable), (self.decay, spec.decay),
                               (self.parity, spec.parity), (self.connect, spec.connect), (self.fit, spec.fit)):
                i = combo.findData(val)
                if i >= 0:
                    combo.setCurrentIndex(i)
            for key, r in (("z", spec.z_range), ("n", spec.n_range), ("a", spec.a_range)):
                self.ranges[key].setText(format_range(r))
                self.ranges[key].setProperty("nucdb_applied", self.ranges[key].text())
                self.ranges[key].setStyleSheet("")
            self.bins.setValue(spec.bins or 0)
            self.logx.setChecked(spec.logx)
            self.logy.setChecked(spec.logy)
            self.logc.setChecked(spec.logc)
            self.magic.setChecked(spec.magic)
        finally:
            self._updating = False
        self._title = spec.title
        self._kind_changed()
        self.invalidate()

    def _range(self, key: str):
        """Bereich aus dem Eingabefeld; unlesbar: rot markiert und ignoriert."""
        e = self.ranges[key]
        try:
            r = parse_range(e.text())
        except ValueError as err:
            e.setStyleSheet(error_style())
            e.setToolTip(str(err))
            return None
        e.setStyleSheet("")
        return r

    def spec(self) -> PlotSpec:
        return PlotSpec(x=self.x.currentData(), y=self.y.currentData(), color=self.color.currentData(),
                        kind=self.kind.currentData(), logx=self.logx.isChecked(), logy=self.logy.isChecked(),
                        logc=self.logc.isChecked(), states=self.states.currentData(),
                        stable=self.stable.currentData(), magic=self.magic.isChecked(), title=self._title,
                        decay=self.decay.currentData(), parity=self.parity.currentData(),
                        z_range=self._range("z"), n_range=self._range("n"), a_range=self._range("a"),
                        connect=self.connect.currentData(), fit=self.fit.currentData(), where=self._where(),
                        bins=self.bins.value() or None)

    def _kind_changed(self) -> None:
        """Im Histogramm zählt nur X: Y-Auswahl, Verbinden und Ausgleichsgerade ruhen."""
        hist = self.kind.currentData() == "hist"
        for w in (self.y, self.connect, self.fit):
            w.setEnabled(not hist)
        self.bins.setVisible(hist)

    def select_preset(self, key: str) -> None:
        """Vorlage wählen: eingebaute nach Schlüssel, eigene als "user:<Schlüssel>" oder nur mit Schlüssel."""
        i = self.preset.findData(key)
        if i < 0:
            i = self.preset.findData(USER + key)
        if i < 0:
            raise KeyError(key)
        self.preset.setCurrentIndex(i)

    def _preset_changed(self, _i: int) -> None:
        key = self.preset.currentData()
        self._update_preset_buttons()
        if key and key != CUSTOM:
            spec = self._preset_spec(key)
            if spec is not None:
                self._apply_spec(spec)

    def save_preset(self, label: str | None = None) -> str | None:
        """Aktuelle Auswahl als eigene Vorlage speichern; gibt den Schlüssel zurück. Ohne ``label`` fragt
        ein Dialog nach dem Namen; eine gleichnamige eigene Vorlage wird dann erst nach Rückfrage ersetzt."""
        ask = label is None
        if self.where.text().strip():
            try:
                formula_field(self.where.text().strip(), self._fields)
            except FormulaError as e:
                QMessageBox.warning(self, "Vorlage speichern", f"Die Bedingung ist ungültig:\n{e}")
                return None
        if ask:
            current = self.preset.currentData() or ""
            default = self.store.presets[current[len(USER):]].label if current.startswith(USER) else ""
            label, ok = QInputDialog.getText(self, "Vorlage speichern", "Name der Vorlage:", text=default)
            if not ok:
                return None
        label = label.strip()
        if not label:
            return None
        key = self.store.new_preset_key(label)
        if ask and key in self.store.presets and QMessageBox.question(
                self, "Vorlage speichern", f"Eigene Vorlage „{self.store.presets[key].label}“ ersetzen?") \
                != QMessageBox.StandardButton.Yes:
            return None
        self.store.set_preset(label, self.spec(), key)
        if not self._save_store():
            return None
        self._fill_presets()
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.findData(USER + key))
        self.preset.blockSignals(False)
        self._update_preset_buttons()
        return key

    def _save_store(self) -> bool:
        try:
            self.store.save()
        except OSError as e:
            QMessageBox.warning(self, "Vorlagen nicht gespeichert", f"{self.store.path}:\n{e.strerror or e}")
            return False
        return True

    def delete_preset(self, confirm: bool = True) -> bool:
        key = self.preset.currentData() or ""
        if not key.startswith(USER):
            return False
        p = self.store.presets.get(key[len(USER):])
        if p is None:
            return False
        if confirm and QMessageBox.question(self, "Vorlage löschen", f"Eigene Vorlage „{p.label}“ löschen?") \
                != QMessageBox.StandardButton.Yes:
            return False
        self.store.remove_preset(p.key)
        if not self._save_store():
            return False
        self.preset.blockSignals(True)
        self._fill_presets()
        self.preset.setCurrentIndex(self.preset.findData(CUSTOM))
        self.preset.blockSignals(False)
        self._update_preset_buttons()
        return True

    def manage_formulas(self) -> None:
        d = FormulaManager(self.db, self.store, self)
        d.exec()
        if d.changed:
            self.formulas_changed()

    def formulas_changed(self) -> None:
        """Nach Änderungen an den eigenen Größen: Listen neu füllen und neu zeichnen."""
        self._fill_fields()
        self.invalidate()

    def _field_changed(self, combo: QComboBox, log: QCheckBox) -> None:
        """Bei Größen über viele Größenordnungen (T½, σ) die log. Achse vorschlagen."""
        if self._updating:
            return
        f = self._fields.get(combo.currentData())
        if f is not None and not f.categorical:
            log.blockSignals(True)
            log.setChecked(f.log)
            log.blockSignals(False)

    def _range_finished(self, e: QLineEdit) -> None:
        if e.text() != e.property("nucdb_applied"):     # Fokusverlust ohne Änderung wechselt nicht die Vorlage
            e.setProperty("nucdb_applied", e.text())
            self._control_changed()

    def _control_changed(self, *_a) -> None:
        if self._updating:
            return
        self._title = ""
        if self.preset.currentData() != CUSTOM:
            self.preset.blockSignals(True)
            self.preset.setCurrentIndex(self.preset.findData(CUSTOM))
            self.preset.blockSignals(False)
            self._update_preset_buttons()
        self.invalidate()

    # ---------------------------------------------------------------------------------------
    def invalidate(self) -> None:
        """Neu zeichnen – sofort, wenn sichtbar, sonst beim nächsten Anzeigen."""
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def reload(self) -> None:
        """Nach Datenänderungen (Größen können neu hinzugekommen sein)."""
        self._fill_fields()
        self.panel.refresh()
        self.invalidate()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self.data is not None:
            self.refresh()

    def refresh(self) -> None:
        self._dirty = False
        spec = self.spec()
        try:
            self.data = collect(self.db, spec, self.store.formulas)
        except (KeyError, ValueError) as e:
            self.data, self.drawn = None, None
            self.figure.clear()
            self.canvas.draw_idle()
            self.info.setText(f"<span style='color:{theme.color('error')}'>{_esc(str(e.args[0] if e.args else e))}</span>")
            self.btn_image.setEnabled(False)
            self.btn_data.setEnabled(False)
            return
        self.drawn = draw(self.figure, self.data, highlight=self.current, marked=self.marked,
                          theme="dark" if theme.plot_dark(self) else "light")
        self.canvas.draw_idle()
        self.toolbar.update()                  # Ansichtenstapel (Home/Zurück) gilt für den neuen Plot
        self._show_summary()
        ok = bool(len(self.data))
        self.btn_image.setEnabled(ok)
        self.btn_data.setEnabled(ok)
        self._update_selection_bar()

    def _show_summary(self) -> None:
        d = self.data
        if d is None:
            return
        if not len(d):
            empty = [f.label for f in (d.x_field, d.y_field) if f.quantity and not self._has_values(f.quantity)]
            if empty:
                self.info.setText(f"Diese Datenbank enthält keine Werte für {' und '.join(empty)}. Eigene Werte "
                                  "lassen sich im Datenfeld oder über „Bearbeiten → Wert hinzufügen …“ eintragen.")
                return
        txt = f"{len(d)} Nuklide"
        if d.skipped:
            txt += f", {d.skipped} ohne Wert ausgelassen"
        txt += self._fit_summary()
        if d.sources:
            txt += f" · Quellen: {', '.join(d.sources)}"
        self.info.setText(txt + " · " + (HINT_HIST if d.spec.kind == "hist" else HINT))

    def _fit_summary(self) -> str:
        d = self.data
        if not d.spec.fit or d.spec.kind != "scatter":
            return ""
        if not d.fits:
            return " · Ausgleichsgerade: zu wenige Punkte"
        if len(d.fits) == 1 and not d.fits[0].label:
            return " · Ausgleichsgerade: " + d.fits[0].formula()
        r2 = [f.r2 for f in d.fits if f.r2 is not None]
        txt = f" · {len(d.fits)} Ausgleichsgeraden (Gruppen ab 3 Punkten)"
        if r2:
            txt += f", R² {min(r2):.3f} … {max(r2):.3f}"
        return txt

    def _has_values(self, quantity: str) -> bool:
        return any(n.value(quantity) is not None for n in self.db.nuclides())

    def set_current(self, name: str | None) -> None:
        """Nuklid hervorheben und im Datenfeld zeigen (gewähltes Nuklid im Editor). Gehört es zur Auswahl,
        bleibt diese erhalten, sonst besteht die Auswahl nur noch aus diesem Nuklid. ``None`` (im Editor
        nichts gewählt) lässt die Auswahl des Plots stehen; aufheben lässt sie sich über „Auswahl …“."""
        if name is None:
            if self.panel.current is None:
                self._redraw_marks()
            return
        if name not in self.marked:
            self.marked = [name]
        self._set_current(name)

    def _set_current(self, name: str | None) -> None:
        self.current = name
        if self.panel.current != name:
            self.panel.show_nuclide(name)
        self._redraw_marks()

    def _redraw_marks(self) -> None:
        if self.drawn is not None and not self._dirty:
            set_highlight(self.drawn, self.current, self.marked)
            self.canvas.draw_idle()
        self._update_selection_bar()

    def set_selection(self, names: list[str], current: str | None = None) -> None:
        """Mehrere Nuklide markieren; das Datenfeld zeigt ``current`` (sonst das erste)."""
        self.marked = list(dict.fromkeys(names))
        if current not in self.marked:
            current = self.marked[0] if self.marked else None
        self._set_current(current)
        if current:
            self.nuclide_clicked.emit(current)

    def step_selection(self, step: int) -> None:
        """In der Auswahl weiterblättern (rechts: +1, links: −1, ringsum)."""
        if len(self.marked) < 2:
            return
        i = self.marked.index(self.current) if self.current in self.marked else -step
        self._set_current(self.marked[(i + step) % len(self.marked)])
        self.nuclide_clicked.emit(self.current)

    def parse_selection(self, text: str) -> list[str]:
        """Nuklidnamen aus einer Liste (Komma, Semikolon oder Leerzeichen); wirft ValueError mit allen
        unbekannten bzw. unlesbaren Namen."""
        names, bad = [], []
        for part in re.split(r"[,;\s]+", text.strip()):
            if not part:
                continue
            try:
                name = normalize(part)
            except NuclideNameError:
                bad.append(f"{part} (kein Nuklidname)")
                continue
            if not self.db.has_nuclide(name):
                bad.append(f"{name} (nicht in der Datenbank)")
                continue
            names.append(name)
        if bad:
            raise ValueError("Nicht gefunden: " + ", ".join(bad))
        return list(dict.fromkeys(names))

    def change_selection(self, text: str | None = None) -> bool:
        """Auswahl über einen kleinen Dialog (oder ``text``) ändern; leer hebt die Auswahl auf."""
        ask = text is None
        if ask:
            text = ", ".join(self.marked)
        while True:
            if ask:
                text, ok = QInputDialog.getText(
                    self, "Auswahl ändern", "Nuklid oder Liste, durch Kommas getrennt (z. B. C-12, Sn-132, Pb-208):",
                    QLineEdit.EchoMode.Normal, text)
                if not ok:
                    return False
            try:
                names = self.parse_selection(text)
            except ValueError as e:
                if not ask:
                    raise
                QMessageBox.warning(self, "Auswahl ändern", str(e))
                continue
            self.set_selection(names, self.current)
            return True

    def _update_selection_bar(self) -> None:
        many = len(self.marked) > 1
        self.btn_prev.setEnabled(many)
        self.btn_next.setEnabled(many)
        if not self.current:
            self.sel_label.setText("<i>keine Auswahl</i>")
            return
        txt = f"<b>{_esc(self.current)}</b>"
        if many and self.current in self.marked:
            txt += f" ({self.marked.index(self.current) + 1}/{len(self.marked)})"
        missing = [n for n in self.marked if self.data is not None and self.data.index(n) is None]
        if self.data is not None and self.current in missing:
            txt += f" · <span style='color:{theme.color('error')}'>nicht im Plot</span>"
        elif missing:
            txt += f" · {len(missing)} nicht im Plot"
        self.sel_label.setText(txt)
        self.sel_label.setToolTip("Auswahl: " + ", ".join(self.marked) if self.marked else "")

    # ---------------------------------------------------------------------------------------
    def _point_text(self, i: int) -> str:
        d = self.data
        xv = d.x_cat[i] if d.x_cat else f"{d.x[i]:g}"
        yv = d.y_cat[i] if d.y_cat else f"{d.y[i]:g}"
        parts = [f"<b>{d.names[i]}</b>", f"{d.x_field.label} = {xv}", f"{d.y_field.label} = {yv}"]
        if d.c_field is not None:
            c = d.c[i]
            parts.append(f"{d.c_field.label} = " + ("–" if c is None else f"{c:g}" if isinstance(c, float) else str(c)))
        return " · ".join(parts)

    def _hit(self, event) -> int | None:
        if self.drawn is None or event.inaxes is not self.drawn.ax:
            return None
        return nearest(self.drawn, event.x, event.y)

    def show_point(self, name: str, add: bool = False) -> None:
        """Nuklid markieren und im Datenfeld zeigen (wie ein Klick auf seinen Punkt). ``add`` (Strg+Klick):
        zur Auswahl hinzufügen bzw. – wenn schon gewählt – wieder herausnehmen."""
        if add and name in self.marked and len(self.marked) > 1:
            i = self.marked.index(name)
            self.marked.remove(name)
            if self.current == name:
                self._set_current(self.marked[i % len(self.marked)])
            else:
                self._redraw_marks()
            return
        if add and name not in self.marked:
            self.marked.append(name)
        elif name not in self.marked:
            self.marked = [name]
        self._set_current(name)
        self.nuclide_clicked.emit(name)

    # Maus: Klick wählt, Ziehen verschiebt, Mausrad zoomt. Die Modi der Werkzeugleiste (Lupe,
    # Verschieben) bleiben nutzbar; ein Klick ohne Bewegung wählt auch dort ein Nuklid.
    def _on_press(self, event) -> None:
        self._dragged = False
        self._press = None
        if self.drawn is None or event.inaxes is not self.drawn.ax or event.button != 1:
            return
        ax = self.drawn.ax
        self._press = (event.x, event.y, ax.transData.frozen().inverted(), ax.get_xlim(), ax.get_ylim())

    def _on_release(self, event) -> None:
        press, self._press = self._press, None
        if press is None or event.button != 1:
            return
        if self._dragged:
            self._dragged = False
            return
        i = self._hit(event)
        if i is not None:
            mods = set(getattr(event, "modifiers", None) or ())
            if event.key:
                mods |= set(str(event.key).split("+"))
            self.show_point(self.data.names[i], add=bool(mods & {"ctrl", "control"}))

    def _on_move(self, event) -> None:
        if self._press is not None:
            x0, y0, inv, _xl, _yl = self._press
            if self._dragged or abs(event.x - x0) > DRAG_PX or abs(event.y - y0) > DRAG_PX:
                if self.toolbar.mode:                # Lupe/Verschieben der Werkzeugleiste arbeitet selbst
                    self._dragged = True
                else:
                    self._pan(event.x - x0, event.y - y0, inv)
                return
        i = self._hit(event)
        if i is None:
            self._show_summary()
        else:
            self.info.setText(self._point_text(i))

    def _remember_home(self) -> None:
        """Vor dem ersten eigenen Zoomen die Ausgangsansicht für „Home“/„Zurück“ merken."""
        stack = getattr(self.toolbar, "_nav_stack", None)
        if stack is None or stack() is None:
            self.toolbar.push_current()

    def _pan(self, dx: float, dy: float, inv) -> None:
        if not self._dragged:
            self._remember_home()
            self._dragged = True
        ax = self.drawn.ax
        b = ax.bbox
        (x0, y0), (x1, y1) = inv.transform([(b.x0 - dx, b.y0 - dy), (b.x1 - dx, b.y1 - dy)])
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        self.canvas.draw_idle()

    def _on_scroll(self, event) -> None:
        if self.drawn is None or event.inaxes is not self.drawn.ax or not len(self.data):
            return
        mods = set(getattr(event, "modifiers", None) or ())
        if event.key:
            mods |= set(str(event.key).split("+"))
        zoom_x = "ctrl" not in mods and "control" not in mods
        zoom_y = "shift" not in mods
        f = ZOOM_STEP ** (-event.step)              # hoch = hineinzoomen
        self._remember_home()
        ax = self.drawn.ax
        b = ax.bbox
        inv = ax.transData.inverted()
        px, py = event.x, event.y
        (x0, y0), (x1, y1) = inv.transform([(px + (b.x0 - px) * f, py + (b.y0 - py) * f),
                                            (px + (b.x1 - px) * f, py + (b.y1 - py) * f)])
        if zoom_x:
            ax.set_xlim(x0, x1)
        if zoom_y:
            ax.set_ylim(y0, y1)
        self.canvas.draw_idle()

    # ---------------------------------------------------------------------------------------
    def _default_name(self) -> str:
        key = self.preset.currentData() or CUSTOM
        name = key[len(USER):] if key.startswith(USER) else key if key != CUSTOM else \
            f"{self.y.currentData()}_gegen_{self.x.currentData()}"
        return re.sub(r"[^\w.-]+", "_", name).strip("_") or "plot"

    def export_image(self, path: str | None = None) -> Path | None:
        if self.data is None:
            return None
        if not path:
            filt = ";;".join(f"{f.upper()} (*.{f})" for f in IMAGE_FORMATS)
            path = ask_save_path(self, "Bild exportieren", self._default_name() + ".png", filt,
                                 (".png", *(f".{f}" for f in IMAGE_FORMATS)))
            if path is None:
                return None
        p = Path(path)
        if p.suffix.lstrip(".").lower() not in IMAGE_FORMATS:
            p = p.with_name(p.name + ".png")
        try:
            fig = Figure(figsize=tuple(self.figure.get_size_inches()))     # hell, außer „Grafiken immer dunkel“
            out = draw(fig, self.data, highlight=self.current, marked=self.marked, theme=theme.export_theme())
            if self.drawn is not None and out is not None:          # gezoomten Ausschnitt übernehmen
                out.ax.set_xlim(self.drawn.ax.get_xlim())
                out.ax.set_ylim(self.drawn.ax.get_ylim())
            fig.savefig(p, dpi=150)
        except OSError as e:
            QMessageBox.warning(self, "Export", str(e))
            return None
        return p

    def export_data(self, path: str | None = None) -> Path | None:
        if self.data is None:
            return None
        if not path:
            path = ask_save_path(self, "Daten exportieren", self._default_name() + ".csv",
                                 "CSV (*.csv);;gnuplot (*.dat)", (".csv", ".dat", ".txt"))
            if path is None:
                return None
        p = Path(path)
        if p.suffix.lower() not in (".csv", ".dat", ".txt"):
            p = p.with_name(p.name + ".csv")
        try:
            return write_table(self.data, p)
        except OSError as e:
            QMessageBox.warning(self, "Export", str(e))
            return None


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
