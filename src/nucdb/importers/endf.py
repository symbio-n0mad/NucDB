"""Thermische Neutroneneinfangquerschnitte aus ENDF/B-VIII.1 (frei weitergebbar).

Quelle: Neutronen-Unterbibliothek von ENDF/B-VIII.1 (NNDC, Brookhaven), ein Archiv mit einer
ENDF-6-Datei je Material::

    db-source/endf-b8.1/neutrons-version.VIII.1.tar.gz

Berechnet wird σ(n,γ) bei 0,0253 eV (2200 m/s) und 0 K, also ohne Doppler-Verbreiterung (im
thermischen 1/v-Bereich praktisch ohne Einfluss). In ENDF stehen die Resonanzen nur als Parameter
(Datei 2); der Querschnitt ist Untergrund aus Datei 3 (MT=102) plus Resonanzbeitrag. Dieser wird hier
direkt bei der thermischen Energie ausgewertet – für die Formalismen, die ENDF/B-VIII.1 im
aufgelösten Bereich benutzt:

* LRF=1/2 (SLBW/MLBW): Einfang ist in beiden Fällen die Summe der Breit-Wigner-Terme,
* LRF=3 (Reich-Moore) und LRF=7 (R-Matrix Limited, KRM=3): Reich-Moore-R-Matrix je Spingruppe,
  Einfang = Absorption in den eliminierten γ-Kanal = 1 − Σ|U|² über die offenen Kanäle.

Näherung: Breiten geladener Austrittskanäle (n,p), (n,α) werden als energieunabhängig behandelt
(Q-Wert ≫ thermische Energie). Werte stimmen für die geprüften Nuklide auf wenige Promille mit
veröffentlichten ENDF/B-VIII.1-Werten überein (siehe Tests und Handbuch).

Nur die Standardbibliothek. Aufruf über ``nucdb build`` bzw. direkt::

    python -m nucdb.importers.endf db-source/endf-b8.1/neutrons-version.VIII.1.tar.gz Co-59 Au-197
"""

from __future__ import annotations

import hashlib
import math
import re
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from . import common

SOURCE = "ENDF-B-VIII.1"
ARCHIVE = "neutrons-version.VIII.1.tar.gz"
URL = "https://www.nndc.bnl.gov/endf-releases/releases/B-VIII.1/neutrons/" + ARCHIVE
SHA1 = "d7c59ab05b472601ee38aff86ee394d6814fee7d"          # laut NNDC-Metadaten
E_THERMAL = 0.0253                                          # eV (2200 m/s)
#: k = K_CONST · μ · sqrt(E) mit E in eV, k in 1/(10⁻¹² cm); π/k² ergibt dann barn (ENDF-102, Anh. D)
K_CONST = 2.196807122623e-3

SOURCE_RECORD = {
    "key": SOURCE,
    "title": "ENDF/B-VIII.1 Evaluated Nuclear Data Library, Neutronen-Unterbibliothek",
    "publisher": "National Nuclear Data Center (NNDC), Brookhaven National Laboratory; CSEWG",
    "citation": "G.P.A. Nobre et al., ENDF/B-VIII.1: Updated Nuclear Reaction Data Library for Science and "
                "Applications, Nucl. Data Sheets 202 (2025); doi:10.11578/endf/2571019",
    "url": "https://www.nndc.bnl.gov/endf-library/",
    "doi": "10.11578/endf/2571022",
    "license": "frei verfügbar (US-Regierungsdaten, NNDC)",
    "redistributable": True,
    "notes": "σ(n,γ) bei 0,0253 eV und 0 K aus Datei 3 (MT=102) und den Resonanzparametern (Datei 2) "
             "berechnet von nucdb.importers.endf.",
}


# ----------------------------------------------------------------------------------------------
# ENDF-6 lesen
# ----------------------------------------------------------------------------------------------
_EXP = re.compile(r"([0-9.])([+-])(\d+)$")


