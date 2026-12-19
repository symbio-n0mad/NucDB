"""Sprache der Oberfläche: Deutsch (Quelltext) oder Englisch (Katalog ``i18n_en.json``).

Die Oberfläche ist auf Deutsch geschrieben. Für Englisch hängt sich ``install("en")`` vor dem Aufbau der Fenster in die
Qt-Methoden ein, die Texte setzen (``setText``, ``setToolTip``, Konstruktoren, ``addAction``, Meldungsfenster …), und
übersetzt dort: feste Texte über ``text``, zusammengesetzte über ``pattern`` (aus f-Strings, ``{}`` je Feld), sonst
zeilen- und satzweise; HTML Stück für Stück zwischen den Tags. Unbekanntes bleibt deutsch und wird gesammelt
(``missing()``, beim Start mit NUCDB_I18N_MISSING=datei in eine Datei).

Pflege: ``tools/i18n.py`` trägt neue Texte in den Katalog ein, ``tests/test_i18n.py`` prüft die Vollständigkeit.
Gewechselt wird über *Ansicht → Sprache*; es gilt ab dem nächsten Start (QSettings ``ui/language``). Ohne Wahl gilt
die Systemsprache (Deutsch auf deutschem System, sonst Englisch, TOOL-SPEC 9).
"""

from __future__ import annotations

import atexit
import json
import os
import re
from functools import lru_cache
from pathlib import Path

CATALOG = Path(__file__).with_name("i18n_en.json")
LANGUAGES = {"de": "Deutsch", "en": "English"}
SETTINGS_KEY = "ui/language"
#: Umgebungsvariable, die die gespeicherte Wahl übersteuert (TOOL-SPEC 9.1); ``--lang`` übersteuert beides
ENV = "NUCDB_LANG"
DEFAULT = "de"

_lang = "de"
_text: dict[str, str] = {}
_patterns: list[tuple[re.Pattern, str, str]] = []
_missing: set[str] = set()
_installed = False
_GERMAN = re.compile(r"[äöüÄÖÜß]|\b(und|oder|der|die|das|mit|für|nicht|keine?|aus|von|bis|nur|Datei|Quelle)\b")


def comma() -> bool:
    """Dezimalkomma in Zahlen der Oberfläche (Deutsch ja, Englisch nein)."""
    return _lang == "de"


def exact(s: str) -> str | None:
    """Übersetzung nur aus dem Katalog (ohne Muster und Rückfälle); ``None``, wenn es keine gibt."""
    if _lang == "de":
        return s
    t = _text.get(s)
    if t is None and s.strip() != s and s.strip() in _text:
        lead = s[:len(s) - len(s.lstrip())]
        trail = s[len(s.rstrip()):]
        t = lead + _text[s.strip()] + trail
    return t


def decimal(s: str) -> str:
    """Dezimalpunkte in einem fertigen Zahlentext durch Kommas ersetzen, wenn die Sprache es verlangt."""
    return s.replace(".", ",") if comma() else s


def language() -> str:
    return _lang


def _settings():
    from PySide6.QtCore import QSettings
    return QSettings("NucOffice", "NucDB")


def system_language() -> str:
    """Sprache für den ersten Start: Deutsch auf deutschem System, sonst Englisch (TOOL-SPEC 9)."""
    from PySide6.QtCore import QLocale
    return "de" if QLocale.system().language() == QLocale.Language.German else "en"


def env_language() -> str | None:
    """Sprache aus ``NUCDB_LANG`` (``de``/``en``), sonst ``None``."""
    v = os.environ.get(ENV, "").strip().lower()[:2]
    return v if v in LANGUAGES else None


def locale_language() -> str:
    """Systemsprache ohne Qt (für die Kommandozeile): Deutsch bei deutscher Locale, sonst Englisch."""
    for k in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(k, "").split(":")[0].strip()
        if v and v not in ("C", "POSIX") and not v.startswith("C."):
            return "de" if v.lower().startswith("de") else "en"
    import locale
    loc = (locale.getlocale()[0] or "").lower()
    return "de" if loc.startswith(("de", "german")) else "en"


