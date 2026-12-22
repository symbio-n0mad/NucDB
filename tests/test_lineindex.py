"""Zeilenindex großer Dateien (nucdb.lineindex) und das stückweise Lesen in NucDB; erfundene Daten."""

from __future__ import annotations

import json
import os

import pytest

from nucdb import NucDB, levelscheme, lineindex
from nucdb.fileformat import write_file
from nucdb.importers.common import upsert_source
from nucdb.maintenance import create_base, update_manifest

LV = "ENSDF-LEVELS"


def _levels(nuc, n):
    return [{"nuclide": nuc, "index": i, "energy_kev": 100.0 * i, "source": LV, **({"stable": True} if i == 0 else {}),
             "decays": [{"mode": "IT", "percent": 100.0}] if i == 2 else []} for i in range(n)]


@pytest.fixture()
def root(tmp_path):
    r = create_base(tmp_path / "db")
    upsert_source(r, {"key": "TEST", "title": "Test", "redistributable": True})
    write_file(r / "nuclides.json", "nuclides", [
        {"name": "Sn-120", "z": 50, "a": 120, "stable": True}, {"name": "In-120", "z": 49, "a": 120},
        {"name": "Fe-56", "z": 26, "a": 56, "stable": True}, {"name": "Fe-57", "z": 26, "a": 57, "stable": True},
        {"name": "Ni-60", "z": 28, "a": 60, "stable": True}])
    write_file(r / "levels.json", "levels", _levels("Sn-120", 4) + _levels("Ni-60", 3) + _levels("Fe-57", 2))
    write_file(r / "level_gammas.json", "level_gammas", [
        {"nuclide": n, "start_index": 1, "end_index": 0, "energy_kev": 100.0, "source": LV, "start_level_kev": 100.0,
         "end_level_kev": 0.0, "relative_intensity": 100.0} for n in ("Sn-120", "Ni-60", "Fe-57")])
    write_file(r / "decay_placement.json", "decay_placement", [
        {"nuclide": "In-120", "energy_kev": 100.0, "line_source": "TEST", "match": "exact", "daughter": "Sn-120",
         "start_level_kev": 100.0, "end_level_kev": 0.0, "source": LV},
        {"nuclide": "In-120", "energy_kev": 333.0, "line_source": "TEST", "match": "none", "source": LV}])
    write_file(r / "prompt_gamma.json", "prompt_gamma", [
        {"target": "Fe-56", "product": "Fe-57", "energy_kev": 100.0, "start_level_kev": 100.0, "end_level_kev": 0.0,
         "per_capture": 0.5, "source": "EGAF"},
        {"target": "Fe-56", "energy_kev": 7631.0, "sigma_partial_b": 0.65, "source": "PGAA-XLS"}])
    update_manifest(r)
    return r


def test_scan_groups_and_records(root):
    idx = lineindex.scan(root / "level_gammas.json", "nuclide")
    assert sorted(idx.keys()) == ["Fe-57", "Ni-60", "Sn-120"]
    assert [r["nuclide"] for r in idx.records("Ni-60")] == ["Ni-60"]
    assert idx.records("Xx-1") == []
    lv = lineindex.scan(root / "levels.json", "nuclide")
    assert [r["index"] for r in lv.records("Sn-120")] == [0, 1, 2, 3]       # verschachtelte decays stören nicht


def test_scan_rejects_other_layout(tmp_path):
    p = tmp_path / "levels.json"
    p.write_text(json.dumps({"format": "nucdb/levels", "schema_version": "1.6.0", "records": _levels("Sn-120", 2)}))
    assert lineindex.scan(p, "nuclide") is None                            # alles in einer Zeile


def test_changed_file_is_not_read_from_old_index(root):
    p = root / "level_gammas.json"
    idx = lineindex.scan(p, "nuclide")
    st = os.stat(p)
    p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
    assert not idx.fresh() and idx.records("Ni-60") is None


def test_cached_index_reused_and_renewed(root, tmp_path, monkeypatch):
    cache = tmp_path / "c"
    first = lineindex.open_index(root / "levels.json", "nuclide", cache)
    first.remember("note", [1, 2])
    monkeypatch.setattr(lineindex, "scan", lambda *a: pytest.fail("Index hätte aus dem Cache kommen sollen"))
    again = lineindex.open_index(root / "levels.json", "nuclide", cache)
    assert again.groups == first.groups and again.extra == {"note": [1, 2]}
    assert [r["index"] for r in again.records("Ni-60")] == [0, 1, 2]
    monkeypatch.undo()
    p = root / "levels.json"
    st = os.stat(p)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))          # neue Datei: neuer Index
    renewed = lineindex.open_index(p, "nuclide", cache)
    assert renewed.extra == {} and renewed.groups == first.groups


def _full(root):
    """Vergleich: NucDB, die die Dateien ganz liest (wie vor dem Zeilenindex)."""
    db = NucDB(root, overlay=False, sources="all")
    for name in NucDB._INDEXED:
        db._raw(name)
    return db


def test_db_reads_per_nucleus_like_full_load(root):
    db, full = NucDB(root, overlay=False, sources="all"), _full(root)
    for nuc in ("Sn-120", "Ni-60", "Fe-57", "Co-60"):
        assert db.levels(nuc) == full.levels(nuc)
        assert db.level_gammas(nuc) == full.level_gammas(nuc)
    assert db.placements("In-120") == full.placements("In-120") and len(db.placements("In-120")) == 2
    assert db.prompt_gammas(target="Fe-56") == full.prompt_gammas(target="Fe-56")
    assert db.prompt_gammas(target="Fe-56", all_sources=True) == full.prompt_gammas(target="Fe-56", all_sources=True)
    assert db._placement_daughters() == full._placement_daughters() == {"Sn-120": {"In-120"}}
    assert db._capture_products() == full._capture_products() == {"Fe-57": {"Fe-56"}}
    assert levelscheme.parents(db, "Sn-120") == ["In-120"] and levelscheme.captures(db, "Fe-57") == ["Fe-56(n,γ)"]
    assert ("raw", "level_gammas") not in db._cache                          # nie ganz geladen


def test_disabled_source(root):
    db = NucDB(root, overlay=False, sources="all")
    db._cache["disabled"] = (LV,)
    assert not db.has_levels() and db.levels("Sn-120") == [] and db._placement_daughters() == {}
    db2 = NucDB(root, overlay=False, sources="all")
    db2._cache["disabled"] = ("EGAF",)
    assert db2.has_levels() and db2._capture_products() == {}
    assert [x.source for x in db2.prompt_gammas(target="Fe-56")] == ["PGAA-XLS"]


def test_prefetch_and_fallback(root):
    db = NucDB(root, overlay=False, sources="all")
    db._prefetch_levels()
    assert all(("index", n) in db._cache for n in NucDB._INDEXED)
    p = root / "levels.json"                                              # andere Textform: ganz lesen
    p.write_text(json.dumps({"format": "nucdb/levels", "schema_version": "1.6.0", "records": _levels("Sn-120", 2)}))
    db2 = NucDB(root, overlay=False, sources="all")
    assert [x.index for x in db2.levels("Sn-120")] == [0, 1] and ("raw", "levels") in db2._cache
