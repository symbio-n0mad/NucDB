"""Aktionen und Menüs des Editors. Das Hauptfenster führt sie aus, hier steht nur, was es gibt und wann es geht."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QMenu

from . import i18n, theme

from .datasheets import Datasheets
from .lookup_menu import Lookup

if TYPE_CHECKING:
    from .main_window import MainWindow

#: Strahlungsart → Text der Aktion „hinzufügen“
ADD_EMISSION = {"gamma": "Gamma-/Röntgenlinie hinzufügen …", "alpha": "Alphalinie hinzufügen …",
                "beta": "Betazweig hinzufügen …", "electron": "Elektronenlinie hinzufügen …"}


class EditorActions(QObject):
    """Alle Aktionen des Editors. ``update()`` schaltet sie passend zu Auswahl und Ziel ein und aus."""

    def __init__(self, win: MainWindow):
        super().__init__(win)
        self.win = win
        new = self._new
        # Datei
        self.database = new("Datenbank wählen …", win.choose_database,
                            tip="Mitgelieferte Datenbank, NucOffice-Datenordner oder eigenen Ordner wählen")
        self.local_sources = new("Quellen selbst laden …", win.show_local_sources,
                                 tip="DDEP, EGAF oder PGAA für den eigenen Gebrauch laden (lokale Datenbank)")
        self.reload = new("Neu laden", win.reload, "F5", "Datenbank und eigene Einträge neu einlesen")
        self.quit = new("Beenden", win.close, "Ctrl+Q")
        # Bearbeiten
        self.new_nuclide = new("Neues Nuklid …", win.new_nuclide, "Ctrl+N")
        self.add_value = new("Wert hinzufügen …", win.add_value)
        self.add_decay = new("", win.add_decay_mode)              # Text hängt vom Ziel ab, siehe update()
        self.add_emission = {k: new(text, lambda k=k: win.add_emission(k)) for k, text in ADD_EMISSION.items()}
        self.edit = new("Wert bearbeiten …", win.edit_selected_value, "F2", "Gewählten Wert im Tab „Werte“ bearbeiten")
        self.remove = new("Entfernen …", win.remove_selected, "Del", "Gewählten Eintrag der sichtbaren Tabelle entfernen")
        self.own_entries = new("Eigene Einträge", win.show_overlay_tab,
                               tip="Alles, was in der Ergänzungsdatenbank steht")
        self.adopt = new("In zentrale Datenbank übernehmen …", win.adopt_selected,
                         tip="Gewählten eigenen Eintrag mit Quelle übernehmen")
        self.new_source = new("Neue Quelle …", win.new_source_dialog)
        self.targets = QActionGroup(self)
        self.target = {key: self._target(key, text, tip) for key, text, tip in (
            ("overlay", "Eigene Ergänzungen", "Neue Einträge gelten für alle Tools, ohne Quellenpflicht"),
            ("central", "Zentrale Datenbank (Quellenpflicht)", "Neue Einträge landen im Kurationsordner"))}
        # Nachschlagen
        self.chart = new("Externe Nuklidkarte", lambda: win.open_chart(), "Ctrl+K",
                         "Eigene Nuklidkarte (Bild oder PDF) in einem eigenen Fenster öffnen – wird nicht "
                         "mitgeliefert (Strg+K)")
        self.chart_nuclide = new("Gewähltes Nuklid in der Nuklidkarte zeigen",
                                 lambda: win.open_chart(win.selected_nuclide()))
        self.show_series = new("In Zerfallsreihe zeigen", lambda: win.show_in_series(win.selected_nuclide()),
                               tip="Reihe, zu der das gewählte Nuklid gehört, sonst seine eigene Zerfallskette")
        self.peak_lines = new("Linien in der Peak-Suche", lambda: win.show_peak_lines(win.selected_nuclide()),
                              tip="Alle Linien des gewählten Nuklids in der Peak-Suche auflisten")
        self.show_levels = new("Im Niveauschema zeigen", lambda: win.show_level_scheme(win.selected_nuclide()),
                               tip="Zerfallsschema des gewählten Nuklids, sonst die Niveaus seines Kerns "
                                   "(nur mit lokaler Datenbank)")
        self.lookup = Lookup(win.db, win.selected_nuclide, win)
        self.lookup.message.connect(lambda text, ms: win.statusBar().showMessage(text, ms))
        self.datasheets = Datasheets(win)
        self.datasheets.message.connect(lambda text, ms: win.statusBar().showMessage(text, ms))
        # Ansicht
        self.chart_follow = self._check("Nuklidkarte folgt der Auswahl", True,
                                        "Eigene Nuklidkarte zeigt das gewählte Nuklid (Karte muss kalibriert sein)")
        self.all_sources = self._check("Werte aller Quellen zeigen", False, "Sonst nur die bevorzugte Quelle")
        self.series = new("Zerfallsreihen", win.show_series_tab,
                          tip="Die vier natürlichen Zerfallsreihen und jede andere Kette als Schema")
        self.levels = new("Niveauschema", win.show_levels_tab,
                          tip="Kernniveaus mit Übergängen, Zerfallsschemata (nur mit lokaler Datenbank)")
        self.sources = new("Quellen wählen …", win.show_sources_tab,
                           tip="Quellen für alle Programme ein- und ausschalten, die NucDB nutzen")
        self.languages = QActionGroup(self)
        self.language = {}
        for code, label in i18n.LANGUAGES.items():
            a = self._check(label, code == i18n.language(), "Sprache der Oberfläche; gilt nach einem Neustart")
            a.setActionGroup(self.languages)
            a.triggered.connect(lambda _c=False, code=code: self.choose_language(code))
            self.language[code] = a
        self.themes = QActionGroup(self)
        self.theme = {}
        for code, label in theme.THEMES.items():
            a = self._check(label, code == theme.current(), "Farbschema der Oberfläche; gilt sofort")
            a.setActionGroup(self.themes)
            a.triggered.connect(lambda _c=False, code=code: self.choose_theme(code))
            self.theme[code] = a
        self.plot_themes = QActionGroup(self)
        self.plot_theme = {}
        for code, label in theme.PLOT_THEMES.items():
            a = self._check(label, code == theme.plot_theme(), "Plots, Zerfallsreihen und Niveauschema: wie die "
                            "Oberfläche (Export hell) oder immer hell bzw. dunkel (dunkel auch im Export)")
            a.setActionGroup(self.plot_themes)
            a.triggered.connect(lambda _c=False, code=code: self.choose_plot_theme(code))
            self.plot_theme[code] = a
        # Hilfe
        self.guide = new("Kurzanleitung", win.show_guide, "F1")
        self.docs = new("Dokumentation", win.open_docs, tip="Ausführliche Dokumentation im Browser öffnen (mit Suche)")
        self.physics_docs = new("Physik und Rechenwege", lambda: win.open_docs("physik.html"),
                                tip="Formeln hinter den Werten, der Peak-Suche und den Schemata")
        self.api_docs = new("API-Referenz", lambda: win.open_docs("api.html"),
                            tip="Lese-API des Pakets nucdb für eigene Programme")
        self.about = new("Über NucDB", win.show_about)
        # nur in Kontextmenüs
        self.open_daughter = new("Tochternuklid öffnen", win.jump_to_daughter)
        self.open_entry = new("Nuklid öffnen", win.jump_from_overlay)

    def _new(self, text: str, slot: Callable, key: str | None = None, tip: str = "") -> QAction:
        a = QAction(text, self)
        a.triggered.connect(lambda _checked=False: slot())
        if key:
            a.setShortcut(QKeySequence(key))
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        return a

    def choose_theme(self, code: str) -> None:
        """Farbschema setzen und merken; gezeichnete Ansichten folgen über ihre Palettenänderung."""
        theme.save_theme(code)
        theme.apply(code)
        self.theme[code].setChecked(True)
        self.win.theme_changed()

    def choose_plot_theme(self, code: str) -> None:
        """Darstellung der Grafiken setzen und merken; Plots, Reihen und Niveauschema neu zeichnen."""
        theme.save_plot_theme(code)
        theme.set_plot_theme(code)
        self.plot_theme[code].setChecked(True)
        self.win.graphics_theme_changed()

    def choose_language(self, code: str) -> None:
        """Sprache merken; auf Wunsch gleich neu starten (die Oberfläche wird beim Start übersetzt)."""
        from PySide6.QtWidgets import QMessageBox
        i18n.save_language(code)
        if code == i18n.language():
            return
        text = ("Die Sprache wechselt beim nächsten Start. Jetzt neu starten?" if code == "de" else
                "The language changes at the next start. Restart now?")
        if QMessageBox.question(self.win, "NucDB", text) == QMessageBox.StandardButton.Yes:
            self.win.restart()

    def _check(self, text: str, checked: bool, tip: str) -> QAction:
        a = QAction(text, self)
        a.setCheckable(True)
        a.setChecked(checked)
        a.setStatusTip(tip)
        return a

    def _target(self, key: str, text: str, tip: str) -> QAction:
        a = self._check(text, False, tip)
        a.setActionGroup(self.targets)
        a.triggered.connect(lambda _checked=False: self.win.set_target(key))
        return a

    # ------------------------------------------------------------------------------------
    def build_menus(self) -> None:
        """Menüleiste füllen. Was nur mit Kurationsordner geht, erscheint auch nur dann."""
        bar = self.win.menuBar()
        curated = self.win.curation is not None
        m = bar.addMenu("&Datei")
        m.addActions([self.database, self.local_sources, self.reload])
        m.addSeparator()
        m.addAction(self.quit)

        m = bar.addMenu("&Bearbeiten")
        m.addAction(self.new_nuclide)
        m.addSeparator()
        m.addActions([self.add_value, self.add_decay, *self.add_emission.values()])
        m.addSeparator()
        m.addActions([self.edit, self.remove])
        m.addSeparator()
        m.addAction(self.own_entries)
        if curated:
            m.addAction(self.adopt)
            m.addSeparator()
            m.addAction(self.new_source)
            m.addMenu("Ziel").addActions(self.targets.actions())

        self.lookup_menu = bar.addMenu("&Nachschlagen")
        self.lookup_menu.setToolTipsVisible(True)
        self.lookup_menu.aboutToShow.connect(self.fill_lookup_menu)
        self.fill_lookup_menu(None)
        m = bar.addMenu("&Ansicht")
        m.addActions([self.chart_follow, self.all_sources])
        m.addSeparator()
        m.addActions([self.series, self.show_series, self.peak_lines])
        m.addSeparator()
        m.addActions([self.levels, self.show_levels])
        m.addSeparator()
        m.addAction(self.sources)
        m.addSeparator()
        sub = m.addMenu("Farbschema")
        sub.addActions(list(self.theme.values()))
        sub.addSeparator()
        sub.addActions(list(self.plot_theme.values()))
        m.addMenu("Sprache / Language").addActions(list(self.language.values()))
        m = bar.addMenu("&Hilfe")
        m.addActions([self.guide, self.docs, self.physics_docs, self.api_docs])
        m.addSeparator()
        m.addAction(self.about)

    def fill_lookup_menu(self, *name: str | None) -> None:
        """Nuklidkarte und die Ziele, die für das gewählte Nuklid infrage kommen (beim Aufbau noch ohne Nuklid)."""
        m = self.lookup_menu
        m.clear()
        m.addActions([self.chart, self.chart_nuclide])
        m.addSeparator()
        nuclide = name[0] if name else self.win.selected_nuclide()
        self.lookup.add_to(m, nuclide)
        m.addSeparator()
        self.datasheets.add_to(m, nuclide)

    def nuclide_menu(self, name: str, line_kev: float | None = None, capture: bool = False) -> QMenu:
        """Kontextmenü zu einem Nuklid außerhalb der Nuklidliste (Peak-Suche, Datenfeld der Plots)."""
        menu = QMenu(self.win)
        menu.addAction(f"{name} öffnen", lambda: self.win.select_nuclide(name))
        menu.addAction(f"{name} in der Nuklidkarte zeigen", lambda: self.win.open_chart(name))
        menu.addAction(f"{name} in der Zerfallsreihe zeigen", lambda: self.win.show_in_series(name))
        menu.addAction(f"Linien von {name} in der Peak-Suche", lambda: self.win.show_peak_lines(name))
        menu.addAction(f"{name} im Niveauschema zeigen", lambda: self.win.show_level_scheme(name))
        if line_kev is not None and capture:
            menu.addAction(f"Linie {line_kev:g} keV im Einfang-Niveauschema {name}(n,γ)",
                           lambda: self.win.show_level_scheme(name, line_kev, capture=True))
        elif line_kev is not None:
            menu.addAction(f"Linie {line_kev:g} keV im Niveauschema", lambda: self.win.show_level_scheme(name, line_kev))
        self.lookup.submenu(menu, name)
        return menu

    def table_menu(self, kind: str) -> QMenu:
        """Kontextmenü einer Tabelle: ``nuclides``, ``value``, ``decay``, eine Strahlungsart oder ``overlay``."""
        menu = QMenu(self.win)
        groups = {"nuclides": [[self.chart_nuclide, self.show_series, self.peak_lines, self.show_levels],
                               [self.new_nuclide]],
                  "value": [[self.edit, self.remove], [self.add_value]],
                  "decay": [[self.open_daughter], [self.remove], [self.add_decay]],
                  "overlay": [[self.open_entry], [self.remove] + ([self.adopt] if self.win.curation else [])],
                  }.get(kind) or [[self.remove], [self.add_emission[kind]]]
        for i, group in enumerate(groups):
            if i:
                menu.addSeparator()
            menu.addActions(group)
            if kind == "nuclides" and i == 0:
                self.lookup.submenu(menu, self.win.current)
        return menu

    def update(self) -> None:
        win = self.win
        kind, row = win.active_selection()
        has_nuclide = win.current is not None
        writable = win.central or win.db.user is not None
        self.new_nuclide.setEnabled(writable)
        for a in (self.add_value, self.add_decay, *self.add_emission.values()):
            a.setEnabled(writable and has_nuclide)
        self.add_decay.setText("Zerfallsweg hinzufügen …" if win.central else "Eigene Zerfallswege festlegen …")
        self.edit.setEnabled(writable and kind == "value" and row is not None)
        self.remove.setEnabled(row is not None)
        self.adopt.setEnabled(kind == "overlay" and row is not None)
        self.own_entries.setEnabled(win.db.user is not None)
        self.target["overlay"].setEnabled(win.db.user is not None)
        self.target["central" if win.central else "overlay"].setChecked(True)
        selected = win.selected_nuclide() is not None
        for a in (self.chart_nuclide, self.show_series, self.peak_lines):
            a.setEnabled(selected)
        self.show_levels.setEnabled(selected and win.db.has_levels())
        self.lookup.update()
        self.open_daughter.setEnabled(kind == "decay" and row is not None and bool(row.daughter)
                                      and win.db.has_nuclide(row.daughter))
        self.open_entry.setEnabled(kind == "overlay" and row is not None and win.db.has_nuclide(row.nuclide))
