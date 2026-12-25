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
<i>Übergang</i> und <i>Kaskade</i> Start- und Endniveau der Linie sowie Kaskadenpartner mit Summenpeak ein. Die
mitgelieferte Voreinstellung <i>Langlebige und Kettenglieder (T½ ≥ 1 h)</i> blendet kurzlebige Kandidaten ohne
langlebige Mutter aus (Cl-40 bei 1460,8 keV), Kettenglieder wie Tl-208 bleiben (<i>T½ mit Mutternukliden</i>).</p>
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
<code>Fe-56(n,γ)</code> das Einfang-Niveauschema: Primärgammas vom Einfangzustand, Intensität pro eingefangenem Neutron.
Stehen die Anteile an der Fütterung zu eng, blendet sie das Häkchen <i>Anteile an der Fütterung</i> aus (Werte im
Tooltip).</p>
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
<h3>Quellen selbst laden</h3>
<p>DDEP, EGAF und PGAA darf NucDB nicht mitliefern. Unter <i>Datei → Quellen selbst laden …</i> lassen sie sich nach
Annahme der Bedingungen für den eigenen Gebrauch laden. Daraus entsteht eine lokale Datenbank, die alle Programme mit
NucDB nutzen. NucDB verbindet sich nur auf Ihren Klick und sucht nicht von selbst nach neuen Ständen; im selben Fenster
lässt sich DDEP mit dem LNHB vergleichen, eine Quelle entfernen oder die lokale Datenbank neu bauen.</p>
<h3>Sprache und Farben</h3>
<p><i>Ansicht → Sprache / Language</i> schaltet zwischen Deutsch und Englisch um (nach einem Neustart),
<i>Ansicht → Farbschema</i> zwischen System, Hell und Dunkel (sofort). Im selben Menü: Grafiken wie die Oberfläche
(Export hell) oder immer hell bzw. immer dunkel (dann auch dunkel exportiert).</p>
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

