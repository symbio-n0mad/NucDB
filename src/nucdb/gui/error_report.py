"""Unerwartete Programmfehler sichtbar machen.

Ohne diese Meldung landet ein Fehler nur im Terminal: Wer das Programm über das Startmenü öffnet,
merkt nicht, dass eine Aktion nicht ausgeführt wurde.
"""

from __future__ import annotations

import sys
import threading
import time
import traceback
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QMessageBox

#: Derselbe Fehler meldet sich frühestens so lange nach dem Schließen der Meldung wieder (s),
#: sonst käme man bei einem Fehler im Zeichnen nicht mehr aus den Meldungen heraus.
REPEAT_AFTER = 5.0


class ErrorReporter(QObject):
    """Zeigt Fehler im Hauptthread an, auch wenn sie in einem Rechen-Thread auftreten."""

    raised = Signal(str)

    def __init__(self, texts: Callable[[], tuple[str, str]], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.texts = texts
        self.box: QMessageBox | None = None
        self._last, self._closed = "", 0.0
        # Immer über die Ereignisschleife: Mitten im Zeichnen darf kein Fenster aufgehen.
        self.raised.connect(self._show, Qt.ConnectionType.QueuedConnection)

    def install(self) -> None:
        sys.excepthook = self.handle
        threading.excepthook = lambda args: self.handle(
            args.exc_type, args.exc_value, args.exc_traceback)

    def handle(self, kind, value, trace) -> None:
        if not issubclass(kind, Exception):  # Strg+C und reguläres Beenden
            sys.__excepthook__(kind, value, trace)
            return
        details = "".join(traceback.format_exception(kind, value, trace))
        if sys.stderr is not None:  # ohne Konsole (Windows) gibt es keine Fehlerausgabe
            print(details, file=sys.stderr, end="")
        try:
            self.raised.emit(details)
        except RuntimeError:
            pass  # Das Programm wird gerade beendet.

    def _show(self, details: str) -> None:
        if self.box is not None:
            if details not in self.box.detailedText():
                self.box.setDetailedText(self.box.detailedText() + "\n" + details)
            return
        if details == self._last and time.monotonic() - self._closed < REPEAT_AFTER:
            return
        title, text = self.texts()
        self._last = details
        box = QMessageBox(QMessageBox.Icon.Critical, title, text,
                          QMessageBox.StandardButton.Close,
                          QApplication.activeModalWidget() or QApplication.activeWindow())
        box.setDetailedText(details)
        box.finished.connect(self._done)
        self.box = box
        box.open()

    def _done(self, _result: int) -> None:
        box, self.box = self.box, None
        self._closed = time.monotonic()
        if box is not None:
            box.deleteLater()
