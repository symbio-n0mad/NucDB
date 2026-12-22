"""Große Datendateien stückweise lesen (nur Standardbibliothek).

Die Datendateien stehen in der Textform von :func:`nucdb.fileformat.dumps_file`: zwei Kopfzeilen, dann ein
Datensatz je Zeile, zuletzt ``]}``. Ein Durchlauf über die Zeilen merkt sich, in welchen Byte-Bereichen die
Datensätze eines Schlüssels (z. B. eines Nuklids) stehen. Gelesen und geparst werden danach nur die Bereiche,
die gebraucht werden: Das Niveauschema eines Kerns braucht so einige Kilobyte statt der ganzen
``level_gammas.json`` (rund 70 MB in einer lokalen Datenbank).

Der Index wird im Cache des Benutzers gespeichert (``~/.cache/nucdb/index/``) und gilt, solange Größe und
Änderungszeit der Datei gleich bleiben; daneben kann er kleine Übersichten aufnehmen (:meth:`LineIndex.remember`).
Weicht eine Datei von der Zeilenform ab, liefert :func:`scan` ``None``; der Aufrufer liest dann die ganze Datei.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

#: Version des gespeicherten Index (bei Änderungen am Aufbau erhöhen)
CACHE_VERSION = 1


def stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns


class LineIndex:
    """Byte-Bereiche je Schlüsselwert einer Datendatei."""

    def __init__(self, path: Path, file_stamp: tuple[int, int], groups: dict[object, list[list[int]]],
                 extra: dict | None = None, cache_file: Path | None = None):
        self.path = Path(path)
        self.stamp = file_stamp
        self.groups = groups
        #: gemerkte Übersichten (JSON-fähig), siehe :meth:`remember`
        self.extra: dict = extra or {}
        self.cache_file = cache_file

    def keys(self) -> list:
        return list(self.groups)

    def fresh(self) -> bool:
        return stamp(self.path) == self.stamp

    def records(self, key: object) -> list[dict] | None:
        """Datensätze mit diesem Schlüsselwert; ``None``, wenn die Datei sich geändert hat oder unlesbar ist."""
        ranges = self.groups.get(key)
        if not ranges:
            return [] if self.fresh() else None
        out: list[dict] = []
        try:
            with open(self.path, "rb") as fh:
                for a, b in ranges:
                    fh.seek(a)
                    chunk = fh.read(b - a).rstrip().rstrip(b",")
                    out.extend(json.loads(b"[" + chunk + b"]"))
        except (OSError, ValueError):
            return None
        if not self.fresh() or not all(isinstance(r, dict) for r in out):
            return None
        return out

    def remember(self, name: str, value: object) -> None:
        """Eine Übersicht zum Index legen und mitspeichern (z. B. aus einem einmaligen Durchlauf der Datei)."""
        self.extra[name] = value
        self.save()

    def save(self) -> None:
        if self.cache_file is None:
            return
        data = {"version": CACHE_VERSION, "path": str(self.path), "stamp": list(self.stamp),
                "groups": [[k, v] for k, v in self.groups.items()], "extra": self.extra}
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".index.", suffix=".tmp", dir=self.cache_file.parent)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.cache_file)
        except (OSError, TypeError, ValueError):
            pass                                  # ohne Cache geht es auch, nur langsamer


def scan(path: Path, key: str) -> LineIndex | None:
    """Zeilen einer Datendatei nach ``key`` gruppieren; ``None``, wenn die Datei nicht die Zeilenform hat."""
    path = Path(path)
    before = stamp(path)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if before is None or stamp(path) != before:
        return None
    lines = data.split(b"\n")
    del data
    while lines and not lines[-1].strip():
        lines.pop()
    if len(lines) < 3 or not lines[0].startswith(b'{"format": ') or lines[1] != b' "records": [' \
            or lines[-1] != b"]}":
        return None
    kf = b'"' + key.encode() + b'": "'
    nk = len(kf)
    groups: dict[object, list[list[int]]] = {}
    pos = len(lines[0]) + len(lines[1]) + 2
    last: object = object()
    cur: list[int] = [0, 0]
    for ln in lines[2:-1]:
        n = len(ln) + 1
        if ln[:1] != b"{":
            return None
        # Schlüssel als Text; in JSON-Texten steht ein Anführungszeichen immer mit Backslash, '"key": "'
        # kann also nur ein Schlüssel sein (verschachtelte Objekte prüft der Aufrufer beim Lesen)
        i = ln.find(kf)
        if i < 0:
            k = None
        else:
            j = ln.find(b'"', i + nk)
            raw = ln[i + nk:j]
            if b"\\" in raw:
                return None
            k = raw.decode("utf-8")
        if k != last:
            cur = [pos, pos + n]
            groups.setdefault(k, []).append(cur)
            last = k
        else:
            cur[1] = pos + n
        pos += n
    return LineIndex(path, before, groups)


def cache_file_for(path: Path, key: str, cache_dir: Path) -> Path:
    p = Path(path).resolve()
    h = hashlib.sha1(f"{p}|{key}".encode()).hexdigest()[:20]
    return Path(cache_dir) / f"{p.stem}-{h}.json"


def open_index(path: Path, key: str, cache_dir: Path | None = None) -> LineIndex | None:
    """Index einer Datei: gespeicherter, wenn er noch passt, sonst neu (und gespeichert)."""
    path = Path(path)
    st = stamp(path)
    if st is None:
        return None
    cf = cache_file_for(path, key, cache_dir) if cache_dir is not None else None
    if cf is not None and cf.is_file():
        try:
            data = json.loads(cf.read_text(encoding="utf-8"))
            if data.get("version") == CACHE_VERSION and data.get("stamp") == list(st):
                groups = {k: [list(r) for r in v] for k, v in data["groups"]}
                return LineIndex(path, st, groups, data.get("extra") or {}, cf)
        except (OSError, ValueError, TypeError, KeyError):
            pass
    idx = scan(path, key)
    if idx is not None:
        idx.cache_file = cf
        idx.save()
    return idx
