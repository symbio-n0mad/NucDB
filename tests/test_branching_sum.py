"""Gekürzte effektive Anteile (Spezifikation 4.6, seit 1.6) und T½-Filter mit Mutternukliden."""

import pytest

from nucdb import NucDB
from nucdb.db import BRANCHING_SUM_TOLERANCE, _with_effective_branching
from nucdb.models import DecayMode
from nucdb.peaksearch import PeakSearcher, Query

def _m(mode, daughter, b, source="S", parent_mode=None):
    return DecayMode(parent="X-1", mode=mode, daughter=daughter, branching=b, source=source,
                     fields={"parent_mode": parent_mode} if parent_mode else {})


def _eff(modes):
    return {(m.mode, m.source): (m.effective_branching, m.normalized, m.branching_sum) for m in modes}


def test_single_full_branch_loses_excess():
    out = _eff(_with_effective_branching([_m("IT", "X-1", 1.0), _m("B-", "Y-1", 0.0025)]))
    assert out[("IT", "S")] == (pytest.approx(0.9975), True, pytest.approx(1.0025))
    assert out[("B-", "S")] == (0.0025, False, None)


def test_otherwise_scaled_and_per_source():
    modes = [_m("A", "Y-1", 0.6), _m("B+", "Z-1", 0.6), _m("A", "Y-1", 0.5, "T"), _m("B+", "Z-1", 0.5, "T")]
    out = _eff(_with_effective_branching(modes))
    assert out[("A", "S")] == (pytest.approx(0.5), True, pytest.approx(1.2))
    assert out[("B+", "S")][0] == pytest.approx(0.5)
    assert out[("A", "T")] == (0.5, False, None)            # andere Quelle: Summe 1, unverändert


def test_two_full_branches_are_scaled_and_tolerance():
    out = _eff(_with_effective_branching([_m("A", "Y-1", 1.0), _m("SF", None, 1.0)]))
    assert out[("A", "S")][0] == pytest.approx(0.5) and out[("SF", "S")][0] == pytest.approx(0.5)
    small = _eff(_with_effective_branching([_m("A", "Y-1", 1.0), _m("SF", None, BRANCHING_SUM_TOLERANCE / 2)]))
    assert small[("A", "S")] == (1.0, False, None)


def test_informational_and_subbranches_not_counted():
    modes = [_m("B+", "Y-1", 1.0), _m("EC", "Y-1", 0.6, parent_mode="B+"), _m("B+p", "Z-1", 0.3, parent_mode="B+")]
    out = _with_effective_branching(modes)
    assert not any(m.normalized for m in out)
    assert sum(m.effective_branching for m in out if not m.informational) == pytest.approx(1.0)


def test_branches_without_mode_are_not_subbranches():
    # Zweige ohne Zerfallsart (eigene Zerfallswege): kein Hauptzweig ist ihr Teilzweig (None == None)
    out = _with_effective_branching([_m(None, "Y-1", 0.7), _m("B-", "Z-1", 0.3)])
    assert [m.effective_branching for m in out] == [0.7, 0.3]
    out = _with_effective_branching([_m(None, "Y-1", 0.6), _m(None, "Z-1", 0.4)])
    assert [m.effective_branching for m in out] == [0.6, 0.4]
    assert not any(m.normalized or m.informational for m in out)
    # echte Teilzweige daneben werden weiter nur von ihrem Hauptzweig abgezogen
    out = _with_effective_branching([_m(None, "W-1", 0.2), _m("B-", "Y-1", 0.8), _m("B-n", "Z-1", 0.3, parent_mode="B-")])
    assert [m.effective_branching for m in out] == [0.2, 0.5, 0.3]


@pytest.fixture(scope="module")
def real():
    return NucDB(overlay=False, sources="all")


def test_real_data_sums_at_most_one(real):
    for n in real.nuclides():
        s = sum(m.effective_branching for m in real.decay_modes(n.name)
                if not m.informational and m.effective_branching is not None)
        assert s <= 1.0 + 1e-6 + 1e-9, n.name
    co = {m.mode: m for m in real.decay_modes("Co-60m")}
    assert co["IT"].normalized and co["IT"].effective_branching == pytest.approx(0.9975)
    assert co["IT"].branching == 1.0                       # Wert der Quelle bleibt
    mo = real.decay_modes("Mo-99")                         # Isomer-Aufteilung unberührt
    assert not any(m.normalized for m in mo)
    assert sum(m.effective_branching for m in mo) == pytest.approx(1.0)