def cli_language(explicit: str | None = None) -> str:
    """Sprache der Kommandozeile: ``--lang``, sonst ``NUCDB_LANG``, sonst die im Editor gewählte, sonst die Systemsprache."""
    return explicit if explicit in LANGUAGES else env_language() or file_language() or locale_language()


LANG_FILE = "language"


def file_language() -> str | None:
    """Im Editor gewählte Sprache aus ``~/.config/nucdb/language`` (ohne Qt lesbar, für die Kommandozeile)."""
    from ..locate import user_config_dir
    try:
        v = (user_config_dir() / LANG_FILE).read_text(encoding="utf-8").strip().lower()
    except OSError:
        return None
    return v if v in LANGUAGES else None


def saved_language() -> str:
    """Gewählte Sprache (``NUCDB_LANG`` übersteuert); ohne Wahl die des Systems."""
    if env := env_language():
        return env
    v = _settings().value(SETTINGS_KEY, None)
    return v if v in LANGUAGES else system_language()


def save_language(lang: str) -> None:
    _settings().setValue(SETTINGS_KEY, lang)
    from ..fileformat import atomic_write_text
    from ..locate import user_config_dir
    try:                                        # auch für die Kommandozeile (TOOL-SPEC 9.1)
        atomic_write_text(user_config_dir() / LANG_FILE, lang + "\n")
    except OSError:
        pass


def load_catalog(path: Path = CATALOG) -> None:
    global _text, _patterns
    cat = json.loads(path.read_text(encoding="utf-8"))
    _text = {k: (k if v == "=" else v) for k, v in cat.get("text", {}).items() if v}
    pats = []
    for k, v in cat.get("pattern", {}).items():
        if not v or v == "=" or v == k:          # reines Markup: nichts zu übersetzen, Teile übernimmt der Rückfall
            continue
        parts = re.split(r"(\{\})", k)
        rx = "".join("(.*?)" if p == "{}" else re.escape(p.replace("{{", "{").replace("}}", "}")) for p in parts)
        pats.append((re.compile(rx + r"\Z", re.DOTALL), k if v == "=" else v, k))
    pats.sort(key=lambda x: -len(x[2].replace("{}", "")))       # genaueste Muster zuerst
    _patterns = pats
    for k, v in list(_text.items()):                # Schlüssel mit Rand-Leerraum auch getrimmt
        if k.strip() != k:
            _text.setdefault(k.strip(), v.strip())
    _add_fragments()
    tr.cache_clear()


_SPLIT = re.compile(r"(<[^>]+>|&[a-z#0-9]+;| · |\n|(?<=[a-z\)])\. |; )")


def _add_fragments() -> None:
    """Teilstücke langer Einträge (zwischen Tags, ``·`` und Zeilenumbrüchen) zusätzlich einzeln eintragen, wenn
    deutsche und englische Fassung gleich gegliedert sind; so passen auch Texte, die der Code zusammensetzt."""
    extra = []
    for key, val in list(_text.items()) + [(k, v) for _rx, v, k in _patterns]:
        kp, vp = _SPLIT.split(key), _SPLIT.split(val)
        if len(kp) < 2 or len(kp) != len(vp) or [x for x in kp if _SPLIT.fullmatch(x)] != [x for x in vp if _SPLIT.fullmatch(x)]:
            continue
        for a, b in zip(kp, vp):
            a, b = a.strip(), b.strip()
            if not a or _SPLIT.fullmatch(a) or a in _text or not _WORD.search(a):
                continue
            if "{}" in a:
                if a.count("{}") == len(re.findall(r"\{\d*\}", b)):
                    extra.append((a, b))
            elif "{" not in a:
                _text.setdefault(a, b)
    have = {k for _rx, _v, k in _patterns}
    for a, b in extra:
        if a not in have:
            parts = re.split(r"(\{\})", a)
            rx = "".join("(.*?)" if p == "{}" else re.escape(p) for p in parts)
            _patterns.append((re.compile(rx + r"\Z", re.DOTALL), b, a))
            have.add(a)
    _patterns.sort(key=lambda x: -len(x[2].replace("{}", "")))


