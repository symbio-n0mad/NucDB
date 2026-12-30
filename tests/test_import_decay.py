"""Importer DDEP (Lara) und ENSDF/LiveChart.

Die Lara-Dateien sind hier nur im Format echt: Alle Zahlenwerte sind erfunden bzw. gerundet, weil die
Weitergabe von DDEP-Daten ungeklärt ist (docs/KONZEPT.md, Abschnitt 16).
"""

import json
import zipfile
from pathlib import Path

import pytest

from nucdb import NucDB, units
from nucdb.fileformat import write_file
from nucdb.importers import ddep, livechart
from nucdb.maintenance import create_base, update_manifest
from nucdb.validate import validate

DATA = Path(__file__).parent / "data"
Y = units.YEAR_S



def _lara(name, daughters, half_life, reference, lines):
    """Lara-Datei im Originalformat; ``lines``: (E, u(E), I %, u(I), Typ, Ursprung, Parent)."""
    head = [f"Nuclide ; {name} ", f"Daughter(s) ; {daughters} ; ", f"Half-life ({half_life[0]}) ; {half_life[1]} ; {half_life[2]}",
            f"Reference ; {reference}", "Energy (keV) ; Ener. unc. (keV) ; Intensity (%) ; Int. unc. (%) ; Type ; Origin ; "
            "Lvl. start ; Lvl. end ; Parent"]
    return "\n".join(head + [f"{e} ; {ue} ; {i} ; {ui} ; {t} ; {o} ; 1 ; 0 ; {p}" for e, ue, i, ui, t, o, p in lines]) + "\n"


LARA = {
    "Co-60": _lara("Co-60", "(B-) ; Ni-60 ; 100", ("a", "5.25", "0.01"), "TESTLAB - 2000", [
        ("7.5", "", "0.01", "0.001", "XKa1", "Ni", ""), ("1173.2", "0.1", "99.8", "0.1", "g", "Ni-60", ""),
        ("1332.5", "0.1", "99.9", "0.1", "g", "Ni-60", "")]),
    "Na-22": _lara("Na-22", "(B+, EC) ; Ne-22 ; 100", ("a", "2.6", "0.01"), "TESTLAB - 2000", [
        ("511", "", "180", "1", "g511", "Ne-22", ""), ("1274.5", "0.1", "99.9", "0.1", "g", "Ne-22", "")]),
    # α-Anteil in der Kopfzeile wie im Original fehlerhaft gekürzt (3 statt 36)
    "Bi-212": _lara("Bi-212", "(B-) ; Po-212 ; 64 ;  ; (alpha) ; Tl-208 ; 3", ("h", "1.0", "0.01"), "TESTLAB - 2000", [
        ("727", "0.1", "7", "0.1", "g", "Po-212", "Bi-212"), ("6050", "1", "25", "1", "a", "Bi-212", "Bi-212"),
        ("9500", "1", "0.004", "0.001", "a*", "Po-212", "Bi-212"), ("8785", "1", "100", "", "a", "Po-212", "Po-212")]),
    "Po-210": _lara("Po-210", "(alpha) ; Pb-206 ; 1", ("d", "138", "1"), "TESTLAB - 2000", [
        ("803", "0.1", "0.001", "0.0001", "g", "Pb-206", ""), ("5304", "1", "99.999", "0.001", "a", "Po-210", "")]),
    "Ra-226D": _lara("Ra-226 D", "(alpha) ; Rn-222 ; 1", ("a", "1600", "10"), "TESTLAB - 2000", [
        ("186", "0.1", "3.5", "0.1", "g", "Rn-222", "")]),
    "Sr-90": _lara("Sr-90", "(B-) ; Y-90 ; 100", ("a", "29", "0.1"), "TESTLAB - 2000", [
        ("2186", "0.1", "0.000001", "", "g", "Zr-90", "Y-90")]),
    "Y-90": _lara("Y-90", "(B-) ; Zr-90 ; 100", ("d", "2.7", "0.01"), "TESTLAB - 2000", [
        ("2186", "0.1", "0.000001", "", "g", "Zr-90", "")]),
    "Te-132": _lara("Te-132", "(B-) ; I-132 ; 100", ("d", "3.2", "0.01"), "TESTLAB - 2000", [
        ("228", "0.1", "88", "1", "g", "I-132", "Te-132"), ("668", "0.1", "98", "1", "g", "Xe-132", "I-132"),
        ("773", "0.1", "75", "1", "g", "Xe-132", "I-132")]),
}


