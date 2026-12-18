"""Eigene Programmdatei des Editors bauen (Ordner mit NucDB-Editor[.exe], ohne Python-Installation).

    pip install -e ".[gui,chart,bundle]"        # einmalig, in der venv
    python tools/make_exe.py                     # -> dist/NucDB-Editor/ und dist/NucDB-Editor-<os>.zip
    python tools/make_exe.py --no-chart          # ohne Nuklidkarten-Aufbereitung (kleiner)

Enthalten: Editor mit Plots und Nuklidkarte, die mitgelieferte Grunddatenbank (src/nucdb/data) und
die HTML-Doku. Ohne Kommandozeile. Gebaut wird immer für das System, auf dem das Skript läuft
(Windows-Datei nur unter Windows). Ein Ordner statt einer Einzeldatei: startet schneller, weil
nicht bei jedem Start ~32 MB Datenbank und Qt entpackt werden müssen.

Programmdateien werden nicht veröffentlicht (nur Quellcode). Wer eine weitergibt: NucDB ist GPL,
PyMuPDF AGPL, Daten siehe DATA-LICENSE.md – Quellcode und Lizenzen gehören dazu.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "NucDB-Editor"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-chart", action="store_true", help="ohne pymupdf/pyvips")
    ap.add_argument("--no-zip", action="store_true", help="kein ZIP erzeugen")
    a = ap.parse_args(argv)
    try:
        import PyInstaller.__main__ as pyi
    except ImportError:
        print('PyInstaller fehlt: python -m pip install -e ".[gui,chart,bundle]"', file=sys.stderr)
        return 2
    data = ROOT / "src" / "nucdb" / "data"
    if not (data / "manifest.json").is_file():
        print(f"Keine Datenbank in {data}", file=sys.stderr)
        return 1
    sep = os.pathsep
    args = [str(ROOT / "tools" / "exe_entry.py"), "--name", NAME, "--windowed", "--onedir", "--noconfirm",
            "--clean", "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build" / "pyinstaller"),
            "--specpath", str(ROOT / "build" / "pyinstaller"),
            "--add-data", f"{data}{sep}nucdb/data",
            "--add-data", f"{ROOT / 'src' / 'nucdb' / 'gui' / 'i18n_en.json'}{sep}nucdb/gui",
            "--collect-submodules", "nucdb",
            "--exclude-module", "xlrd", "--exclude-module", "pytest",
            "--exclude-module", "tkinter"]
    for f in ("LICENSE", "DATA-LICENSE.md", "README.md"):
        if (ROOT / f).is_file():
            args += ["--add-data", f"{ROOT / f}{sep}."]
    if (ROOT / "src" / "nucdb" / "docs" / "index.html").is_file():
        args += ["--add-data", f"{ROOT / 'src' / 'nucdb' / 'docs'}{sep}nucdb/docs"]
    if a.no_chart:
        args += ["--exclude-module", "pymupdf", "--exclude-module", "fitz", "--exclude-module", "pyvips"]
    else:
        missing = [m for m in ("pymupdf", "pyvips") if not _importable(m)]
        if missing:
            print(f"Für die Nuklidkarte fehlt {', '.join(missing)} (Extra chart) – oder --no-chart.", file=sys.stderr)
            return 2
        args += ["--collect-all", "pyvips", "--hidden-import", "_libvips"]
        # pymupdf: Hook aus pyinstaller-hooks-contrib; KI-Zusätze (onnxruntime) nicht mitnehmen
        for m in ("pymupdf4llm", "pymupdf_layout", "onnxruntime", "pymupdf.layout"):
            args += ["--exclude-module", m]
        libs = _pyvips_binary_libs()
        if libs:
            args += ["--add-binary", f"{libs}{sep}{libs.name}"]
    pyi.run(args)
    out = ROOT / "dist" / NAME
    print(f"Fertig: {out}")
    if not a.no_zip:
        tag = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}.get(platform.system(), platform.system())
        z = shutil.make_archive(str(ROOT / "dist" / f"{NAME}-{tag}-{platform.machine().lower()}"), "zip",
                                out.parent, out.name)
        print(f"ZIP:    {z}")
    return 0


def _importable(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:  # noqa: BLE001 - pyvips: OSError, wenn libvips fehlt
        return False


def _pyvips_binary_libs() -> Path | None:
    """Ordner pyvips_binary.libs (libvips und Abhängigkeiten aus dem Wheel), falls vorhanden."""
    import sysconfig
    p = Path(sysconfig.get_paths()["purelib"]) / "pyvips_binary.libs"
    return p if p.is_dir() else None


if __name__ == "__main__":
    raise SystemExit(main())
