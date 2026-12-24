"""Tab „Zerfallsreihen“: die vier natürlichen Reihen und jede andere Kette als festes Raster.

Spalten nach Z, Zeilen nach A: α geht nach unten links, β⁻ nach rechts. Die Daten kommen aus
:mod:`nucdb.series`, Zoom, Farben und Export aus :mod:`.graphics` (auch für das Niveauschema gedacht).
"""

from __future__ import annotations

import math
from html import escape
from pathlib import Path

from PySide6.QtCore import QEvent, QLineF, QPoint, QPointF, QRectF, QSettings, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFileDialog, QGraphicsItem, QGraphicsPathItem,
                               QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from .. import names, series, units
from . import i18n, theme
from ..db import NucDB, UnknownNuclideError
from ..plotting.data import decay_category
from ..series import MAIN, RARE, SUSPECTED, Branch, SeriesView
from .graphics import ZoomView, decay_color, export_scene, scheme, text_on

CELL_W, CELL_H = 156, 130         # Rasterzelle: Lücken für Beschriftungen (β⁻ waagrecht, α in der Zeilenlücke)
TILE_W, TILE_H = 112, 80          # Kachel (bei Isomer und Grundzustand geteilt)
SPLIT_GAP = 14                    # Lücke zwischen Isomer und Grundzustand (IT-Pfeil)
CORNER = 10                       # α-Pfeile beginnen und enden so weit innerhalb der Ecke
KIND, PAYLOAD = 0, 1              # QGraphicsItem.data()
DIM = 0.22                        # Deckkraft nicht hervorgehobener Teile
DEFAULT_SERIES = "U-238"
MARKER_LABEL = {series.CLUSTER: None, series.FISSION: "SF", series.DOUBLE_BETA: None, series.OTHER_SERIES: None}


def short_half_life(n) -> str:
    """T½ kurz für die Kachel: 4,46·10⁹ a, 163 µs, stabil."""
    if n.stable:
        return "stabil"
    t = n.half_life_s
    if t is None:
        return "T½ ?"
    s = units.format_time(t, "auto", None, digits=3, decimal_comma=i18n.comma())
    if "e" in s:
        num, rest = s.split("e", 1)
        exp, _sp, unit = rest.partition(" ")
        s = f"{num}·10{str(int(exp)).translate(series._SUP)} {unit}"
    return s


class ArrowItem(QGraphicsPathItem):
    """Pfeil mit breiterer Klickfläche als die Linie selbst."""

    def shape(self) -> QPainterPath:  # noqa: D401 (Qt)
        s = QPainterPathStroker()
        s.setWidth(max(10.0, self.pen().widthF() + 6))
        return s.createStroke(self.path())


class SeriesGraphicsView(ZoomView):
    """Ansicht mit Klick, Doppelklick, Rechtsklick und Pfeiltasten (an den Tab weitergereicht)."""

    def __init__(self, tab: SeriesTab):
        super().__init__(QGraphicsScene(tab), tab)
        self.tab = tab
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._press: QPoint | None = None

    def item_at(self, pos: QPoint) -> QGraphicsItem | None:
        for it in self.items(pos):
            while it is not None and it.data(KIND) is None:
                it = it.parentItem()
            if it is not None and it.isVisible():
                return it
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt)
        self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().mouseReleaseEvent(event)
        pos = event.position().toPoint()
        if (event.button() == Qt.MouseButton.LeftButton and self._press is not None
                and (pos - self._press).manhattanLength() < 5):
            self.tab.clicked(self.item_at(pos))
        self._press = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt)
        it = self.item_at(event.position().toPoint())
        if it is not None and it.data(KIND) == "tile":
            self.tab.nuclide_activated.emit(it.data(PAYLOAD))
        else:
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt)
        it = self.item_at(event.pos())
        if it is not None and it.data(KIND) == "tile":
            self.tab.select(it.data(PAYLOAD))
            self.tab.context_requested.emit(it.data(PAYLOAD), event.globalPos())

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt)
        k = event.key()
        step = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1),
                Qt.Key.Key_Down: (0, 1)}.get(k)
        if step is not None:
            self.tab.move(*step)
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.tab.current_nuclide():
            self.tab.nuclide_activated.emit(self.tab.current_nuclide())
        else:
            super().keyPressEvent(event)