#: Nuklidtabelle des LNHB im Originalformat (Bände und Daten erfunden)
TABLE = [{"element": "All", "zNum": "", "aNum": "", "in": "", "lastEntry": "2026-01-02", "type": "N"},
         {"element": "Co", "zNum": 27, "aNum": "60", "in": "8", "lastEntry": "2016-01-01", "type": "2"},
         {"element": "Te", "zNum": 52, "aNum": "132", "in": "99", "lastEntry": "2001-01-01", "type": "1"},
         {"element": "Sr", "zNum": 38, "aNum": "90", "in": "77", "lastEntry": "2026-01-02", "type": "N"}]


def _n(name, z, a, iso=0, stable=False, **vals):
    rec = {"name": name, "z": z, "a": a, "isomer": iso, "stable": stable, "values": {}}
    for q, v in vals.items():
        rec["values"][q] = [{"value": v, "source": "NUBASE2020"}]
    return rec


NUCLIDES = [
    _n("n-1", 0, 1, half_life_s=609.8), _n("H-1", 1, 1, stable=True),
    _n("H-3", 1, 3, half_life_s=12.32 * Y), _n("He-3", 2, 3, stable=True),
    _n("Na-22", 11, 22, half_life_s=2.6018 * Y), _n("Ne-22", 10, 22, stable=True),
    _n("K-45", 19, 45, half_life_s=1068.6), _n("Ca-45", 20, 45, half_life_s=162.6 * 86400),
    _n("Co-60", 27, 60, half_life_s=5.2714 * Y), _n("Co-60m", 27, 60, 1, half_life_s=628.02, level_energy_kev=58.59),
    _n("Ni-60", 28, 60, stable=True), _n("Pb-206", 82, 206, stable=True), _n("Po-210", 84, 210, half_life_s=138.376 * 86400),
    _n("Pb-208", 82, 208, stable=True), _n("Tl-208", 81, 208, half_life_s=183.2), _n("Po-212", 84, 212, half_life_s=2.94e-7),
    _n("Bi-212", 83, 212, half_life_s=3633.0),
    _n("Te-132", 52, 132, half_life_s=3.204 * 86400), _n("I-132", 53, 132, half_life_s=2.295 * 3600),
    _n("Xe-132", 54, 132, stable=True), _n("Sr-90", 38, 90, half_life_s=28.79 * Y),
    _n("Y-90", 39, 90, half_life_s=64.05 * 3600), _n("Zr-90", 40, 90, stable=True),
    _n("Cs-137", 55, 137, half_life_s=30.08 * Y), _n("Ba-137", 56, 137, stable=True),
    _n("Ba-137m", 56, 137, 1, half_life_s=153.12, level_energy_kev=661.659),
]
MODES = [{"parent": "Cs-137", "mode": "B-", "daughter": "Ba-137", "branching": 1.0, "source": "NUBASE2020"},
         {"parent": "n-1", "mode": "B-", "daughter": "H-1", "branching": 1.0, "source": "NUBASE2020"}]


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    r = create_base(tmp_path_factory.mktemp("decay") / "db")
    from nucdb.importers.common import upsert_source
    upsert_source(r, {"key": "NUBASE2020", "title": "Test", "redistributable": True})
    write_file(r / "nuclides.json", "nuclides", NUCLIDES)
    write_file(r / "decay_modes.json", "decay_modes", MODES)
    update_manifest(r)
    lara = tmp_path_factory.mktemp("lara")
    with zipfile.ZipFile(lara / ddep.ARCHIVE, "w") as z:
        for name, text in LARA.items():
            z.writestr(f"{name}.lara.txt", text)
    (lara / ddep.TABLE).write_text(json.dumps({"nucleides": TABLE}), encoding="utf-8")
    ddep.run(r, lara)
    livechart.run(r, DATA / "livechart")
    update_manifest(r)
    return r


