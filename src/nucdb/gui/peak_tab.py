"""Tab „Peak-Suche“: Linien bei einer oder mehreren Energien finden, mit vielen optionalen Filtern.

Die Suche selbst steckt in :mod:`nucdb.peaksearch` (Standardbibliothek). Hier: Formular, Live-Suche,
Voreinstellungen (QSettings), Ansicht als Liste oder nach Nuklid mit Gegenprobe, Export und Markierung in
der Nuklidkarte.
"""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
                               QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from .. import elements, units
from . import i18n, theme
from ..db import NucDB
from ..peaksearch import (DECAY_CATEGORIES, GROUPS, LISTS, SEPARATE_LISTS, STATES, WINDOW_MODES, Hit,
                          PeakSearcher, Query, energy_of, parse_energies, parse_nuclide_list, rank, strength,
                          transition_text)
from .number_fields import IntegerSpinBox
from .save_path import ask_save_path
from .table import ROW_ROLE, Column, make_table, selected_row

KIND_TEXT = {"decay": "Linie", "single_escape": "Single-Escape", "double_escape": "Double-Escape",
             "special": "Sonderlinie", "prompt": "Prompt-γ", "activation": "Aktivierung"}
TOL_UNITS = {"keV": "keV", "%": "% der Energie", "fwhm": "× FWHM"}
GROUP_NONE, GROUP_CHAIN, GROUP_OWN = "", "__chain__", "__own__"
def invalid_style() -> str:
    c = theme.color("error")
    return f"QLineEdit {{ color: {c}; border: 1px solid {c}; }}"
LIVE_DELAY_MS = 400
TREE_COLS = 7

#: Formularzustand nach „Zurücksetzen“ (auch Grundlage gespeicherter Voreinstellungen)
DEFAULT_STATE: dict[str, Any] = {
    "energy": "", "mode": "both", "tol": "1.0", "tol_unit": "keV", "fwhm": "2.0",
    "lists": ["gamma", "xray", "special", "escape"], "beta_energy": "endpoint",
    "int_lo": "", "int_hi": "", "hide_unknown": False, "max_unc": "",
    "hl_lo": "", "hl_hi": "", "a_lo": "", "a_hi": "", "z_lo": "", "z_hi": "", "n_lo": "", "n_hi": "",
    "state": "all", "decay": [], "user_only": False,
    "group": GROUP_NONE, "group_exclude": False, "group_root": "", "group_list": "",
    "extra": [], "view": 0, "others": 5, "hl_parents": False,
}

#: Mitgelieferte Voreinstellungen (nur die Filter; Energie, Toleranz und Ansicht bleiben)
BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "Langlebige und Kettenglieder (T½ ≥ 1 h)": {"hl_lo": "1 h", "hl_parents": True},
}
#: Felder, die eine mitgelieferte Voreinstellung nicht verändert
_PRESET_KEEP = ("energy", "mode", "tol", "tol_unit", "fwhm", "view", "others", "filters_visible", "live")


def _g(x: float | None, digits: int = 8) -> str:
    return "" if x is None else f"{x:.{digits}g}"


def _pct(x: float | None) -> str:
    return "" if x is None else f"{x * 100:.4g}"


def hit_nuclide_text(h: Hit) -> str:
    """Anzeige des Kerns: bei Prompt-Gammas Target(n,γ)Produkt, sonst Nuklid bzw. Herkunft."""
    line = h.line
    if h.list_key == "prompt":
        return f"{line.target}(n,γ)" + (line.product or "")
    if h.list_key == "activation":
        return f"{line.product or '?'} (aus {line.target})"
    return h.nuclide or getattr(line, "origin", None) or "—"


def hit_kind_text(h: Hit) -> str:
    t = KIND_TEXT.get(h.kind, h.kind)
    if h.kind == "special":
        t += f" ({h.line.kind})"
    if h.list_key == "prompt" and getattr(h.line, "fields", {}).get("primary"):
        t += " · primär"
    return t


