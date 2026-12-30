"""Nicht weitergebbare Quellen selbst laden (nucdb.local_sources, `nucdb local`). Nur erfundene Werte."""

import io
import json
import shutil
import warnings
import zipfile

import pytest

from nucdb import NucDB, cli, local_sources as ls, locate
from nucdb.importers import ddep
from nucdb.maintenance import update_manifest
from test_import_decay import LARA, TABLE


def _archive(lara=LARA) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in lara.items():
            z.writestr(f"{name}.lara.txt", text)
    return buf.getvalue()


@pytest.fixture()
def home(tmp_path, monkeypatch, dbdir):
    """Benutzer-Datenordner im Testordner; die Test-Datenbank liegt dort als NucOffice-Datenbank (Grundlage)."""
    root = tmp_path / "userdata"
    monkeypatch.setattr(locate, "_user_data_root", lambda: root)
    base = locate.nucoffice_candidates()[0]
    shutil.copytree(dbdir, base)
    return base


@pytest.fixture()
def lnhb(monkeypatch):
    """Antworten des LNHB (erfunden); jeder Abruf wird mitgeschrieben."""
    files = {ddep.URL: _archive(), ddep.ddep_beta.URL: _archive({}), ddep.TABLE_URL: json.dumps({"nucleides": TABLE}).encode(),
             ddep.RSS_URL: b"<rss><channel></channel></rss>"}
    calls = []

    def get(url):
        calls.append(url)
        return files[url]
    monkeypatch.setattr(ddep, "_get", get)
    return files, calls


def test_terms_must_be_accepted(home, lnhb):
    with pytest.raises(ls.TermsNotAccepted):
        ls.load("ddep")
    assert lnhb[1] == [] and not ls.source_dir("DDEP").exists() and not locate.user_local_database().exists()


def test_load_ddep_builds_local_database_used_by_default(home, lnhb):
    target = ls.load("DDEP", accept=True, log=lambda _s: None)
    assert target == locate.user_local_database()
    assert sorted(lnhb[1]) == sorted([ddep.URL, ddep.ddep_beta.URL, ddep.TABLE_URL])
    db = NucDB(overlay=False)
    assert db.location == target
    n = db.nuclide("Co-60")
    assert n.decay_source == "DDEP" and "Vol. 8" in n.fields["ddep_citation"]
    assert db.source("DDEP").fields["source_date"] == "2026-01-02"
    assert db.local_info["sources"] == ["DDEP"] and db.local_info["stale"] is False
    assert db.local_info["base"] == str(home)
    st = ls.status("DDEP")
    assert st["loaded"] and st["source_date"] == "2026-01-02" and st["accepted_at"]
    # die Grundlage bleibt unberührt
    base = NucDB(home, overlay=False, sources="all")
    assert "DDEP" not in base.sources() and base.local_info is None


def test_reload_replaces_old_state_without_history(home, lnhb):
    ls.load("ddep", accept=True, log=lambda _s: None)
    lnhb[0][ddep.URL] = _archive({k: v for k, v in LARA.items() if k != "Na-22"})
    ls.load("ddep", accept=True, log=lambda _s: None)
    assert sorted(p.name for p in ls.source_dir("DDEP").iterdir()) == sorted([ddep.ARCHIVE, ddep.ddep_beta.ARCHIVE, ddep.TABLE, ls.STATE])
    db = NucDB(overlay=False)
    assert db.nuclide("Co-60").decay_source == "DDEP" and db.nuclide("Na-22").decay_source != "DDEP"


def test_remove_deletes_files_and_falls_back_to_base(home, lnhb):
    ls.load("ddep", accept=True, log=lambda _s: None)
    assert ls.remove("ddep", log=lambda _s: None) is None
    assert not ls.source_dir("DDEP").exists() and not locate.user_local_database().exists()
    assert NucDB(overlay=False).location == home