def fnum(field: str) -> float:
    """ENDF-Zahl (``1.234567+5`` = 1.234567e5)."""
    s = field.strip()
    if not s:
        return 0.0
    return float(_EXP.sub(r"\1e\2\3", s))


class Section:
    """Zeilen einer Sektion (MF, MT) mit Lesezeiger."""

    def __init__(self, lines: list[str]):
        self.lines = lines
        self.i = 0

    def _fields(self) -> list[str]:
        line = self.lines[self.i]
        self.i += 1
        return [line[k * 11:(k + 1) * 11] for k in range(6)]

    def cont(self) -> list[float]:
        return [fnum(f) for f in self._fields()]

    def list(self) -> tuple[list[float], list[float]]:
        head = self.cont()
        n = int(head[4])
        vals: list[float] = []
        while len(vals) < n:
            vals += [fnum(f) for f in self._fields()]
        return head, vals[:n]

    def tab1(self) -> tuple[list[float], list[int], list[float], list[float]]:
        head = self.cont()
        nr, npts = int(head[4]), int(head[5])
        ints: list[int] = []
        while len(ints) < 2 * nr:
            ints += [int(fnum(f)) for f in self._fields() if f.strip()]
        xy: list[float] = []
        while len(xy) < 2 * npts:
            xy += [fnum(f) for f in self._fields() if f.strip()]
        return head, ints[:2 * nr], xy[0:2 * npts:2], xy[1:2 * npts:2]


def sections(text: str) -> dict[tuple[int, int], list[str]]:
    out: dict[tuple[int, int], list[str]] = {}
    for line in text.splitlines():
        if len(line) < 75:
            continue
        try:
            mf, mt = int(line[70:72]), int(line[72:75])
        except ValueError:
            continue
        if mf and mt:
            out.setdefault((mf, mt), []).append(line)
    return out


def interpolate(x: float, nbt: list[int], xs: list[float], ys: list[float]) -> float:
    """TAB1 an der Stelle x (Interpolationsgesetze 1–5; außerhalb 0)."""
    if not xs or x < xs[0] or x > xs[-1]:
        return 0.0
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    x1, x2, y1, y2 = xs[lo], xs[hi], ys[lo], ys[hi]
    law = 2
    for k in range(0, len(nbt), 2):
        if hi + 1 <= nbt[k]:
            law = nbt[k + 1]
            break
    if x2 == x1 or law == 1:
        return y1
    if law == 3 and x1 > 0 and x > 0:
        return y1 + (y2 - y1) * math.log(x / x1) / math.log(x2 / x1)
    if law == 4 and y1 > 0 and y2 > 0:
        return y1 * math.exp(math.log(y2 / y1) * (x - x1) / (x2 - x1))
    if law == 5 and min(x1, y1, y2, x) > 0:
        return y1 * math.exp(math.log(y2 / y1) * math.log(x / x1) / math.log(x2 / x1))
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1)


# ----------------------------------------------------------------------------------------------
# Physik
# ----------------------------------------------------------------------------------------------
def penetrability(l: int, rho: float) -> float:
    """Durchdringungsfaktor P_l(ρ) für ein ungeladenes Teilchen (harte Kugel)."""
    r2 = rho * rho
    if l == 0:
        return rho
    if l == 1:
        return rho * r2 / (1 + r2)
    if l == 2:
        return rho * r2 * r2 / (9 + 3 * r2 + r2 * r2)
    if l == 3:
        return rho * r2 ** 3 / (225 + 45 * r2 + 6 * r2 * r2 + r2 ** 3)
    if l == 4:
        return rho * r2 ** 4 / (11025 + 1575 * r2 + 135 * r2 * r2 + 10 * r2 ** 3 + r2 ** 4)
    # Rekursion über die Hankel-Funktionen für höhere l
    p_prev, s_prev = rho * r2 ** 4 / (11025 + 1575 * r2 + 135 * r2 * r2 + 10 * r2 ** 3 + r2 ** 4), 0.0
    s_prev = -(44100 + 4725 * r2 + 270 * r2 * r2 + 10 * r2 ** 3) / (11025 + 1575 * r2 + 135 * r2 * r2
                                                                    + 10 * r2 ** 3 + r2 ** 4)
    p, s = p_prev, s_prev
    for ll in range(5, l + 1):
        den = (ll - s_prev) ** 2 + p_prev ** 2
        p = r2 * p_prev / den
        s = r2 * (ll - s_prev) / den - ll
        p_prev, s_prev = p, s
    return p


