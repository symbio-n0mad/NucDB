"""Molmassen, spezifische Aktivität, Atomgewichte (CIAAW) – Spezifikation 1.3."""

import math

import pytest

from nucdb import NucDB, physics, units
from nucdb.fileformat import read_file, write_file
from nucdb.importers import ciaaw
from nucdb.maintenance import create_base, update_manifest
from nucdb.models import Nuclide, Value
from nucdb.validate import validate

M_U = physics.MOLAR_MASS_CONSTANT_G


def test_molar_mass_constant():
    # CODATA 2018: M_u = 0.999 999 999 65(30) g/mol
    assert M_U == pytest.approx(0.99999999965, rel=1e-11)


@pytest.mark.parametrize("value, frm, to, expected", [
    (1, "g", "kg", 1e-3),
    (1, "µg", "ng", 1e3),
    (1, "kg/mol", "g/mol", 1e3),
    (1, "GBq/mmol", "Bq/mol", 1e12),
    (1, "Ci/mmol", "GBq/µmol", 0.037),
    (1, "Ci/g", "Bq/g", 3.7e10),
    (1, "MBq/mg", "GBq/g", 1.0),
])
def test_new_units(value, frm, to, expected):
    assert units.convert(value, frm, to) == pytest.approx(expected, rel=1e-12)


def test_gram_to_u_uses_codata():
    assert units.convert(1, "g", "u") == pytest.approx(1e-3 / physics.ATOMIC_MASS_UNIT_KG, rel=1e-12)
    assert units.lookup("ug") == ("mass", "µg")
    assert units.lookup("uCi/g") == ("specific_activity", "µCi/g")
    assert units.parse_quantity("2,5 mg", kind="mass").value == pytest.approx(2.5e-6 / physics.ATOMIC_MASS_UNIT_KG)


def test_molar_mass_and_specific_activity(db):
    co = db.nuclide("Co-60")
    assert co.molar_mass() == pytest.approx(59.9338 * M_U, rel=1e-12)
    assert co.molar_mass("kg/mol") == pytest.approx(59.9338e-3, rel=1e-9)
    lam = math.log(2) / co.half_life_s
    assert co.molar_activity() == pytest.approx(lam * physics.AVOGADRO, rel=1e-12)
    assert co.specific_activity() == pytest.approx(lam * physics.AVOGADRO / (59.9338 * M_U), rel=1e-12)
    assert co.specific_activity("Ci/g") == pytest.approx(co.specific_activity() / 3.7e10, rel=1e-12)


def test_molar_mass_missing_and_fallback(db):
    tc = db.nuclide("Tc-99m")                         # Testdaten ohne Masse
    assert tc.molar_mass() is None and tc.specific_activity() is None
    assert tc.molar_mass(mass_number_fallback=True) == pytest.approx(99 * M_U)
    assert tc.specific_activity(mass_number_fallback=True) > 0
    assert db.nuclide("Ni-60").molar_activity() == 0.0         # stabil


def test_molar_mass_from_mass_excess():
    n = Nuclide("Tc-99m", 43, 99, 1, False, None,
                {"mass_excess_kev": (Value(-87185.3, "NUBASE2020", unc=0.9, preferred=True),)})
    assert n.molar_mass() == pytest.approx((99 - 87185.3 / physics.ATOMIC_MASS_UNIT_KEV) * M_U, rel=1e-12)
    assert n.molar_mass_unc() == pytest.approx(0.9 / physics.ATOMIC_MASS_UNIT_KEV * M_U, rel=1e-9)


# ----------------------------------------------------------------------------------------------
# CIAAW-Importer mit einer nachgebauten Tabelle (Aufbau wie auf ciaaw.org)
# ----------------------------------------------------------------------------------------------
NBSP = "&nbsp;"
FULL_ROWS = {1: f"{NBSP}{NBSP}[1.007{NBSP}84,{NBSP}1.008{NBSP}11]", 2: f"{NBSP}4.002{NBSP}602(2)",
             27: "58.933 194(3)", 82: f"[206.14,{NBSP}207.94]", 92: f"{NBSP}238.028{NBSP}91(3)"}