@pytest.fixture(scope="module")
def db(root):
    return NucDB(root, overlay=False)


def test_ddep_half_life_preferred_and_year(db):
    co = db.nuclide("Co-60")
    assert co.preferred("half_life_s").source == "DDEP"
    assert co.half_life("a") == pytest.approx(5.25)
    assert co.decay_source == "DDEP"
    assert co.fields["ddep_reference"]== "TESTLAB - 2000"


def test_ddep_gammas_and_xrays(db):
    g = {round(x.energy_kev, 3): x for x in db.gammas("Co-60")}
    assert g[1332.5].intensity == pytest.approx(0.999) and g[1332.5].radiation == "G"
    assert g[1332.5].source == "DDEP"                         # nicht die ENSDF-Zeile
    assert any(x.radiation == "XK" and x.xray_line == "Ka1" for x in g.values())
    ann = db.gammas("Na-22", radiation="ANN")
    assert ann and ann[0].energy_kev == pytest.approx(511.0)


def test_ddep_alpha_branching_derived(db):
    modes = {m.mode: m for m in db.decay_modes("Bi-212")}
    assert modes["B-"].branching == pytest.approx(0.64)
    assert modes["A"].branching == pytest.approx(0.36) and modes["A"].fields["branching_flag"] == "~"
    assert db.decay_modes("Po-210")[0].branching == 1.0


def test_ddep_excludes_progeny_lines(db):
    # Bi-212.lara enthält die 8785-keV-Linie von Po-212 (Parent Po-212) – gehört nicht zu Bi-212
    alphas = db.alphas("Bi-212")
    assert not any(abs(a.energy_kev - 8785) < 1 for a in alphas)
    # β-verzögerte Alphas (a*) gehören dagegen zum Bi-212-Zerfall
    delayed = [a for a in alphas if a.get("beta_delayed")]
    assert delayed and all(a.energy_kev > 9000 for a in delayed)
    assert not db.has_nuclide("Ra-226D")


def test_livechart_beta_minus(db):
    (b,) = db.betas("H-3")
    assert b.source == "ENSDF-LiveChart" and b.type == "B-"
    assert b.energy_kev == pytest.approx(18.59, abs=0.01) and b.mean_energy_kev == pytest.approx(5.68, abs=0.01)


def test_livechart_neutron(db, root):
    from nucdb.importers.livechart_fetch import targets_from_db
    (b,) = db.betas("n-1")
    assert b.energy_kev == pytest.approx(781.92, abs=0.01) and b.mean_energy_kev == pytest.approx(301.37)
    assert b.intensity == pytest.approx(1.0)
    assert (0, 1) in {(z, a) for z, a, types in targets_from_db(root) if "bm" in types}


def test_livechart_beta_plus_endpoint_from_ec_energy(db):
    b = max(db.betas("Na-22"), key=lambda x: x.intensity)
    assert b.type == "B+" and b.energy_kev == pytest.approx(1568.63 - 1021.998, abs=0.01)
    assert b.intensity == pytest.approx(0.899) and b.ec_intensity == pytest.approx(0.1004)


def test_livechart_rejects_inconsistent_mean(db):
    bad = [b for b in db.betas("K-45") if b.get("note")]
    assert bad and bad[0].get("mean_energy_kev") is None


def test_livechart_isomer_assignment(db):
    m = db.emissions("gamma", "Co-60m", all_sources=True)
    assert [round(x.energy_kev, 3) for x in m] == [58.603]
    assert m[0].intensity == pytest.approx(0.0207)
    # Co-60 (DDEP bevorzugt): ENSDF-Zeilen nur mit all_sources
    assert any(x.source == "ENSDF-LiveChart" for x in db.gammas("Co-60", all_sources=True))


