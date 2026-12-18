"""Zerfallsreihen und Ketten mit allen Wegen (nucdb.series, nucdb chain --all-paths)."""

from __future__ import annotations

import math

import pytest

from conftest import MODES, NUCLIDES, _hl
from nucdb import NucDB, names, selection, series
from nucdb.cli import main
from nucdb.fileformat import write_file
from nucdb.locate import PACKAGE_DATA
from nucdb.maintenance import update_manifest
from nucdb.series import MAIN, RARE, SUSPECTED

#: Glieder der Hauptwege, die jede Datenbank haben muss (ohne seltene Zweige wie Pb-210 → Hg-206)
CORE = {
    "Th-232": {"Th-232", "Ra-228", "Ac-228", "Th-228", "Ra-224", "Rn-220", "Po-216", "Pb-212", "Bi-212", "Tl-208",
               "Po-212", "Pb-208"},
    "Np-237": {"Np-237", "Pa-233", "U-233", "Th-229", "Ra-225", "Ac-225", "Fr-221", "At-217", "Bi-213", "Po-213",
               "Tl-209", "Pb-209", "Bi-209", "Tl-205"},
    "U-238": {"U-238", "Th-234", "Pa-234m", "Pa-234", "U-234", "Th-230", "Ra-226", "Rn-222", "Po-218", "Pb-214",
              "At-218", "Bi-214", "Po-214", "Tl-210", "Pb-210", "Bi-210", "Po-210", "Tl-206", "Pb-206"},
    "U-235": {"U-235", "Th-231", "Pa-231", "Ac-227", "Th-227", "Fr-223", "Ra-223", "At-219", "Rn-219", "Bi-215",
              "Po-215", "At-215", "Pb-211", "Bi-211", "Po-211", "Tl-207", "Pb-207"},
}
ENDS = {"Th-232": ("Pb-208",), "Np-237": ("Tl-205",), "U-238": ("Pb-206",), "U-235": ("Pb-207",)}


@pytest.fixture(scope="module")
def packaged():
    return NucDB(PACKAGE_DATA, overlay=False, sources="all")


@pytest.mark.parametrize("root", list(CORE))
def test_series_members_and_ends(packaged, root):
    v = series.build(packaged, root)
    s = series.info(root)
    assert v.info is s and v.a_class == s.a_class and s.end in v.ends()
    assert CORE[root] <= set(v.members())
    assert v.ends() == ENDS[root]
    assert all(names.parse(n)[1] % 4 == s.a_class for n in v.nuclides)       # nichts aus anderen Reihen
    assert not v.open_ends and not v.unknown
    assert series.members(packaged, root) == v.members()


@pytest.mark.parametrize("root", list(CORE))
def test_fractions_reach_the_end(packaged, root):
    v = series.build(packaged, root)
    assert v.fractions[root] == 1.0
    assert math.isclose(sum(v.fractions[n] for n in v.ends()), 1.0, abs_tol=1e-3)
    assert all(0.0 <= f <= 1.0 + 1e-9 for f in v.fractions.values())


def test_branch_fraction_through_tl208(packaged):
    v = series.build(packaged, "Th-232")
    assert v.fractions["Tl-208"] == pytest.approx(0.3594, abs=1e-3)
    assert v.fractions["Po-212"] == pytest.approx(0.6406, abs=1e-3)


@pytest.mark.parametrize("root", list(CORE))
def test_layout_alpha_down_left_beta_right(packaged, root):
    v = series.build(packaged, root)
    assert len(set(v.places.values())) == len(v.places) == len(v.nuclides)
    for b in v.branches:
        if not b.followed:
            continue
        (c1, r1, *_), (c2, r2, *_) = v.places[b.parent], v.places[b.daughter]
        if b.mode == "A":
            assert (c2 - c1, r2 - r1) == (-2, 1), b
        elif b.mode == "B-":
            assert (c2 - c1, r2 - r1) == (1, 0), b
        elif b.mode == "IT":
            assert (c2, r2) == (c1, r1), b                   # Isomer und Grundzustand teilen sich die Zelle


