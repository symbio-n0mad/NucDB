"""Eigene Formeln und Plot-Vorlagen des Benutzers (JSON, nur Standardbibliothek).

Datei: ``plots.json`` im Einstellungsordner (Linux ``~/.config/nucdb/``, Windows ``%APPDATA%\\NucDB``,
macOS ``~/Library/Application Support/NucDB``). Gilt für Editor und Kommandozeile; die Datenbank bleibt
unberührt::

    from nucdb.plotting.store import Formula, PlotStore
    store = PlotStore()
    store.set_formula(Formula("gn", "z / sqrt(q_alpha_mev)", label="Z/√Qα", unit="MeV⁻¹ᐟ²"))
    store.save()
    data = collect(db, PlotSpec("gn", "half_life_alpha_s", logy=True), store.formulas)
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..locate import user_config_dir
from .data import PRESETS, PlotSpec, Preset

FORMAT = "nucdb/plot-user"
VERSION = 1
FILENAME = "plots.json"


def _seq(x) -> list:
    """Liste aus der Einstellungsdatei; anderes (von Hand verändert) gilt als leer."""
    return x if isinstance(x, list) else []


@dataclass(frozen=True)
class Formula:
    """Eigene Größe: ``key`` (Bezeichner, in anderen Formeln und im CLI benutzbar), Ausdruck, Beschriftung,
    Einheit und ob eine logarithmische Achse vorgeschlagen wird."""
    key: str
    expr: str
    label: str = ""
    unit: str = ""
    log: bool = False


def slug(text: str) -> str:
    """Schlüssel aus einem Namen: Kleinbuchstaben, Ziffern und _."""
    s = text.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "vorlage"


class PlotStore:
    """Eigene Formeln (Reihenfolge bleibt) und Vorlagen. Änderungen erst mit :meth:``save`` in die Datei."""

    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path) if path is not None else user_config_dir() / FILENAME
        self.formulas: list[Formula] = []
        self.presets: dict[str, Preset] = {}
        self.error: str | None = None          # Datei war nicht lesbar (wird beim Speichern gesichert)
        self.load()

    def load(self) -> None:
        self.formulas, self.presets = [], {}
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("kein JSON-Objekt")
        except (OSError, ValueError) as e:
            self.error = f"{self.path}: nicht lesbar ({e})"
            return
        for f in _seq(raw.get("formulas")):
            if isinstance(f, dict) and f.get("key") and f.get("expr"):
                self.formulas.append(Formula(str(f["key"]), str(f["expr"]), str(f.get("label") or ""),
                                             str(f.get("unit") or ""), bool(f.get("log"))))
        for p in _seq(raw.get("presets")):
            if isinstance(p, dict) and p.get("key") and isinstance(p.get("spec"), dict):
                try:
                    spec = PlotSpec.from_dict(p["spec"])
                except TypeError:
                    continue
                self.presets[str(p["key"])] = Preset(str(p["key"]), str(p.get("label") or p["key"]), spec)

    def save(self) -> Path:
        data: dict[str, Any] = {
            "format": FORMAT, "version": VERSION,
            "formulas": [{k: v for k, v in asdict(f).items() if v not in ("", False)} for f in self.formulas],
            "presets": [{"key": p.key, "label": p.label, "spec": p.spec.to_dict()} for p in self.presets.values()],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.error and self.path.is_file():            # unlesbare Datei nicht stillschweigend überschreiben
            os.replace(self.path, self.path.with_suffix(".defekt.json"))
            self.error = None
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)
        return self.path

    # Formeln ------------------------------------------------------------------------------
    def formula(self, key: str) -> Formula | None:
        return next((f for f in self.formulas if f.key == key), None)

    def set_formula(self, f: Formula, old_key: str | None = None) -> None:
        """Formel anlegen oder ersetzen (``old_key``: beim Umbenennen der bisherige Schlüssel)."""
        old = old_key or f.key
        for i, g in enumerate(self.formulas):
            if g.key == old:
                self.formulas[i] = f
                break
        else:
            self.formulas.append(f)

    def remove_formula(self, key: str) -> bool:
        n = len(self.formulas)
        self.formulas = [f for f in self.formulas if f.key != key]
        return len(self.formulas) != n

    def users_of(self, key: str) -> list[str]:
        """Formeln und Vorlagen, die ``key`` benutzen (Warnung vor dem Löschen)."""
        pat = re.compile(rf"\b{re.escape(key)}\b")
        res = [f"Formel {f.key}" for f in self.formulas if f.key != key and pat.search(f.expr)]
        for p in self.presets.values():
            s = p.spec
            if any(v and pat.search(v) for v in (s.x, s.y, s.color, s.where)):
                res.append(f"Vorlage {p.label}")
        return res

    # Vorlagen ----------------------------------------------------------------------------
    def new_preset_key(self, label: str) -> str:
        """Schlüssel für eine neue Vorlage (nicht gleich einer eingebauten)."""
        key = slug(label)
        return key if key not in PRESETS else f"eigene_{key}"

    def set_preset(self, label: str, spec: PlotSpec, key: str | None = None) -> Preset:
        key = key or self.new_preset_key(label)
        if key in PRESETS:
            raise ValueError(f"{key} ist eine eingebaute Vorlage")
        p = self.presets[key] = Preset(key, label, spec)
        return p

    def remove_preset(self, key: str) -> bool:
        return self.presets.pop(key, None) is not None
