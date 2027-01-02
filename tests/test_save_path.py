"""Speichern: nichts ungefragt überschreiben; unerwartete Programmfehler zeigen."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from nucdb.gui import save_path  # noqa: E402
from nucdb.gui.error_report import ErrorReporter  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("name, chosen, known, expected", [
    ("Probe 18.12.26", "SVG (*.svg)", (".svg", ".png"), "Probe 18.12.26.svg"),
    ("bild.PNG", "SVG (*.svg)", (".svg", ".png"), "bild.PNG"),
    ("bild", "PNG (*.png)", (".svg", ".png"), "bild.png"),
    ("bild", "", (".svg", ".png"), "bild.svg")])
def test_complete(name, chosen, known, expected):
    assert str(save_path.complete(name, chosen, known)) == expected


def test_asks_before_replacing(qapp, tmp_path, monkeypatch):
    (tmp_path / "bild.png").write_text("alt")
    names = iter([(str(tmp_path / "bild"), "PNG (*.png)"), (str(tmp_path / "neu"), "PNG (*.png)")])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: next(names))
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: asked.append(args[2]) or QMessageBox.StandardButton.No)
    assert save_path.ask_save_path(None, "Speichern", "", "PNG (*.png)", (".png",)) == tmp_path / "neu.png"
    assert len(asked) == 1 and "bild.png" in asked[0]


def test_cancel(qapp, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: ("", ""))
    assert save_path.ask_save_path(None, "Speichern", "", "PNG (*.png)", (".png",)) is None


def test_unexpected_error_is_shown(qapp, capsys):
    reporter = ErrorReporter(lambda: ("Fehler", "Es ging schief."))
    try:
        raise RuntimeError("Absicht")
    except RuntimeError as error:
        reporter.handle(type(error), error, error.__traceback__)
    assert reporter.box is None  # erst über die Ereignisschleife
    QApplication.processEvents()
    assert reporter.box is not None and "Absicht" in reporter.box.detailedText()
    assert "RuntimeError: Absicht" in capsys.readouterr().err
    reporter.box.close()
    QApplication.processEvents()
    assert reporter.box is None


def test_no_plain_save_dialog_left():
    """Jeder Speichern-Dialog läuft über ask_save_path."""
    from pathlib import Path
    for source in Path(save_path.__file__).parent.glob("*.py"):
        if source.name not in ("save_path.py", "i18n.py"):
            assert "getSaveFileName" not in source.read_text("utf-8"), source.name
