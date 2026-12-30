"""β-Daten aus DDEP: Zweige, Endpunkte und mittlere Energien aus dem ENSDF-Archiv des LNHB.

Quelle: ``All-nuclides_Ensdf.zip`` von https://www.lnhb.fr/nuclides/ (eine Datei je Nuklid, 80-Spalten-Format der ENSDF).
Die Lara-Dateien (:mod:`nucdb.importers.ddep`) enthalten keine β-Daten. DDEP nennt für viele Nuklide gemessene oder mit
BetaShape gerechnete mittlere Energien, wo ENSDF die erlaubte Spektrenform annimmt. Aufruf nur über ``ddep.run``.

Regeln:

* Zweige ohne Intensität (nur Obergrenze) entfallen, wortgleiche Doppelzeilen zählen einmal.
* β⁺: Endpunkt = Q + E(Mutter) − E(Niveau) − 1022 keV; der EC-Anteil steht in ``ec_intensity``. Reine EC-Zweige entfallen.
* Eine mittlere Energie, die im Verhältnis zum Endpunkt unmöglich ist, wird verworfen (Tippfehler der Quelle).
* Passt die Summe der β⁻-Zweige nicht zum Zerfallsanteil, bleibt das Nuklid ganz bei ENSDF.
"""

from __future__ import annotations

import re
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .. import names
from ..fileformat import read_file, write_file
from ..physics import PAIR_THRESHOLD_KEV

ARCHIVE = "All-nuclides_Ensdf.zip"
URL = "https://www.lnhb.fr/nuclides/All-nuclides_Ensdf.zip"
ENSDF_SOURCE = "ENSDF-LiveChart"

#: zulässiges Verhältnis mittlere Energie : Endpunkt (erlaubt rund 0,25–0,45; β⁺ schwerer Kerne bis 0,55)
MEAN_RATIO = {"B-": (0.15, 0.48), "B+": (0.25, 0.65)}
#: So nah an ENSDF gilt eine mittlere Energie höher verbotener Übergänge als ebenfalls genähert
SAME_MEAN = 0.03

_EAV = re.compile(r"EAV=\s*([0-9.E+-]+)(?:\s+(\d+))?")
_NON_UNIQUE = re.compile(r"[2-9]NU")


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def _unc(value: str, digits: str) -> float | None:
    """Unsicherheit in den letzten Stellen: ``("98.1", "14")`` → 1.4. ``LT``, ``AP`` … → None."""
    digits = digits.strip()
    if not digits.isdigit():
        return None
    try:
        return float(Decimal(digits).scaleb(Decimal(value.strip()).as_tuple().exponent))
    except InvalidOperation:
        return None


def _pct(x: float | None) -> float | None:
    return None if x is None else float(Decimal(repr(x)) / 100)


def parse(text: str) -> list[dict]:
    """β-Zweige einer Datei (ohne Nuklidname); Intensitäten als Bruchteil je Zerfall."""
    out: list[dict] = []
    seen: set[tuple] = set()
    in_set = False
    q = parent = scale = None
    level = 0.0
    last: dict | None = None
    for line in text.splitlines():
        if not line.strip():
            in_set = False                                   # Leerzeile trennt die Datensätze
            continue
        if not in_set:
            in_set, last, level, q, parent, scale = True, None, 0.0, None, 0.0, 1.0
            continue
        s = line.ljust(80)
        first, kind = s[5] == " ", s[7]
        if s[6] != " ":                                      # Kommentar
            continue
        if not first:
            if last is not None and kind in "BE" and (m := _EAV.search(s[9:])):
                last["mean_energy_kev"], last["mean_energy_kev_unc"] = _num(m[1]), _unc(m[1], m[2] or "")
            continue
        last = None
        if kind == "P":
            parent, q = _num(s[9:19]) or 0.0, _num(s[64:74])
        elif kind == "N":
            nb, br = _num(s[41:49]), _num(s[31:39])
            scale = nb * br if nb is not None and br is not None else 1.0
        elif kind == "L":
            level = _num(s[9:19])
        elif kind in "BE":
            i = _num(s[21:29])
            if not i:
                continue
            key = (kind, s[9:29], level)
            if key in seen:
                continue
            seen.add(key)
            if kind == "B":
                end, uend = _num(s[9:19]), _unc(s[9:19], s[19:21])
            else:
                end = None if q is None or level is None else round(q + parent - level - PAIR_THRESHOLD_KEV, 4)
                uend = _unc(s[64:74], s[74:76])
            if end is None or end <= 0:
                continue
            u = _unc(s[21:29], s[29:31])
            last = {"type": "B-" if kind == "B" else "B+", "decay_mode": "B-" if kind == "B" else "EC+B+",
                    "energy_kev": end, "energy_kev_unc": uend, "intensity": _pct(i * scale),
                    "intensity_unc": None if u is None else _pct(u * scale), "daughter_level_kev": level}
            if kind == "E" and (ec := _num(s[31:39])) is not None:
                last["ec_intensity"] = _pct(ec * scale)
            if (ft := _num(s[41:49])) is not None:
                last["log_ft"] = ft
            un = s[77:79].strip()
            if un:
                last["transition"] = un if un.endswith("U") else f"{un}NU"
            out.append(last)
    for r in out:
        lo, hi = MEAN_RATIO[r["type"]]
        me = r.get("mean_energy_kev")
        if me is not None and not lo <= me / r["energy_kev"] <= hi:
            r["note"] = f"mittlere Energie {me:g} keV passt nicht zum Endpunkt (Quelle), verworfen"
            del r["mean_energy_kev"], r["mean_energy_kev_unc"]
    return [{k: v for k, v in r.items() if v is not None} for r in out]