def test_supported_half_life_and_filter(real):
    ps = PeakSearcher(real)
    assert ps.supported_half_life("Cl-40") == real.nuclide("Cl-40").half_life_s
    assert ps.supported_half_life("Tl-208") >= real.nuclide("Th-232").half_life_s
    assert ps.supported_half_life("Pa-234m") >= real.nuclide("U-238").half_life_s

    def found(par, e):
        return {h.nuclide for h in ps.search(Query(energies=[e], tol_kev=1.0, half_life_s=(3600.0, None),
                                                   half_life_parents=par))}
    assert "Cl-40" in {h.nuclide for h in ps.search(Query(energies=[1460.8], tol_kev=1.0))}
    assert "K-40" in found(True, 1460.8) and "Cl-40" not in found(True, 1460.8)
    assert "Tl-208" in found(True, 2614.5) and "Tl-208" not in found(False, 2614.5)


def _supplemented(chosen, items):
    from nucdb.db import _supplement_modes
    sel = _supplement_modes(chosen, items, ["D", "S"])
    return sel, {(m.mode, m.source): m.effective_branching for m in _with_effective_branching(sel, merged=True)}


def test_missing_branches_come_from_other_sources():
    # wie Cf-252: D nennt nur α mit 100 %, S auch die Spontanspaltung
    d = [_m("A", "Y-1", 1.0, "D")]
    s = [_m("A", "Y-1", 0.97), _m("SF", None, 0.03)]
    assert _supplemented(d, d + s)[1] == {("A", "D"): pytest.approx(0.97), ("SF", "S"): 0.03}
    # auf 0 gerundeter bzw. unbekannter Anteil wird ersetzt (wie Pb-210 α)
    d = [_m("A", "Y-1", None, "D"), _m("B-", "Z-1", 1.0, "D")]
    s = [_m("A", "Y-1", 2e-8), _m("B-", "Z-1", 1.0)]
    assert set(_supplemented(d, d + s)[1]) == {("B-", "D"), ("A", "S")}


def test_supplement_skips_limits_same_kind_and_same_daughter():
    d = [_m("EC+B+", "Y-1", 1.0, "D")]
    limit = _m("IT", "X-1", 0.002)
    limit.fields["branching_flag"] = "<"
    s = [_m("B+", "Y-1", 1.0), _m("e+", "Y-1", 0.9, parent_mode="B+"), limit, _m("SF", None, None)]
    assert _supplemented(d, d + s)[0] is d                   # nichts zu ergänzen
    # Teilzweig mit anderer Tochter: vom Hauptzweig der bevorzugten Quelle abgezogen
    d = [_m("B-", "Y-1", 1.0, "D")]
    s = [_m("B-", "Y-1", 1.0), _m("B-n", "Z-1", 0.1, parent_mode="B-")]
    assert _supplemented(d, d + s)[1] == {("B-", "D"): pytest.approx(0.9), ("B-n", "S"): 0.1}


def test_only_partial_sources_are_supplemented(dbdir):
    from nucdb.fileformat import read_file, write_file
    recs = read_file(dbdir / "decay_modes.json")[1]
    nuc = read_file(dbdir / "nuclides.json")[1]
    parent = next(r["name"] for r in nuc if not r.get("stable"))
    for n in nuc:
        if n["name"] == parent:
            n["decay_source"] = "TEST-B"
    write_file(dbdir / "nuclides.json", "nuclides", nuc)
    base = {"parent": parent, "mode": "A", "daughter": None, "branching": 1.0}
    write_file(dbdir / "decay_modes.json", "decay_modes", [r for r in recs if r["parent"] != parent] + [
        {**base, "source": "TEST-B"}, {**base, "source": "TEST-A"}, {**base, "mode": "SF", "branching": 0.03, "source": "TEST-A"}])
    assert [m.source for m in NucDB(dbdir, overlay=False).decay_modes(parent)] == ["TEST-B"]
    src = read_file(dbdir / "sources.json")[1]
    for r in src:
        if r["key"] == "TEST-B":
            r["decay_modes_partial"] = True
    write_file(dbdir / "sources.json", "sources", src)
    modes = NucDB(dbdir, overlay=False).decay_modes(parent)
    assert [(m.mode, m.source) for m in modes] == [("A", "TEST-B"), ("SF", "TEST-A")]
    assert sum(m.effective_branching for m in modes) == pytest.approx(1.0)
