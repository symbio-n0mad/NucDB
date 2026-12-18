"""Farbschema der Oberfläche: System, Hell oder Dunkel (TOOL-SPEC 9), dazu die gemeinsame Farbpalette.

*System* lässt Stil und Palette des Systems unverändert. *Hell* und *Dunkel* setzen den Qt-Stil „Fusion“ mit einer
festen Palette, damit das Schema überall gleich aussieht. Gewechselt wird über *Ansicht → Farbschema*; es gilt sofort
(QSettings ``ui/theme``).

Grafiken (Plots, Zerfallsreihen, Niveauschema) folgen standardmäßig der Oberfläche und werden hell exportiert
(druckfreundlich, TOOL-SPEC 9.6). *Ansicht → Farbschema* bietet dazu „Grafiken immer hell“ und „Grafiken immer dunkel“;
dunkel gilt dann auch für den Export (QSettings ``ui/plot_theme``, :func:`plot_dark`, :func:`exporting`).

Hervorhebungen (Fehlerrot, eigene Einträge, Links …) kommen aus :data:`COLORS`, je Farbe eine helle und eine dunkle
Fassung; :func:`color` wählt passend zur aktuellen Palette. Neue Farben hier ergänzen, nicht im Code verteilen.
"""

from __future__ import annotations

import re
from contextlib import contextmanager

THEMES = {"system": "System", "light": "Hell", "dark": "Dunkel"}
SETTINGS_KEY = "ui/theme"
DEFAULT = "system"

#: Darstellung der Grafiken: wie die Oberfläche (Export hell), immer hell, immer dunkel (auch Export)
PLOT_THEMES = {"auto": "Grafiken wie Oberfläche (Export hell)", "light": "Grafiken immer hell",
               "dark": "Grafiken immer dunkel (auch Export)"}
PLOT_KEY = "ui/plot_theme"

#: Name → (hell, dunkel)
COLORS = {
    "error": ("#b00020", "#ff6b6b"),        # Fehler, ungültige Eingaben
    "user": ("#1e6ec8", "#6ab0ff"),         # eigene Einträge (Ergänzungsdatenbank)
    "link": ("#1a5fb4", "#8ab4f8"),
    "off": ("#c62828", "#ff8a80"),          # abgeschaltet
    "muted": ("#7a7a7a", "#9aa0a6"),
}

#: Feste Paletten für Hell und Dunkel (Rolle → Farbe); gleiche Werte nutzt die Plot-Darstellung
DARK = {"Window": "#2b2d31", "WindowText": "#e8eaed", "Base": "#1f2023", "AlternateBase": "#2a2c30",
        "ToolTipBase": "#3c4043", "ToolTipText": "#e8eaed", "PlaceholderText": "#8a8f96", "Text": "#e8eaed",
        "Button": "#34363b", "ButtonText": "#e8eaed", "BrightText": "#ff6b6b", "Light": "#4a4d52",
        "Midlight": "#3e4146", "Mid": "#2f3135", "Dark": "#18191b", "Shadow": "#000000",
        "Highlight": "#3d6fb6", "HighlightedText": "#ffffff", "Link": "#8ab4f8", "LinkVisited": "#c58af9"}
LIGHT = {"Window": "#efefef", "WindowText": "#1d1d1f", "Base": "#ffffff", "AlternateBase": "#f5f5f5",
         "ToolTipBase": "#ffffdc", "ToolTipText": "#1d1d1f", "PlaceholderText": "#80868b", "Text": "#1d1d1f",
         "Button": "#efefef", "ButtonText": "#1d1d1f", "BrightText": "#ffffff", "Light": "#ffffff",
         "Midlight": "#e3e3e3", "Mid": "#b8b8b8", "Dark": "#9f9f9f", "Shadow": "#767676",
         "Highlight": "#3074d0", "HighlightedText": "#ffffff", "Link": "#1a5fb4", "LinkVisited": "#7b3fb5"}
DISABLED = {"dark": {"WindowText": "#7c8087", "Text": "#7c8087", "ButtonText": "#7c8087"},
            "light": {"WindowText": "#a0a0a0", "Text": "#a0a0a0", "ButtonText": "#a0a0a0"}}

_current = DEFAULT
_system: tuple | None = None            # (Stilname, Palette) des Systems, vor der ersten Änderung
_plot = "auto"
_forced: str | None = None              # während eines Exports: "light" oder "dark"


