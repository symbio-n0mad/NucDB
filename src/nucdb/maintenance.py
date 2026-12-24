"""Pflege der zentralen Datenbank: Grundgerüst erzeugen, Manifest aktualisieren.

Wird vom Editor, von den Importern und von ``nucdb manifest`` verwendet, nicht von Konsumenten.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from pathlib import Path

from . import elements, schema
from .fileformat import atomic_write_text, read_file, read_json, sha256_of, write_file
from .locate import MANIFEST
from .physics import ELECTRON_MASS_KEV, PAIR_THRESHOLD_KEV

BUILTIN_SOURCE = "NucDB"

#: Nur der eigene Anteil steht unter CC BY 4.0, für die Quelldaten gelten deren Bedingungen (DATA-LICENSE.md)
DATA_LICENSE = "CC-BY-4.0 (nur NucDB-Anteil); Quelldaten: Bedingungen je Quelle in sources.json"

#: Quellen, die schon das Grundgerüst braucht
BASE_SOURCES = [
    {
        "key": BUILTIN_SOURCE,
        "title": "NucDB – feste Definitionen (Elementnamen, abgeleitete Sonderlinien)",
        "publisher": "NucDB-Projekt", "url": "https://github.com/symbio-n0mad/NucDB",
        "license": "CC-BY-4.0", "redistributable": True,
        "citation": "NucDB, https://github.com/symbio-n0mad/NucDB",
    },
    {
        "key": "CODATA2018",
        "title": "CODATA Recommended Values of the Fundamental Physical Constants: 2018",
        "authors": "E. Tiesinga, P. J. Mohr, D. B. Newell, B. N. Taylor",
        "publisher": "Rev. Mod. Phys. 93, 025010 (2021)", "year": 2021,
        "doi": "10.1103/RevModPhys.93.025010", "url": "https://physics.nist.gov/cuu/Constants/",
        "license": "Fakten, frei zitierbar", "redistributable": True,
        "citation": "E. Tiesinga et al., CODATA Recommended Values of the Fundamental Physical "
                    "Constants: 2018, Rev. Mod. Phys. 93, 025010 (2021)",
    },
    {
        "key": "XDB2009",
        "title": "X-Ray Data Booklet, 3rd edition, Table 1-2 (Photon energies of principal K-, L- and "
                 "M-shell emission lines)",
        "authors": "A. C. Thompson et al.", "publisher": "Lawrence Berkeley National Laboratory",
        "year": 2009, "url": "https://xdb.lbl.gov/", "license": "Fakten, frei zitierbar",
        "redistributable": True,
        "citation": "A. C. Thompson et al., X-Ray Data Booklet, 3rd ed., LBNL (2009)",
    },
]

#: Anfangsbestand der skalaren Größen (Spezifikation 4.3)
BASE_QUANTITIES = [
    ("mass_u", "u", "real", "Atommasse (inkl. Elektronen); Zahlenwert = Molmasse in g/mol"),
    ("mass_excess_kev", "keV", "real", "Massenexzess (M − A·u)·c²"),
    ("binding_energy_per_nucleon_kev", "keV", "real", "Bindungsenergie pro Nukleon"),
    ("half_life_s", "s", "real", "Halbwertszeit"),
    ("level_energy_kev", "keV", "real", "Anregungsenergie (Isomere)"),
    ("spin_parity", "", "text", "Spin und Parität, z. B. '5+'"),
    ("abundance_percent", "%", "real", "Natürliche Isotopenhäufigkeit (Atomprozent)"),
    ("sigma_capture_b", "b", "real", "Thermischer Neutroneneinfangquerschnitt (2200 m/s)"),
    ("resonance_integral_b", "b", "real", "Resonanzintegral für Neutroneneinfang"),
    ("q_beta_minus_kev", "keV", "real", "Q-Wert des β⁻-Zerfalls"),
    ("q_alpha_kev", "keV", "real", "Q-Wert des α-Zerfalls"),
    ("q_ec_kev", "keV", "real", "Q-Wert des Elektroneneinfangs"),
]

#: Sonderlinien (Spezifikation 4.8). Pb-Röntgenenergien aus dem X-Ray Data Booklet.
BASE_SPECIAL_LINES = [
    {"kind": "annihilation", "energy_kev": ELECTRON_MASS_KEV, "source": "CODATA2018",
     "description": "Vernichtungsstrahlung (m_e c²); im Spektrum durch Doppler-Effekt verbreitert"},
    {"kind": "sum", "energy_kev": PAIR_THRESHOLD_KEV, "source": "CODATA2018",
     "description": "Summenpeak 2 × 511 keV (beide Vernichtungsquanten im Detektor)"},
    {"kind": "single_escape", "offset_kev": -ELECTRON_MASS_KEV, "source": "CODATA2018",
     "description": "Single-Escape-Peak E − 511 keV (nur für E > 1022 keV)"},
    {"kind": "double_escape", "offset_kev": -PAIR_THRESHOLD_KEV, "source": "CODATA2018",
     "description": "Double-Escape-Peak E − 1022 keV (nur für E > 1022 keV)"},
    {"kind": "xray_fluorescence", "energy_kev": 72.8042, "origin": "Pb", "xray_line": "Ka2",
     "source": "XDB2009", "description": "Pb Kα2 – Röntgenfluoreszenz der Bleiabschirmung"},
    {"kind": "xray_fluorescence", "energy_kev": 74.9694, "origin": "Pb", "xray_line": "Ka1",
     "source": "XDB2009", "description": "Pb Kα1 – Röntgenfluoreszenz der Bleiabschirmung"},
    {"kind": "xray_fluorescence", "energy_kev": 84.936, "origin": "Pb", "xray_line": "Kb1",
     "source": "XDB2009", "description": "Pb Kβ1 – Röntgenfluoreszenz der Bleiabschirmung"},
    {"kind": "backscatter", "source": BUILTIN_SOURCE,
     "description": "Rückstreupeak E / (1 + 2E/m_e c²), berechnet mit nucdb.physics.backscatter"},
    {"kind": "compton_edge", "source": BUILTIN_SOURCE,
     "description": "Compton-Kante 2E² / (m_e c² + 2E), berechnet mit nucdb.physics.compton_edge"},
]


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def create_base(root: str | Path, *, data_version: str | None = None) -> Path:
    """Grundgerüst einer Datenbank erzeugen bzw. die festen Teile darin auffrischen.

    Schreibt Quellen, Größen, Elemente (Namen) und Sonderlinien. Vorhandene Datensätze anderer
    Quellen (z. B. aus Importern) bleiben erhalten.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)

    def merge(name: str, new: list[dict], key) -> None:
        p = root / f"{name}.json"
        old = read_file(p)[1] if p.is_file() else []
        new_keys = {key(r) for r in new}
        write_file(p, name, [r for r in old if key(r) not in new_keys] + new)

    merge("sources", BASE_SOURCES, lambda r: r.get("key"))
    merge("quantities", [{"quantity": q, "unit": u, "dtype": t, "description": d}
                         for q, u, t, d in BASE_QUANTITIES], lambda r: r.get("quantity"))
    # Elemente: Namen aus der festen Tabelle, vorhandene Messwerte (Atomgewichte …) bleiben
    p = root / "elements.json"
    old = {r.get("z"): r for r in (read_file(p)[1] if p.is_file() else [])}
    els = []
    for z, sym, en, de in elements.all_elements():
        rec = dict(old.get(z, {}))
        rec.update({"z": z, "symbol": sym, "name_en": en, "name_de": de})
        rec.setdefault("source", BUILTIN_SOURCE)
        els.append(rec)
    write_file(p, "elements", els)
    # Sonderlinien des Grundgerüsts erneuern; kuratierte (andere Quellen) bleiben
    sp_path = root / "special_lines.json"
    base_sources = {r.get("source") for r in BASE_SPECIAL_LINES}
    kept = [r for r in (read_file(sp_path)[1] if sp_path.is_file() else []) if r.get("source") not in base_sources]
    write_file(sp_path, "special_lines", list(BASE_SPECIAL_LINES) + kept)
    for name in ("nuclides", "decay_modes", "decay_gamma", "decay_alpha", "decay_beta", "decay_electron",
                 "prompt_gamma", "activation_gamma", "isomer_feeding", "changelog"):
        if not (root / f"{name}.json").is_file():
            write_file(root / f"{name}.json", name, [])
    update_manifest(root, data_version=data_version)
    return root


