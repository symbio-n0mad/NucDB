# NucDB – Handbuch

**Paket 1.9.0 · Spezifikation 1.8** · Stand 2026-12-30

NucDB ist eine Nukliddatenbank für die Tools von NucOffice (plotSPE, plotRDE/radonlab,
ActivityPartitioner, LSC-Tool): ein Ordner mit JSON-Dateien, eine Lese-API für Python, eine
Kommandozeile und ein Editor mit Plots. Jede Angabe trägt ihre Quelle.

- Format und Zusagen für Programmierer: `NUCDB-SPEC.md`
- Einbindung in die einzelnen Tools: `NUCDB-INTEGRATION.md`

## 1. Installation

| Zweck | Befehl |
|---|---|
| nur Lese-API und Kommandozeile (keine Abhängigkeiten) | `pip install "nucdb @ git+https://github.com/symbio-n0mad/NucDB.git@v1.9.0"` |
| mit Editor und Plots | `pip install "nucdb[gui] @ git+https://github.com/symbio-n0mad/NucDB.git@v1.9.0"` |
| Plots als Bild ohne Editor | Extra `plot` (matplotlib) |
| eigene Nuklidkarte (große Bild-PDF) | `pip install "nucdb[gui,chart] @ git+https://github.com/symbio-n0mad/NucDB.git@v1.9.0"` (pymupdf, pyvips mit mitgelieferter libvips, auch unter Windows) |
| neuester Stand vor dem nächsten Release | wie oben, aber `@main` statt `@v1.9.0` |
| Entwicklung | `python3 -m venv .venv && .venv/bin/pip install -e '.[dev,gui,chart]'` |

NucDB liegt **nicht auf PyPI**: `pip install 'nucdb[chart]'` allein findet nichts. Extras immer mit
derselben Quelle nachinstallieren, aus der NucDB installiert wurde (Git-URL wie oben oder
Quellordner, z. B. `pip install -e ".[chart]"`), und mit dem Python der richtigen Umgebung
(Windows: `py -m pip …` bzw. `.venv\Scripts\python -m pip …`). Fehlt ein Extra, zeigt NucDB den
passenden Befehl zum Kopieren an.