def read(path: Path, known: set[str], modes: list[dict]) -> tuple[list[dict], list[str]]:
    """Alle β-Zweige des Archivs → (Datensätze, Nuklide mit unstimmiger Summe, die bei ENSDF bleiben)."""
    share: dict[str, float] = {}
    for m in modes:
        if m.get("mode") == "B-" and m.get("branching") is not None:
            share[m["parent"]] = share.get(m["parent"], 0.0) + m["branching"]
    recs: list[dict] = []
    bad: list[str] = []
    with zipfile.ZipFile(path) as z:
        for fname in sorted(z.namelist()):
            if not fname.endswith(".txt"):
                continue
            try:
                name = names.normalize(fname.rsplit("/", 1)[-1][:-4])
            except names.NuclideNameError:
                continue
            if name not in known:
                continue
            lines = parse(z.read(fname).decode("latin-1"))
            total = sum(r["intensity"] for r in lines if r["type"] == "B-")
            if name in share and total > 1.05 * share[name] + 0.02:
                bad.append(name)
                continue
            recs.extend({"nuclide": name, **r} for r in lines)
    return recs, bad


def complete(root: Path, source: str) -> int:
    """Mittlere Energien der DDEP-Zweige mit ENSDF abgleichen (Reihenfolge der Importe egal, idempotent).

    Fehlende werden aus dem passenden ENSDF-Zweig ergänzt. Bei höher verbotenen, nicht-uniquen Übergängen steht das
    Kennzeichen ``~``, wenn DDEP praktisch denselben Wert nennt wie ENSDF mit erlaubter Form. Liefert die Zahl der ergänzten.
    """
    p = Path(root) / "decay_beta.json"
    if not p.is_file():
        return 0
    recs = read_file(p)[1]
    ensdf: dict[tuple, list[dict]] = {}
    for r in recs:
        if r.get("source") == ENSDF_SOURCE and r.get("mean_energy_kev") is not None:
            ensdf.setdefault((r["nuclide"], r.get("type")), []).append(r)
    n = 0
    for r in recs:
        if r.get("source") != source:
            continue
        near = [e for e in ensdf.get((r["nuclide"], r["type"]), [])
                if abs((e.get("daughter_level_kev") or 0.0) - (r.get("daughter_level_kev") or 0.0)) <= 1.0]
        twin = min(near, key=lambda e: abs(e["energy_kev"] - r["energy_kev"]), default=None)
        if r.get("mean_energy_kev") is None:
            if twin is None:
                continue
            r["mean_energy_kev"] = twin["mean_energy_kev"]
            if twin.get("mean_energy_kev_flag"):
                r["mean_energy_kev_flag"] = twin["mean_energy_kev_flag"]
            r["note"] = "; ".join(filter(None, [r.get("note"), "mittlere Energie aus ENSDF"]))
            n += 1
        elif _NON_UNIQUE.match(r.get("transition") or ""):
            r.pop("mean_energy_kev_flag", None)              # früherer Lauf ohne ENSDF-Daten kann es gesetzt haben
            if twin is None or (twin.get("mean_energy_kev_flag")
                                and abs(r["mean_energy_kev"] / twin["mean_energy_kev"] - 1) < SAME_MEAN):
                r["mean_energy_kev_flag"] = "~"
    write_file(p, "decay_beta", recs)
    return n