def test_isomers_share_the_cell(packaged):
    v = series.build(packaged, "U-238")
    (c, r, i, k), (c2, r2, i2, k2) = v.places["Pa-234m"], v.places["Pa-234"]
    assert (c, r, k) == (c2, r2, k2) == (c, r, 2) and (i, i2) == (0, 1)        # Isomer oben


def test_cluster_fission_and_double_beta_are_markers(packaged):
    u238 = series.build(packaged, "U-238")
    assert not {"Pb-212", "Tl-208", "Pb-209", "Bi-209", "Tl-205", "Pu-238"} & set(u238.nuclides)
    marks = {(b.parent, b.mode): b for b in u238.branches if b.marker}
    assert marks[("Ra-226", "14C")].marker == series.CLUSTER
    assert marks[("U-238", "SF")].marker == series.FISSION and marks[("U-238", "SF")].target_text == "Spaltprodukte"
    assert marks[("U-238", "2B-")].marker == series.DOUBLE_BETA
    assert marks[("Tl-210", "B-n")].marker == series.OTHER_SERIES            # β⁻n verlässt die Klasse 4n+2
    th = series.build(packaged, "Th-232")
    assert th.out("Th-232", (SUSPECTED,))[0].marker == series.DOUBLE_BETA
    assert "Pb-210" not in th.nuclides                                       # Ra-224 → Pb-210 (¹⁴C)


def test_other_chains(packaged):
    cs = series.build(packaged, "Cs-137")
    assert cs.info is None and cs.a_class is None and cs.members() == ("Cs-137", "Ba-137m", "Ba-137")
    rn = series.build(packaged, "Rn-222")
    assert rn.a_class == 2 and rn.ends() == ("Pb-206",) and "Pb-209" not in rn.nuclides
    assert series.containing(packaged, "Rn-222").root == "U-238"
    assert series.containing(packaged, "Tl-208").root == "Th-232"
    assert series.containing(packaged, "Co-60") is None


def test_historical_names_belong_to_the_series(packaged):
    members = set().union(*(series.members(packaged, s.root) for s in series.SERIES_INFO))
    assert set(series.HISTORICAL) <= members
    assert series.HISTORICAL["Po-218"] == "RaA" and series.HISTORICAL["Tl-208"] == "ThC″"


def test_peak_search_groups_use_the_series(packaged):
    from nucdb.peaksearch import CHAIN_GROUPS, PeakSearcher
    s = PeakSearcher(packaged)
    for key, root in CHAIN_GROUPS.items():
        assert s.group(key) == frozenset(series.members(packaged, root))


def test_texts():
    assert series.format_fraction(0.3594) == "35,94 %"
    assert series.format_fraction(1.4e-4) == "0,014 %"
    assert series.format_fraction(1.9e-8) == "1,9·10⁻⁸"
    assert [series.mode_text(m) for m in ("A", "B-", "EC+B+", "B-n", "14C", "24Ne+26Ne", "2B-", "IT")] == \
        ["α", "β⁻", "EC/β⁺", "β⁻n", "¹⁴C", "²⁴Ne+²⁶Ne", "2β⁻", "IT"]


# --- Stufen der Wege an Testdaten (keine Referenzdaten) -------------------------------------------
EXTRA_NUCLIDES = [
    {"name": "Fr-222", "z": 87, "a": 222, "values": {"half_life_s": [_hl(14.2 * 60)]}},
    {"name": "Hg-210", "z": 80, "a": 210, "stable": True},
    {"name": "Po-214", "z": 84, "a": 214, "values": {"half_life_s": [_hl(1.6e-4)]}},
    {"name": "Pb-210", "z": 82, "a": 210, "stable": True},
]
EXTRA_MODES = [
    {"parent": "Rn-222", "mode": "B-", "daughter": "Fr-222", "branching": 1e-5, "source": "TEST-B"},
    {"parent": "Rn-222", "mode": "2B-", "daughter": "Ra-222", "source": "TEST-A"},
    {"parent": "Rn-222", "mode": "14C", "daughter": "Po-208", "branching": 1e-10, "source": "TEST-A"},
    {"parent": "Pb-214", "mode": "A", "daughter": "Hg-210", "branching": 0.0, "source": "TEST-A"},
    {"parent": "Pb-214", "mode": "A", "daughter": "Hg-210", "branching": 2e-9, "source": "TEST-B"},
    {"parent": "Po-214", "mode": "A", "daughter": "Pb-210", "branching": 1.0, "source": "TEST-B"},
]


