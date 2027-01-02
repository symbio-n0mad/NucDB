"""Zahlenfelder, in denen Komma und Punkt dasselbe bedeuten.

Die Qt-Felder kennen nur das Dezimalzeichen der Systemsprache. Das andere Zeichen halten sie für
einen Tausenderpunkt und lassen es still weg: Auf einem deutschen System wurde aus „5.2“ 52, auf
einem englischen aus „5,2“. Hier gilt:

- Ein einzelnes Komma oder ein einzelner Punkt ist das Dezimalzeichen. Das Feld zeigt sofort die
  Schreibweise der Systemsprache, man sieht also, wie die Zahl verstanden wurde.
- Stehen beide Zeichen in der Zahl („1.234,5“), trennt das vordere die Tausender.
- In Feldern ohne Nachkommastellen sind nur vollständige Tausendergruppen erlaubt („2.700“).
  Alles andere („5,2“) gilt nicht, und beim Verlassen kommt der alte Wert zurück.
"""

from __future__ import annotations

import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox

_GROUPS = re.compile(r"[+-]?\d{1,3}(?:([.,])\d{3})(?:\1\d{3})*")
_MIXED = re.compile(r"([+-]?\d{1,3}(?:([.,])\d{3})(?:\2\d{3})*)(?!\2)[.,](\d*)")
_UNFINISHED = re.compile(r"[+-]?\d*(?:[.,]\d*)+")


def normalize(text: str, decimals: int, point: str) -> str | None:
    """Zahl mit dem Dezimalzeichen point und ohne Tausendertrennung; None: nicht lesbar."""
    text = text.strip()
    marks = [c for c in text if c in ".,"]
    if not marks:
        return text
    if decimals == 0:
        return re.sub("[.,]", "", text) if _GROUPS.fullmatch(text) else None
    if len(marks) == 1:
        return text.replace(marks[0], point)
    m = _MIXED.fullmatch(text)
    return re.sub("[.,]", "", m[1]) + point + m[3] if m else None


class _BothMarks:
    """Gemeinsamer Teil für Kommazahlen und ganze Zahlen."""

    def _digits(self) -> int:
        raise NotImplementedError

    def _parts(self, text: str) -> tuple[str, str, str]:
        """Vorsatz, Zahl und Einheit; die Einheit darf selbst Punkte enthalten."""
        pre, post = self.prefix(), self.suffix()
        pre = pre if pre and text.startswith(pre) else ""
        post = post if post and text.endswith(post) else ""
        return pre, text[len(pre):len(text) - len(post)], post

    def _number(self, text: str) -> str | None:
        """Vollständiger Feldtext mit normierter Zahl; None: nicht lesbar."""
        if text == self.specialValueText():
            return text
        pre, body, post = self._parts(text)
        if not re.search("[.,]", body):
            return text
        number = normalize(body, self._digits(), self.locale().decimalPoint())
        return None if number is None else pre + number + post

    def validate(self, text: str, pos: int):
        fixed = self._number(text)
        if fixed is None:
            body = self._parts(text)[1].strip()
            open_ = self._digits() == 0 and _UNFINISHED.fullmatch(body)
            return (QValidator.Intermediate if open_ else QValidator.Invalid), text, pos
        return super().validate(fixed, max(0, pos - (len(text) - len(fixed))))

    def fixup(self, text: str) -> str:
        # Qt striche hier die vermeintlichen Tausenderpunkte; lieber beim alten Wert bleiben
        if self._number(text) is None:
            return text
        return super().fixup(text)

    def valueFromText(self, text: str):
        fixed = self._number(text)
        return self.value() if fixed is None else super().valueFromText(fixed)


class DecimalSpinBox(_BothMarks, QDoubleSpinBox):
    def _digits(self) -> int:
        return self.decimals()


class IntegerSpinBox(_BothMarks, QSpinBox):
    def _digits(self) -> int:
        return 0
