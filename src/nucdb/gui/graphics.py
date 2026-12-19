"""Gemeinsame Teile für gezeichnete Ansichten (Zerfallsreihen, später Niveauschema).

Zoom mit dem Mausrad, „Einpassen“, Farben passend zu Hell und Dunkel, Export als SVG und PNG.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPalette
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView, QWidget

from . import theme

#: Farben nach Zerfallsart (dieselben wie in den Plots, :data:`nucdb.plotting.DECAY_CATEGORIES`)
from ..plotting.data import DECAY_CATEGORIES  # noqa: E402  (Standardbibliothek)

EXPORT_MARGIN = 20
ZOOM_STEP = 1.15
ZOOM_RANGE = (0.1, 8.0)


def is_dark(widget: QWidget) -> bool:
    """Grafik dunkel zeichnen (Einstellung *Ansicht → Farbschema*, beim Export das Export-Schema)."""
    return theme.plot_dark(widget)


def scheme(widget: QWidget) -> dict[str, QColor]:
    """Farben für Linien und Text aus der Palette des Widgets (Hell/Dunkel)."""
    dark = is_dark(widget)
    if theme.follows_palette():
        pal = widget.palette()
        base, text = pal.color(QPalette.ColorRole.Base), pal.color(QPalette.ColorRole.Text)
    else:                                        # fest hell/dunkel, unabhängig von der Oberfläche
        fixed = theme.DARK if dark else theme.LIGHT
        base, text = QColor(fixed["Base"]), QColor(fixed["Text"])
    return {
        "background": base,
        "text": text,
        "line": text,
        "muted": QColor("#8a8a8a") if dark else QColor("#7a7a7a"),
        "highlight": QColor("#ffb000") if dark else QColor("#d97800"),
        "rare": QColor("#c58af9") if dark else QColor("#7b3fb5"),
        "suspected": QColor("#9aa0a6") if dark else QColor("#80868b"),
        "error": QColor("#ff6b6b") if dark else QColor("#c62828"),
        "tile_border": QColor("#dddddd") if dark else QColor("#333333"),
    }


def decay_color(category: str) -> QColor:
    return QColor(DECAY_CATEGORIES.get(category, DECAY_CATEGORIES["unbekannt"]))


def text_on(color: QColor) -> QColor:
    """Schwarz oder Weiß, je nachdem, was auf ``color`` besser lesbar ist."""
    r, g, b = color.redF(), color.greenF(), color.blueF()
    return QColor("#000000") if 0.299 * r + 0.587 * g + 0.114 * b > 0.55 else QColor("#ffffff")


class ZoomView(QGraphicsView):
    """Ansicht mit Zoom (Mausrad, um den Mauszeiger), Verschieben per Ziehen und Einpassen."""

    def __init__(self, scene: QGraphicsScene, parent: QWidget | None = None):
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.BoundingRectViewportUpdate)

    def zoom(self) -> float:
        return self.transform().m11()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt)
        step = event.angleDelta().y()
        if not step:
            return super().wheelEvent(event)
        factor = ZOOM_STEP if step > 0 else 1 / ZOOM_STEP
        lo, hi = ZOOM_RANGE
        z = self.zoom()
        new = min(max(z * factor, lo), hi)
        if (z < lo and factor > 1) or (z > hi and factor < 1):
            new = z * factor                # zurück in den Bereich, auch nach „Einpassen“ außerhalb
        if new != z and z > 0:
            self.scale(new / z, new / z)
        event.accept()

    def fit(self) -> None:
        rect = self.scene().itemsBoundingRect().adjusted(-10, -10, 10, 10)
        if rect.isEmpty():
            return
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        if self.zoom() > 1.5:                                # kleine Ketten nicht riesig aufblasen
            self.resetTransform()
            self.scale(1.5, 1.5)
            self.centerOn(rect.center())


def export_rect(scene: QGraphicsScene) -> QRectF:
    return scene.itemsBoundingRect().adjusted(-EXPORT_MARGIN, -EXPORT_MARGIN, EXPORT_MARGIN, EXPORT_MARGIN)


def export_scene(scene: QGraphicsScene, path: str | Path, background: QColor, *, title: str = "",
                 scale: float = 2.0) -> Path:
    """Szene als SVG oder PNG speichern (nach Endung). PNG mit ``scale`` für scharfe Ausdrucke."""
    path = Path(path)
    rect = export_rect(scene)
    suffix = path.suffix.lower()
    if suffix == ".svg":
        from PySide6.QtSvg import QSvgGenerator
        gen = QSvgGenerator()
        gen.setFileName(str(path))
        gen.setSize(QSize(int(rect.width()), int(rect.height())))
        gen.setViewBox(QRectF(0, 0, rect.width(), rect.height()))
        gen.setTitle(title)
        gen.setDescription("NucDB")
        painter = QPainter(gen)
    elif suffix == ".png":
        img = QImage(int(rect.width() * scale), int(rect.height() * scale), QImage.Format.Format_ARGB32)
        img.fill(background)
        painter = QPainter(img)
    else:
        raise ValueError(f"Unbekanntes Format {path.suffix or '(ohne Endung)'}: .svg oder .png")
    try:
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        if suffix == ".svg":
            painter.fillRect(QRectF(0, 0, rect.width(), rect.height()), background)
            scene.render(painter, QRectF(0, 0, rect.width(), rect.height()), rect)
        else:
            scene.render(painter, QRectF(0, 0, img.width(), img.height()), rect)
    finally:
        painter.end()
    if suffix == ".png" and not img.save(str(path)):
        raise OSError(f"PNG ließ sich nicht schreiben: {path}")
    return path
