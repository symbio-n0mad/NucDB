"""Kommandozeile: Sprache (--lang, NUCDB_LANG, Systemsprache), --force, ohne Qt (TOOL-SPEC 8)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from nucdb import cli
from nucdb.gui import i18n


@pytest.fixture(autouse=True)
def _reset_language():
    yield
    i18n.activate("de")


def run(capsys, *argv):
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_lang_option(dbdir, capsys):
    rc, out, _ = run(capsys, "--lang", "en", "--db", str(dbdir), "show", "Co-60")
    assert rc == 0 and "Half-life:" in out and "Halbwertszeit" not in out
    rc, out, _ = run(capsys, "--lang", "de", "--db", str(dbdir), "show", "Co-60")
    assert rc == 0 and "Halbwertszeit:" in out


def test_language_order(monkeypatch):
    monkeypatch.delenv("NUCDB_LANG", raising=False)
    for k in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert i18n.cli_language() == "de"
    monkeypatch.setenv("LANG", "en_GB.UTF-8")
    assert i18n.cli_language() == "en"
    monkeypatch.setenv("NUCDB_LANG", "de")
    assert i18n.cli_language() == "de"
    assert i18n.cli_language("en") == "en"                  # --lang vor allem anderen


def test_errors_translated(dbdir, capsys):
    rc, _, err = run(capsys, "--lang", "en", "--db", str(dbdir), "show", "Xx-1")
    assert rc == 2 and err.startswith("Error: ") and "Fehler" not in err


@pytest.mark.parametrize("lang", ["de", "en"])
def test_help_of_every_command(lang, capsys):
    """Jede Hilfe lässt sich anzeigen (argparse formatiert %-Platzhalter, ein nacktes % stürzt ab)."""
    parser = cli.build_parser()
    names = parser._subparsers._group_actions[0].choices
    for name in [None, *names]:
        with pytest.raises(SystemExit) as e:
            cli.main(["--lang", lang] + ([name] if name else []) + ["--help"])
        assert e.value.code == 0
    out = capsys.readouterr().out
    assert ("Show a nuclide" in out) == (lang == "en")


def test_output_not_overwritten(dbdir, tmp_path, capsys):
    target = tmp_path / "ba.csv"
    base = ["--db", str(dbdir), "plot", "--x", "a", "--y", "z", "-o", str(target)]
    assert run(capsys, *base)[0] == 0
    rc, _, err = run(capsys, *base)
    assert rc == 2 and "--force" in err
    assert run(capsys, *base, "--force")[0] == 0


def test_cli_does_not_import_qt(dbdir):
    code = ("import sys; from nucdb import cli; rc = cli.main(['--lang', 'en', '--db', sys.argv[1], 'info']); "
            "sys.exit(rc or ('PySide6' in sys.modules) * 3)")
    r = subprocess.run([sys.executable, "-c", code, str(dbdir)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Nuclides:" in r.stdout


def test_exe_entry_dispatches_to_cli(dbdir, capsys):
    """Programmpaket: mit Argumenten Kommandozeile (TOOL-SPEC 12.4)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("exe_entry", Path(__file__).parents[1] / "tools" / "exe_entry.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.run(["--lang", "en", "--db", str(dbdir), "info"]) == 0
    assert "Nuclides:" in capsys.readouterr().out


def test_global_options_after_subcommand(dbdir, capsys):
    rc, out, _ = run(capsys, "show", "Co-60", "--lang", "en", "--db", str(dbdir))
    assert rc == 0 and "Half-life:" in out


def test_convert_error_translated_and_table_lines(dbdir, capsys):
    rc, _out, err = run(capsys, "--lang", "en", "convert", "1 Ci", "Bq")
    assert rc == 2 and err.startswith("Error:") and "Unknown unit" in err
    rc, out, _ = run(capsys, "--lang", "en", "--db", str(dbdir), "plot", "--list")
    assert "Binding energy per nucleon" in out and "Bindungsenergie" not in out


def test_editor_language_applies_to_cli(monkeypatch, _user_config):
    from nucdb.locate import user_config_dir
    monkeypatch.delenv("NUCDB_LANG", raising=False)
    user_config_dir().mkdir(parents=True, exist_ok=True)
    (user_config_dir() / i18n.LANG_FILE).write_text("en\n", encoding="utf-8")
    assert i18n.cli_language() == "en"
    assert i18n.cli_language("de") == "de"


def test_series_texts_follow_language():
    from nucdb import series
    i18n.activate("en")
    assert series.format_fraction(0.3594) == "35.94 %" and series.format_fraction(1.9e-8) == "1.9·10⁻⁸"
    i18n.activate("de")
    assert series.format_fraction(9.96e-5) == "1·10⁻⁴" and series.format_fraction(0.3594) == "35,94 %"


def test_cli_input_checks(dbdir, capsys):
    assert run(capsys, "--db", str(dbdir), "find", "-5")[0] == 2
    assert run(capsys, "--db", str(dbdir), "find", "609.3", "--tol", "-1")[0] == 2
    rc, out, err = run(capsys, "--db", str(dbdir), "show", "Co-60", "--unit", "xyz")
    assert rc == 2 and out == "" and "Fehler" in err
    with pytest.raises(SystemExit):
        cli.main(["plot", "ba", "--width", "0", "-o", "x.png"])
    capsys.readouterr()
