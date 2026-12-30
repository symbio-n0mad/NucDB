"""ENDF/B-VIII.1-Importer: thermischer Einfangquerschnitt aus synthetischen ENDF-6-Dateien."""

import io
import math
import tarfile

import pytest

from nucdb import NucDB
from nucdb.importers import endf

MAT = 2725
E = endf.E_THERMAL


def _f(x) -> str:
    if isinstance(x, int):
        return f"{x:11d}"
    return (f"{x:.5e}" if x >= 0 else f"{x:.4e}").rjust(11)


def _line(fields, mf, mt) -> str:
    body = "".join(_f(x) for x in fields) + " " * (11 * (6 - len(fields)))
    return f"{body}{MAT:4d}{mf:2d}{mt:3d}{0:5d}"


def cont(mf, mt, *f):
    return [_line(f, mf, mt)]


def lst(mf, mt, head, values):
    out = [_line(list(head[:4]) + [len(values), head[5]], mf, mt)]
    for i in range(0, len(values), 6):
        out.append(_line(values[i:i + 6], mf, mt))
    return out


def tab1(mf, mt, head, xs, ys):
    out = [_line(list(head[:4]) + [1, len(xs)], mf, mt), _line([len(xs), 2], mf, mt)]
    xy = [v for p in zip(xs, ys) for v in p]
    for i in range(0, len(xy), 6):
        out.append(_line(xy[i:i + 6], mf, mt))
    return out


AWR, SPI = 58.4, 3.5                     # „Co-59“-artig
ER, GN, GG = 132.0, 5.0, 0.5             # eine s-Wellen-Resonanz, J = 3
BG = 0.25                                # Untergrund in Datei 3 (b)


def material(lrf: int | None, za=27059, background=BG) -> str:
    lines = cont(1, 451, za, AWR, 0, 0, 0, 0) + cont(1, 451, 0.0, 0.0, 0, 0, 0, 6)
    if lrf is not None:
        lines += cont(2, 151, za, AWR, 0, 0, 1, 0) + cont(2, 151, za, 1.0, 0, 0, 1, 0)
        lines += cont(2, 151, 1e-5, 1000.0, 1, lrf, 0, 1)
        if lrf == 2:
            lines += cont(2, 151, SPI, 0.6, 0, 0, 1, 0)
            lines += lst(2, 151, (AWR, 0.0, 0, 0, 0, 1), [ER, 3.0, GN + GG, GN, GG, 0.0])
        elif lrf == 3:
            lines += cont(2, 151, SPI, 0.6, 0, 0, 1, 1)
            lines += lst(2, 151, (AWR, 0.0, 0, 0, 0, 1), [ER, 3.0, GN, GG, 0.0, 0.0])
        elif lrf == 7:
            lines += cont(2, 151, 0.0, 0.0, 0, 3, 1, 0)
            pairs = [0.0, AWR, 0.0, 27.0, 0.0, SPI, 0.0, 0, 0, 102, 0.0, 0.0,
                     1.0, AWR, 0.0, 27.0, 0.5, SPI, 0.0, 1, 0, 2, 0.0, 0.0]
            lines += lst(2, 151, (0.0, 0.0, 2, 0, 0, 4), pairs)
            lines += lst(2, 151, (3.0, 1.0, 0, 0, 0, 2), [1, 0, 0.0, 0.0, 0.6, 0.6, 2, 0, 3.0, 0.0, 0.6, 0.6])
            lines += lst(2, 151, (0.0, 0.0, 0, 1, 0, 1), [ER, GG, GN, 0.0, 0.0, 0.0])
    lines += cont(3, 102, za, AWR, 0, 0, 0, 0) + tab1(3, 102, (0.0, 0.0, 0, 0, 0, 0), [1e-5, 1.0, 2e7],
                                                       [background, background, background])
    return "\n".join(lines) + "\n"


def slbw_capture(e=E) -> float:
    k = endf.K_CONST * AWR / (AWR + 1) * math.sqrt(e)
    gn_e = GN * math.sqrt(e / ER)
    g = 7 / 16
    return math.pi / k ** 2 * g * gn_e * GG / ((e - ER) ** 2 + (gn_e + GG) ** 2 / 4)


def test_fnum():
    assert endf.fnum(" 1.234567+5") == pytest.approx(1.234567e5)
    assert endf.fnum("-2.5-3") == pytest.approx(-2.5e-3)
    assert endf.fnum("  1.0e+02") == 100.0 and endf.fnum("          ") == 0.0


def test_background_only():
    m = endf.capture_at(material(None))
    assert m.sigma_b == pytest.approx(BG) and m.za == 27059 and m.liso == 0


@pytest.mark.parametrize("lrf, note", [(2, "MLBW"), (3, "Reich-Moore"), (7, "R-Matrix Limited")])
def test_single_resonance_all_formalisms(lrf, note):
    """Eine isolierte Resonanz: alle drei Formalismen geben den Breit-Wigner-Einfang."""
    m = endf.capture_at(material(lrf))
    assert m.note == note
    assert m.sigma_b == pytest.approx(BG + slbw_capture(), rel=1e-6)


def test_penetrability_limits():
    for l in range(7):
        assert endf.penetrability(l, 1e3) == pytest.approx(1e3, rel=0.05)   # ρ → ∞: P → ρ
    assert endf.penetrability(5, 0.1) < endf.penetrability(4, 0.1) < endf.penetrability(0, 0.1)


def _archive(path, members):
    with tarfile.open(path, "w:gz") as tf:
        for name, text in members.items():
            data = text.encode("ascii")
            info = tarfile.TarInfo(f"neutrons/{name}")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


def test_artificial_resonances_are_estimates():
    line = "Three evenly spaced artificial resonances were added by the".ljust(66)
    text = material(2) + line + "2028 1451    9\n" + " EMPEND code with average widths".ljust(66) + "2028 1451   10\n"
    assert endf.capture_at(text).estimated and not endf.capture_at(material(2)).estimated


def test_run_imports_values(dbdir, tmp_path):
    src = tmp_path / "endf"
    src.mkdir()
    _archive(src / endf.ARCHIVE, {"n-027_Co_060.endf": material(2, za=27060),
                                  "n-001_H_001.endf": material(None, za=1001, background=0.3326),
                                  "n-027_Co_000.endf": material(None, za=27000),          # Element: übersprungen
                                  "n-099_Es_255.endf": material(None, za=99255)})         # nicht in der DB
    res = endf.run(dbdir, src)
    assert "2 thermische" in res["summary"] and "1 Materialien ohne Nuklid" in res["summary"]
    db = NucDB(dbdir, overlay=False)
    assert db.nuclide("H-1").value("sigma_capture_b") == pytest.approx(0.3326)
    v = db.nuclide("Co-60").preferred("sigma_capture_b")
    assert v.source == endf.SOURCE and v.value == pytest.approx(BG + slbw_capture(), rel=1e-4)
    assert db.sources()[endf.SOURCE].redistributable