QUICK_GUIDE_EN = """
<h2>Quick guide</h2>
<h3>Look up a nuclide</h3>
<p>In the <b>Nuclides</b> tab, type at the top left: <code>Co-60</code>, <code>60Co</code>, <code>Cobalt</code>,
<code>Z=27</code> or <code>A=60</code>. On the right you see values, decay modes and radiation, each with its source.
Double-clicking a decay mode opens the daughter. <i>View → Show values of all sources</i> also shows the values that
are not preferred.</p>
<h3>Identify a line</h3>
<p>In the <b>Peak search</b> tab, enter one or more energies in keV, separated by semicolons. Nuclides that explain
several peaks are listed first. Double-clicking opens the nuclide. With a local database, the check boxes
<i>Transition</i> and <i>Cascade</i> show the start and end level of the line and cascade partners with sum peak. The
built-in preset <i>Long-lived and chain members (T½ ≥ 1 h)</i> hides short-lived candidates without a long-lived parent
(Cl-40 at 1460.8 keV), while chain members such as Tl-208 stay (<i>T½ with parent nuclides</i>).</p>
<h3>Decay series</h3>
<p>The <b>Decay series</b> tab shows the four natural series and, via <i>Chain from …</i>, any other chain. Clicking a
nuclide highlights its paths and shows fraction, decay modes and lines on the right; double-clicking opens it, the arrow
keys follow the decay paths. Cluster emission, fission and 2β appear as markers at the tile.
<i>Show in decay series</i> is also available by right-clicking in the nuclide list.</p>
<h3>Level scheme</h3>
<p>The <b>Level scheme</b> tab (local database only) shows the levels of a nucleus with their transitions. For a
decaying nuclide (e.g. Co-60) the decay scheme appears: parent at the top left, β, EC and α branches, intensities per
decay. Filters for energy, intensity, spin/parity, multipolarity and T½ can be saved as presets. Clicking highlights
paths, right-clicking filters on a level or on cascades through a line. From the peak search,
<i>Line … in the level scheme</i> (right-click a hit) jumps straight to the line. With EGAF (local),
<code>Fe-56(n,γ)</code> shows the capture level scheme: primary gammas from the capture state, intensity per captured
neutron. If the feeding percentages are too crowded, the <i>Feeding percentages</i> checkbox hides them (values remain
in the tooltip).</p>
<h3>Compare and plot</h3>
<p>The <b>Plots</b> tab plots any quantities against each other. Clicking a point shows the data of the nuclide.</p>
<h3>Look up on the web</h3>
<p>The <b>Look up</b> button (Ctrl+L) opens the selected nuclide in the browser, for example in NuDat, as an ENSDF data
sheet or in the LiveChart. The arrow next to it shows all targets, <i>Manage targets …</i> adds your own. Also works
by right-clicking a nuclide.</p>
<h3>Own data sheets (PDF)</h3>
<p>In the <b>Look up</b> menu, <i>Own PDF for A = 60</i> opens your own data sheet for the mass number of the selected
nuclide in the PDF viewer. The first time, <i>Set PDF folder …</i>: the mass number is recognised from the file name
(<code>A60</code>) or the title (“Nuclear Data Sheets for A = 60”); unclear files are assigned in
<i>Manage own PDFs …</i> by double-clicking. The files stay where they are.</p>
<h3>Own nuclide chart</h3>
<p>The orange button (Ctrl+K) opens your own chart as an image or PDF. Once calibrated, it follows the selected
nuclide.</p>
<h3>Enter your own values</h3>
<p>Via the <b>Edit</b> menu or by right-clicking in the table. Own entries are blue, apply to all programs that use
NucDB and do not change the bundled database. The <b>Own entries</b> tab appears as soon as there are any.</p>
<h3>Switch sources on and off</h3>
<p>Untick the source in the <b>Sources</b> tab. Below it you see what is then missing or which other source takes over.
The setting applies to all programs that use NucDB; switched-off sources are shown in yellow in the status bar.</p>
<h3>Load sources yourself</h3>
<p>NucDB may not ship DDEP, EGAF and PGAA. Under <i>File → Load sources yourself …</i> you can load them for your own use
after accepting their terms. This creates a local database that all programs using NucDB use. NucDB only connects when
you click, and never looks for new versions on its own; in the same window you can compare DDEP with the LNHB, remove a
source or rebuild the local database.</p>
<h3>Language and colours</h3>
<p><i>View → Sprache / Language</i> switches between German and English (after a restart),
<i>View → Colour scheme</i> between System, Light and Dark (immediately). In the same menu: graphics like the
interface (light export) or always light or always dark (then also exported dark). The documentation
(<i>Help → Documentation</i>) is written in German.</p>
<h3>Keys</h3>
<table cellpadding="3">
<tr><td>F1</td><td>this quick guide</td></tr>
<tr><td>F2 or double-click</td><td>edit the selected value</td></tr>
<tr><td>Del</td><td>remove the selected entry (with confirmation)</td></tr>
<tr><td>F5</td><td>reload</td></tr>
<tr><td>Ctrl+N</td><td>new nuclide</td></tr>
<tr><td>Ctrl+K</td><td>external nuclide chart</td></tr>
<tr><td>Ctrl+L</td><td>look up the selected nuclide in the browser</td></tr>
<tr><td>Ctrl+Q</td><td>quit</td></tr>
</table>
<p>More: <i>Help → Documentation</i>.</p>
"""



def quick_guide() -> str:
    from .i18n import language
    return QUICK_GUIDE_EN if language() == "en" else QUICK_GUIDE


#: Seiten der HTML-Doku (tools/build_docs.py) → Markdown-Quelle für die Online-Fassung
DOC_PAGES = {"index.html": "docs/HANDBUCH.md", "handbuch.html": "docs/HANDBUCH.md", "physik.html": "docs/PHYSIK.md",
             "spezifikation.html": "docs/NUCDB-SPEC.md", "integration.html": "docs/NUCDB-INTEGRATION.md",
             "api.html": "docs/NUCDB-SPEC.md"}


def local_docs(page: str = "index.html") -> Path | None:
    """HTML-Doku im Paket (``nucdb/docs/``, auch im Programmpaket), sonst ``None``."""
    roots = [Path(__file__).resolve().parents[1] / "docs"]
    if hasattr(sys, "_MEIPASS"):
        roots.append(Path(sys._MEIPASS) / "nucdb" / "docs")
    return next((p for r in roots if (p := r / page).is_file()), None)


def online_docs(page: str = "index.html") -> str:
    """Markdown-Fassung im Repository, passend zur installierten Version."""
    return f"{PROJECT_URL}/blob/v{__version__}/{DOC_PAGES.get(page, 'docs/HANDBUCH.md')}"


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