Fertige Pakete (Wheel) und die Datenbank allein als ZIP liegen bei jedem
[Release](https://github.com/symbio-n0mad/NucDB/releases).

## 2. Welche Datenbank geladen wird

Ohne Angabe sucht NucDB in dieser Reihenfolge (Spezifikation 2):

1. die lokale Datenbank mit selbst geladenen Quellen (Linux `~/.local/share/nucdb-local/`, Windows
   `%LOCALAPPDATA%\nucdb-local\`); es gibt sie nur, wenn man DDEP, EGAF oder PGAA selbst geladen hat (unten),
2. NucOffice-Datenordner des Benutzers (Linux `~/.local/share/nucoffice/data/nucdb/`,
   Windows `%LOCALAPPDATA%\NucOffice\data\nucdb\`),
3. systemweiter NucOffice-Datenordner (`/opt/nucoffice/data/nucdb/`),
4. die mit dem Paket gelieferte Datenbank (`nucdb/data/`).

Mit `--db ORDNER` (Kommandozeile) bzw. `NucDB(ordner)` wählt man eine bestimmte Datenbank, z. B.
eine lokale mit Prompt-Gammas. `nucdb info` zeigt, welche geladen ist.

Im Editor wählt **Datei → Datenbank wählen …** zwischen *Automatisch* (Reihenfolge oben),
*Mitgeliefert*, *NucOffice-Datenordner* (nur wählbar, wenn NucOffice installiert ist) und einem
*eigenen Ordner*. Die Wahl wird gemerkt und gilt ab dem nächsten Start; ein Ordner beim Aufruf
(`nucdb-editor ORDNER`) hat Vorrang. Die Statusleiste zeigt, welche Datenbank offen ist.

**Nicht weitergebbare Quellen selbst laden:** DDEP (Zerfallsdaten des LNHB), EGAF (Prompt-Gammas) und die
PGAA-Excel-Liste darf NucDB nicht mitliefern. Für den eigenen Gebrauch lädt man sie selbst, im Editor unter
**Datei → Quellen selbst laden …** oder auf der Kommandozeile:

```bash
nucdb local                       # was geladen ist, wann, und der Stand bei der Herausgeberin
nucdb local load ddep             # zeigt die Bedingungen des LNHB, nach Zustimmung drei Dateien (rund 1 MB)
nucdb local load egaf             # aus dem Paket pyEGAF (vorher: pip install pyEGAF)
nucdb local load pgaa ~/Downloads/pgaa   # Excel-Dateien, die man selbst im Browser geladen hat
nucdb local check ddep            # Stand mit dem LNHB vergleichen (nur auf diesen Befehl)
nucdb local remove ddep           # Quelle mit allen Dateien löschen
nucdb local rebuild               # nach einem Update von NucDB: lokale Datenbank neu bauen (ohne Netz)
```

- Vor dem Laden stehen die Bedingungen der Quelle da; geladen wird nur nach Zustimmung (`--yes` auf der
  Kommandozeile). DDEP: nicht in Software, die verkauft wird, keine Weitergabe, auch nicht in anderer Software, Zitat je
  Nuklid (steht in der Kopfzeile des Editors und bei `nucdb show`).
- Aus der mitgelieferten Datenbank (bzw. der von NucOffice) und den geladenen Quellen entsteht die **lokale Datenbank**
  (Reihenfolge oben, Punkt 1); alle Programme mit NucDB nutzen sie von selbst. Die Rohdaten liegen unter
  `~/.local/share/nucdb-sources/` (Windows `%LOCALAPPDATA%\nucdb-sources\`). Ein neuer Stand ersetzt den alten,
  ältere Stände werden nicht aufbewahrt.
- **NucDB verbindet sich nie von selbst mit dem Internet** und sucht nicht nach neuen Ständen; für die Aktualität ist
  man selbst zuständig. Wie alt eine Quelle ist, zeigen `nucdb local`, `nucdb sources` und der Tab **Quellen**
  („Stand: abgerufen …, bei der Herausgeberin …“).
- Nach einem Update von NucDB (neue Grunddatenbank) ist die lokale Datenbank veraltet: Die Statusleiste zeigt
  „veraltet“, Programme warnen. *Neu bauen* im selben Fenster bzw. `nucdb local rebuild` behebt das ohne Netz.
- Die PGAA-Seiten der IAEA lassen keine Programme zu; deshalb lädt man die Excel-Dateien im Browser und gibt den Ordner
  an (`Liste-promptgammas.xls`, `Liste-Gammas-Zerfall.xls`, `Liste-isotope-häufigkeiten.xls`,
  `Liste-Daten-Elemente.xls`; zum Lesen wird `xlrd` gebraucht, `pip install 'nucdb[import]'`).
- In Programmpaketen (ohne Python) geht DDEP genauso; EGAF und PGAA brauchen Python-Pakete und gehen dort nicht.

**Ergänzungsdatenbank (Overlay):** Eigene Nuklide, Werte, Linien und Zerfallswege liegen getrennt
von der zentralen Datenbank im Benutzerordner (Linux `~/.local/share/nucdb-user/`) und gelten für
alle Tools gemeinsam. Sie werden beim Lesen über die zentralen Daten gelegt und sind als „eigener
Eintrag“ gekennzeichnet. `--no-overlay` blendet sie aus.

## 3. Kommandozeile

```
nucdb info                         # Datenbank, Version, Quellen
nucdb sources                      # was jede Quelle liefert, an oder aus
nucdb sources --disable AME2020    # abschalten, für alle Tools; wieder an: --enable AME2020, --enable-all
nucdb show Co-60 [--unit a]        # Nuklid mit Werten, Molmasse, spez. Aktivität, Zerfällen, Linien
nucdb element U                    # Atomgewicht (CIAAW), Molmasse, natürliche Isotope
nucdb find 609.3 --tol 1.5         # Linien bei einer Energie (Peak-Identifikation)
nucdb find 2223.2 --prompt         # Prompt-Gammas (nur lokale Datenbank), mit Produkt, σγ, Quelle, „primär“
nucdb chain Rn-222                 # Zerfallskette
nucdb chain U-238 --all-paths      # mit seltenen und vermuteten Wegen wie im Editor; --csv für eine Tabelle
nucdb --db db-local levels Ni-60 --gammas --max-energy 3000   # Kernniveaus und Übergänge (nur lokal)
nucdb convert "5,27 a" d           # Einheiten, auch T½ → λ: convert "3.8235 d" 1/h
nucdb convert "1 Ci/mmol" GBq/µmol # auch Masse (g, mg …), Molmasse, spez./molare Aktivität
nucdb plot --list                  # Plot-Vorlagen und plotbare Größen
nucdb plot ba -o ba.png            # Plot als Bild (PNG, PDF, SVG)
nucdb plot chart_decay -o k.dat    # … oder als Daten (CSV, gnuplot)
nucdb validate [ORDNER]            # Datenbank prüfen, auch auf Plausibilität (--details: je Nuklid)
nucdb editor                       # Editor (Extra gui)
nucdb-chart karte.pdf              # eigene Nuklidkarte anzeigen (Extra chart)
```

Sind Quellen abgeschaltet, weist jeder Befehl darauf hin (Fehlerausgabe); `nucdb --all-sources …` rechnet einmalig
mit allen.

**Sprache:** Die Ausgaben erscheinen in der im Editor gewählten Sprache (*Ansicht → Sprache*), ohne Wahl in der des
Systems (Deutsch auf deutschem System, sonst Englisch). `NUCDB_LANG=de` bzw. `NUCDB_LANG=en` legt sie fest, `nucdb --lang en …` gilt für einen Aufruf (auch für die Hilfe
`nucdb --lang en plot --help`). Zahlen und CSV-Spalten sind in beiden Sprachen gleich (Dezimalpunkt), damit Skripte sie
lesen können. `--lang` und `NUCDB_LANG` gelten auch für den Editor (`nucdb editor --lang en`). `--lang`, `--db`,
`--no-overlay` und `--all-sources` dürfen vor oder hinter dem Unterbefehl stehen (`nucdb show Co-60 --lang en`).

**Dateien:** `nucdb plot … -o DATEI` überschreibt eine vorhandene Datei nur mit `--force`; `--dark` speichert das Bild
mit dunklem Hintergrund (Standard hell, druckfreundlich). Rückgabewert 0 bei Erfolg, sonst ≠ 0, Fehlermeldungen auf
stderr. Die Kommandozeile lädt kein Qt und läuft auch ohne Bildschirm (SSH, Server).

Nuklidnamen dürfen in jeder gängigen Schreibweise stehen: `Co-60`, `60Co`, `Co60`, `Tc-99m`.

## 4. Editor

Start mit `nucdb editor` (oder `nucdb-editor`, im Repository `./start.sh`). F1 öffnet die Kurzanleitung.

| Menü | Inhalt |
|---|---|
| Datei | Datenbank wählen, neu laden (F5), beenden (Strg+Q) |
| Bearbeiten | neues Nuklid (Strg+N), Werte, Zerfallswege und Linien hinzufügen, Wert bearbeiten (F2), Eintrag entfernen (Entf), eigene Einträge; mit Kurationsordner außerdem neue Quelle, Übernehmen und Ziel |
| Nachschlagen | externe Nuklidkarte (Strg+K), gewähltes Nuklid darin zeigen, Datenbanken im Netz (Strg+L), Ziele verwalten, eigene Data Sheets (PDF) |
| Ansicht | Nuklidkarte folgt der Auswahl, Werte aller Quellen zeigen, Zerfallsreihen, gewähltes Nuklid in der Zerfallsreihe zeigen, seine Linien in der Peak-Suche, Niveauschema, gewähltes Nuklid im Niveauschema zeigen, Quellen wählen, Farbschema, Sprache / Language |
| Hilfe | Kurzanleitung (F1), Dokumentation (diese Seiten mit Suche), Physik und Rechenwege, API-Referenz, Über NucDB |

**Sprache:** *Ansicht → Sprache / Language* schaltet zwischen Deutsch und Englisch um; der Editor bietet dann einen
Neustart an. Beim ersten Start gilt die Sprache des Systems (Deutsch auf deutschem System, sonst Englisch). Auf Englisch
erscheinen auch Zahlen mit Dezimalpunkt; die Eingabe versteht weiter beides. Diese Dokumentation gibt es nur auf Deutsch.

**Farbschema:** *Ansicht → Farbschema* wählt *System* (Stil und Farben des Systems), *Hell* oder *Dunkel*; der Wechsel
gilt sofort und wird gemerkt. Für die Grafiken (Plots, Zerfallsreihen, Niveauschema) gibt es im selben Menü drei
Möglichkeiten: *Grafiken wie Oberfläche (Export hell)* – Standard, exportierte Bilder sind hell, damit sie sich drucken
und in Berichte übernehmen lassen –, *Grafiken immer hell* und *Grafiken immer dunkel (auch Export)*: dann sind Anzeige
und Export dunkel, auch bei heller Oberfläche. Die HTML-Dokumentation folgt der Einstellung
des Browsers.

Was zu einer Tabelle passt, steht auch im **Rechtsklick-Menü** der Tabelle. „Entfernen“ wirkt auf die gewählte
Zeile der sichtbaren Tabelle und fragt immer nach.

- **Nuklide:** Suche nach Name, Element, `Z=27`, `A=60`. Filter „T½“: Vorschlag wählen (≥ 1 s,
  ≥ 1 h, ≥ 1 a …) oder eintippen (`10 min`, `2,5 h`, `1e6 a`); stabile Nuklide bleiben immer
  sichtbar, eine ungültige Eingabe wird rot. Rechts Werte, Zerfallswege und alle Strahlungsarten
  mit Quelle; *Ansicht → Werte aller Quellen zeigen* blendet auch nicht bevorzugte Werte ein. Werte
  lassen sich mit Doppelklick ändern (siehe unten). Ergeben die Zerfallsanteile einer Quelle zusammen mehr als
  100 %, steht beim effektiven Anteil „gekürzt“ (Spezifikation 4.6; Co-60m: IT 99,75 % statt 100 %).
- **Peak-Suche:** Linien bei einer oder mehreren Energien mit Bewertung und vielen Filtern,
  siehe unten.
- **Zerfallsreihen:** die vier natürlichen Reihen und jede andere Kette als Schema, siehe unten.
- **Niveauschema:** Kernniveaus mit Übergängen und Zerfallsschemata (nur lokale Datenbank), siehe unten.
- **Plots:** siehe Abschnitt 5.
- **Eigene Einträge:** alles aus der Ergänzungsdatenbank, übernehmbar in die zentrale Datenbank. Der Tab
  erscheint nur, wenn es eigene Einträge gibt; *Bearbeiten → Eigene Einträge* öffnet ihn immer.
- **Quellen:** was jede Quelle liefert, und Häkchen zum Ein- und Ausschalten (siehe unten).
- **Änderungsprotokoll**.

### Eigene Data Sheets (PDF)

Wer die Nuclear Data Sheets oder andere PDFs je Massenkette selbst hat, öffnet sie über das Menü *Nachschlagen*:
*Eigenes PDF für A = 60* (bei mehreren Ausgaben mit Jahr, die neueste zuerst). Beim ersten Mal steht dort nur
*PDF-Ordner festlegen …*.

- **Zuordnung nach Massenzahl A**, weil die Data Sheets ganze Massenketten behandeln. Erkannt wird A aus dem Dateinamen
  (`NDS_A60.pdf`, `A=60`, `a060`, `mass-60`), sonst aus dem Text der ersten beiden Seiten („Nuclear Data Sheets for
  A = 60“, ENSDF-Datenblätter „60Ni Adopted Levels“). Das Jahr der Ausgabe kommt aus „Nuclear Data Sheets 114 (2013)“
  oder dem Dateinamen.
- **Geraten wird nicht:** Ohne oder mit widersprüchlichen Hinweisen (`A60_A61.pdf`) bleibt die Datei unklar. In
  *Eigene PDFs verwalten …* stehen Unklares zuerst; Doppelklick in die Zeile ordnet A zu (0 = wieder unklar).
- **Einlesen** läuft im Hintergrund und lässt sich abbrechen; danach werden nur neue und geänderte Dateien gelesen.
  Der Dialog nennt Treffer, Unklares, Massenzahlen ohne PDF und Dateien, die verschoben oder gelöscht wurden
  (*Fehlende Dateien vergessen*).
- Fehlt ein PDF für die Massenzahl, bietet das Menü *Datei zuordnen …* und das freie ENSDF-Datenblatt an.
- Die PDFs bleiben, wo sie sind. Gespeichert wird nur die Zuordnung (`~/.config/nucdb/datasheets.json`), geöffnet
  wird im PDF-Programm des Systems. Gelesen wird mit QtPdf aus PySide6.

### Im Netz nachschlagen

Der Knopf **Nachschlagen** (Strg+L) öffnet das gewählte Nuklid im Browser; der Pfeil daneben zeigt alle Ziele. Der Knopf
merkt sich das zuletzt benutzte. Dieselben Ziele stehen im Menü *Nachschlagen* und nach einem Rechtsklick auf ein Nuklid in
der Nuklidliste, in der Peak-Suche, in den Tabs „Zerfallsreihen“ und „Niveauschema“ und im Datenfeld der Plots. Es zählt das Nuklid, das im sichtbaren Tab gewählt ist.

| Ziel | Inhalt |
|---|---|
| NuDat 3 (NNDC) | Zerfallsstrahlung oder Niveaus mit Gammaübergängen |
| ENSDF-Datenblatt | PDF mit der Auswertung hinter den Nuclear Data Sheets, frei zugänglich |
| LiveChart of Nuclides | Nuklidkarte der IAEA |
| DDEP | Tabelle und Kommentar als PDF, bei Nukliden mit DDEP-Auswertung (nur lokale Datenbanken); sonst die Liste beim LNHB |

NuDat, ENSDF und LiveChart führen Isomere beim Grundzustand: Tc-99m öffnet die Seite von Tc-99. Zu sehr exotischen Nukliden
kann ein Ziel leer sein. Der Editor ruft selbst nichts ab, er übergibt nur die Adresse an den Browser.

**Ziele verwalten …** blendet Ziele aus, sortiert sie und ergänzt eigene. Adressen sind Vorlagen: `{A}` Massenzahl,
`{Z}` Ordnungszahl, `{N}` Neutronenzahl, `{symbol}` Element, `{name}` Nuklid, zum Beispiel
`https://de.wikipedia.org/w/index.php?search={name}`. Erlaubt sind nur `https://` und `http://`. Zieht ein Anbieter um, lässt
sich seine Adresse hier anpassen. Gespeichert wird in `~/.config/nucdb/lookup_targets.json` (Windows: `%APPDATA%\NucDB\`).

### Quellen ein- und ausschalten

Im Tab **Quellen** (auch *Ansicht → Quellen wählen …*) schaltet das Häkchen eine Quelle ab. Standard: alle an.

- Unter der Tabelle steht zur gewählten Quelle, was dann fehlt und was aus einer anderen Quelle nachrückt. Die Zahlen
  kommen aus der geladenen Datenbank und berücksichtigen, was schon abgeschaltet ist.
- Fehlen dadurch Halbwertszeiten oder Zerfallsarten (NUBASE2020), fragt der Editor vorher nach: Zerfallsketten brechen
  dann ab.
- Die Einstellung gilt sofort im Editor und **für alle Programme**, die NucDB ab Paket 1.6.0 nutzen, dort beim nächsten
  Start oder Fensterwechsel. Abgeschaltete Quellen stehen gelb in der Statusleiste und im Quellenvermerk der Plots.
- Die Datenbank bleibt unverändert, „Alle einschalten“ stellt den Ausgangszustand her. Gespeichert wird in
  `~/.config/nucdb/source_selection.json` (Windows: `%APPDATA%\NucDB\`).
- Immer an sind Konstanten, Elementdaten und Sonderlinien (CODATA, CIAAW, X-Ray Data Booklet, NucDB), eigene Einträge
  und die Aufteilung auf Isomere (Cs-137 → Ba-137m).

**Ziel der Änderungen** (*Bearbeiten → Ziel*, nur mit Kurationsordner; sonst immer die eigenen Ergänzungen):

- *Eigene Ergänzungen (Overlay):* für alle Nutzer erlaubt, ohne Quellenpflicht.
- *Zentrale Datenbank:* nur mit Kurationsordner und **Quellenpflicht**. Die Statusleiste zeigt dann rot
  „Ziel: zentrale Datenbank“. Änderungen landen in
  `curation/` und überstehen jeden Neuaufbau (Abschnitt 7). Entfernen braucht eine Begründung.

**Werte bearbeiten:** Der Dialog ist mit dem vorhandenen Wert vorbelegt. Mit Ziel *zentrale
Datenbank* ersetzt er den Wert derselben Quelle (im Änderungsprotokoll alt → neu). Mit Ziel
*Overlay* ersetzt er einen eigenen Wert; ein zentraler Wert bleibt dagegen stehen und wird von
deinem eigenen (bevorzugten) Wert in allen Tools übersteuert.

**Externe Nuklidkarte (Strg+K, orangefarbener Knopf in der Werkzeugleiste):** NucDB liefert keine
Nuklidkarte mit. Eine eigene (z. B. als PDF-Scan)
lässt sich anzeigen; die Seite wird einmalig in Kacheln zerlegt (Benutzer-Cache
`~/.cache/nucdb/charts/`). Beim Kalibrieren folgt dem Mauszeiger eine Zielhilfe: ein großes Quadrat
aus haarfeinen Linien mit einem neongrünen Ring und schwarzem Punkt in der Mitte, darüber das
Fadenkreuz; die Mitte ist die Klickstelle.

Ein angesteuertes Nuklid wird mit neongrünen Eckwinkeln markiert (dazwischen nur eine feine
gestrichelte Linie, der Inhalt des Kästchens bleibt frei), der Name steht gut lesbar auf dunklem
Grund daneben. **Liegt die Markierung daneben**, Rechtsklick auf die richtige Stelle →
„Hier ist … : Markierung korrigieren“: Die Stelle wird als weiterer Kalibrierpunkt im zuständigen
Abschnitt übernommen, die Kalibrierung gleicht über alle Punkte aus und wird damit genauer.
**Einzelne Kalibrierpunkte löschen:** Rechtsklick auf den Punkt oder „Kalibrierpunkte …“ (Liste mit
Anzeigen und Löschen). „Kalibrierung löschen“ entfernt alle Punkte nach einer Rückfrage. Nach dem Kalibrieren (je Streifen der Karte zwei Nuklide anklicken)
folgt die Karte dem gewählten Nuklid, und ein Klick in die Karte wählt das Nuklid im Editor.

### Peak-Suche

**Eingabe:** eine oder mehrere Energien (Standard keV, auch `1,4608 MeV`), getrennt durch `;`,
Leerzeichen oder „, “ (Komma mit Leerzeichen; `609,3` bleibt eine Zahl). Enter sucht sofort; mit
„Live“ sucht der Editor bei jeder Änderung kurz verzögert von selbst.

**Suchfenster:** `±` (beidseitig), `+` (nur Linien oberhalb: E ≤ Linie ≤ E + Toleranz), `−` (nur
unterhalb) oder *Bereich von–bis*. Bei `+`/`−` bedeutet eine leere Toleranz oder `∞`: ohne Grenze.
Die Toleranz lässt sich in keV, in % der Energie oder als Vielfaches der Detektor-FWHM angeben.

**Mehrere Peaks:** Nuklide, die mehrere der gesuchten Peaks erklären, stehen oben (Spalte „Peaks
erklärt“). Die Ansicht *nach Nuklid* fasst die Treffer je Nuklid zusammen und zeigt zur
**Gegenprobe** die stärksten weiteren Linien, die man im Spektrum ebenfalls sehen müsste.

**Übergang und Kaskade** (nur mit lokaler Datenbank, `nucdb build db-local --src db-source --local`):
Die Häkchen über der Tabelle blenden zwei Spalten ein, jede für sich. Anfangs sind beide aus, der Editor
merkt sich die Wahl. *Übergang* zeigt Start- und Endniveau der Gammalinie in keV, z. B. `2505.7 → 1332.5`
bei der 1173-keV-Linie von Co-60. *Kaskade* nennt Linien, die am Startniveau enden oder am Endniveau
beginnen, mit der Lage des möglichen Summenpeaks Σ (Co-60: 1332,5 keV, Σ 2505,7 keV). Der Tooltip zeigt
alle Partner und wie die Zuordnung zustande kam. DDEP-Linien werden über Energie und Tochter den
ENSDF-Niveaus zugeordnet. Passen mehrere Übergänge, steht „mehrdeutig“ da; geraten wird nicht. In der
verteilten Datenbank fehlen die Niveaus, dann sind die Häkchen grau.

**Filter** (Knopf „Filter“ klappt den Bereich ein und aus und zeigt die Zahl aktiver Filter):

- *Linien:* γ, Röntgen, 511 keV je β⁺-Strahler, Sonderlinien (511/1022 keV, Pb-Röntgen …),
  Escape-Peaks, α, β⁻, β⁺ (Endpunkt- oder Mittelenergie), Konversions- und Auger-Elektronen,
  Prompt-γ (n,γ) und Aktivierungslinien (NAA). Prompt-Gammas und Aktivierungslinien sind standardmäßig
  aus und stehen immer als eigene Liste in der Tabelle; sie werden nie als Zerfallslinie ausgegeben.
  Dazu Intensität von–bis (%), „Linien ohne Intensität ausblenden“ und eine Höchstgrenze für die
  Energieunsicherheit.
- *Kern:* T½ von–bis (mit Einheit, auch `∞`), wahlweise *mit Mutternukliden* (dann zählt die längste
  Halbwertszeit der Nuklide, die es nachliefern: Tl-208 mit 3 min bleibt über Th-232 stehen, Cl-40 mit 1,4 min
  fällt bei „von 1 h“ weg), A, Z (Zahl oder Elementsymbol), N, nur Grundzustände
  oder nur Isomere, Zerfallsart (α, β⁻, β⁺/EC, IT, SF), nur eigene Einträge. Bei Prompt-Gammas zählt
  das Target, bei Aktivierungslinien das Produkt. Sonderlinien gehören zu keinem Kern und entfallen,
  sobald ein Kern- oder Gruppenfilter gesetzt ist.
- *Nuklidgruppe:* U-238-, U-235-, Th-232-, Np-237-Reihe (aus den Zerfallswegen), natürliche
  Radionuklide, häufige Spalt- und Aktivierungsprodukte, Zerfallskette ab einem Nuklid oder eine eigene
  Liste (eintippen oder aus einer Textdatei laden), jeweils „nur diese“ oder „ausschließen“.
- *Weitere Eigenschaften:* beliebig viele Bereiche für jede Größe aus dem Plot-Tab, auch Ausdrücke
  (z. B. `q_alpha_kev` von 4000, `b_a_mev` bis 8).

Ungültige Eingaben werden rot markiert und bei der Suche übergangen.

**Voreinstellungen:** Mitgeliefert ist *Langlebige und Kettenglieder (T½ ≥ 1 h)*: T½ ab 1 h mit Mutternukliden,
sonst Standardfilter. Das blendet kurzlebige Kandidaten ohne Nachlieferung aus, die sonst wegen starker Linien
oben stehen (bei 1460,8 keV Cl-40 vor K-40). Für Aktivierungsanalysen mit kurzlebigen Produkten passt sie nicht.
„Speichern …“ legt die Filter unter einem Namen ab (wahlweise mit Energien),
„Filter zurücksetzen“ stellt den Standard her. Der letzte Zustand wird beim nächsten Start
wiederhergestellt.

**Ergebnis:** Doppelklick öffnet das Nuklid. Ist die Nuklidkarte offen und *Ansicht → Nuklidkarte folgt der Auswahl* an,
springt sie zum gewählten Treffer. „In Nuklidkarte markieren“ rahmt alle gefundenen Nuklide magenta
ein. „Kopieren“ (Tabulator-getrennt) und „CSV …“ (Semikolon, UTF-8) exportieren die aktuelle Ansicht.

**Eigene Prompt-Gammas und Aktivierungslinien:** Die mitgelieferte Datenbank enthält keine (Lizenz
der Quelle). Eigene Linien kommen in die Ergänzungsdatenbank (Linux `~/.local/share/nucdb-user/`,
Windows `%LOCALAPPDATA%\nucdb-user\`) als Datei `prompt_gamma.json` bzw. `activation_gamma.json`
im Format der Spezifikation (Abschnitte 4.9 und 4.10), zum Beispiel:

```json
{"format": "nucdb/prompt_gamma", "schema_version": "1.3.0",
 "records": [
  {"target": "Fe-56", "product": "Fe-57", "element": "Fe", "energy_kev": 7631.1,
   "sigma_partial_b": 0.653, "source": "user"}
 ]}
```

Danach „Neu laden“ (F5). Die Linien erscheinen als eigene Einträge in der Peak-Suche und in allen
Tools, die die Lese-API verwenden. Wer die lizenzierten PGAA-Daten hat, baut stattdessen eine lokale
Datenbank (`nucdb build db-local --src db-source --local`, Abschnitt 2).

### Zerfallsreihen

Oben vier Knöpfe für die natürlichen Reihen, daneben **Kette ab …** für jedes andere Nuklid (z. B. `Rn-222`,
`Cs-137`). Aus der Nuklidliste führt *In Zerfallsreihe zeigen* (Rechtsklick oder Menü *Ansicht*) zur Reihe, zu der
das Nuklid gehört, sonst zu seiner eigenen Kette.

| Reihe | A | Start → Ende |
|---|---|---|
| Thorium | 4n | Th-232 → Pb-208 |
| Neptunium | 4n+1 | Np-237 → Bi-209 (praktisch stabil) → Tl-205; in der Natur praktisch ausgestorben |
| Uran-Radium | 4n+2 | U-238 → Pb-206 |
| Uran-Actinium | 4n+3 | U-235 → Pb-207 |

**Darstellung:** Spalten nach Element (Z), Zeilen nach Massenzahl (A): α geht nach unten links, β⁻ nach rechts. So
sieht jede Reihe immer gleich aus. Isomer und Grundzustand teilen sich eine Zelle (Isomer oben, IT als kurzer Pfeil).
Die Farbe der Kachel zeigt die Hauptzerfallsart wie in den Plots; Endprodukte haben einen dicken Rahmen, praktisch
stabile einen gestrichelten, Nuklide ohne bekannte Zerfallsart einen roten. Pfeile tragen Zerfallsart und Anteil,
die Strichstärke folgt dem Anteil, Zweige unter 1 % sind gestrichelt. Zoom mit dem Mausrad, Verschieben durch Ziehen,
*Einpassen* zeigt alles. *Exportieren …* speichert als SVG oder PNG. *Historische Namen* ergänzt RaA, ThC″, AcB ….

**Zerfallswege in drei Stufen:**

- *Hauptwege:* Zweige der bevorzugten Quelle, dieselben Werte wie `db.chain()` und alle anderen Tools.
- *Seltene Wege* (violett, an): nachgewiesene Zweige, die nur eine andere Quelle nennt, z. B. Bi-212 β⁻α. Sie werden
  nie zu den Hauptwegen addiert.
- *Vermutete Wege* (grau, gepunktet, aus): Zweige ohne bekannten Anteil, z. B. 2β⁻ von Th-232.

Cluster-Emission (¹⁴C, ²⁴Ne …), Spaltung (SF), Doppel-Beta (2β⁻) und Zweige in eine andere Reihe (↗, z. B. β⁻n von
Tl-210) erscheinen als **Marke** unten rechts an der Kachel. Die Ansicht folgt ihnen nicht, sonst vermischten sich die
Reihen. Nennt die bevorzugte Quelle einen auf 0 gerundeten Anteil (DDEP: Pb-210 → Hg-206), steht „sehr selten“ am
Pfeil und, falls vorhanden, der Wert einer anderen Quelle.

**Bedienung:** Ein Klick auf ein Nuklid hebt alle Wege von der Mutter dorthin und weiter bis zum Ende hervor. Rechts
stehen Halbwertszeit, Zerfallswege mit Quelle, die stärksten Linien und der Anteil der Zerfälle der Mutter, der über
dieses Nuklid läuft (Tl-208 in der Thorium-Reihe: 35,9 %). Die Auswahl gilt auch für Nuklidliste, Nuklidkarte und
Plots. Ein Klick auf einen Pfeil oder eine Marke zeigt Zerfallsart, Anteil, Q-Wert und Quelle. Doppelklick oder
Eingabe öffnet das Nuklid, die Pfeiltasten folgen den Zerfallswegen. Rechtsklick: öffnen, Nuklidkarte, Linien in der
Peak-Suche, Nachschlagen. Sind Quellen abgeschaltet und bricht die Reihe deshalb ab, steht unter dem Schema, an
welchem Nuklid und warum.

### Niveauschema

Nur mit lokaler Datenbank (`nucdb fetch levels`, dann `nucdb build db-local --src db-source --local`, Abschnitt 7);
sonst erklärt der Tab, wie man die Daten holt. Eingabe oben: ein **Kern** (`Ni-60`) zeigt seine adoptierten Niveaus,
ein **zerfallendes Nuklid** (`Co-60`) das Zerfallsschema in die Tochter. *Zerfall von* wechselt die Mutter oder
schaltet auf „nur Kern“; bei mehreren Töchtern (Eu-152 → Sm-152 und Gd-152) den Kern eingeben.

**Darstellung:** waagrechte Niveaus, rechts Energie, Spin/Parität, T½ und gegebenenfalls der Name des Isomers;
senkrechte Pfeile mit Energie und Intensität: im Zerfall pro Zerfall in %, ohne Mutter relativ (stärkster Übergang
aus dem Niveau = 100). Die Mutter steht links oben, violette Pfeile zeigen β⁻-, β⁺-, EC- und α-Zweige mit Anteil.
Ist der Q-Wert viel größer als das höchste Niveau (α-Zerfall), steht die Mutter nicht maßstäblich darüber.
*Farbe* wählt zwischen Intensität als Strichstärke, Intensität als Farbe und Multipolarität (E1, M1, E2, M1+E2, E0,
höhere, unbekannt). Gestrichelt: adoptierter Übergang, der im Zerfall nicht als Linie zugeordnet ist.
Beschriftungen naher Niveaus werden auseinandergezogen; Zoom mit dem Mausrad, Einzelheiten im Tooltip.
Die Anteile an den Fütterungspfeilen stehen über ihrem Pfeil; liegt ein anderer Pfeil im Weg, mitten auf dem eigenen
Pfeil, bei Bedarf zwei nebeneinander. Reicht der Platz auch dafür nicht, werden sie auseinandergezogen (ihre Reihenfolge
entspricht dann den Niveaus, die Zeile unter dem Schema weist darauf hin). Das Häkchen *Anteile an der Fütterung*
(auch per Rechtsklick) blendet sie ganz aus; die Werte stehen weiter im Tooltip der Pfeile.

**Laden:** Die Niveaudateien sind groß (zusammen über 100 MB). Der Editor liest daher nur die Niveaus und Übergänge
des gezeigten Kerns. Dafür merkt er sich, wo in den Dateien welcher Kern steht: kurz nach dem Start im Hintergrund,
gespeichert im Benutzer-Cache (`~/.cache/nucdb/index/`, darf gelöscht werden). Er wird neu angelegt, wenn sich die
Datenbank ändert. Das erste Schema erscheint so nach Sekundenbruchteilen statt nach einer halben Minute.

**Filter** (kombinierbar, als *Voreinstellung* speicherbar): Energie von–bis, Mindestintensität, Spin/Parität
(`2+, 4+`), Multipolarität (`E2` trifft auch M1+E2), Mindest-T½ (`1 ns`), *nur im Zerfall* (mit Mutter, an),
*nur beobachtete Linien*, höchstens N Niveaus (ohne Mutter, Standard 60). Per Rechtsklick: nur Übergänge von oder
zu einem Niveau, nur Kaskaden durch eine Linie; aktive Klickfilter stehen als Knopf mit ✕ darüber.

**Bedienung:** Klick auf ein Niveau hebt seine Übergänge hervor, Klick auf einen Pfeil die Kaskaden durch ihn; rechts
stehen Einzelheiten, Kaskadenpartner mit Summenpeak Σ und die Zerfallslinien ohne Niveau. Doppelklick auf ein Isomer
öffnet es. Aus der Peak-Suche führt Rechtsklick auf einen Gamma-Treffer → *Linie … keV im Niveauschema* direkt zur
Linie (bei Eu-152 und 344 keV also nach Gd-152). *Exportieren …* speichert SVG, PNG oder CSV (Niveaus, Übergänge,
Fütterung). Die Daten stammen aus ENSDF und sind nicht weitergebbar.

**Neutroneneinfang (n,γ):** Mit EGAF (`pip install pyEGAF`, dann `nucdb build db-local --src db-source --local`;
`nucdb fetch egaf` prüft, ob es installiert ist) zeigt der Tab auch Einfang-Niveauschemata. Eingabe `Fe-56(n,γ)`
(oder `Fe-56(n,g)`), oder im Kern Fe-57 unter *Zerfall/Einfang* „Fe-56(n,γ) – Neutroneneinfang“ wählen. Oben steht
der Einfangzustand (Neutronenseparationsenergie, Jπ aus dem Spin des Targets bei s-Wellen-Einfang), von dort laufen
die Primärgammas; die Intensität ist pro eingefangenem Neutron, der Tooltip nennt zusätzlich σγ. Spin/Parität und T½
der Niveaus kommen aus ENSDF, sofern geladen. In der Peak-Suche (Liste Prompt-γ) steht bei Primärgammas „primär“,
*Übergang* und *Kaskade* funktionieren auch für Prompt-Gammas, und Rechtsklick → *Linie … keV im
Einfang-Niveauschema* springt hin. Gibt es ein Target in EGAF und in der Excel-Liste (PGAA-XLS), gilt EGAF.

## 5. Plots

| Vorlage | Inhalt |
|---|---|
| `ba` | Bindungsenergie pro Nukleon B/A gegen A, eingefärbt nach Hauptzerfallsart |
| `mass_excess` | Massenexzess gegen A |
| `chart_decay` | Nuklidkarte N–Z nach Hauptzerfallsart, mit magischen Zahlen |
| `chart_halflife` | Nuklidkarte N–Z nach Halbwertszeit (log. Farbskala) |
| `halflife` | Halbwertszeit gegen A (nur radioaktive) |
| `abundance` | natürliche Isotopenhäufigkeit gegen A |
| `sigma` | thermischer Einfangquerschnitt gegen A (ENDF/B-VIII.1, 553 Nuklide, siehe unten) |
| `sigma_n` | Einfangquerschnitt gegen N, eingefärbt nach gerade/ungerade, mit magischen Zahlen |
| `geiger_nuttall` | partielle α-Halbwertszeit gegen 1/√Qα, gerade-gerade Kerne ab Z = 52, Linie und Ausgleichsgerade je Element |
| `geiger_nuttall_z` | partielle α-Halbwertszeit gegen Z/√Qα, alle α-Strahler ab Z = 52, eine Ausgleichsgerade |
| `q_alpha` | Qα gegen A, Linien je Element |
| `halflife_nz` | Halbwertszeit gegen Neutronenüberschuss N − Z (nur radioaktive) |
| `s2n` | Zwei-Neutronen-Separationsenergie S₂ₙ gegen N, Linien je Element (Schalenabschlüsse) |
| `halflife_hist` | Histogramm der Halbwertszeiten (log. Klassen), gestapelt nach Hauptzerfallsart |
| `decay_count` | Anzahl Nuklide je Hauptzerfallsart, gestapelt nach gerade/ungerade |
| `halflife_by_decay` | Halbwertszeit je Hauptzerfallsart als Streifen (Kategorie-Achse) |

**Freie Wahl:** Jede Zahlengröße der Datenbank lässt sich auf X, Y oder als Farbe legen (Z, N, A,
N − Z, N/Z, B/A, Massenexzess, T½, spezifische Aktivität, Q-Werte, Masse, Häufigkeit …), dazu die Hauptzerfallsart als
Farbe. Auswahl: Grundzustände, alle Zustände oder nur Isomere; alle, nur stabile oder nur
radioaktive Nuklide. Werte aus der Ergänzungsdatenbank werden mitgeplottet. Ob eine Auftragung
sinnvoll ist, entscheidet der Benutzer: Jede Kombination ist erlaubt.

**Abgeleitete Größen** (zusätzlich zu den Werten der Datenbank):

| Größe | Bedeutung |
|---|---|
| `z_minus_n` | Protonenüberschuss Z − N (Gegenstück zu `n_minus_z`) |
| `z_magic`, `n_magic`, `a_magic` | 1, wenn Z, N bzw. A eine magische Zahl ist (2, 8, 20, 28, 50, 82, 126), sonst 0 |
| `doubly_magic` | 1, wenn Z und N beide magisch sind (z. B. O-16, Ca-48, Sn-132, Pb-208) |
| `even_odd` | Klasse gerade/ungerade: gg, gu, ug, uu (erster Buchstabe Z, zweiter N), nur als Farbe |
| `lg_half_life`, `decay_constant` | lg(T½/s) und Zerfallskonstante λ = ln 2 / T½ |
| `branch_alpha`, `branch_beta_minus`, `branch_beta_plus`, `branch_sf` | Anteil der Zerfallsart in % (Teilzweige wie β⁻n zählen zu β⁻) |
| `half_life_alpha_s`, `…_beta_minus_s`, `…_beta_plus_s`, `…_sf_s` | partielle Halbwertszeit T½ / Anteil |
| `q_alpha_mev`, `inv_sqrt_q_alpha`, `z_over_sqrt_q_alpha` | Qα in MeV, 1/√Qα und Z/√Qα (nur Qα > 0) |
| `s_n_mev`, `s_2n_mev`, `s_p_mev`, `s_2p_mev` | Separationsenergien aus den Massenexzessen (Nachbar im Grundzustand, Δₙ und Δ(¹H) nach AME2020) |

Fehlt ein Anteil (bei manchen α-Strahlern ist das Verzweigungsverhältnis unbekannt), fehlt auch die
partielle Halbwertszeit; der Punkt wird ausgelassen und mitgezählt. Qα steht für fast alle Nuklide in
der Datenbank, auch für solche ohne α-Zerfall: Für Geiger-Nuttall daher nach Zerfallsart filtern.

**Filter:** Zerfallsart (das Nuklid zerfällt *auch* so, unabhängig vom Anteil), gerade/ungerade und
Bereiche für Z, N und A (`82-92`, `82-` ab 82, `-20` bis 20, `50`). Ein unlesbarer Bereich wird rot
markiert und ignoriert.

**Verbinden:** Linien zwischen Isotopen (gleiches Z), Isotonen (gleiches N) oder Isobaren (gleiches
A), nach X sortiert und am rechten Ende beschriftet. Ohne Farbgröße bekommt jede Gruppe eine eigene
Farbe. Außerdem:

| Auswahl | `--connect` | Gruppen |
|---|---|---|
| magische Zahlen | `magic` | Isotope mit magischem Z und Isotone mit magischem N (doppelt magische Nuklide liegen auf zwei Linien) |
| stabile Nuklide | `stable` | eine Linie durch alle stabilen Nuklide (radioaktive grau) |
| gleicher Protonenüberschuss | `z_minus_n` | gleiches Z − N |
| gleicher Neutronenüberschuss | `n_minus_z` | gleiches N − Z |
| gleiches N/Z | `n_over_z` | gleiches Verhältnis N/Z (als Bruch, z. B. 3/2) |

Bei sehr vielen Gruppen (über 40, z. B. N/Z) werden Gruppen mit nur einem Punkt nicht beschriftet.

**Magische Zahlen (Schalter):** Hilfslinien bei 2, 8, 20, 28, 50, 82, 126 auf Achsen N oder Z und in
jedem Plot die doppelt magischen Nuklide hervorgehoben: in Punktplots ein Stern, in der Nuklidkarte
(Raster) ein Rahmen um das Kästchen, im Histogramm ein Dreieck an der Achse – jeweils mit Namen und
als Eintrag „doppelt magisch“ in der Legende.

**Ausgleichsgerade:** kleinste Quadrate in den geplotteten Koordinaten, bei logarithmischer Achse also
über lg x bzw. lg y. „Über alle Punkte“ zeigt Formel und R² im Bild, „je Gruppe“ eine Gerade je
verbundener Gruppe ab drei Punkten. Die Geraden stehen auch im Kopf der `.dat`-Datei und in der
Ausgabe von `nucdb plot`.

```
nucdb plot --x inv_sqrt_q_alpha --y half_life_alpha_s --logy --decay alpha --z 84 --fit all -o po.dat
nucdb plot --x n --y s_2n_mev --connect z --magic --z 40-60 -o s2n.png
```

- **Hauptzerfallsart** = Zweig mit dem größten Verzweigungsverhältnis; verzögerte Emission zählt
  zur Mutterart (β⁻n → β⁻, β⁺p → β⁺/EC).
- **Logarithmische Farbskala:** auf das 2.–98. Perzentil begrenzt, damit Ausreißer (T½ bis 10³¹ s)
  nicht alles in eine Farbe drücken; Pfeile an der Farbleiste zeigen Werte außerhalb.
- **Im Editor:** Die Maus zeigt die Werte des Punkts. **Klick** auf einen Punkt markiert das Nuklid
  rot und zeigt im **Datenfeld** rechts alle Werte mit Quelle, Zerfallswege und die stärksten
  γ-Linien. **Strg+Klick** nimmt ein Nuklid zur Auswahl hinzu (oder wieder heraus).
  **„Auswahl …“** über dem Datenfeld öffnet einen kleinen Dialog: ein Nuklid (`C-12`) oder eine Liste
  (`Sn-132, Pb-208, Ca-48`, auch mit Semikolon oder Leerzeichen getrennt; leer hebt die Auswahl auf).
  Alle Nuklide der Auswahl werden markiert (das gezeigte rot, die übrigen orange); das Datenfeld zeigt
  eines davon, **◀ ▶** blättern durch die Liste. Die Auswahl bleibt beim Wechsel des Plots erhalten;
  fehlt ein Nuklid im aktuellen Plot, steht „nicht im Plot“ daneben. Dort lassen sich Werte bearbeiten (Doppelklick oder „Bearbeiten …“) und hinzufügen;
  „Im Editor öffnen“ springt zum Reiter „Nuklide“. **Mausrad** zoomt um den Mauszeiger
  (Umschalt: nur X, Strg: nur Y), **Ziehen** verschiebt, „Home“ in der Werkzeugleiste stellt die
  Ausgangsansicht wieder her. Lupe und Verschieben der Werkzeugleiste gehen weiterhin.
- **Leere Plots:** Hat eine Größe in der Datenbank gar keine Werte, steht das unter dem Plot;
  eigene Werte lassen sich im Datenfeld eintragen.
- **Einfangquerschnitt** (`sigma_capture_b`): σ(n,γ) bei 0,0253 eV (2200 m/s) aus ENDF/B-VIII.1,
  von NucDB aus den Resonanzparametern berechnet (0 K, Abschnitt 7). In der lokalen Datenbank
  stehen zusätzlich die PGAA-Werte (*Ansicht → Werte aller Quellen zeigen*); bevorzugt ist ENDF.
  „≈ geschätzt“ im Reiter *Werte* heißt: ENDF hat für das Nuklid (z. B. Ca-41) keine gemessenen Resonanzen, der Wert ist nur grob.
- **Hinweise bei Linien:** In der Spalte *Notiz* steht „Summe der Einzellinien“ bei Sammelzeilen (Röntgen `KB`, Auger `K`, Konversion
  `N+`) und „doppelt geführt“ bei doppelt platzierten Gammalinien; beide nicht mitaddieren. „≈“ vor E_mittel heißt: mit erlaubter
  Spektrenform genähert, bei höher verbotenen Übergängen wie Cl-36 merklich ungenau.
- **Export:** Bild (PNG, PDF, SVG) oder Daten. `.csv` hat eine Kopfzeile mit den Spaltennamen,
  `.dat` ist für gnuplot gedacht (Leerraum getrennt, Kopf mit `#`, fehlende Werte `NaN`):

  ```
  nucdb plot ba -o ba.dat
  gnuplot -e 'set xlabel "A"; set ylabel "B/A (MeV)"; plot "ba.dat" using 4:5 with points'
  ```

**Histogramm:** Darstellung „Histogramm“ zählt die Nuklide je Klasse von X (Y wird nicht gebraucht).
Ganze Zahlen (A, Z, N − Z …) bekommen je Wert eine Klasse, sonst wird die Zahl der Klassen nach
Freedman–Diaconis gewählt oder unter „Klassen“ fest eingestellt; mit log. X-Achse sind die Klassen
logarithmisch gleich breit, log. Y zählt logarithmisch. Eine Kategorie als Farbe (Zerfallsart,
gerade/ungerade) stapelt die Balken. Der Datenexport schreibt die Klassentabelle (von, bis, Anzahl,
Anzahl je Kategorie). Das gewählte Nuklid erscheint als rote Linie.

**Kategorien als Achse:** Hauptzerfallsart und gerade/ungerade lassen sich auch auf X oder Y legen.
Die Punkte werden je Kategorie leicht gestreut (immer gleich, damit Klicken und Markieren stabil
bleiben), im Histogramm entsteht ein Balken je Kategorie.

**Größe suchen:** In die Auswahllisten für X, Y und Farbe lässt sich tippen. Gesucht wird in
Beschriftung und Schlüssel (`Halbwert`, `s_2n`), die Liste ist nach Gruppen geordnet (Kern, Massen und
Energien, Zerfall, Neutronen, Weitere, Eigene Formeln). Enter wählt den einzigen Treffer.

**Formeln („Quatsch erlaubt“):** Passt der eingetippte Text zu keiner Größe, gilt er als Formel und
wird sofort geplottet, z. B. `log10(half_life_s) * n / sqrt(a)`. Formeln benutzen die Schlüssel der
Größen (`nucdb plot --list`), Zahlen, `+ - * / // %`, `**` oder `^` als Potenz, Vergleiche,
`and/or/not`, `a if Bedingung else b`, die Funktionen `sqrt exp ln log log10 lg log2 abs min max floor
ceil round sin cos tan atan sinh cosh tanh cbrt` und die Konstanten `pi e ln2`. Kategorien werden als
Text verglichen (`even_odd == "gg"`, `decay == "α"`). Fehlt eine benutzte Größe oder ist das
Ergebnis nicht definiert (Division durch null, Logarithmus von −1, Überlauf), fällt das Nuklid weg.
Formeln werden sicher ausgewertet (geprüfter Syntaxbaum, kein beliebiger Python-Code).

**Eigene Größen:** Unter „Eigene Größen …“ bekommt eine Formel einen Namen, eine Beschriftung, eine
Einheit und auf Wunsch die logarithmische Achse. Der Dialog prüft beim Tippen und zeigt Beispielwerte.
Eigene Größen dürfen andere eigene Größen benutzen und stehen dann in allen Listen, in Bedingungen
und in der Kommandozeile zur Verfügung.

**Bedingung:** Eine Formel als Filter, z. B. `q_alpha_kev > 0 and a % 4 == 0` oder
`branch_alpha > 50`. Nur Nuklide, für die sie wahr ist, werden geplottet. **Klammern** sind erlaubt
und machen die Reihenfolge eindeutig. Ohne Klammern gilt die übliche Rangfolge: `not` bindet am
stärksten, dann `and`, dann `or` – `a or b and c` bedeutet also `a or (b and c)`; Vergleiche
(`<`, `==` …) binden stärker als `and`/`or`. Beispiel mit magischen Zahlen:
`(z_magic or n_magic) and not stable`.

**Eigene Vorlagen:** „Als Vorlage speichern …“ merkt sich die ganze Auswahl (Achsen, auch Formeln,
Filter, Bedingung, Verbinden, Ausgleichsgerade). Eigene Vorlagen stehen mit ★ in der Vorlagenliste und
lassen sich wieder löschen.

Eigene Größen und Vorlagen liegen in `plots.json` im Einstellungsordner (Linux
`~/.config/nucdb/`, Windows `%APPDATA%\NucDB\`, macOS `~/Library/Application Support/NucDB/`), nicht
in der Datenbank. Ist die Datei unlesbar, wird sie beim nächsten Speichern als `plots.defekt.json`
aufgehoben.

```
nucdb plot --x 'z/sqrt(q_alpha_mev)' --y half_life_alpha_s --logy --where 'even_odd == "gg"' -o gn.png
nucdb formula add vs '(1.66175*z - 8.5166)/sqrt(q_alpha_mev) - 0.20228*z - 33.9069' --label 'Viola-Seaborg lg T'
nucdb plot --x vs --y 'lg(half_life_alpha_s)' --decay alpha --fit all -o vs.png
nucdb formula list                  # bzw. remove vs
nucdb plot meine_vorlage -o m.png   # eigene Vorlage aus dem Editor
nucdb plot --kind hist --x half_life_s --logx --color decay -o t.png   # Histogramm (--bins N)
```

Bilder und Datendateien tragen einen Quellenvermerk (Datenstand und Quellen). Er muss beim
Weitergeben erhalten bleiben, weil die Quellen eine Nennung verlangen (`DATA-LICENSE.md`).

In Python:

```python
from nucdb import NucDB
from nucdb.plotting import PRESETS, PlotSpec, collect, write_table

db = NucDB()
data = collect(db, PlotSpec("n_minus_z", "q_alpha_kev", color="z", states="all"))
write_table(data, "qa.csv")                       # ohne matplotlib

# Formeln als Achsen, Bedingungen, eigene Größen
from nucdb.plotting import Formula
data = collect(db, PlotSpec("gn", "lg(half_life_alpha_s)", where='even_odd == "gg"'),
               [Formula("gn", "z / sqrt(q_alpha_mev)")])

from nucdb.plotting import save_figure            # braucht matplotlib
save_figure(collect(db, PRESETS["chart_decay"].spec), "karte.svg")
```

## 6. Lese-API (Kurzüberblick)

```python
from nucdb import PRACTICALLY_STABLE_S, NucDB, units

db = NucDB()
co = db.nuclide("60Co")
co.half_life("a"), co.decay_constant("1/h"), co.format_half_life()
db.gammas("Co-60", min_intensity=0.01)
db.find_gammas(1332.5, tol_kev=1.0)
db.chain("Np-237", stable_above_s=PRACTICALLY_STABLE_S)
units.parse_quantity("5,27(1) a", kind="half_life")
u = db.nuclide("U-238")
u.molar_mass(), u.specific_activity("Bq/g")     # 238.0507870 g/mol, ≈ 12 445 Bq/g (reines Nuklid)
db.element("U").molar_mass()                    # 238.02891 g/mol (Standardatomgewicht, CIAAW)
ldb = NucDB("db-local")                         # nur lokal (seit Spezifikation 1.5):
ldb.levels("Ba-137"), ldb.level_gammas("Ni-60", start=1)   # Niveaus und Übergänge eines Kerns
ldb.placement_of(ldb.gammas("Co-60")[0])        # Start- und Endniveau einer Zerfallslinie
```

Molmasse M = Atommasse · M_u (M_u = 0,999 999 999 65 g/mol), spezifische Aktivität A/m = λ · N_A / M.
Alle Nuklide der zentralen Datenbank haben eine Atommasse, Isomere aus dem NUBASE-Massenexzess.
84 Elemente haben ein Standardatomgewicht; Elemente ohne stabile Isotope (Tc, Pm, Po … Ac, ab Np)
haben keines.

Vollständig und verbindlich: `NUCDB-SPEC.md`, Abschnitt 9.

## 7. Pflege der zentralen Datenbank

Nur für die Pflege im Repository (Rohdaten in `db-source/`, nicht im Repository):

```
nucdb build src/nucdb/data --src db-source [--download]     # alles neu aus den Primärquellen
nucdb build db-local --src db-source --local                # zusätzlich DDEP, PGAA, EGAF, Niveaus, alle Linien (nie weitergeben)
python -m nucdb.importers.livechart_fetch --db db-local --out db-source/livechart --min-half-life 0   # auch T½ < 1 s
nucdb import endf src/nucdb/data --src db-source/endf-b8.1  # nur Einfangquerschnitte neu (≈ 1,5 min)
nucdb fetch levels --out db-source/levels                   # Kernniveaus holen (≈ 25 min, fortsetzbar, nur lokal)
nucdb import levels db-local --src db-source/levels         # Niveaus in die lokale Datenbank, ohne Neubau
nucdb validate src/nucdb/data --distributable               # vor jeder Veröffentlichung
nucdb manifest src/nucdb/data                               # nach Datenänderungen
```

**Dokumentation pflegen.** Quelle sind die Markdown-Dateien in `docs/` (Handbuch, `PHYSIK.md`, Spezifikation,
Einbindung); die API-Referenz entsteht aus den Docstrings. `python tools/build_docs.py` (Extra `docs`: markdown,
matplotlib) schreibt die HTML-Fassung nach `src/nucdb/docs/`, die mit dem Paket ausgeliefert wird. Formeln stehen als
`$…$` bzw. `$$…$$` im Markdown (TeX-Teilmenge von matplotlib mathtext, z. B. `\frac`, `\sqrt`, `\sum`, `\left(`)
und werden beim Bauen zu Bildern. `tests/test_docs.py` schlägt fehl, wenn eine Markdown-Datei neuer ist als ihre HTML.

**Englische Oberfläche pflegen.** Die Oberfläche wird auf Deutsch geschrieben; die englischen Texte stehen im Katalog
`src/nucdb/gui/i18n_en.json` (`text`: feste Texte, `pattern`: f-Strings mit `{}` je Feld, `"="`: bleibt gleich).
Nach neuen oder geänderten Texten:

```
python tools/i18n.py             # neue Texte mit leerer Übersetzung eintragen
python tools/i18n.py --missing   # was noch fehlt, mit Fundstelle
python tools/i18n.py --prune     # nicht mehr benutzte Einträge entfernen
```

`tests/test_i18n.py` schlägt fehl, solange ein Eintrag leer ist oder Platzhalter bzw. Zeilenumbrüche nicht passen.
Was zur Laufzeit trotzdem deutsch bleibt, sammelt `NUCDB_I18N_MISSING=datei nucdb editor` in einer Datei.

- `build` wendet nach den Importern den Kurationsordner `curation/` an (Korrekturen aus dem Editor).
- **CIAAW** (`db-source/ciaaw/atomic-weights.htm` und `abridged-atomic-weights.htm`, von ciaaw.org;
  `--download` lädt sie): Standardatomgewichte für `elements.json`, bei Intervall-Elementen der
  gekürzte Wert. `validate` vergleicht sie mit Häufigkeit × Atommasse der Isotope und prüft, ob die
  Häufigkeiten je Element 100 % ergeben.
- **Kernniveaus** (`ENSDF-LEVELS`, nur lokal): `nucdb fetch levels` fragt je Kern die LiveChart-API nach
  adoptierten Niveaus und Gammaübergängen (höchstens 3 Verbindungen, ein abgebrochener Lauf setzt fort).
  `build --local` baut sie ein, fehlt der Zwischenspeicher, entfallen sie. Dazu kommt die Niveauzuordnung
  der Zerfallslinien aus `db-source/livechart` (`decay_placement.json`, Peak-Suche: Übergang und Kaskade).
  Ein Niveau trägt den Namen eines Isomers aus NUBASE, wenn die Energie passt (±1 keV bzw. 0,1 %) oder, bei
  abweichender Energie, die Halbwertszeit (Faktor 1,5). So erkennt NucDB 658 der 896 Isomere wieder; bei den übrigen
  widersprechen sich NUBASE und ENSDF (Al-34: Grundzustand und Isomer vertauscht), dann bleibt das Niveau ohne Namen.
- **Lokal ohne Importgrenzen:** `build --local` übernimmt alle ENSDF-Linien (auch unter 0,1 %) und die Strahlung
  aller Nuklide, die im Zwischenspeicher liegen, auch mit T½ < 1 s (dafür den Abruf oben einmal mit
  `--min-half-life 0` laufen lassen, ≈ 4700 Abfragen). Das Manifest nennt die Grenzen (`import`). In der Peak-Suche
  blendet „I ≥“ schwache Linien aus.
- **EGAF** (Prompt-Gammas mit Niveauschema, nur lokal): `pip install pyEGAF` bringt die Daten mit, `build --local` liest
  sie. Gibt es ein Target auch in der Excel-Liste (PGAA-XLS), gilt EGAF; die Excel-Liste ist ein Auszug daraus
  (31 615 von 31 616 Linien wiedergefunden).
- Quellen mit `redistributable: false` (DDEP, PGAA, EGAF, ENSDF-LEVELS) gelangen nie in die verteilte Datenbank;
  `validate --distributable` meldet sie als Fehler. In der lokalen Datenbank hat DDEP Vorrang vor ENSDF
  und NUBASE, deshalb weichen dort einzelne Werte ab (K-40: 10,34 % statt 10,66 %). Das gilt auch für Betazweige und ihre mittlere Energie: Für LSC- und
  Dosisrechnungen ist die lokale Datenbank besser, „≈“ steht dort nur noch, wo auch DDEP nichts Genaueres nennt.
  Wer DDEP vor Paket 1.9.0 geladen hat, lädt es einmal neu (`nucdb local` weist darauf hin).
- **DDEP** (Bedingungen des LNHB in `DATA-LICENSE.md`: nicht in verkaufter Software, keine Weitergabe, Zitat je
  Nuklid, aktueller Stand): Der Editor zeigt bei DDEP-Nukliden die Veröffentlichung der Auswertung in der Kopfzeile
  („Zitat DDEP“), ebenso `nucdb show`. `nucdb ddep-check` vergleicht `db-source/ddep` mit der Nuklidtabelle und den
  Meldungen des LNHB; `nucdb ddep-check --update` lädt einen neuen Stand (der alte wird ersetzt, keine Historie),
  danach `nucdb build db-local --src db-source --local`. Neue Bände der LNHB-Tabelle ohne Literaturangabe meldet der
  Befehl; sie gehören dann in `VOLUMES` in `nucdb/importers/ddep.py`.
- **ENDF/B-VIII.1** (`db-source/endf-b8.1/neutrons-version.VIII.1.tar.gz`, 344 MB, NNDC; `--download`
  lädt es und prüft die SHA-1): Der Importer `nucdb.importers.endf` berechnet σ(n,γ) bei 0,0253 eV
  aus Datei 3 (MT=102) plus Resonanzbeitrag (MLBW, Reich-Moore, R-Matrix Limited), nur mit der
  Standardbibliothek. Abgleich mit der veröffentlichten ENDF/B-VIII.1-Tabelle (Pritychenko,
  ADNDT 163 (2025) 101708, bei 293 K): 498 von 528 Nukliden auf 0,1 %, 524 auf 1 % genau.
  Abweichungen über 1 %: Pm-144 (−12 %), Pb-207 (+7 %), Mo-95 (−4 %; der eigene Wert 13,39 b
  trifft den Atlas-Wert 13,4 b). Sr-88 fehlt (R-Matrix mit Untergrund, nicht umgesetzt).
  Direkt nachschlagen: `python -m nucdb.importers.endf <archiv> Co-59 Au-197`.

## 8. Eigenes Programmpaket (ohne Python)

Wer NucDB ohne Python-Installation nutzen will, baut sich daraus selbst ein Programmpaket.
Veröffentlicht werden keine – nur der Quellcode.

```
python -m venv .venv
.venv/bin/python -m pip install -e ".[gui,chart,bundle]"      # Windows: .venv\Scripts\python …
.venv/bin/python tools/make_exe.py                            # --no-chart: ohne Nuklidkarte
.venv/bin/python tools/make_exe.py --appimage                 # Linux: zusätzlich ein AppImage
```

Ergebnis: Ordner `dist/NucDB/` mit dem Programm `NucDB` (Windows: `NucDB.exe` und `nucdb-cli.exe`) und daneben
`dist/NucDB-<version>-linux-x86_64.zip` bzw. `NucDB-<version>-windows-x64.zip`, mit `--appimage` außerdem
`dist/NucDB-<version>-x86_64.AppImage` (braucht `appimagetool` im PATH oder in `APPIMAGETOOL`). Enthalten sind Editor,
Plots, Nuklidkarte, Kommandozeile, Übersetzungen, die mitgelieferte Datenbank, die HTML-Doku und unter `licenses/` die
Lizenztexte aller mitgepackten Bibliotheken (Qt/PySide6 LGPL, PyMuPDF AGPL …). Gebaut wird für das System, auf dem man
baut (Windows-Paket nur unter Windows). Nichts ist signiert; Windows warnt beim ersten Start (SmartScreen: „Weitere
Informationen“ → „Trotzdem ausführen“).

Ohne Argumente öffnet `NucDB` den Editor, mit Argumenten arbeitet es als Kommandozeile: `NucDB info`,
`NucDB find 609.3`, `NucDB editor ORDNER`. Unter Windows hat das Fenster-Programm keine Konsole; dort für die
Kommandozeile `nucdb-cli.exe` nehmen. Das Paket findet seine Datenbank selbst (Abschnitt 2): ohne NucOffice die
eingepackte, mit NucOffice dessen Datenordner; andere über *Datei → Datenbank wählen …*. Einstellungen liegen im
Benutzerordner, das Paket selbst bleibt unverändert.

`NucDB --selftest` (Windows: `nucdb-cli.exe --selftest`) prüft ohne Fenster Datenbank, Doku, Übersetzungen,
Kommandozeile, den Start des Editors und die Nuklidkarte samt Probe-Kachelung; `make_exe.py` führt ihn nach dem Bauen
aus.

Weitergabe: NucDB steht unter GPL, PyMuPDF unter AGPL, Qt unter LGPL, die Daten unter DATA-LICENSE.md – Quellcode und
Lizenzen gehören dazu.

## 9. Release

1. Version in `pyproject.toml` und `src/nucdb/__init__.py` setzen, `CHANGELOG.md` ergänzen;
   bei Formatänderungen auch Spezifikation und `SCHEMA_VERSION` (Semver-Regel der Spezifikation).
2. `python tools/make_release.py` prüft Versionen, Tests und Weitergabefähigkeit und baut nach
   `dist/`: Wheel, Quellpaket, `nucdb-data-<data_version>.zip` und `SHA256SUMS`.
3. Commit, Tag `vX.Y.Z` und Push. Der Workflow `.github/workflows/release.yml` baut dasselbe auf
   GitHub und legt das Release mit den Dateien und dem Abschnitt aus `CHANGELOG.md` an.

## 10. Lizenz und Quellen

Code: GPL-3.0-or-later. Daten: Der eigene Anteil von NucDB steht unter CC BY 4.0, für die übernommenen
Werte gelten die Bedingungen der jeweiligen Quelle (`DATA-LICENSE.md`, `sources.json`). Nennung in jedem
Tool, das Werte anzeigt oder exportiert:

> Nukliddaten: NucDB, nach ENSDF (IAEA LiveChart of Nuclides), NUBASE2020, AME2020 und
> ENDF/B-VIII.1 (NNDC).

Wer Atomgewichte oder Molmassen von Elementen anzeigt, nennt zusätzlich „Atomgewichte: CIAAW (IUPAC)“.