def _fmt(template: str, args: tuple) -> str:
    try:
        return template.replace("{{", "\0").replace("}}", "\1").format(*args).replace("\0", "{").replace("\1", "}") \
            if "{" in template else template
    except (IndexError, KeyError, ValueError):
        return template


_FRAME = re.compile(r"^([─—–•·\s]*)(.+?)((?:\s[(\[][^()\[\]\s]{1,12}[)\]])?[─—–•·\s]*)$", re.DOTALL)
_PROSE = re.compile(r"[a-zäöüß]{3,}")


def _pattern(s: str, strict: bool = False) -> str | None:
    """Muster anwenden; ``strict``: eingesetzte Teile dürfen keine (unübersetzten) Wörter sein (für Satzstücke)."""
    for rx, en, _k in _patterns:
        m = rx.match(s)
        if m:
            orig = m.groups()
            groups = tuple(_text.get(g) or (_tr(g, True) if _WORD.search(g) else g) for g in orig)
            if strict and any(_PROSE.search(o) and t == o and o not in _text.values() for o, t in zip(orig, groups)):
                continue
            return _fmt(en, groups)
    return None


_WORD = re.compile(r"[A-Za-zÄÖÜäöüß]{2,}")
_TAG = re.compile(r"(<[^>]+>|&[a-z#0-9]+;)")


@lru_cache(maxsize=20000)
def tr(s: str) -> str:
    """Text in der eingestellten Sprache (Deutsch: unverändert)."""
    return _tr(s, False)


def _tr(s: str, strict: bool) -> str:
    if _lang == "de" or not isinstance(s, str):
        return s
    if s.startswith("z. B. "):
        return "e.g. " + _tr(s[6:], True)
    if not _WORD.search(s):
        return s
    if s in _text:
        return _text[s]
    # Tastenkürzel-Markierung (&Datei) und umgebende Leerzeichen
    core = s.strip()
    if core != s:
        t = _tr(core, strict)
        if t != core:
            return s.replace(core, t, 1)
    if "&" in s and s.replace("&", "") in _text:
        return "&" + _text[s.replace("&", "")]
    for end in (":", " …", " *", "?"):
        if s.endswith(end) and s[:-len(end)] in _text:
            return _text[s[:-len(end)]] + end
    m = _FRAME.match(s)                             # Rahmen (── … ──) oder Anhang wie „ (10)“, „ (%)“
    if m and (m.group(1) or m.group(3)) and m.group(2) in _text:
        return m.group(1) + _text[m.group(2)] + m.group(3)
    hit = _pattern(s, strict)
    if hit is not None:
        return hit
    if "<" in s and ">" in s:                       # HTML: Text zwischen den Tags einzeln
        out = "".join(p if _TAG.fullmatch(p) or not p.strip() else _tr(p, True) for p in _TAG.split(s))
        if out != s:
            return out
    for sep in ("\n\n", "\n", " · ", " – ", "; ", ". ", ", "):
        if sep in s:
            out = sep.join(_tr(p, True) for p in s.split(sep))
            if out != s:
                return out
    if _GERMAN.search(s):
        _missing.add(s)
    return s


def missing() -> set[str]:
    return set(_missing)


