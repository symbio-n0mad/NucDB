"""Plausibilitätsprüfungen von ``nucdb validate`` (erfundene Datensätze)."""

import pytest

from nucdb.fileformat import read_file, write_file
from nucdb.plausibility import run_checks
from nucdb.validate import validate


def _n(name, z, a, **values):
    return {"name": name, "z": z, "a": a, "decay_source": "S",
            "values": {k: v if isinstance(v, list) else [{"value": v, "source": "S"}] for k, v in values.items()}}


def _data(**files):
    base = {"nuclides": [_n("Co-60", 27, 60, mass_excess_kev=-61650.0, half_life_s=1.66e8),
                         _n("Ni-60", 28, 60, mass_excess_kev=-64470.0), _n("Co-60m", 27, 60, half_life_s=628.0)],
            "decay_modes": [{"parent": "Co-60", "daughter": "Ni-60", "mode": "B-", "branching": 1.0, "source": "S"}],
            "decay_beta": [{"nuclide": "Co-60", "type": "B-", "energy_kev": 317.0, "daughter_level_kev": 2503.0,
                            "intensity": 0.999, "source": "S"}],
            "decay_gamma": [_g(1173.0, 0.999), _g(1332.0, 0.999)]}
    return {**base, **files}


def _g(e, i, **k):
    return {"nuclide": "Co-60", "radiation": "G", "energy_kev": e, "intensity": i, "source": "S", **k}


def _keys(data):
    return {c.key: c.hits for c in run_checks(data)}


def test_consistent_data_has_no_findings():
    assert _keys(_data()) == {}


@pytest.mark.parametrize("key, files", [
    ("beta-minus-sum", {"decay_beta": [{"nuclide": "Co-60", "type": "B-", "energy_kev": 317.0, "daughter_level_kev": 2503.0,
                                        "intensity": 1.4, "source": "S"}]}),
    ("beta-endpoint", {"decay_beta": [{"nuclide": "Co-60", "type": "B-", "energy_kev": 1317.0, "daughter_level_kev": 2503.0,
                                       "intensity": 0.5, "source": "S"}]}),
    ("energy-balance", {"decay_gamma": [_g(1173.0, 0.999), _g(1332.0, 0.999), _g(2000.0, 0.8)]}),
    ("transition-sum", {"decay_gamma": [_g(58.0, 0.5, conversion_coeff=2.0)]}),
    ("repeated-gamma", {"decay_gamma": [_g(1173.0, 0.3), _g(1173.0, 0.3)]}),
    ("activation-product", {"activation_gamma": [{"target": "Co-59", "product": "Co-60", "half_life_s": 628.0}]}),
    ("per-capture", {"prompt_gamma": [{"target": "Co-59", "source": "S", "energy_kev": 5000.0, "per_capture": 2.0,
                                       "capture_state_kev": 7000.0}]}),
    ("half-life-sources", {"nuclides": [_n("Co-60", 27, 60, half_life_s=[
        {"value": 1.66e8, "unc": 1e5, "source": "S", "preferred": True}, {"value": 1.2e8, "unc": 1e5, "source": "X"}])]}),
])
def test_each_check_finds_its_error(key, files):
    assert key in _keys(_data(**files))


def test_flagged_values_are_not_reported_again():
    keys = _keys(_data(decay_gamma=[_g(1173.0, 0.3), _g(1173.0, 0.3, repeated=True)],
                       prompt_gamma=[{"target": "Co-59", "source": "S", "energy_kev": 5000.0, "per_capture": 2.0,
                                      "per_capture_flag": "?", "capture_state_kev": 7000.0}],
                       activation_gamma=[{"target": "Co-59", "product": "Co-60m", "half_life_s": 628.0}]))
    assert not {"repeated-gamma", "per-capture", "activation-product"} & set(keys)


def test_sum_lines_do_not_count_in_energy_balance():
    auger = {"nuclide": "Co-60", "type": "AU", "shell": "K", "energy_kev": 2000.0, "intensity": 0.8, "source": "S"}
    assert "energy-balance" in _keys(_data(decay_electron=[auger]))
    assert "energy-balance" not in _keys(_data(decay_electron=[{**auger, "sum_line": True}]))


def test_validate_summarises_or_lists(dbdir):
    recs = read_file(dbdir / "decay_gamma.json")[1]
    g = next(r for r in recs if r.get("radiation") == "G" and r.get("intensity"))
    write_file(dbdir / "decay_gamma.json", "decay_gamma", recs + [dict(g)])
    short = [i for i in validate(dbdir) if "ohne Kennzeichen" in i.message]
    assert len(short) == 1 and "1 betroffen" in short[0].message and short[0].level == "warning"
    full = [i for i in validate(dbdir, details=True) if "ohne Kennzeichen" in i.message]
    assert [i.record for i in full] == [g["nuclide"]]
