"""Programmpaket bauen: NucDB ohne Python-Installation (TOOL-SPEC 12; nur für eigene Systeme, wird nicht veröffentlicht).

    pip install -e ".[gui,chart,bundle]"        # einmalig, in der venv
    python tools/make_exe.py                     # -> dist/NucDB/ und dist/NucDB-<version>-<os>-<arch>.zip
    python tools/make_exe.py --no-chart          # ohne Nuklidkarten-Aufbereitung (kleiner)
    python tools/make_exe.py --appimage          # Linux: zusätzlich dist/NucDB-<version>-x86_64.AppImage

Enthalten: Editor mit Plots und Nuklidkarte, Kommandozeile, Übersetzungen, Kurzanleitung, HTML-Doku, die
mitgelieferte Grunddatenbank (src/nucdb/data) und die Lizenztexte aller mitgepackten Bibliotheken (licenses/).
Start ohne Argumente öffnet den Editor, mit Argumenten die Kommandozeile (``NucDB info``, ``NucDB editor ORDNER``).
Unter Windows hat das Fenster-Programm keine Konsole, deshalb liegt dort zusätzlich ``nucdb-cli.exe`` im Ordner.
Nach dem Bauen läuft ``--selftest`` (Start, Datenbank, Doku, Übersetzungen, Kommandozeile).

Gebaut wird immer für das System, auf dem das Skript läuft (Windows-Paket nur unter Windows). Ein Ordner statt einer
Einzeldatei: startet schneller, weil nicht bei jedem Start ~32 MB Datenbank und Qt entpackt werden müssen. Für das
AppImage muss ``appimagetool`` im PATH liegen (oder Umgebungsvariable APPIMAGETOOL); ohne bleibt der Ordner
``build/NucDB.AppDir``. Nichts wird signiert.

Programmdateien werden nicht veröffentlicht (nur Quellcode). Wer eine weitergibt: NucDB ist GPL, PyMuPDF AGPL,
Qt/PySide6 LGPL, Daten siehe DATA-LICENSE.md – Quellcode und Lizenzen gehören dazu.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "NucDB"              # Fenster-Programm (NucDB.exe); Konsole unter Windows: nucdb-cli.exe
CLI_NAME = "nucdb-cli"
EXTRAS = ("gui", "chart")   # Abhängigkeiten, deren Lizenzen mitkommen


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def platform_tag() -> str:
    system = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}.get(platform.system(), platform.system().lower())
    arch = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64" if system == "windows" else "x86_64"}.get(arch, arch)
    return f"{system}-{arch}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-chart", action="store_true", help="ohne pymupdf/pyvips")
    ap.add_argument("--no-zip", action="store_true", help="kein ZIP erzeugen")
    ap.add_argument("--appimage", action="store_true", help="Linux: zusätzlich ein AppImage bauen")
    ap.add_argument("--cli-exe", action="store_true",
                    help="eigenes Konsolenprogramm nucdb-cli dazulegen (unter Windows immer)")
    ap.add_argument("--no-selftest", action="store_true", help="Selbsttest nach dem Bauen auslassen")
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
    if not (ROOT / "src" / "nucdb" / "docs" / "index.html").is_file():
        print("HTML-Doku fehlt: python tools/build_docs.py", file=sys.stderr)
        return 1
    windows = platform.system() == "Windows"
    dist, work = ROOT / "dist", ROOT / "build" / "pyinstaller"
    out = dist / NAME
    common = ["--onedir", "--noconfirm", "--clean", "--workpath", str(work), "--specpath", str(work),
              *_data_args(), "--collect-submodules", "nucdb",
              "--exclude-module", "xlrd", "--exclude-module", "pytest", "--exclude-module", "tkinter"]
    if a.no_chart:
        common += ["--exclude-module", "pymupdf", "--exclude-module", "fitz", "--exclude-module", "pyvips"]
    else:
        missing = [m for m in ("pymupdf", "pyvips") if not _importable(m)]
        if missing:
            print(f"Für die Nuklidkarte fehlt {', '.join(missing)} (Extra chart) – oder --no-chart.", file=sys.stderr)
            return 2
        common += ["--collect-all", "pyvips", "--hidden-import", "_libvips"]
        # pymupdf: Hook aus pyinstaller-hooks-contrib; KI-Zusätze (onnxruntime) nicht mitnehmen
        for m in ("pymupdf4llm", "pymupdf_layout", "onnxruntime", "pymupdf.layout"):
            common += ["--exclude-module", m]
        libs = _pyvips_binary_libs()
        if libs:
            common += ["--add-binary", f"{libs}{os.pathsep}{libs.name}"]
    pyi.run([str(ROOT / "tools" / "exe_entry.py"), "--name", NAME, "--windowed", "--distpath", str(dist), *common])
    if windows or a.cli_exe:                    # Konsolenprogramm in denselben Ordner (teilt _internal/)
        cli_dist = ROOT / "build" / "cli-dist"
        pyi.run([str(ROOT / "tools" / "exe_entry.py"), "--name", CLI_NAME, "--console", "--distpath", str(cli_dist),
                 *common])
        _merge(cli_dist / CLI_NAME, out)
    _licenses(out / "licenses", chart=not a.no_chart)
    print(f"Fertig: {out}")
    if not a.no_selftest and (rc := selftest(out)) != 0:
        print("Selbsttest fehlgeschlagen", file=sys.stderr)
        return rc
    tag = f"{NAME}-{version()}-{platform_tag()}"
    if not a.no_zip:
        z = shutil.make_archive(str(dist / tag), "zip", out.parent, out.name)
        print(f"ZIP:      {z}")
    if a.appimage:
        if platform.system() != "Linux":
            print("AppImage nur unter Linux", file=sys.stderr)
            return 2
        img = appimage(out)
        if img is None:
            return 1
        print(f"AppImage: {img}")
    return 0


def _data_args() -> list[str]:
    src, sep = ROOT / "src" / "nucdb", os.pathsep
    args = ["--add-data", f"{src / 'data'}{sep}nucdb/data",
            "--add-data", f"{src / 'gui' / 'i18n_en.json'}{sep}nucdb/gui",
            "--add-data", f"{src / 'docs'}{sep}nucdb/docs"]
    for f in ("LICENSE", "DATA-LICENSE.md", "README.md", "CHANGELOG.md"):
        if (ROOT / f).is_file():
            args += ["--add-data", f"{ROOT / f}{sep}."]
    return args


def _merge(src: Path, dest: Path) -> None:
    """Programm aus einem zweiten PyInstaller-Lauf dazulegen; fehlende Teile aus dessen _internal/ übernehmen."""
    for p in src.iterdir():
        if p.is_file():
            shutil.copy2(p, dest / p.name)
    inner = src / "_internal"
    for p in inner.rglob("*"):
        target = dest / "_internal" / p.relative_to(inner)
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)


# --- Lizenzen ----------------------------------------------------------------------------------
_LICENSE_FILE = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$|(^|/)licenses?/", re.IGNORECASE)


def runtime_distributions(chart: bool = True) -> list:
    """Installierte Pakete, die das Programm braucht: Abhängigkeiten von nucdb[gui,chart], rekursiv."""
    import importlib.metadata as md
    from packaging.requirements import Requirement
    extras = {"gui"} | ({"chart"} if chart else set())
    todo, seen, out = [("nucdb", frozenset(extras))], set(), []
    while todo:
        name, ex = todo.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        if key != "nucdb":
            out.append(dist)
        for raw in dist.requires or ():
            req = Requirement(raw)
            if req.marker and not any(req.marker.evaluate({"extra": e}) for e in (ex or {""})):
                continue
            todo.append((req.name, frozenset(req.extras)))
    return sorted(out, key=lambda d: d.metadata["Name"].lower())


#: Volltexte für Pakete, die nur einen Lizenznamen mitbringen (z. B. PySide6), soweit das System sie hat
_COMMON = {"LGPL-3": ("LGPL-3", "GPL-3"), "AGPL-3": ("AGPL-3",), "GPL-3": ("GPL-3",), "GPL-2": ("GPL-2",),
           "Apache": ("Apache-2.0",)}


def _pyz_modules() -> set[str]:
    """Top-Level-Module im Python-Archiv des Programms (reine Python-Pakete liegen dort, nicht in _internal/)."""
    toc = ROOT / "build" / "pyinstaller" / NAME / "PYZ-00.toc"
    if not toc.is_file():
        return set()
    return {m.split(".")[0] for m in re.findall(r"\(\s*'([A-Za-z0-9_.]+)'", toc.read_text(encoding="utf-8"))}


def _bundled(dist, internal: Path, modules: set[str]) -> bool:
    """Liegt etwas von diesem Paket im Programmpaket (Modul im Archiv oder Datei/Ordner in _internal/)?"""
    tops = {str(f).replace(chr(92), "/").split("/")[0] for f in dist.files or ()}
    tops = {t.split(".")[0] if t.endswith((".py", ".so", ".pyd")) else t for t in tops
            if not t.endswith((".dist-info", ".egg-info", ".data")) and t not in ("..", "")}
    return any(t in modules or (internal / t).exists() or any(internal.glob(t + ".*")) for t in tops)


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if re.search(r"[A-Za-z]", line):
            return line.strip()[:80]
    return ""


def _licenses(dest: Path, chart: bool = True) -> None:
    """Lizenztexte der mitgepackten Bibliotheken und von Python nach licenses/ (TOOL-SPEC 12.3)."""
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    internal = dest.parent / "_internal"
    modules = _pyz_modules()
    lines = ["Mitgepackte Bibliotheken / bundled libraries", ""]
    for dist in runtime_distributions(chart):
        if internal.is_dir() and not _bundled(dist, internal, modules):
            continue                             # z. B. ausgeschlossene KI-Zusätze von pymupdf
        name, ver = dist.metadata["Name"], dist.version
        lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        lines.append(f"{name} {ver}: {_first_line(lic) or 'siehe Dateien / see files'}")
        sub = dest / f"{name}-{ver}"
        for f in dist.files or ():
            if _LICENSE_FILE.search(str(f).replace(chr(92), "/")) and not str(f).endswith((".py", ".pyc")):
                p = Path(dist.locate_file(f))
                if p.is_file():
                    sub.mkdir(exist_ok=True)
                    shutil.copy2(p, sub / p.name if not (sub / p.name).exists() else sub / f"{p.parent.name}-{p.name}")
        if not sub.exists():                     # nur ein Lizenzname in den Metadaten: den und, wenn vorhanden, Volltexte
            sub.mkdir()
            urls = [u for k, u in dist.metadata.items() if k in ("Home-page", "Project-URL")]
            (sub / "LICENSE-INFO.txt").write_text(f"{name} {ver}\nLicense: {lic}\n" + "\n".join(urls) + "\n",
                                                  encoding="utf-8")
            for key, texts in _COMMON.items():
                if key in lic:
                    for t in texts:
                        src = Path("/usr/share/common-licenses") / t
                        if src.is_file():
                            shutil.copy2(src, sub / f"{t}.txt")
    for cand in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE",
                 Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt",
                 Path("/usr/share/doc") / f"python{sys.version_info.major}.{sys.version_info.minor}" / "copyright"):
        if cand.is_file():
            shutil.copy2(cand, dest / "Python-LICENSE.txt")
            break
    lines.append(f"Python {platform.python_version()}: PSF-2.0")
    for f in ("LICENSE", "DATA-LICENSE.md"):
        if (ROOT / f).is_file():
            shutil.copy2(ROOT / f, dest / f"NucDB-{f}")
    (dest / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- Selbsttest und AppImage -------------------------------------------------------------------
def selftest(folder: Path) -> int:
    """Gebautes Programm mit --selftest starten (unter Windows das Konsolenprogramm, das eine Ausgabe hat)."""
    exe = folder / (f"{CLI_NAME}.exe" if platform.system() == "Windows" else NAME)
    if not exe.exists():
        exe = folder / CLI_NAME
    env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    r = subprocess.run([str(exe), "--selftest"], env=env, capture_output=True, text=True, timeout=300)
    print(r.stdout, end="")
    if r.returncode:
        print(r.stderr, file=sys.stderr)
    return r.returncode


DESKTOP = """[Desktop Entry]
Type=Application
Name=NucDB
GenericName=Nuclide database editor
Comment=Nuclide database: editor, plots, nuclide chart
Exec=NucDB
Icon=nucdb
Categories=Science;Physics;Education;
Terminal=false
"""

APPRUN = """#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/NucDB/NucDB" "$@"
"""


def appimage(folder: Path) -> Path | None:
    """AppDir zusammenstellen und mit appimagetool zu dist/NucDB-<version>-<arch>.AppImage packen."""
    appdir = ROOT / "build" / f"{NAME}.AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    (appdir / "usr" / "lib").mkdir(parents=True)
    shutil.copytree(folder, appdir / "usr" / "lib" / NAME, symlinks=True)
    (appdir / "AppRun").write_text(APPRUN, encoding="utf-8")
    (appdir / "AppRun").chmod(0o755)
    (appdir / "nucdb.desktop").write_text(DESKTOP, encoding="utf-8")
    shutil.copy2(ROOT / "tools" / "nucdb.svg", appdir / "nucdb.svg")
    tool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool") or shutil.which("appimagetool-x86_64.AppImage")
    if not tool:
        print(f"appimagetool nicht gefunden (PATH oder APPIMAGETOOL); AppDir liegt in {appdir}", file=sys.stderr)
        return None
    arch = platform.machine()
    img = ROOT / "dist" / f"{NAME}-{version()}-{arch}.AppImage"
    env = dict(os.environ, ARCH=arch, APPIMAGE_EXTRACT_AND_RUN="1")    # ohne FUSE lauffähig
    r = subprocess.run([tool, "--no-appstream", str(appdir), str(img)], env=env)
    return img if r.returncode == 0 and img.is_file() else None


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