class SeriesTab(QWidget):
    nuclide_selected = Signal(str)            # Klick auf eine Kachel (Auswahl gilt für alle Tabs)
    nuclide_activated = Signal(str)           # Doppelklick oder Eingabe: Nuklid im Tab „Nuklide“ öffnen
    context_requested = Signal(str, QPoint)   # Rechtsklick auf eine Kachel
    current_changed = Signal()
    message = Signal(str, int)

    #: gemerkte Häkchen (Schlüssel in den Einstellungen → Vorgabe)
    SETTINGS_SHOW = {"show_rare": ("series/show_rare", True), "show_suspected": ("series/show_suspected", False),
                     "show_historic": ("series/show_historic", False)}

    @staticmethod
    def settings() -> QSettings:
        return QSettings("NucOffice", "NucDB")

    def __init__(self, db: NucDB, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.data: SeriesView | None = None
        self.root = DEFAULT_SERIES
        self.selected: tuple[str, object] | None = None     # ("tile", Name) | ("branch", Branch)
        self._dirty = True
        self.tiles: dict[str, QGraphicsRectItem] = {}
        self.arrows: list[tuple[Branch, ArrowItem]] = []
        self.markers: list[tuple[Branch, QGraphicsItem]] = []
        self._temp: list[QGraphicsItem] = []
        lay = QVBoxLayout(self)
        lay.addLayout(self._build_top())
        split = QSplitter()
        self.view = SeriesGraphicsView(self)
        self.scene = self.view.scene()
        split.addWidget(self.view)
        self.info = QTextBrowser()
        self.info.setOpenLinks(False)
        self.info.anchorClicked.connect(lambda url: self.select(url.toString()))
        self.info.setMinimumWidth(260)
        split.addWidget(self.info)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 320])
        lay.addWidget(split, 1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.note)

    # ------------------------------------------------------------------------------------
    # Aufbau
    # ------------------------------------------------------------------------------------
    def _build_top(self) -> QVBoxLayout:
        outer = QVBoxLayout()
        row = QHBoxLayout()
        self.series_buttons = QButtonGroup(self)
        self.series_buttons.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for s in series.SERIES_INFO:
            b = QPushButton(f"{s.label.removesuffix('-Reihe')} ({s.a_text})")
            b.setCheckable(True)
            b.setToolTip(f"{s.label}: {s.root} → {s.end}" + (f"\n{s.note}" if s.note else ""))
            b.clicked.connect(lambda _c=False, r=s.root: self.show_chain(r))
            self.series_buttons.addButton(b)
            self.buttons[s.root] = b
            row.addWidget(b)
        row.addSpacing(16)
        row.addWidget(QLabel("Kette ab:"))
        self.chain_edit = QLineEdit()
        self.chain_edit.setPlaceholderText("Nuklid, z. B. Rn-222, Cs-137, 99Mo")
        self.chain_edit.setClearButtonEnabled(True)
        self.chain_edit.setMaximumWidth(240)
        self.chain_edit.returnPressed.connect(self._chain_entered)
        row.addWidget(self.chain_edit)
        b = QPushButton("Zeigen")
        b.clicked.connect(self._chain_entered)
        row.addWidget(b)
        row.addStretch()
        outer.addLayout(row)
        row = QHBoxLayout()
        self.show_rare = QCheckBox("Seltene Wege")
        self.show_rare.setToolTip("Nachgewiesene Zweige, die nur eine andere Quelle nennt (violett, gestrichelt)")
        self.show_suspected = QCheckBox("Vermutete Wege")
        self.show_suspected.setToolTip("Zweige ohne bekannten Anteil, z. B. 2β⁻ von Th-232 (grau, gepunktet)")
        self.show_historic = QCheckBox("Historische Namen")
        self.show_historic.setToolTip("RaA, ThC″, AcB … (nur Thorium-, Uran-Radium- und Uran-Actinium-Reihe)")
        st = self.settings()
        for attr, (key, default) in self.SETTINGS_SHOW.items():
            cb = getattr(self, attr)
            cb.setChecked(st.value(key, default, type=bool))
            cb.toggled.connect(lambda on, k=key: self._show_toggled(k, on))
            row.addWidget(cb)
        row.addStretch()
        self.btn_fit = QPushButton("Einpassen")
        self.btn_fit.setToolTip("Ganze Reihe zeigen (Zoom mit dem Mausrad, Verschieben durch Ziehen)")
        self.btn_fit.clicked.connect(lambda: self.view.fit())
        self.btn_export = QPushButton("Exportieren …")
        self.btn_export.setToolTip("Als SVG oder PNG speichern")
        self.btn_export.clicked.connect(lambda: self.export())
        row.addWidget(self.btn_fit)
        row.addWidget(self.btn_export)
        outer.addLayout(row)
        return outer

    # ------------------------------------------------------------------------------------
    # Steuerung von außen
    # ------------------------------------------------------------------------------------
    def reload(self, db: NucDB | None = None) -> None:
        """Nach dem Neuladen der Datenbank oder einer anderen Quellenwahl; gezeichnet wird erst beim Zeigen."""
        if db is not None:
            self.db = db
        self._dirty = True
        if self.isVisible():
            self.rebuild()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().showEvent(event)
        if self._dirty:
            self.rebuild(fit=self.data is None)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt)
        if event.type() == QEvent.Type.PaletteChange and self.data is not None:
            self.render()                                    # Hell/Dunkel gewechselt
        super().changeEvent(event)

    def show_chain(self, root: str, select: str | None = None) -> bool:
        """Reihe bzw. Kette ab ``root`` zeigen; ``select`` dort auswählen."""
        try:
            root = names.normalize(root)
        except (names.NuclideNameError, ValueError):
            self.message.emit(f"Unbekanntes Nuklid: {root}", 8000)
            return False
        if not self.db.has_nuclide(root):
            self.message.emit(f"{root} steht nicht in der Datenbank", 8000)
            return False
        self.root = root
        self.selected = ("tile", select) if select else None
        self.rebuild(fit=True)
        return True

    def show_for(self, name: str) -> None:
        """„In Zerfallsreihe zeigen“: Reihe, zu der das Nuklid gehört, sonst seine eigene Kette."""
        name = names.normalize(name)
        s = series.containing(self.db, name)
        self.show_chain(s.root if s else name, select=name)

    def sync(self, name: str) -> None:
        """Von außen gewähltes Nuklid übernehmen, wenn es in der gezeigten Reihe steht (ohne Signal)."""
        if self._dirty:
            self.rebuild(fit=True)
        if name in self.tiles and self.current_nuclide() != name:
            self.selected = ("tile", name)
            self._apply_selection()
            self.view.ensureVisible(self.tiles[name], 40, 40)
            self.current_changed.emit()

    def current_nuclide(self) -> str | None:
        if self.selected and self.selected[0] == "tile":
            return self.selected[1]
        return None

    def _chain_entered(self) -> None:
        text = self.chain_edit.text().strip()
        if text:
            self.show_chain(text)

    # ------------------------------------------------------------------------------------
    # Daten und Zeichnen
    # ------------------------------------------------------------------------------------
    def rebuild(self, fit: bool = False) -> None:
        self._dirty = False
        if not self.db.has_nuclide(self.root):
            root = next((s.root for s in series.SERIES_INFO if self.db.has_nuclide(s.root)), None)
            if root is None:
                self.data = None
                self.scene.clear()
                self.tiles, self.arrows, self.markers, self._temp = {}, [], [], []
                self.note.setText("Die Datenbank enthält keine der vier Zerfallsreihen. "
                                  "Über „Kette ab“ lässt sich jede andere Kette zeigen.")
                self.info.clear()
                return
            self.root, fit = root, True
        try:
            self.data = series.build(self.db, self.root)
        except UnknownNuclideError as e:
            self.message.emit(str(e), 8000)
            return
        b = self.buttons.get(self.root)
        self.series_buttons.setExclusive(False)
        for btn in self.buttons.values():
            btn.setChecked(btn is b)
        self.series_buttons.setExclusive(True)
        if self.data.info is None:
            self.chain_edit.setText(self.root)
        if self.selected and self.selected[0] == "tile" and self.selected[1] not in self.data.places:
            self.selected = None
        if self.selected and self.selected[0] == "branch":
            self.selected = None
        self.render()
        if fit:
            self.view.fit()
        if self.current_nuclide() in self.tiles:
            self.view.centerOn(self.tiles[self.current_nuclide()])

    def visible_tiers(self) -> tuple[str, ...]:
        return (MAIN,) + ((RARE,) if self.show_rare.isChecked() else ()) + (
            (SUSPECTED,) if self.show_suspected.isChecked() else ())

    def tile_rect(self, name: str) -> QRectF:
        c, r, i, k = self.data.places[name]
        h = (TILE_H - (k - 1) * SPLIT_GAP) / k
        x = c * CELL_W + (CELL_W - TILE_W) / 2
        y = r * CELL_H + (CELL_H - TILE_H) / 2 + i * (h + SPLIT_GAP)
        return QRectF(x, y, TILE_W, h)

    def _show_toggled(self, key: str, on: bool) -> None:
        self.settings().setValue(key, on)
        self.render()

    def render(self) -> None:
        """Szene aus ``self.data`` neu zeichnen (Stufen, Namen und Farben wie eingestellt)."""
        self.scene.clear()
        self.tiles, self.arrows, self.markers, self._temp = {}, [], [], []
        data = self.data
        if data is None:
            return
        col = scheme(self)
        self.scene.setBackgroundBrush(col["background"])
        tiers = self.visible_tiers()
        shown = {n for n in data.nuclides if data.tier_of[n] in tiers}
        for n in data.nuclides:
            if n in shown:
                self._add_tile(n, col)
        for b in data.branches:
            if b.tier not in tiers or b.parent not in shown:
                continue
            if b.followed and b.daughter in shown:
                self._add_arrow(b, col)
        for n in shown:
            marks = [b for b in data.out(n, tiers) if not b.followed or b.daughter not in data.places]
            for i, b in enumerate(marks):
                self._add_marker(b, i, col)
        self._update_note()
        if self.selected and self.selected[0] == "tile" and self.selected[1] not in self.tiles:
            self.selected = None                    # Kachel ausgeblendet (Stufe abgewählt)
            self.current_changed.emit()
        self._apply_selection()

    def _main_category(self, name: str) -> str:
        n = self.db.nuclide(name)
        if n.stable:
            return "stabil"
        out = [b for b in self.data.out(name, (MAIN,))] or self.data.out(name)
        if not out:
            return "unbekannt"
        return decay_category(max(out, key=lambda b: b.branching or 0.0).mode)

    def _add_tile(self, name: str, col: dict) -> None:
        data = self.data
        n = self.db.nuclide(name)
        rect = self.tile_rect(name)
        fill = decay_color(self._main_category(name))
        item = QGraphicsRectItem(rect)
        item.setData(KIND, "tile")
        item.setData(PAYLOAD, name)
        tier = data.tier_of[name]
        end = name in data.stable or name in data.practically_stable
        pen = QPen(col["tile_border"], 3.0 if end else 1.2)
        if name in data.open_ends:
            pen = QPen(col["error"], 2.0, Qt.PenStyle.DashLine)
        elif tier == RARE:
            pen.setStyle(Qt.PenStyle.DashLine)
        elif tier == SUSPECTED:
            pen.setStyle(Qt.PenStyle.DotLine)
        if name in data.practically_stable:
            pen.setStyle(Qt.PenStyle.DashLine)
        item.setPen(pen)
        if tier != MAIN:
            fill = QColor(fill)
            fill.setAlphaF(0.55)
        item.setBrush(QBrush(fill))
        item.setZValue(1)
        item.setToolTip(self._tile_tip(name))
        self.scene.addItem(item)
        fg = text_on(fill) if tier == MAIN else col["text"]
        title = name
        hist = series.HISTORICAL.get(name) if self.show_historic.isChecked() else None
        small = rect.height() < 50
        lines = [title + (f" · {hist}" if hist and small else ""), short_half_life(n)]
        if hist and not small:
            lines.insert(1, hist)
        if name in data.practically_stable and not small:
            lines.append("praktisch stabil")
        if name in data.open_ends:
            lines[-1] = "Zerfall ?"
        self._add_lines(item, rect, lines, fg)
        self.tiles[name] = item

    def _add_lines(self, parent: QGraphicsItem, rect: QRectF, lines: list[str], color: QColor) -> None:
        fonts = []
        for i, _t in enumerate(lines):
            f = QFont(self.font())
            f.setPointSizeF(9.5 if i == 0 else 8.0)
            f.setBold(i == 0)
            fonts.append(f)
        items = []
        for t, f in zip(lines, fonts):
            it = QGraphicsSimpleTextItem(t, parent)
            it.setFont(f)
            it.setBrush(color)
            items.append(it)
        total = sum(it.boundingRect().height() for it in items)
        scale = min(1.0, (rect.height() - 2) / total) if total else 1.0
        y = rect.top() + (rect.height() - total * scale) / 2
        for it in items:
            br = it.boundingRect()
            s = min(scale, (rect.width() - 6) / br.width()) if br.width() else scale
            it.setScale(s)
            it.setPos(rect.center().x() - br.width() * s / 2, y)
            y += br.height() * scale

    def _tile_tip(self, name: str) -> str:
        d = self.data
        n = self.db.nuclide(name)
        parts = [f"{name}: T½ = {n.format_half_life(decimal_comma=i18n.comma())}"]
        if name in d.open_ends:
            parts.append(d.open_ends[name])
        if name in d.practically_stable:
            parts.append("praktisch stabil (T½ ≥ 10¹⁵ a), die Kette läuft trotzdem weiter")
        if d.tier_of[name] != MAIN:
            parts.append(f"nur über {series.TIER_TEXT[d.tier_of[name]]}e erreichbar".replace("weg", "Weg"))
        parts.append("Klick: Wege hervorheben · Doppelklick: öffnen · Rechtsklick: Menü")
        return "\n".join(parts)

    @staticmethod
    def endpoints(r1: QRectF, r2: QRectF) -> tuple[QPointF, QPointF, str]:
        """Anfang und Ende eines Pfeils von ``r1`` nach ``r2`` und seine Richtung (h, v, d).

        Nebeneinander (β⁻, EC): waagrecht auf Höhe der kleineren Kachel. Übereinander (IT): senkrecht.
        Sonst (α): von der Ecke zur Ecke, damit der Pfeil in der Lücke zwischen den Zeilen läuft.
        """
        g = 2.0
        small = r1 if r1.height() <= r2.height() else r2
        y = small.center().y()
        if r1.top() - 0.5 <= y <= r1.bottom() + 0.5 and r2.top() - 0.5 <= y <= r2.bottom() + 0.5:
            if r2.left() > r1.right():
                return QPointF(r1.right() + g, y), QPointF(r2.left() - g, y), "h"
            return QPointF(r1.left() - g, y), QPointF(r2.right() + g, y), "h"
        if abs(r1.left() - r2.left()) < 0.5:
            x = r1.left() + 2 * CORNER
            if r2.top() > r1.bottom():
                return QPointF(x, r1.bottom() + g), QPointF(x, r2.top() - g), "v"
            return QPointF(x, r1.top() - g), QPointF(x, r2.bottom() + g), "v"
        left = r2.center().x() < r1.center().x()
        down = r2.center().y() > r1.center().y()
        p1 = QPointF(r1.left() + CORNER if left else r1.right() - CORNER, r1.bottom() + g if down else r1.top() - g)
        p2 = QPointF(r2.right() - CORNER if left else r2.left() + CORNER, r2.top() - g if down else r2.bottom() + g)
        return p1, p2, "d"

    def _label(self, parent: QGraphicsItem, lines: list[str], color: QColor, bg: QColor, anchor: QPointF,
               align: str) -> None:
        """Beschriftung mit halbdurchsichtigem Hintergrund; ``align``: above, right, center."""
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        items = []
        for text in lines:
            it = QGraphicsSimpleTextItem(text)
            it.setFont(f)
            it.setBrush(color)
            items.append(it)
        w = max(it.boundingRect().width() for it in items)
        h = sum(it.boundingRect().height() for it in items)
        if align == "above":
            x, y = anchor.x() - w / 2, anchor.y() - h - 3
        elif align == "right":
            x, y = anchor.x() + 5, anchor.y() - h / 2
        else:
            x, y = anchor.x() - w / 2, anchor.y() - h / 2
        box = QGraphicsRectItem(QRectF(x - 2, y, w + 4, h), parent)
        c = QColor(bg)
        c.setAlphaF(0.85)
        box.setBrush(c)
        box.setPen(QPen(Qt.PenStyle.NoPen))
        for it in items:
            it.setParentItem(box)
            it.setPos(x + (w - it.boundingRect().width()) / 2, y)
            y += it.boundingRect().height()

    def _pen_for(self, b: Branch, col: dict) -> QPen:
        if b.tier == MAIN:
            color = col["line"]
        else:
            color = col["rare"] if b.tier == RARE else col["suspected"]
        frac = b.branching or 0.0
        width = 1.0 + 2.5 * max(0.0, min(1.0, (math.log10(frac) + 3) / 3)) if frac > 0 else 1.0
        pen = QPen(color, width)
        if b.tier == SUSPECTED:
            pen.setStyle(Qt.PenStyle.DotLine)
        elif b.tier == RARE or b.very_rare or frac < 0.01:
            pen.setStyle(Qt.PenStyle.DashLine)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        return pen

    def _add_arrow(self, b: Branch, col: dict, *, temporary: bool = False) -> ArrowItem:
        p1, p2, direction = self.endpoints(self.tile_rect(b.parent), self.tile_rect(b.daughter))
        pen = self._pen_for(b, col)
        if temporary:
            pen.setColor(col["highlight"])
        path = QPainterPath(p1)
        path.lineTo(p2)
        line = QLineF(p2, p1)
        size = 6 + pen.widthF()
        ang = math.radians(line.angle())
        head = QPolygonF([p2,
                          p2 + QPointF(math.cos(ang + 0.42) * size, -math.sin(ang + 0.42) * size),
                          p2 + QPointF(math.cos(ang - 0.42) * size, -math.sin(ang - 0.42) * size)])
        path.addPolygon(head)
        path.closeSubpath()
        item = ArrowItem(path)
        item.setPen(pen)
        item.setBrush(QBrush(pen.color()))
        item.setData(KIND, "branch")
        item.setData(PAYLOAD, b)
        item.setZValue(3 if temporary else 2)
        item.setToolTip(self._branch_tip(b))
        self.scene.addItem(item)
        lines = [series.mode_text(b.mode)]
        if b.very_rare or b.branching is None or b.branching < 0.9995:
            lines.append("sehr selten" if b.very_rare else b.branching_text())
        color = pen.color() if b.tier != MAIN else col["text"]
        mid = (p1 + p2) / 2
        if direction == "h":
            self._label(item, lines, color, col["background"], mid, "above")
        elif direction == "v":
            self._label(item, [" ".join(lines)], color, col["background"], mid, "right")
        else:
            self._label(item, [" ".join(lines)], color, col["background"], mid, "center")
        if temporary:
            self._temp.append(item)
        else:
            self.arrows.append((b, item))
        return item

    def _add_marker(self, b: Branch, index: int, col: dict) -> None:
        """Marke unten rechts an der Kachel für Cluster, Spaltung, 2β und Wege in andere Reihen."""
        tile = self.tiles[b.parent]
        rect = tile.rect()
        if index == 0:
            self._marker_x = rect.right() + 4
        text = MARKER_LABEL.get(b.marker) or series.mode_text(b.mode)
        if b.marker == series.OTHER_SERIES or (b.marker is None and b.daughter not in self.data.places):
            text += " ↗"
        f = QFont(self.font())
        f.setPointSizeF(6.8)
        t = QGraphicsSimpleTextItem(text)
        t.setFont(f)
        br = t.boundingRect()
        w, h = br.width() + 6, br.height() + 1
        x = self._marker_x - w
        self._marker_x = x - 2
        y = rect.bottom() - h / 2
        box = QGraphicsRectItem(QRectF(x, y, w, h))
        color = {MAIN: col["line"], RARE: col["rare"], SUSPECTED: col["suspected"]}[b.tier]
        box.setPen(QPen(color, 1.0, Qt.PenStyle.SolidLine if b.tier == MAIN else Qt.PenStyle.DashLine))
        box.setBrush(col["background"])
        box.setZValue(4)
        box.setData(KIND, "marker")
        box.setData(PAYLOAD, b)
        box.setToolTip(self._branch_tip(b))
        t.setParentItem(box)
        t.setBrush(color)
        t.setPos(x + 3, y)
        self.scene.addItem(box)
        self.markers.append((b, box))

    def _branch_tip(self, b: Branch) -> str:
        to = b.target_text
        lines = [f"{b.parent} → {to}: {series.mode_text(b.mode)}, Anteil {b.branching_text()}",
                 f"{series.TIER_TEXT[b.tier]}, Quelle {b.source}"]
        if b.q_value_kev is not None:
            lines.append(i18n.decimal(f"Q = {b.q_value_kev:.6g} keV"))
        if b.marker:
            lines.append(series.MARKER_TEXT[b.marker] + " – die Kette wird hier nicht weiterverfolgt")
        return "\n".join(lines)

    def _update_note(self) -> None:
        d = self.data
        parts = []
        if d.info is not None:
            parts.append(f"<b>{d.info.label}</b> ({d.info.a_text}): {d.root} → {d.info.end}, "
                         f"{len(d.members())} Nuklide über Hauptwege.")
            if d.info.note:
                parts.append(escape(d.info.note))
        else:
            ends = ", ".join(d.ends()) or "—"
            parts.append(f"<b>Kette ab {d.root}</b>: {len(d.members())} Nuklide über Hauptwege, Endprodukte {ends}.")
        for n, why in d.open_ends.items():
            parts.append(f"<span style='color:{scheme(self)['error'].name()}'>Endet offen bei {n}: {escape(why)}</span>")
        if d.unknown:
            parts.append("Fehlen in der Datenbank: " + ", ".join(d.unknown))
        if self.db.disabled_sources:
            parts.append("Abgeschaltete Quellen: " + ", ".join(self.db.disabled_sources))
        self.note.setText(" ".join(parts))

    # ------------------------------------------------------------------------------------
    # Auswahl
    # ------------------------------------------------------------------------------------
    def clicked(self, item: QGraphicsItem | None) -> None:
        if item is None:
            self.selected = None
        elif item.data(KIND) == "tile":
            self.select(item.data(PAYLOAD))
            return
        else:
            self.selected = ("branch", item.data(PAYLOAD))
        self._apply_selection()
        self.current_changed.emit()

    def select(self, name: str) -> None:
        """Kachel auswählen (auch von außen und über Verweise im Infofeld)."""
        if self.data is None or name not in self.tiles:
            return
        changed = self.current_nuclide() != name
        self.selected = ("tile", name)
        self._apply_selection()
        self.view.ensureVisible(self.tiles[name], 40, 40)
        self.current_changed.emit()
        if changed:
            self.nuclide_selected.emit(name)

    def move(self, dx: int, dy: int) -> None:
        """Pfeiltasten: entlang eines sichtbaren Zerfallswegs zur Kachel in dieser Richtung."""
        cur = self.current_nuclide()
        if cur is None:
            if self.data is not None and self.data.root in self.tiles:
                self.select(self.data.root)
            return
        c = self.tile_rect(cur).center()
        tiers = self.visible_tiers()
        cand = {b.daughter for b in self.data.out(cur, tiers) if b.followed} | {
            b.parent for b in self.data.into(cur, tiers)}
        best, score = None, 0.3
        for n in cand:
            if n not in self.tiles:
                continue
            v = self.tile_rect(n).center() - c
            length = math.hypot(v.x(), v.y())
            s = (v.x() * dx + v.y() * dy) / length if length else 0
            if s > score:
                best, score = n, s
        if best:
            self.select(best)

    def _apply_selection(self) -> None:
        for it in self._temp:
            self.scene.removeItem(it)
        self._temp = []
        d = self.data
        if d is None:
            return
        sel = self.selected
        col = scheme(self)
        tiers = self.visible_tiers()
        if sel is None:
            hot = set(self.tiles)
            hot_branches = None
        elif sel[0] == "tile":
            name = sel[1]
            up, down = d.upstream(name, tiers), d.downstream(name, tiers)
            hot = up | down | {name}
            hot_branches = {id(b) for b, _i in self.arrows
                            if (b.daughter in up | {name} and b.parent in up)
                            or (b.parent in down | {name} and b.daughter in down)}
        else:
            b = sel[1]
            hot = {b.parent} | ({b.daughter} if b.daughter in self.tiles else set())
            hot_branches = {id(x) for x, _i in self.arrows if x is b}
            if b.daughter in self.tiles and not any(x is b for x, _i in self.arrows):
                self._add_arrow(b, col, temporary=True)       # Marke: Pfeil erst beim Auswählen
        for n, item in self.tiles.items():
            item.setOpacity(1.0 if n in hot else DIM)
            pen = item.pen()
            if sel is not None and sel[0] == "tile" and n == sel[1]:
                frame = QGraphicsRectItem(item.rect().adjusted(-4, -4, 4, 4))
                frame.setPen(QPen(col["highlight"], 3))
                frame.setZValue(5)
                self.scene.addItem(frame)
                self._temp.append(frame)
            item.setPen(pen)
        for b, item in self.arrows:
            on = hot_branches is None or id(b) in hot_branches
            item.setOpacity(1.0 if on else DIM)
        for b, item in self.markers:
            item.setOpacity(1.0 if sel is None or b.parent in hot else DIM)
            if sel is not None and sel[0] == "branch" and b is sel[1]:
                frame = QGraphicsRectItem(item.rect().adjusted(-2, -2, 2, 2))
                frame.setPen(QPen(col["highlight"], 2))
                frame.setZValue(5)
                self.scene.addItem(frame)
                self._temp.append(frame)
        self.info.setHtml(self._info_html())

    # ------------------------------------------------------------------------------------
    # Infofeld
    # ------------------------------------------------------------------------------------
    def _info_html(self) -> str:
        sel = self.selected
        if sel is None:
            return ("<p>Klick auf ein Nuklid hebt alle Wege von der Mutter dorthin und weiter zum Ende hervor. "
                    "Klick auf einen Pfeil oder eine Marke zeigt den Zerfallsweg.</p>"
                    "<p>Doppelklick öffnet das Nuklid, Rechtsklick zeigt weitere Ziele. Pfeiltasten folgen den "
                    "Zerfallswegen, Eingabe öffnet.</p>" + self._legend_html())
        if sel[0] == "tile":
            return self._nuclide_html(sel[1])
        return self._branch_html(sel[1])

    def _legend_html(self) -> str:
        return ("<p><b>Linien:</b> durchgezogen = Hauptweg, gestrichelt = unter 1 % oder seltener Weg "
                "(violett, nur andere Quelle), gepunktet = vermuteter Weg. Strichstärke nach Anteil.<br>"
                "<b>Marken</b> an der Kachel: Cluster-Emission (¹⁴C …), Spaltung (SF), Doppel-Beta (2β⁻) und Wege "
                "in andere Reihen (↗) – ihnen folgt die Ansicht nicht.<br>"
                "<b>Rahmen:</b> dick = Endprodukt, gestrichelt = praktisch stabil, rot = Zerfall unbekannt.</p>")

    def _nuclide_html(self, name: str) -> str:
        d = self.data
        n = self.db.nuclide(name)
        hist = series.HISTORICAL.get(name)
        h = [f"<h3>{escape(name)}" + (f" <small>({escape(hist)})</small>" if hist else "") + "</h3>",
             f"<p>T½ = {escape(n.format_half_life(decimal_comma=i18n.comma()))}"
             + (f"<br>Zerfallsdaten: {escape(n.decay_source)}" if n.decay_source else "")
             + (f"<br><small>Zitat DDEP: {escape(str(cite))}</small>"
                if n.decay_source == "DDEP" and (cite := n.fields.get("ddep_citation")) else "") + "</p>"]
        if d.tier_of[name] != MAIN:
            h.append(f"<p><i>Nur über {series.TIER_TEXT[d.tier_of[name]].replace('weg', 'Wege')} erreichbar.</i></p>")
        elif name != d.root:
            f = d.fractions.get(name, 0.0)
            h.append(f"<p>Anteil der Zerfälle von {escape(d.root)}, der über {escape(name)} läuft: "
                     f"<b>{escape(series.format_fraction(f)) if f else 'sehr gering'}</b></p>")
        if name in d.open_ends:
            h.append(f"<p style='color:{scheme(self)['error'].name()}'>{escape(d.open_ends[name])}</p>")
        if name in d.practically_stable:
            h.append("<p>Praktisch stabil (T½ ≥ 10¹⁵ a); die Kette läuft trotzdem weiter.</p>")
        out = d.out(name, self.visible_tiers())
        link = theme.color("link", self)
        if out:
            rows = "".join(
                f"<tr><td>{escape(series.mode_text(b.mode))}</td><td>→ "
                + (f"<a href='{escape(b.daughter)}' style='color:{link}'>{escape(b.daughter)}</a>" if b.daughter in self.tiles
                   else escape(b.target_text))
                + f"</td><td>{escape(b.branching_text())}</td><td>{escape(b.source)}"
                + ("" if b.tier == MAIN else f", {series.TIER_TEXT[b.tier]}") + "</td></tr>" for b in out)
            h.append(f"<p><b>Zerfallswege</b></p><table cellpadding='2'>{rows}</table>")
        lines = []
        for kind, label in (("gamma", "γ"), ("alpha", "α")):
            em = self.db.gammas(name, radiation="G") if kind == "gamma" else self.db.alphas(name)
            em = sorted((x for x in em if x.intensity), key=lambda x: -x.intensity)[:5]
            for x in em:
                lines.append(i18n.decimal(f"<tr><td>{label}</td><td align='right'>{x.energy_kev:.2f} keV</td>"
                                          f"<td align='right'>{100 * x.intensity:.3g} %</td></tr>"))
        if lines:
            h.append(f"<p><b>Stärkste Linien</b></p><table cellpadding='2'>{''.join(lines)}</table>")
        return "".join(h)

    def _branch_html(self, b: Branch) -> str:
        h = [f"<h3>{escape(b.parent)} → {escape(b.target_text)}</h3><table cellpadding='2'>"]
        rows = [("Zerfallsart", series.mode_text(b.mode)), ("Anteil", b.branching_text()),
                ("Q-Wert", "—" if b.q_value_kev is None else i18n.decimal(f"{b.q_value_kev:.6g} keV")),
                ("Quelle", b.source), ("Stufe", series.TIER_TEXT[b.tier])]
        h += [f"<tr><td>{k}:</td><td>{escape(str(v))}</td></tr>" for k, v in rows]
        h.append("</table>")
        if b.very_rare:
            h.append(f"<p>{escape(b.source)} nennt einen auf 0 gerundeten Anteil"
                     + (f"; {escape(b.other_value[1])} gibt {escape(series.format_fraction(b.other_value[0]))} an."
                        if b.other_value else ".") + "</p>")
        if b.marker:
            h.append(f"<p>{escape(series.MARKER_TEXT[b.marker])}: Die Ansicht folgt diesem Weg nicht, damit sich "
                     "die Reihen nicht vermischen.</p>")
        if b.tier == RARE:
            h.append("<p>Nur eine andere Quelle als die bevorzugte nennt diesen Weg. Er wird nicht zu den Hauptwegen "
                     "addiert.</p>")
        return "".join(h)

    # ------------------------------------------------------------------------------------
    def export(self, path: str | Path | None = None) -> Path | None:
        if self.data is None:
            return None
        title = self.data.info.label if self.data.info else f"Kette ab {self.data.root}"
        if path is None:
            path, _f = QFileDialog.getSaveFileName(self, "Zerfallsreihe exportieren", f"{title}.svg",
                                                   "SVG (*.svg);;PNG (*.png)")
            if not path:
                return None
            if Path(path).suffix.lower() not in (".svg", ".png"):
                path += ".svg"
        try:
            with theme.exporting():                  # Export hell, außer „Grafiken immer dunkel“
                self.render()
                out = export_scene(self.scene, path, scheme(self)["background"], title=title)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "NucDB", f"Export fehlgeschlagen:\n{e}")
            return None
        finally:
            self.render()
        self.message.emit(f"Gespeichert: {out}", 8000)
        return out