def shift(l: int, rho: float) -> float:
    r2 = rho * rho
    if l == 0:
        return 0.0
    if l == 1:
        return -1 / (1 + r2)
    if l == 2:
        return -(18 + 3 * r2) / (9 + 3 * r2 + r2 * r2)
    if l == 3:
        return -(675 + 90 * r2 + 6 * r2 * r2) / (225 + 45 * r2 + 6 * r2 * r2 + r2 ** 3)
    return -(44100 + 4725 * r2 + 270 * r2 * r2 + 10 * r2 ** 3) / (11025 + 1575 * r2 + 135 * r2 * r2
                                                                  + 10 * r2 ** 3 + r2 ** 4)


def channel_radius(awri: float) -> float:
    """ENDF-Standardradius a = 0,123·AWRI^⅓ + 0,08 (10⁻¹² cm) für P und S bei NAPS=0."""
    return 0.123 * awri ** (1 / 3) + 0.08


def _solve(a: list[list[complex]], b: list[complex]) -> list[complex]:
    """Kleines komplexes Gleichungssystem (Gauß mit Pivotsuche)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        piv = m[c][c]
        for r in range(c + 1, n):
            f = m[r][c] / piv
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0j] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def reich_moore_capture(e: float, resonances: list[tuple[float, float, list[float]]],
                        entrance: list[int]) -> float:
    """Σ über Eingangskanäle c von 1 − Σ_c' |U_cc'|² (ohne π/k²·g).

    :param resonances: (E_r, Γ_γ, [β_rc …]) mit β = ±sqrt(Γ_c(E)/2) je expliziten Kanal.
    :param entrance: Indizes der Neutronen-Eingangskanäle.
    """
    if not resonances:
        return 0.0
    nch = len(resonances[0][2])
    x = [[0j] * nch for _ in range(nch)]
    for er, gg, beta in resonances:
        d = 1 / complex(er - e, -gg / 2)
        for i in range(nch):
            if beta[i]:
                for j in range(nch):
                    x[i][j] += beta[i] * beta[j] * d
    a = [[(1 if i == j else 0) - 1j * x[i][j] for j in range(nch)] for i in range(nch)]
    tot = 0.0
    for c in entrance:
        col = _solve(a, [1 if i == c else 0 for i in range(nch)])      # Spalte c von (I − iX)⁻¹
        u = [2 * col[i] - (1 if i == c else 0) for i in range(nch)]     # U = 2(I − iX)⁻¹ − I (symmetrisch)
        tot += 1 - sum(abs(v) ** 2 for v in u)
    return tot


@dataclass
class Material:
    name: str            # Dateiname im Archiv
    za: int
    awr: float
    liso: int
    sigma_b: float | None
    note: str = ""
    estimated: bool = False      # künstliche Resonanzen: σ geschätzt, nicht an Messwerte angepasst


def _k(awri: float, e: float) -> float:
    return K_CONST * awri / (awri + 1) * math.sqrt(abs(e))


def _bw_range(sec: Section, lrf: int, naps: int, ap: float, e: float, awri_iso: float) -> float:
    """SLBW/MLBW: Einfang = Σ Breit-Wigner (identisch für LRF=1 und 2)."""
    spi, ap, _0, _1, nls, _2 = sec.cont()
    total = 0.0
    for _ in range(int(nls)):
        head, vals = sec.list()
        awri, qx, l, lrx = head[0], head[1], int(head[2]), int(head[3])
        a = ap if naps == 1 else channel_radius(awri)
        k = _k(awri, e)
        rho = k * a
        p_e, s_e = penetrability(l, rho), shift(l, rho)
        for r in range(int(head[5])):
            er, aj, gt, gn, gg, gf = vals[6 * r:6 * r + 6]
            rho_r = _k(awri, er) * a
            p_r, s_r = penetrability(l, rho_r), shift(l, rho_r)
            if p_r <= 0:
                continue
            gn_e = gn * p_e / p_r
            gx = max(gt - gn - gg - gf, 0.0) if lrx else 0.0
            if gx and e * awri / (awri + 1) + qx < 0:
                gx = 0.0
            ep = er + (s_r - s_e) / (2 * p_r) * gn
            g_tot = gn_e + gg + gf + gx
            gj = (2 * abs(aj) + 1) / (2 * (2 * spi + 1))
            total += math.pi / k ** 2 * gj * gn_e * gg / ((e - ep) ** 2 + g_tot ** 2 / 4)
    return total


def _rm_range(sec: Section, naps: int, ap: float, e: float) -> float:
    """Reich-Moore (LRF=3): Spingruppen (l, J) mit Neutronen- und zwei Spaltkanälen."""
    spi, ap, _lad, _0, nls, _nlsc = sec.cont()
    total = 0.0
    for _ in range(int(nls)):
        head, vals = sec.list()
        awri, apl, l = head[0], head[1], int(head[2])
        a_p = (apl or ap) if naps == 1 else channel_radius(awri)
        k = _k(awri, e)
        p_e = penetrability(l, k * a_p)
        groups: dict[float, list] = {}
        for r in range(int(head[5])):
            er, aj, gn, gg, gfa, gfb = vals[6 * r:6 * r + 6]
            p_r = penetrability(l, _k(awri, er) * a_p)
            if p_r <= 0:
                continue
            gn_e = gn * p_e / p_r
            beta = [math.copysign(math.sqrt(abs(gn_e) / 2), gn),
                    math.copysign(math.sqrt(abs(gfa) / 2), gfa), math.copysign(math.sqrt(abs(gfb) / 2), gfb)]
            groups.setdefault(aj, []).append((er, gg, beta))
        for aj, res in groups.items():
            gj = (2 * abs(aj) + 1) / (2 * (2 * spi + 1))
            total += math.pi / k ** 2 * gj * reich_moore_capture(e, res, [0])
    return total


def _rml_range(sec: Section, e: float) -> float:
    """R-Matrix Limited (LRF=7) mit KRM=3 (Reich-Moore), Breiten (IFG=0), ohne Untergrund-R-Matrix."""
    _a, _b, ifg, krm, njs, _krl = sec.cont()
    if int(krm) != 3 or int(ifg) != 0:
        raise NotImplementedError(f"LRF=7 mit KRM={int(krm)}, IFG={int(ifg)}")
    head, pp = sec.list()
    pairs = [pp[12 * i:12 * i + 12] for i in range(int(head[2]))]
    total = 0.0
    k_in = None
    for _ in range(int(njs)):
        hj, ch = sec.list()
        aj, kbk, kps, nch = hj[0], int(hj[2]), int(hj[3]), int(hj[5])
        chans = [ch[6 * c:6 * c + 6] for c in range(nch)]
        hr, rv = sec.list()
        nrs = int(hr[3])
        per = len(rv) // nrs if nrs else 0
        if kbk or kps:
            raise NotImplementedError("LRF=7 mit Untergrund-R-Matrix oder Phasen")
        gam_index = None
        explicit: list[int] = []
        entrance: list[int] = []
        info = []
        for c, (ppi, l, _sch, _bnd, _ape, apt) in enumerate(chans):
            ma, mb, _za, _zb, ia, ib, q, pnt, _shf, mt = pairs[int(ppi) - 1][:10]
            if int(mt) == 102:
                gam_index = c
                continue
            explicit.append(c)
            mu = ma * mb / (ma + mb)
            e_cm = e * mb / (mb + 1) + q if int(mt) == 2 else e * pairs[0][1] / (pairs[0][1] + 1) + q
            neutral = int(mt) in (2,) or 50 <= int(mt) <= 91
            info.append((c, int(l), mu, e_cm, apt, neutral, int(pnt), q, mb))
            if int(mt) == 2:
                entrance.append(len(explicit) - 1)
                gj = (2 * abs(aj) + 1) / ((2 * abs(ia) + 1) * (2 * abs(ib) + 1))
                k_in = K_CONST * math.sqrt(mu * mb / (mb + 1) * e)
        if gam_index is None or not entrance:
            continue
        res = []
        for r in range(nrs):
            row = rv[r * per:r * per + per]
            er, gams = row[0], row[1:1 + nch]
            beta = []
            for (c, l, mu, e_cm, apt, neutral, pnt, q, mb) in info:
                g = gams[c]
                if e_cm <= 0:
                    beta.append(0.0)
                    continue
                if neutral and pnt != 0:
                    er_cm = abs(er) * mb / (mb + 1) + q
                    p_r = penetrability(l, K_CONST * math.sqrt(mu * abs(er_cm)) * apt)
                    p_e = penetrability(l, K_CONST * math.sqrt(mu * e_cm) * apt)
                    g = g * p_e / p_r if p_r > 0 else 0.0
                beta.append(math.copysign(math.sqrt(abs(g) / 2), g))
            res.append((er, gams[gam_index], beta))
        total += math.pi / k_in ** 2 * gj * reich_moore_capture(e, res, entrance)
    return total


#: Evaluationen ohne gemessene Resonanzen: EMPEND setzt drei Resonanzen mit mittleren Parametern aus RIPL-3 ein
_ARTIFICIAL = re.compile(r"artificial\s+resonances\s+were\s+added\s+by\s+the\s+EMPEND\s+code")


def capture_at(text: str, e: float = E_THERMAL, name: str = "") -> Material:
    """σ(n,γ) eines Materials (ENDF-6-Text) bei der Energie ``e`` (eV), 0 K."""
    secs = sections(text)
    if (1, 451) not in secs or (3, 102) not in secs:
        h = Section(secs.get((1, 451), [" " * 80])).cont()
        return Material(name, int(h[0]), h[1], 0, None, "kein MT=102")
    estimated = bool(_ARTIFICIAL.search(" ".join(line[:66] for line in secs[(1, 451)])))
    s1 = Section(secs[(1, 451)])
    h1 = s1.cont()
    h2 = s1.cont()
    za, awr, liso = int(h1[0]), h1[1], int(h2[3])
    s3 = Section(secs[(3, 102)])
    s3.cont()                                     # HEAD: ZA, AWR
    _h, nbt, xs, ys = s3.tab1()
    sigma = interpolate(e, nbt, xs, ys)
    note = ""
    if (2, 151) in secs:
        sec = Section(secs[(2, 151)])
        head = sec.cont()
        nis = int(head[4])
        if nis != 1:
            return Material(name, za, awr, liso, None, f"{nis} Isotope (Element)")
        _zai, _abn, _0, _lfw, ner, _1 = sec.cont()
        for _ in range(int(ner)):
            el, eh, lru, lrf, nro, naps = sec.cont()
            lru, lrf, nro, naps = int(lru), int(lrf), int(nro), int(naps)
            ap_tab = None
            if nro:
                _hh, ints, ex, ey = sec.tab1()
                ap_tab = interpolate(e, ints, ex, ey)
            inside = el <= e < eh
            if lru == 0:
                sec.cont()
                continue
            if lru != 1:
                break                         # unaufgelöster Bereich liegt immer oberhalb
            if not inside:
                note = "Resonanzbereich oberhalb thermisch"
                break
            ap = ap_tab or 0.0
            if lrf in (1, 2):
                sigma += _bw_range(sec, lrf, naps, ap, e, awr)
                note = "MLBW" if lrf == 2 else "SLBW"
            elif lrf == 3:
                sigma += _rm_range(sec, naps, ap, e)
                note = "Reich-Moore"
            elif lrf == 7:
                sigma += _rml_range(sec, e)
                note = "R-Matrix Limited"
            else:
                raise NotImplementedError(f"LRF={lrf}")
            break
    return Material(name, za, awr, liso, sigma, note, estimated)


# ----------------------------------------------------------------------------------------------
# Archiv → Nuklide
# ----------------------------------------------------------------------------------------------
def iter_archive(path: Path) -> Iterator[tuple[str, str]]:
    with tarfile.open(path) as tf:
        for m in tf:
            if m.isfile() and m.name.endswith(".endf"):
                fh = tf.extractfile(m)
                if fh is not None:
                    yield m.name.rsplit("/", 1)[-1], fh.read().decode("ascii", "replace")


def nuclide_of(mat: Material) -> str | None:
    z, a = divmod(mat.za, 1000)
    if z == 0 or a == 0:
        return None                         # Neutron bzw. natürliches Element
    return common.nuclide_name(z, a, mat.liso)


def compute(path: Path, log=None) -> list[tuple[str, Material]]:
    out = []
    for name, text in iter_archive(path):
        try:
            mat = capture_at(text, name=name)
        except (NotImplementedError, ValueError, IndexError, ZeroDivisionError) as e:
            if log:
                log(f"  {name}: übersprungen ({e})")
            continue
        nuc = nuclide_of(mat)
        if nuc and mat.sigma_b is not None and mat.sigma_b > 0:
            out.append((nuc, mat))
    return out


def fetch(src_dir: Path) -> Path:
    """Archiv von NNDC laden (≈ 344 MB) und die SHA-1-Prüfsumme prüfen."""
    target = Path(src_dir) / ARCHIVE
    if not target.is_file():
        common.download(URL, target)
    check(target)
    return target


def check(path: Path) -> None:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != SHA1:
        raise ValueError(f"{path}: SHA-1 {h.hexdigest()} passt nicht zur NNDC-Angabe {SHA1}")


def _format(v: float) -> str:
    return f"{v:.5g}"


def run(root: Path, src_dir: Path) -> dict:
    root, src_dir = Path(root), Path(src_dir)
    path = src_dir / ARCHIVE
    if not path.is_file():
        raise FileNotFoundError(f"Quelldatei fehlt: {path} (nucdb build --download oder {URL})")
    common.upsert_source(root, {**SOURCE_RECORD, **common.file_info(path), "retrieved_at": common.now()[:10]})
    from ..fileformat import read_file
    known = {r["name"]: r for r in read_file(root / "nuclides.json")[1]}
    vals: dict[str, dict[str, list[dict]]] = {}
    skipped = []
    for nuc, mat in compute(path):
        if nuc not in known:
            skipped.append(nuc)
            continue
        vals[nuc] = {"sigma_capture_b": [{"value": float(_format(mat.sigma_b)), **({"flag": "~"} if mat.estimated else {})}]}
    _c, n_v = common.replace_nuclide_data(root, SOURCE, {}, vals)
    n_est = sum(1 for v in vals.values() if v["sigma_capture_b"][0].get("flag"))
    summary = f"ENDF/B-VIII.1: {n_v} thermische Einfangquerschnitte" + (
        f", davon {n_est} geschätzt (künstliche Resonanzen)" if n_est else "") + (
        f", {len(skipped)} Materialien ohne Nuklid in der Datenbank" if skipped else "")
    common.log_import(root, SOURCE, summary)
    return {"summary": summary}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 2
    want = set(args[1:])
    for name, text in iter_archive(Path(args[0])):
        try:
            mat = capture_at(text, name=name)
        except (NotImplementedError, ValueError) as e:
            print(f"{name}: {e}")
            continue
        nuc = nuclide_of(mat)
        if not want or nuc in want:
            print(f"{nuc or name:10s} {mat.sigma_b if mat.sigma_b is None else _format(mat.sigma_b):>12} b  {mat.note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
