"""Passende Installationsbefehle für fehlende Zusatzpakete (Extras) vorschlagen.

``nucdb`` liegt nicht auf PyPI – ``pip install 'nucdb[chart]'`` findet dort nichts. Der Vorschlag
nimmt deshalb die Quelle, aus der dieses nucdb installiert wurde (Quellordner oder Git-URL, PEP 610),
und den Python-Interpreter, der gerade läuft (richtige venv, auch unter Windows). Nur Standardbibliothek.
"""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import unquote, urlparse

REPO = "https://github.com/symbio-n0mad/NucDB.git"


def _quote(s: str) -> str:
    return f'"{s}"' if (os.name == "nt" or any(c in s for c in " []'")) else s


def _direct_url() -> dict:
    try:
        from importlib.metadata import distribution
        return json.loads(distribution("nucdb").read_text("direct_url.json") or "{}")
    except Exception:  # noqa: BLE001 - nicht installiert (z. B. PYTHONPATH), kaputte Metadaten …
        return {}


def _file_path(url: str) -> str:
    p = urlparse(url)
    path = unquote(p.path)
    if len(path) > 2 and path[0] == "/" and path[2] == ":":
        path = path[1:]                              # /C:/... -> C:/...
    if p.netloc and p.netloc != "localhost":
        path = f"//{p.netloc}{path}"                 # UNC-Pfad
    return path


def requirement(extra: str, info: dict | None = None) -> str:
    """pip-Argumente, die nucdb mit dem Extra aus derselben Quelle installieren."""
    info = _direct_url() if info is None else info
    url = info.get("url", "")
    if url.startswith("file:"):
        target = _quote(f"{_file_path(url)}[{extra}]")
        return ("-e " if info.get("dir_info", {}).get("editable") else "") + target
    vcs = info.get("vcs_info", {})
    if vcs.get("vcs") == "git" and url:
        ref = vcs.get("requested_revision") or vcs.get("commit_id")
        return _quote(f"nucdb[{extra}] @ git+{url}" + (f"@{ref}" if ref else ""))
    return _quote(f"nucdb[{extra}] @ git+{REPO}")


def install_hint(extra: str) -> str:
    """Befehl, der das Extra für genau diese Installation nachinstalliert (oder ein Hinweis)."""
    if getattr(sys, "frozen", False):
        return f"Dieses Programmpaket wurde ohne '{extra}' gebaut."
    return f"{_quote(sys.executable)} -m pip install {requirement(extra)}"
