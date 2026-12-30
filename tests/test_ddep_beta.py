"""β-Zweige aus dem ENSDF-Archiv des LNHB (nucdb.importers.ddep_beta). Nur erfundene Werte."""

import zipfile

import pytest

from nucdb.fileformat import read_file, write_file
from nucdb.importers import ddep_beta


def card(kind, energy="", de="", i="", di="", ie="", die="", ft="", q="", dq="", un="", cont=" "):
    """Eine Zeile im 80-Spalten-Format der ENSDF."""
    return (f"{' 60NI':5s}{cont} {kind} {energy:<10s}{de:>2s}{i:<8s}{di:>2s}{ie:<8s}{die:>2s}{ft:<8s}{'':7s}{'':8s}"
            f"{q:<10s}{dq:>2s} {un:<2s} ")


def cont(kind, text):
    return f"{' 60NI':5s}S {kind} {text}".ljust(80)


HEAD = " 60NI     60CO B- DECAY (5 Y)".ljust(80)
NORM = f"{' 60NI':5s}  N {'1.0':<10s}  {'1.0':<8s}  {'0.98':<8s}  {'1.0204082':<8.8s}".ljust(80)
B_MINUS = [HEAD, card("P", "0.0", q="1000.0", dq="2"), NORM,
           card("L", "0.0"), card("B", "1000.0", "2", "60.5", "14", ft="13.3", un="2"), cont("B", "EAV=450.0 25"),
           card("L", "400.0"), card("B", "600.0", "2", "39.5", "3", ft="8.1", un="1U"), cont("B", "EAV=599.0 1"),
           card("B", "600.0", "2", "39.5", "3", ft="8.1", un="1U"),                    # wortgleiche Doppelzeile
           card("L", "500.0"), card("B", "500.0", "2")]                                # nur Obergrenze, ohne Intensität
B_PLUS = ["", HEAD.replace("B-", "EC"), card("P", "50.0", q="2000.0", dq="3"), card("L", "100.0"),
          card("E", "", "", "10.0", "2", "5.0", "1", ft="7"), cont("E", "EAV=400.0 5$CK=0.9"),
          card("L", "1900.0"), card("E", "", "", "", "", "3.0", "1")]                  # reiner Elektroneneinfang


def test_card_layout():
    assert len(B_MINUS[4]) == 80 and B_MINUS[4][77:79] == "2 " and B_MINUS[1][64:74].strip() == "1000.0"


def test_parse_beta_minus():
    a, b = ddep_beta.parse("\n".join(B_MINUS))
    assert (a["type"], a["energy_kev"], a["energy_kev_unc"], a["transition"], a["log_ft"]) == ("B-", 1000.0, 0.2, "2NU", 13.3)
    assert a["intensity"] == pytest.approx(0.605, abs=1e-6) and a["intensity_unc"] == pytest.approx(0.014, abs=1e-6)
    assert (a["mean_energy_kev"], a["mean_energy_kev_unc"]) == (450.0, 2.5)
    # 599 keV im Mittel bei 600 keV Endpunkt ist unmöglich
    assert b["transition"] == "1U" and "mean_energy_kev" not in b and "verworfen" in b["note"] and b["daughter_level_kev"] == 400.0


def test_parse_beta_plus_endpoint_from_q():
    (p,) = ddep_beta.parse("\n".join(B_PLUS))
    assert p["type"] == "B+" and p["energy_kev"] == pytest.approx(2000 + 50 - 100 - 1021.998, abs=0.01)
    assert p["intensity"] == 0.1 and p["ec_intensity"] == 0.05 and "transition" not in p


def test_read_skips_inconsistent_and_unknown(tmp_path):
    f = tmp_path / ddep_beta.ARCHIVE
    with zipfile.ZipFile(f, "w") as z:
        for n in ("Co-60", "Na-22", "Xx-1", "Cs-137"):
            z.writestr(f"{n}.txt", "\n".join(B_MINUS))
    modes = [{"parent": "Co-60", "mode": "B-", "branching": 1.0}, {"parent": "Na-22", "mode": "B-", "branching": 0.5}]
    recs, bad = ddep_beta.read(f, {"Co-60", "Na-22"}, modes)
    assert {r["nuclide"] for r in recs} == {"Co-60"} and bad == ["Na-22"]


def test_complete_fills_missing_means_and_flags_approximations(tmp_path):
    def b(source, level, mean=None, transition=None, **k):
        r = {"nuclide": "Co-60", "type": "B-", "energy_kev": 1000.0 - level, "daughter_level_kev": level, "intensity": 0.3,
             "source": source, "mean_energy_kev": mean, "transition": transition, **k}
        return {key: v for key, v in r.items() if v is not None}
    e = ddep_beta.ENSDF_SOURCE
    write_file(tmp_path / "decay_beta.json", "decay_beta", [
        b(e, 0.0, 380.0, "2NU", mean_energy_kev_flag="~"), b(e, 400.0, 200.0), b(e, 600.0, 120.0, "2NU", mean_energy_kev_flag="~"),
        b("DDEP", 0.0, 450.0, "2NU"), b("DDEP", 400.2), b("DDEP", 600.0, 121.0, "2NU"), b("DDEP", 800.0)])
    recs = read_file(tmp_path / "decay_beta.json")[1]
    write_file(tmp_path / "decay_beta.json", "decay_beta", [r for r in recs if r["source"] == "DDEP"])
    ddep_beta.complete(tmp_path, "DDEP")                     # wie beim Neubau: DDEP zuerst, ENSDF kommt danach
    done = read_file(tmp_path / "decay_beta.json")[1]
    assert all(r.get("mean_energy_kev_flag") == "~" for r in done if r.get("transition"))
    write_file(tmp_path / "decay_beta.json", "decay_beta", [r for r in recs if r["source"] == e] + done)
    for _ in range(2):                                       # zweiter Lauf ändert nichts
        ddep_beta.complete(tmp_path, "DDEP")
        d = [r for r in read_file(tmp_path / "decay_beta.json")[1] if r["source"] == "DDEP"]
        d.sort(key=lambda r: r["daughter_level_kev"])
        assert [r.get("mean_energy_kev") for r in d] == [450.0, 200.0, 121.0, None]
        assert [r.get("mean_energy_kev_flag") for r in d] == [None, None, "~", None]      # 450 ≠ erlaubte Form: eigener Wert
        assert d[1]["note"] == "mittlere Energie aus ENSDF"