@pytest.fixture()
def tiers_db(dbdir):
    nucs = [dict(n, decay_source="TEST-A") if n["name"] in ("Rn-222", "Pb-214") else n for n in NUCLIDES]
    write_file(dbdir / "nuclides.json", "nuclides", nucs + EXTRA_NUCLIDES)
    write_file(dbdir / "decay_modes.json", "decay_modes", MODES + EXTRA_MODES)
    update_manifest(dbdir)
    return dbdir


def test_three_tiers(tiers_db):
    db = NucDB(tiers_db, overlay=False, sources="all")
    v = series.build(db, "Rn-222")
    assert v.a_class is None                                   # U-238 fehlt in den Testdaten
    assert v.tier_of["Fr-222"] == RARE and "Fr-222" not in v.members()
    assert v.open_ends == {"Fr-222": "Zerfallsart unbekannt"}
    by = {(b.parent, b.mode, b.daughter): b for b in v.branches}
    rare = by[("Rn-222", "B-", "Fr-222")]
    assert rare.tier == RARE and rare.followed and rare.source == "TEST-B"
    assert by[("Rn-222", "2B-", "Ra-222")].tier == SUSPECTED and by[("Rn-222", "2B-", "Ra-222")].marker
    assert by[("Rn-222", "14C", "Po-208")].tier == MAIN and by[("Rn-222", "14C", "Po-208")].marker == series.CLUSTER
    zero = by[("Pb-214", "A", "Hg-210")]
    assert zero.tier == MAIN and zero.very_rare and zero.other_value == (2e-9, "TEST-B")
    assert zero.branching_text() == "sehr selten (2·10⁻⁹, TEST-B)"
    assert not any(b.source == "TEST-B" and b.parent == "Pb-214" for b in v.branches)   # nie doppelt
    assert "Hg-210" in v.members() and v.fractions["Hg-210"] == 0.0
    assert v.fractions["At-218"] == pytest.approx(0.0002) and v.fractions["Bi-214"] == pytest.approx(1.0)
    assert set(v.ends()) == {"Hg-210", "Pb-210"}
    assert v.upstream("Bi-214") == {"Rn-222", "Po-218", "Pb-214", "At-218"}
    assert v.downstream("Po-218", (MAIN,)) == {"Pb-214", "At-218", "Bi-214", "Hg-210", "Po-214", "Pb-210"}


def test_open_end_names_disabled_source(tiers_db):
    selection.save_disabled(["TEST-B"])
    db = NucDB(tiers_db, overlay=False)
    v = series.build(db, "Rn-222")
    assert "Fr-222" not in v.nuclides
    assert v.open_ends == {"Po-214": "Zerfallsdaten nur in abgeschalteter Quelle TEST-B"}


def test_cli_all_paths(tiers_db, capsys):
    assert main(["--db", str(tiers_db), "--no-overlay", "chain", "Rn-222", "--all-paths"]) == 0
    out = capsys.readouterr().out
    assert "Kette ab Rn-222" in out and "seltener Weg" in out and "Cluster-Emission, nicht weiterverfolgt" in out
    assert "sehr selten (2·10⁻⁹, TEST-B)" in out and "Hinweis: Fr-222: Zerfallsart unbekannt" in out
    assert main(["--db", str(tiers_db), "--no-overlay", "chain", "Rn-222", "--all-paths", "--csv"]) == 0
    rows = capsys.readouterr().out.splitlines()
    assert rows[0].startswith("parent,mode,daughter,branching,tier")
    assert "Rn-222,B-,Fr-222,1e-05,rare,1,,0,,TEST-B,1" in rows
    assert main(["--db", str(tiers_db), "--no-overlay", "chain", "Rn-222", "--csv"]) == 0
    assert "Po-218,B-,At-218,0.0002,0.0002,,TEST-A" in capsys.readouterr().out
