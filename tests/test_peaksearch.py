"""Erweiterte Peak-Suche (nucdb.peaksearch, ohne Oberfläche)."""

import math

import pytest

from nucdb.peaksearch import (PeakSearcher, Query, parse_energies, parse_nuclide_list, NATURAL)


@pytest.fixture()
def ps(db):
    return PeakSearcher(db)


def names_of(hits):
    return {h.nuclide for h in hits}


def test_parse_energies():
    assert parse_energies("609,3") == ["609,3"]
    assert parse_energies("609; 1120") == ["609", "1120"]
    assert parse_energies("609, 1120 1764") == ["609", "1120", "1764"]
    assert parse_energies("1,4608 MeV; 511") == ["1,4608 MeV", "511"]


def test_parse_nuclide_list():
    assert parse_nuclide_list("60Co, Cs137\nK-40 # Kalium") == ["Co-60", "Cs-137", "K-40"]


def test_default_matches_find_gammas(ps, db):
    hits = ps.search(Query(energies=[609.3], tol_kev=1.0))
    assert any(h.nuclide == "Bi-214" and h.kind == "decay" for h in hits)
    old = {(m.kind, round(m.energy_kev, 3)) for m in db.find_gammas(609.3, 1.0)}
    new = {(h.kind, round(h.energy_kev, 3)) for h in hits}
    assert old == new


def test_window_modes(ps):
    plus = ps.search(Query(energies=[1170], tol_kev=5, mode="plus", lists=frozenset({"gamma"})))
    assert names_of(plus) == {"Co-60"}
    minus = ps.search(Query(energies=[1170], tol_kev=5, mode="minus", lists=frozenset({"gamma"})))
    assert minus == []
    unbounded = ps.search(Query(energies=[1300], tol_kev=math.inf, mode="plus", lists=frozenset({"gamma"})))
    assert all(h.energy_kev >= 1300 for h in unbounded) and len(unbounded) == 2
    rng = ps.search(Query(energies=[1000], tol_kev=1400, mode="range", lists=frozenset({"gamma"})))
    assert {round(h.energy_kev) for h in rng} == {1173, 1332, 1275}


def test_lists_beta_and_prompt_separate(ps):
    b = ps.search(Query(energies=[317], tol_kev=1, lists=frozenset({"beta-"})))
    assert [h.nuclide for h in b] == ["Co-60"]
    mean = ps.search(Query(energies=[95.8], tol_kev=0.5, lists=frozenset({"beta-"}), beta_energy="mean"))
    assert [h.nuclide for h in mean] == ["Co-60"]
    p = ps.search(Query(energies=[2223], tol_kev=1, lists=frozenset({"gamma", "prompt"})))
    assert [h.list_key for h in p] == ["prompt"] and p[0].separate and p[0].nuclide == "H-1"
    assert ps.search(Query(energies=[2223], tol_kev=1)) == []          # Standard: keine Prompt-Gammas


def test_nuclide_filters(ps):
    q = dict(energies=[1173.2, 1274.5, 1332.5], tol_kev=1, lists=frozenset({"gamma"}))
    assert names_of(ps.search(Query(**q))) == {"Co-60", "Na-22"}
    assert names_of(ps.search(Query(**q, z=(20, 30)))) == {"Co-60"}
    assert names_of(ps.search(Query(**q, a=(None, 30)))) == {"Na-22"}
    assert names_of(ps.search(Query(**q, n=(30, 40)))) == {"Co-60"}
    assert names_of(ps.search(Query(**q, half_life_s=(3 * 365.25 * 86400, None)))) == {"Co-60"}
    assert names_of(ps.search(Query(**q, decay=frozenset({"β⁺/EC"})))) == {"Na-22"}
    assert names_of(ps.search(Query(**q, state="isomer"))) == set()
    assert names_of(ps.search(Query(**q, group_nuclides=frozenset({"Na-22"})))) == {"Na-22"}
    assert names_of(ps.search(Query(**q, group_nuclides=frozenset({"Na-22"}), group_exclude=True))) == {"Co-60"}
    assert names_of(ps.search(Query(**q, min_intensity=0.9995))) == {"Co-60"}


def test_extra_field_filter(ps, db):
    from nucdb.plotting.data import fields
    f = fields(db)["z"]
    q = Query(energies=[1173.2, 1274.5], tol_kev=1, lists=frozenset({"gamma"}), extra=((f, 25, None),))
    assert names_of(ps.search(q)) == {"Co-60"}


def test_multi_peak_ranking_and_summary(ps):
    q = Query(energies=[609.3, 1764.5, 1332.5], tol_kev=1, lists=frozenset({"gamma"}))
    hits = ps.search(q)
    assert hits[0].nuclide == "Bi-214" and hits[0].peaks_explained == 2
    summ = ps.summarize(hits, q)
    assert summ[0].nuclide == "Bi-214" and summ[0].peaks_explained == 2
    co = next(s for s in summ if s.nuclide == "Co-60")
    assert [round(x.energy_kev) for _k, x in co.others] == [1173]      # Gegenprobe: zweite Co-60-Linie


def test_groups(ps):
    assert ps.chain_nuclides("Rn-222") >= {"Rn-222", "Po-218", "Pb-214", "Bi-214"}
    assert ps.chain_nuclides("gibtsnicht") == frozenset()
    assert "K-40" in ps.group(NATURAL)


def test_own_prompt_gammas_in_overlay(db, tmp_path):
    """Prompt-Gammas lassen sich in der Ergänzungsdatenbank selbst eintragen (Datei prompt_gamma.json)."""
    from nucdb.fileformat import write_file
    ov = tmp_path / "overlay"
    ov.mkdir(exist_ok=True)
    write_file(ov / "prompt_gamma.json", "prompt_gamma",
               [{"target": "Fe-56", "product": "Fe-57", "element": "Fe", "energy_kev": 7631.1,
                 "sigma_partial_b": 0.653, "source": "user"}])
    db.reload()
    hits = PeakSearcher(db).search(Query(energies=[7631], tol_kev=1, lists=frozenset({"prompt"}),
                                         user_only=True))
    assert [h.nuclide for h in hits] == ["Fe-56"] and hits[0].line.user and hits[0].separate
