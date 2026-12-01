"""Standardatomgewichte der Elemente (IUPAC/CIAAW) für ``elements.json`` (frei weitergebbar).

Quelle sind die beiden Tabellen der Kommission CIAAW, als HTML gespeichert::

    db-source/ciaaw/atomic-weights.htm            Standardatomgewichte (Wert(Unsicherheit) oder Intervall)
    db-source/ciaaw/abridged-atomic-weights.htm   gekürzte Werte (fünf Stellen, Wert ± Unsicherheit)

Stand: „Atomic Weights 2021“ mit den Revisionen 2024 (Gd, Lu, Zr).

Je Element entsteht:

* ``atomic_weight_u``, ``atomic_weight_u_unc``: der Standardwert mit seiner Unsicherheit. Bei den
  Elementen mit **Intervall** (H, Li, B, C, N, O, Mg, Si, S, Cl, Ar, Br, Tl, Pb) gibt es keinen
  Einzelwert; dort steht der gekürzte Wert der CIAAW (z. B. H 1,0080 ± 0,0002), den die Kommission für
  „normales“ Material empfiehlt.
* ``atomic_weight_text``: die Originalangabe der Standardtabelle, z. B. ``4.002 602(2)`` bzw.
  ``[1.007 84, 1.008 11]``.
* ``atomic_weight_interval_u``: [von, bis] bei Intervall-Elementen.
* ``atomic_weight_notes``: Fußnoten der CIAAW (``g`` geologische Ausreißer, ``m`` isotopisch verändertes
  Handelsmaterial, ``r`` Schwankungsbreite natürlichen Materials).

Die Unsicherheiten der CIAAW sind **keine** 1σ-Standardunsicherheiten, sondern Grenzen, innerhalb
derer die Werte normaler Materialien „mit großer Sicherheit“ liegen. Elemente ohne stabile Isotope
(Tc, Pm, Po … Ra, Ac, Np …) haben kein Standardatomgewicht und bleiben leer; für sie gilt die Molmasse
des einzelnen Nuklids (``Nuclide.molar_mass``).

Nur die Standardbibliothek.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from .. import elements
from ..fileformat import read_file, write_file
from . import common

SOURCE = "CIAAW2021"
URLS = {
    "atomic-weights.htm": "https://www.ciaaw.org/atomic-weights.htm",
    "abridged-atomic-weights.htm": "https://www.ciaaw.org/abridged-atomic-weights.htm",
}
FULL, ABRIDGED = URLS

SOURCE_RECORD = {
    "key": SOURCE,
    "title": "Standard Atomic Weights der IUPAC-Kommission CIAAW (Atomic Weights 2021, Revisionen 2024 "
             "für Gd, Lu, Zr), Standardtabelle und gekürzte Tabelle",
    "authors": "T. Prohaska et al. (CIAAW)",
    "publisher": "IUPAC, Commission on Isotopic Abundances and Atomic Weights",
    "year": 2024,
    "version": "2021, revidiert 2024",
    "url": "https://www.ciaaw.org/atomic-weights.htm",
    "doi": "10.1515/pac-2019-0603",
    "license": "Fakten, frei zitierbar",
    "redistributable": True,
    "citation": "T. Prohaska et al., Standard atomic weights of the elements 2021 (IUPAC Technical Report), "
                "Pure Appl. Chem. 94, 573–600 (2022); Revisionen 2024 (Gd, Lu, Zr): CIAAW, "
                "https://www.ciaaw.org",
    "notes": "Unsicherheiten sind Grenzen für normales Material, keine 1σ-Werte. Bei Intervall-Elementen "
             "ist atomic_weight_u der gekürzte Wert (abridged) der CIAAW.",
}

#: Felder dieses Importers in elements.json
FIELDS = ("atomic_weight_u", "atomic_weight_u_unc", "atomic_weight_text", "atomic_weight_interval_u",
          "atomic_weight_notes", "atomic_weight_source")

_ROW = re.compile(r"<tr>\s*<td>\s*(\d+)\s*</td>\s*<td>\s*(\w+)\s*</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>"
                  r"\s*<td>(.*?)</td>\s*</tr>", re.S)
_NUM = re.compile(r"^(\d+)(?:\.(\d+))?(?:\((\d+)\))?$")


def _text(cell: str) -> str:
    """Zelleninhalt ohne Tags, Leerzeichen vereinheitlicht (Zifferngruppen bleiben getrennt)."""
    s = html.unescape(re.sub(r"<[^>]+>", "", cell))
    s = s.replace("\N{NO-BREAK SPACE}", " ").replace("\N{THIN SPACE}", " ")
    return re.sub(r"\s+", " ", s).strip()


def _number(s: str) -> tuple[float, float | None]:
    """``9.012 1831(5)`` → (9.0121831, 5e-7); Zifferngruppen dürfen durch Leerzeichen getrennt sein."""
    m = _NUM.match(s.replace(" ", ""))
    if not m:
        raise ValueError(f"Atomgewicht nicht lesbar: {s!r}")
    whole, dec, unc = m.groups()
    value = float(f"{whole}.{dec}" if dec else whole)
    return value, (None if unc is None else float(f"{int(unc)}e-{len(dec or '')}"))


def parse_table(path: Path) -> dict[int, dict]:
    """HTML-Tabelle der CIAAW → {Z: {symbol, text, notes}} (``text`` leer bei „—“)."""
    t = Path(path).read_text(encoding="utf-8", errors="replace")
    out: dict[int, dict] = {}
    for z, sym, _name, val, notes in _ROW.findall(t):
        text = _text(val)
        out[int(z)] = {"symbol": sym, "text": "" if text in ("—", "-", "") else text,
                       "notes": " ".join(_text(notes).split())}
    if len(out) < 100:
        raise ValueError(f"{path}: nur {len(out)} Elemente erkannt – Seitenaufbau geändert?")
    return out


def parse(full: Path, abridged: Path) -> dict[int, dict]:
    """Beide Tabellen → {Z: Felder für elements.json} (nur Elemente mit Standardatomgewicht)."""
    std, abr = parse_table(full), parse_table(abridged)
    out: dict[int, dict] = {}
    for z, row in std.items():
        if not row["text"]:
            continue
        if elements.symbol(z) != row["symbol"]:
            raise ValueError(f"CIAAW: Z={z} hat Symbol {row['symbol']}, erwartet {elements.symbol(z)}")
        rec: dict = {"atomic_weight_text": row["text"]}
        if row["text"].startswith("["):
            lo, hi = (_number(x.strip())[0] for x in row["text"].strip("[]").split(","))
            short = abr.get(z, {}).get("text", "")
            if "±" not in short:
                raise ValueError(f"CIAAW: gekürzter Wert für Z={z} fehlt ({short!r})")
            v, u = (_number(x.strip())[0] for x in short.split("±"))
            rec.update({"atomic_weight_u": v, "atomic_weight_u_unc": u, "atomic_weight_interval_u": [lo, hi]})
        else:
            v, u = _number(row["text"])
            rec.update({"atomic_weight_u": v, "atomic_weight_u_unc": u})
        if row["notes"]:
            rec["atomic_weight_notes"] = row["notes"]
        out[z] = rec
    return out


def fetch(src_dir: Path) -> None:
    for name, url in URLS.items():
        target = Path(src_dir) / name
        if not target.is_file():
            common.download(url, target)


def run(root: Path, src_dir: Path) -> dict:
    root, src_dir = Path(root), Path(src_dir)
    paths = [src_dir / FULL, src_dir / ABRIDGED]
    for p in paths:
        if not p.is_file():
            raise FileNotFoundError(f"Quelldatei fehlt: {p} (nucdb build --download oder {URLS[p.name]})")
    data = parse(*paths)
    info = [common.file_info(p) for p in paths]
    common.upsert_source(root, {**SOURCE_RECORD, "file_name": ", ".join(i["file_name"] for i in info),
                                "file_sha256": ", ".join(i["file_sha256"] for i in info),
                                "retrieved_at": common.now()[:10]})
    ep = root / "elements.json"
    els = read_file(ep)[1]
    n = 0
    for r in els:
        d = data.get(r.get("z"))
        # Standardatomgewichte gehen allen anderen Quellen vor (auch den PGAA-Listen); nur bewusste
        # Korrekturen (manual) bleiben stehen
        if r.get("atomic_weight_source") in common.MANUAL_SOURCES:
            continue
        if r.get("atomic_weight_source") == SOURCE or d:
            for k in FIELDS:
                r.pop(k, None)
        if d:
            r.update(d)
            r["atomic_weight_source"] = SOURCE
            n += 1
    write_file(ep, "elements", els)
    summary = f"CIAAW: Standardatomgewichte für {n} Elemente"
    common.log_import(root, SOURCE, summary)
    return {"elements": n, "summary": summary}
