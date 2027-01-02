"""Tab „Niveauschema“: Niveaus eines Kerns mit Übergängen, als Zerfallsschema mit Mutter und Fütterung.

Waagrechte Niveaus (Energie, Spin/Parität, T½ rechts), senkrechte Pfeile mit Energie und Intensität. Mit Mutter
(Zerfallsansicht) steht sie links oben, Beta- und Alphazweige führen von dort zu den Niveaus. Beschriftungen
naher Niveaus werden auseinandergezogen, Einzelheiten zeigt der Tooltip. Daten aus :mod:`nucdb.levelscheme`.
"""

from __future__ import annotations

import csv
import math
import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGraphicsItem, QGraphicsPathItem,
                               QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QHBoxLayout,
                               QApplication, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from .. import levelscheme, names, units
from . import i18n, theme
from ..db import NucDB
from ..levelscheme import FEED_TEXT, Scheme, SchemeFilter, Transition
from .graphics import ZoomView, export_scene, is_dark, scheme
from .number_fields import IntegerSpinBox
from .save_path import ask_save_path

# Geometrie (Szenenkoordinaten)
LEVEL_MIN_W = 320
COL_W = 16
COL_MIN = 7
LABEL_GAP = 14              # Mindestabstand der Beschriftungen
FEED_LABEL_OVERLAP = 3      # so weit dürfen sich die Kästen der Anteile überlappen (Zeilenabstand der Schrift)
FEED_COL_GAP = 10           # Abstand zweier Anteile nebeneinander
PARENT_W = 150
PARENT_X = -330             # linker Rand der Mutter
FEED_X = PARENT_X + PARENT_W    # senkrechte Linie der Fütterung
MAX_ARROW_LABELS = 160
#: Zeilenindex der Niveaudateien so lange nach dem Start im Hintergrund bauen
PREFETCH_DELAY_MS = 2000
#: Mutter in Höhe des Q-Werts zeichnen, wenn Q höchstens so viel größer ist als das höchste Niveau
Q_TO_SCALE = 1.6

COLOR_MODES = (("thick", "Intensität als Dicke"), ("color", "Intensität als Farbe"), ("mult", "Multipolarität"))
#: Farben nach Multipolarität (hell, dunkel)
MULT_COLORS = {
    "E1": ("#1a5fb4", "#8ab4f8"), "M1": ("#26a269", "#7ee2a8"), "E2": ("#e66100", "#ffb86c"),
    "M1+E2": ("#2a9d8f", "#6fe3d4"), "E0": ("#9141ac", "#d0a0ff"), "höher": ("#c01c28", "#ff7b7b"),
    "?": ("#77767b", "#9a9996"),
}
NO_DATA_TEXT = ("<h3>Keine Niveaudaten</h3><p>Kernniveaus und die Zuordnung der Zerfallslinien gibt es nur in einer "
                "<b>lokalen Datenbank</b>; die Quelle (ENSDF über die LiveChart-API) ist vorerst nicht weitergebbar.</p>"
                "<p>Holen und einbauen (einmalig, etwa 25 Minuten):</p>"
                "<pre>nucdb fetch levels --out db-source/levels\n"
                "nucdb build db-local --src db-source --local</pre>"
                "<p>Für Einfang-Niveauschemata (n,γ) zusätzlich <code>pip install pyEGAF</code> vor dem Bau.</p>"
                "<p>Dann den Editor mit <code>nucdb --db db-local editor</code> starten.</p>")


def mult_class(m: str | None) -> str:
    """Grobe Klasse der Multipolarität für die Farbe."""
    import re
    parts = set(re.findall(r"[EM]\d", (m or "").upper()))
    if not parts:
        return "?"
    if parts == {"M1", "E2"}:
        return "M1+E2"
    if len(parts) == 1:
        p = next(iter(parts))
        return p if p in MULT_COLORS else "höher"
    order = sorted(parts, key=lambda p: (int(p[1]), p[0]))
    return order[0] if order[0] in MULT_COLORS else "höher"


def fmt_e(e: float) -> str:
    return f"{e:.1f}" if abs(e - round(e, 1)) < 1e-9 or e >= 100 else f"{e:g}"


def _doubtful(line) -> bool:
    """Intensität je Einfang laut Import unmöglich (``per_capture_flag``)."""
    return line is not None and line.fields.get("per_capture_flag") == "?"


def fmt_pct(x: float | None) -> str:
    if x is None:
        return ""
    p = 100 * x
    return f"{p:.3g} %" if p >= 0.01 else f"{p:.2g} %"


def short_hl(level) -> str:
    if level.stable:
        return "stabil"
    if level.half_life_s is not None:
        text = units.format_time(level.half_life_s, "auto", digits=3, decimal_comma=i18n.comma())
        return f"{_flag(level.half_life_flag)}{text}"
    return level.fields.get("half_life_text", "")


def _flag(f: str | None) -> str:
    return {"GT": "> ", "LT": "< ", "GE": "≥ ", "LE": "≤ ", "AP": "≈ ", "?": "? "}.get(f or "", "")


def _text_background(item: QGraphicsSimpleTextItem, col: dict) -> None:
    """Halbdurchsichtiger Hintergrund hinter einer Beschriftung (Linien darunter stören das Lesen nicht)."""
    r = item.boundingRect()
    bg = QGraphicsRectItem(0, 0, r.width() + 4, r.height(), item)
    bgc = QColor(col["background"])
    bgc.setAlpha(190)
    bg.setBrush(bgc)
    bg.setPen(QPen(Qt.PenStyle.NoPen))
    bg.setPos(-2, 0)
    bg.setFlag(QGraphicsItem.GraphicsItemFlag.ItemStacksBehindParent)


class _Arrow(QGraphicsPathItem):
    """Pfeil mit breiterer Trefferfläche für Klick und Tooltip."""

    def shape(self) -> QPainterPath:  # noqa: D401 (Qt)
        s = QPainterPathStroker()
        s.setWidth(max(8.0, self.pen().widthF() + 6))
        return s.createStroke(self.path())


class LevelGraphicsView(ZoomView):
    def __init__(self, tab: LevelSchemeTab):
        super().__init__(QGraphicsScene(tab), tab)
        self.tab = tab
        self._press = None

    def _item(self, pos) -> QGraphicsItem | None:
        for it in self.items(pos):
            while it is not None and it.data(0) is None:
                it = it.parentItem()
            if it is not None:
                return it
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt)
        self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self._press is not None and \
                (event.position().toPoint() - self._press).manhattanLength() < 5:
            self.tab.clicked(self._item(event.position().toPoint()))
        self._press = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt)
        it = self._item(event.position().toPoint())
        if it is not None and it.data(0) == "level":
            lv = self.tab.level_by_index.get(it.data(1))
            if lv is not None and lv.state:
                self.tab.nuclide_activated.emit(lv.state)
                return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt)
        self.tab.context_menu(self._item(event.pos()), event.globalPos())


