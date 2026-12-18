"""Hilfe im Editor: Kurzanleitung, Verweis auf die Dokumentation, Über-Fenster. Alles ohne Netz nutzbar."""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

from .. import __version__
from ..db import NucDB

PROJECT_URL = "https://github.com/symbio-n0mad/NucDB"

QUICK_GUIDE = """
<h2>Kurzanleitung</h2>
<h3>Nuklid nachsehen</h3>
<p>Im Tab <b>Nuklide</b> oben links tippen: <code>Co-60</code>, <code>60Co</code>, <code>Cobalt</code>,
<code>Z=27</code> oder <code>A=60</code>. Rechts stehen Werte, Zerfallswege und Strahlung, jeweils mit Quelle.
Ein Doppelklick auf einen Zerfallsweg öffnet die Tochter. Mit <i>Ansicht → Werte aller Quellen zeigen</i>
erscheinen auch die nicht bevorzugten Werte.</p>
<h3>Linie zuordnen</h3>
<p>Im Tab <b>Peak-Suche</b> eine oder mehrere Energien in keV eingeben, getrennt durch Semikolon. Nuklide, die
mehrere Peaks erklären, stehen oben. Ein Doppelklick öffnet das Nuklid. Mit einer lokalen Datenbank blenden die Häkchen
<i>Übergang</i> und <i>Kaskade</i> Start- und Endniveau der Linie sowie Kaskadenpartner mit Summenpeak ein.</p>
<h3>Zerfallsreihen</h3>
<p>Der Tab <b>Zerfallsreihen</b> zeigt die vier natürlichen Reihen und über <i>Kette ab …</i> jede andere Kette. Ein
Klick auf ein Nuklid hebt seine Wege hervor und zeigt rechts Anteil, Zerfallswege und Linien; Doppelklick öffnet es,
die Pfeiltasten folgen den Zerfallswegen. Cluster-Emission, Spaltung und 2β stehen als Marke an der Kachel.
<i>In Zerfallsreihe zeigen</i> gibt es auch per Rechtsklick in der Nuklidliste.</p>
<h3>Niveauschema</h3>
<p>Der Tab <b>Niveauschema</b> (nur mit lokaler Datenbank) zeigt die Niveaus eines Kerns mit ihren Übergängen. Für ein
zerfallendes Nuklid (z. B. Co-60) erscheint das Zerfallsschema: Mutter links oben, β-, EC- und α-Zweige, Intensitäten pro
Zerfall. Filter für Energie, Intensität, Spin/Parität, Multipolarität und T½ lassen sich als Voreinstellung speichern.
Klick hebt Wege hervor, Rechtsklick filtert auf ein Niveau oder auf Kaskaden durch eine Linie. Aus der Peak-Suche springt
<i>Linie … im Niveauschema</i> (Rechtsklick auf einen Treffer) direkt zur Linie. Mit EGAF (lokal) zeigt
<code>Fe-56(n,γ)</code> das Einfang-Niveauschema: Primärgammas vom Einfangzustand, Intensität pro eingefangenem Neutron.</p>
<h3>Vergleichen und darstellen</h3>
<p>Der Tab <b>Plots</b> trägt beliebige Größen gegeneinander auf. Ein Klick auf einen Punkt zeigt die Daten des
Nuklids.</p>
<h3>Im Netz nachschlagen</h3>
<p>Der Knopf <b>Nachschlagen</b> (Strg+L) öffnet das gewählte Nuklid im Browser, zum Beispiel in NuDat, als
ENSDF-Datenblatt oder in der LiveChart. Der Pfeil daneben zeigt alle Ziele, <i>Ziele verwalten …</i> ergänzt eigene.
Geht auch mit einem Rechtsklick auf ein Nuklid.</p>
<h3>Eigene Data Sheets (PDF)</h3>
<p>Im Menü <b>Nachschlagen</b> öffnet <i>Eigenes PDF für A = 60</i> ein eigenes Data Sheet zur Massenzahl des gewählten
Nuklids im PDF-Programm. Beim ersten Mal <i>PDF-Ordner festlegen …</i>: Die Massenzahl wird aus dem Dateinamen
(<code>A60</code>) oder dem Titel („Nuclear Data Sheets for A = 60“) erkannt, Unklares ordnet man in
<i>Eigene PDFs verwalten …</i> mit Doppelklick zu. Die Dateien bleiben, wo sie sind.</p>
<h3>Eigene Nuklidkarte</h3>
<p>Der orangefarbene Knopf (Strg+K) öffnet eine eigene Karte als Bild oder PDF. Nach dem Kalibrieren folgt sie dem
gewählten Nuklid.</p>
<h3>Eigene Werte eintragen</h3>
<p>Über das Menü <b>Bearbeiten</b> oder mit einem Rechtsklick in die Tabelle. Eigene Einträge sind blau, gelten für
alle Programme, die NucDB nutzen, und verändern die mitgelieferte Datenbank nicht. Der Tab
<b>Eigene Einträge</b> erscheint, sobald es welche gibt.</p>
<h3>Quellen ein- und ausschalten</h3>
<p>Im Tab <b>Quellen</b> das Häkchen entfernen. Darunter steht, was dann fehlt oder aus welcher anderen Quelle es
kommt. Die Einstellung gilt für alle Programme, die NucDB nutzen; abgeschaltete Quellen stehen gelb in der
Statusleiste.</p>
<h3>Tasten</h3>
<table cellpadding="3">
<tr><td>F1</td><td>diese Kurzanleitung</td></tr>
<tr><td>F2 oder Doppelklick</td><td>gewählten Wert bearbeiten</td></tr>
<tr><td>Entf</td><td>gewählten Eintrag entfernen (mit Rückfrage)</td></tr>
<tr><td>F5</td><td>neu laden</td></tr>
<tr><td>Strg+N</td><td>neues Nuklid</td></tr>
<tr><td>Strg+K</td><td>externe Nuklidkarte</td></tr>
<tr><td>Strg+L</td><td>gewähltes Nuklid im Browser nachschlagen</td></tr>
<tr><td>Strg+Q</td><td>beenden</td></tr>
</table>
<p>Mehr dazu: <i>Hilfe → Dokumentation</i>.</p>
"""


