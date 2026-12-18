"""Kernniveaus und Übergänge (levels.json, level_gammas.json): Abruf-Dateien, Import, API, CLI, nur lokal.

Alle Zahlen sind erfunden (keine Auszüge der nicht weitergebbaren Quelle).
"""

from __future__ import annotations

import pytest

from nucdb import NucDB, cli
from nucdb.fileformat import write_file
from nucdb.importers import levels, levels_fetch
from nucdb.importers.common import upsert_source
from nucdb.locate import PACKAGE_DATA
from nucdb.maintenance import BUILD_STEPS, LOCAL_ONLY, create_base, update_manifest
from nucdb.validate import validate

LEVEL_HEAD = ("z,n,symbol,idx,energy_shift,energy,unc_e,ripl_shift,jp,jp_order,half_life,operator_hl,unc_hl,unit_hl,"
              "half_life_sec,unc_hl,decay_1,decay_1_%,unc_1,decay_2,decay_2_%,unc_2,decay_3,decay_3_%,unc_3,isospin,"
              "magnetic_dipole,unc_mn,electric_quadrupole,unc_eq,ENSDF_publication_cut-off,ENSDF_authors,Extraction_date")
GAMMA_HEAD = ("z,n,symbol,start_level_idx,start_level_energy,unc_sle,start_level_jp,end_level_idx,end_level_energy,"
              "unc_ele,end_level_jp,gamma_idx,energy,unc_en,relative_intensity,unc_ri,multipolarity,mixing_ratio,"
              "unc_mr,b_e1,unc_be1,b_e2,unc_be2,b_m1,unc_bm1,b_m2,unc_bm2,tot_conv_coeff,tce_unc,"
              "ensdf_publication_cut-off,ensdf_authors,Extraction_date")


def _level(idx, e, jp, hl="", sec="", unit="", op="", shift="", decay=("", "")):
    cols = ["50", "70", "Sn", str(idx), shift, str(e), "0.1", "", jp, "1", hl, op, "", unit, sec, "", decay[0],
            decay[1], ""] + [""] * 11 + ["01-Jan-2020", "A. Autor", "2026-12-18"]
    return ",".join(cols)


def _gamma(si, se, ei, ee, e, ri, mult="E2", cc=""):
    cols = ["50", "70", "Sn", str(si), str(se), "", "", str(ei), str(ee), "", "", "0", str(e), "0.05", str(ri), "",
            mult, "", ""] + [""] * 8 + [cc, "", "01-Jan-2020", "A. Autor", "2026-12-18"]
    return ",".join(cols)


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    d = tmp_path_factory.mktemp("levels")
    (d / "120sn_levels.csv").write_text("\n".join([
        LEVEL_HEAD,
        _level(0, 0, "0+", hl="STABLE"),
        _level(1, 1000.0, "2+", hl="1.5", sec="1.5e-12", unit="ps"),
        _level(2, 2500.0, "(4+)", hl="5", sec="300", unit="m", decay=("IT", "100")),
        _level(3, 3000.0, "", hl="0.3", sec="", unit="ns", op="LT"),
        _level(4, 50.0, "", shift="X"),
        _level(5, 3990.0, "(10+)", hl="2", sec="2", unit="s", decay=("IT", "100")),
    ]) + "\n", encoding="utf-8")
    (d / "120sn_gammas.csv").write_text("\n".join([
        GAMMA_HEAD,
        _gamma(1, 1000.0, 0, 0, 999.98, 100, cc="0.0012"),
        _gamma(2, 2500.0, 1, 1000.0, 1500.0, 100),
        _gamma(2, 2500.0, 0, 0, 2499.9, 3.5, mult="[E4]"),
        _gamma(3, 3000.0, 2, 2500.0, 500.0, 100, mult="M1+E2"),
    ]) + "\n", encoding="utf-8")
    (d / "121sn_levels.csv").write_text("0", encoding="utf-8")       # API ohne Daten
    return d


@pytest.fixture(scope="module")
def root(tmp_path_factory, cache):
    r = create_base(tmp_path_factory.mktemp("lvdb") / "db")
    upsert_source(r, {"key": "TEST", "title": "Test", "redistributable": True})
    write_file(r / "nuclides.json", "nuclides", [
        {"name": "Sn-120", "z": 50, "a": 120, "stable": True},
        {"name": "Sn-120m", "z": 50, "a": 120, "isomer": 1,
         "values": {"level_energy_kev": [{"value": 2500.3, "source": "TEST"}],
                    "half_life_s": [{"value": 300.0, "source": "TEST"}]}},
        {"name": "Sn-120m2", "z": 50, "a": 120, "isomer": 2,          # NUBASE-Energie weicht ab, T½ passt
         "values": {"level_energy_kev": [{"value": 4100.0, "source": "TEST"}],
                    "half_life_s": [{"value": 2.5, "source": "TEST"}]}}])
    res = levels.run(r, cache)
    update_manifest(r)
    r.joinpath("_summary.txt").write_text(res["summary"], encoding="utf-8")
    return r


