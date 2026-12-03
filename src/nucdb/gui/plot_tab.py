"""Tab „Plots“ im Editor: Presets, freie X/Y-Wahl, Hervorheben des gewählten Nuklids, Export.

Maus: Klick auf einen Punkt zeigt alle Daten des Nuklids im Datenfeld rechts, Mausrad zoomt
(Umschalt: nur X, Strg: nur Y), Ziehen verschiebt. „Home“ in der Werkzeugleiste stellt die
Ausgangsansicht wieder her.
"""

from __future__ import annotations

from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from ..db import NucDB
from ..plotting import (CONNECT, DECAY_FILTERS, EVEN_ODD, FITS, PRESETS, STATES, PlotData, PlotSpec, collect, fields,
                        format_range, parse_range, write_table)
from ..plotting.render import IMAGE_FORMATS, Drawn, draw, nearest, set_highlight
from .nuclide_panel import NuclidePanel

CUSTOM = "__custom__"
STABILITY = [("alle Nuklide", None), ("nur stabile", True), ("nur radioaktive", False)]
ZOOM_STEP = 1.25          # Faktor je Rasterschritt des Mausrads
DRAG_PX = 4               # ab so vielen Pixeln Bewegung ist ein Klick ein Verschieben
ERROR_STYLE = "QLineEdit { border: 1px solid #b00020; }"
HINT = "Klick: Daten des Nuklids · Mausrad: zoomen (Umschalt: nur X, Strg: nur Y) · Ziehen: verschieben"