def test_electrons_and_fallback_to_ensdf(db):
    e = db.electrons("Na-22")
    assert e and all(x.source == "ENSDF-LiveChart" for x in e)   # DDEP hat keine Elektronen
    assert {x.type for x in e} <= {"AU", "CE"}


def test_valid(root):
    assert not [i for i in validate(root) if i.level == "error"]


def test_progeny_lines_belong_to_their_own_decay(db):
    # Sr-90.lara enthält die 2186-keV-Linie mit Parent Y-90: sie gehört zu Y-90, nicht zu Sr-90
    assert not db.gammas("Sr-90", radiation="G")
    assert any(abs(g.energy_kev - 2186) < 1 for g in db.gammas("Y-90"))


def test_progeny_without_own_file_taken_from_mother_file(db):
    # I-132 hat keine eigene DDEP-Datei; seine Linien stehen in der Te-132-Datei
    i132 = db.nuclide("I-132")
    assert i132.decay_source == "DDEP" and "Te-132" in i132.fields["ddep_reference"]
    top = max(db.gammas("I-132"), key=lambda g: g.intensity or 0)
    assert top.energy_kev == pytest.approx(668) and top.intensity == pytest.approx(0.98)
    # Gammas von Te-132 selbst enthalten keine I-132-Linie
    assert not any(abs(g.energy_kev - 668) < 1 for g in db.gammas("Te-132"))


def test_isomer_feeding_splits_branch(db):
    modes = {m.daughter: m for m in db.decay_modes("Cs-137")}
    assert modes["Ba-137m"].effective_branching == pytest.approx(0.947)
    assert modes["Ba-137m"].get("isomer_feeding") is True
    assert modes["Ba-137"].effective_branching == pytest.approx(0.053)
    assert set(db.chain("Cs-137").nuclides) == {"Cs-137", "Ba-137m", "Ba-137"}
    feeds = db.isomer_feedings("Cs-137")
    assert feeds and feeds[0]["isomer"] == "Ba-137m" and feeds[0]["method"] == "ENSDF-Niveaubilanz"


def test_isomer_feeding_not_applied_to_user_entries(db, tmp_path):
    from nucdb import NucDB
    own = NucDB(db.location, overlay=tmp_path / "ov")
    own.user.add_value("Cs-137", "half_life_s", "30.05 a")      # Werte ändern die Zweige nicht
    assert {m.daughter for m in own.decay_modes("Cs-137")} == {"Ba-137", "Ba-137m"}


def test_decay_source_per_nuclide(db):
    assert db.nuclide("Co-60").decay_source == "DDEP"                  # DDEP bleibt bevorzugt
    assert db.nuclide("H-3").decay_source == "ENSDF-LiveChart"
    assert db.nuclide("Ni-60").decay_source is None


def test_ddep_is_local_only(root):
    assert [i for i in validate(root, distributable=True) if i.level == "error" and "DDEP" in i.message]
    from nucdb.locate import PACKAGE_DATA
    packaged = NucDB(PACKAGE_DATA, overlay=False)
    assert "DDEP" not in packaged.sources()
    assert not any("ddep_reference" in n.fields or n.decay_source == "DDEP" for n in packaged.nuclides())


def test_strongest_weak_lines_kept_only_without_others():
    g = [{"radiation": "G", "intensity": 1e-5}, {"radiation": "G", "intensity": 5e-8},
         {"radiation": "G", "intensity": 0.0}, {"radiation": "XK", "intensity": 5e-4}]
    assert livechart._strongest_weak("decay_gamma", [], g) == g[:1]
    assert livechart._strongest_weak("decay_gamma", [{"radiation": "XK", "intensity": 0.2}], g) == g[:1]
    assert livechart._strongest_weak("decay_gamma", [{"radiation": "G", "intensity": 0.5}], g) == []
    assert livechart._strongest_weak("decay_electron", [], [{"intensity": 1e-5}]) == []


