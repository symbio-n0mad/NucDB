"""Importer für ENSDF-Zerfallsstrahlung über die IAEA LiveChart-API.

Die CSV-Antworten lädt :mod:`nucdb.importers.livechart_fetch` in einen Zwischenspeicher; dieser
Importer liest nur diesen Ordner. Übernommen werden Gamma-, Röntgen-, Alpha-, Beta⁻-, Beta⁺- und
Elektronenlinien. Halbwertszeiten und Zerfallsarten kommen aus NUBASE (in lokalen Datenbanken DDEP).

Konventionen:

* Intensitäten in LiveChart gelten pro 100 Zerfälle der Mutter → Bruchteil.
* Die Mutterzustände eines Kerns werden gemeinsam über Halbwertszeit, Spin und Anregungsenergie den
  Nukliden der Datenbank zugeordnet (:class:`_StateMap`); nicht zuordenbare Zeilen entfallen (gezählt).
* Linien mit bekannter Intensität unter ``MIN_INTENSITY`` (0,1 %) entfallen, Linien ohne
  Intensitätsangabe bleiben erhalten. Bei Beta-Zweigen gilt die Schwelle nicht.
* Hätte ein Nuklid dadurch gar keine Gamma- bzw. Alphalinie, bleiben seine stärksten schwachen Linien
  (ab ``WEAK_FRACTION`` der stärksten), z. B. Po-210 803 keV oder Cl-36 511 keV.
* β⁺: LiveChart gibt die EC-Energie an; die Endpunktenergie ist E_EC − 2 m_e c².
* Offensichtliche Quellfehler werden verworfen: mittlere β-Energie > Endpunkt (vermerkt),
  negative Endpunktenergien (Rh-114).
* Die 511-keV-Linie ohne Niveauzuordnung ist Vernichtungsstrahlung: ``radiation: "ANN"``
  (Intensität bis 2, zwei Quanten pro Positron).
* Linien ohne Intensitätsangabe bleiben erhalten (meist kurzlebige, exotische Nuklide).
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from .. import names
from ..physics import PAIR_THRESHOLD_KEV
from . import common, ddep_beta
from .livechart_fetch import code

SOURCE = "ENSDF-LiveChart"
MIN_INTENSITY = 0.001
WEAK_FRACTION = 0.01

SOURCE_RECORD = {
    "key": SOURCE,
    "title": "Evaluated Nuclear Structure Data File (ENSDF), abgerufen über die IAEA LiveChart of Nuclides API",
    "publisher": "IAEA Nuclear Data Section; ENSDF: International Network of Nuclear Structure and Decay "
                 "Data Evaluators, NNDC/BNL",
    "url": "https://www-nds.iaea.org/relnsd/vcharthtml/api_v0_guide.html",
    "license": "IAEA Terms of Use (https://nucleus.iaea.org/Pages/Others/Terms-Of-Use.aspx): Nutzung und Weitergabe "
               "mit Nennung der IAEA, ohne Anschein einer Empfehlung durch die IAEA; Rechte Dritter vorbehalten. Die "
               "Nuclear Data Section untersagt, für die Daten Gebühren zu verlangen",
    "redistributable": True,
    "citation": "ENSDF via IAEA LiveChart of Nuclides, https://www-nds.iaea.org/livechart/ "
                "(Evaluatoren und Stand je Nuklid im Feld 'ensdf_reference')",
}


def _pct(x: str) -> float | None:
    x = (x or "").strip()
    if not x:
        return None
    try:
        return float(Decimal(x) / 100)
    except Exception:  # noqa: BLE001
        return None


def _f(x: str) -> float | None:
    x = (x or "").strip()
    if not x:
        return None
    try:
        return float(x)
    except ValueError:
        return None


def _rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith(("energy,", "mean_energy,")):
        return []                                   # leere Antwort oder Fehlercode
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    seen: Counter = Counter()
    cols = []
    for h in header:                                 # doppelte Spaltennamen (unc_me) unterscheiden
        seen[h] += 1
        cols.append(h if seen[h] == 1 else f"{h}_{seen[h]}")
    return [dict(zip(cols, r)) for r in reader if r]


#: Spielraum beim Erkennen von β⁺-Endpunkten in der Spalte der EC-Energien (keV)
EC_ENERGY_TOL_KEV = 25.0


def _spins(text) -> list[tuple[str, str]]:
    """Spinangabe → [(J, Parität)]; leer, wenn unbekannt oder nur Grenze („GE 4“, „HIGH J“)."""
    s = str(text or "")
    if not s or "GE" in s or "LE" in s or ">" in s or "<" in s or "J" in s:
        return []
    return re.findall(r"(\d+(?:/2)?)([+-]?)", re.sub(r"[()\[\]*#]", "", s))


def _spin_cost(a, b) -> float:
    """0 = verträglich, 2 = verschiedener Spin; unbekannt liegt dazwischen, Geschätztes (#) zählt halb."""
    sa, sb = _spins(a), _spins(b)
    if not sa or not sb:
        return 0.4
    if any(ja == jb and (not pa or not pb or pa == pb) for ja, pa in sa for jb, pb in sb):
        return 0.0
    cost = 0.7 if {j for j, _p in sa} & {j for j, _p in sb} else 2.0
    return cost / 2 if "#" in f"{a}{b}" else cost


class _StateMap:
    """Mutterzustände von ENSDF den Nukliden der Datenbank (NUBASE) zuordnen.

    ENSDF und NUBASE sind sich nicht immer einig, welcher Zustand der Grundzustand ist (Tb-154, La-146), und
    nennen für Isomere verschiedene oder unbekannte Energien („0+X“). Deshalb werden alle Zustände eines Kerns
    gemeinsam nach Halbwertszeit, Spin und Energie zugeordnet, jeder höchstens einem Nuklid und umgekehrt: Die
    Strahlung zweier Zustände wird nie addiert. Was zu nichts passt, entfällt und wird gezählt.
    """

    #: Halbwertszeiten gelten bis zu diesem Faktor als gleich
    HL_FACTOR = 1.25
    #: Isomere mit passender Energie, aber stärker abweichender Halbwertszeit sind verschiedene Zustände
    HL_FACTOR_MAX = 10.0
    #: Aufschlag, wenn ENSDF und NUBASE verschiedene Zustände für den Grundzustand halten
    SWAP_COST = 2.0
    UNMATCHED_COST = 10.0

    def __init__(self, db, src_dir: Path):
        self.src_dir = Path(src_dir)
        self.by_za: dict[tuple[int, int], list[tuple[str, float | None, float | None, str | None]]] = defaultdict(list)
        for n in db.nuclides():
            e = 0.0 if n.isomer == 0 else n.value("level_energy_kev")
            t = n.half_life_s
            self.by_za[(n.z, n.a)].append((n.name, None if e is None else float(e),
                                           t if t and t != float("inf") else None, n.value("spin_parity")))
        self._maps: dict[tuple[int, int], dict[tuple[float, str], str | None]] = {}

    @staticmethod
    def _key(p_energy: str, shift: str) -> tuple[float, str]:
        return (_f(p_energy) or 0.0, (shift or "").strip())

    def _states(self, z: int, a: int) -> dict[tuple[float, str], tuple[float | None, str]]:
        """Zustände des Kerns im Zwischenspeicher: (Energie, Bezug) → (Halbwertszeit, Spin)."""
        out: dict[tuple[float, str], tuple[float | None, str]] = {}
        for p in sorted(self.src_dir.glob(f"{code(z, a)}_*.csv")):
            for r in _rows(p):
                k = self._key(r.get("p_energy", ""), r.get("p_energy_shift", ""))
                t, jp = out.get(k, (None, ""))
                out[k] = (t or _f(r.get("half_life_sec", "")), jp or (r.get("jp") or "").strip())
        return out

    def _cost(self, key: tuple[float, str], hl: float | None, jp: str, cand) -> float | None:
        """Kosten der Zuordnung; None = nicht zulässig."""
        e, shift = key
        name, e_db, t_db, jp_db = cand
        ground = not names.parse(name)[2]
        ratio = abs(math.log(hl / t_db)) if hl and t_db else None
        same_hl = ratio is not None and ratio <= math.log(self.HL_FACTOR)
        cost = 1.0 if ratio is None else min(ratio / math.log(self.HL_FACTOR), 3.0)
        cost += _spin_cost(jp, jp_db)
        raw_ground = e == 0.0 and not shift
        if raw_ground and ground:
            return cost
        if raw_ground or (ground and not shift):                    # verschiedene Grundzustände
            return cost + self.SWAP_COST if same_hl else None
        if not shift and e_db is not None:
            tol = max(2.0, 0.02 * e)
            if abs(e_db - e) <= tol and (ratio is None or ratio <= math.log(self.HL_FACTOR_MAX)):
                return cost + 0.5 * abs(e_db - e) / tol
        return cost + (0.3 if shift else 1.0) if same_hl else None

    def mapping(self, z: int, a: int) -> dict[tuple[float, str], str | None]:
        """(Energie, Bezug) → Nuklid mit den kleinsten Gesamtkosten, None = passt zu keinem."""
        if (z, a) in self._maps:
            return self._maps[(z, a)]
        cands = self.by_za.get((z, a), [])
        # beste Belegung je Menge schon vergebener Nuklide: {Menge: (Kosten, Zuordnung)}
        best: dict[frozenset, tuple[float, dict]] = {frozenset(): (0.0, {})}
        for key, (hl, jp) in sorted(self._states(z, a).items()):
            options = [(c[0], self._cost(key, hl, jp, c)) for c in cands]
            new: dict[frozenset, tuple[float, dict]] = {}
            for used, (total, chosen) in best.items():
                for name, cost in [(None, self.UNMATCHED_COST), *options]:
                    if cost is None or name in used:
                        continue
                    u = used if name is None else used | {name}
                    if u not in new or total + cost < new[u][0]:
                        new[u] = (total + cost, {**chosen, key: name})
            best = new
        self._maps[(z, a)] = min(best.values(), key=lambda x: x[0])[1]
        return self._maps[(z, a)]

    def lookup(self, z: int, a: int, p_energy: str, shift: str) -> str | None:
        return self.mapping(z, a).get(self._key(p_energy, shift))


def _is_weak(rec: dict, limit: float = MIN_INTENSITY) -> bool:
    return rec.get("intensity") is not None and rec["intensity"] < limit


def _strongest_weak(kind: str, lines: list[dict], weak: list[dict]) -> list[dict]:
    """Schwache Linien, die bleiben, weil ihr Nuklid sonst keine Gamma- bzw. Alphalinie hätte."""
    if kind not in ("decay_gamma", "decay_alpha"):
        return []

    def nuclear(r: dict) -> bool:                     # Röntgenlinien ersetzen keine Gammalinie
        return kind == "decay_alpha" or r.get("radiation") in ("G", "ANN")
    weak = [r for r in weak if nuclear(r) and r["intensity"] > 0]
    if not weak or any(nuclear(r) for r in lines):
        return []
    limit = WEAK_FRACTION * max(r["intensity"] for r in weak)
    return [r for r in weak if r["intensity"] >= limit]


def _row_key(r: dict) -> tuple:
    return tuple((r.get(k) or "").strip() for k in ("p_energy", "p_energy_shift", "decay", "energy", "intensity"))


def _xray_rows(g_path: Path) -> Counter:
    """Röntgenzeilen der zugehörigen Abfrage ``<code>_x.csv`` (Schlüssel: Mutterzustand, Energie, Intensität).

    Die API liefert die Röntgenlinien zusätzlich in der Gamma-Abfrage (dort ohne Niveaus und
    Multipolarität); ohne Abgleich stünde jede Röntgenlinie auch als Gammalinie in der Datenbank.
    """
    if not g_path.name.endswith("_g.csv"):
        return Counter()
    x = g_path.with_name(g_path.name[: -len("_g.csv")] + "_x.csv")
    return Counter(_row_key(r) for r in _rows(x)) if x.is_file() else Counter()


def _ec_energy(r: dict) -> float | None:
    """EC-Energie eines Zweigs. Einzelne ENSDF-Datensätze (Rb-84, Tc-92, Cd-103) nennen stattdessen den
    β⁺-Endpunkt, der 1022 keV tiefer liegt; erkannt am Q-Wert der Quelle: Q + E(Mutter) − E(Niveau)."""
    e, q, lv = _f(r.get("energy_ec")), _f(r.get("q")), _f(r.get("daughter_level_energy"))
    if e is None or q is None or lv is None or (r.get("p_energy_shift") or "").strip() or not _f(r.get("intensity_beta")):
        return e
    missing = q + (_f(r.get("p_energy")) or 0.0) - lv - e
    return e + PAIR_THRESHOLD_KEV if abs(missing - PAIR_THRESHOLD_KEV) <= EC_ENERGY_TOL_KEV else e


#: höher verbotene, nicht-unique Übergänge: Ihre Spektrenform hängt von den Kernmatrixelementen ab, ENSDF (LOGFT) rechnet
#: die mittlere Energie trotzdem mit der erlaubten Form
_NON_UNIQUE = re.compile(r"[2-9]NU")


def _mark_repeated(lines: list[dict]) -> int:
    """Doppelt platzierte Gammalinien kennzeichnen: ENSDF führt eine Linie, die zu zwei Übergängen passt, zweimal
    mit voller Intensität. Die erste Zeile bleibt, wie sie ist; jede weitere bekommt ``repeated: true``."""
    seen: set[tuple] = set()
    n = 0
    for r in lines:
        if r.get("radiation") != "G" or not r.get("intensity"):
            continue
        k = (r["nuclide"], r.get("decay_mode"), r["energy_kev"], r["intensity"])
        if k in seen:
            r["repeated"] = True
            n += 1
        seen.add(k)
    return n


def parse_file(path: Path, rt: str) -> list[tuple[str, dict, dict]]:
    """CSV einer Strahlungsart → [(Strahlungsdatei, Datensatz ohne Nuklid, Rohzeile)]."""
    out = []
    xrays = _xray_rows(path) if rt == "g" else Counter()
    for r in _rows(path):
        if rt == "g":
            e = _f(r.get("energy"))
            if e is None:
                continue
            key = _row_key(r)
            if xrays[key] and not r.get("start_level_energy") and not r.get("end_level_energy"):
                xrays[key] -= 1                          # Röntgenlinie, steht schon in <code>_x.csv
                continue
            rec = {"energy_kev": e, "energy_kev_unc": _f(r.get("unc_en")), "intensity": _pct(r.get("intensity")),
                   "intensity_unc": _pct(r.get("unc_i")), "radiation": "G"}
            if abs(e - 511.0) < 0.5 and not r.get("end_level_energy") and not r.get("multipolarity"):
                rec["radiation"] = "ANN"                 # Vernichtungsstrahlung (bis 200 %: 2 Quanten)
            if r.get("multipolarity"):
                rec["multipolarity"] = r["multipolarity"]
            if r.get("conversion_coeff"):
                rec["conversion_coeff"] = _f(r["conversion_coeff"])
            kind = "decay_gamma"
        elif rt == "x":
            e = _f(r.get("energy"))
            if e is None:
                continue
            shell = (r.get("shell") or "").strip()
            rec = {"energy_kev": e, "energy_kev_unc": _f(r.get("unc_en")), "intensity": _pct(r.get("intensity")),
                   "intensity_unc": _pct(r.get("unc_i")), "radiation": "XK" if shell.startswith("K") else "XL"}
            if shell:
                rec["xray_line"] = shell
            kind = "decay_gamma"
        elif rt == "e":
            e = _f(r.get("energy"))
            if e is None:
                continue
            rec = {"energy_kev": e, "energy_kev_unc": _f(r.get("unc_en")), "intensity": _pct(r.get("intensity")),
                   "intensity_unc": _pct(r.get("unc_i")), "type": (r.get("type") or "").strip() or "?"}
            if r.get("shell"):
                rec["shell"] = r["shell"].strip()
            kind = "decay_electron"
        elif rt == "a":
            e = _f(r.get("energy"))
            if e is None:
                continue
            rec = {"energy_kev": e, "energy_kev_unc": _f(r.get("unc_en")), "intensity": _pct(r.get("intensity")),
                   "intensity_unc": _pct(r.get("unc_i"))}
            if r.get("daughter_level_energy"):
                rec["daughter_level_kev"] = _f(r["daughter_level_energy"])
            kind = "decay_alpha"
        elif rt in ("bm", "bp"):
            if rt == "bm":
                emax, umax = _f(r.get("max_energy")), _f(r.get("unc_me_2"))
            else:
                eec = _ec_energy(r)
                emax = None if eec is None or eec <= PAIR_THRESHOLD_KEV else round(eec - PAIR_THRESHOLD_KEV, 4)
                umax = _f(r.get("unc_eec"))
            ib = _pct(r.get("intensity_beta"))
            rec = {"type": "B-" if rt == "bm" else "B+", "energy_kev": emax, "energy_kev_unc": umax,
                   "mean_energy_kev": _f(r.get("mean_energy")), "mean_energy_kev_unc": _f(r.get("unc_me")),
                   "intensity": ib, "intensity_unc": _pct(r.get("unc_ib"))}
            me = rec.get("mean_energy_kev")
            if me is not None and emax is not None and me > emax:
                rec["note"] = f"mittlere Energie {me} keV > Endpunkt in der Quelle, verworfen"
                rec["mean_energy_kev"] = rec["mean_energy_kev_unc"] = None
            if r.get("transition_type"):
                rec["transition"] = r["transition_type"].strip()
                if rec.get("mean_energy_kev") is not None and _NON_UNIQUE.match(rec["transition"]):
                    rec["mean_energy_kev_flag"] = "~"       # mit erlaubter Spektrenform gerechnet (Tc-99: 84,6 statt 98,5 keV)
            if r.get("log_ft"):
                rec["log_ft"] = _f(r["log_ft"])
            if r.get("daughter_level_energy"):
                rec["daughter_level_kev"] = _f(r["daughter_level_energy"])
            if rt == "bp":
                iec = _pct(r.get("intensity_ec"))
                if iec is not None:
                    rec["ec_intensity"] = iec
                if ib in (None, 0.0) or emax is None:
                    continue                          # reiner EC-Zweig: kein Positron
            elif emax is None or emax <= 0 or not ib:
                continue                              # kein Endpunkt oder Quellfehler (negativ)
            kind = "decay_beta"
        else:
            continue
        if r.get("decay"):
            rec["decay_mode"] = r["decay"].strip()
        out.append((kind, rec, r))
    return out


def isomer_feedings(db, states: "_StateMap", src_dir: Path, z: int, a: int) -> list[dict]:
    """Bevölkerung der Tochter-Isomere aus der ENSDF-Niveaubilanz einer Massenkette (Z, A).

    Anteil pro Zerfall der Mutter = direkte β⁻/β⁺/EC/α-Fütterung des Isomerniveaus + Summe aller
    Übergänge, die dort enden (Gammaintensität × (1 + Konversionskoeffizient)). Das Isomerniveau
    wird über die Energie erkannt, ersatzweise über seine Halbwertszeit (NUBASE und ENSDF nennen
    teils verschiedene Energien, z. B. Pa-234m 79 bzw. 73,9 keV).
    """
    import math
    stem = code(z, a)
    rows: list[tuple[str, dict]] = []
    for rt in ("bm", "bp", "a", "g"):
        f = src_dir / f"{stem}_{rt}.csv"
        if f.is_file():
            rows.extend((rt, r) for r in _rows(f))
    # Isomere der möglichen Töchter
    iso_by_za: dict[tuple[int, int], list] = defaultdict(list)
    for n in db.nuclides():
        if n.isomer > 0 and n.value("level_energy_kev") is not None:
            iso_by_za[(n.z, n.a)].append(n)

    def level_is(iso, energy, hl) -> bool:
        e_iso = float(iso.value("level_energy_kev"))
        if energy is None:
            return False
        if abs(energy - e_iso) <= max(0.5, 0.001 * e_iso):
            return True
        t = iso.half_life_s
        return bool(hl and t and t != float("inf") and abs(math.log(hl / t)) <= math.log(1.25)
                    and abs(energy - e_iso) <= max(10.0, 0.1 * e_iso))

    acc: dict[tuple[str, str, str], float] = defaultdict(float)
    for rt, r in rows:
        parent = states.lookup(z, a, r.get("p_energy", ""), r.get("p_energy_shift", ""))
        dz, dn = _f(r.get("d_z")), _f(r.get("d_n"))
        if parent is None or dz is None or dn is None:
            continue
        mode = (r.get("decay") or "").strip()
        for iso in iso_by_za.get((int(dz), int(dz + dn)), []):
            if rt == "g":
                if not level_is(iso, _f(r.get("end_level_energy")), _f(r.get("end_level_hl"))):
                    continue
                it = _f(r.get("intensity"))
                if not it:
                    continue
                v = it * (1.0 + (_f(r.get("conversion_coeff")) or 0.0))
            else:
                if not level_is(iso, _f(r.get("daughter_level_energy")), _f(r.get("daughter_level_hl"))):
                    continue
                keys = ("intensity_beta", "intensity_ec") if rt == "bp" else \
                       ("intensity_beta",) if rt == "bm" else ("intensity",)
                v = sum(_f(r.get(k)) or 0.0 for k in keys)
            if v > 0:
                acc[(parent, mode, iso.name)] += v
    return [{"parent": p, "mode": m, "isomer": i, "fraction": round(min(v, 100.0) / 100.0, 8),
             "method": "ENSDF-Niveaubilanz"} for (p, m, i), v in sorted(acc.items())]


def run(root: Path, src_dir: Path, *, min_intensity: float = MIN_INTENSITY, min_half_life_s: float = 0) -> dict:
    """``min_intensity=0``: alle Linien (lokale Datenbanken, ``build --local``).

    ``min_half_life_s``: nur Massenketten wie beim Abruf (``livechart_fetch.targets_from_db``); der
    Zwischenspeicher kann mehr enthalten (für lokale Datenbanken auch T½ < 1 s geholt).
    """
    root, src_dir = Path(root), Path(src_dir)
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Zwischenspeicher fehlt: {src_dir} (python -m nucdb.importers.livechart_fetch)")
    from ..db import NucDB
    db = NucDB(root, overlay=False, sources="all")
    states = _StateMap(db, src_dir)
    by_code = {code(n.z, n.a): (n.z, n.a) for n in db.nuclides()}

    out: dict[str, list[dict]] = defaultdict(list)
    weak: dict[tuple[str, str], list[dict]] = defaultdict(list)
    refs: dict[str, str] = {}
    unmatched: Counter = Counter()
    files = sorted(src_dir.glob("*.csv"))
    # Isomer-Fütterungen zuerst: über sie gehören Kurzlebige zu den Zerfallsreihen (Pb-207m in U-235)
    stems = {p.stem.rpartition("_")[0] for p in files}
    feeds = {za: isomer_feedings(db, states, src_dir, *za) for za in sorted({by_code[s] for s in stems if s in by_code})}
    common.replace_records(root, "isomer_feeding", SOURCE, [f for v in feeds.values() for f in v])
    if min_half_life_s:                              # dieselben Massenketten wie beim Abruf
        from .livechart_fetch import targets_from_db
        wanted = {(z, a) for z, a, _t in targets_from_db(root, min_half_life_s)}
        files = [p for p in files if by_code.get(p.stem.rpartition("_")[0]) in wanted]
        feeds = {za: v for za, v in feeds.items() if za in wanted}
    feed = [f for v in feeds.values() for f in v]
    n_feed = common.replace_records(root, "isomer_feeding", SOURCE, feed)
    for p in files:
        stem, _, rt = p.stem.rpartition("_")
        za = by_code.get(stem)
        if za is None:
            continue
        z, a = za
        for kind, rec, raw in parse_file(p, rt):
            name = states.lookup(z, a, raw.get("p_energy", ""), raw.get("p_energy_shift", ""))
            if name is None:
                unmatched[f"{stem}@{raw.get('p_energy')}"] += 1
                continue
            if kind != "decay_beta" and _is_weak(rec, min_intensity):
                weak[kind, name].append({"nuclide": name, **rec})
                continue
            out[kind].append({"nuclide": name, **rec})
            if name not in refs and raw.get("ensdf_authors"):
                refs[name] = f"{raw['ensdf_authors'].strip()} (ENSDF, Stand {raw.get('ensdf_publication_cut-off', '').strip()})"

    by_nuclide: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for kind, recs in out.items():
        for r in recs:
            by_nuclide[kind, r["nuclide"]].append(r)
    n_weak = 0
    for (kind, name), lines in weak.items():
        keep = _strongest_weak(kind, by_nuclide.get((kind, name), []), lines)
        out[kind].extend(keep)
        n_weak += len(keep)
    n_rep = _mark_repeated(out["decay_gamma"])
    n_sum = sum(common.mark_sum_lines(out[k]) for k in ("decay_gamma", "decay_electron"))

    common.upsert_source(root, {**SOURCE_RECORD, "file_name": f"{len(files)} CSV-Dateien (LiveChart-API)",
                                "retrieved_at": common.now()[:10]})
    counts = {k: common.replace_records(root, k, SOURCE, v) for k, v in out.items()}
    for k in ("decay_gamma", "decay_alpha", "decay_beta", "decay_electron"):
        if k not in out:
            counts[k] = common.replace_records(root, k, SOURCE, [])
    ddep_beta.complete(root, "DDEP")                 # nur lokale Datenbanken mit DDEP
    # ENSDF-Bearbeiter je Nuklid vermerken; decay_source nur, wo noch keine bevorzugte Quelle steht (DDEP)
    with_lines = {r["nuclide"] for recs in out.values() for r in recs}
    from ..fileformat import read_file, write_file
    head, recs = read_file(root / "nuclides.json")
    for r in recs:
        if r["name"] in refs:
            r["ensdf_reference"] = refs[r["name"]]
        if r["name"] in with_lines and not r.get("decay_source"):
            r["decay_source"] = SOURCE
    write_file(root / "nuclides.json", "nuclides", recs)
    summary = (f"ENSDF/LiveChart: {len(files)} Dateien, Gamma/Röntgen {counts['decay_gamma']}, Alpha "
               f"{counts['decay_alpha']}, Beta {counts['decay_beta']}, Elektronen {counts['decay_electron']}; "
               f"{sum(unmatched.values())} Zeilen ohne passenden Mutterzustand; {n_feed} Isomer-Fütterungen; {n_weak} schwache Linien behalten; "
               f"{n_rep} doppelt platzierte Gammalinien und {n_sum} Sammelzeilen gekennzeichnet")
    common.log_import(root, SOURCE, summary)
    return {"counts": counts, "unmatched": unmatched, "summary": summary}
