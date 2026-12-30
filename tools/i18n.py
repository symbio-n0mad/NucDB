"""Übersetzungskatalog der Oberfläche pflegen (Deutsch → Englisch).

    .venv/bin/python tools/i18n.py            # Katalog abgleichen: neue Texte eintragen (leer), veraltete melden
    .venv/bin/python tools/i18n.py --missing  # nur auflisten, was noch keine Übersetzung hat
    .venv/bin/python tools/i18n.py --prune    # veraltete Einträge entfernen

Liest alle Texte aus ``src/nucdb/gui/*.py`` (ohne Docstrings und ohne die Kurzanleitung, die eine eigene englische
Fassung hat: ``help.QUICK_GUIDE_EN``): feste Texte unter ``text``, f-Strings als Muster unter ``pattern`` (``{}`` je Feld; die englische
Fassung nennt sie ``{0}``, ``{1}`` …, die Reihenfolge darf sich ändern). Katalog: ``src/nucdb/gui/i18n_en.json``.
``tests/test_i18n.py`` prüft, dass nichts fehlt. Ablauf bei neuen Texten: Werkzeug laufen lassen, leere Einträge füllen.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "src" / "nucdb" / "gui"
CATALOG = GUI / "i18n_en.json"
SKIP_FILES = {"i18n.py"}
#: Große Hilfetexte mit eigener englischer Fassung (help.QUICK_GUIDE_EN)
SKIP_NAMES = {"QUICK_GUIDE", "QUICK_GUIDE_EN"}

_LETTERS = re.compile(r"[A-Za-zÄÖÜäöüß]{2,}")
_TECHNICAL = re.compile("|".join((
    r"^https?://", r"^[#.][\w-]+\s*\{", r"^Q[A-Z][A-Za-z]+[#{ ]", r"\{[^}]*:[^}]*;",    # Adressen, Stylesheets
    r"^#[0-9a-fA-F]{3,8}$", r"^\.[A-Za-z0-9\[\]=]+$", r"^[A-Z][A-Z0-9_]{2,}$",          # Farben, Endungen, Konstanten
    r"^(Ctrl|Shift|Alt|Del)\b", r"^--?[a-z]", r"^__\w+__$", r"^[\w.-]+\.(json|csv|py|txt|dzi|png|svg|pdf)$",
    r"^[A-Za-z0-9]*_[\w]*$", r"^[a-z0-9_]+(/[a-z0-9_]+)+$", r"^[A-Z][a-z]+[A-Z][A-Za-z]*$",   # Bezeichner, Schlüssel
    r"^utf-8", r"^[a-z]+_event$", r"^[a-z]+(\.[a-z]+)+$", r"^<[^>]*>$|^</", r"^[a-z]+:$",
)))


def is_ui_text(s: str) -> bool:
    """Alles mit Buchstaben, außer erkennbar Technischem; nicht zu Übersetzendes steht im Katalog mit ``"="``."""
    s2 = s.strip()
    return bool(s2) and bool(_LETTERS.search(s2)) and not _TECHNICAL.search(s2)


def _docstring_ids(tree: ast.AST) -> set[int]:
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def template_of(node: ast.JoinedStr) -> str:
    parts = []
    for v in node.values:
        if isinstance(v, ast.Constant):
            parts.append(str(v.value).replace("{", "{{").replace("}", "}}"))
        else:
            parts.append("{}")
    return "".join(parts)


#: Module außerhalb der Oberfläche, deren Texte dort erscheinen (Reihen, Plot-Vorlagen, Listen der Peak-Suche)
EXTRA_FILES = [ROOT / "src" / "nucdb" / n for n in (
    "selection.py", "series.py", "peaksearch.py", "plotting/data.py", "lookup.py", "plotting/formula.py",
    # Kommandozeile (TOOL-SPEC 8) und Meldungen, die sie ausgibt; plotting/render.py auch für Bilder im Editor
    "cli.py", "validate.py", "plausibility.py", "names.py", "units.py", "db.py", "curation.py", "locate.py", "install.py",
    "fileformat.py", "maintenance.py", "datasheets.py", "plotting/render.py", "plotting/__init__.py",
    "local_sources.py")]
#: Beschreibungen aus mitgelieferten Daten
DATA_FIELDS = [(ROOT / "src" / "nucdb" / "data" / "quantities.json", "description")]


#: Quellenbeschreibungen der Importer: nur diese Felder (Zitate bleiben, wie sie sind)
SOURCE_FILES = sorted((ROOT / "src" / "nucdb" / "importers").glob("*.py")) + [ROOT / "src" / "nucdb" / "overlay.py"]
SOURCE_KEYS = {"title", "license", "description", "note", "citation"}


def _source_texts(texts: dict[str, str]) -> None:
    for p in SOURCE_FILES:
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if (isinstance(k, ast.Constant) and k.value in SOURCE_KEYS and isinstance(v, ast.Constant)
                            and isinstance(v.value, str) and is_ui_text(v.value)):
                        texts.setdefault(v.value, f"{p.name}:{v.lineno}")


def extract(files: list[Path] | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """(Texte, Muster) → jeweils Fundstelle ``datei:zeile``."""
    texts: dict[str, str] = {}
    patterns: dict[str, str] = {}
    if files is None:
        _source_texts(texts)
        for path, key in DATA_FIELDS:
            for i, rec in enumerate(json.loads(path.read_text(encoding="utf-8")).get("records", [])):
                if isinstance(rec.get(key), str) and is_ui_text(rec[key]):
                    texts.setdefault(rec[key], f"{path.name}:{i}")
    for p in files or sorted(GUI.glob("*.py")) + [f for f in EXTRA_FILES if f.is_file()]:
        if p.name in SKIP_FILES:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        docs = _docstring_ids(tree)
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in SKIP_NAMES for t in n.targets):
                docs.update(id(x) for x in ast.walk(n.value))
        inner = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.JoinedStr):
                inner.update(id(v) for v in n.values)
                t = template_of(n)
                literal = re.sub(r"\{\}", " ", t).replace("{{", "{").replace("}}", "}")
                if _LETTERS.search(literal) and is_ui_text(literal) or re.search(r"[äöüÄÖÜß]", literal):
                    patterns.setdefault(t, f"{p.name}:{n.lineno}")
        for n in ast.walk(tree):
            if (isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and id(n) not in inner
                    and is_ui_text(n.value)):
                texts.setdefault(n.value, f"{p.name}:{n.lineno}")
    return texts, patterns


def load() -> dict:
    if CATALOG.is_file():
        return json.loads(CATALOG.read_text(encoding="utf-8"))
    return {"format": "nucdb/i18n", "language": "en", "text": {}, "pattern": {}}


def save(cat: dict) -> None:
    cat["text"] = dict(sorted(cat["text"].items()))
    cat["pattern"] = dict(sorted(cat["pattern"].items()))
    CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    texts, patterns = extract()
    cat = load()
    missing = [k for k in texts if not cat["text"].get(k)] + [k for k in patterns if not cat["pattern"].get(k)]
    stale = [k for k in cat["text"] if k not in texts] + [k for k in cat["pattern"] if k not in patterns]
    if "--missing" in argv:
        for k in missing:
            print(repr(k), (texts.get(k) or patterns.get(k)))
        return 1 if missing else 0
    for k in texts:
        cat["text"].setdefault(k, "")
    for k in patterns:
        cat["pattern"].setdefault(k, "")
    if "--prune" in argv:
        for k in stale:
            cat["text"].pop(k, None)
            cat["pattern"].pop(k, None)
    save(cat)
    print(f"{len(texts)} Texte, {len(patterns)} Muster; {len(missing)} ohne Übersetzung, "
          f"{len(stale)} veraltet{' (entfernt)' if '--prune' in argv else ' (mit --prune entfernen)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
