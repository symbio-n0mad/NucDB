"""Physikalische Plausibilität und Konsistenz der Daten (Teil von ``nucdb validate``).

:mod:`nucdb.validate` prüft die Form (Felder, Verweise, Quellen), dieses Modul den Inhalt: Passen Intensitäten zu den
Zerfallsanteilen, Energien zu den Q-Werten, Quellen zueinander? Alle Nuklide werden gleich streng geprüft. Ein Befund ist
ein Anlass zum Nachsehen, kein Beweis: Viele stehen so in der Quelle (alte Q-Werte, unvollständige Zerfallsschemata).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from . import names
from .physics import PAIR_THRESHOLD_KEV

#: Massenexzess von He-4 in keV (AME2020)
HE4_KEV = 2424.916
#: Zerfallsart → (ΔZ, ΔA, Massenexzess des emittierten Teilchens in keV)
_KINDS = {"B-": (1, 0, 0.0), "EC": (-1, 0, 0.0), "A": (-2, -4, HE4_KEV)}


@dataclass
class Check:
    """Eine Prüfung mit allen Befunden: (Nuklid, Einzelheit)."""
    key: str
    file: str
    title: str
    hits: list[tuple[str, str]] = field(default_factory=list)


def _pref(vals) -> dict:
    if isinstance(vals, dict):
        return vals
    if not isinstance(vals, list) or not vals:
        return {}
    return next((v for v in vals if isinstance(v, dict) and v.get("preferred")), vals[0]) or {}


def _num(x) -> float:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0


def _kind(mode: str | None) -> str:
    """Zerfallsart auf B-, EC (mit β⁺), A, IT zurückführen; Teilzweige wie B-n bleiben."""
    m = str(mode or "")
    return "EC" if m in ("B+", "e+", "EC", "EC+B+") else m


def _differs(a: float, b: float, factor: float) -> bool:
    return a > 0 and b > 0 and abs(math.log(a / b)) > math.log(factor)


class _Data:
    def __init__(self, data: dict[str, list[dict]]):
        self.nuclides = {str(r.get("name")): r for r in data.get("nuclides", [])}
        self.lines: dict[str, dict[tuple[str, str], list[dict]]] = {}
        for f in ("decay_gamma", "decay_alpha", "decay_beta", "decay_electron"):
            by: dict[tuple[str, str], list[dict]] = defaultdict(list)
            for r in data.get(f, []):
                by[str(r.get("nuclide")), str(r.get("source"))].append(r)
            self.lines[f] = by
        modes: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
        for r in data.get("decay_modes", []):
            if not r.get("parent_mode"):
                modes[str(r.get("parent"))][str(r.get("source"))].append(r)
        self.shares: dict[str, dict[str, float | None]] = {}
        for n, by_src in modes.items():
            src = (self.nuclides.get(n) or {}).get("decay_source")
            ms = by_src.get(src) or by_src.get("NUBASE2020") or next(iter(by_src.values()))
            acc: dict[str, float | None] = {}
            for m in ms:
                k, b = _kind(m.get("mode")), m.get("branching")
                old = acc.get(k, 0.0)
                acc[k] = None if b is None or old is None else old + _num(b)
            self.shares[n] = acc

    def value(self, name: str, quantity: str) -> tuple[float | None, float]:
        v = _pref(((self.nuclides.get(name) or {}).get("values") or {}).get(quantity))
        x = v.get("value")
        return (None if not isinstance(x, (int, float)) else float(x)), _num(v.get("unc"))

    def share(self, name: str, prefix: str) -> float | None:
        """Summe der Anteile, deren Art mit prefix beginnt (β⁻ mit B-n …); None = unbekannt."""
        vals = [b for k, b in self.shares.get(name, {}).items() if k == prefix or (prefix == "B-" and k.startswith("B-"))]
        return None if not vals or any(v is None for v in vals) else sum(vals)

    def q(self, name: str, kind: str) -> tuple[float | None, float]:
        """Zerfallsenergie zum Grundzustand der Tochter aus den Massenexzessen (Isomere mit Anregungsenergie)."""
        r = self.nuclides.get(name)
        if r is None:
            return None, 0.0
        me, u = self.value(name, "mass_excess_kev")
        if kind == "IT":
            e, ue = self.value(name, "level_energy_kev")
            return e, ue
        dz, da, off = _KINDS[kind]
        try:
            d = names.canonical_name(r["z"] + dz, r["a"] + da, 0)
        except (KeyError, ValueError, names.NuclideNameError):
            return None, 0.0
        md, ud = self.value(d, "mass_excess_kev")
        return (None, 0.0) if me is None or md is None else (me - md - off, math.hypot(u, ud))


def run_checks(data: dict[str, list[dict]]) -> list[Check]:
    """Alle Prüfungen; ``data`` = Datensätze je Datei (wie in :func:`nucdb.validate.validate`). Nur Prüfungen mit Befunden."""
    d = _Data(data)
    checks = [*_intensities(d), *_energies(d), *_sources(d), *_neutron(d, data)]
    for c in checks:
        c.hits.sort(key=lambda h: _order(h[0]))
    return [c for c in checks if c.hits]


def _order(name: str):
    try:
        return (0, names.sort_key(name))
    except names.NuclideNameError:
        return (1, name)


def _intensities(d: _Data) -> list[Check]:
    bm = Check("beta-minus-sum", "decay_beta.json", "Summe der β⁻-Intensitäten größer als der Zerfallsanteil")
    bp = Check("beta-plus-sum", "decay_beta.json", "Summe aus β⁺ und EC größer als der Zerfallsanteil")
    al = Check("alpha-sum", "decay_alpha.json", "Summe der α-Intensitäten größer als der Zerfallsanteil")
    tr = Check("transition-sum", "decay_gamma.json", "Übergang mit Konversion häufiger als einmal je Zerfall")
    an = Check("annihilation", "decay_gamma.json", "511-keV-Intensität passt nicht zu den β⁺-Zweigen")
    rp = Check("repeated-gamma", "decay_gamma.json", "doppelte Gammalinie ohne Kennzeichen repeated")

    def compare(c: Check, name: str, total: float, share: float | None) -> None:
        if share is not None and total > 1.1 * share + 0.02:
            c.hits.append((name, f"ΣI = {total:.4g}, Anteil {share:.4g}"))
    for (n, _s), rows in d.lines["decay_beta"].items():
        for typ, prefix, c in (("B-", "B-", bm), ("B+", "EC", bp)):
            sel = [r for r in rows if r.get("type") == typ]
            if sel:
                compare(c, n, sum(_num(r.get("intensity")) + _num(r.get("ec_intensity")) for r in sel), d.share(n, prefix))
    for (n, _s), rows in d.lines["decay_alpha"].items():
        compare(al, n, sum(_num(r.get("intensity")) for r in rows if not r.get("beta_delayed")), d.share(n, "A"))
    for (n, s), rows in d.lines["decay_gamma"].items():
        many = [r for r in rows if r.get("radiation") == "G"
                and _num(r.get("intensity")) * (1 + _num(r.get("conversion_coeff"))) > 1.1]
        if many:
            r = max(many, key=lambda r: _num(r.get("intensity")) * (1 + _num(r.get("conversion_coeff"))))
            tr.hits.append((n, f"{r['energy_kev']:g} keV: {_num(r.get('intensity')) * (1 + _num(r.get('conversion_coeff'))):.4g}"))
        plus = sum(_num(r.get("intensity")) for r in d.lines["decay_beta"].get((n, s), []) if r.get("type") == "B+")
        ann = sum(_num(r.get("intensity")) for r in rows if r.get("radiation") == "ANN")
        if plus and ann and abs(ann - 2 * plus) > 0.2 * max(ann, 2 * plus) + 0.02:
            an.hits.append((n, f"I(511) = {ann:.3g}, 2·Σβ⁺ = {2 * plus:.3g}"))
        seen: set[tuple] = set()
        double = 0
        for r in rows:
            if r.get("radiation") == "G" and r.get("intensity") and not r.get("repeated"):
                k = (r.get("decay_mode"), r.get("energy_kev"), r.get("intensity"), r.get("origin"))
                double += k in seen
                seen.add(k)
        if double and s != "DDEP":           # DDEP teilt die Intensität dort teils auf, teils nicht
            rp.hits.append((n, f"{s}: {double}"))
    return [bm, bp, al, tr, an, rp]


def _energies(d: _Data) -> list[Check]:
    bal = Check("energy-balance", "decay_gamma.json", "mehr Strahlungsenergie je Zerfall als der Q-Wert hergibt")
    end = Check("beta-endpoint", "decay_beta.json", "β-Endpunkt passt nicht zu Q-Wert und Tochterniveau")
    qv = Check("q-value", "nuclides.json", "Q-Wert passt nicht zu den Massenexzessen")
    for n in d.nuclides:
        for quantity, kind in (("q_beta_minus_kev", "B-"), ("q_ec_kev", "EC"), ("q_alpha_kev", "A")):
            q, _u = d.value(n, quantity)
            calc, uc = d.q(n, kind)
            if q is not None and calc is not None and abs(q - calc) > max(5.0, uc):
                qv.hits.append((n, f"{quantity}: {q:.1f}, {calc:.1f} keV"))
    for (n, _s), rows in d.lines["decay_beta"].items():
        for typ, kind in (("B-", "B-"), ("B+", "EC")):
            q, u = d.q(n, kind)
            if q is None:
                continue
            bad = []
            for r in rows:
                if r.get("type") != typ or _kind(r.get("decay_mode") or kind) != kind or _num(r.get("intensity")) < 0.01:
                    continue
                want = q - _num(r.get("daughter_level_kev")) - (PAIR_THRESHOLD_KEV if typ == "B+" else 0.0)
                delta = _num(r.get("energy_kev")) - want
                if abs(delta) > max(200.0, 3 * math.hypot(u, _num(r.get("energy_kev_unc")))):
                    bad.append((abs(delta), f"{r['energy_kev']:.0f} keV, Δ = {delta:+.0f} keV"))
            if bad:
                end.hits.append((n, max(bad)[1]))
    for n, shares in d.shares.items():
        avail = 0.0
        for k, b in shares.items():
            if b is not None and b < 1e-3:
                continue
            q = d.q(n, k)[0] if k in ("B-", "EC", "A", "IT") else None
            if b is None or q is None:
                avail = math.nan
                break
            avail += b * q
        if not avail > 20:                                        # auch unbekannt (nan)
            continue
        a = d.nuclides.get(n, {}).get("a") or 0
        for s in _sources_of(d, n):
            e = sum(_num(r.get("intensity")) * r["energy_kev"] for r in d.lines["decay_gamma"].get((n, s), [])
                    if r.get("radiation") != "ANN" and not r.get("repeated") and not r.get("sum_line"))
            e += sum(_num(r.get("intensity")) * r["energy_kev"] for r in d.lines["decay_electron"].get((n, s), [])
                     if not r.get("sum_line"))
            e += sum(_num(r.get("intensity")) * r["energy_kev"] * a / (a - 4)
                     for r in d.lines["decay_alpha"].get((n, s), []) if not r.get("beta_delayed") and a > 4)
            e += sum(_num(r.get("intensity")) * (r["energy_kev"] + (PAIR_THRESHOLD_KEV if r.get("type") == "B+" else 0))
                     for r in d.lines["decay_beta"].get((n, s), []))
            if e > 1.1 * avail + 20:
                bal.hits.append((n, f"{s}: {e:.0f} keV, Q {avail:.0f} keV"))
    return [bal, end, qv]


def _sources_of(d: _Data, name: str) -> list[str]:
    if not hasattr(d, "_src"):
        d._src = defaultdict(set)
        for by in d.lines.values():
            for n, s in by:
                d._src[n].add(s)
    return sorted(d._src.get(name, ()))


def _sources(d: _Data) -> list[Check]:
    hl = Check("half-life-sources", "nuclides.json", "Halbwertszeiten der Quellen weichen über 10 % und 3σ ab")
    sg = Check("sigma-sources", "nuclides.json", "Einfangquerschnitte der Quellen weichen über Faktor 2 ab")
    ga = Check("gamma-sources", "decay_gamma.json", "Gammaintensitäten der Quellen weichen über 10 % und 3σ ab")
    for n, r in d.nuclides.items():
        vals = r.get("values") or {}
        for q, factor, c in (("half_life_s", 1.1, hl), ("sigma_capture_b", 2.0, sg)):
            vs = [v for v in vals.get(q) or [] if isinstance(v, dict) and _num(v.get("value")) > 0
                  and v.get("flag") not in ("<", ">")] if isinstance(vals.get(q), list) else []
            if len(vs) < 2:
                continue
            a = _pref(vs)
            for b in vs:
                u = 3 * math.hypot(_num(a.get("unc")), _num(b.get("unc")))
                if b is not a and _differs(a["value"], b["value"], factor) and abs(a["value"] - b["value"]) > u:
                    c.hits.append((n, f"{a.get('source')} {a['value']:.4g}, {b.get('source')} {b['value']:.4g}"))
    gam = d.lines["decay_gamma"]
    for (n, s), rows in gam.items():
        if s != "DDEP":
            continue
        other = [y for y in gam.get((n, "ENSDF-LiveChart"), []) if y.get("radiation") == "G" and _num(y.get("intensity"))]
        bad = []
        for x in rows:
            i = _num(x.get("intensity"))
            if x.get("radiation") != "G" or i < 0.01:
                continue
            near = [y for y in other if abs(y["energy_kev"] - x["energy_kev"]) < 0.7 and not y.get("repeated")]
            if not near:
                continue
            total = sum(_num(y["intensity"]) for y in near)              # DDEP fasst Multipletts zusammen
            y = min(near, key=lambda y: abs(_num(y["intensity"]) - i))
            j = min((_num(y["intensity"]), total), key=lambda v: abs(v - i))
            if _differs(i, j, 1.1) and abs(i - j) > 3 * math.hypot(_num(x.get("intensity_unc")), _num(y.get("intensity_unc"))):
                bad.append((abs(math.log(i / j)), f"{x['energy_kev']:g} keV: DDEP {i:.4g}, ENSDF {j:.4g}"))
        if bad:
            ga.hits.append((n, max(bad)[1]))
    return [hl, sg, ga]


def _neutron(d: _Data, data: dict[str, list[dict]]) -> list[Check]:
    ac = Check("activation-product", "activation_gamma.json", "Halbwertszeit der Aktivierungslinie passt nicht zum Produkt")
    pc = Check("per-capture", "prompt_gamma.json",
               "Intensität je Einfang über der Neutronenseparationsenergie und nicht gekennzeichnet")
    seen: set[tuple] = set()
    for r in data.get("activation_gamma", []):
        p, t = str(r.get("product")), _num(r.get("half_life_s"))
        k = (r.get("target"), p, r.get("half_life_s"))
        h = d.value(p, "half_life_s")[0]
        if k not in seen and h and _differs(t, h, 1.1):
            ac.hits.append((p, f"Target {r.get('target')}: {t:.4g} s, {h:.4g} s"))
        seen.add(k)
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in data.get("prompt_gamma", []):
        if r.get("per_capture") is not None and r.get("per_capture_flag") != "?":
            by[str(r.get("target")), str(r.get("source"))].append(r)
    for (t, _s), rows in by.items():
        sn = _num(rows[0].get("capture_state_kev"))
        e = sum(_num(r["per_capture"]) * r["energy_kev"] for r in rows)
        if sn and e > 1.15 * sn:
            pc.hits.append((t, f"{e:.0f} keV, Sn {sn:.0f} keV"))
    return [ac, pc]
