"""Importer für DDEP (Decay Data Evaluation Project, LNHB) aus dem Lara-Archiv.

Quelle: ``All-nuclides_lara.zip`` von https://www.lnhb.fr/nuclides/ (eine Datei je Nuklid).
Übernommen werden Halbwertszeit, Zerfallsarten mit Anteilen, Gamma-, Röntgen- und Alpha-Linien.
Beta-Zweige enthalten die Lara-Dateien nicht; sie kommen aus ``All-nuclides_Ensdf.zip`` (:mod:`nucdb.importers.ddep_beta`),
Elektronen (Konversion, Auger) aus ENSDF (LiveChart).

Konventionen:

* Gammalinien werden vom angeregten Tochterkern ausgesandt (Spalte ``Origin``) und gehören zum
  zerfallenden Nuklid. Manche Lara-Dateien enthalten zusätzlich die Linien der ganzen Folgekette;
  die Spalte ``Parent`` nennt dann den Zerfall, der die Linie auslöst (Sr-90-Datei: 2186 keV mit
  Parent Y-90). Diese Linien werden dem Parent zugeordnet, nicht der Datei. Hat der Parent eine
  eigene DDEP-Datei, gilt diese; sonst (z. B. Th-227, I-132, U-233) werden die Linien aus der
  Mutterdatei übernommen. Die Intensitäten gelten pro Zerfall des Parent.
* Jahre werden mit 365.2422 d umgerechnet. DDEP gibt T½ zusätzlich in Sekunden an; bei allen
  eindeutig entscheidbaren Fällen bis auf einen passt das nur zum tropischen Jahr.
* ``a*``-Linien (β-verzögerte „long-range“ Alphas, z. B. aus angeregtem Po-212 beim Bi-212-Zerfall)
  gehören zum zerfallenden Nuklid und bekommen ``beta_delayed: true``.
* Intensitäten in % werden zu Bruchteilen. Röntgengruppen mit Energiebereich (``20.07 - 23.17``)
  bekommen die Mitte als ``energy_kev`` und den Bereich in ``energy_range_kev``.
* Der α-Anteil steht in Lara gekürzt (Po-210: "1" statt 100 %) und wird daher als 100 % minus der
  übrigen Zweige berechnet; ebenso ein einzelner auf 0 gerundeter Zweig (Bi-214: α = 0.021 %).
* Alle Nuklide aus DDEP bekommen ``decay_source: "DDEP"`` (Spezifikation 4.5).
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
import zipfile
from decimal import Decimal
from pathlib import Path

from .. import names, units
from . import common, ddep_beta

SOURCE = "DDEP"
ARCHIVE = "All-nuclides_lara.zip"
URL = "https://www.lnhb.fr/nuclides/All-nuclides_lara.zip"
#: Nuklidtabelle des LNHB: je Nuklid Band der Veröffentlichung ("in") und letzte Änderung ("lastEntry")
TABLE = "nucleides.json"
TABLE_URL = "https://www.lnhb.fr/nucleides.json"
#: Dateien im Zwischenspeicher
FILES = ((URL, ARCHIVE), (ddep_beta.URL, ddep_beta.ARCHIVE), (TABLE_URL, TABLE))
#: Neuigkeiten des LNHB, darunter "DDEP upd: <Nuklide> (<Datum>)"
RSS_URL = "https://www.lnhb.fr/LNHB_news.xml"
#: Einzelne Lara-Datei, immer der neueste Stand
LARA_URL = "https://www.lnhb.fr/nuclides/{name}.lara.txt"
CITE_PAGE = "https://www.lnhb.fr/home/nuclear-data/nuclear-data-table/"

#: Literaturangabe je Band (Spalte "Vol." der LNHB-Tabelle, Stand 2026-12-24). Das LNHB bittet, je Nuklid die
#: dort genannte, jeweils neueste Veröffentlichung zu zitieren. Neue Bände: `nucdb ddep-check` meldet sie.
VOLUMES = {
    "25": "X. Mougeot et al., Evaluations of the decay data of 40K, 45Ti, 56Co, 99Tc, 177Lu, 212Pb and 242Am from the "
          "Decay Data Evaluation Project (DDEP)-2025, Metrologia 63 (2026) 019001, doi:10.1088/1681-7575/ae3733",
    "24": "X. Mougeot et al., Evaluations of the decay data of 55Fe, 55Co, 103mRh, 103Pd, 129mSn and 166Ho from the "
          "Decay Data Evaluation Project (DDEP)-2024, Metrologia 62 (2025) 029001, doi:10.1088/1681-7575/adb275",
    "23": "X. Mougeot et al., Evaluations of the decay data of 137mBa, 137Cs, 151Sm and 225Ac from the Decay Data "
          "Evaluation Project (DDEP)-2023, Metrologia 62 (2025) 029002, doi:10.1088/1681-7575/adb9de",
    "22": "X. Mougeot et al., Evaluations of the decay data of 6He, 26Al, and 87Rb from the Decay Data Evaluation "
          "Project (DDEP)-2022, Metrologia 62 (2025) 039001, doi:10.1088/1681-7575/adc1b7",
    "21": "X. Mougeot et al., Evaluations of the decay data of 52Mn, 52mMn, 124I and 131Cs from the Decay Data "
          "Evaluation Project (DDEP)-2021, Metrologia 62 (2025) 039002, doi:10.1088/1681-7575/adcb2a",
    "17": "X. Mougeot et al., Evaluations of the decay data of 57Co, 76Br, 133mXe and 142Pr from the Decay Data "
          "Evaluation Project (DDEP)-2017, Metrologia 62 (2025) 069001, doi:10.1088/1681-7575/ae1b01",
    **{v: f"M.-M. Bé et al., Table of Radionuclides, Vol. {v}, Monographie BIPM-5, BIPM, Sèvres ({year}), ISBN {isbn}"
       for v, year, isbn in (("8", 2016, "978-92-822-2264-5"), ("7", 2013, "978-92-822-2248-5"),
                             ("6", 2011, "978-92-822-2242-3"), ("5", 2010, "978-92-822-2234-8"),
                             ("4", 2008, "92-822-2231-4"), ("3", 2006, "92-822-2218-7"),
                             ("2", 2004, "92-822-2207-1"), ("1", 2004, "92-822-2206-3"))},
    "99": "M.-M. Bé et al., Table de Radionucléides, CEA, Gif-sur-Yvette (1999), ISBN 2-7272-0200-8",
}

SOURCE_RECORD = {
    "key": SOURCE,
    "title": "Decay Data Evaluation Project (DDEP) – Recommended Data",
    "publisher": "Laboratoire National Henri Becquerel (LNHB), CEA; veröffentlicht unter der Ägide des BIPM",
    "url": "https://www.lnhb.fr/nuclear-data/nuclear-data-table/",
    # Schriftliche Auskunft des LNHB vom 2026-12-24 (KONZEPT 16)
    "license": "Nutzung erlaubt, nicht in Software, die verkauft wird; keine Weitergabe der Daten in anderer "
               "Software; Quelle je Nuklid sichtbar zitieren (Feld 'ddep_citation'); Daten aktuell halten "
               "(nucdb ddep-check). Nur für lokale Datenbanken",
    "redistributable": False,
    "decay_modes_partial": True,             # nur Hauptzweige, keine Spontanspaltung (Spezifikation 4.2, 4.6)
    "citation": "Decay Data Evaluation Project (DDEP), recommended data, LNHB/CEA, "
                "https://www.lnhb.fr/home/nuclear-data/nuclear-data-table/ (Lara-Dateien); je Nuklid die "
                "Veröffentlichung im Feld 'ddep_citation'",
    "notes": "Jahr = 365.2422 d (aus den Sekundenangaben bestätigt). Evaluator und Jahr je Nuklid im "
             "Feld 'ddep_reference', Literaturangabe in 'ddep_citation', letzte Änderung beim LNHB in 'ddep_updated'.",
}

_HL_UNITS = {"s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0, "a": units.YEAR_S}
_MODES = {"(B-)": "B-", "(alpha)": "A", "(EC)": "EC", "(B+, EC)": "EC+B+", "(B+)": "B+", "(I.T.)": "IT",
          "(SF)": "SF"}
_MODE_DELTA = {"B-": (1, 0), "A": (-2, -4), "EC": (-1, 0), "EC+B+": (-1, 0), "B+": (-1, 0), "IT": (0, 0)}


def _f(s: str) -> float | None:
    s = s.strip()
    if not s:
        return None
    try:
        return float(s.replace("E", "e"))
    except ValueError:
        return None


def _pct(s: str) -> float | None:
    v = _f(s)
    return None if v is None else float(Decimal(s.strip().replace("E", "e")) / 100)


def _emission(row: list[str]) -> tuple[str, dict] | None:
    """Lara-Zeile → (Strahlungsart, Datensatz) oder None."""
    e_txt, eu, it, iu, typ = row[0], row[1], row[2], row[3], row[4]
    rec: dict = {}
    if " - " in e_txt:
        lo, hi = (float(x) for x in e_txt.split(" - "))
        rec["energy_kev"] = round((lo + hi) / 2, 6)
        rec["energy_range_kev"] = [lo, hi]
    else:
        e = _f(e_txt)
        if e is None:
            return None
        rec["energy_kev"] = e
    rec["energy_kev_unc"] = _f(eu)
    rec["intensity"] = _pct(it)
    rec["intensity_unc"] = _pct(iu)
    if typ == "g":
        kind, rec["radiation"] = "gamma", "G"
    elif typ == "g511":
        kind, rec["radiation"] = "gamma", "ANN"
    elif typ.startswith("XK"):
        kind, rec["radiation"], rec["xray_line"] = "gamma", "XK", typ[1:]
    elif typ.startswith("XL"):
        kind, rec["radiation"] = "gamma", "XL"
        if len(typ) > 2:
            rec["xray_line"] = typ[1:]
    elif typ == "a":
        kind = "alpha"
    elif typ == "a*":                                 # β-verzögertes α aus angeregtem Tochterzustand
        kind = "alpha"
        rec["beta_delayed"] = True
    else:
        return None
    if len(row) > 5 and row[5]:
        rec["origin"] = row[5]
    return kind, rec


def parse_lara(text: str) -> dict:
    """Eine Lara-Datei lesen → dict mit name, half_life, modes, emissions, reference."""
    out: dict = {"modes": [], "emissions": [], "half_life": None, "reference": None, "progeny": {}}
    in_table = False
    for line in text.splitlines():
        p = [x.strip() for x in line.split(";")]
        key = p[0]
        if key == "Nuclide":
            out["name"] = p[1]
        elif key == "Daughter(s)":
            i = 1
            while i < len(p):
                if p[i].startswith("("):
                    out["modes"].append({"mode": _MODES.get(p[i], p[i]), "daughter": p[i + 1] if i + 1 < len(p) else None,
                                         "pct": p[i + 2] if i + 2 < len(p) else "", "text": p[i]})
                    i += 3
                else:
                    i += 1
        elif key.startswith("Half-life (") and out["half_life"] is None:
            unit = key[len("Half-life ("):-1]
            if unit in _HL_UNITS and _f(p[1]) is not None:
                f = _HL_UNITS[unit]
                u = _f(p[2]) if len(p) > 2 else None
                out["half_life"] = {"value": float(Decimal(p[1]) * Decimal(repr(f))),
                                    "unc": None if u is None else float(Decimal(p[2]) * Decimal(repr(f))),
                                    "text": f"{p[1]}({p[2] if len(p) > 2 else ''}) {unit}"}
        elif key == "Reference":
            out["reference"] = p[1]
        elif key.startswith("Energy (keV)"):
            in_table = True
        elif in_table and len(p) >= 5 and p[0] and (p[0][0].isdigit()):
            parent = p[8] if len(p) > 8 else ""
            em = _emission(p)
            if not em:
                continue
            if parent and parent != out.get("name"):
                # Linie aus dem Zerfall eines Folgenuklids (Intensität pro Zerfall dieses Folgenuklids)
                out["progeny"].setdefault(parent, []).append(em)
            else:
                out["emissions"].append(em)
    return out


def _fix_modes(modes: list[dict]) -> list[dict]:
    """Zerfallsanteile aus der Lara-Kopfzeile aufbereiten.

    In den Lara-Dateien ist der α-Anteil fehlerhaft gekürzt (Po-210: "1" statt 100, Bi-212: "3" statt
    35.93). Der α-Anteil wird deshalb immer als Rest berechnet: 100 % minus aller übrigen Zweige.
    Gleiches gilt für einen einzelnen auf 0 gerundeten Zweig. Solche Werte bekommen ``flag: "~"``.
    """
    vals = [_f(m["pct"]) for m in modes]
    derive = [i for i, m in enumerate(modes) if m["mode"] == "A" or vals[i] == 0]
    others = [Decimal(m["pct"]) for i, m in enumerate(modes) if i not in derive and vals[i] is not None]
    rest = Decimal("100") - sum(others, Decimal(0))
    res = []
    for i, m in enumerate(modes):
        rec = {"mode": m["mode"], "daughter": m["daughter"], "text": f"{m['text']} {m['pct']}"}
        if i in derive:
            if vals[i] == 0 and rest <= 0:            # kleiner Zweig, der neben 100 % verschwindet (Pb-210: α 1,9·10⁻⁶ %)
                rec["branching_flag"] = "?"
                rec["note"] = "Anteil in der Lara-Datei auf 0 gerundet, tatsächlich größer als 0"
            elif len(derive) == 1 and len(others) == len(modes) - 1 and rest >= 0:
                rec["branching"] = float(rest / 100)
                rec["branching_flag"] = "~"
                rec["note"] = "aus 100 % minus übrige Zweige berechnet (Lara-Angabe gekürzt/gerundet)"
            else:
                rec["branching_flag"] = "?"
        elif vals[i] is None:
            rec["branching_flag"] = "?"
        else:
            rec["branching"] = float(Decimal(m["pct"]) / 100)
        res.append(rec)
    return res


def citation(volume: str | None) -> str:
    """Literaturangabe zu einem Band der LNHB-Tabelle (Spalte "Vol."); unbekannter Band: Hinweis auf die Tabelle."""
    v = (volume or "").strip()
    if v in VOLUMES:
        return VOLUMES[v]
    if v:
        return f"Decay Data Evaluation Project (DDEP), LNHB/CEA, Band {v} (noch ohne Literaturangabe), {CITE_PAGE}"
    return f"Decay Data Evaluation Project (DDEP), LNHB/CEA, {CITE_PAGE}"


def parse_table(text: str) -> dict[str, dict]:
    """``nucleides.json`` des LNHB → {Nuklid: {"volume", "updated", "type"}}; der Eintrag "All" heißt "*"."""
    out: dict[str, dict] = {}
    for e in json.loads(text).get("nucleides") or []:
        el, a = str(e.get("element") or "").strip(), str(e.get("aNum") or "").strip()
        entry = {"volume": str(e.get("in") or "").strip(), "updated": str(e.get("lastEntry") or "").strip(),
                 "type": str(e.get("type") or "").strip()}
        if el == "All":
            out["*"] = entry
            continue
        try:
            out[names.normalize(f"{el}-{a}")] = entry
        except names.NuclideNameError:
            continue
    return out


def read_table(src_dir: Path) -> dict[str, dict]:
    p = Path(src_dir) / TABLE
    try:
        return parse_table(p.read_text(encoding="utf-8-sig")) if p.is_file() else {}
    except (OSError, ValueError, AttributeError):
        return {}


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "nucdb-importer"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


_ITEM = re.compile(r"<item>(.*?)</item>", re.S)
_TAG = {k: re.compile(rf"<{k}>(.*?)</{k}>", re.S) for k in ("title", "pubDate")}


def ddep_news(xml: str) -> list[tuple[str, str]]:
    """Meldungen "DDEP upd: …" aus dem RSS-Feed des LNHB als (Datum JJJJ-MM-TT, Titel), neueste zuerst."""
    import email.utils
    xml = re.sub(r"<!--.*?-->", "", xml, flags=re.S)        # die Vorlage im Feed steht in einem Kommentar
    out = []
    for item in _ITEM.findall(xml):
        title = (m.group(1).strip() if (m := _TAG["title"].search(item)) else "")
        if not title.startswith("DDEP"):
            continue
        try:
            day = email.utils.parsedate_to_datetime(_TAG["pubDate"].search(item).group(1).strip()).date().isoformat()
        except (AttributeError, TypeError, ValueError):
            day = ""
        out.append((day, html.unescape(title)))
    return sorted(out, reverse=True)


def check_updates(src_dir: Path, *, get=None) -> dict:
    """Zwischenspeicher mit dem aktuellen Stand beim LNHB vergleichen (Nuklidtabelle und RSS-Feed).

    Ergebnis: ``changed`` (Nuklide mit anderem Änderungsdatum), ``new``, ``removed``, ``unknown_volumes``
    (Bände ohne Eintrag in :data:`VOLUMES`), ``news`` (DDEP-Meldungen nach dem lokalen Stand),
    ``local_date``/``remote_date`` (letzte Änderung laut Tabelle) und ``up_to_date``.
    """
    get = get or _get
    local = read_table(src_dir)
    remote = parse_table(get(TABLE_URL).decode("utf-8-sig"))
    nucl = lambda t: {k: v for k, v in t.items() if k != "*"}          # noqa: E731
    lo, re_ = nucl(local), nucl(remote)
    local_date = (local.get("*") or {}).get("updated") or max((e["updated"] for e in lo.values()), default="")
    remote_date = (remote.get("*") or {}).get("updated") or max((e["updated"] for e in re_.values()), default="")
    try:
        news = [n for n in ddep_news(get(RSS_URL).decode("iso-8859-1")) if n[0] > local_date]
    except (OSError, ValueError):
        news = []
    res = {"changed": sorted((n for n in re_ if n in lo and re_[n]["updated"] != lo[n]["updated"]), key=names.sort_key),
           "new": sorted(set(re_) - set(lo), key=names.sort_key),
           "removed": sorted(set(lo) - set(re_), key=names.sort_key),
           "unknown_volumes": sorted({e["volume"] for e in re_.values() if e["volume"] and e["volume"] not in VOLUMES},
                                     key=lambda v: (len(v), v)),
           "news": news, "local_date": local_date, "remote_date": remote_date,
           "archive": all((Path(src_dir) / a).is_file() for a in (ARCHIVE, ddep_beta.ARCHIVE))}
    res["up_to_date"] = res["archive"] and not (res["changed"] or res["new"] or res["removed"]) and bool(lo)
    return res


def update(src_dir: Path, *, get=None) -> list[Path]:
    """Archiv und Nuklidtabelle neu vom LNHB laden. Der alte Stand wird ersetzt, nicht aufbewahrt (keine Historie)."""
    get = get or _get
    src = Path(src_dir)
    src.mkdir(parents=True, exist_ok=True)
    written = []
    for url, name in FILES:
        data, p = get(url), src / name
        if p.is_file() and p.read_bytes() == data:
            continue
        tmp = p.with_suffix(p.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(p)
        written.append(p)
    return written


def fetch(src_dir: Path) -> None:
    for url, name in FILES:
        p = Path(src_dir) / name
        if not p.is_file():
            common.download(url, p)


def run(root: Path, src_dir: Path) -> dict:
    root, src_dir = Path(root), Path(src_dir)
    archive = src_dir / ARCHIVE
    if not archive.is_file():
        raise FileNotFoundError(f"Quelldatei fehlt: {archive} (mit --download holen)")
    from ..db import NucDB
    known = {n.name for n in NucDB(root, overlay=False, sources="all").nuclides()}

    meta: dict[str, dict] = {}
    vals: dict[str, dict[str, list[dict]]] = {}
    modes_out: list[dict] = []
    em_out: dict[str, list[dict]] = {"gamma": [], "alpha": []}
    skipped: list[str] = []
    progeny: dict[str, tuple[str, list]] = {}         # Folgenuklid -> (Datei, Linien), erste Fundstelle
    with zipfile.ZipFile(archive) as z:
        for fname in sorted(z.namelist()):
            if not fname.endswith(".lara.txt"):
                continue
            d = parse_lara(z.read(fname).decode("utf-8", "replace"))
            try:
                name = names.normalize(d.get("name") or fname.replace(".lara.txt", ""))
            except names.NuclideNameError:
                skipped.append(fname)
                continue
            if name not in known:
                skipped.append(name)
                continue
            nid = names.parse(name)
            meta[name] = {"z": nid.z, "a": nid.a, "isomer": nid.isomer}
            if d["reference"]:
                meta[name]["ddep_reference"] = d["reference"]
            if d["half_life"]:
                vals[name] = {"half_life_s": [d["half_life"]]}
            for m in _fix_modes(d["modes"]):
                try:
                    m["daughter"] = names.normalize(m["daughter"]) if m["daughter"] else None
                except names.NuclideNameError:
                    m["daughter"] = None
                modes_out.append({"parent": name, **m})
            for kind, rec in d["emissions"]:
                em_out[kind].append({"nuclide": name, **rec})
            for pname, lines in d["progeny"].items():
                progeny.setdefault(pname, (name, lines))

    # Folgenuklide ohne eigene DDEP-Datei: ihre DDEP-Linien stehen nur in der Datei der Mutter
    from_progeny: list[str] = []
    holders: dict[str, str] = {}                      # Folgenuklid -> Datei, aus der seine Linien stammen
    for pname, (holder, lines) in sorted(progeny.items()):
        try:
            canon = names.normalize(pname)
        except names.NuclideNameError:
            continue
        if canon in meta or canon not in known:
            continue
        nid = names.parse(canon)
        meta[canon] = {"z": nid.z, "a": nid.a, "isomer": nid.isomer,
                       "ddep_reference": f"Linien aus der DDEP-Datei von {holder} (keine eigene Datei)"}
        for kind, rec in lines:
            em_out[kind].append({"nuclide": canon, **rec})
        from_progeny.append(canon)
        holders[canon] = names.normalize(holder)

    table = read_table(src_dir)
    stand = {"source_date": table["*"]["updated"]} if (table.get("*") or {}).get("updated") else {}
    common.upsert_source(root, {**SOURCE_RECORD, **common.file_info(archive), "retrieved_at": common.now()[:10], **stand})
    created, n_vals = common.replace_nuclide_data(root, SOURCE, meta, vals)
    # decay_source für alle DDEP-Nuklide setzen
    from ..fileformat import read_file, write_file
    head, recs = read_file(root / "nuclides.json")
    for r in recs:
        if r["name"] in meta:
            r["decay_source"] = SOURCE
            r["ddep_reference"] = meta[r["name"]].get("ddep_reference")
            entry = table.get(holders.get(r["name"], r["name"])) or {}
            r["ddep_citation"] = citation(entry.get("volume"))
            if entry.get("updated"):
                r["ddep_updated"] = entry["updated"]
    write_file(root / "nuclides.json", "nuclides", recs)
    n_modes = common.replace_records(root, "decay_modes", SOURCE, modes_out)
    common.mark_sum_lines(em_out["gamma"])
    n_g = common.replace_records(root, "decay_gamma", SOURCE, em_out["gamma"])
    n_a = common.replace_records(root, "decay_alpha", SOURCE, em_out["alpha"])
    beta_file = src_dir / ddep_beta.ARCHIVE
    betas, bad = ddep_beta.read(beta_file, known, modes_out) if beta_file.is_file() else ([], [])
    n_b = common.replace_records(root, "decay_beta", SOURCE, betas)
    ddep_beta.complete(root, SOURCE)
    beta_text = f"{n_b} Betazweige" + (f" (β-Summe unstimmig, bleibt bei ENSDF: {', '.join(bad)})" if bad else "") \
        if beta_file.is_file() else f"keine Betazweige ({ddep_beta.ARCHIVE} fehlt, neu laden)"
    summary = (f"DDEP: {len(meta)} Nuklide, {n_modes} Zerfallsarten, {n_g} Gamma-/Röntgenlinien, "
               f"{n_a} Alphalinien, {beta_text}; nur aus Mutter-Dateien: {', '.join(from_progeny) or '—'}; "
               f"übersprungen: {', '.join(skipped) or '—'}")
    common.log_import(root, SOURCE, summary)
    return {"nuclides": len(meta), "skipped": skipped, "summary": summary}
