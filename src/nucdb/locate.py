"""Fundort der Datenbank, der lokalen Datenbank des Nutzers und der Ergänzungsdatenbank (Spezifikation 2 und 8).

Bewusst ohne Umgebungsvariable und ohne Zusatzpakete. Unter Linux wird ``XDG_DATA_HOME``
beachtet, falls gesetzt, das entspricht dem Standard-Datenordner (sonst ``~/.local/share``).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

MANIFEST = "manifest.json"
PACKAGE_DATA = Path(__file__).with_name("data")


def _user_data_root() -> Path:
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def user_config_dir() -> Path:
    """Ordner für Benutzereinstellungen von NucDB (z. B. eigene Plot-Formeln und -Vorlagen)."""
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "NucDB"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "NucDB"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "nucdb"


def user_cache_dir() -> Path:
    """Cache-Ordner von NucDB (Kacheln der Nuklidkarte, Zeilenindex großer Dateien); darf jederzeit gelöscht werden."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "nucdb"


def nucoffice_candidates() -> list[Path]:
    """Mögliche NucOffice-Datenordner: zuerst Benutzer-, dann systemweite Installation."""
    if sys.platform.startswith("win"):
        user = _user_data_root() / "NucOffice" / "data" / "nucdb"
        system = Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "NucOffice" / "data" / "nucdb"
    elif sys.platform == "darwin":
        user = _user_data_root() / "NucOffice" / "data" / "nucdb"
        system = Path("/Library/Application Support/NucOffice/data/nucdb")
    else:
        user = _user_data_root() / "nucoffice" / "data" / "nucdb"
        system = Path("/opt/nucoffice/data/nucdb")
    return [user, system]


def user_sources_dir() -> Path:
    """Ordner der Rohdaten, die der Nutzer selbst geladen hat (je Quelle ein Unterordner, siehe local_sources)."""
    return _user_data_root() / "nucdb-sources"


def user_local_database() -> Path:
    """Lokale Datenbank des Nutzers: Grunddatenbank + selbst geladene, nicht weitergebbare Quellen."""
    return _user_data_root() / "nucdb-local"


def _usable_local() -> Path | None:
    """Die lokale Datenbank des Nutzers, wenn es sie gibt und ihr Schema passt (sonst gilt die Grunddatenbank)."""
    p = user_local_database()
    if not is_database(p):
        return None
    import json
    from . import schema
    try:
        version = str(json.loads((p / MANIFEST).read_text(encoding="utf-8")).get("schema_version", "0.0.0"))
    except (OSError, ValueError, AttributeError):
        return None
    return p if schema.is_compatible(version) else None


def base_database() -> Path | None:
    """Grunddatenbank ohne die lokale des Nutzers: NucOffice-Datenordner, sonst die mitgelieferte."""
    return nucoffice_database() or packaged_database()


def default_overlay_dir() -> Path:
    """Ordner der gemeinsamen Ergänzungsdatenbank aller Tools."""
    return _user_data_root() / "nucdb-user"


def nucoffice_database() -> Path | None:
    """Datenbank im NucOffice-Datenordner (Benutzer vor System), falls NucOffice installiert ist."""
    return next((c for c in nucoffice_candidates() if is_database(c)), None)


def packaged_database() -> Path | None:
    """Mit dem Paket (bzw. Programmpaket) mitgelieferte Grunddatenbank."""
    return PACKAGE_DATA if is_database(PACKAGE_DATA) else None


def is_database(path: Path) -> bool:
    return (Path(path) / MANIFEST).is_file()


def find_database(path: str | os.PathLike | None = None) -> Path:
    """Datenbankordner nach der Reihenfolge aus Spezifikation 2 bestimmen."""
    if path is not None:
        p = Path(path).expanduser()
        if p.is_file() and p.name == MANIFEST:
            p = p.parent
        if not is_database(p):
            raise FileNotFoundError(f"Keine NucDB-Datenbank (manifest.json fehlt): {p}")
        return p
    local = _usable_local()
    if local is not None:
        return local
    for cand in nucoffice_candidates():
        if is_database(cand):
            return cand
    if is_database(PACKAGE_DATA):
        return PACKAGE_DATA
    raise FileNotFoundError("Keine NucDB-Datenbank gefunden (weder NucOffice-Datenordner noch "
                            "mitgelieferte Momentaufnahme)")