# --- Einhängen in Qt ---------------------------------------------------------------------------
def _wrap(cls, name: str, idx: tuple[int, ...] = (0,), kw: tuple[str, ...] = ()) -> None:
    orig = getattr(cls, name)

    def f(self, *a, **k):
        a = list(a)
        for i in idx:
            if i < len(a) and isinstance(a[i], str):
                a[i] = tr(a[i])
        for key in kw:
            if isinstance(k.get(key), str):
                k[key] = tr(k[key])
        return orig(self, *a, **k)
    f.__wrapped__ = orig
    setattr(cls, name, f)


def _wrap_static(cls, name: str, idx: tuple[int, ...]) -> None:
    orig = getattr(cls, name)

    def f(*a, **k):
        a = list(a)
        for i in idx:
            if i < len(a) and isinstance(a[i], str):
                a[i] = tr(a[i])
        return orig(*a, **k)
    f.__wrapped__ = orig
    setattr(cls, name, staticmethod(f))


def _wrap_ctor_any(cls) -> None:
    """Konstruktor: jedes Text-Argument übersetzen (QLabel("…"), QAction("…", parent), QPushButton("…"))."""
    orig = cls.__init__

    def init(self, *a, **k):
        orig(self, *[tr(x) if isinstance(x, str) else x for x in a],
             **{key: (tr(v) if isinstance(v, str) and key in ("text", "title") else v) for key, v in k.items()})
    init.__wrapped__ = orig
    cls.__init__ = init


def _wrap_list(cls, name: str, idx: int = 0) -> None:
    orig = getattr(cls, name)

    def f(self, *a, **k):
        a = list(a)
        if idx < len(a) and isinstance(a[idx], (list, tuple)):
            a[idx] = [tr(x) if isinstance(x, str) else x for x in a[idx]]
        return orig(self, *a, **k)
    setattr(cls, name, f)