class LevelSchemeTab(QWidget):
    nuclide_selected = Signal(str)
    nuclide_activated = Signal(str)
    lines_requested = Signal(str)           # Linien eines Nuklids in der Peak-Suche
    current_changed = Signal()
    message = Signal(str, int)

    SETTINGS_PRESETS, SETTINGS_COLOR = "levelscheme/presets", "levelscheme/color"
    SETTINGS_FEED_LABELS = "levelscheme/feed_labels"

    @staticmethod
    def settings() -> QSettings:
        return QSettings("NucOffice", "NucDB")

    def __init__(self, db: NucDB, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.nucleus: str | None = None
        self.parent_name: str | None = None
        self.data: Scheme | None = None
        self.flt = SchemeFilter()
        self.selected: tuple[str, object] | None = None      # ("level", index) | ("transition", Transition)
        self.level_items: dict[int, QGraphicsItem] = {}
        self.arrow_items: list[tuple[Transition, QGraphicsItem]] = []
        self.level_by_index: dict = {}
        self._dirty = True
        self._feed_shifted = False
        self._pending: tuple[str, float | None] | None = None
        lay = QVBoxLayout(self)
        lay.addLayout(self._build_top())
        lay.addLayout(self._build_filters())
        self.chips = QHBoxLayout()
        lay.addLayout(self.chips)
        self.stack = QStackedWidget()
        split = QSplitter()
        self.view = LevelGraphicsView(self)
        self.scene = self.view.scene()
        split.addWidget(self.view)
        self.info = QTextBrowser()
        self.info.setOpenLinks(False)
        self.info.anchorClicked.connect(self._link)
        self.info.setMinimumWidth(260)
        split.addWidget(self.info)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 320])
        self.stack.addWidget(split)
        self.no_data = QTextBrowser()
        self.no_data.setHtml(NO_DATA_TEXT)
        self.stack.addWidget(self.no_data)
        lay.addWidget(self.stack, 1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self._reload_presets()
        self._prefetch_thread = None
        QTimer.singleShot(PREFETCH_DELAY_MS, self.prefetch)

    # ------------------------------------------------------------------------------------
    # Bedienelemente
    # ------------------------------------------------------------------------------------
    def _build_top(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(QLabel("Kern oder Nuklid:"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("z. B. Ni-60, Co-60 (Zerfall), Fe-56(n,γ) (Einfang)")
        self.name_edit.setClearButtonEnabled(True)
        self.name_edit.setMaximumWidth(260)
        self.name_edit.returnPressed.connect(lambda: self.show_for(self.name_edit.text()))
        row.addWidget(self.name_edit)
        b = QPushButton("Zeigen")
        b.clicked.connect(lambda: self.show_for(self.name_edit.text()))
        row.addWidget(b)
        row.addSpacing(12)
        row.addWidget(QLabel("Zerfall/Einfang:"))
        self.parent_combo = QComboBox()
        self.parent_combo.setMinimumWidth(160)
        self.parent_combo.setToolTip("Mutternuklid: Intensitäten pro Zerfall und Fütterung (β, EC, α) einblenden; "
                                     "„(n,γ)“: Neutroneneinfang mit Primärgammas vom Einfangzustand (EGAF)")
        self.parent_combo.activated.connect(lambda _i: self.show_scheme(self.nucleus, self.parent_combo.currentData()))
        row.addWidget(self.parent_combo)
        row.addSpacing(12)
        row.addWidget(QLabel("Farbe:"))
        self.color_mode = QComboBox()
        for key, text in COLOR_MODES:
            self.color_mode.addItem(text, key)
        i = self.color_mode.findData(self.settings().value(self.SETTINGS_COLOR, "thick"))
        self.color_mode.setCurrentIndex(max(0, i))
        self.color_mode.currentIndexChanged.connect(self._color_changed)
        row.addWidget(self.color_mode)
        self.feed_labels = QCheckBox("Anteile an der Fütterung")
        self.feed_labels.setToolTip("Anteile von β, EC und α an den Fütterungspfeilen; ausschalten, wenn sie zu eng "
                                    "stehen (die Werte zeigt auch der Tooltip der Pfeile)")
        self.feed_labels.setChecked(self.settings().value(self.SETTINGS_FEED_LABELS, True, type=bool))
        self.feed_labels.toggled.connect(self._feed_labels_toggled)
        row.addWidget(self.feed_labels)
        row.addStretch()
        self.btn_fit = QPushButton("Einpassen")
        self.btn_fit.setToolTip("Ganzes Schema zeigen (Zoom mit dem Mausrad, Verschieben durch Ziehen)")
        self.btn_fit.clicked.connect(lambda: self.view.fit())
        self.btn_export = QPushButton("Exportieren …")
        self.btn_export.setToolTip("Als SVG, PNG oder CSV (Niveaus, Übergänge, Fütterung) speichern")
        self.btn_export.clicked.connect(lambda: self.export())
        row.addWidget(self.btn_fit)
        row.addWidget(self.btn_export)
        return row

    def _build_filters(self) -> QHBoxLayout:
        row = QHBoxLayout()

        def edit(placeholder: str, tip: str, width: int = 70) -> QLineEdit:
            e = QLineEdit()
            e.setPlaceholderText(placeholder)
            e.setToolTip(tip)
            e.setMaximumWidth(width)
            e.editingFinished.connect(self.apply_filters)
            return e
        row.addWidget(QLabel("Energie:"))
        self.e_min = edit("von", "Niveaus ab dieser Energie (keV)")
        self.e_max = edit("bis", "Niveaus bis zu dieser Energie (keV)")
        row.addWidget(self.e_min)
        row.addWidget(QLabel("–"))
        row.addWidget(self.e_max)
        row.addWidget(QLabel("keV  I ≥"))
        self.min_int = edit("%", "Übergänge ab dieser Intensität: % pro Zerfall, ohne Mutter relativ (stärkster "
                                 "aus dem Niveau = 100)", 60)
        row.addWidget(self.min_int)
        row.addWidget(QLabel("Jπ:"))
        self.jp = edit("2+, 4+", "Nur Niveaus mit diesem Spin/Parität, mehrere durch Komma", 80)
        row.addWidget(self.jp)
        row.addWidget(QLabel("Multipol.:"))
        self.mult = edit("E2, M1", "Nur Übergänge mit dieser Multipolarität (enthält E2 auch M1+E2)", 80)
        row.addWidget(self.mult)
        row.addWidget(QLabel("T½ ≥"))
        self.hl_min = edit("1 ns", "Nur Niveaus mit mindestens dieser Halbwertszeit (mit Einheit)", 70)
        row.addWidget(self.hl_min)
        self.populated = QCheckBox("nur im Zerfall")
        self.populated.setChecked(True)
        self.populated.setToolTip("Mit Mutter: nur Niveaus und Übergänge, die in diesem Zerfall vorkommen")
        self.placed = QCheckBox("nur beobachtete Linien")
        self.placed.setToolTip("Nur Übergänge, die als Zerfallslinie beobachtet und zugeordnet sind")
        for cb in (self.populated, self.placed):
            cb.toggled.connect(lambda _b: self.apply_filters())
            row.addWidget(cb)
        row.addWidget(QLabel("max."))
        self.max_levels = IntegerSpinBox()
        self.max_levels.setRange(5, 2000)
        self.max_levels.setValue(levelscheme.DEFAULT_MAX_LEVELS)
        self.max_levels.setSuffix(" Niveaus")
        self.max_levels.setToolTip("Ohne Mutter: höchstens so viele Niveaus (die niedrigsten)")
        self.max_levels.editingFinished.connect(self.apply_filters)
        row.addWidget(self.max_levels)
        row.addSpacing(8)
        self.preset = QComboBox()
        self.preset.setMinimumWidth(130)
        self.preset.setToolTip("Gespeicherte Filter")
        self.preset.activated.connect(self._preset_chosen)
        row.addWidget(self.preset)
        self.btn_save_preset = QPushButton("Speichern …")
        self.btn_save_preset.setToolTip("Aktuelle Filter unter einem Namen speichern")
        self.btn_save_preset.clicked.connect(lambda: self.save_preset())
        self.btn_del_preset = QPushButton("Löschen")
        self.btn_del_preset.clicked.connect(lambda: self.delete_preset())
        self.btn_reset = QPushButton("Zurücksetzen")
        self.btn_reset.setToolTip("Alle Filter zurücksetzen")
        self.btn_reset.clicked.connect(self.reset_filters)
        for b in (self.btn_save_preset, self.btn_del_preset, self.btn_reset):
            row.addWidget(b)
        row.addStretch()
        return row

    # ------------------------------------------------------------------------------------
    # Filter
    # ------------------------------------------------------------------------------------
    def _num(self, e: QLineEdit) -> float | None:
        t = e.text().strip().replace(",", ".")
        if not t:
            e.setStyleSheet("")
            return None
        try:
            v = float(t)
        except ValueError:
            from .peak_tab import invalid_style
            e.setStyleSheet(invalid_style())
            self.message.emit(f"Zahl nicht lesbar: {e.text()} (Filter nicht angewandt)", 5000)
            return None
        e.setStyleSheet("")
        return v

    def read_filters(self) -> SchemeFilter:
        hl = None
        if self.hl_min.text().strip():
            try:
                hl = units.parse_quantity(self.hl_min.text(), kind="half_life").value
            except (ValueError, units.UnitError):
                self.message.emit(f"T½ nicht lesbar: {self.hl_min.text()}", 4000)
        return SchemeFilter(e_min=self._num(self.e_min), e_max=self._num(self.e_max),
                            min_intensity=self._num(self.min_int), jp=self.jp.text().strip(),
                            multipolarity=self.mult.text().strip(), min_half_life_s=hl,
                            populated_only=self.populated.isChecked(), placed_only=self.placed.isChecked(),
                            max_levels=self.max_levels.value(), level=self.flt.level, direction=self.flt.direction,
                            cascade_kev=self.flt.cascade_kev)

    def filter_state(self) -> dict:
        """Filter als Texte (für Voreinstellungen); ohne Klickfilter (Niveau, Kaskade)."""
        return {"e_min": self.e_min.text(), "e_max": self.e_max.text(), "min_int": self.min_int.text(),
                "jp": self.jp.text(), "mult": self.mult.text(), "hl_min": self.hl_min.text(),
                "populated": self.populated.isChecked(), "placed": self.placed.isChecked(),
                "max_levels": self.max_levels.value()}

    def set_filter_state(self, st: dict) -> None:
        for key, e in (("e_min", self.e_min), ("e_max", self.e_max), ("min_int", self.min_int), ("jp", self.jp),
                       ("mult", self.mult), ("hl_min", self.hl_min)):
            e.setText(str(st.get(key, "")))
        for key, cb, default in (("populated", self.populated, True), ("placed", self.placed, False)):
            cb.blockSignals(True)
            cb.setChecked(bool(st.get(key, default)))
            cb.blockSignals(False)
        self.max_levels.setValue(int(st.get("max_levels", levelscheme.DEFAULT_MAX_LEVELS)))

    def apply_filters(self) -> None:
        self.flt = self.read_filters()
        self.rebuild()

    def reset_filters(self) -> None:
        self.set_filter_state({})
        self.flt = SchemeFilter()
        self.preset.setCurrentIndex(0)
        self.apply_filters()

    def set_level_filter(self, index: int | None, direction: str = "both") -> None:
        self.flt.level, self.flt.direction = index, direction
        self.flt.cascade_kev = None if index is not None else self.flt.cascade_kev
        self.apply_filters()

    def set_cascade_filter(self, energy_kev: float | None) -> None:
        self.flt.cascade_kev = energy_kev
        if energy_kev is not None:
            self.flt.level = None
        self.apply_filters()

    def _update_chips(self) -> None:
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        chips = []
        if self.flt.level is not None and self.flt.level in self.level_by_index:
            lv = self.level_by_index[self.flt.level]
            how = {"from": "von", "to": "zu", "both": "von und zu"}[self.flt.direction]
            chips.append((f"✕ Übergänge {how} {lv.energy_text} keV", lambda: self.set_level_filter(None)))
        if self.flt.cascade_kev is not None:
            chips.append((f"✕ Kaskaden durch {fmt_e(self.flt.cascade_kev)} keV", lambda: self.set_cascade_filter(None)))
        for text, fn in chips:
            b = QPushButton(text)
            b.setToolTip("Diesen Filter aufheben")
            b.clicked.connect(fn)
            self.chips.addWidget(b)
        if chips:
            self.chips.addStretch()

    # --- Voreinstellungen ---------------------------------------------------------------
    def presets(self) -> dict[str, dict]:
        import json
        raw = self.settings().value(self.SETTINGS_PRESETS, "{}")
        try:
            d = json.loads(raw) if isinstance(raw, str) else {}
        except ValueError:
            d = {}
        return d if isinstance(d, dict) else {}

    def _store_presets(self, d: dict) -> None:
        import json
        self.settings().setValue(self.SETTINGS_PRESETS, json.dumps(d, ensure_ascii=False))

    def _reload_presets(self, select: str | None = None) -> None:
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem("(Voreinstellung)", None)
        for name in sorted(self.presets(), key=str.casefold):
            self.preset.addItem(name, name)
        i = self.preset.findData(select) if select else 0
        self.preset.setCurrentIndex(max(i, 0))
        self.preset.blockSignals(False)
        self.btn_del_preset.setEnabled(self.preset.currentData() is not None)

    def _preset_chosen(self, _i: int = 0) -> None:
        name = self.preset.currentData()
        self.btn_del_preset.setEnabled(name is not None)
        if name:
            self.apply_preset(name)

    def apply_preset(self, name: str) -> None:
        self.set_filter_state(self.presets().get(name) or {})
        self.apply_filters()

    def save_preset(self, name: str | None = None) -> str | None:
        if name is None:
            name, ok = QInputDialog.getText(self, "Filter speichern", "Name der Voreinstellung:")
            if not ok:
                return None
        name = name.strip()
        if not name:
            return None
        d = self.presets()
        d[name] = self.filter_state()
        self._store_presets(d)
        self._reload_presets(select=name)
        return name

    def delete_preset(self, name: str | None = None) -> None:
        name = name or self.preset.currentData()
        d = self.presets()
        if name in d:
            del d[name]
            self._store_presets(d)
        self._reload_presets()

    def _feed_labels_toggled(self, on: bool) -> None:
        self.settings().setValue(self.SETTINGS_FEED_LABELS, bool(on))
        if self.data is not None:
            self.render()
            self._update_note()

    def _color_changed(self) -> None:
        self.settings().setValue(self.SETTINGS_COLOR, self.color_mode.currentData())
        self.render()

    # ------------------------------------------------------------------------------------
    # Steuerung von außen
    # ------------------------------------------------------------------------------------
    def prefetch(self) -> None:
        """Zeilenindex der großen Niveaudateien im Hintergrund bauen, damit das erste Schema schnell erscheint
        (beim ersten Start einige Sekunden, danach aus dem Cache)."""
        if self._prefetch_thread is not None and self._prefetch_thread.is_alive():
            return
        db = self.db
        try:
            if not (db.has_levels() or db.has_placements()):
                return
        except Exception:                            # noqa: BLE001 (nur Vorarbeit)
            return

        def work() -> None:
            try:
                db._prefetch_levels()
            except Exception:                        # noqa: BLE001 (beim Zeigen kommt der Fehler noch einmal)
                pass
        self._prefetch_thread = threading.Thread(target=work, name="nucdb-levels-prefetch", daemon=True)
        self._prefetch_thread.start()

    def reload(self, db: NucDB | None = None) -> None:
        if db is not None and db is not self.db:
            self.db = db
            QTimer.singleShot(PREFETCH_DELAY_MS, self.prefetch)
        self._dirty = True
        if self.isVisible():
            self.rebuild()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().showEvent(event)
        if self._dirty:
            self.rebuild(fit=True)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().changeEvent(event)
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.PaletteChange and self.data is not None:
            self.render()

    def has_data(self) -> bool:
        return self.db.has_levels() or levelscheme.has_capture_data(self.db)

    def show_for(self, name: str, energy_kev: float | None = None, *, capture: bool = False) -> bool:
        """Nuklid: zerfällt es mit zugeordneten Linien, sein Zerfallsschema, sonst sein Kern. ``energy_kev`` hebt
        die Linie hervor (Sprung aus der Peak-Suche). ``capture=True`` oder ``"Fe-56(n,γ)"``: Einfang am Target."""
        name = (name or "").strip()
        if not name:
            return False
        target = levelscheme.capture_target(name) or (name if capture else None)
        if target:
            if not self.has_data():
                self.stack.setCurrentWidget(self.no_data)
                return False
            try:
                target = names.normalize(target)
            except names.NuclideNameError as e:
                self.message.emit(str(e), 4000)
                return False
            prods = {x.product for x in self.db.prompt_gammas(target=target)
                     if x.product and x.fields.get("start_level_kev") is not None}
            if not prods:
                self.message.emit(f"Kein Einfang-Niveauschema für {target} (nur mit EGAF)", 4000)
                return False
            return self.show_scheme(sorted(prods)[0], levelscheme.capture_name(target), highlight_kev=energy_kev)
        try:
            canon = names.normalize(name)
        except names.NuclideNameError as e:
            self.message.emit(str(e), 4000)
            return False
        if not self.has_data():
            self.stack.setCurrentWidget(self.no_data)
            return False
        nucleus, parent = levelscheme.default_view(self.db, canon, energy_kev)
        return self.show_scheme(nucleus, parent, highlight_kev=energy_kev)

    def show_scheme(self, nucleus: str | None, parent: str | None = None, *, highlight_kev: float | None = None) -> bool:
        if not nucleus:
            return False
        self.nucleus, self.parent_name = levelscheme.nucleus_of(nucleus), parent
        self.name_edit.setText(parent or self.nucleus)
        self.flt.level = None
        self.flt.cascade_kev = None
        self.selected = None
        self.rebuild(fit=True)
        if highlight_kev is not None and self.data is not None:
            t = self.data.transition_at(highlight_kev)
            if t is not None:
                self.select(("transition", t))
            else:
                self.message.emit(f"Keine Linie bei {fmt_e(highlight_kev)} keV im Schema", 4000)
        return bool(self.data and self.data.levels)

    def sync(self, name: str) -> None:
        """Beim Wechsel in den Tab: gewähltes Nuklid übernehmen, wenn noch nichts oder etwas anderes gezeigt wird."""
        if not name or not self.has_data():
            return
        if name in (self.parent_name, self.nucleus):
            return
        self.show_for(name)

    def current_nuclide(self) -> str | None:
        if self.selected and self.selected[0] == "level":
            lv = self.level_by_index.get(self.selected[1])
            if lv is not None and lv.state:
                return lv.state
        name = self.parent_name or self.nucleus
        return name if name and self.db.has_nuclide(name) else None

    # ------------------------------------------------------------------------------------
    # Aufbau und Zeichnen
    # ------------------------------------------------------------------------------------
    def rebuild(self, fit: bool = False) -> None:
        self._dirty = False
        if not self.has_data():
            self.stack.setCurrentWidget(self.no_data)
            self.data = None
            self.note.setText("")
            return
        self.stack.setCurrentIndex(0)
        if self.nucleus is None:
            self.scene.clear()
            self.info.setHtml("<p>Kern oder Nuklid eingeben, z. B. <b>Co-60</b> für den Zerfall nach Ni-60 "
                              "oder <b>Ni-60</b> für alle Niveaus.</p>")
            return
        cold = self.nucleus not in self.db._cache.get("levels_of", {})
        if cold:                                     # erstes Laden kann einige Sekunden dauern
            self.message.emit("Lade Niveaudaten …", 0)
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._fill_parents()
            self.data = levelscheme.build(self.db, self.nucleus, self.parent_name, self.flt)
        finally:
            if cold:
                QApplication.restoreOverrideCursor()
                self.message.emit("", 0)
        self.level_by_index = {x.index: x for x in self.db.levels(self.nucleus)}
        self.level_by_index.update({x.index: x for x in self.data.levels})
        if self.selected and self.selected[0] == "transition":
            old = self.selected[1]
            same = [t for t in self.data.transitions if t.start.index == old.start.index and t.end.index == old.end.index
                    and t.energy_kev == old.energy_kev]
            self.selected = ("transition", same[0]) if same else None
        elif self.selected and self.selected[0] == "level" and self.selected[1] not in \
                {x.index for x in self.data.levels}:
            self.selected = None
        self.render()
        if fit:
            self.view.fit()
        self._update_chips()
        self._update_note()
        self.current_changed.emit()

    def _fill_parents(self) -> None:
        self.parent_combo.blockSignals(True)
        self.parent_combo.clear()
        self.parent_combo.addItem("— (nur Kern)", None)
        ps = levelscheme.parents(self.db, self.nucleus)
        if self.parent_name and self.parent_name not in ps and not levelscheme.capture_target(self.parent_name):
            ps = [self.parent_name] + ps
        for p in ps:
            self.parent_combo.addItem(p, p)
        caps = levelscheme.captures(self.db, self.nucleus)
        if self.parent_name and levelscheme.capture_target(self.parent_name) and self.parent_name not in caps:
            caps = [self.parent_name] + caps
        for c in caps:
            self.parent_combo.addItem(f"{c} – Neutroneneinfang", c)
        self.parent_combo.setCurrentIndex(max(0, self.parent_combo.findData(self.parent_name)))
        self.parent_combo.blockSignals(False)
        self.populated.setEnabled(self.parent_name is not None)

    def _y(self, e: float) -> float:
        return -e * self._scale

    def render(self) -> None:
        self._feed_shifted = False
        self.scene.clear()
        self.level_items.clear()
        self.arrow_items.clear()
        sc = self.data
        if sc is None or not sc.levels:
            if sc is not None:
                t = self.scene.addSimpleText(f"Keine Niveaus für {sc.nucleus}" + (" mit diesen Filtern"
                                             if sc.total_levels else " in der Datenbank"))
                t.setBrush(scheme(self)["text"])
            self._show_info()
            return
        col = scheme(self)
        dark = is_dark(self)
        self._col, self._dark = col, dark
        emax = max(x.energy_kev for x in sc.levels)
        q = sc.q_value_kev if sc.parent and not sc.same_nucleus and not sc.capture else None
        self._q_to_scale = q is not None and q <= Q_TO_SCALE * max(emax, 1.0)
        top = max(emax, q if self._q_to_scale else 0) or 1.0
        height = min(2600.0, max(360.0, 24.0 * len(sc.levels)))
        self._scale = height / top
        n = len(sc.transitions)
        step = COL_W if n <= 40 else max(COL_MIN, 640.0 / n * 1.0) if n > 40 else COL_W
        width = max(LEVEL_MIN_W, 30 + n * step)
        self._width = width
        # Niveaus
        font = QFont(self.font())
        small = QFont(font)
        small.setPointSizeF(max(6.5, font.pointSizeF() * 0.85))
        order = sorted(sc.levels, key=lambda x: -x.energy_kev)          # oben zuerst (kleines y)
        wanted = [self._y(x.energy_kev) for x in order]
        ys = levelscheme.spread(wanted, LABEL_GAP)
        parent_state = sc.parent_level.index if (sc.same_nucleus or sc.capture) and sc.parent_level else None
        for x, y_label in zip(order, ys):
            y = self._y(x.energy_kev)
            path = QPainterPath(QPointF(0, y))
            path.lineTo(width, y)
            path.lineTo(width + 8, y_label)
            path.lineTo(width + 12, y_label)
            item = _Arrow(path)
            bold = x.state is not None and x.energy_kev > 0 or x.index == parent_state
            item.setPen(QPen(col["highlight"] if x.index == parent_state else col["line"], 2.2 if bold else 1.2))
            item.setData(2, QPen(item.pen()))           # Grundzustand der Linie (für das Abwählen)
            item.setData(0, "level")
            item.setData(1, x.index)
            item.setToolTip(self._level_tip(x))
            self.scene.addItem(item)
            self.level_items[x.index] = item
            parts = [(fmt_e(x.energy_kev) + (f"+{x.energy_shift}" if x.energy_shift else ""), 0, True),
                     (x.jp or "", 74, False), (short_hl(x), 134, False)]
            if x.state and (x.energy_kev or x.state == sc.nucleus):
                parts.append((x.state, 220, True))
            if x.fields.get("capture"):
                parts.append(("Einfangzustand", 220, True))
            for text, dx, right in parts:
                if not text:
                    continue
                t = QGraphicsSimpleTextItem(text, item)
                t.setFont(small)
                t.setBrush(col["text"])
                r = t.boundingRect()
                tx = width + 14 + (60 - r.width() if right and dx == 0 else dx)
                t.setPos(tx, y_label - r.height() / 2)
        # Übergänge
        smax = max((t.strength() for t in sc.transitions), default=0.0) or 1.0
        mode = self.color_mode.currentData()
        label_set = set(id(t) for t in sorted(sc.transitions, key=lambda t: -t.strength())[:MAX_ARROW_LABELS])
        for i, t in enumerate(sc.transitions):
            x = 20 + i * step
            y1, y2 = self._y(t.start.energy_kev), self._y(t.end.energy_kev)
            pen = self._arrow_pen(t, smax, mode)
            path = QPainterPath(QPointF(x, y1))
            path.lineTo(x, y2 - 6)
            item = _Arrow(path)
            item.setPen(pen)
            item.setData(0, "transition")
            item.setData(1, i)
            item.setToolTip(self._transition_tip(t))
            head = QGraphicsPathItem(item)
            hp = QPainterPath()
            hp.addPolygon(QPolygonF([QPointF(x - 3.5, y2 - 7), QPointF(x + 3.5, y2 - 7), QPointF(x, y2)]))
            hp.closeSubpath()
            head.setPath(hp)
            head.setPen(QPen(Qt.PenStyle.NoPen))
            head.setBrush(QBrush(pen.color()))
            if id(t) in label_set and step >= 9:
                txt = fmt_e(t.energy_kev)
                if t.intensity is not None:
                    txt += f"  {fmt_pct(t.intensity)}" + ("?" if _doubtful(t.line) else "")
                elif t.relative_intensity is not None:
                    txt += f"  ({t.relative_intensity:g})"
                lab = QGraphicsSimpleTextItem(txt, item)
                lab.setFont(small)
                lab.setBrush(col["text"])
                r = lab.boundingRect()
                _text_background(lab, col)
                lab.setRotation(-90)
                lab.setPos(x - r.height() / 2, y1 - 3)
            self.scene.addItem(item)
            self.arrow_items.append((t, item))
        if sc.parent and not sc.same_nucleus and not sc.capture:
            self._draw_parent(sc, col, small)
        title = self.scene.addSimpleText(self._title())
        f = QFont(font)
        f.setBold(True)
        title.setFont(f)
        title.setBrush(col["text"])
        title.setPos(0, self.scene.itemsBoundingRect().top() - title.boundingRect().height() - 16)
        self._apply_selection()
        self._show_info()

    def _title(self) -> str:
        sc = self.data
        if sc.capture:
            return f"{sc.target}(n,γ){sc.nucleus}: Einfang thermischer Neutronen"
        if sc.parent and not sc.same_nucleus:
            return f"{sc.parent} → {sc.nucleus}"
        if sc.parent:
            return f"{sc.parent} → {sc.nucleus} (Isomerieübergang)"
        return f"{sc.nucleus}: Niveaus (adoptiert, ENSDF)"

    def _arrow_pen(self, t: Transition, smax: float, mode: str) -> QPen:
        col = self._col
        s = t.strength()
        frac = math.sqrt(max(0.0, s) / smax) if smax else 0.0
        if mode == "mult":
            c = QColor(MULT_COLORS[mult_class(t.multipolarity)][1 if self._dark else 0])
            width = 1.6
        elif mode == "color":
            lo, hi = QColor(col["muted"]), QColor(col["highlight"])
            c = QColor.fromRgbF(lo.redF() + (hi.redF() - lo.redF()) * frac, lo.greenF() + (hi.greenF() - lo.greenF()) * frac,
                                lo.blueF() + (hi.blueF() - lo.blueF()) * frac)
            width = 1.6
        else:
            c = QColor(col["line"])
            width = 0.8 + 4.2 * frac
        pen = QPen(c, width)
        if not t.placed and self.data.parent:
            pen.setStyle(Qt.PenStyle.DashLine)
        return pen

    def _draw_parent(self, sc: Scheme, col: dict, small: QFont) -> None:
        top_e = max(x.energy_kev for x in sc.levels)
        yp = self._y(sc.q_value_kev) if self._q_to_scale else self._y(top_e) - 90
        line = QPainterPath(QPointF(PARENT_X, yp))
        line.lineTo(FEED_X, yp)
        item = _Arrow(line)
        item.setPen(QPen(col["line"], 2.4))
        pl = sc.parent_level
        item.setData(0, "parent")
        tip = [sc.parent]
        if pl is not None:
            tip.append(f"{pl.jp or ''}  {short_hl(pl)}".strip())
        if sc.q_value_kev is not None:
            tip.append(f"Q = {sc.q_value_kev:.1f} keV (zum Grundzustand)")
        item.setToolTip("\n".join(tip))
        self.scene.addItem(item)
        labels = [(sc.parent, -16), (" ".join(x for x in ((pl.jp if pl else ""), (short_hl(pl) if pl else "")) if x), 2)]
        if sc.q_value_kev is not None:
            labels.append((f"Q = {sc.q_value_kev:.1f} keV" + ("" if self._q_to_scale else " (nicht maßstäblich)"), 18))
        for text, dy in labels:
            if not text:
                continue
            t = QGraphicsSimpleTextItem(text, item)
            t.setFont(small if dy > -16 else self.font())
            t.setBrush(col["text"])
            t.setPos(PARENT_X, yp + dy - (t.boundingRect().height() if dy < 0 else 0))
        feeds: dict[int, list] = {}
        for f in sc.feedings:
            feeds.setdefault(f.level.index, []).append(f)
        if not feeds:
            return
        lows = [self._y(lv.energy_kev) for lv in (fs[0].level for fs in feeds.values())]
        vert = QPainterPath(QPointF(FEED_X, yp))
        vert.lineTo(FEED_X, max(lows))
        v = self.scene.addPath(vert, QPen(col["muted"], 1.2))
        v.setZValue(-1)
        order = sorted(feeds.values(), key=lambda fs: -fs[0].level.energy_kev)
        labels: list[tuple[QGraphicsSimpleTextItem, float]] = []
        for fs in order:
            lv = fs[0].level
            y = self._y(lv.energy_kev)
            p = QPainterPath(QPointF(FEED_X, y))
            p.lineTo(-8, y)
            arrow = _Arrow(p)
            arrow.setPen(QPen(col["rare"], 1.4))
            arrow.setData(0, "feed")
            arrow.setToolTip("\n".join(f"{FEED_TEXT.get(f.kind, f.kind)} zu {lv.energy_text} keV: "
                                       f"{fmt_pct(f.intensity) or '?'}" + (f", E = {f.energy_kev:g} keV" if f.energy_kev else "")
                                       + (f" (Quelle {f.source})" if f.source else "") for f in fs))
            head = QGraphicsPathItem(arrow)
            hp = QPainterPath()
            hp.addPolygon(QPolygonF([QPointF(-8, y - 3.5), QPointF(-8, y + 3.5), QPointF(-1, y)]))
            hp.closeSubpath()
            head.setPath(hp)
            head.setPen(QPen(Qt.PenStyle.NoPen))
            head.setBrush(QBrush(col["rare"]))
            self.scene.addItem(arrow)
            if self.feed_labels.isChecked():
                text = " · ".join(f"{FEED_TEXT.get(f.kind, f.kind)} {fmt_pct(f.intensity)}".strip() for f in fs)
                t = QGraphicsSimpleTextItem(text, arrow)
                t.setFont(small)
                t.setBrush(col["text"])
                labels.append((t, y))
        self._feed_shifted = self._place_feed_labels(labels, col)

    def _place_feed_labels(self, labels: list[tuple[QGraphicsSimpleTextItem, float]], col: dict) -> bool:
        """Anteile an den Fütterungspfeilen (Reihenfolge von oben nach unten).

        Steht genug Platz zur Verfügung, steht jeder Anteil über seinem Pfeil. Liegt ein anderer Pfeil im Weg,
        steht er mitten auf seinem eigenen Pfeil, bei Bedarf zwei nebeneinander (:func:`levelscheme.side_by_side`
        im einfachen Fall). Reicht auch das nicht, werden alle auseinandergezogen; ihre Reihenfolge entspricht dann
        den Niveaus. Liefert, ob verschoben wurde."""
        if not labels:
            return False
        h = max(t.boundingRect().height() for t, _y in labels)
        ov = FEED_LABEL_OVERLAP
        x0, right = FEED_X + 6, -12.0
        ys = [y for _t, y in labels]
        placed: list[tuple[float, float, int, float]] = []          # (oben, x, Spalte, Breite)

        def clash(top: float, column: int) -> bool:
            return any(c == column and top < t2 + h - ov and t2 < top + h - ov for t2, _x, c, _w in placed)

        for i, (t, y) in enumerate(labels):
            w = t.boundingRect().width()
            above = y - h - 1
            free_above = not any(j != i and above + ov < yj < y for j, yj in enumerate(ys))
            choice = None
            if free_above and not clash(above, 0):
                choice = (above, x0, 0)
            elif not clash(y - h / 2, 0):
                choice = (y - h / 2, x0, 0)
            elif not clash(y - h / 2, 1):
                top = y - h / 2
                left = [w2 for t2, _x, c, w2 in placed if c == 0 and top < t2 + h - ov and t2 < top + h - ov]
                x1 = x0 + max(left, default=0.0) + FEED_COL_GAP
                if x1 + w <= right:
                    choice = (top, x1, 1)
            if choice is None:
                break
            placed.append((choice[0], choice[1], choice[2], w))
        if len(placed) == len(labels):
            for (t, _y), (top, x, _c, _w) in zip(labels, placed):
                t.setPos(x, top)
                _text_background(t, col)
            return False
        centers = [y - h / 2 - 1 for y in ys]
        spread = levelscheme.spread(centers, max(LABEL_GAP, h - ov))
        for (t, _y), yc in zip(labels, spread):
            t.setPos(x0, yc - h / 2)
            _text_background(t, col)
        return any(abs(a - b) > 0.5 for a, b in zip(spread, centers))

    # ------------------------------------------------------------------------------------
    # Auswahl, Tooltips, Info
    # ------------------------------------------------------------------------------------
    def clicked(self, item: QGraphicsItem | None) -> None:
        if item is None:
            self.select(None)
            return
        kind = item.data(0)
        if kind == "level":
            self.select(("level", item.data(1)))
            lv = self.level_by_index.get(item.data(1))
            if lv is not None and lv.state:
                self.nuclide_selected.emit(lv.state)
        elif kind == "transition":
            self.select(("transition", self.data.transitions[item.data(1)]))

    def select(self, sel: tuple[str, object] | None) -> None:
        self.selected = sel
        self._apply_selection()
        self._show_info()
        self.current_changed.emit()

    def highlighted(self) -> set[int]:
        """Indizes der hervorgehobenen Übergänge (leer: nichts gewählt)."""
        if not self.selected or self.data is None:
            return set()
        kind, obj = self.selected
        ts = self.data.transitions
        if kind == "level":
            return {i for i, t in enumerate(ts) if obj in (t.start.index, t.end.index)}
        keep = {id(t) for t in levelscheme.cascade_through(ts, obj.energy_kev, tol_kev=1e-6)} or {id(obj)}
        return {i for i, t in enumerate(ts) if id(t) in keep}

    def _apply_selection(self) -> None:
        hl = self.highlighted()
        active = bool(self.selected)
        for i, (t, item) in enumerate(self.arrow_items):
            item.setOpacity(1.0 if not active or i in hl else 0.18)
            item.setZValue(2 if i in hl else 1)
        sel_level = self.selected[1] if self.selected and self.selected[0] == "level" else None
        for idx, item in self.level_items.items():
            base = item.data(2)
            pen = QPen(base) if isinstance(base, QPen) else item.pen()
            if idx == sel_level:
                pen.setColor(self._col["highlight"])
            item.setPen(pen)

    def _level_tip(self, x) -> str:
        if x.fields.get("capture"):
            return (f"Einfangzustand {x.energy_kev:g} keV (Neutronenseparationsenergie)\n"
                    f"{x.fields.get('target')} + n, s-Wellen-Einfang: Jπ = {x.jp or '?'}")
        rows = [f"Niveau {x.energy_text} keV" + (f" ± {x.energy_kev_unc:g}" if x.energy_kev_unc else "")]
        if x.jp:
            rows.append(f"Jπ = {x.jp}")
        hl = short_hl(x)
        if hl:
            rows.append(f"T½ = {hl}" if not x.stable else "stabil")
        if x.state:
            rows.append(f"= {x.state} (nuclides.json)")
        if x.decays:
            rows.append("Zerfall: " + ", ".join(f"{m} {p:g} %" if p is not None else m for m, p in x.decays))
        if x.energy_shift:
            rows.append(f"Energie über unbekanntem Niveau {x.energy_shift}")
        return "\n".join(rows)

    def _transition_tip(self, t: Transition) -> str:
        rows = [f"γ {t.energy_kev:g} keV" + (f" ± {t.gamma.energy_kev_unc:g}" if t.gamma and t.gamma.energy_kev_unc else ""),
                f"{t.start.energy_text} → {t.end.energy_text} keV"]
        if t.intensity is not None and self.data and self.data.capture:
            sig = t.line.sigma_partial_b
            rows.append(f"{fmt_pct(t.intensity)} pro Einfang" + (f", σγ = {sig:.4g} b (elementar)" if sig else "")
                        + f" ({t.line.source}" + (", primär)" if t.line.fields.get("primary") else ")"))
        elif t.intensity is not None:
            rows.append(f"{fmt_pct(t.intensity)} pro Zerfall ({t.line.source}, {t.line.energy_kev:g} keV)")
        if t.relative_intensity is not None:
            rows.append(f"relativ {t.relative_intensity:g} (stärkster aus dem Niveau = 100)")
        if t.multipolarity:
            rows.append(f"Multipolarität {t.multipolarity}" + (f", δ = {t.gamma.mixing_ratio:g}" if t.gamma and
                                                             t.gamma.mixing_ratio is not None else ""))
        if t.gamma and t.gamma.conversion_coeff is not None:
            rows.append(f"α = {t.gamma.conversion_coeff:.3g}")
        if self.data and self.data.parent and not t.placed:
            rows.append("im Zerfall nicht als Linie zugeordnet (gestrichelt)")
        return "\n".join(rows)

    def _show_info(self) -> None:
        sc = self.data
        if sc is None:
            self.info.setHtml("")
            return
        parts = [f"<h3>{self._title()}</h3>"]
        if self.selected:
            kind, obj = self.selected
            if kind == "level" and obj in self.level_by_index:
                lv = self.level_by_index[obj]
                parts.append("<p>" + self._level_tip(lv).replace("\n", "<br>") + "</p>")
                outs = [t for t in sc.transitions if t.start.index == obj]
                ins = [t for t in sc.transitions if t.end.index == obj]
                if outs:
                    parts.append("<p><b>Abregung:</b><br>" + "<br>".join(self._t_line(t) for t in outs) + "</p>")
                if ins:
                    parts.append("<p><b>Gefüttert von:</b><br>" + "<br>".join(self._t_line(t) for t in ins) + "</p>")
                if lv.state and self.db.has_nuclide(lv.state):
                    parts.append(f'<p><a href="open:{lv.state}">{lv.state} öffnen</a></p>')
            elif kind == "transition":
                parts.append("<p>" + self._transition_tip(obj).replace("\n", "<br>") + "</p>")
                casc = [t for i, t in enumerate(sc.transitions) if i in self.highlighted() and t is not obj]
                if casc:
                    parts.append("<p><b>In Kaskade:</b><br>" + "<br>".join(
                        self._t_line(t) + f" · Σ {fmt_e(t.energy_kev + obj.energy_kev)}" for t in casc
                        if t.start.index == obj.end.index or t.end.index == obj.start.index) + "</p>")
                parts.append(f'<p><a href="cascade:{obj.energy_kev}">Nur Kaskaden durch diese Linie</a></p>')
        else:
            parts.append(f"<p>{len(sc.levels)} von {sc.total_levels} Niveaus, {len(sc.transitions)} Übergänge."
                         " Klick auf ein Niveau oder einen Pfeil hebt Wege hervor, Rechtsklick filtert.</p>")
        if sc.unplaced:
            top = sorted(sc.unplaced, key=lambda x: -(getattr(x, "intensity", None) or x.fields.get("per_capture")
                                                       or getattr(x, "sigma_partial_b", None) or 0))[:8]
            parts.append("<p><b>Linien ohne Niveau</b> (nicht oder mehrdeutig zugeordnet):<br>" + "<br>".join(
                f"{x.energy_kev:g} keV {self._line_strength(x)} ({x.source})" for x in top)
                + (f"<br>… und {len(sc.unplaced) - len(top)} weitere" if len(sc.unplaced) > len(top) else "") + "</p>")
        link = theme.color("link", self)
        self.info.document().setDefaultStyleSheet(f"a {{ color: {link}; }}")
        self.info.setHtml("".join(parts))

    @staticmethod
    def _line_strength(x) -> str:
        if getattr(x, "intensity", None) is not None:
            return fmt_pct(x.intensity)
        sig = getattr(x, "sigma_partial_b", None)
        return f"σγ {sig:.3g} b" if sig else ""

    def _t_line(self, t: Transition) -> str:
        i = fmt_pct(t.intensity) if t.intensity is not None else (
            f"rel. {t.relative_intensity:g}" if t.relative_intensity is not None else "")
        return f"{fmt_e(t.energy_kev)} keV ({t.start.energy_text} → {t.end.energy_text}) {i} {t.multipolarity or ''}"

    def _link(self, url) -> None:
        s = url.toString()
        if s.startswith("open:"):
            self.nuclide_activated.emit(s[5:])
        elif s.startswith("cascade:"):
            self.set_cascade_filter(float(s[8:]))

    def _update_note(self) -> None:
        sc = self.data
        bits = []
        if sc is not None and sc.hidden_levels:
            bits.append(f"{sc.hidden_levels} höhere Niveaus ausgeblendet (max. Niveaus oder Energie „bis“ ändern).")
        if self._feed_shifted:
            bits.append("Anteile an der Fütterung verschoben, ihre Reihenfolge entspricht den Niveaus "
                        "(ausblenden: „Anteile an der Fütterung“).")
        if self.db.disabled_sources:
            bits.append("Abgeschaltete Quellen: " + ", ".join(self.db.disabled_sources))
        if sc is not None and sc.capture:
            bits.append("Quelle: EGAF (Budapester Reaktor, IAEA/LBNL; nur lokal), Spin/Parität und T½ aus ENSDF. "
                        "Intensität pro Einfang eines thermischen Neutrons.")
        else:
            bits.append("Quelle: ENSDF über die IAEA LiveChart (nur lokal). Gestrichelt: im Zerfall nicht beobachtet.")
        self.note.setText(" ".join(bits))

    def context_menu(self, item: QGraphicsItem | None, pos) -> None:
        menu = QMenu(self)
        if item is not None and item.data(0) == "level":
            idx = item.data(1)
            lv = self.level_by_index.get(idx)
            e = lv.energy_text if lv else "?"
            menu.addAction(f"Nur Übergänge von {e} keV", lambda: self.set_level_filter(idx, "from"))
            menu.addAction(f"Nur Übergänge zu {e} keV", lambda: self.set_level_filter(idx, "to"))
            menu.addAction(f"Übergänge von und zu {e} keV", lambda: self.set_level_filter(idx, "both"))
            if lv is not None and lv.state:
                menu.addSeparator()
                menu.addAction(f"{lv.state} öffnen", lambda: self.nuclide_activated.emit(lv.state))
        elif item is not None and item.data(0) == "transition":
            t = self.data.transitions[item.data(1)]
            menu.addAction(f"Nur Kaskaden durch {fmt_e(t.energy_kev)} keV", lambda: self.set_cascade_filter(t.energy_kev))
        if self.parent_name:
            menu.addAction(f"Linien von {self.parent_name} in der Peak-Suche",
                           lambda: self.lines_requested.emit(self.parent_name))
        if not menu.isEmpty():
            menu.addSeparator()
        if self.data is not None and self.data.feedings:
            a = menu.addAction("Anteile an der Fütterung zeigen", self.feed_labels.toggle)
            a.setCheckable(True)
            a.setChecked(self.feed_labels.isChecked())
        menu.addAction("Filter zurücksetzen", self.reset_filters)
        menu.exec(pos)
        menu.deleteLater()

    # ------------------------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------------------------
    def export(self, path: str | Path | None = None) -> Path | None:
        if self.data is None:
            return None
        if path is None:
            base = (self.data.parent or self.data.nucleus).replace("/", "_")
            path = ask_save_path(self, "Niveauschema exportieren", f"niveauschema-{base}.svg",
                                 "SVG (*.svg);;PNG (*.png);;CSV (*.csv)", (".svg", ".png", ".csv"))
            if path is None:
                return None
        path = Path(path)
        try:
            if path.suffix.lower() == ".csv":
                with path.open("w", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh, delimiter=";")
                    w.writerow([f"# {self._title()}; Quelle ENSDF-LEVELS (nicht weitergeben)"])
                    w.writerows(self.data.rows())
            else:
                if not path.suffix:
                    path = path.with_suffix(".svg")
                try:
                    with theme.exporting():          # Export hell, außer „Grafiken immer dunkel“
                        self.render()
                        export_scene(self.scene, path, scheme(self)["background"], title=self._title())
                finally:
                    self.render()                    # auch nach einem Fehler wieder in Anzeigefarben
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Export", str(e))
            return None
        self.message.emit(f"Gespeichert: {path}", 4000)
        return path
