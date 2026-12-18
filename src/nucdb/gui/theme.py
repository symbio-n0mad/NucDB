"""Farbschema der Oberfläche: System, Hell oder Dunkel (TOOL-SPEC 9), dazu die gemeinsame Farbpalette.

*System* lässt Stil und Palette des Systems unverändert. *Hell* und *Dunkel* setzen den Qt-Stil „Fusion“ mit einer
festen Palette, damit das Schema überall gleich aussieht. Gewechselt wird über *Ansicht → Farbschema*; es gilt sofort
(QSettings ``ui/theme``).

Hervorhebungen (Fehlerrot, eigene Einträge, Links …) kommen aus :data:`COLORS`, je Farbe eine helle und eine dunkle
Fassung; :func:`color` wählt passend zur aktuellen Palette. Neue Farben hier ergänzen, nicht im Code verteilen.
"""

from __future__ import annotations

THEMES = {"system": "System", "light": "Hell", "dark": "Dunkel"}
SETTINGS_KEY = "ui/theme"
DEFAULT = "system"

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
