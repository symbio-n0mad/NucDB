"""Nicht weitergebbare Quellen auf dem Rechner des Nutzers laden (Spezifikation 4.12, KONZEPT Abschnitt 17).

NucDB verteilt diese Daten nicht. Wer sie nutzen will, holt sie selbst, und zwar nur auf ausdrücklichen Befehl:
DDEP vom LNHB (ein Download), EGAF aus dem installierten Paket pyEGAF, PGAA aus Dateien, die der Nutzer selbst im
Browser heruntergeladen hat. Vor dem Laden werden die Bedingungen der Quelle gezeigt und müssen angenommen werden.

Die Rohdaten liegen unter `<Benutzerdaten>/nucdb-sources/<Quelle>/`. Daraus entsteht die **lokale Datenbank des
Nutzers** `<Benutzerdaten>/nucdb-local/` = Grunddatenbank (NucOffice-Datenordner, sonst mitgeliefert) + diese Quellen,
mit denselben Importern wie `nucdb build --local`. Die Lese-API nimmt sie von selbst (Spezifikation 2). Alte Stände
bleiben nicht liegen: Neu geladene Dateien ersetzen die alten, Entfernen löscht sie.

NucDB baut keine Verbindung ins Internet von sich aus auf. Die Aktualität wird nur angezeigt (geladen am, Stand bei
der Herausgeberin); vergleichen (:func:`check`) und neu laden startet der Nutzer.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .locate import MANIFEST, base_database, user_local_database, user_sources_dir


class TermsNotAccepted(RuntimeError):
    """Die Bedingungen der Quelle wurden nicht angenommen."""


@dataclass(frozen=True)
class LoadableSource:
    """Eine Quelle, die der Nutzer selbst laden kann."""

    key: str            #: Schlüssel in sources.json
    step: str           #: Importschritt (maintenance.BUILD_STEPS)
    name: str           #: Kurzname auf der Kommandozeile
    title: str
    how: str            #: "download" (NucDB lädt auf Befehl), "package" (installiertes Paket), "files" (eigene Dateien)
    url: str
    terms: str          #: vor dem Laden zeigen
    hint: str = ""      #: wie man an die Daten kommt


SOURCES: dict[str, LoadableSource] = {s.key: s for s in (
    LoadableSource(
        "DDEP", "ddep", "ddep",
        "DDEP – Decay Data Evaluation Project (LNHB): Halbwertszeiten, Zerfallsarten, Gamma-, Röntgen- und Alphalinien, Betazweige",
        "download", "https://www.lnhb.fr/home/nuclear-data/nuclear-data-table/",
        "Bedingungen des LNHB (Auskunft 2026-12-24): Die Daten dürfen frei genutzt werden, aber nicht in Software, die "
        "verkauft wird. Sie dürfen nicht an andere weitergegeben werden, auch nicht in anderer Software. Wer DDEP-Werte "
        "zeigt oder verwendet, nennt je Nuklid die Quelle (Band der DDEP-Tabelle). Das LNHB bittet, die Daten aktuell "
        "zu halten (vergleichen: nucdb local check ddep).",
        "NucDB lädt die Archive All-nuclides_lara.zip und All-nuclides_Ensdf.zip und die Nuklidtabelle vom LNHB (rund 1 MB)."),
    LoadableSource(
        "EGAF", "egaf", "egaf",
        "EGAF – Evaluated Gamma-ray Activation File: Prompt-Gammas nach Neutroneneinfang, mit Niveauschema",
        "package", "https://github.com/AaronMHurst/python_egaf",
        "Der Code von pyEGAF steht unter BSD-Lizenz; ob die Daten weitergegeben werden dürfen, ist nicht geklärt. "
        "Deshalb nur für den eigenen Gebrauch, nicht weitergeben.",
        "Die Daten kommen mit dem Python-Paket pyEGAF (pip install pyEGAF, rund 115 MB); NucDB lädt nichts herunter."),
    LoadableSource(
        "PGAA-XLS", "pgaa", "pgaa",
        "PGAA-Datenbank (IAEA, Excel): Prompt-Gammas, Aktivierungslinien mit k0, Isotopen- und Elementdaten",
        "files", "https://www-nds.iaea.org/pgaa/",
        "Die Nutzungsbedingungen der PGAA-Seiten der IAEA sind nicht geklärt. Deshalb nur für den eigenen Gebrauch, "
        "nicht weitergeben.",
        "Die IAEA-Seite lässt keine Programme zu: die Excel-Dateien im Browser selbst laden und den Ordner angeben "
        "(Liste-promptgammas.xls, Liste-Gammas-Zerfall.xls, Liste-isotope-häufigkeiten.xls, Liste-Daten-Elemente.xls; "
        "zum Lesen wird xlrd gebraucht)."),
)}

STATE = "nucdb-state.json"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def lookup(name: str) -> LoadableSource:
    """Quelle nach Schlüssel oder Kurzname (ohne Groß-/Kleinschreibung)."""
    for s in SOURCES.values():
        if name.strip().lower() in (s.key.lower(), s.name):
            return s
    raise KeyError(f"Diese Quelle lässt sich nicht selbst laden: {name}; möglich: "
                   + ", ".join(s.name for s in SOURCES.values()))


def source_dir(key: str) -> Path:
    return user_sources_dir() / key


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(key: str, **fields) -> None:
    d = source_dir(key)
    d.mkdir(parents=True, exist_ok=True)
    state = {**_read_json(d / STATE), **fields}
    tmp = d / (STATE + ".part")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(d / STATE)


def is_loaded(key: str) -> bool:
    return (source_dir(key) / STATE).is_file()


def status(key: str) -> dict:
    """Stand einer Quelle: `loaded`, `retrieved_at` (geladen am), `accepted_at` (Bedingungen angenommen),
    `source_date` (Stand bei der Herausgeberin, soweit bekannt) und `problem` (z. B. pyEGAF fehlt)."""
    s = SOURCES[key]
    st = _read_json(source_dir(key) / STATE)
    out = {"key": key, "loaded": bool(st), "retrieved_at": st.get("retrieved_at"),
           "accepted_at": st.get("accepted_at"), "source_date": st.get("source_date"), "problem": None}
    if st and s.key == "DDEP":
        from .importers import ddep
        table = ddep.read_table(source_dir(key))
        out["source_date"] = (table.get("*") or {}).get("updated") or out["source_date"]
        if not (source_dir(key) / ddep.ARCHIVE).is_file():
            out["problem"] = f"{ddep.ARCHIVE} fehlt, bitte neu laden"
        elif not (source_dir(key) / ddep.ddep_beta.ARCHIVE).is_file():       # vor NucDB 1.9 geladen
            out["problem"] = "Betazweige fehlen noch, bitte neu laden"
    elif st and s.key == "EGAF":
        from .importers import egaf
        if egaf.data_dir() is None:
            out["problem"] = "pyEGAF ist nicht mehr installiert (pip install pyEGAF)"
    return out


def _need(accept: bool, s: LoadableSource) -> None:
    if not accept:
        raise TermsNotAccepted(f"{s.key}: Bitte zuerst die Bedingungen annehmen.\n{s.terms}")


def load(name: str, path: str | os.PathLike | None = None, *, accept: bool = False, get: Callable | None = None,
         log: Callable[[str], None] = print) -> Path:
    """Quelle laden (DDEP: Download vom LNHB; EGAF: aus pyEGAF; PGAA: aus dem Ordner `path`) und die lokale
    Datenbank neu bauen. `accept=True` heißt: Der Nutzer hat die Bedingungen (:attr:`LoadableSource.terms`)
    gesehen und angenommen. Liefert den Ordner der lokalen Datenbank."""
    s = lookup(name)
    _need(accept, s)
    d = source_dir(s.key)
    fields: dict = {"accepted_at": _now(), "retrieved_at": _now()}
    if s.key == "DDEP":
        from .importers import ddep
        if path is not None:
            raise ValueError("DDEP lädt NucDB selbst vom LNHB; eine Datei wird nicht gebraucht")
        log("Lade DDEP vom LNHB …")
        ddep.update(d, **({"get": get} if get else {}))
        fields["source_date"] = (ddep.read_table(d).get("*") or {}).get("updated")
    elif s.key == "EGAF":
        from .importers import egaf
        if path is not None:
            raise ValueError("EGAF kommt aus dem Paket pyEGAF; eine Datei wird nicht gebraucht")
        found = egaf.data_dir()
        if found is None:
            raise FileNotFoundError("EGAF kommt mit dem Python-Paket pyEGAF: pip install pyEGAF")
        d.mkdir(parents=True, exist_ok=True)
        fields["file_name"] = str(found)
    else:
        from .importers import pgaa_xls
        if path is None:
            raise ValueError(f"{s.key}: Ordner mit den selbst geladenen Excel-Dateien angeben")
        src = Path(path).expanduser()
        if src.is_file():
            src = src.parent
        missing = [f for f in pgaa_xls.FILES.values() if not (src / f).is_file()]
        if missing:
            raise FileNotFoundError(f"In {src} fehlt: {', '.join(missing)}")
        pgaa_xls._xlrd()                                     # vorher prüfen, ob sich .xls lesen lässt
        d.mkdir(parents=True, exist_ok=True)
        for f in pgaa_xls.FILES.values():
            tmp = d / (f + ".part")
            shutil.copyfile(src / f, tmp)
            tmp.replace(d / f)
        fields["retrieved_at"] = min(_dt.datetime.fromtimestamp((src / f).stat().st_mtime, _dt.timezone.utc)
                                     for f in pgaa_xls.FILES.values()).replace(microsecond=0).isoformat() \
            .replace("+00:00", "Z")
        fields["file_name"] = str(src)
    _write_state(s.key, **fields)
    return build(log=log)


def remove(name: str, *, log: Callable[[str], None] = print) -> Path | None:
    """Quelle mit allen Dateien löschen und die lokale Datenbank ohne sie neu bauen (ohne Quellen: auch löschen)."""
    s = lookup(name)
    shutil.rmtree(source_dir(s.key), ignore_errors=True)
    return build(log=log)


def check(name: str = "ddep", *, get: Callable | None = None) -> dict:
    """Stand mit der Herausgeberin vergleichen (baut eine Verbindung auf, nur auf Befehl). Bisher nur DDEP."""
    s = lookup(name)
    if s.key != "DDEP":
        raise ValueError(f"Für {s.key} gibt es keinen Abgleich")
    from .importers import ddep
    return ddep.check_updates(source_dir(s.key), **({"get": get} if get else {}))


def loaded() -> list[str]:
    return [k for k in SOURCES if is_loaded(k)]


def build(*, log: Callable[[str], None] = print) -> Path | None:
    """Lokale Datenbank aus der Grunddatenbank und allen geladenen Quellen neu bauen (ohne Netz).

    Ohne geladene Quelle wird sie gelöscht, dann gilt wieder die Grunddatenbank. Gebaut wird in einen
    Nachbarordner; bricht ein Schritt ab, bleibt die alte lokale Datenbank."""
    from . import maintenance
    from .fileformat import read_json
    target = user_local_database()
    keys = loaded()
    if not keys:
        if target.is_dir():
            shutil.rmtree(target)
            log(f"Lokale Datenbank gelöscht: {target}")
        return None
    base = base_database()
    if base is None:
        raise FileNotFoundError("Keine Grunddatenbank gefunden (weder NucOffice noch mitgeliefert)")
    base_manifest = read_json(base / MANIFEST)
    tmp = target.parent / f".{target.name}.build"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        for p in base.glob("*.json"):
            shutil.copyfile(p, tmp / p.name)
        steps = {SOURCES[k].step: k for k in keys}
        for step, _module, _sub in maintenance.BUILD_STEPS:      # Reihenfolge wie beim vollständigen Aufbau
            if step in steps:
                key = steps[step]
                res = maintenance.import_step(tmp, step, source_dir(key), log=log)
                log(res["summary"])
        info = {"base": str(base), "base_data_version": base_manifest.get("data_version"),
                "base_created_at": base_manifest.get("created_at"), "sources": keys, "built_at": _now()}
        maintenance.update_manifest(tmp, local=info)
        target.mkdir(parents=True, exist_ok=True)
        old = [p for p in target.glob("*.json") if not (tmp / p.name).is_file()]
        for p in tmp.glob("*.json"):
            if p.name != MANIFEST:
                os.replace(p, target / p.name)
        os.replace(tmp / MANIFEST, target / MANIFEST)            # zuletzt: erst dann gilt sie als fertig
        for p in old:
            p.unlink()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"Lokale Datenbank gebaut: {target} (Grundlage {base}, Datenstand {base_manifest.get('data_version')}; "
        f"Quellen: {', '.join(keys)})")
    return target


def info(location: str | os.PathLike, manifest: dict | None = None) -> dict | None:
    """Angaben zu einer lokalen Datenbank des Nutzers (Manifest-Block `local`) und ob sie veraltet ist
    (`stale`: die Grunddatenbank hat sich seitdem geändert oder fehlt; dann :func:`build` aufrufen)."""
    m = manifest if manifest is not None else _read_json(Path(location) / MANIFEST)
    loc = m.get("local") if isinstance(m, dict) else None
    if not isinstance(loc, dict):
        return None
    out = dict(loc)
    base = Path(str(loc.get("base") or ""))
    bm = _read_json(base / MANIFEST) if loc.get("base") else {}
    current = base_database()
    out["stale"] = (not bm or bm.get("data_version") != loc.get("base_data_version")
                    or bm.get("created_at") != loc.get("base_created_at")
                    or (current is not None and current.resolve() != base.resolve()))
    out["current_base"] = str(current) if current is not None else None
    out["current_base_data_version"] = _read_json(current / MANIFEST).get("data_version") if current else None
    return out