def local_docs() -> Path | None:
    """HTML-Doku neben dem Programm: im Programmpaket oder im Quellordner, sonst ``None``."""
    roots = [Path(sys._MEIPASS)] if hasattr(sys, "_MEIPASS") else []
    repo = Path(__file__).resolve().parents[3]
    if (repo / "pyproject.toml").is_file():
        roots.append(repo)
    return next((p for r in roots if (p := r / "docs" / "html" / "index.html").is_file()), None)


def online_docs() -> str:
    """Handbuch im Repository, passend zur installierten Version."""
    return f"{PROJECT_URL}/blob/v{__version__}/docs/HANDBUCH.md"


def about_html(db: NucDB) -> str:
    rows = [("Programm", __version__), ("Spezifikation", db.schema_version), ("Datenstand", db.data_version),
            ("Datenbank", str(db.location)), ("Eigene Einträge", str(db.overlay_location or "abgeschaltet"))]
    table = "".join(f"<tr><td>{k}:</td><td>{escape(str(v))}</td></tr>" for k, v in rows)
    sources = "".join(f"<li><b>{escape(s.key)}</b>: {escape(s.citation or s.get('title') or '')}"
                      + (" <i>(abgeschaltet)</i>" if s.key in db.disabled_sources else "") + "</li>"
                      for s in db.sources().values() if not s.user)
    return (f"<h2>NucDB-Editor</h2><table cellpadding='2'>{table}</table>"
            f"<p><a href='{PROJECT_URL}'>{PROJECT_URL}</a></p>"
            "<h3>Lizenz</h3><p>Programm: GPL-3.0-or-later. Daten: Der eigene Anteil von NucDB steht unter CC BY 4.0, "
            "für die übernommenen Werte gelten die Bedingungen der jeweiligen Quelle. Die Herausgeber der Quellen "
            "haben NucDB weder geprüft noch empfohlen.</p>"
            f"<h3>Quellen der geladenen Datenbank</h3><ul>{sources}</ul>")


class TextDialog(QDialog):
    """Fenster mit formatiertem Text; Verweise öffnen den Browser."""

    def __init__(self, title: str, html: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(680, 640)
        lay = QVBoxLayout(self)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setHtml(html)
        lay.addWidget(self.text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Schließen")
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