def test_local_build_keeps_all_lines(tmp_path):
    from nucdb.maintenance import IMPORT_LIMITS, LOCAL_IMPORT_LIMITS
    from nucdb.fileformat import read_file
    counts = {}
    for name, limit in (("dist", livechart.MIN_INTENSITY), ("local", 0.0)):
        r = create_base(tmp_path / name)
        write_file(r / "nuclides.json", "nuclides", NUCLIDES)
        livechart.run(r, DATA / "livechart", min_intensity=limit)
        counts[name] = [x for x in read_file(r / "decay_gamma.json")[1] if x.get("source") == "ENSDF-LiveChart"]
    weak = [x for x in counts["local"] if x.get("intensity") is not None and x["intensity"] < livechart.MIN_INTENSITY]
    assert weak and len(counts["local"]) == len(counts["dist"]) + len(weak) - \
        sum(1 for x in counts["dist"] if x.get("intensity") is not None and x["intensity"] < livechart.MIN_INTENSITY)
    m = update_manifest(tmp_path / "local", **{"import": dict(LOCAL_IMPORT_LIMITS)})
    assert m["import"]["min_intensity"] == 0.0
    assert update_manifest(tmp_path / "local")["import"] == LOCAL_IMPORT_LIMITS      # bleibt bei nucdb manifest
    assert update_manifest(tmp_path / "dist")["import"] == IMPORT_LIMITS


def test_series_members_in_packaged_db():
    from nucdb import series
    from nucdb.importers.livechart_fetch import targets_from_db
    from nucdb.locate import PACKAGE_DATA
    db = NucDB(PACKAGE_DATA, overlay=False)
    u238 = series.members(db, "U-238")
    assert {"Pa-234m", "Po-214", "Pb-206"} <= set(u238)
    assert not {"Pb-212", "Tl-208"} & set(u238)                       # nur über ¹⁴C-Emission von Ra-226 erreichbar
    assert (84, 214) in {(z, a) for z, a, _t in targets_from_db(PACKAGE_DATA)}   # T½ < 1 s, aber Reihenglied
    for name in ("Po-210", "Rn-222", "Tc-99", "Po-214"):
        assert db.gammas(name, radiation="G"), name


def test_livechart_xrays_not_doubled_as_gammas(db, root, tmp_path):
    # die API liefert Röntgenlinien auch in der Gamma-Abfrage (137cs_g.csv); sie gehören nur zu XK/XL
    lines = [x for x in db.gammas("Cs-137", all_sources=True) if x.source == livechart.SOURCE]
    by_rad = {(x.radiation, round(x.energy_kev, 3)) for x in lines}
    assert ("G", 661.657) in by_rad and ("XK", 32.193) in by_rad and ("XL", 4.966) in by_rad
    assert not {("G", 32.193), ("G", 4.966)} & by_rad
    assert not [i for i in validate(root) if "zusätzlich als Gammalinie" in i.message]

    import shutil
    from nucdb.fileformat import read_file
    copy = tmp_path / "db"
    shutil.copytree(root, copy)
    _head, recs = read_file(copy / "decay_gamma.json")
    xk = next(r for r in recs if r["nuclide"] == "Cs-137" and r.get("radiation") == "XK")
    write_file(copy / "decay_gamma.json", "decay_gamma", recs + [{**xk, "radiation": "G"}])
    errs = [i for i in validate(copy, check_hashes=False) if i.level == "error"]
    assert any("zusätzlich als Gammalinie" in i.message for i in errs)


def test_ddep_citation_per_nuclide(db):
    co = db.nuclide("Co-60").fields
    assert co["ddep_citation"] == ddep.VOLUMES["8"] and "Vol. 8, Monographie BIPM-5" in co["ddep_citation"]
    assert co["ddep_updated"] == "2016-01-01"
    assert "Band 77 (noch ohne Literaturangabe)" in db.nuclide("Sr-90").fields["ddep_citation"]
    # I-132 hat keine eigene Datei: Zitat der Datei, aus der die Linien stammen (Te-132)
    assert db.nuclide("I-132").fields["ddep_citation"] == ddep.VOLUMES["99"]
    assert ddep.citation(None).startswith("Decay Data Evaluation Project (DDEP)")       # ohne Tabelle
    src = db.sources()["DDEP"]
    assert src.redistributable is False and "verkauft" in src.fields["license"]


