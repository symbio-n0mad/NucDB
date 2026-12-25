"""Datei → Quellen selbst laden …: nicht weitergebbare Quellen (DDEP, EGAF, PGAA) laden, vergleichen, entfernen.

Geladen wird nur, wenn der Nutzer es hier ausdrücklich startet und die Bedingungen angenommen hat
(nucdb.local_sources). Die Arbeit läuft im Hintergrund; das Fenster zeigt das Protokoll.
"""

from __future__ import annotations

import threading
from html import escape
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .. import local_sources as ls
from . import i18n, theme


class LocalSourcesDialog(QDialog):
    """Je Quelle: Stand, Bedingungen, Knöpfe. ``changed`` sagt dem Hauptfenster, ob es neu laden muss."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Quellen selbst laden")
        self.resize(780, 760)
        self.changed = False
        self._job: threading.Thread | None = None
        self._result: list[Any] = []
        self._lines: list[str] = []
        lay = QVBoxLayout(self)
        intro = QLabel("Diese Quellen darf NucDB nicht mitliefern. Sie lassen sich hier für den eigenen Gebrauch laden; "
                       "daraus entsteht eine <b>lokale Datenbank</b>, die alle Programme mit NucDB nutzen. NucDB "
                       "verbindet sich nur, wenn Sie es hier starten, und prüft nicht von selbst auf neue Stände.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.status: dict[str, QLabel] = {}
        self.buttons: list[QPushButton] = []
        inner = QWidget()
        boxes = QVBoxLayout(inner)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 3)
        for key, s in ls.SOURCES.items():
            box = QGroupBox(key)
            bl = QVBoxLayout(box)
            title = QLabel(f"<b>{escape(i18n.tr(s.title))}</b>")
            title.setWordWrap(True)
            bl.addWidget(title)
            self.status[key] = QLabel()
            bl.addWidget(self.status[key])
            text = QLabel(f"<i>{escape(i18n.tr('Bedingungen'))}:</i> {escape(i18n.tr(s.terms))}"
                          + (f"<br>{escape(i18n.tr(s.hint))}" if s.hint else ""))
            text.setWordWrap(True)
            bl.addWidget(text)
            row = QHBoxLayout()
            load = QPushButton("Ordner wählen und laden …" if s.how == "files" else "Laden")
            load.clicked.connect(lambda _c=False, k=key: self.load(k))
            row.addWidget(load)
            self.buttons.append(load)
            if key == "DDEP":
                check = QPushButton("Mit dem LNHB vergleichen")
                check.setToolTip("Fragt die Nuklidtabelle und die Meldungen des LNHB ab (nur jetzt, auf Ihren Klick)")
                check.clicked.connect(self.check_ddep)
                row.addWidget(check)
                self.buttons.append(check)
                self.check_button = check
            remove = QPushButton("Entfernen")
            remove.clicked.connect(lambda _c=False, k=key: self.remove(k))
            row.addWidget(remove)
            self.buttons.append(remove)
            row.addStretch(1)
            bl.addLayout(row)
            boxes.addWidget(box)
        boxes.addStretch(1)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setMinimumHeight(80)
        self.log.setMaximumHeight(140)
        lay.addWidget(self.log)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.rebuild_button = bb.addButton("Neu bauen", QDialogButtonBox.ButtonRole.ActionRole)
        self.rebuild_button.setToolTip("Lokale Datenbank aus der Grunddatenbank und den geladenen Quellen neu bauen "
                                       "(ohne Netz), z. B. nach einem Update von NucDB")
        self.rebuild_button.clicked.connect(lambda: self._start(lambda: ls.build(log=self._say), self._built))
        self.buttons.append(self.rebuild_button)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._poll)
        self.refresh()

    # ------------------------------------------------------------------------------------
    def refresh(self) -> None:
        for key, label in self.status.items():
            st = ls.status(key)
            if not st["loaded"]:
                label.setText(i18n.tr("Nicht geladen."))
                continue
            text = i18n.tr(f"Geladen am {(st['retrieved_at'] or '—')[:10]}")
            if st["source_date"]:
                text += ", " + i18n.tr(f"Stand bei der Herausgeberin {st['source_date']}")
            if st["problem"]:
                text += f" – <span style='color:{theme.color('error')}'>{escape(i18n.tr(st['problem']))}</span>"
            label.setText(text)
        busy = self._job is not None
        for b in self.buttons:
            b.setEnabled(not busy)
        self.check_button.setEnabled(not busy and ls.is_loaded("DDEP"))
        self.rebuild_button.setEnabled(not busy and bool(ls.loaded()))

    def _say(self, line: str) -> None:
        self._lines.append(i18n.tr(str(line)))

    def _start(self, work: Callable[[], Any], done: Callable[[Any], None]) -> None:
        """Arbeit im Hintergrund; danach ``done(Ergebnis)`` im Hauptthread (eine Ausnahme wird angezeigt)."""
        def run() -> None:
            try:
                self._result.append(work())
            except Exception as e:  # noqa: BLE001 - jeder Fehler wird angezeigt
                self._result.append(e)
        self._done = done
        self._job = threading.Thread(target=run, name="nucdb-local-sources", daemon=True)
        self.refresh()
        self._job.start()
        self._timer.start()

    def wait(self) -> None:
        """Für Tests: bis die Hintergrundarbeit fertig ist."""
        if self._job is not None:
            self._job.join()
        self._poll()

    def _poll(self) -> None:
        while self._lines:
            self.log.appendPlainText(self._lines.pop(0))
        if self._job is None or self._job.is_alive():
            return
        self._timer.stop()
        self._job = None
        result = self._result.pop() if self._result else None
        self.refresh()
        if isinstance(result, Exception):
            self.log.appendPlainText(i18n.tr(f"Fehler: {result}"))
            QMessageBox.warning(self, "NucDB", i18n.tr(f"Das hat nicht geklappt:\n{result}"))
            return
        self._done(result)

    def _accepted(self, s: ls.LoadableSource) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, i18n.tr(f"{s.key} laden"),
                          f"{i18n.tr(s.title)}\n\n{i18n.tr('Bedingungen')}:\n{i18n.tr(s.terms)}", parent=self)
        yes = box.addButton("Bedingungen annehmen und laden", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is yes

    def load(self, key: str) -> None:
        s = ls.SOURCES[key]
        path = None
        if s.how == "files":
            path = QFileDialog.getExistingDirectory(self, "Ordner mit den selbst geladenen PGAA-Dateien")
            if not path:
                return
        if not self._accepted(s):
            return
        self._start(lambda: ls.load(key, path, accept=True, log=self._say), self._built)

    def remove(self, key: str) -> None:
        if not ls.is_loaded(key):
            return
        if QMessageBox.question(self, "NucDB", i18n.tr(f"{key} mit allen geladenen Dateien löschen? Die lokale "
                                                       "Datenbank wird ohne diese Quelle neu gebaut.")) \
                != QMessageBox.StandardButton.Yes:
            return
        self._start(lambda: ls.remove(key, log=self._say), self._built)

    def check_ddep(self) -> None:
        self._say("Frage den Stand beim LNHB ab …")
        self._start(lambda: ls.check("ddep"), self._checked)

    def _built(self, _result: Any) -> None:
        self.changed = True

    def _checked(self, res: dict) -> None:
        lines = [i18n.tr(f"DDEP-Stand lokal: {res['local_date'] or '—'}, beim LNHB: {res['remote_date'] or '—'}")]
        for k, label in (("changed", "geändert"), ("new", "neu"), ("removed", "nicht mehr in der Tabelle")):
            if res[k]:
                lines.append(f"{i18n.tr(label)}: {', '.join(res[k])}")
        lines += [i18n.tr(f"Meldung {day}: {title}") for day, title in res["news"]]
        lines.append(i18n.tr("Aktuell.") if res["up_to_date"] else i18n.tr("Nicht aktuell: mit „Laden“ neu laden."))
        for line in lines:
            self.log.appendPlainText(line)

    def reject(self) -> None:
        if self._job is not None:
            QMessageBox.information(self, "NucDB", "Bitte warten, bis das Laden fertig ist.")
            return
        super().reject()