ABRIDGED_ROWS = {1: "1.0080 &plusmn; 0.0002", 2: "4.0026 &plusmn; 0.0001", 27: "58.933 &plusmn; 0.001",
                 82: "207.2 &plusmn; 1.1", 92: "238.03 &plusmn; 0.01"}
NOTES = {1: '<a href="#m">m</a>', 92: '<a href="#g">g</a> <a href="#m">m</a>'}


def _page(rows: dict[int, str]) -> str:
    from nucdb import elements
    body = "".join(
        f"<tr><td>{z}</td><td>{sym}</td><td><a href='x.htm'>{en.lower()}</a></td>"
        f"<td>{rows.get(z, NBSP + '—')}</td><td>{NOTES.get(z, '')}</td></tr>\n"
        for z, sym, en, _de in elements.all_elements())
    return f"<html><table id='mytable'><tbody>\n{body}</tbody></table></html>"


@pytest.fixture()
def ciaaw_src(tmp_path):
    src = tmp_path / "ciaaw"
    src.mkdir()
    (src / ciaaw.FULL).write_text(_page(FULL_ROWS), encoding="utf-8")
    (src / ciaaw.ABRIDGED).write_text(_page(ABRIDGED_ROWS), encoding="utf-8")
    return src


def test_ciaaw_parse(ciaaw_src):
    d = ciaaw.parse(ciaaw_src / ciaaw.FULL, ciaaw_src / ciaaw.ABRIDGED)
    assert set(d) == {1, 2, 27, 82, 92}                           # „—“ (Tc, Ra …) bleibt leer
    assert d[2] == {"atomic_weight_text": "4.002 602(2)", "atomic_weight_u": 4.002602,
                    "atomic_weight_u_unc": 2e-6}
    assert d[92]["atomic_weight_u"] == 238.02891 and d[92]["atomic_weight_notes"] == "g m"
    h = d[1]                                                      # Intervall → gekürzter Wert
    assert h["atomic_weight_interval_u"] == [1.00784, 1.00811]
    assert (h["atomic_weight_u"], h["atomic_weight_u_unc"]) == (1.008, 0.0002)
    assert h["atomic_weight_text"] == "[1.007 84, 1.008 11]"


def test_ciaaw_run_overrides_pgaa_but_not_manual(tmp_path, ciaaw_src):
    root = create_base(tmp_path / "db")
    els = read_file(root / "elements.json")[1]
    for r in els:
        if r["z"] == 1:
            r.update(atomic_weight_u=1.00794, atomic_weight_source="PGAA-XLS")
        if r["z"] == 27:
            r.update(atomic_weight_u=58.9, atomic_weight_source="manual")
    write_file(root / "elements.json", "elements", els)
    res = ciaaw.run(root, ciaaw_src)
    update_manifest(root)
    assert res["elements"] == 4
    db = NucDB(root, overlay=False)
    h, co, tc = db.element("H"), db.element("Co"), db.element("Tc")
    assert h.atomic_weight == 1.008 and h.get("atomic_weight_source") == "CIAAW2021"
    assert h.atomic_weight_interval == (1.00784, 1.00811)
    assert h.molar_mass() == pytest.approx(1.008 * M_U)
    assert co.atomic_weight == 58.9 and co.get("atomic_weight_source") == "manual"
    assert tc.atomic_weight is None and tc.molar_mass() is None
    assert db.source("CIAAW2021").redistributable
    ciaaw.run(root, ciaaw_src)                                    # erneuter Import: gleiches Ergebnis
    assert NucDB(root, overlay=False).element("U").atomic_weight_unc == 3e-5


