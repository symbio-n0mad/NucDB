"""Hauptfenster des Editors: Nuklide browsen, suchen, bearbeiten; Peak-Suche; Overlay übernehmen."""

from __future__ import annotations

import html
import sys

from typing import Any, Callable

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QSplitter, QTabWidget, QToolBar, QVBoxLayout, QWidget)

from .. import names, selection, units
from ..curation import Curation, OverlayEntry, overlay_entries, remove_overlay_entry
from ..db import NucDB
from ..models import DecayMode, Emission, Nuclide, Value
from ..overlay import OverlayLockedError
from . import dialogs, help, theme
from . import i18n
from .actions import EditorActions
from .nuclide_panel import edit_text, element_of, format_value, mass_text
from .sources_tab import SourcesTab, warning_text
from .table import ROW_ROLE, Column, make_table, selected_row

HALF_LIFE_FILTERS = ["alle", "≥ 1 ms", "≥ 1 s", "≥ 1 min", "≥ 10 min", "≥ 1 h", "≥ 1 d", "≥ 30 d", "≥ 1 a",
                    "≥ 1000 a", "≥ 1e9 a"]
#: Knopf „Externe Nuklidkarte“: hebt sich farblich ab (in hellem und dunklem Erscheinungsbild lesbar)
CHART_BUTTON_STYLE = (
    "QToolButton#externalChartButton { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f4a340, "
    "stop:1 #d9731a); color: white; font-weight: bold; border: 1px solid #a8560f; border-radius: 4px; "
    "padding: 3px 10px; margin: 1px 4px; }"
    "QToolButton#externalChartButton:hover { background: #e9862a; }"
    "QToolButton#externalChartButton:pressed { background: #b9600f; }")
#: Statusleiste, solange Änderungen in die zentrale Datenbank gehen
CENTRAL_STYLE = "QLabel { background: #b3261e; color: white; font-weight: bold; padding: 1px 8px; border-radius: 3px; }"
#: Statusleiste, solange Quellen abgeschaltet sind
SOURCES_STYLE = "QLabel { background: #f4c542; color: #3a2c00; padding: 1px 8px; border-radius: 3px; }"
EMISSION_TABS = [("gamma", "Gamma/Röntgen"), ("alpha", "Alpha"), ("beta", "Beta"), ("electron", "Elektronen")]


def _g(x: float | None, digits: int = 6) -> str:
    return "" if x is None else f"{x:.{digits}g}"


def _pct(x: float | None) -> str:
    return "" if x is None else f"{x * 100:.4g}"


def _remark(e: Any) -> str:
    """Notiz einer Linie; Kennzeichen der Daten (Spezifikation 4.7) in Worten."""
    marks = [text for key, text in (("sum_line", "Summe der Einzellinien"), ("repeated", "doppelt geführt")) if e.get(key)]
    return "; ".join([*marks, *([e.get("note") or e.get("flag")] if e.get("note") or e.get("flag") else [])])


def _mean_energy(e: Any) -> str:
    text = _g(e.get("mean_energy_kev"))
    return f"≈ {text}" if text and e.get("mean_energy_kev_flag") == "~" else text


def _origin(obj: Any) -> str:
    return "eigen" if getattr(obj, "user", False) else "zentral"