@pytest.fixture()
def db(root):
    return NucDB(root, overlay=False, sources="all")


def test_import(root):
    assert root.joinpath("_summary.txt").read_text(encoding="utf-8") == \
        "Niveaudaten (ENSDF-LEVELS): 1 Kerne, 6 Niveaus, 4 Gammaübergänge"


def test_levels_api(db):
    assert db.has_levels()
    lv = db.levels("Sn-120m")                       # Isomer: Niveaus seines Kerns
    assert [x.energy_text for x in lv] == ["0", "50+X", "1000", "2500", "3000", "3990"]
    g, x, l1, l2, l3, l5 = lv
    assert l5.state == "Sn-120m2"                   # über die Halbwertszeit zugeordnet
    assert g.stable and g.state == "Sn-120" and g.jp == "0+"
    assert l1.half_life_s == pytest.approx(1.5e-12) and l1.state is None
    assert l2.state == "Sn-120m" and l2.decays == (("IT", 100.0),) and l2.jp == "(4+)"
    assert l3.half_life_flag == "LT" and l3.half_life_s is None and l3.fields["half_life_text"] == "0.3 ns"
    assert x.energy_shift == "X" and x.state is None
    assert db.level("Sn-120", 2500.2).index == 2 and db.level("Sn-120", 50.0) is None   # +X zählt nicht


def test_level_gammas_api(db):
    out = db.level_gammas("Sn-120", start=2)
    assert [(t.energy_kev, t.end_index, t.relative_intensity, t.multipolarity) for t in out] == \
        [(1500.0, 1, 100.0, "E2"), (2499.9, 0, 3.5, "[E4]")]
    assert [t.energy_kev for t in db.level_gammas("Sn-120", end=2)] == [500.0]
    assert db.level_gammas("Sn-120", start=1)[0].conversion_coeff == pytest.approx(0.0012)
    assert db.level_gammas("Sn-121") == [] and db.levels("Sn-121") == []


def test_only_local_and_validate(root):
    errs = [i for i in validate(root, distributable=True) if i.level == "error"]
    assert any("levels.json" in str(i) for i in errs) and any("level_gammas.json" in str(i) for i in errs)
    assert not [i for i in validate(root) if i.level == "error"]
    assert "levels" in LOCAL_ONLY and "levels" in [s[0] for s in BUILD_STEPS]
    assert not (PACKAGE_DATA / "levels.json").exists()
    assert not NucDB(PACKAGE_DATA, overlay=False, sources="all").has_levels()


def test_missing_cache_is_skipped(tmp_path):
    r = create_base(tmp_path / "db")
    res = levels.run(r, tmp_path / "nichts")
    assert res["levels"] == 0 and "nucdb fetch levels" in res["summary"]
    assert not (r / "levels.json").exists()


def test_fetch_resumes(tmp_path, monkeypatch):
    calls = []

    def fake(url, target, retries=3):
        calls.append(url)
        target.write_text("0", encoding="utf-8")
        return target
    monkeypatch.setattr(levels_fetch.livechart_fetch, "download", fake)
    monkeypatch.setattr(levels_fetch, "targets", lambda db_path=None: [(50, 120), (50, 121)])
    (tmp_path / "120sn_levels.csv").write_text("0", encoding="utf-8")
    assert levels_fetch.fetch(tmp_path, workers=9, delay=0, log=lambda s: None) == 0
    assert sorted(calls) == sorted(levels_fetch.API.format(kind=k, code=c)
                                   for k, c in (("gammas", "120sn"), ("levels", "121sn"), ("gammas", "121sn")))


def test_cli(root, capsys):
    assert cli.main(["--db", str(root), "--no-overlay", "--all-sources", "levels", "Sn-120", "--gammas"]) == 0
    out = capsys.readouterr().out
    assert "Sn-120: 6 Niveaus, 4 Gammaübergänge" in out and "= Sn-120m" in out and "γ 1500 keV → 1000 keV" in out
    assert cli.main(["--db", str(root), "--no-overlay", "--all-sources", "levels", "Sn-120", "--csv"]) == 0
    assert capsys.readouterr().out.splitlines()[4].startswith("2,2500,,0.1,(4+),300,,Sn-120m")
    assert cli.main(["--db", str(PACKAGE_DATA), "--no-overlay", "--all-sources", "levels", "Co-60"]) == 1
    assert "nucdb fetch levels" in capsys.readouterr().err
