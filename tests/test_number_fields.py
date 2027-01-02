"""Zahlenfelder: Komma und Punkt sind gleichwertig, kein Trennzeichen fällt still weg."""

import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QLocale, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from nucdb.gui import number_fields  # noqa: E402
from nucdb.gui.number_fields import DecimalSpinBox, IntegerSpinBox, normalize  # noqa: E402

LOCALES = {"de": QLocale(QLocale.German, QLocale.Germany),
           "en": QLocale(QLocale.English, QLocale.UnitedStates),
           "ch": QLocale(QLocale.German, QLocale.Switzerland), "c": QLocale.c()}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=LOCALES)
def locale(request, qapp):
    return LOCALES[request.param]


@pytest.fixture(autouse=True)
def _clear_clipboard(qapp):
    yield
    QApplication.clipboard().clear()  # sonst Absturz beim Beenden


def field(cls, locale, decimals=None, top=10000, suffix="", value=7):
    s = cls()
    s.setLocale(locale)
    s.setRange(-top, top)
    if decimals is not None:
        s.setDecimals(decimals)
    s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    s.setValue(value)
    return s


def typed(s, text, paste=False):
    s.selectAll()
    if paste:
        QApplication.clipboard().setText(text)
        s.lineEdit().paste()
    else:
        QTest.keyClicks(s, text)
    QTest.keyClick(s, Qt.Key_Return)
    return s.value()


@pytest.mark.parametrize("suffix", ["", " px", " Lin./mm"])
@pytest.mark.parametrize("text, value", [
    ("5.2", 5.2), ("5,2", 5.2), ("-5.25", -5.25), ("-5,25", -5.25), (".5", 0.5), (",5", 0.5),
    ("1.234", 1.234), ("1,234", 1.234), ("546.07", 546.07), ("1234,5", 1234.5), ("12", 12.0)])
def test_both_marks(locale, text, value, suffix):
    for paste in (False, True):
        s = field(DecimalSpinBox, locale, 3, suffix=suffix)
        assert typed(s, text, paste) == pytest.approx(value)
        # angezeigt wird die Schreibweise der Systemsprache
        assert s.cleanText() == locale.toString(value, "f", 3).replace(locale.groupSeparator(), "")


@pytest.mark.parametrize("text", ["1.234,5", "1,234.5"])
def test_pasted_thousands(locale, text):
    assert typed(field(DecimalSpinBox, locale, 1), text, paste=True) == pytest.approx(1234.5)


def test_unreadable_keeps_old_value(locale):
    for text in ("5.2.1", "1.23,4", "5,2,1"):
        assert typed(field(DecimalSpinBox, locale, 2), text, paste=True) == 7


def test_whole_numbers(locale):
    fields = (lambda **k: field(DecimalSpinBox, locale, 0, **k),
              lambda **k: field(IntegerSpinBox, locale, **k))
    for make in fields:
        for paste in (False, True):
            for text in ("2.700", "2,700", "2700"):
                assert typed(make(suffix=" K"), text, paste) == 2700
            for text in ("5.2", "5,2", "27.00"):
                assert typed(make(), text, paste) == 7, text  # nie 52, der alte Wert bleibt


def test_special_text_and_steps(locale):
    s = field(DecimalSpinBox, locale, 1)
    s.setMinimum(0)
    s.setSpecialValueText("nicht gemessen, ca.")
    s.setValue(0)
    s.interpretText()
    assert s.value() == 0
    s.setValue(5.2)
    s.stepUp()
    assert s.value() == pytest.approx(6.2)


def test_normalize():
    assert normalize("5.2", 2, ",") == "5,2"
    assert normalize("1.234.567,8", 2, ",") == "1234567,8"
    assert normalize("1.234.5", 2, ",") is None
    assert normalize("5.2", 0, ",") is None


def test_no_plain_qt_fields_left():
    """Jedes Zahlenfeld der Oberfläche behandelt beide Zeichen."""
    folder = Path(number_fields.__file__).parent
    for source in folder.glob("*.py"):
        if source.name not in ("number_fields.py", "i18n.py"):
            assert not re.search(r"\bQ(Double)?SpinBox\b", source.read_text("utf-8")), source.name