def test_validate_atomic_weight_against_isotopes(dbdir):
    nuc = read_file(dbdir / "nuclides.json")[1]
    for r in nuc:
        if r["name"] == "H-1":
            r["values"] = {"abundance_percent": [{"value": 99.9855, "source": "TEST-A"}],
                           "mass_u": [{"value": 1.007825031898, "source": "TEST-A"}]}
        if r["name"] == "H-2":
            r["values"] = {"abundance_percent": [{"value": 0.0145, "source": "TEST-A"}],
                           "mass_u": [{"value": 2.014101777844, "source": "TEST-A"}]}
    write_file(dbdir / "nuclides.json", "nuclides", nuc)
    els = read_file(dbdir / "elements.json")[1]
    h = next(r for r in els if r["z"] == 1)
    h.update(atomic_weight_u=1.008, atomic_weight_u_unc=0.0002, atomic_weight_interval_u=[1.00784, 1.00811],
             atomic_weight_source="TEST-A")
    write_file(dbdir / "elements.json", "elements", els)
    update_manifest(dbdir)
    assert not [i for i in validate(dbdir) if i.file == "elements.json"]
    h.update(atomic_weight_u=2.008)                                # Tippfehler
    h.pop("atomic_weight_interval_u")
    write_file(dbdir / "elements.json", "elements", els)
    h2 = next(r for r in nuc if r["name"] == "H-2")
    h2["values"]["abundance_percent"][0]["value"] = 1.0           # Summe ≠ 100 %
    write_file(dbdir / "nuclides.json", "nuclides", nuc)
    update_manifest(dbdir)
    msgs = [i.message for i in validate(dbdir) if i.level == "warning"]
    assert any("Isotopenzusammensetzung" in m for m in msgs)
    assert any("Summe der Isotopenhäufigkeiten" in m for m in msgs)


def test_cli_element_and_show(dbdir, capsys):
    from nucdb.cli import main
    assert main(["--db", str(dbdir), "--no-overlay", "show", "Co-60", "--activity-unit", "Ci/g"]) == 0
    out = capsys.readouterr().out
    assert "Molmasse" in out and "Ci/g" in out
    assert main(["--db", str(dbdir), "--no-overlay", "element", "Tc"]) == 0
    assert "kein Standardatomgewicht" in capsys.readouterr().out
    assert main(["--db", str(dbdir), "--no-overlay", "element", "Xx"]) == 2


# ----------------------------------------------------------------------------------------------
# Mitgelieferte Datenbank
# ----------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def pkg():
    return NucDB(overlay=False)


def test_package_molar_masses(pkg):
    u238 = pkg.nuclide("U-238")
    assert u238.molar_mass() == pytest.approx(238.0507870, abs=1e-6)
    assert u238.specific_activity() == pytest.approx(1.2445e4, rel=2e-3)          # ≈ 12,4 kBq/g
    assert pkg.nuclide("Ra-226").specific_activity("Ci/g") == pytest.approx(0.989, rel=2e-3)
    assert pkg.nuclide("C-14").specific_activity("GBq/g") == pytest.approx(165.7, rel=2e-3)
    # Isomere haben eine Atommasse (aus dem NUBASE-Massenexzess)
    assert all(n.value("mass_u") is not None for n in pkg.nuclides() if n.isomer)
    tc = pkg.nuclide("Tc-99m")
    assert tc.preferred("mass_u").source == "NUBASE2020"
    assert tc.value("mass_u") - pkg.nuclide("Tc-99").value("mass_u") == pytest.approx(
        tc.value("level_energy_kev") / physics.ATOMIC_MASS_UNIT_KEV, rel=1e-3)


def test_package_atomic_weights(pkg):
    with_aw = [el for el in pkg.elements().values() if el.atomic_weight is not None]
    assert len(with_aw) == 84
    assert pkg.element("U").atomic_weight == 238.02891
    assert pkg.element("Fe").molar_mass() == pytest.approx(55.845, rel=1e-9)
    assert pkg.element("C").atomic_weight_interval == (12.0096, 12.0116)
    assert pkg.element("Ra").atomic_weight is None