class PeakTab(QWidget):
    """Formular und Ergebnisse der Peak-Suche."""
    nuclide_activated = Signal(str)     # Doppelklick: Nuklid öffnen
    nuclide_selected = Signal(str)      # Auswahl (z. B. Nuklidkarte folgen lassen)
    mark_requested = Signal(list)       # Nuklide in der Nuklidkarte markieren
    current_changed = Signal()          # anderes oder kein Nuklid gewählt (siehe current_nuclide)
    context_requested = Signal(str, QPoint)   # Rechtsklick auf ein Nuklid: Name, Bildschirmposition
    message = Signal(str, int)          # Statuszeile

    SETTINGS_LAST, SETTINGS_PRESETS = "peaksearch/last", "peaksearch/presets"
    SETTINGS_LEVELS = {"transition": "peaksearch/show_transition", "cascade": "peaksearch/show_cascade"}
    #: Spalten, die nur mit Niveauzuordnung (lokale Datenbank) etwas zeigen
    LEVEL_COLUMNS = {"transition": "Übergang keV", "cascade": "Kaskade keV (Σ Summenpeak)"}

    @staticmethod
    def settings() -> QSettings:
        return QSettings("NucOffice", "NucDB")

    _last_dir: str | None = None                # Ordner der letzten gespeicherten CSV

    def __init__(self, db: NucDB, parent=None):
        super().__init__(parent)
        self.db = db
        self.searcher = PeakSearcher(db)
        self.hits: list[Hit] = []
        self.query: Query | None = None
        self._loading = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(LIVE_DELAY_MS)
        self._timer.timeout.connect(self.search)
        self._extra_rows: list[tuple[QWidget, Any, QLineEdit, QLineEdit]] = []
        self._fields: dict[str, Any] | None = None
        lay = QVBoxLayout(self)
        lay.addLayout(self._build_top())
        self.filters = self._build_filters()
        lay.addWidget(self.filters)
        lay.addLayout(self._build_result_bar())
        self.stack = QStackedWidget()
        self._build_results()
        self._init_level_columns()
        lay.addWidget(self.stack, 1)
        self.hint = QLabel("Doppelklick öffnet das Nuklid. Mehrere Peaks: Nuklide, die mehrere erklären, stehen "
                           "oben. Prompt-Gammas und Aktivierungslinien sind als eigene Liste gekennzeichnet.")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self._connect_changes()
        self._reload_presets()
        self.set_state(self._load_last())

    # ------------------------------------------------------------------------------------
    # Aufbau
    # ------------------------------------------------------------------------------------
    def _build_top(self) -> QVBoxLayout:
        outer = QVBoxLayout()
        row = QHBoxLayout()
        self.energy_label = QLabel("Energie(n):")
        self.energy = QLineEdit()
        self.energy.setPlaceholderText("609.3 · mehrere: 609; 1120; 1764 · auch 1,4608 MeV")
        self.energy.setToolTip("Eine oder mehrere Peak-Energien (Standard keV). Trennen mit Semikolon, Leerzeichen "
                               "oder „, “ (Komma mit Leerzeichen); 609,3 ist eine Zahl mit Dezimalkomma.\n"
                               "Enter sucht sofort.")
        self.energy.setClearButtonEnabled(True)
        self.energy.returnPressed.connect(self.search)
        self.mode = QComboBox()
        for k, t in WINDOW_MODES.items():
            self.mode.addItem(t, k)
        self.mode.setToolTip("±: beidseitig · +: nur Linien oberhalb (E ≤ Linie ≤ E + Toleranz) · "
                             "−: nur unterhalb · Bereich: alle Linien zwischen den zwei Energien")
        self.tol_label = QLabel("Toleranz:")
        self.tol = QLineEdit("1.0")
        self.tol.setMaximumWidth(90)
        self.tol.setToolTip("Breite des Suchfensters. Bei + und − bedeutet leer oder „∞“: ohne Grenze.")
        self.tol_unit = QComboBox()
        for k, t in TOL_UNITS.items():
            self.tol_unit.addItem(t, k)
        self.fwhm_label = QLabel("FWHM keV:")
        self.fwhm = QLineEdit("2.0")
        self.fwhm.setMaximumWidth(70)
        self.fwhm.setToolTip("Halbwertsbreite des Detektors (keV); Toleranz = Faktor × FWHM")
        self.btn_search = QPushButton("Suchen")
        self.btn_search.clicked.connect(self.search)
        self.live = QCheckBox("Live")
        self.live.setChecked(True)
        self.live.setToolTip("Bei jeder Änderung automatisch suchen (kurz verzögert)")
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.ArrowType.DownArrow)
        self.toggle.setToolTip("Filterbereich ein-/ausklappen")
        self.toggle.toggled.connect(self._toggle_filters)
        for w in (self.energy_label, self.energy, self.mode, self.tol_label, self.tol, self.tol_unit,
                  self.fwhm_label, self.fwhm, self.btn_search, self.live, self.toggle):
            row.addWidget(w)
        row.setStretchFactor(self.energy, 1)
        outer.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Voreinstellung:"))
        self.preset = QComboBox()
        self.preset.setMinimumWidth(180)
        self.preset.activated.connect(self._preset_chosen)
        row2.addWidget(self.preset)
        self.btn_save_preset = QPushButton("Speichern …")
        self.btn_save_preset.setToolTip("Aktuelle Filter unter einem Namen speichern")
        self.btn_save_preset.clicked.connect(lambda: self.save_preset())
        self.btn_del_preset = QPushButton("Löschen")
        self.btn_del_preset.clicked.connect(lambda: self.delete_preset())
        self.btn_reset = QPushButton("Filter zurücksetzen")
        self.btn_reset.setToolTip("Alle Filter auf Standard; die Energie bleibt stehen")
        self.btn_reset.clicked.connect(self.reset_filters)
        for w in (self.btn_save_preset, self.btn_del_preset, self.btn_reset):
            row2.addWidget(w)
        row2.addStretch()
        outer.addLayout(row2)
        return outer

    @staticmethod
    def _range_edits(ph_lo: str = "von", ph_hi: str = "bis", width: int = 90) -> tuple[QLineEdit, QLineEdit]:
        lo, hi = QLineEdit(), QLineEdit()
        for e, ph in ((lo, ph_lo), (hi, ph_hi)):
            e.setPlaceholderText(ph)
            e.setMaximumWidth(width)
            e.setClearButtonEnabled(True)
        return lo, hi

    def _build_filters(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)

        # --- Linienlisten ---
        g = QGroupBox("Linien")
        gl = QGridLayout(g)
        self.list_checks: dict[str, QCheckBox] = {}
        for i, key in enumerate(LISTS):
            cb = QCheckBox()
            self.list_checks[key] = cb
            gl.addWidget(cb, i % 6, i // 6)
        self._label_lists()
        r = 6
        gl.addWidget(QLabel("β-Energie:"), r, 0)
        self.beta_energy = QComboBox()
        self.beta_energy.addItem("Endpunkt Eβ,max", "endpoint")
        self.beta_energy.addItem("Mittelenergie Ē", "mean")
        gl.addWidget(self.beta_energy, r, 1)
        self.int_lo, self.int_hi = self._range_edits("min. %", "max. %", 70)
        for e in (self.int_lo, self.int_hi):
            e.setToolTip("Intensität in % je Zerfall (Linien ohne bekannte Intensität bleiben, außer sie werden "
                         "ausgeblendet)")
        gl.addWidget(QLabel("Intensität %:"), r + 1, 0)
        ib = QHBoxLayout()
        ib.addWidget(self.int_lo)
        ib.addWidget(self.int_hi)
        gl.addLayout(ib, r + 1, 1)
        self.hide_unknown = QCheckBox("Linien ohne Intensität ausblenden")
        gl.addWidget(self.hide_unknown, r + 2, 0, 1, 2)
        gl.addWidget(QLabel("max. ΔE keV:"), r + 3, 0)
        self.max_unc = QLineEdit()
        self.max_unc.setPlaceholderText("z. B. 0.1")
        self.max_unc.setMaximumWidth(90)
        self.max_unc.setToolTip("Linien mit größerer Energieunsicherheit weglassen (unbekannte bleiben)")
        gl.addWidget(self.max_unc, r + 3, 1)
        h.addWidget(g)

        # --- Kern ---
        g = QGroupBox("Kern")
        gl = QGridLayout(g)
        self.hl_lo, self.hl_hi = self._range_edits("von, z. B. 1 h", "bis, z. B. 1e9 a", 120)
        self.a_lo, self.a_hi = self._range_edits()
        self.z_lo, self.z_hi = self._range_edits("von (Zahl/Co)", "bis")
        self.n_lo, self.n_hi = self._range_edits()
        for i, (label, lo, hi, tip) in enumerate((
                ("T½:", self.hl_lo, self.hl_hi, "Halbwertszeit mit Einheit (s, min, h, d, a), auch „∞“; stabile "
                 "Kerne gelten als ∞. Achtung: kurzlebige Folgeprodukte fallen mit einer Untergrenze weg."),
                ("A:", self.a_lo, self.a_hi, "Massenzahl"),
                ("Z:", self.z_lo, self.z_hi, "Protonenzahl oder Elementsymbol (Co, U …)"),
                ("N:", self.n_lo, self.n_hi, "Neutronenzahl"))):
            lab = QLabel(label)
            for x in (lab, lo, hi):
                x.setToolTip(tip)
            gl.addWidget(lab, i, 0)
            gl.addWidget(lo, i, 1)
            gl.addWidget(hi, i, 2)
        self.hl_parents = QCheckBox("mit Mutternukliden")
        self.hl_parents.setToolTip(
            "T½-Filter mit der längsten Halbwertszeit der Mutternuklide (Zweige ab 0,01 %): kurzlebige "
            "Kettenglieder wie Tl-208 (3 min) oder Pa-234m (1,2 min) zählen mit Th-232 bzw. U-238 und bleiben "
            "stehen, kurzlebige Nuklide ohne langlebige Mutter wie Cl-40 fallen weg.")
        gl.addWidget(self.hl_parents, 0, 3)
        self.state = QComboBox()
        for k, t in STATES.items():
            self.state.addItem(t, k)
        gl.addWidget(self.state, 4, 0, 1, 3)
        dl = QHBoxLayout()
        dl.addWidget(QLabel("Zerfall:"))
        self.decay_checks: dict[str, QCheckBox] = {}
        for c in DECAY_CATEGORIES:
            cb = QCheckBox(c)
            cb.setToolTip(f"Nur Nuklide mit Zerfallsart {c} (mehrere angehakt: eine davon genügt; keine: alle)")
            self.decay_checks[c] = cb
            dl.addWidget(cb)
        dl.addStretch()
        gl.addLayout(dl, 5, 0, 1, 3)
        self.user_only = QCheckBox("nur eigene Einträge (Ergänzungsdatenbank)")
        self.user_only.setEnabled(self.db.user is not None)
        gl.addWidget(self.user_only, 6, 0, 1, 3)
        h.addWidget(g)

        # --- Gruppe ---
        g = QGroupBox("Nuklidgruppe")
        gl = QVBoxLayout(g)
        self.group = QComboBox()
        self.group.addItem("(keine)", GROUP_NONE)
        for name in GROUPS:
            self.group.addItem(name, name)
        self.group.addItem("Zerfallskette ab Nuklid …", GROUP_CHAIN)
        self.group.addItem("Eigene Liste …", GROUP_OWN)
        gl.addWidget(self.group)
        self.group_exclude = QComboBox()
        self.group_exclude.addItem("nur diese Nuklide", False)
        self.group_exclude.addItem("diese Nuklide ausschließen", True)
        gl.addWidget(self.group_exclude)
        self.group_root = QLineEdit()
        self.group_root.setPlaceholderText("Mutternuklid, z. B. Ra-226")
        gl.addWidget(self.group_root)
        self.group_list = QPlainTextEdit()
        self.group_list.setPlaceholderText("Nuklide, getrennt durch Komma, Leerzeichen oder Zeilen\n"
                                           "z. B. Cs-137, Co-60, K-40   # Kommentar")
        self.group_list.setMaximumHeight(80)
        gl.addWidget(self.group_list)
        self.btn_load_list = QPushButton("Liste laden …")
        self.btn_load_list.setToolTip("Textdatei mit Nuklidnamen (z. B. Bibliothek eines Auswerteprogramms)")
        self.btn_load_list.clicked.connect(self.load_nuclide_list)
        gl.addWidget(self.btn_load_list)
        self.group_info = QLabel()
        self.group_info.setWordWrap(True)
        gl.addWidget(self.group_info)
        gl.addStretch()
        h.addWidget(g)

        # --- weitere Größen ---
        g = QGroupBox("Weitere Eigenschaften")
        self.extra_box = QVBoxLayout(g)
        b = QPushButton("+ Eigenschaft")
        b.setToolTip("Bereich für eine beliebige Größe des Kerns (alle Größen aus dem Plot-Tab, auch Ausdrücke wie "
                     "q_alpha_kev/1000)")
        b.clicked.connect(lambda: self.add_extra_row())
        self.extra_box.addWidget(b)
        self.extra_box.addStretch()
        h.addWidget(g, 1)
        return w

    def _label_lists(self) -> None:
        for key, cb in self.list_checks.items():
            n = self.searcher.count(key)
            cb.setText(LISTS[key] + (" – leer" if n == 0 else ""))
            cb.setToolTip(self._list_tooltip(key, n))

    def _list_tooltip(self, key: str, n: int) -> str:
        tips = {
            "gamma": "Gammalinien der Zerfälle (bevorzugte Quelle je Nuklid)",
            "xray": "Röntgenlinien (K, L) der Zerfälle",
            "annihilation": "511-keV-Linie je β⁺-Strahler; meist reicht die Sonderlinie „annihilation“",
            "special": "Feste Linien ohne Nuklid: 511 keV, 1022 keV, Pb-Röntgen … (nur ohne Kern-/Gruppenfilter)",
            "escape": "Single-/Double-Escape-Peaks der Gammalinien über 1022 keV",
            "alpha": "α-Energien", "beta-": "β⁻-Zweige", "beta+": "β⁺-Zweige",
            "ce": "Konversionselektronen", "auger": "Auger-Elektronen",
            "prompt": "Prompt-Gammas aus Neutroneneinfang – keine Zerfallslinien, immer gekennzeichnet",
            "activation": "Zerfallslinien von Aktivierungsprodukten mit σ/k0 bezogen auf das Target (NAA)",
        }
        t = f"{tips.get(key, key)}\n{format(n, ',').replace(',', '.')} Linien in dieser Datenbank"
        if n == 0 and key in SEPARATE_LISTS:
            fname = "prompt_gamma.json" if key == "prompt" else "activation_gamma.json"
            where = self.db.overlay_location or "Ordner der Ergänzungsdatenbank"
            t += (f"\nDie mitgelieferte Datenbank enthält keine solchen Linien (Lizenz). Eigene Linien: Datei "
                  f"{fname} im Ordner {where} anlegen (Format siehe Handbuch) oder eine lokale Datenbank "
                  "mit nucdb build … --local verwenden.")
        return t

    def _build_result_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(QLabel("Ansicht:"))
        self.view_mode = QComboBox()
        self.view_mode.addItem("Liste", 0)
        self.view_mode.addItem("nach Nuklid (mit Gegenprobe)", 1)
        self.view_mode.currentIndexChanged.connect(self._show_results)
        row.addWidget(self.view_mode)
        row.addWidget(QLabel("Gegenprobe:"))
        self.others = IntegerSpinBox()
        self.others.setRange(0, 30)
        self.others.setValue(5)
        self.others.setSuffix(" Linien")
        self.others.setToolTip("Je Nuklid die stärksten weiteren Linien zeigen, die man zusätzlich sehen müsste")
        self.others.valueChanged.connect(self._show_results)
        row.addWidget(self.others)
        self.level_checks: dict[str, QCheckBox] = {}
        for key, text, tip in (
                ("transition", "Übergang", "Spalte „Übergang“: Start- und Endniveau der Gammalinie in keV"),
                ("cascade", "Kaskade", "Spalte „Kaskade“: Linien, die mit dieser in Kaskade stehen (gemeinsames "
                                       "Niveau), dazu die Lage des möglichen Summenpeaks Σ")):
            cb = QCheckBox(text)
            cb.setProperty("tip", tip)
            cb.toggled.connect(lambda on, k=key: self._level_column_toggled(k, on))
            self.level_checks[key] = cb
            row.addWidget(cb)
        self.count_label = QLabel()
        row.addWidget(self.count_label)
        row.addStretch()
        self.btn_copy = QPushButton("Kopieren")
        self.btn_copy.setToolTip("Ergebnis als Tabelle (Tabulator-getrennt) in die Zwischenablage")
        self.btn_copy.clicked.connect(self.copy_results)
        self.btn_csv = QPushButton("CSV …")
        self.btn_csv.setToolTip("Ergebnis als CSV-Datei speichern (Semikolon, UTF-8)")
        self.btn_csv.clicked.connect(lambda: self.export_csv())
        self.btn_mark = QPushButton("In Nuklidkarte markieren")
        self.btn_mark.setToolTip("Alle gefundenen Nuklide in der eigenen Nuklidkarte markieren (Magenta); "
                                 "ohne Treffer: Markierungen entfernen")
        self.btn_mark.clicked.connect(lambda: self.mark_requested.emit(self.result_nuclides()))
        for b in (self.btn_copy, self.btn_csv, self.btn_mark):
            row.addWidget(b)
        return row

    def _nuc(self, h: Hit):
        return self.db._nuclide_map().get(h.nuclide or "")

    def _build_results(self) -> None:
        nuc = self._nuc
        cols = [
            Column("Peak keV", lambda h: _g(h.query_kev), lambda h: h.query_kev, align_right=True),
            Column("erwartet keV", lambda h: _g(h.energy_kev), lambda h: h.energy_kev, align_right=True),
            Column("Δ keV", lambda h: f"{h.delta_kev:+.3f}", lambda h: abs(h.delta_kev), align_right=True),
            Column("Nuklid", hit_nuclide_text),
            Column("Liste", lambda h: LISTS.get(h.list_key, h.list_key)),
            Column("Art", hit_kind_text),
            Column("Intensität %", lambda h: _pct(h.intensity), lambda h: h.intensity or -1.0, align_right=True),
            Column("σ b", lambda h: _g(getattr(h.line, "sigma_partial_b", None), 4),
                   lambda h: getattr(h.line, "sigma_partial_b", None) or -1.0, align_right=True),
            Column("T½", lambda h: (nuc(h).format_half_life(decimal_comma=i18n.comma()) if nuc(h) else ""),
                   lambda h: (nuc(h).half_life_s if nuc(h) and nuc(h).half_life_s is not None else -1.0)),
            Column("Peaks erklärt", lambda h: str(h.peaks_explained), lambda h: h.peaks_explained, align_right=True),
            Column("Bewertung", lambda h: f"{h.score:.3g}", lambda h: h.score, align_right=True),
            Column("Quelle", lambda h: h.line.source),
            Column("Herkunft", lambda h: "eigen" if getattr(h.line, "user", False) else "zentral"),
            Column(self.LEVEL_COLUMNS["transition"], lambda h: transition_text(self.searcher.placement(h.line)),
                   lambda h: (p.start_level_kev if (p := self.searcher.placement(h.line)) and p.placed else -1.0),
                   tooltip=lambda h: self._transition_tip(h)),
            Column(self.LEVEL_COLUMNS["cascade"], lambda h: self.searcher.cascade_text(h.line),
                   tooltip=lambda h: self._cascade_tip(h)),
        ]
        self.columns = cols
        self.view, self.model, self.proxy = make_table(cols, self)
        self.view.doubleClicked.connect(lambda _i: self._activate(selected_row(self.view)))
        self.view.selectionModel().selectionChanged.connect(lambda *_a: self._selected(selected_row(self.view)))
        self.stack.addWidget(self.view)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Nuklid / Linie", "Energie keV", "Δ keV", "Liste / Art", "Intensität %",
                                   "Bewertung", "T½"])
        self.tree.setAlternatingRowColors(True)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._activate_name(it.data(0, ROW_ROLE)))
        self.tree.currentItemChanged.connect(lambda it, _p: self._select_name(it.data(0, ROW_ROLE) if it else None))
        self.stack.addWidget(self.tree)
        self.model.modelReset.connect(self.current_changed)
        self.tree.currentItemChanged.connect(lambda *_a: self.current_changed.emit())
        self.view.selectionModel().selectionChanged.connect(lambda *_a: self.current_changed.emit())
        self.stack.currentChanged.connect(lambda _i: self.current_changed.emit())
        for w in (self.view, self.tree):
            w.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            w.customContextMenuRequested.connect(lambda pos, w=w: self._context(w, pos))

    # --- Niveaus und Kaskaden -----------------------------------------------------------------
    def _init_level_columns(self) -> None:
        """Spalten „Übergang“ und „Kaskade“: einzeln abschaltbar, anfangs aus, Zustand wird gemerkt."""
        have = self.db.has_placements()
        for key, cb in self.level_checks.items():
            cb.blockSignals(True)
            cb.setEnabled(have)
            cb.setChecked(have and self.settings().value(self.SETTINGS_LEVELS[key], False, type=bool))
            cb.blockSignals(False)
            cb.setToolTip(cb.property("tip") if have else
                          "Braucht die Niveauzuordnung der Gammalinien. Sie steht nur in lokalen Datenbanken: "
                          "nucdb build db-local --src db-source --local")
            self._set_level_column(key, cb.isChecked())

    def _set_level_column(self, key: str, on: bool) -> None:
        header = self.LEVEL_COLUMNS[key]
        col = next(i for i, c in enumerate(self.columns) if c.header == header)
        self.view.setColumnHidden(col, not on)
        if on:
            self.view.resizeColumnToContents(col)

    def _level_column_toggled(self, key: str, on: bool) -> None:
        self.settings().setValue(self.SETTINGS_LEVELS[key], on)
        self._set_level_column(key, on)

    def level_columns_shown(self) -> dict[str, bool]:
        return {k: not self.view.isColumnHidden(next(i for i, c in enumerate(self.columns) if c.header == h))
                for k, h in self.LEVEL_COLUMNS.items()}

    def _transition_tip(self, h: Hit) -> str | None:
        p = self.searcher.placement(h.line)
        if p is None:
            return None
        how = {"exact": "laut Quelle", "energy": "über die Energie zugeordnet",
               "energy_intensity": "über Energie und Intensität zugeordnet"}.get(p.match, p.match)
        if p.ambiguous:
            opts = "\n".join(f"  {a:.2f} → {b:.2f} keV" for a, b in p.candidates)
            return f"Mehrere Übergänge passen, keiner wird geraten:\n{opts}"
        return (f"{p.daughter or ''}: Niveau {p.start_level_kev:.3f} → {p.end_level_kev:.3f} keV ({how}, "
                f"Quelle {p.source})").strip()

    def _cascade_tip(self, h: Hit) -> str | None:
        parts = self.searcher.cascade(h.line)
        if not parts:
            return None
        rows = [f"{'vorher' if c.position == 'before' else 'nachher'}: {c.line.energy_kev:.2f} keV "
                f"({_pct(c.line.intensity) or '?'} %), Niveau {c.start_level_kev:.1f} → {c.end_level_kev:.1f}, "
                f"Summenpeak {c.sum_kev:.1f} keV" for c in parts]
        return "Kaskadenpartner (gemeinsames Niveau):\n" + "\n".join(rows)

    def _connect_changes(self) -> None:
        for e in (self.energy, self.tol, self.fwhm, self.int_lo, self.int_hi, self.max_unc, self.hl_lo, self.hl_hi,
                  self.a_lo, self.a_hi, self.z_lo, self.z_hi, self.n_lo, self.n_hi, self.group_root):
            e.textChanged.connect(self._changed)
        for c in (self.mode, self.tol_unit, self.beta_energy, self.state, self.group, self.group_exclude):
            c.currentIndexChanged.connect(self._changed)
        for cb in (*self.list_checks.values(), *self.decay_checks.values(), self.hide_unknown, self.user_only,
                   self.hl_parents):
            cb.toggled.connect(self._changed)
        self.group_list.textChanged.connect(self._changed)

    # ------------------------------------------------------------------------------------
    # Zusatzzeilen „Weitere Eigenschaften“
    # ------------------------------------------------------------------------------------
    def _all_fields(self) -> dict[str, Any]:
        if self._fields is None:
            from ..plotting.data import fields
            formulas: Any = ()
            try:
                from ..plotting.store import PlotStore
                formulas = PlotStore().formulas
            except Exception:      # noqa: BLE001 – eigene Formeln sind optional
                pass
            self._fields = fields(self.db, formulas)
        return self._fields

    def add_extra_row(self, key: str | None = None, lo: str = "", hi: str = "") -> None:
        from .field_combo import FieldCombo
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(0, 0, 0, 0)
        combo = FieldCombo("(Größe wählen)")
        combo.set_fields(self._all_fields().values())
        combo.setMinimumWidth(200)
        if key and not combo.set_key(key):
            combo.add_expression(key)
        e_lo, e_hi = self._range_edits()
        e_lo.setText(lo)
        e_hi.setText(hi)
        rm = QToolButton()
        rm.setText("✕")
        rm.setToolTip("Eigenschaft entfernen")
        for w in (combo, e_lo, e_hi, rm):
            hl.addWidget(w)
        entry = (row, combo, e_lo, e_hi)
        self._extra_rows.append(entry)
        self.extra_box.insertWidget(self.extra_box.count() - 2, row)

        def expr(text: str) -> None:
            from ..plotting.data import formula_field
            try:
                formula_field(text, self._all_fields())
            except Exception as ex:      # noqa: BLE001
                self.message.emit(f"Ausdruck {text!r}: {ex}", 8000)
                return
            combo.add_expression(text)
        combo.expression_entered.connect(expr)
        combo.currentIndexChanged.connect(self._changed)
        e_lo.textChanged.connect(self._changed)
        e_hi.textChanged.connect(self._changed)
        rm.clicked.connect(lambda: self.remove_extra_row(entry))
        self._changed()

    def remove_extra_row(self, entry) -> None:
        if entry in self._extra_rows:
            self._extra_rows.remove(entry)
            entry[0].setParent(None)
            entry[0].deleteLater()
            self._changed()

    def _clear_extra(self) -> None:
        for entry in list(self._extra_rows):
            entry[0].setParent(None)
            entry[0].deleteLater()
        self._extra_rows.clear()

    # ------------------------------------------------------------------------------------
    # Eingaben lesen
    # ------------------------------------------------------------------------------------
    @staticmethod
    def _mark(edit: QLineEdit, ok: bool) -> None:
        edit.setStyleSheet("" if ok else invalid_style())

    def _parse(self, edit: QLineEdit, func, errors: list[str], what: str):
        t = edit.text().strip()
        if not t:
            self._mark(edit, True)
            return None
        try:
            v = func(t)
        except (ValueError, KeyError) as ex:
            self._mark(edit, False)
            errors.append(f"{what}: {ex}")
            return None
        self._mark(edit, True)
        return v

    @staticmethod
    def _energy_value(t: str) -> float:
        return units.parse_quantity(t, "energy", default_unit="keV").value

    @staticmethod
    def _number(t: str) -> float:
        return units.parse_number(t)[0]

    @staticmethod
    def _int(t: str) -> int:
        v = units.parse_number(t)[0]
        if v != int(v):
            raise ValueError(f"keine ganze Zahl: {t}")
        return int(v)

    @staticmethod
    def _z(t: str) -> int:
        try:
            return PeakTab._int(t)
        except ValueError:
            return elements.z_of(t)

    @staticmethod
    def _half_life(t: str) -> float:
        if t.strip().casefold() in ("∞", "inf", "stabil", "stable"):
            return math.inf
        return units.parse_quantity(t, "half_life").value

    def _group_nuclides(self) -> frozenset[str] | None:
        key = self.group.currentData()
        if key == GROUP_NONE:
            self.group_info.setText("")
            return None
        if key == GROUP_CHAIN:
            root = self.group_root.text().strip()
            if not root:
                self.group_info.setText("Mutternuklid eingeben")
                self._mark(self.group_root, True)
                return None
            s = self.searcher.chain_nuclides(root)
            self._mark(self.group_root, bool(s))
            self.group_info.setText(f"{len(s)} Nuklide in der Kette" if s else "Unbekanntes Nuklid")
            return s or None
        if key == GROUP_OWN:
            lst = parse_nuclide_list(self.group_list.toPlainText())
            unknown = [n for n in lst if not self.db.has_nuclide(n)]
            s = frozenset(lst)
            info = f"{len(s)} Nuklide"
            if unknown:
                info += ", unbekannt: " + ", ".join(unknown[:5]) + (" …" if len(unknown) > 5 else "")
            self.group_info.setText(info)
            return s or None
        s = self.searcher.group(key)
        self.group_info.setText(f"{sum(1 for n in s if self.db.has_nuclide(n))} Nuklide in der Datenbank")
        return s

    def build_query(self) -> tuple[list[tuple[float, float]], Query] | None:
        """Formular → (Paare (Energie, Toleranz) in keV, Query); None ohne gültige Energie."""
        errors: list[str] = []
        mode = self.mode.currentData()
        texts = parse_energies(self.energy.text())
        if mode == "range":
            texts = texts[:1]
        energies: list[float] = []
        for t in texts:
            try:
                energies.append(self._energy_value(t))
            except ValueError as ex:
                errors.append(f"Energie {t!r}: {ex}")
        self._mark(self.energy, not errors)
        if not energies:
            if errors:
                self.message.emit("; ".join(errors), 8000)
            return None
        tol_text = self.tol.text().strip()
        tol_unit = self.tol_unit.currentData()
        try:
            if mode == "range":
                pairs = [(energies[0], self._energy_value(tol_text))]
            elif tol_text.casefold() in ("", "∞", "inf") and mode in ("plus", "minus"):
                pairs = [(e, math.inf) for e in energies]
            else:
                v = self._energy_value(tol_text or "1") if tol_unit == "keV" else self._number(tol_text or "1")
                if v < 0:
                    raise ValueError("Toleranz muss ≥ 0 sein")
                if tol_unit == "%":
                    pairs = [(e, abs(e) * v / 100.0) for e in energies]
                elif tol_unit == "fwhm":
                    fw = self._parse(self.fwhm, self._energy_value, errors, "FWHM")
                    if fw is None and not self.fwhm.text().strip():
                        fw = 2.0                    # leeres Feld: Vorgabe
                    if fw is None or fw <= 0:
                        self._mark(self.fwhm, False)
                        raise ValueError("FWHM muss größer als 0 sein")
                    pairs = [(e, v * fw) for e in energies]
                else:
                    pairs = [(e, v) for e in energies]
            self._mark(self.tol, True)
        except ValueError as ex:
            self._mark(self.tol, False)
            self.message.emit(f"Toleranz: {ex}", 8000)
            return None
        il = self._parse(self.int_lo, self._number, errors, "Intensität")
        ih = self._parse(self.int_hi, self._number, errors, "Intensität")
        extra = []
        if self._extra_rows:
            from ..plotting.data import resolve_field
        for _row, combo, lo, hi in self._extra_rows:
            key = combo.currentData()
            if not key:
                continue
            try:
                f = resolve_field(self._all_fields(), key)
            except KeyError as ex:
                errors.append(str(ex))
                continue
            if f.categorical:
                if lo.text().strip():
                    extra.append((f, lo.text().strip(), None))
                continue
            conv = self._half_life if (f.key.endswith("_s") or f.unit == "s") else self._number
            a = self._parse(lo, conv, errors, f.label)
            b = self._parse(hi, conv, errors, f.label)
            if a is not None or b is not None:
                extra.append((f, a, b))
        q = Query(
            energies=[e for e, _t in pairs], tol_kev=pairs[0][1], mode=mode,
            lists=frozenset(k for k, cb in self.list_checks.items() if cb.isChecked()),
            beta_energy=self.beta_energy.currentData(),
            min_intensity=None if il is None else il / 100.0, max_intensity=None if ih is None else ih / 100.0,
            hide_unknown_intensity=self.hide_unknown.isChecked(),
            max_energy_unc_kev=self._parse(self.max_unc, self._energy_value, errors, "ΔE"),
            half_life_s=(self._parse(self.hl_lo, self._half_life, errors, "T½"),
                         self._parse(self.hl_hi, self._half_life, errors, "T½")),
            half_life_parents=self.hl_parents.isChecked(),
            a=(self._parse(self.a_lo, self._int, errors, "A"), self._parse(self.a_hi, self._int, errors, "A")),
            z=(self._parse(self.z_lo, self._z, errors, "Z"), self._parse(self.z_hi, self._z, errors, "Z")),
            n=(self._parse(self.n_lo, self._int, errors, "N"), self._parse(self.n_hi, self._int, errors, "N")),
            state=self.state.currentData(),
            decay=frozenset(k for k, cb in self.decay_checks.items() if cb.isChecked()),
            user_only=self.user_only.isChecked(),
            group_nuclides=self._group_nuclides(), group_exclude=bool(self.group_exclude.currentData()),
            extra=tuple(extra))
        if errors:
            self.message.emit("Ignoriert: " + "; ".join(errors), 8000)
        return pairs, q

    # ------------------------------------------------------------------------------------
    # Suche
    # ------------------------------------------------------------------------------------
    def _changed(self, *_a) -> None:
        if self._loading:
            return
        self._update_visibility()
        if self.live.isChecked() and self.energy.text().strip():
            self._timer.start()

    def search(self) -> None:
        self._timer.stop()
        built = self.build_query()
        if built is None:
            return
        pairs, q = built
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            hits: list[Hit] = []
            for e, tol in pairs:          # Toleranz kann je Energie verschieden sein (%)
                hits.extend(self.searcher.search(replace(q, energies=[e], tol_kev=tol)))
            self.hits = rank(hits)
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.query = q
        self._show_results()
        self._save_last()
        if q.mode == "range":
            lo, hi = q.window(q.energies[0])
            where = f"{lo:g} – {hi:g} keV"
        else:
            sym = {"both": "±", "plus": "+", "minus": "−"}[q.mode]
            where = ", ".join(f"{e:g} {sym} {t:.3g} keV" for e, t in pairs)
        self.message.emit(f"{len(self.hits)} Treffer bei {where}", 8000)

    def _show_results(self, *_a) -> None:
        mode = self.view_mode.currentData() or 0
        self.stack.setCurrentIndex(mode)
        nucs = {h.nuclide for h in self.hits if h.nuclide}
        self.count_label.setText(f"{len(self.hits)} Treffer, {len(nucs)} Nuklide" if self.query else "")
        if mode == 0:
            self.model.set_rows(self.hits)
            self.view.resizeColumnsToContents()
        else:
            self._fill_tree()

    def _fill_tree(self) -> None:
        self.tree.clear()
        if self.query is None:
            return
        nmap = self.db._nuclide_map()
        npeaks = len({h.query_kev for h in self.hits}) or 1
        grey = self.palette().placeholderText()
        for s in self.searcher.summarize(self.hits, self.query, others=self.others.value()):
            n = nmap.get(s.nuclide)
            name = s.nuclide if n else None
            top = QTreeWidgetItem([s.nuclide if s.nuclide != "—" else "— (Sonderlinien)", "", "",
                                   f"{s.peaks_explained}/{npeaks} Peaks", "", f"{s.score:.3g}",
                                   n.format_half_life(decimal_comma=i18n.comma()) if n else ""])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setData(0, ROW_ROLE, name)
            for h in s.hits:
                label = f"bei {h.query_kev:g} keV"
                if h.nuclide is None or h.separate:
                    label += f": {hit_nuclide_text(h)}"
                it = QTreeWidgetItem([label, _g(h.energy_kev), f"{h.delta_kev:+.3f}",
                                      f"{LISTS.get(h.list_key, h.list_key)} · {hit_kind_text(h)}",
                                      _pct(h.intensity), f"{h.score:.3g}", ""])
                it.setData(0, ROW_ROLE, name)
                top.addChild(it)
            if s.others:
                grp = QTreeWidgetItem(["weitere starke Linien (Gegenprobe)"] + [""] * (TREE_COLS - 1))
                grp.setForeground(0, grey)
                grp.setData(0, ROW_ROLE, name)
                for key, x in s.others:
                    st = strength(x)
                    inten = (_pct(x.intensity) if getattr(x, "intensity", None) is not None
                             else ("" if st < 0 else f"σ {st:.3g} b"))
                    it = QTreeWidgetItem(["", _g(energy_of(x, key, self.query.beta_energy)), "",
                                          LISTS.get(key, key), inten, "", ""])
                    it.setData(0, ROW_ROLE, name)
                    for c in range(TREE_COLS):
                        it.setForeground(c, grey)
                    grp.addChild(it)
                top.addChild(grp)
            self.tree.addTopLevelItem(top)
            if s.peaks_explained > 1 or self.tree.topLevelItemCount() <= 3:
                top.setExpanded(True)
                if s.others:
                    top.child(top.childCount() - 1).setExpanded(True)
        for c in range(TREE_COLS):
            self.tree.resizeColumnToContents(c)

    def result_nuclides(self) -> list[str]:
        """Gefundene Nuklide (ohne Sonderlinien), beste zuerst."""
        seen: dict[str, None] = {}
        for h in self.hits:
            if h.nuclide and self.db.has_nuclide(h.nuclide):
                seen.setdefault(h.nuclide)
        return list(seen)

    def current_hit(self) -> Hit | None:
        """Gewählter Treffer in der Listenansicht (in der Baumansicht ``None``)."""
        return selected_row(self.view) if self.stack.currentIndex() == 0 else None

    def current_nuclide(self) -> str | None:
        """Nuklid der gewählten Zeile in der sichtbaren Ansicht (Sonderlinien haben keines)."""
        if self.stack.currentIndex() == 0:
            h = selected_row(self.view)
            name = h.nuclide if h is not None else None
        else:
            it = self.tree.currentItem()
            name = it.data(0, ROW_ROLE) if it is not None else None
        return name if name and self.db.has_nuclide(name) else None

    def _context(self, w: QWidget, pos: QPoint) -> None:
        idx = w.indexAt(pos)
        if not idx.isValid():
            return
        if w is self.view:
            w.selectRow(idx.row())
        else:
            w.setCurrentIndex(idx)
        if name := self.current_nuclide():
            self.context_requested.emit(name, w.viewport().mapToGlobal(pos))

    def _activate(self, h: Hit | None) -> None:
        if h is not None:
            self._activate_name(h.nuclide)

    def _activate_name(self, name: str | None) -> None:
        if name and self.db.has_nuclide(name):
            self.nuclide_activated.emit(name)

    def _selected(self, h: Hit | None) -> None:
        if h is not None:
            self._select_name(h.nuclide)

    def _select_name(self, name: str | None) -> None:
        if name and self.db.has_nuclide(name):
            self.nuclide_selected.emit(name)

    # ------------------------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------------------------
    def table_rows(self) -> list[list[str]]:
        """Listenansicht als Kopfzeile + Zeilen (in der angezeigten Sortierung)."""
        cols = [c for i, c in enumerate(self.columns) if not self.view.isColumnHidden(i)]   # nur sichtbare Spalten
        rows = [[c.header for c in cols]]
        for r in range(self.proxy.rowCount()):
            h = self.proxy.index(r, 0).data(ROW_ROLE)
            rows.append(["" if (v := c.text(h)) is None else str(v) for c in cols])
        return rows

    def tree_rows(self) -> list[list[str]]:
        rows = [[self.tree.headerItem().text(c) for c in range(TREE_COLS)]]

        def walk(it: QTreeWidgetItem, depth: int) -> None:
            rows.append(["  " * depth + it.text(0)] + [it.text(c) for c in range(1, TREE_COLS)])
            for i in range(it.childCount()):
                walk(it.child(i), depth + 1)
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i), 0)
        return rows

    def current_rows(self) -> list[list[str]]:
        return self.table_rows() if self.stack.currentIndex() == 0 else self.tree_rows()

    def copy_results(self) -> None:
        rows = self.current_rows()
        buf = io.StringIO()
        csv.writer(buf, delimiter="\t", lineterminator="\n").writerows(rows)
        QGuiApplication.clipboard().setText(buf.getvalue())
        self.message.emit(f"{len(rows) - 1} Zeilen kopiert", 5000)

    def export_csv(self, path: str | None = None) -> None:
        if path is None:
            start = str(Path(self._last_dir or Path.home()) / "peaksuche.csv")
            path = ask_save_path(self, "Ergebnis speichern", start, "CSV (*.csv)", (".csv", ".txt"))
            if path is None:
                return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                csv.writer(fh, delimiter=";").writerows(self.current_rows())
        except OSError as e:
            QMessageBox.warning(self, "Speichern fehlgeschlagen", f"{path}:\n{e.strerror or e}")
            return
        self._last_dir = str(Path(path).parent)
        self.message.emit(f"Gespeichert: {path}", 6000)

    def load_nuclide_list(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, "Nuklidliste laden", "", "Text (*.txt *.csv *.lst);;Alle (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as ex:
            QMessageBox.warning(self, "Nuklidliste", str(ex))
            return
        self.group.setCurrentIndex(self.group.findData(GROUP_OWN))
        self.group_list.setPlainText(text)

    # ------------------------------------------------------------------------------------
    # Zustand, Voreinstellungen
    # ------------------------------------------------------------------------------------
    def get_state(self) -> dict[str, Any]:
        return {
            "energy": self.energy.text(), "mode": self.mode.currentData(), "tol": self.tol.text(),
            "tol_unit": self.tol_unit.currentData(), "fwhm": self.fwhm.text(),
            "lists": [k for k, cb in self.list_checks.items() if cb.isChecked()],
            "beta_energy": self.beta_energy.currentData(),
            "int_lo": self.int_lo.text(), "int_hi": self.int_hi.text(), "hide_unknown": self.hide_unknown.isChecked(),
            "max_unc": self.max_unc.text(),
            "hl_lo": self.hl_lo.text(), "hl_hi": self.hl_hi.text(), "hl_parents": self.hl_parents.isChecked(),
            "a_lo": self.a_lo.text(), "a_hi": self.a_hi.text(),
            "z_lo": self.z_lo.text(), "z_hi": self.z_hi.text(), "n_lo": self.n_lo.text(), "n_hi": self.n_hi.text(),
            "state": self.state.currentData(),
            "decay": [k for k, cb in self.decay_checks.items() if cb.isChecked()],
            "user_only": self.user_only.isChecked(),
            "group": self.group.currentData(), "group_exclude": bool(self.group_exclude.currentData()),
            "group_root": self.group_root.text(), "group_list": self.group_list.toPlainText(),
            "extra": [[c.currentData(), lo.text(), hi.text()] for _r, c, lo, hi in self._extra_rows if c.currentData()],
            "view": self.view_mode.currentIndex(), "others": self.others.value(),
            "filters_visible": self.toggle.isChecked(), "live": self.live.isChecked(),
        }

    def set_state(self, state: dict[str, Any] | None) -> None:
        st = {**DEFAULT_STATE, **(state or {})}
        self._loading = True
        try:
            def combo(c: QComboBox, v) -> None:
                i = c.findData(v)
                c.setCurrentIndex(i if i >= 0 else 0)
            for name in ("energy", "tol", "fwhm", "int_lo", "int_hi", "max_unc", "hl_lo", "hl_hi", "a_lo", "a_hi",
                         "z_lo", "z_hi", "n_lo", "n_hi", "group_root"):
                getattr(self, name).setText(str(st.get(name) or ""))
            for name in ("mode", "tol_unit", "beta_energy", "state", "group", "group_exclude"):
                combo(getattr(self, name), st.get(name))
            for k, cb in self.list_checks.items():
                cb.setChecked(k in (st.get("lists") or []))
            for k, cb in self.decay_checks.items():
                cb.setChecked(k in (st.get("decay") or []))
            self.hide_unknown.setChecked(bool(st.get("hide_unknown")))
            self.hl_parents.setChecked(bool(st.get("hl_parents")))
            self.user_only.setChecked(bool(st.get("user_only")) and self.user_only.isEnabled())
            self.group_list.setPlainText(str(st.get("group_list") or ""))
            self._clear_extra()
            for item in st.get("extra") or []:
                if isinstance(item, (list, tuple)) and len(item) == 3 and item[0]:
                    self.add_extra_row(str(item[0]), str(item[1] or ""), str(item[2] or ""))
            self.view_mode.setCurrentIndex(int(st.get("view") or 0))
            self.others.setValue(int(st["others"]) if st.get("others") is not None else 5)
            if "filters_visible" in st:
                self.toggle.setChecked(bool(st["filters_visible"]))
            if "live" in st:
                self.live.setChecked(bool(st["live"]))
        finally:
            self._loading = False
        self._update_visibility()
        if self.live.isChecked() and self.energy.text().strip():
            self._timer.start()

    def show_lines(self, nuclides: list[str]) -> None:
        """Alle Linien dieser Nuklide: Filter „Eigene Liste“, Energie ab 0 keV ohne obere Grenze.

        Die übrigen Filter (Listen, Intensität …) bleiben, wie sie sind.
        """
        self.set_state({**self.get_state(), "energy": "0", "mode": "plus", "tol": "∞", "group": GROUP_OWN,
                        "group_exclude": False, "group_list": ", ".join(nuclides)})
        self.search()

    def reset_filters(self) -> None:
        keep = {k: v for k, v in self.get_state().items() if k in ("energy", "view", "filters_visible", "live")}
        self.set_state({**DEFAULT_STATE, **keep})
        self.preset.setCurrentIndex(0)
        self.message.emit("Filter zurückgesetzt", 4000)

    def _load_last(self) -> dict[str, Any]:
        try:
            d = json.loads(str(self.settings().value(self.SETTINGS_LAST, "") or "{}"))
        except ValueError:
            return {}
        return d if isinstance(d, dict) else {}

    def _save_last(self) -> None:
        self.settings().setValue(self.SETTINGS_LAST, json.dumps(self.get_state(), ensure_ascii=False))

    def presets(self) -> dict[str, dict]:
        try:
            d = json.loads(str(self.settings().value(self.SETTINGS_PRESETS, "") or "{}"))
        except ValueError:
            return {}
        return d if isinstance(d, dict) else {}

    def _reload_presets(self, select: str | None = None) -> None:
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem("(keine)", None)
        own = self.presets()
        for name in BUILTIN_PRESETS:
            self.preset.addItem(name, name)
        for name in sorted(own, key=str.casefold):
            if name not in BUILTIN_PRESETS:
                self.preset.addItem(name, name)
        i = self.preset.findData(select) if select else 0
        self.preset.setCurrentIndex(max(i, 0))
        self.preset.blockSignals(False)
        self._update_delete_button()

    def _update_delete_button(self) -> None:
        """Löschen nur für eigene Voreinstellungen (mitgelieferte bleiben)."""
        name = self.preset.currentData()
        self.btn_del_preset.setEnabled(name is not None and name in self.presets())

    def _preset_chosen(self, _i: int = 0) -> None:
        name = self.preset.currentData()
        self._update_delete_button()
        if name is not None:
            self.apply_preset(name)

    def apply_preset(self, name: str) -> None:
        own = self.presets()
        if name not in own and name in BUILTIN_PRESETS:
            cur = self.get_state()
            st = {**DEFAULT_STATE, **{k: cur[k] for k in _PRESET_KEEP if k in cur}, **BUILTIN_PRESETS[name]}
        else:
            st = dict(own.get(name) or {})
        if not st.get("energy"):                 # Voreinstellung ohne Energie: aktuelle Energie behalten
            st["energy"] = self.energy.text()
        self.set_state(st)
        self.message.emit(f"Voreinstellung „{name}“ geladen", 4000)

    def save_preset(self, name: str | None = None, *, include_energy: bool | None = None) -> None:
        if name is None:
            name, ok = QInputDialog.getText(self, "Voreinstellung speichern", "Name:",
                                            text=self.preset.currentData() or "")
            if not ok or not name.strip():
                return
            if include_energy is None and self.energy.text().strip():
                include_energy = QMessageBox.question(
                    self, "Voreinstellung", "Auch die eingegebene(n) Energie(n) speichern?") \
                    == QMessageBox.StandardButton.Yes
        name = name.strip()
        st = self.get_state()
        if not include_energy:
            st["energy"] = ""
        d = self.presets()
        d[name] = st
        self.settings().setValue(self.SETTINGS_PRESETS, json.dumps(d, ensure_ascii=False))
        self._reload_presets(name)
        self.message.emit(f"Voreinstellung „{name}“ gespeichert", 4000)

    def delete_preset(self, name: str | None = None) -> None:
        name = name or self.preset.currentData()
        if not name:
            return
        d = self.presets()
        d.pop(name, None)
        self.settings().setValue(self.SETTINGS_PRESETS, json.dumps(d, ensure_ascii=False))
        self._reload_presets()

    # ------------------------------------------------------------------------------------
    # Sichtbarkeit
    # ------------------------------------------------------------------------------------
    def _toggle_filters(self, on: bool) -> None:
        self.filters.setVisible(on)
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self._update_toggle_text()

    def active_filter_count(self) -> int:
        """Wie viele Einstellungen vom Standard abweichen (Anzeige am Knopf „Filter“)."""
        st, d = self.get_state(), DEFAULT_STATE
        keys = ("beta_energy", "int_lo", "int_hi", "hide_unknown", "max_unc", "hl_lo", "hl_hi", "a_lo", "a_hi",
                "z_lo", "z_hi", "n_lo", "n_hi", "state", "user_only", "group")
        # „mit Mutternukliden“ verändert nur einen gesetzten T½-Filter, zählt also nicht extra
        n = sum(1 for k in keys if st[k] != d[k])
        return n + bool(st["decay"]) + len(st["extra"]) + (set(st["lists"]) != set(d["lists"]))

    def _update_toggle_text(self) -> None:
        n = self.active_filter_count()
        self.toggle.setText(f"Filter ({n} aktiv)" if n else "Filter")

    def _update_visibility(self) -> None:
        rng = self.mode.currentData() == "range"
        self.energy_label.setText("von:" if rng else "Energie(n):")
        self.tol_label.setText("bis:" if rng else "Toleranz:")
        self.tol_unit.setVisible(not rng)
        fw = not rng and self.tol_unit.currentData() == "fwhm"
        self.fwhm_label.setVisible(fw)
        self.fwhm.setVisible(fw)
        g = self.group.currentData()
        self.group_exclude.setEnabled(g != GROUP_NONE)
        self.group_root.setVisible(g == GROUP_CHAIN)
        self.group_list.setVisible(g == GROUP_OWN)
        self.btn_load_list.setVisible(g == GROUP_OWN)
        self.beta_energy.setEnabled(self.list_checks["beta-"].isChecked() or self.list_checks["beta+"].isChecked())
        self._group_nuclides()
        self._update_toggle_text()

    # ------------------------------------------------------------------------------------
    def reset(self) -> None:
        """Nach dem Neuladen der Datenbank: Listen neu aufbauen, Suche wiederholen."""
        self.searcher.reset()
        self._fields = None
        self._label_lists()
        self._init_level_columns()
        if self.query is not None:
            self.search()