class PlotTab(QWidget):
    """Plot-Ansicht. Ein Klick auf einen Punkt zeigt das Nuklid im Datenfeld (``panel``) und meldet es
    (``nuclide_clicked``); ``nuclide_activated`` kommt aus dem Datenfeld („Im Editor öffnen“)."""

    nuclide_clicked = Signal(str)
    nuclide_activated = Signal(str)

    def __init__(self, db: NucDB, parent=None):
        super().__init__(parent)
        self.db = db
        self.data: PlotData | None = None
        self.drawn: Drawn | None = None
        self.current: str | None = None
        self._dirty = True
        self._updating = False

        lay = QVBoxLayout(self)
        row1 = QHBoxLayout()
        lay.addLayout(row1)
        row1.addWidget(QLabel("Vorlage:"))
        self.preset = QComboBox()
        for p in PRESETS.values():
            self.preset.addItem(p.label, p.key)
        self.preset.addItem("Eigene Auswahl", CUSTOM)
        row1.addWidget(self.preset, 1)
        self.kind = QComboBox()
        self.kind.addItem("Punkte", "scatter")
        self.kind.addItem("Raster (Nuklidkarte)", "grid")
        self.kind.setToolTip("Raster: ein Kästchen je ganzzahliger Koordinate, z. B. N–Z")
        row1.addWidget(self.kind)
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
        self.x, self.y, self.color = QComboBox(), QComboBox(), QComboBox()
        self.logx, self.logy, self.logc = QCheckBox("log"), QCheckBox("log"), QCheckBox("log")
        for label, combo, log in (("X:", self.x, self.logx), ("Y:", self.y, self.logy),
                                  ("Farbe:", self.color, self.logc)):
            row2.addWidget(QLabel(label))
            row2.addWidget(combo, 1)
            row2.addWidget(log)
        self.magic = QCheckBox("Magische Zahlen")
        self.magic.setToolTip("Hilfslinien bei 2, 8, 20, 28, 50, 82, 126 (nur für Achsen N oder Z)")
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
            e.editingFinished.connect(self._control_changed)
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

        self.figure = Figure(figsize=(9, 6))
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        lay.addWidget(self.toolbar)
        self.panel = NuclidePanel(db)
        self.panel.open_requested.connect(self.nuclide_activated)
        split = QSplitter()
        split.addWidget(self.canvas)
        split.addWidget(self.panel)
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
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("motion_notify_event", self._on_move)
        self.canvas.mpl_connect("scroll_event", self._on_scroll)
        self._apply_spec(PRESETS[self.preset.currentData()].spec)

    # ---------------------------------------------------------------------------------------
    def _fill_fields(self) -> None:
        self._fields = fields(self.db)
        for combo in (self.x, self.y, self.color):
            keep = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            if combo is self.color:
                combo.addItem("(keine)", None)
            for f in self._fields.values():
                if f.categorical and combo is not self.color:
                    continue
                combo.addItem(f.title, f.key)
            i = combo.findData(keep)
            combo.setCurrentIndex(max(i, 0))
            combo.blockSignals(False)

    def _apply_spec(self, spec: PlotSpec) -> None:
        self._updating = True
        try:
            for combo, val in ((self.x, spec.x), (self.y, spec.y), (self.color, spec.color), (self.kind, spec.kind),
                               (self.states, spec.states), (self.stable, spec.stable), (self.decay, spec.decay),
                               (self.parity, spec.parity), (self.connect, spec.connect), (self.fit, spec.fit)):
                i = combo.findData(val)
                if i >= 0:
                    combo.setCurrentIndex(i)
            for key, r in (("z", spec.z_range), ("n", spec.n_range), ("a", spec.a_range)):
                self.ranges[key].setText(format_range(r))
                self.ranges[key].setStyleSheet("")
            self.logx.setChecked(spec.logx)
            self.logy.setChecked(spec.logy)
            self.logc.setChecked(spec.logc)
            self.magic.setChecked(spec.magic)
        finally:
            self._updating = False
        self._title = spec.title
        self.invalidate()

    def _range(self, key: str):
        """Bereich aus dem Eingabefeld; unlesbar: rot markiert und ignoriert."""
        e = self.ranges[key]
        try:
            r = parse_range(e.text())
        except ValueError as err:
            e.setStyleSheet(ERROR_STYLE)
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
                        connect=self.connect.currentData(), fit=self.fit.currentData())

    def select_preset(self, key: str) -> None:
        i = self.preset.findData(key)
        if i < 0:
            raise KeyError(key)
        self.preset.setCurrentIndex(i)

    def _preset_changed(self, _i: int) -> None:
        key = self.preset.currentData()
        if key != CUSTOM:
            self._apply_spec(PRESETS[key].spec)

    def _field_changed(self, combo: QComboBox, log: QCheckBox) -> None:
        """Bei Größen über viele Größenordnungen (T½, σ) die log. Achse vorschlagen."""
        if self._updating:
            return
        f = self._fields.get(combo.currentData())
        if f is not None and not f.categorical:
            log.blockSignals(True)
            log.setChecked(f.log)
            log.blockSignals(False)

    def _control_changed(self, *_a) -> None:
        if self._updating:
            return
        self._title = ""
        if self.preset.currentData() != CUSTOM:
            self.preset.blockSignals(True)
            self.preset.setCurrentIndex(self.preset.findData(CUSTOM))
            self.preset.blockSignals(False)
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

    def refresh(self) -> None:
        self._dirty = False
        spec = self.spec()
        try:
            self.data = collect(self.db, spec)
        except (KeyError, ValueError) as e:
            self.data, self.drawn = None, None
            self.figure.clear()
            self.canvas.draw_idle()
            self.info.setText(f"<span style='color:#b00'>{e}</span>")
            return
        self.drawn = draw(self.figure, self.data, highlight=self.current)
        self.canvas.draw_idle()
        self.toolbar.update()                  # Ansichtenstapel (Home/Zurück) gilt für den neuen Plot
        self._show_summary()
        ok = bool(len(self.data))
        self.btn_image.setEnabled(ok)
        self.btn_data.setEnabled(ok)

    def _show_summary(self) -> None:
        d = self.data
        if d is None:
            return
        if not len(d):
            empty = [f.label for f in (d.x_field, d.y_field) if f.quantity and not self._has_values(f.quantity)]
            if empty:
                self.info.setText(f"Diese Datenbank enthält keine Werte für {' und '.join(empty)}. Eigene Werte "
                                  "lassen sich im Datenfeld oder unter „Nuklide → Werte → Hinzufügen“ eintragen.")
                return
        txt = f"{len(d)} Nuklide"
        if d.skipped:
            txt += f", {d.skipped} ohne Wert ausgelassen"
        txt += self._fit_summary()
        if d.sources:
            txt += f" · Quellen: {', '.join(d.sources)}"
        self.info.setText(txt + " · " + HINT)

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
        """Nuklid hervorheben (gewähltes Nuklid im Editor)."""
        self.current = name
        if self.drawn is not None and not self._dirty:
            set_highlight(self.drawn, name)
            self.canvas.draw_idle()

    # ---------------------------------------------------------------------------------------
    def _point_text(self, i: int) -> str:
        d = self.data
        parts = [f"<b>{d.names[i]}</b>", f"{d.x_field.label} = {d.x[i]:g}", f"{d.y_field.label} = {d.y[i]:g}"]
        if d.c_field is not None:
            c = d.c[i]
            parts.append(f"{d.c_field.label} = " + ("–" if c is None else f"{c:g}" if isinstance(c, float) else str(c)))
        return " · ".join(parts)

    def _hit(self, event) -> int | None:
        if self.drawn is None or event.inaxes is not self.drawn.ax:
            return None
        return nearest(self.drawn, event.x, event.y)

    def show_point(self, name: str) -> None:
        """Nuklid markieren und im Datenfeld zeigen (wie ein Klick auf seinen Punkt)."""
        self.set_current(name)
        self.panel.show_nuclide(name)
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
            self.show_point(self.data.names[i])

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
        key = self.preset.currentData()
        return key if key != CUSTOM else f"{self.y.currentData()}_gegen_{self.x.currentData()}"

    def export_image(self, path: str | None = None) -> Path | None:
        if self.data is None:
            return None
        if not path:
            filt = ";;".join(f"{f.upper()} (*.{f})" for f in IMAGE_FORMATS)
            path, _ = QFileDialog.getSaveFileName(self, "Bild exportieren", self._default_name() + ".png", filt)
            if not path:
                return None
        p = Path(path)
        if p.suffix.lstrip(".").lower() not in IMAGE_FORMATS:
            p = p.with_suffix(".png")
        try:
            self.figure.savefig(p, dpi=150)
        except OSError as e:
            QMessageBox.warning(self, "Export", str(e))
            return None
        return p

    def export_data(self, path: str | None = None) -> Path | None:
        if self.data is None:
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Daten exportieren", self._default_name() + ".csv",
                                                  "CSV (*.csv);;gnuplot (*.dat)")
            if not path:
                return None
        p = Path(path)
        if p.suffix.lower() not in (".csv", ".dat", ".txt"):
            p = p.with_suffix(".csv")
        try:
            return write_table(self.data, p)
        except OSError as e:
            QMessageBox.warning(self, "Export", str(e))
            return None