def _install_qt() -> None:
    from PySide6 import QtGui, QtWidgets as W
    G = QtGui
    for cls in (W.QLabel, W.QPushButton, W.QCheckBox, W.QRadioButton, W.QToolButton, W.QGroupBox, G.QAction,
                W.QMenu, W.QDockWidget, W.QTableWidgetItem, W.QListWidgetItem, W.QGraphicsSimpleTextItem,
                W.QGraphicsTextItem, G.QStandardItem, W.QTreeWidgetItem):
        _wrap_ctor_any(cls)
    for cls, names in ((W.QLabel, ("setText",)), (W.QAbstractButton, ("setText",)), (W.QGroupBox, ("setTitle",)),
                       (W.QWidget, ("setToolTip", "setWindowTitle", "setStatusTip", "setWhatsThis")),
                       (W.QLineEdit, ("setPlaceholderText",)), (W.QPlainTextEdit, ("setPlaceholderText",)),
                       (W.QTextEdit, ("setPlaceholderText", "setHtml", "setPlainText", "setText")),
                       (G.QAction, ("setText", "setToolTip", "setStatusTip", "setIconText")),
                       (W.QMenu, ("setTitle",)), (W.QStatusBar, ("showMessage",)),
                       (W.QProgressBar, ("setFormat",)), (W.QAbstractSpinBox, ("setSpecialValueText",)),
                       (W.QSpinBox, ("setSuffix", "setPrefix")), (W.QDoubleSpinBox, ("setSuffix", "setPrefix")),
                       (W.QTableWidgetItem, ("setText", "setToolTip")), (W.QListWidgetItem, ("setText", "setToolTip")),
                       (G.QStandardItem, ("setText", "setToolTip")),
                       (W.QGraphicsSimpleTextItem, ("setText",)), (W.QGraphicsItem, ("setToolTip",)),
                       (W.QGraphicsTextItem, ("setPlainText", "setHtml")),
                       (W.QMessageBox, ("setText", "setInformativeText", "setDetailedText")),
                       (W.QFileDialog, ("setNameFilter",))):
        for n in names:
            _wrap(cls, n)
    _wrap(W.QTreeWidgetItem, "setText", (1,))
    _wrap(W.QTreeWidgetItem, "setToolTip", (1,))
    for n in ("addAction",):
        _wrap(W.QMenu, n, (0, 1))
        _wrap(W.QToolBar, n, (0, 1))
    _wrap(W.QMenu, "addMenu", (0, 1))
    _wrap(W.QMenu, "addSection", (0, 1))
    _wrap(W.QMenuBar, "addMenu", (0, 1))
    _wrap(W.QComboBox, "addItem", (0, 1))
    _wrap(W.QComboBox, "insertItem", (1, 2))
    _wrap(W.QComboBox, "setItemText", (1,))
    _wrap(W.QComboBox, "setPlaceholderText", (0,))
    _wrap_list(W.QComboBox, "addItems")
    _wrap_list(W.QComboBox, "insertItems", 1)
    _wrap(W.QTabWidget, "addTab", (1, 2))
    _wrap(W.QTabWidget, "insertTab", (2, 3))
    _wrap(W.QTabWidget, "setTabText", (1,))
    _wrap(W.QTabWidget, "setTabToolTip", (1,))
    _wrap(W.QTabBar, "setTabText", (1,))
    _wrap(W.QTabBar, "setTabToolTip", (1,))
    _wrap(W.QFormLayout, "addRow", (0,))
    _wrap(W.QFormLayout, "insertRow", (1,))
    _wrap(W.QListWidget, "addItem", (0,))
    _wrap_list(W.QListWidget, "addItems")
    _wrap_list(W.QTableWidget, "setHorizontalHeaderLabels")
    _wrap_list(W.QTableWidget, "setVerticalHeaderLabels")
    _wrap_list(W.QTreeWidget, "setHeaderLabels")
    _wrap_list(G.QStandardItemModel, "setHorizontalHeaderLabels")
    _wrap(W.QToolTip, "showText", (1,)) if False else None
    for n in ("warning", "information", "critical", "question", "about"):
        _wrap_static(W.QMessageBox, n, (1, 2))
    for n in ("getInt", "getDouble", "getText", "getItem", "getMultiLineText"):
        _wrap_static(W.QInputDialog, n, (1, 2))
    for n in ("getOpenFileName", "getSaveFileName", "getOpenFileNames"):
        _wrap_static(W.QFileDialog, n, (1, 3))
    _wrap_static(W.QFileDialog, "getExistingDirectory", (1,))
    install_matplotlib()


def element_name(el) -> str:
    """Elementname in der Sprache der Oberfläche (``Element.name_de`` bzw. ``name_en``)."""
    return el.name_de if _lang == "de" else el.name_en


def activate(lang: str) -> None:
    """Sprache ohne Qt festlegen (Kommandozeile): danach übersetzt :func:`tr`."""
    global _lang
    _lang = lang if lang in LANGUAGES else DEFAULT
    tr.cache_clear()
    if _lang != "de":
        load_catalog()


def install_matplotlib() -> None:
    """Texte in matplotlib-Grafiken übersetzen (Achsen, Titel, Legenden, Hinweise): über ``Text.set_text``."""
    try:
        from matplotlib.text import Text
    except ImportError:                          # Plots sind ein Extra
        return
    if not getattr(Text.set_text, "_nucdb_i18n", False):
        _wrap(Text, "set_text")
        Text.set_text._nucdb_i18n = True


def install(lang: str) -> None:
    """Sprache festlegen; vor dem Aufbau der Fenster aufrufen. Deutsch hängt nichts ein."""
    global _lang, _installed
    _lang = lang if lang in LANGUAGES else DEFAULT
    tr.cache_clear()
    if _lang == "de":
        return
    load_catalog()
    if not _installed:
        _install_qt()
        _installed = True
        out = os.environ.get("NUCDB_I18N_MISSING")
        if out:
            atexit.register(lambda: Path(out).write_text("\n".join(sorted(_missing)) + "\n", encoding="utf-8"))
