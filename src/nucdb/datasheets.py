"""Eigene Data-Sheets als PDF: Zuordnung nach Massenzahl A (KONZEPT Abschnitt 15, Schritt 6).

Die Nuclear Data Sheets behandeln ganze Massenketten, deshalb zählt nur A. Erkannt wird A aus dem Dateinamen
(``NDS_A60.pdf``, ``A=60``, ``mass-60``), sonst aus dem Text der ersten Seiten („Nuclear Data Sheets for A = 60“).
Geraten wird nicht: Was keinen oder widersprüchliche Hinweise hat, bleibt unklar und wird von Hand zugeordnet.

Die PDFs bleiben, wo sie sind; gespeichert wird nur die Zuordnung (``datasheets.json`` im Konfigurationsordner).
Den Text liest der Aufrufer (Editor: QtPdf) und übergibt ihn als Funktion. Nur Standardbibliothek.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterator

from .fileformat import atomic_write_text
from .locate import user_config_dir

FILENAME = "datasheets.json"
FORMAT = "nucdb/datasheets"
MAX_A = 300

_NAME_PATTERNS = (
    re.compile(r"(?<![A-Za-z])[Aa][ _=-]?0*(\d{1,3})(?!\d)"),                # A60, A=60, a_060, A-60
    re.compile(r"(?<![A-Za-z])(?:mass|masse)[ _=-]?0*(\d{1,3})(?!\d)", re.IGNORECASE),
)
_TITLE_PATTERNS = (
    re.compile(r"Nuclear\s+Data\s+Sheets\s+for\s+A\s*=\s*(\d{1,3})(?!\d)", re.IGNORECASE),
    re.compile(r"(?<![\d.])(\d{1,3})\s?([A-Z][a-z]?)\s+Adopted\s+Levels", 0),     # ENSDF-Datenblatt: „60Ni Adopted Levels“
)
_YEAR_NAME = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
_YEAR_TITLE = re.compile(r"Nuclear\s+Data\s+Sheets\s+\d+\s*\(((?:19|20)\d\d)\)", re.IGNORECASE)


@dataclass(frozen=True)
class Sheet:
    """Eine PDF-Datei. ``how``: ``name``, ``title``, ``manual`` oder ``""`` (unklar, siehe ``problem``)."""
    path: str
    a: int | None = None
    how: str = ""
    year: int | None = None
    size: int = 0
    mtime: float = 0.0
    problem: str = ""

    @property
    def clear(self) -> bool:
        return self.a is not None

    @property
    def name(self) -> str:
        return Path(self.path).name

    def exists(self) -> bool:
        return Path(self.path).is_file()


def _masses(patterns, text: str) -> set[int]:
    out = set()
    for p in patterns:
        out |= {int(m.group(1)) for m in p.finditer(text) if 1 <= int(m.group(1)) <= MAX_A}
    return out


def mass_from_name(filename: str) -> tuple[int | None, str]:
    """A aus dem Dateinamen; (None, Grund), wenn keiner oder mehrere Werte."""
    stem = Path(filename).stem
    found = _masses(_NAME_PATTERNS, stem)
    if len(found) == 1:
        return found.pop(), ""
    return None, ("mehrere Massenzahlen im Namen: " + ", ".join(map(str, sorted(found)))) if found else ""


def mass_from_text(text: str) -> tuple[int | None, str]:
    """A aus dem Text der ersten Seiten (Titel); (None, Grund), wenn keiner oder widersprüchlich."""
    found = _masses(_TITLE_PATTERNS, text or "")
    if len(found) == 1:
        return found.pop(), ""
    if found:
        return None, "mehrere Massenzahlen im Titel: " + ", ".join(map(str, sorted(found)))
    return None, "keine Massenzahl in Name oder Titel"


def year_of(filename: str, text: str = "") -> int | None:
    m = _YEAR_TITLE.search(text or "")
    if m:
        return int(m.group(1))
    years = {int(y) for y in _YEAR_NAME.findall(Path(filename).stem)}
    return years.pop() if len(years) == 1 else None


def recognize(path: str | os.PathLike, read_text: Callable[[Path], str] | None = None) -> Sheet:
    """Datei einordnen: erst der Name, dann (falls nötig) der Text. ``read_text`` darf fehlschlagen."""
    p = Path(path)
    st = p.stat()
    base = Sheet(str(p.resolve()), size=st.st_size, mtime=st.st_mtime)
    a, why = mass_from_name(p.name)
    text = ""
    if a is None or year_of(p.name) is None:
        if read_text is not None:
            try:
                text = read_text(p) or ""
            except Exception as e:  # noqa: BLE001 - kaputte PDFs bleiben unklar
                if a is None:
                    return replace(base, problem=f"nicht lesbar ({e})")
    if a is not None:
        return replace(base, a=a, how="name", year=year_of(p.name, text))
    a, why_t = mass_from_text(text)
    if a is not None:
        return replace(base, a=a, how="title", year=year_of(p.name, text))
    return replace(base, problem=why or why_t)


def format_ranges(values: list[int]) -> str:
    """[1, 2, 3, 7, 9, 10] → "1–3, 7, 9–10"."""
    out, vs = [], sorted(set(values))
    i = 0
    while i < len(vs):
        j = i
        while j + 1 < len(vs) and vs[j + 1] == vs[j] + 1:
            j += 1
        out.append(str(vs[i]) if i == j else f"{vs[i]}–{vs[j]}")
        i = j + 1
    return ", ".join(out)


@dataclass
class ScanResult:
    found: list[Sheet] = field(default_factory=list)
    unclear: list[Sheet] = field(default_factory=list)
    unchanged: int = 0
    cancelled: bool = False


class DatasheetStore:
    """Ordner und Zuordnungen (``datasheets.json``)."""

    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path is not None else user_config_dir() / FILENAME
        self.folders: list[str] = []
        self.sheets: dict[str, Sheet] = {}
        self.error: str | None = None
        self.load()

    # --- Datei ------------------------------------------------------------------------------
    def load(self) -> None:
        self.folders, self.sheets, self.error = [], {}, None
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("kein JSON-Objekt")
        except (OSError, ValueError) as e:
            self.error = f"{self.path}: nicht lesbar ({e})"
            return
        self.folders = [str(f) for f in raw.get("folders") or [] if isinstance(f, str)]
        known = set(Sheet.__dataclass_fields__)
        for s in raw.get("sheets") or []:
            if isinstance(s, dict) and isinstance(s.get("path"), str):
                sheet = Sheet(**{k: v for k, v in s.items() if k in known})
                self.sheets[sheet.path] = sheet

    def save(self) -> None:
        if self.error and self.path.is_file():
            os.replace(self.path, self.path.with_suffix(".defekt.json"))
            self.error = None
        data: dict[str, Any] = {"format": FORMAT, "version": 1, "folders": self.folders,
                                "sheets": [asdict(s) for s in sorted(self.sheets.values(), key=lambda s: s.path)]}
        atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")

    # --- Abfragen ---------------------------------------------------------------------------
    @property
    def configured(self) -> bool:
        return bool(self.folders or self.sheets)

    def for_mass(self, a: int) -> list[Sheet]:
        """PDFs für A, neueste Ausgabe zuerst (Jahr, sonst Dateidatum)."""
        return sorted((s for s in self.sheets.values() if s.a == a),
                      key=lambda s: (-(s.year or 0), -s.mtime, s.name))

    def unclear(self) -> list[Sheet]:
        return sorted((s for s in self.sheets.values() if not s.clear), key=lambda s: s.path)

    def missing(self) -> list[Sheet]:
        """Zugeordnete Dateien, die nicht mehr da sind (verschoben oder gelöscht)."""
        return sorted((s for s in self.sheets.values() if not s.exists()), key=lambda s: s.path)

    def gaps(self, masses: set[int] | None = None) -> list[int]:
        """Massenzahlen ohne PDF; Standard 1 … größtes bekanntes A."""
        have = {s.a for s in self.sheets.values() if s.a is not None}
        want = masses if masses is not None else set(range(1, max(have, default=0) + 1))
        return sorted(want - have)

    # --- Ändern -----------------------------------------------------------------------------
    def add_folder(self, folder: str | os.PathLike) -> None:
        f = str(Path(folder).resolve())
        if f not in self.folders:
            self.folders.append(f)

    def remove_folder(self, folder: str) -> None:
        self.folders = [f for f in self.folders if f != folder]
        prefix = folder.rstrip(os.sep) + os.sep
        self.sheets = {k: s for k, s in self.sheets.items() if not k.startswith(prefix) or s.how == "manual"}

    def assign(self, path: str | os.PathLike, a: int | None) -> Sheet:
        """Von Hand zuordnen (auch eine Datei außerhalb der Ordner); ``a=None`` macht sie wieder unklar."""
        p = Path(path).resolve()
        old = self.sheets.get(str(p))
        st = p.stat() if p.is_file() else None
        base = old or Sheet(str(p), size=st.st_size if st else 0, mtime=st.st_mtime if st else 0.0)
        if a is not None and not 1 <= int(a) <= MAX_A:
            raise ValueError(f"Massenzahl 1 bis {MAX_A}")
        sheet = replace(base, a=None if a is None else int(a), how="manual" if a is not None else "",
                        problem="" if a is not None else "von Hand zurückgesetzt",
                        year=base.year or year_of(p.name))
        self.sheets[sheet.path] = sheet
        return sheet

    def forget(self, paths: list[str]) -> None:
        for p in paths:
            self.sheets.pop(p, None)

    # --- Einlesen ---------------------------------------------------------------------------
    def pending(self) -> tuple[list[Path], int]:
        """Neue oder geänderte PDFs in allen Ordnern; dazu die Zahl unveränderter."""
        todo, same = [], 0
        for folder in self.folders:
            root = Path(folder)
            if not root.is_dir():
                continue
            for p in sorted(root.rglob("*")):
                if p.suffix.lower() != ".pdf" or not p.is_file():
                    continue
                st = p.stat()
                old = self.sheets.get(str(p.resolve()))
                if old and old.size == st.st_size and abs(old.mtime - st.st_mtime) < 1e-6:
                    same += 1
                else:
                    todo.append(p)
        return todo, same

    def scan(self, read_text: Callable[[Path], str] | None = None,
             cancelled: Callable[[], bool] = lambda: False) -> Iterator[tuple[int, int, Sheet]]:
        """Neue und geänderte Dateien einordnen; liefert (i, n, Sheet). Abbruch über ``cancelled``, Erledigtes bleibt.

        Eine von Hand zugeordnete Datei behält ihre Zuordnung, wenn die Erkennung nichts findet."""
        todo, _same = self.pending()
        for i, p in enumerate(todo, 1):
            if cancelled():
                return
            sheet = recognize(p, read_text)
            old = self.sheets.get(sheet.path)
            if old and old.how == "manual" and not sheet.clear:
                sheet = replace(sheet, a=old.a, how="manual", problem="")
            self.sheets[sheet.path] = sheet
            yield i, len(todo), sheet

    def scan_all(self, read_text: Callable[[Path], str] | None = None,
                 cancelled: Callable[[], bool] = lambda: False) -> ScanResult:
        todo, same = self.pending()
        res = ScanResult(unchanged=same)
        n = len(todo)
        for _i, _n, s in self.scan(read_text, cancelled):
            (res.found if s.clear else res.unclear).append(s)
        res.cancelled = cancelled() and len(res.found) + len(res.unclear) < n
        return res