class MainWindow(QMainWindow):
    """Editor. ``curation`` = Schreibzugriff auf die zentrale Datenbank (``None`` = nur Overlay)."""

    def __init__(self, db: NucDB, curation: Curation | None = None):
        super().__init__()
        self.db = db
        self.curation = curation
        self._central_nuclides: set[str] | None = None
        self.current: str | None = None
        self.setWindowTitle(f"NucDB-Editor – {db.location}")
        self.resize(1280, 800)
        #: Wohin neue Einträge gehen: ``overlay`` (eigene Ergänzungen) oder ``central`` (Kuration)
        self._target = "central" if db.user is None and curation is not None else "overlay"
        self.act = EditorActions(self)
        self.act.build_menus()
        self.chart_follow, self.all_sources = self.act.chart_follow, self.act.all_sources
        self.all_sources.toggled.connect(lambda _b: self.show_nuclide(self.current))
        self._build_toolbar()
        self._build_statusbar()
        self.tables: dict[str, Any] = {}                 # Art der Einträge → Tabelle (für Menü und Rechtsklick)
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.nuclide_tab = self._build_nuclide_tab()
        self.tabs.addTab(self.nuclide_tab, "Nuklide")
        self.tabs.addTab(self._build_peak_tab(), "Peak-Suche")
        self.tabs.addTab(self._build_series_tab(), "Zerfallsreihen")
        self.tabs.addTab(self._build_levels_tab(), "Niveauschema")
        self.tabs.addTab(self._build_plot_tab(), "Plots")
        self.overlay_tab = self._build_overlay_tab()              # nur sichtbar, wenn es Einträge gibt
        self.tabs.addTab(self.overlay_tab, "Eigene Einträge")
        self.sources_tab = SourcesTab()
        self.sources_tab.toggle_requested.connect(self.set_source_enabled)
        self.sources_tab.enable_all_requested.connect(self.enable_all_sources)
        self.tabs.addTab(self.sources_tab, "Quellen")
        self.tabs.addTab(self._build_log_tab(), "Änderungsprotokoll")
        self.tabs.currentChanged.connect(lambda _i: self._tab_changed())
        self.detail.currentChanged.connect(lambda _i: self.act.update())
        self.refresh_all()

    # ------------------------------------------------------------------------------------
    # Aufbau
    # ------------------------------------------------------------------------------------
    def _build_toolbar(self) -> None:
        """Nur was beim Nachsehen ständig gebraucht wird; alles andere steht in den Menüs (``actions.py``)."""
        tb = QToolBar("Werkzeuge")
        tb.setMovable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)     # sonst ließe sie sich wegklicken
        self.addToolBar(tb)
        tb.addAction(self.act.chart)
        btn = tb.widgetForAction(self.act.chart)
        btn.setObjectName("externalChartButton")
        btn.setStyleSheet(CHART_BUTTON_STYLE)
        self.lookup_button = self.act.lookup.button()
        tb.addWidget(self.lookup_button)

    def _build_statusbar(self) -> None:
        self.status_target = QLabel("Ziel: zentrale Datenbank")
        self.status_target.setStyleSheet(CENTRAL_STYLE)
        self.status_target.setToolTip("Änderungen landen im Kurationsordner. Umstellen: Bearbeiten → Ziel")
        self.status_sources = QLabel()
        self.status_sources.setStyleSheet(SOURCES_STYLE)
        self.status_sources.setToolTip("Gilt für alle Programme, die NucDB nutzen. Ändern: Ansicht → Quellen wählen")
        self.status_db = QLabel()
        self.statusBar().addPermanentWidget(self.status_target)
        self.statusBar().addPermanentWidget(self.status_sources)
        self.statusBar().addPermanentWidget(self.status_db)

    def _update_status(self) -> None:
        from .dbchoice import describe
        self.status_target.setVisible(self.central)
        off = self.db.disabled_sources
        self.status_sources.setVisible(bool(off))
        self.status_sources.setText(f"Abgeschaltet: {', '.join(off)}")
        stale = bool(self.db.local_info and self.db.local_info.get("stale"))
        self.status_db.setText(f"Datenbank: {describe(self.db.location)} · Datenstand {self.db.data_version}"
                               + (" · veraltet" if stale else ""))
        tip = i18n.tr(f"{self.db.location}\nSpezifikation {self.db.schema_version}"
                      f"\nEigene Einträge: {self.db.overlay_location or 'abgeschaltet'}")
        tip += "" if self.curation is None else i18n.tr(f"\nKuration: {self.curation.location}")
        tip += i18n.tr("\nDie Grunddatenbank hat sich geändert: Datei → Quellen selbst laden … → Neu bauen") if stale else ""
        self.status_db.setToolTip(tip)

    def set_target(self, target: str) -> None:
        """Ziel neuer Einträge: ``overlay`` oder (nur mit Kurationsordner) ``central``."""
        if target == "central" and self.curation is None:
            raise ValueError("Die zentrale Datenbank lässt sich nur mit Kurationsordner bearbeiten")
        self._target = target
        self._update_status()
        self.act.update()

    def show_guide(self) -> None:
        help.TextDialog("Kurzanleitung", help.quick_guide(), self).exec()

    def show_about(self) -> None:
        help.TextDialog("Über NucDB", help.about_html(self.db), self).exec()

    def open_docs(self, page: str = "index.html") -> None:
        """HTML-Doku im Browser öffnen (mitgeliefert, sonst die Markdown-Fassung auf GitHub)."""
        local = help.local_docs(page)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(local)) if local else QUrl(help.online_docs(page)))

    def _add_table(self, kind: str, view) -> None:
        """Tabelle für Menü und Rechtsklick anmelden."""
        self.tables[kind] = view
        view.selectionModel().selectionChanged.connect(lambda *_a: self.act.update())
        view.model().modelReset.connect(self.act.update)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.customContextMenuRequested.connect(lambda pos, k=kind: self._table_menu(k, pos))

    def _table_menu(self, kind: str, pos) -> None:
        view = self.tables[kind]
        idx = view.indexAt(pos)
        if idx.isValid():
            view.selectRow(idx.row())
        self.act.update()
        menu = self.act.table_menu(kind)
        menu.exec(view.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def active_selection(self) -> tuple[str | None, Any]:
        """Art und gewählte Zeile der sichtbaren Datentabelle, ``(None, None)`` in den übrigen Tabs."""
        page = self.tabs.currentWidget()
        if page is self.overlay_tab:
            kind = "overlay"
        elif page is self.nuclide_tab:
            kind = ["value", "decay", *[k for k, _t in EMISSION_TABS]][self.detail.currentIndex()]
        else:
            return None, None
        return kind, selected_row(self.tables[kind])

    def selected_nuclide(self) -> str | None:
        """Nuklid, auf das sich Nachschlagen bezieht: das im sichtbaren Tab gewählte."""
        page = self.tabs.currentWidget()
        if page is self.peak_tab:
            return self.peak_tab.current_nuclide()
        if page is self.overlay_tab:
            e = selected_row(self.ov_view)
            return e.nuclide if e is not None and self.db.has_nuclide(e.nuclide) else None
        if self.plot_tab is not None and page is self.plot_tab:
            return self.plot_tab.panel.current
        if page is getattr(self, "series_tab", None):
            return self.series_tab.current_nuclide()
        if page is getattr(self, "levels_tab", None):
            return self.levels_tab.current_nuclide()
        return self.current

    def _nuclide_context(self, name: str, pos) -> None:
        line, capture = None, False
        if self.tabs.currentWidget() is self.peak_tab:
            h = self.peak_tab.current_hit()
            if h is not None and h.nuclide == name and getattr(h.line, "kind", None) == "gamma":
                line = h.line.energy_kev
            elif h is not None and h.nuclide == name and h.list_key == "prompt" and \
                    h.line.fields.get("start_level_kev") is not None:
                line, capture = h.line.energy_kev, True
        menu = self.act.nuclide_menu(name, line_kev=line, capture=capture)
        menu.exec(pos)
        menu.deleteLater()

    def remove_selected(self) -> None:
        """Gewählten Eintrag der sichtbaren Tabelle entfernen (mit Rückfrage bzw. Begründung)."""
        kind, row = self.active_selection()
        if row is None:
            return
        if kind == "value":
            self.remove_selected_value()
        elif kind == "decay":
            self.remove_selected_decay_mode()
        elif kind == "overlay":
            self.delete_overlay_selected()
        else:
            self.remove_selected_emission(kind)

    def show_overlay_tab(self) -> None:
        """Eigene Einträge zeigen, auch wenn es noch keine gibt."""
        self.tabs.setTabVisible(self.tabs.indexOf(self.overlay_tab), True)
        self.tabs.setCurrentWidget(self.overlay_tab)

    # ------------------------------------------------------------------------------------
    # Quellenwahl (gilt für alle Tools)
    # ------------------------------------------------------------------------------------
    def show_sources_tab(self) -> None:
        self.tabs.setCurrentWidget(self.sources_tab)

    def set_source_enabled(self, key: str, enabled: bool) -> None:
        """Quelle umschalten; vorher fragen, wenn ohne sie Halbwertszeiten oder Zerfallsarten fehlen."""
        if not enabled:
            effects = self.sources_tab.index(self.db.location).effects(key, self.db.disabled_sources)
            if selection.breaks_chains(effects) and not self._confirm(warning_text(key, effects)):
                return
        self._change_selection(lambda: selection.set_enabled(key, enabled),
                               f"{key} {'eingeschaltet' if enabled else 'abgeschaltet'}")

    def enable_all_sources(self) -> None:
        self._change_selection(lambda: selection.save_disabled(()), "Alle Quellen eingeschaltet")

    def _change_selection(self, change: Callable[[], Any], msg: str) -> None:
        try:
            change()
        except OSError as e:
            QMessageBox.warning(self, "NucDB", f"Die Einstellung ließ sich nicht speichern:\n{e}")
            return
        self.db.reload()
        self.peak_tab.reset()
        self.refresh_all()
        self.statusBar().showMessage(msg, 8000)

    def show_local_sources(self) -> None:
        """Nicht weitergebbare Quellen selbst laden; danach die lokale Datenbank öffnen bzw. neu laden."""
        from ..locate import user_local_database
        from .dbchoice import saved_choice
        from .local_sources_dialog import LocalSourcesDialog
        dlg = LocalSourcesDialog(self)
        dlg.exec()
        if not dlg.changed:
            return
        local = user_local_database()
        if local.is_dir() and self.db.location.resolve() == local.resolve():
            self.reload()
            return
        if not local.is_dir():
            text = "Die lokale Datenbank wurde gelöscht. Jetzt neu starten?"
        elif saved_choice()[0] != "auto":
            QMessageBox.information(self, "NucDB", "Die lokale Datenbank ist fertig. Der Editor nutzt sie, wenn unter "
                                                   "Datei → Datenbank wählen … „Automatisch“ gewählt ist.")
            return
        else:
            text = "Die lokale Datenbank ist fertig. Der Editor öffnet sie nach einem Neustart. Jetzt neu starten?"
        if QMessageBox.question(self, "NucDB", text) == QMessageBox.StandardButton.Yes:
            self.restart()

    def choose_database(self) -> None:
        from .dbchoice import DatabaseDialog
        if DatabaseDialog(self.db.location, self).exec():
            QMessageBox.information(self, "NucDB", "Die Datenbank wird beim nächsten Start des Editors geöffnet.")

    def _build_nuclide_tab(self) -> QWidget:
        split = QSplitter()
        left = QWidget()
        ll = QVBoxLayout(left)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Suchen: Co-60, 60Co, Cobalt, Z=27, A=60 …")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        ll.addWidget(self.search)
        row = QHBoxLayout()
        self.only_user = QCheckBox("nur mit eigenen Einträgen")
        self.only_user.toggled.connect(self._apply_filter)
        self.min_half_life = QComboBox()
        self.min_half_life.setEditable(True)
        self.min_half_life.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.min_half_life.addItems(HALF_LIFE_FILTERS)
        self.min_half_life.lineEdit().setPlaceholderText("T½ ≥ …")
        self.min_half_life.setToolTip("Nur Nuklide mit mindestens dieser Halbwertszeit (stabile immer). Vorschlag "
                                      "wählen oder eintippen, z. B. „≥ 10 min“, „2,5 h“, „1e6 a“.")
        self.min_half_life.setMinimumContentsLength(10)
        self.min_half_life.currentTextChanged.connect(self._apply_filter)
        row.addWidget(self.only_user)
        row.addWidget(QLabel("T½:"))
        row.addWidget(self.min_half_life)
        row.addStretch()
        ll.addLayout(row)
        cols = [Column("Nuklid", lambda n: n.name, lambda n: (n.z, n.a, n.isomer)),
                Column("Z", lambda n: n.z, align_right=True), Column("N", lambda n: n.n, align_right=True),
                Column("A", lambda n: n.a, align_right=True),
                Column("T½", lambda n: n.format_half_life(decimal_comma=i18n.comma()),
                       lambda n: n.half_life_s if n.half_life_s is not None else -1.0),
                Column("Zerfallsdaten", lambda n: n.decay_source or "")]
        self.nuc_view, self.nuc_model, self.nuc_proxy = make_table(cols, self)
        self.nuc_view.selectionModel().selectionChanged.connect(self._nuclide_selected)
        self._add_table("nuclides", self.nuc_view)
        ll.addWidget(self.nuc_view)
        self.count_label = QLabel()
        ll.addWidget(self.count_label)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        self.header = QLabel("Kein Nuklid gewählt")
        self.header.setTextFormat(Qt.TextFormat.RichText)
        self.header.setWordWrap(True)
        self.header.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        rl.addWidget(self.header)
        self.detail = QTabWidget()
        rl.addWidget(self.detail, 1)

        vcols = [Column("Größe", lambda r: r[0]),
                 Column("Wert", lambda r: self._fmt_value(r[0], r[1]), lambda r: self._num(r[1].value)),
                 Column("±", lambda r: "" if r[0] == "half_life_s" else _g(r[1].unc)),
                 Column("Quelle", lambda r: r[1].source),
                 Column("bevorzugt", lambda r: "✓" if r[1].preferred else ""),
                 Column("Herkunft", lambda r: _origin(r[1])),
                 Column("Originaltext", lambda r: r[1].text or ("≈ geschätzt" if r[1].flag == "~" else ""))]
        self.val_view, self.val_model, _ = make_table(vcols, self)
        self.val_view.doubleClicked.connect(lambda _i: self.edit_selected_value())
        self.val_view.setToolTip("Doppelklick: Wert bearbeiten · Rechtsklick: hinzufügen, entfernen")
        self._add_table("value", self.val_view)
        self.detail.addTab(self.val_view, "Werte")
        dcols = [Column("Art", lambda m: m.mode or "?"),
                 Column("Tochter", lambda m: m.daughter or ""),
                 Column("Anteil %", lambda m: _pct(m.branching), lambda m: m.branching, align_right=True),
                 Column("± %", lambda m: _pct(m.branching_unc), align_right=True),
                 Column("effektiv %", lambda m: _pct(m.effective_branching)
                        + (" (Info)" if m.informational else f" ({i18n.tr('gekürzt')})" if m.normalized else ""),
                        lambda m: m.effective_branching or 0.0,
                        align_right=True),
                 Column("Quelle", lambda m: m.source), Column("Herkunft", _origin)]
        self.dec_view, self.dec_model, _ = make_table(dcols, self)
        self.dec_view.doubleClicked.connect(lambda _i: self.jump_to_daughter())
        self.dec_view.setToolTip("Doppelklick: Tochternuklid öffnen · Rechtsklick: hinzufügen, entfernen")
        self._add_table("decay", self.dec_view)
        self.detail.addTab(self.dec_view, "Zerfall")
        self.em_views: dict[str, Any] = {}
        for kind, title in EMISSION_TABS:
            cols = [Column("Energie keV", lambda e: _g(e.energy_kev, 8), lambda e: e.energy_kev, align_right=True),
                    Column("±", lambda e: _g(e.energy_kev_unc), align_right=True),
                    Column("Intensität %", lambda e: _pct(e.intensity), lambda e: e.intensity or -1.0,
                           align_right=True),
                    Column("± %", lambda e: _pct(e.intensity_unc), align_right=True),
                    Column("Typ", lambda e: e.get("radiation") or e.get("type") or "")]
            if kind == "beta":
                cols.append(Column("E_mittel keV", _mean_energy,
                                   lambda e: e.get("mean_energy_kev") or 0.0, align_right=True))
            cols += [Column("Quelle", lambda e: e.source), Column("Herkunft", _origin),
                     Column("Notiz", _remark)]
            view, model, _ = make_table(cols, self)
            self.em_views[kind] = (view, model)
            view.setToolTip("Rechtsklick: hinzufügen, entfernen")
            self._add_table(kind, view)
            self.detail.addTab(view, title)
        split.addWidget(right)
        split.setSizes([430, 850])
        return split

    def _build_peak_tab(self) -> QWidget:
        """Peak-Suche (eigenes Modul): Doppelklick öffnet das Nuklid, Auswahl lässt die Nuklidkarte folgen."""
        from .peak_tab import PeakTab
        self.peak_tab = PeakTab(self.db, self)
        self.peak_tab.nuclide_activated.connect(self.select_nuclide)
        self.peak_tab.nuclide_selected.connect(self._peak_selected)
        self.peak_tab.mark_requested.connect(self._mark_in_chart)
        self.peak_tab.current_changed.connect(self.act.update)
        self.peak_tab.context_requested.connect(self._nuclide_context)
        self.peak_tab.message.connect(lambda text, ms: self.statusBar().showMessage(text, ms))
        return self.peak_tab

    def _build_series_tab(self) -> QWidget:
        """Zerfallsreihen: Klick wählt das Nuklid für alle Tabs, Doppelklick öffnet es."""
        from .series_tab import SeriesTab
        self.series_tab = SeriesTab(self.db, self)
        self.series_tab.nuclide_selected.connect(self._series_selected)
        self.series_tab.nuclide_activated.connect(self.select_nuclide)
        self.series_tab.current_changed.connect(self.act.update)
        self.series_tab.context_requested.connect(self._nuclide_context)
        self.series_tab.message.connect(lambda text, ms: self.statusBar().showMessage(text, ms))
        return self.series_tab

    def _build_levels_tab(self) -> QWidget:
        """Niveauschema: Klick auf ein Isomer-Niveau wählt es, Doppelklick öffnet es."""
        from .levels_tab import LevelSchemeTab
        self.levels_tab = LevelSchemeTab(self.db, self)
        self.levels_tab.nuclide_selected.connect(self._series_selected)
        self.levels_tab.nuclide_activated.connect(self.select_nuclide)
        self.levels_tab.lines_requested.connect(self.show_peak_lines)
        self.levels_tab.current_changed.connect(self.act.update)
        self.levels_tab.message.connect(lambda text, ms: self.statusBar().showMessage(text, ms))
        return self.levels_tab

    def show_level_scheme(self, name: str | None, energy_kev: float | None = None, capture: bool = False) -> None:
        """Zerfallsschema des Nuklids (sonst Niveaus seines Kerns), optional mit hervorgehobener Linie;
        ``capture=True``: Einfang-Niveauschema mit dem Nuklid als Target."""
        if not name:
            return
        self.tabs.setCurrentWidget(self.levels_tab)
        self.levels_tab.show_for(name, energy_kev, capture=capture)

    def show_levels_tab(self) -> None:
        self.tabs.setCurrentWidget(self.levels_tab)

    def _series_selected(self, name: str) -> None:
        if name != self.current:
            self.show_nuclide(name)

    def show_in_series(self, name: str | None) -> None:
        """Reihe, zu der das Nuklid gehört, sonst seine eigene Kette (Tab „Zerfallsreihen“)."""
        if not name or not self.db.has_nuclide(name):
            return
        self.tabs.setCurrentWidget(self.series_tab)
        self.series_tab.show_for(name)

    def show_series_tab(self) -> None:
        self.tabs.setCurrentWidget(self.series_tab)

    def show_peak_lines(self, name: str | None) -> None:
        """Alle Linien eines Nuklids in der Peak-Suche (Filter „Eigene Liste“, Energie ab 0)."""
        if not name or not self.db.has_nuclide(name):
            return
        self.tabs.setCurrentWidget(self.peak_tab)
        self.peak_tab.show_lines([name])

    def _peak_selected(self, name: str) -> None:
        if self.chart is not None and self.chart.isVisible() and self.chart_follow.isChecked():
            self.chart.show_nuclide(name)

    def _mark_in_chart(self, nuclides: list) -> None:
        self.open_chart(nuclides[0] if nuclides else None)
        n = self.chart.mark_nuclides(nuclides)
        self.statusBar().showMessage(f"{n} von {len(nuclides)} Nukliden in der Nuklidkarte markiert"
                                     if nuclides else "Markierungen entfernt", 8000)

    def _build_plot_tab(self) -> QWidget:
        """Plots (B/A, Massenexzess, Nuklidkarte N–Z, freie X/Y-Wahl); braucht matplotlib."""
        try:
            from .plot_tab import PlotTab
        except ImportError as e:                       # matplotlib fehlt
            self.plot_tab = None
            from ..install import install_hint
            lbl = QLabel(f"Plots brauchen matplotlib ({e}). Nachinstallieren:\n\n{install_hint('gui')}")
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            return lbl
        self.plot_tab = PlotTab(self.db)
        self.plot_tab.nuclide_activated.connect(self.select_nuclide)       # „Im Editor öffnen“
        self.plot_tab.panel.edit_requested.connect(self.edit_value)
        self.plot_tab.panel.current_changed.connect(self.act.update)
        self.plot_tab.panel.context_requested.connect(self._nuclide_context)
        return self.plot_tab

    def _build_overlay_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        loc = self.db.overlay_location
        lab = QLabel(f"Ergänzungsdatenbank: {loc or '— (abgeschaltet)'}. Einträge hier sehen alle Tools; "
                     "sie sind nicht weitergebbar, bis sie mit einer echten Quelle übernommen werden.")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        cols = [Column("Art", lambda e: {"nuclide": "Nuklid", "value": "Wert", "decays": "Zerfallswege", "gamma": "Gamma", "alpha": "Alpha",
                                         "beta": "Beta", "electron": "Elektron"}.get(e.kind, e.kind)),
                Column("Nuklid", lambda e: e.nuclide, lambda e: names.sort_key(e.nuclide)),
                Column("Inhalt", lambda e: e.description),
                Column("angelegt", lambda e: e.added_at or "")]
        self.ov_view, self.ov_model, _ = make_table(cols, self)
        self.ov_view.doubleClicked.connect(lambda _i: self.jump_from_overlay())
        self.ov_view.setToolTip("Doppelklick: Nuklid öffnen · Rechtsklick: entfernen"
                                + (", übernehmen" if self.curation is not None else ""))
        self._add_table("overlay", self.ov_view)
        lay.addWidget(self.ov_view, 1)
        return w

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        cols = [Column("Zeit", lambda r: r[1].get("changed_at", "")), Column("Ort", lambda r: r[0]),
                Column("Datei", lambda r: r[1].get("file", "")), Column("Eintrag", lambda r: r[1].get("record", "")),
                Column("Feld", lambda r: r[1].get("field") or ""),
                Column("alt", lambda r: "" if r[1].get("old") is None else r[1]["old"]),
                Column("neu", lambda r: "" if r[1].get("new") is None else r[1]["new"]),
                Column("Kommentar", lambda r: r[1].get("comment") or "")]
        self.log_view, self.log_model, _ = make_table(cols, self)
        self.log_view.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        lay.addWidget(self.log_view, 1)
        return w

    # ------------------------------------------------------------------------------------
    # Anzeigen
    # ------------------------------------------------------------------------------------
    @staticmethod
    def _num(v: Any) -> Any:
        return v if isinstance(v, (int, float)) else str(v)

    def _fmt_value(self, q: str, v: Value) -> str:
        return format_value(self.db, q, v)

    def theme_changed(self) -> None:
        """Nach dem Wechsel des Farbschemas: Texte mit Hervorhebungsfarben neu aufbauen (Grafiken folgen selbst)."""
        self.show_nuclide(self.current)
        for view in self.findChildren(QAbstractItemView):
            view.viewport().update()
        self._min_half_life()                           # Fehlermarkierung in der Farbe des neuen Schemas

    def graphics_theme_changed(self) -> None:
        """Nach „Grafiken hell/dunkel“: Plots, Zerfallsreihen und Niveauschema neu zeichnen."""
        for tab in (getattr(self, "series_tab", None), getattr(self, "levels_tab", None)):
            if tab is not None and tab.data is not None:
                tab.render()
        if self.plot_tab is not None and self.plot_tab.data is not None:
            self.plot_tab.refresh()

    def refresh_all(self) -> None:
        self._central_nuclides = None
        self.nuc_model.set_rows(self.db.nuclides())
        if self.plot_tab is not None:
            self.plot_tab.reload()
        self._apply_filter()
        self.show_nuclide(self.current)
        self.series_tab.reload(self.db)
        self.levels_tab.reload(self.db)
        self._refresh_aux()

    def _tab_changed(self) -> None:
        if self.tabs.currentWidget() is self.series_tab and self.current:
            self.series_tab.sync(self.current)          # gewähltes Nuklid übernehmen, falls es in der Reihe steht
        if self.tabs.currentWidget() is self.levels_tab and self.current:
            self.levels_tab.sync(self.current)
        self._refresh_aux()

    def _refresh_aux(self) -> None:
        """Nebentabs (Overlay, Quellen, Protokoll) auffrischen."""
        self.ov_model.set_rows(self._overlay_entries())
        self.tabs.setTabVisible(self.tabs.indexOf(self.overlay_tab),
                                self.ov_model.rowCount() > 0 or self.tabs.currentWidget() is self.overlay_tab)
        if self.tabs.currentWidget() is self.sources_tab:          # liest alle Dateien, deshalb nur bei Bedarf
            self.sources_tab.refresh(self.db)
        rows = []
        if self.curation is not None:
            rows += [("zentral", r) for r in self.curation.changelog()]
        else:
            from ..fileformat import read_file
            p = self.db.location / "changelog.json"
            if p.is_file():
                rows += [("zentral", r) for r in read_file(p)[1]]
        if self.db.user is not None:
            rows += [("eigen", r) for r in self.db.user._load("changelog")]
        self.log_model.set_rows(rows)
        self._update_status()
        self.act.update()

    def _overlay_entries(self) -> list[OverlayEntry]:
        if self.db.user is None:
            return []
        return overlay_entries(self.db.user, self._central_db())

    def _central_db(self) -> NucDB:
        """Zentrale Datenbank ohne Overlay; einmal geladen (sonst dauert jeder Tabwechsel Sekunden)."""
        if self.curation is not None:
            return self.curation.central
        cached = getattr(self, "_central_cache", None)
        if cached is None or cached[0] != self.db.location:
            cached = self._central_cache = (self.db.location, NucDB(self.db.location, overlay=False, sources="all"))
        return cached[1]

    def _user_nuclides(self) -> set[str]:
        if self._central_nuclides is None:
            names_ = {e.nuclide for e in self._overlay_entries()}
            self._central_nuclides = names_
        return self._central_nuclides

    def _apply_filter(self) -> None:
        text = self.search.text().strip()
        only_user = self.only_user.isChecked()
        min_hl = self._min_half_life()
        user_set = self._user_nuclides() if only_user else set()
        canon = None
        if text:
            try:
                canon = names.normalize(text)
            except names.NuclideNameError:
                canon = None
            if canon is not None and not self.db.has_nuclide(canon):
                canon = None                    # z. B. „n“ → n-1 fehlt: dann Teilwortsuche
        low = text.lower()
        zf = af = None
        for part in low.replace(",", " ").split():
            if part.startswith("z=") and part[2:].isdigit():
                zf = int(part[2:])
            if part.startswith("a=") and part[2:].isdigit():
                af = int(part[2:])
        def element_names(z: int) -> list[str]:
            el = element_of(self.db, z)
            return [el.name_de, el.name_en, el.symbol]

        def pred(n: Nuclide) -> bool:
            if only_user and n.name not in user_set:
                return False
            if min_hl is not None and (n.half_life_s is None or n.half_life_s < min_hl):
                return False
            if not text:
                return True
            if canon is not None:
                return n.name == canon or n.name.startswith(canon + "m")
            if zf is not None or af is not None:
                return (zf is None or n.z == zf) and (af is None or n.a == af)
            return low in n.name.lower() or any(low in x.lower() for x in element_names(n.z))
        self.nuc_proxy.set_filter(pred)
        self.count_label.setText(f"{self.nuc_proxy.rowCount()} von {self.nuc_model.rowCount()} Nukliden "
                                 "(blau = eigene Einträge)")
        for r in range(self.nuc_proxy.rowCount()):
            n = self.nuc_proxy.index(r, 0).data(ROW_ROLE)
            if self.nuc_proxy.rowCount() == 1 or (canon is not None and n.name == canon):
                self.nuc_view.selectRow(r)
                break
        if self.current is not None and self.current not in {
                self.nuc_proxy.index(r, 0).data(ROW_ROLE).name for r in range(self.nuc_proxy.rowCount())}:
            self.show_nuclide(None)             # sonst wirkten Entf/F2 auf ein nicht sichtbares Nuklid

    def _min_half_life(self) -> float | None:
        """Untergrenze des T½-Filters in s (``None`` = alle); ungültige Eingabe wird rot markiert."""
        text = self.min_half_life.currentText().strip().lstrip("≥>=").strip()
        ok, val = True, None
        if text and text.lower() not in ("alle", "-", "–"):
            try:
                val = units.parse_quantity(text, "half_life", default_unit="s").value
            except ValueError:
                ok = False
        self.min_half_life.setStyleSheet("" if ok else f"QComboBox {{ color: {theme.color('error')} }}")
        return val

    def _nuclide_selected(self, *_a) -> None:
        n = selected_row(self.nuc_view)
        if n is not None and n.name != self.current:
            self.show_nuclide(n.name)

    def show_nuclide(self, name: str | None) -> None:
        self.current = name if name and self.db.has_nuclide(name) else None
        if self.current is None:
            self.header.setText("Kein Nuklid gewählt")
            for m in (self.val_model, self.dec_model, *[m for _v, m in self.em_views.values()]):
                m.set_rows([])
            if self.plot_tab is not None:
                self.plot_tab.set_current(None)
            self.act.update()
            return
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            n = self.db.nuclide(self.current)
            allsrc = self.all_sources.isChecked()
            el = element_of(self.db, n.z)
            flags = []
            if n.user:
                flags.append(f"<span style='color:{theme.color('user')}'>eigenes Nuklid (Overlay)</span>")
            if n.fields.get("note"):
                flags.append(str(n.fields.get("note")))
            self.header.setText(
                f"<b style='font-size:15pt'>{n.name}</b> &nbsp; {i18n.element_name(el)} · Z={n.z} N={n.n} A={n.a}"
                + (f" · Isomer {n.isomer}" if n.isomer else "")
                + f"<br>T½ = {n.format_half_life(decimal_comma=i18n.comma())}"
                + (f" · Zerfallsdaten: {n.decay_source}" if n.decay_source else "")
                + (f"<br><small>Zitat DDEP: {html.escape(str(cite))}</small>"
                   if n.decay_source == "DDEP" and (cite := n.fields.get("ddep_citation")) else "")
                + (f"<br>{mt}" if (mt := mass_text(n, el)) else "")
                + ("<br>" + " · ".join(flags) if flags else ""))
            vals = [(q, v) for q in n.quantities for v in (n.values(q) if allsrc else n.values(q)[:1])]
            self.val_model.set_rows(vals)
            self.dec_model.set_rows(self.db.decay_modes(n.name, all_sources=allsrc))
            for kind, (_view, model) in self.em_views.items():
                model.set_rows(self.db.emissions(kind, n.name, all_sources=allsrc))
            for i, (kind, title) in enumerate(EMISSION_TABS, start=2):
                self.detail.setTabText(i, f"{title} ({self.em_views[kind][1].rowCount()})")
            for view in (self.val_view, self.dec_view, *[v for v, _m in self.em_views.values()]):
                view.resizeColumnsToContents()
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.act.update()
        if self.plot_tab is not None:
            self.plot_tab.set_current(self.current)
        if self.chart is not None and self.chart.isVisible() and self.chart_follow.isChecked():
            self.chart.show_nuclide(self.current)

    # ------------------------------------------------------------------------------------
    # Eigene Nuklidkarte (wird nicht mitgeliefert)
    # ------------------------------------------------------------------------------------
    chart = None

    def open_chart(self, nuclide: str | None = None) -> None:
        """Fenster mit der eigenen Nuklidkarte öffnen (zuletzt gewählte PDF), optional zu einem Nuklid."""
        from .chartviewer import ChartWindow
        if self.chart is None:
            self.chart = ChartWindow(None, has_nuclide=self.db.has_nuclide)
            self.chart.nuclide_picked.connect(self._chart_picked)
            last = self.chart.last_file()
            if last is not None:
                self.chart.open_file(last)
        self.chart.show()
        self.chart.raise_()
        self.chart.activateWindow()
        if nuclide:
            self.chart.show_nuclide(nuclide)

    def _chart_picked(self, name: str) -> None:
        if self.db.has_nuclide(name) and name != self.current:
            follow = self.chart_follow.isChecked()
            self.chart_follow.setChecked(False)          # Karte nicht wegspringen lassen
            try:
                self.select_nuclide(name)
            finally:
                self.chart_follow.setChecked(follow)

    #: Aufruf für einen Neustart (setzt gui/app.py), z. B. nach dem Wechsel der Sprache
    restart_command: list[str] | None = None

    def restart(self) -> None:
        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication
        cmd = self.restart_command or [sys.executable, "-m", "nucdb.gui.app"]
        if QProcess.startDetached(cmd[0], cmd[1:]):
            QApplication.instance().quit()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt)
        if self.chart is not None:
            self.chart.close()
        super().closeEvent(event)

    def select_nuclide(self, name: str) -> None:
        self.search.setText(name)
        self.tabs.setCurrentIndex(0)
        self.show_nuclide(names.normalize(name))

    def jump_to_daughter(self) -> None:
        m = selected_row(self.dec_view)
        if m is not None and m.daughter and self.db.has_nuclide(m.daughter):
            self.select_nuclide(m.daughter)

    def jump_from_overlay(self) -> None:
        e = selected_row(self.ov_view)
        if e is not None and self.db.has_nuclide(e.nuclide):
            self.select_nuclide(e.nuclide)

    # ------------------------------------------------------------------------------------
    # Schreiben
    # ------------------------------------------------------------------------------------
    @property
    def central(self) -> bool:
        return self._target == "central"

    def _require_target(self) -> bool:
        if self.central:
            return True
        if self.db.user is None:
            QMessageBox.information(self, "NucDB", "Die Ergänzungsdatenbank ist abgeschaltet.")
            return False
        return True

    def _after_write(self, msg: str) -> None:
        self.db.reload()
        self.refresh_all()
        self.statusBar().showMessage(msg, 8000)

    def _sources(self) -> dict[str, dict]:
        return self.curation.sources() if self.curation else {}

    def _run(self, dlg: dialogs.FormDialog, msg: str) -> Any:
        """Dialog modal zeigen; nach Erfolg neu laden. Liefert das Ergebnis oder ``None``."""
        if dlg.exec() == dialogs.FormDialog.DialogCode.Accepted:
            self._after_write(msg)
            return dlg.result_value
        return None

    def new_source_dialog(self, parent=None) -> str | None:
        if self.curation is None:
            return None
        dlg = dialogs.SourceDialog(lambda v: self.curation.add_source(**v), parent or self)
        rec = self._run(dlg, "Quelle angelegt")
        return rec["key"] if rec else None

    def _new_source_cb(self):
        return (lambda parent: self.new_source_dialog(parent)) if self.curation else None

    def make_value_dialog(self, quantity: str | None = None, current: Value | None = None,
                          nuclide: str | None = None) -> dialogs.ValueDialog:
        """Dialog für einen neuen Wert oder – mit ``current`` – zum Bearbeiten eines vorhandenen.

        Bearbeiten ersetzt: zentral den Wert derselben Quelle, im Overlay den eigenen Wert der Größe.
        Ein zentraler Wert mit Ziel Overlay bleibt stehen; der eigene Wert übersteuert ihn.
        """
        name = nuclide or self.current
        replace = current is not None and current.user and not self.central

        def submit(v: dict) -> Any:
            if self.central:
                return self.curation.add_value(name, v.pop("quantity"), v.pop("value"), **v)
            v.pop("source", None)
            return self.db.user.add_value(name, v.pop("quantity"), v.pop("value"), replace=replace, **v)
        value_text = unc_text = ""
        if current is not None:
            value_text, unc_text = edit_text(self.db, quantity, current)
        return dialogs.ValueDialog(name, self.db.quantities(), submit, central=self.central, sources=self._sources,
                                   new_source=self._new_source_cb(), quantity=quantity, parent=self,
                                   current=current, value_text=value_text, unc_text=unc_text)

    def add_value(self) -> None:
        if self.current and self._require_target():
            self._run(self.make_value_dialog(), f"Wert für {self.current} gespeichert")

    def edit_selected_value(self) -> None:
        r = selected_row(self.val_view)
        if self.current and r is not None:
            self.edit_value(self.current, r[0], r[1])

    def edit_value(self, nuclide: str, quantity: str | None, current: Value | None) -> None:
        """Wert bearbeiten (``current``) oder neu anlegen – auch aus dem Datenfeld der Plots."""
        if not self._require_target():
            return
        self._run(self.make_value_dialog(quantity, current, nuclide), f"Wert für {nuclide} gespeichert")

    def make_emission_dialog(self, kind: str, energy: str = "") -> dialogs.EmissionDialog:
        name = self.current

        def submit(v: dict) -> Any:
            k, e = v.pop("kind"), v.pop("energy")
            if self.central:
                return self.curation.add_emission(k, name, e, **v)
            v.pop("source", None)
            return self.db.user.add_emission(k, name, e, **v)
        return dialogs.EmissionDialog(name, submit, central=self.central, kind=kind, sources=self._sources,
                                      new_source=self._new_source_cb(), energy=energy, parent=self)

    def add_emission(self, kind: str) -> None:
        if self.current and self._require_target():
            self._run(self.make_emission_dialog(kind), f"Linie für {self.current} gespeichert")

    def make_nuclide_dialog(self) -> dialogs.NuclideDialog:
        def submit(v: dict) -> Any:
            name = v.pop("name")
            if self.central:
                return self.curation.add_nuclide(name, **v)
            v.pop("source", None)
            return self.db.user.add_nuclide(name, **v)
        return dialogs.NuclideDialog(submit, central=self.central, sources=self._sources,
                                     new_source=self._new_source_cb(), parent=self)

    def new_nuclide(self) -> None:
        if self._require_target():
            name = self._run(self.make_nuclide_dialog(), "Nuklid angelegt")
            if name:
                self.select_nuclide(name)

    def add_decay_mode(self) -> None:
        if not self.current:
            return
        if not self.central:
            if self._require_target():
                self._run(self.make_own_decays_dialog(), f"Eigene Zerfallswege für {self.current} gespeichert")
            return
        name = self.current

        def submit(v: dict) -> Any:
            return self.curation.add_decay_mode(name, v.pop("daughter"), v.pop("branching"), **v)
        self._run(dialogs.DecayModeDialog(name, submit, sources=self._sources, new_source=self._new_source_cb(),
                                          parent=self), "Zerfallsweg gespeichert")

    def make_own_decays_dialog(self) -> dialogs.OwnDecaysDialog:
        """Eigene Zerfallswege (Overlay) bearbeiten; vorbelegt mit den gerade gültigen Zweigen."""
        name = self.current
        own = [(r.get("daughter"), r.get("branching"), r.get("mode")) for r in self.db.user.decays(name)]
        if not own:
            own = [(m.daughter, m.effective_branching, m.mode) for m in self.db.decay_modes(name)
                   if not m.informational and m.daughter]

        def submit(v: dict) -> Any:
            return self.db.user.set_decays(name, v["decays"], comment=v["comment"])
        return dialogs.OwnDecaysDialog(name, submit, current=own, parent=self)

    def _confirm(self, text: str) -> bool:
        return QMessageBox.question(self, "NucDB", text) == QMessageBox.StandardButton.Yes

    def _central_removal(self, what: str, func: Callable[[str], Any]) -> None:
        if self.curation is None:
            QMessageBox.information(self, "NucDB", "Einträge der zentralen Datenbank lassen sich nur mit "
                                    "Kurationsordner entfernen (nucdb editor --curation …).")
            return
        self._run(dialogs.ReasonDialog(what, lambda v: func(v["comment"]), self), "Aus zentraler Datenbank entfernt")

    def remove_selected_value(self) -> None:
        r = selected_row(self.val_view)
        if r is None:
            return
        q, v = r
        if v.user:
            entry = next((e for e in self._overlay_entries() if e.kind == "value" and e.nuclide == self.current
                          and e.quantity == q and e.record.get("value") == v.value), None)
            if entry and self._confirm(f"Eigenen Wert {q} = {self._fmt_value(q, v)} löschen?"):
                self._guard(lambda: remove_overlay_entry(self.db.user, entry), "Eigener Wert gelöscht")
            return
        self._central_removal(f"{self.current}: {q} = {self._fmt_value(q, v)} (Quelle {v.source})",
                              lambda c: self.curation.remove_value(self.current, q, v.source, comment=c))

    def remove_selected_emission(self, kind: str) -> None:
        e: Emission | None = selected_row(self.em_views[kind][0])
        if e is None:
            return
        if e.user:
            if self._confirm(f"Eigene Linie {e.energy_kev:g} keV von {e.nuclide} löschen?"):
                self._guard(lambda: self.db.user.remove_emission(kind, e.nuclide, e.energy_kev), "Eigene Linie gelöscht")
            return
        self._central_removal(f"{e.nuclide}: {kind} {e.energy_kev:g} keV (Quelle {e.source})",
                              lambda c: self.curation.remove_emission(kind, e.nuclide, e.energy_kev, e.source,
                                                                      comment=c))

    def remove_selected_decay_mode(self) -> None:
        m: DecayMode | None = selected_row(self.dec_view)
        if m is None:
            return
        if m.user:
            if self.db.has_nuclide(m.parent) and not self.db.nuclide(m.parent).user:
                if self._confirm(f"Eigene Zerfallswege von {m.parent} löschen? Danach gelten wieder die "
                                 "Zweige der zentralen Datenbank."):
                    self._guard(lambda: self.db.user.remove_decays(m.parent), "Eigene Zerfallswege gelöscht")
            else:
                QMessageBox.information(self, "NucDB", "Zerfallswege eigener Nuklide über „Bearbeiten → Eigene "
                                        "Zerfallswege festlegen …“ ändern oder unter „Eigene Einträge“ löschen.")
            return
        self._central_removal(f"{m.parent} → {m.daughter} ({m.mode}, Quelle {m.source})",
                              lambda c: self.curation.remove_decay_mode(m.parent, m.daughter, m.mode, m.source,
                                                                        comment=c))

    def _guard(self, func: Callable[[], Any], msg: str) -> bool:
        try:
            func()
        except (ValueError, OverlayLockedError) as e:
            QMessageBox.warning(self, "NucDB", str(e))
            return False
        self._after_write(msg)
        return True

    def adopt_selected(self) -> None:
        e: OverlayEntry | None = selected_row(self.ov_view)
        if e is None or self.curation is None:
            return

        def submit(v: dict) -> Any:
            return self.curation.adopt(self.db.user, e, **v)
        self._run(dialogs.AdoptDialog(f"{e.nuclide}: {e.description}", submit, sources=self._sources,
                                      new_source=self._new_source_cb(), parent=self), "Übernommen")

    def delete_overlay_selected(self) -> None:
        e: OverlayEntry | None = selected_row(self.ov_view)
        if e is not None and self._confirm(f"Eigenen Eintrag löschen?\n{e.nuclide}: {e.description}"):
            self._guard(lambda: remove_overlay_entry(self.db.user, e), "Eigener Eintrag gelöscht")

    # ------------------------------------------------------------------------------------
    # Neu laden
    # ------------------------------------------------------------------------------------
    def reload(self) -> None:
        self.db.reload()
        if self.curation is not None:
            self.curation.central.reload()
        self._central_cache = None
        self.peak_tab.reset()
        self.refresh_all()
        self.statusBar().showMessage("Neu geladen", 4000)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt)
        # Änderungen anderer Tools am Overlay übernehmen, sobald das Fenster aktiv wird
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            QTimer.singleShot(0, self._check_external)
        super().changeEvent(event)

    def _check_external(self) -> None:
        if self.db.reload_if_changed():
            self.peak_tab.reset()
            self.refresh_all()
            self.statusBar().showMessage("Eigene Einträge oder Quellenwahl wurden von einem anderen Programm "
                                         "geändert – neu geladen", 8000)