def _settings():
    from PySide6.QtCore import QSettings
    return QSettings("NucOffice", "NucDB")


def saved_theme() -> str:
    v = _settings().value(SETTINGS_KEY, DEFAULT)
    return v if v in THEMES else DEFAULT


def save_theme(mode: str) -> None:
    _settings().setValue(SETTINGS_KEY, mode)


def current() -> str:
    return _current


def saved_plot_theme() -> str:
    v = _settings().value(PLOT_KEY, "auto")
    return v if v in PLOT_THEMES else "auto"


def save_plot_theme(mode: str) -> None:
    _settings().setValue(PLOT_KEY, mode)


def set_plot_theme(mode: str) -> None:
    global _plot
    _plot = mode if mode in PLOT_THEMES else "auto"


def plot_theme() -> str:
    return _plot


def plot_dark(widget=None) -> bool:
    """Grafik dunkel zeichnen? Beim Export (:func:`exporting`) gilt dessen Wahl, sonst die Einstellung."""
    if _forced is not None:
        return _forced == "dark"
    if _plot == "auto":
        return is_dark(widget)
    return _plot == "dark"


def export_theme() -> str:
    """Schema für exportierte Grafiken: hell, außer „Grafiken immer dunkel“ ist gewählt."""
    return "dark" if _plot == "dark" else "light"


@contextmanager
def exporting():
    """Für die Dauer des Blocks zeichnen Grafiken im Export-Schema (:func:`export_theme`)."""
    global _forced
    old, _forced = _forced, export_theme()
    try:
        yield _forced
    finally:
        _forced = old


def follows_palette() -> bool:
    """Grafikfarben aus der Widget-Palette (Grafik folgt der Oberfläche, kein Export)?"""
    return _forced is None and _plot == "auto"


def palette(mode: str):
    """QPalette für ``light`` oder ``dark``."""
    from PySide6.QtGui import QColor, QPalette
    pal = QPalette()
    for role, value in (DARK if mode == "dark" else LIGHT).items():
        pal.setColor(getattr(QPalette.ColorRole, role), QColor(value))
    for role, value in DISABLED[mode].items():
        pal.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(value))
    return pal


def apply(mode: str, app=None) -> None:
    """Schema setzen (sofort wirksam). ``system`` stellt Stil und Palette des Systems wieder her."""
    global _current, _system
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = app or QApplication.instance()
    mode = mode if mode in THEMES else DEFAULT
    if app is None:
        return
    if _system is None:
        _system = (app.style().name(), app.palette())
    hints = app.styleHints()
    was_dark = is_dark()
    if mode == "system":
        if _current != "system":
            app.setStyle(_system[0])
            app.setPalette(_system[1])
            if hasattr(hints, "unsetColorScheme"):
                hints.unsetColorScheme()
    else:
        app.setStyle("Fusion")
        app.setPalette(palette(mode))
        if hasattr(hints, "setColorScheme"):
            hints.setColorScheme(Qt.ColorScheme.Dark if mode == "dark" else Qt.ColorScheme.Light)
    _current = mode
    _restyle(app, was_dark, is_dark())


def _restyle(app, was_dark: bool, dark: bool) -> None:
    """Stylesheets neu setzen: Qt friert beim Setzen eines Stylesheets die damalige Palette im Widget ein (sonst
    bliebe z. B. ein rot markiertes Eingabefeld nach Dunkel → Hell schwarz). Farben aus :data:`COLORS` tauschen."""
    swap = {}
    if was_dark != dark:
        for light, dark_c in COLORS.values():
            old, new = (dark_c, light) if was_dark else (light, dark_c)
            swap[old.lower()] = new
    rx = re.compile("|".join(map(re.escape, swap)), re.IGNORECASE) if swap else None
    for w in app.allWidgets():
        ss = w.styleSheet()
        if not ss:
            continue
        if rx is not None:
            ss = rx.sub(lambda m: swap[m.group(0).lower()], ss)
        w.setStyleSheet("")
        w.setStyleSheet(ss)


def is_dark(widget=None) -> bool:
    """Dunkle Palette (des Widgets oder der Anwendung)?"""
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication
    pal = widget.palette() if widget is not None else QApplication.palette()
    return pal.color(QPalette.ColorRole.Window).lightness() < 128


def color(name: str, widget=None) -> str:
    """Farbe aus :data:`COLORS` passend zur Palette, als ``#rrggbb``."""
    light, dark = COLORS[name]
    return dark if is_dark(widget) else light
