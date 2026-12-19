"""Release bauen: Versionen prüfen, Tests, Weitergabefähigkeit, dann Pakete und Datenbank-ZIP.

    .venv/bin/python tools/make_release.py            # alles nach dist/
    .venv/bin/python tools/make_release.py --no-tests # z. B. im Workflow, wenn die Tests schon liefen
    .venv/bin/python tools/make_release.py --notes    # nur den CHANGELOG-Abschnitt der Version ausgeben

Ergebnis in ``dist/``: Wheel, Quellpaket, ``nucdb-data-<data_version>.zip`` (Ordner ``nucdb/`` mit
der verteilbaren Datenbank, für NucOffice) und ``SHA256SUMS``. Braucht das Paket ``build``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "nucdb" / "data"
DIST = ROOT / "dist"


def fail(msg: str) -> None:
    print(f"Fehler: {msg}", file=sys.stderr)
    raise SystemExit(1)


def versions() -> dict[str, str]:
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    init = re.search(r'^__version__ = "([^"]+)"', (ROOT / "src/nucdb/__init__.py").read_text(encoding="utf-8"), re.M)
    schema = re.search(r'^SCHEMA_VERSION = "([^"]+)"', (ROOT / "src/nucdb/schema.py").read_text(encoding="utf-8"), re.M)
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    return {"package": py, "init": init.group(1) if init else "?", "schema": schema.group(1) if schema else "?",
            "manifest_schema": manifest.get("schema_version", "?"), "data": manifest.get("data_version", "?")}


def changelog_section(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(version)}\b.*?$\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1).strip() if m else ""


def check(v: dict[str, str], tag: str | None) -> None:
    if v["package"] != v["init"]:
        fail(f"pyproject.toml ({v['package']}) und __init__.py ({v['init']}) haben verschiedene Versionen")
    if v["schema"] != v["manifest_schema"]:
        fail(f"SCHEMA_VERSION {v['schema']} passt nicht zum Manifest ({v['manifest_schema']})")
    if tag is not None and tag.lstrip("v") != v["package"]:
        fail(f"Tag {tag} passt nicht zur Paketversion {v['package']}")
    if not changelog_section(v["package"]):
        fail(f"CHANGELOG.md hat keinen Abschnitt für {v['package']}")


def run(*cmd: str) -> None:
    print("$", " ".join(cmd))
    if subprocess.run(cmd, cwd=ROOT).returncode != 0:
        fail(f"{cmd[0]} … fehlgeschlagen")


def data_zip(v: dict[str, str]) -> Path:
    """Verteilbare Datenbank als ZIP mit dem Ordner nucdb/ (Ziel: <NucOffice-Daten>/data/nucdb/)."""
    path = DIST / f"nucdb-data-{v['data']}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in sorted(DATA.glob("*.json")):
            zf.write(f, f"nucdb/{f.name}")
        for name in ("DATA-LICENSE.md",):
            zf.write(ROOT / name, f"nucdb/{name}")
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tag", help="Git-Tag, der zur Paketversion passen muss (z. B. v1.3.0)")
    p.add_argument("--no-tests", action="store_true")
    p.add_argument("--notes", action="store_true", help="nur die Release-Notizen ausgeben")
    args = p.parse_args(argv)
    v = versions()
    check(v, args.tag)
    if args.notes:
        print(f"Paket {v['package']} · Spezifikation {v['schema']} · Datenstand {v['data']}\n")
        print(changelog_section(v["package"]))
        return 0
    py = sys.executable
    if not args.no_tests:
        run(py, "-m", "pytest", "-q")
    run(py, "-m", "nucdb", "--no-overlay", "validate", str(DATA), "--distributable")
    for f in _own_files():               # nur eigene Dateien; das Programmpaket (make_exe.py) bleibt liegen
        f.unlink()
    run(py, "-m", "build", "--outdir", str(DIST))
    data_zip(v)
    sums = []
    for f in _own_files():
        sums.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}")
    (DIST / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    for f in _own_files() + [DIST / "SHA256SUMS"]:
        print(f"dist/{f.name:40s} {f.stat().st_size / 1e6:7.2f} MB")
    return 0


RELEASE_FILES = ("*.whl", "*.tar.gz", "nucdb-data-*.zip")


def _own_files() -> list[Path]:
    """Dateien des Releases in dist/ (ohne SHA256SUMS)."""
    if not DIST.is_dir():
        return []
    return sorted({f for pat in RELEASE_FILES for f in DIST.glob(pat) if f.is_file()})


if __name__ == "__main__":
    raise SystemExit(main())