#: Importgrenzen der verteilten Datenbank (Spezifikation 4.1)
IMPORT_LIMITS = {"min_intensity": 0.001, "min_intensity_sources": ["ENSDF-LiveChart"], "min_half_life_s": 1}
#: Lokale Datenbanken (``build --local``): alle ENSDF-Linien, alle Nuklide mit Zwischenspeicher
LOCAL_IMPORT_LIMITS = {"min_intensity": 0.0, "min_intensity_sources": ["ENSDF-LiveChart"], "min_half_life_s": 0}


def update_manifest(root: str | Path, *, data_version: str | None = None, **extra) -> dict:
    """Prüfsummen und Datensatzzahlen aller Dateien ins Manifest schreiben."""
    root = Path(root)
    mp = root / MANIFEST
    manifest = read_json(mp) if mp.is_file() else {}
    manifest.update({"format": "nucdb/manifest", "schema_version": schema.SCHEMA_VERSION})
    manifest["license"] = DATA_LICENSE
    manifest.setdefault("import", dict(IMPORT_LIMITS))          # build --local trägt eigene Grenzen ein
    manifest.setdefault("source_priority", ["DDEP", "ENSDF-LiveChart", "NUBASE2020", "AME2020"])
    if data_version:
        manifest["data_version"] = data_version
    manifest.setdefault("data_version", _dt.date.today().strftime("%Y.%m.0"))
    manifest.update(extra)
    files = {}
    for p in sorted(root.glob("*.json")):
        if p.name == MANIFEST:
            continue
        try:
            n = len(read_file(p)[1])
        except Exception:  # noqa: BLE001 - Manifest soll trotzdem entstehen; validate meldet den Fehler
            n = None
        files[p.name] = {"sha256": sha256_of(p), "records": n}
    manifest["files"] = files
    manifest["created_at"] = _now()
    atomic_write_text(mp, json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return manifest


#: Reihenfolge der Importer beim vollständigen Aufbau: (Name, Modul, Unterordner der Rohdaten).
#: DDEP muss vor LiveChart laufen, damit ``decay_source`` dort DDEP bleibt.
BUILD_STEPS = [
    ("ciaaw", "nucdb.importers.ciaaw", "ciaaw"),
    ("amdc2020", "nucdb.importers.amdc2020", "amdc2020"),
    ("ddep", "nucdb.importers.ddep", "ddep"),
    ("livechart", "nucdb.importers.livechart", "livechart"),
    ("placement", "nucdb.importers.placement", "livechart"),      # nach DDEP und LiveChart, gleicher Zwischenspeicher
    ("levels", "nucdb.importers.levels", "levels"),               # adoptierte Niveaus; ohne Zwischenspeicher übersprungen
    ("endf", "nucdb.importers.endf", "endf-b8.1"),
    ("pgaa", "nucdb.importers.pgaa_xls", "."),
    ("egaf", "nucdb.importers.egaf", "egaf"),                     # Daten aus pyEGAF, ohne Ordner übersprungen
]


#: Schritte nur für lokale Datenbanken (Quellen mit redistributable: false)
LOCAL_ONLY = frozenset({"ddep", "egaf", "levels", "placement", "pgaa"})


def build_all(root: str | Path, src_root: str | Path, *, data_version: str | None = None,
              download: bool = False, local: bool = False, curation: str | Path | None = None,
              log=print) -> None:
    """Datenbank vollständig neu aus den Rohdaten aufbauen (Grundgerüst + alle Importer).

    Der Zielordner wird zuerst geleert (nur ``*.json``), damit keine Reste alter Importe bleiben.
    Mit ``local=True`` kommen die nicht weitergebbaren Quellen dazu (DDEP, PGAA-Excel). Eine solche
    Datenbank darf nicht nach ``src/nucdb/data`` und nicht ins Repository.
    Zum Schluss wird der Kurationsordner ``curation`` (Korrekturen aus dem Editor) angewandt; in
    eine weitergebbare Datenbank nur Einträge aus weitergebbaren Quellen.
    """
    root = Path(root)
    if local and root.resolve() == (Path(__file__).parent / "data").resolve():
        raise ValueError("Eine lokale Datenbank (mit nicht weitergebbaren Quellen) darf nicht in "
                         "die mitgelieferte Momentaufnahme src/nucdb/data gebaut werden")
    import shutil
    final, src_root = Path(root), Path(src_root)
    old_json = list(final.glob("*.json")) if final.is_dir() else []
    if old_json and not (final / "manifest.json").is_file():
        raise ValueError(f"{final} enthält JSON-Dateien, aber kein manifest.json – das sieht nicht nach "
                         "einer NucDB aus; bitte einen leeren Ordner oder eine bestehende NucDB angeben")
    # in einen Nachbarordner bauen und erst am Ende tauschen: bricht ein Schritt ab, bleibt die alte DB
    root = final.parent / f".{final.name}.build"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    try:
        create_base(root, data_version=data_version)
        limits = LOCAL_IMPORT_LIMITS if local else IMPORT_LIMITS
        for name, _module, sub in BUILD_STEPS:
            if name in LOCAL_ONLY and not local:
                continue
            res = _run_step(root, name, src_root / sub, download=download, limits=limits, log=log)
            log(res["summary"])
        if curation is not None and Path(curation).is_dir():
            from .curation import apply
            counts = apply(curation, root, distributable=not local)
            log(f"Kuration {curation}: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "nichts zu tun"))
        update_manifest(root, data_version=data_version, **{"import": dict(limits)})
        final.mkdir(parents=True, exist_ok=True)
        for p in old_json:
            p.unlink()
        for p in root.glob("*.json"):
            os.replace(p, final / p.name)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _run_step(root: Path, name: str, src: Path, *, download: bool, limits: dict, log=print) -> dict:
    import importlib
    module = next(m for n, m, _sub in BUILD_STEPS if n == name)
    mod = importlib.import_module(module)
    if download:
        if name == "livechart":
            from .importers import livechart_fetch
            rc = livechart_fetch.main(["--db", str(root), "--out", str(src),
                                       "--min-half-life", str(limits["min_half_life_s"])])
            if rc:
                log("WARNUNG: Nicht alle LiveChart-Abfragen sind gelungen; diesen Nukliden fehlen Linien. "
                    "Den Download später wiederholen.")
        elif hasattr(mod, "fetch"):
            mod.fetch(src)
        elif name not in ("pgaa", "placement"):
            raise ValueError(f"Für {name} gibt es keinen Download")
    if name == "livechart":
        return mod.run(root, src, min_intensity=limits["min_intensity"], min_half_life_s=limits["min_half_life_s"])
    return mod.run(root, src)


def import_step(root: str | Path, name: str, src: str | Path, *, download: bool = False, log=print) -> dict:
    """Einen einzelnen Importschritt auf eine bestehende Datenbank anwenden (wie in build_all).

    Nicht weitergebbare Quellen (LOCAL_ONLY) werden nicht in die mitgelieferte Momentaufnahme
    geschrieben. Die Grenzen (Mindestintensität …) stammen aus dem Manifest der Datenbank.
    """
    root = Path(root)
    if name not in {n for n, _m, _s in BUILD_STEPS}:
        raise ValueError(f"Unbekannter Importer {name!r}")
    if name in LOCAL_ONLY and root.resolve() == (Path(__file__).parent / "data").resolve():
        raise ValueError(f"{name} ist nicht weitergebbar und darf nicht in src/nucdb/data importiert werden")
    if download and name in ("pgaa", "placement"):
        raise ValueError(f"Für {name} gibt es keinen Download")
    try:
        limits = dict(json.loads((root / "manifest.json").read_text(encoding="utf-8")).get("import") or {})
    except (OSError, ValueError, AttributeError):
        limits = {}
    limits = {**IMPORT_LIMITS, **limits}
    return _run_step(root, name, Path(src), download=download, limits=limits, log=log)