def test_stale_when_base_changes_and_rebuild(home, lnhb):
    ls.load("ddep", accept=True, log=lambda _s: None)
    update_manifest(home, data_version="2027.1.0")
    with pytest.warns(RuntimeWarning, match="nucdb local rebuild"):
        db = NucDB(overlay=False)
    assert db.local_info["stale"] and db.local_info["current_base_data_version"] == "2027.1.0"
    ls.build(log=lambda _s: None)                            # ohne Netz
    assert len(lnhb[1]) == 3
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        db = NucDB(overlay=False)
    assert not db.local_info["stale"] and db.data_version == "2027.1.0"
    assert db.nuclide("Co-60").decay_source == "DDEP"


def test_incompatible_local_database_is_skipped(home, lnhb):
    ls.load("ddep", accept=True, log=lambda _s: None)
    m = locate.user_local_database() / "manifest.json"
    m.write_text(json.dumps({**json.loads(m.read_text(encoding="utf-8")), "schema_version": "99.0.0"}), encoding="utf-8")
    assert locate.find_database() == home


def test_check_only_on_request(home, lnhb):
    ls.load("ddep", accept=True, log=lambda _s: None)
    n = len(lnhb[1])
    NucDB(overlay=False).nuclide("Co-60")
    assert len(lnhb[1]) == n                                 # Lesen verbindet sich nie
    res = ls.check("ddep")
    assert res["up_to_date"] and ddep.TABLE_URL in lnhb[1][n:]


def test_pgaa_needs_all_files(home, tmp_path):
    (tmp_path / "pgaa").mkdir()
    with pytest.raises(FileNotFoundError, match="Liste-promptgammas.xls"):
        ls.load("pgaa", tmp_path / "pgaa", accept=True)
    assert not ls.is_loaded("PGAA-XLS")


def test_egaf_without_pyegaf(home, monkeypatch):
    from nucdb.importers import egaf
    monkeypatch.setattr(egaf, "data_dir", lambda src_dir=None: None)
    with pytest.raises(FileNotFoundError, match="pip install pyEGAF"):
        ls.load("egaf", accept=True)


def test_cli_local(home, lnhb, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["local", "load", "ddep"]) == 1          # ohne --yes keine Annahme der Bedingungen
    assert "nicht in Software, die verkauft wird" in capsys.readouterr().out
    assert not ls.is_loaded("DDEP")
    assert cli.main(["local", "load", "ddep", "--yes"]) == 0
    assert cli.main(["local"]) == 0
    out = capsys.readouterr().out
    assert "DDEP       geladen" in out and "Stand bei der Herausgeberin 2026-01-02" in out
    assert cli.main(["local", "check", "ddep"]) == 0 and "Aktuell." in capsys.readouterr().out
    assert cli.main(["info"]) == 0 and "Selbst geladen:" in capsys.readouterr().out
    assert cli.main(["local", "load", "nubase"]) == 2
    assert cli.main(["local", "remove", "ddep"]) == 0 and not locate.user_local_database().exists()


def test_editor_dialog(home, lnhb, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox
    from nucdb.gui.local_sources_dialog import LocalSourcesDialog
    QApplication.instance() or QApplication([])
    dlg = LocalSourcesDialog()
    assert dlg.status["DDEP"].text() == "Nicht geladen." and not dlg.check_button.isEnabled()
    assert not dlg.rebuild_button.isEnabled()
    monkeypatch.setattr(dlg, "_accepted", lambda s: True)
    dlg.load("DDEP")
    dlg.wait()
    assert dlg.changed and "Geladen am" in dlg.status["DDEP"].text() and "2026-01-02" in dlg.status["DDEP"].text()
    assert dlg.check_button.isEnabled() and dlg.rebuild_button.isEnabled()
    assert "Lokale Datenbank gebaut" in dlg.log.toPlainText()
    dlg.check_ddep()
    dlg.wait()
    assert "Aktuell." in dlg.log.toPlainText()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dlg.remove("DDEP")
    dlg.wait()
    assert dlg.status["DDEP"].text() == "Nicht geladen." and not locate.user_local_database().exists()