RSS = """<?xml version="1.0" encoding="ISO-8859-1"?><rss><channel>
<!-- Template <item><title>DDEP upd: X-1 (1/1/2030)</title><pubDate>Tue, 1 Jan 2030 12:00:00 GMT</pubDate></item> -->
<item><title>DDEP upd: Co-60 (5/3/2026)</title><pubDate>Thu, 5 Mar 2026 12:00:00 GMT</pubDate></item>
<item><title>Laraweb software update</title><pubDate>Fri, 6 Mar 2026 12:00:00 GMT</pubDate></item>
<item><title>DDEP upd: Na-22 (1/1/2025)</title><pubDate>Wed, 1 Jan 2025 12:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_ddep_check_and_update(tmp_path):
    src = tmp_path / "ddep"
    src.mkdir()
    (src / ddep.ARCHIVE).write_bytes(b"alt")
    (src / ddep.TABLE).write_text(json.dumps({"nucleides": TABLE}), encoding="utf-8")
    remote = [dict(e) for e in TABLE] + [{"element": "Na", "zNum": 11, "aNum": "22", "in": "26", "lastEntry": "2026-03-05", "type": "N"}]
    remote[0]["lastEntry"] = remote[1]["lastEntry"] = "2026-03-05"
    files = {ddep.TABLE_URL: json.dumps({"nucleides": remote}).encode(), ddep.RSS_URL: RSS.encode("iso-8859-1"),
             ddep.URL: b"neu", ddep.ddep_beta.URL: b"beta"}
    res = ddep.check_updates(src, get=files.__getitem__)
    assert res["changed"] == ["Co-60"] and res["new"] == ["Na-22"] and not res["up_to_date"]
    assert res["local_date"] == "2026-01-02" and res["remote_date"] == "2026-03-05"
    assert res["news"] == [("2026-03-05", "DDEP upd: Co-60 (5/3/2026)")]          # ohne Vorlage und ältere
    assert "26" in res["unknown_volumes"] or "26" in ddep.VOLUMES
    written = ddep.update(src, get=files.__getitem__)
    assert {p.name for p in written} == {ddep.ARCHIVE, ddep.TABLE, ddep.ddep_beta.ARCHIVE}
    assert (src / ddep.ARCHIVE).read_bytes() == b"neu"
    assert sorted(p.name for p in src.iterdir()) == sorted([ddep.ARCHIVE, ddep.TABLE, ddep.ddep_beta.ARCHIVE])     # keine Historie: alter Stand ersetzt
    assert ddep.update(src, get=files.__getitem__) == []                              # nichts Neues
    assert ddep.check_updates(src, get=files.__getitem__)["up_to_date"]


def _state_map(tmp_path, nuclides, states):
    """_StateMap aus erfundenen Zuständen; states: (Energie, Bezug, T½ in s, Spin)."""
    r = create_base(tmp_path / "db")
    write_file(r / "nuclides.json", "nuclides", nuclides)
    src = tmp_path / "lc"
    src.mkdir()
    z, a = nuclides[0]["z"], nuclides[0]["a"]
    (src / f"{livechart.code(z, a)}_g.csv").write_text(
        "energy,p_energy,p_energy_shift,half_life_sec,jp\n"
        + "".join(f"100,{e},{s},{t},{jp}\n" for e, s, t, jp in states), encoding="utf-8")
    m = livechart._StateMap(NucDB(r, overlay=False), src).mapping(z, a)
    return [m[(float(e), s)] for e, s, _t, _jp in states]


def test_states_swapped_ground_state(tmp_path):
    # ENSDF hält den Zustand für den Grundzustand, den NUBASE als Isomer führt (wie Tb-154, La-146)
    nucs = [_n("Tb-154", 65, 154, half_life_s=36000, spin_parity="3-"),
            _n("Tb-154m", 65, 154, 1, half_life_s=77400, spin_parity="0-", level_energy_kev=130.0),
            _n("Tb-154m2", 65, 154, 2, half_life_s=81720, spin_parity="7-", level_energy_kev=200.0)]
    assert _state_map(tmp_path, nucs, [("0", "", 77400, "0"), ("0", "X", 35900, "3-"), ("0", "Y", 81700, "7-")]) == \
        ["Tb-154m", "Tb-154", "Tb-154m2"]


def test_states_isomer_with_zero_energy(tmp_path):
    # NUBASE nennt für das Isomer 0 ± 100 keV, ENSDF „0+X“ (wie Sb-120m)
    nucs = [_n("Sb-120", 51, 120, half_life_s=953, spin_parity="1+"),
            _n("Sb-120m", 51, 120, 1, half_life_s=497664, spin_parity="8-", level_energy_kev=0.0)]
    assert _state_map(tmp_path, nucs, [("0", "", 953, "1+"), ("0", "X", 497664, "8-")]) == ["Sb-120", "Sb-120m"]


def test_states_never_merged(tmp_path):
    # zwei Zustände mit passender Energie: jeder bekommt höchstens ein Nuklid, der Rest entfällt (wie Ho-156, In-130)
    nucs = [_n("Ho-156", 67, 156, half_life_s=3360, spin_parity="4-"),
            _n("Ho-156m", 67, 156, 1, half_life_s=9.5, spin_parity="1-", level_energy_kev=52.4)]
    assert _state_map(tmp_path, nucs, [("0", "", 3360, "4-"), ("52.4", "", 9.5, "1-"), ("52.4", "X", 456, "9+")]) == \
        ["Ho-156", "Ho-156m", None]


def test_states_same_ground_with_other_half_life(tmp_path):
    # neue Halbwertszeit in NUBASE: der gemeinsame Grundzustand bleibt der Grundzustand (wie Ge-81)
    nucs = [_n("Ge-81", 32, 81, half_life_s=9.0, spin_parity="9/2+"),
            _n("Ge-81m", 32, 81, 1, half_life_s=6.0, spin_parity="(1/2+)", level_energy_kev=679.1)]
    assert _state_map(tmp_path, nucs, [("0", "", 6.4, "(9/2+)"), ("679.1", "", 7.6, "(1/2+)")]) == ["Ge-81", "Ge-81m"]


def test_packaged_db_isomer_radiation():
    from nucdb.locate import PACKAGE_DATA
    db = NucDB(PACKAGE_DATA, overlay=False)
    for name in ("Tb-154", "Tb-154m", "Tb-154m2", "Sb-120m", "Ta-178", "Nb-89m", "Ho-156m2", "La-146", "La-146m"):
        assert db.gammas(name, radiation="G"), name


def test_repeated_gammas_marked_once():
    def g(e, i, **k):
        return {"nuclide": "Ir-194m2", "radiation": "G", "decay_mode": "B-", "energy_kev": e, "intensity": i, **k}
    lines = [g(562.4, 0.35), g(562.4, 0.35), g(562.4, 0.10), g(600.0, None), g(600.0, None), g(600.0, 0.2, radiation="XK")]
    assert livechart._mark_repeated(lines) == 1
    assert [bool(r.get("repeated")) for r in lines] == [False, True, False, False, False, False]


def test_ec_energy_given_as_endpoint():
    row = {"q": "2680", "daughter_level_energy": "880", "p_energy": "0", "intensity_beta": "12"}
    assert livechart._ec_energy({**row, "energy_ec": "1800"}) == 1800.0
    assert livechart._ec_energy({**row, "energy_ec": "778"}) == pytest.approx(778 + 1021.998, abs=0.01)     # wie Rb-84
    assert livechart._ec_energy({**row, "energy_ec": "1500"}) == 1500.0                                     # nur abweichend
    assert livechart._ec_energy({**row, "energy_ec": "778", "intensity_beta": ""}) == 778.0                 # reiner EC-Zweig


def test_packaged_db_corrections():
    from nucdb.locate import PACKAGE_DATA
    db = NucDB(PACKAGE_DATA, overlay=False)
    assert sum(b.intensity for b in db.betas("In-115m")) == pytest.approx(0.05, abs=0.001)
    rb = [b for b in db.betas("Rb-84") if b.type == "B+"]
    assert sorted(round(b.energy_kev) for b in rb) == [782, 1658] and all(b.mean_energy_kev for b in rb)
    pt = {m.daughter: m.effective_branching for m in db.decay_modes("Pt-182")}
    assert pt["Ir-182"] == pytest.approx(0.99962) and sum(pt.values()) == pytest.approx(1.0)
    assert any(g.fields.get("repeated") for g in db.gammas("I-132"))


def test_sum_lines_marked_beside_their_parts():
    from nucdb.importers.common import mark_sum_lines

    def x(kind, label, e=10.0, nuc="Ca-41"):
        key = "xray_line" if kind.startswith("X") else "shell"
        return {"nuclide": nuc, "decay_mode": "EC", "radiation" if kind.startswith("X") else "type": kind, key: label,
                "energy_kev": e, "intensity": 0.1}
    lines = [x("XK", "KA1"), x("XK", "KB"), x("XK", "KpB1"), x("XK", "KB", nuc="K-40"),      # K-40: KB steht allein
             x("AU", "K"), x("AU", "KLL"), x("AU", "L"),
             x("CE", "N+", 661.4), x("CE", "N", 661.4), x("CE", "O", 661.6), x("CE", "N+", 283.0),    # 283: ohne N
             x("XK", "KTot", nuc="U-235"), x("XK", "Kb1", nuc="U-235"), x("XL", "LTot", nuc="U-235")]
    assert mark_sum_lines(lines) == 4
    assert [(r["nuclide"], r.get("xray_line") or r.get("shell"), r["energy_kev"]) for r in lines if r.get("sum_line")] == [
        ("Ca-41", "KB", 10.0), ("Ca-41", "K", 10.0), ("Ca-41", "N+", 661.4), ("U-235", "KTot", 10.0)]


def test_ddep_branch_rounded_to_zero_is_unknown():
    a, b = ddep._fix_modes([{"mode": "A", "daughter": "Hg-206", "pct": "0", "text": "(alpha)"},
                            {"mode": "B-", "daughter": "Bi-210", "pct": "100", "text": "(B-)"}])
    assert "branching" not in a and a["branching_flag"] == "?" and b["branching"] == 1.0


def test_packaged_db_nuclide_review():
    from nucdb.locate import PACKAGE_DATA
    db = NucDB(PACKAGE_DATA, overlay=False)
    (bp,) = [b for b in db.betas("Cl-36") if b.type == "B+"]
    (ann,) = db.gammas("Cl-36", radiation="ANN")
    assert bp.intensity == pytest.approx(1.66e-5) and ann.intensity == pytest.approx(2 * bp.intensity)
    assert next(g for g in db.gammas("Pu-242") if g.energy_kev == 103.5).intensity == pytest.approx(2.53e-5)
    tc = max(db.betas("Tc-99"), key=lambda b: b.intensity)
    assert tc.mean_energy_kev == 98.51 and "mean_energy_kev_flag" not in tc.fields
    cl = next(b for b in db.betas("Cl-36") if b.type == "B-")
    assert cl.fields["mean_energy_kev_flag"] == "~" and db.betas("Bi-210")[0].fields["mean_energy_kev_flag"] == "~"
    k = [g for g in db.gammas("Cs-137", radiation="XK")]
    assert [g.xray_line for g in k if g.fields.get("sum_line")] == ["KB"]
    ca = {e.shell: e for e in db.electrons("Ca-41")}
    assert ca["K"].fields.get("sum_line") and sum(ca[s].intensity for s in ("KLL", "KLX", "KXY")) == pytest.approx(ca["K"].intensity)
    assert db.nuclide("Ca-41").preferred("sigma_capture_b").flag == "~"
    assert db.nuclide("Co-59").preferred("sigma_capture_b").flag is None
