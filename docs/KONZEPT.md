# nc-database-editor – Projektnotizen & Konzept

Stand: 2026-11-20 · Status: **Planung, noch keine Implementierung**

## 1. Ziel (Anforderungen wie besprochen)

- Python-Tool zur Pflege einer **Nukliddatenbank**: lesen, durchsuchen, ändern.
- Versioniert mit git, später auf GitHub; soll später in **NucOffice** aufgenommen werden.
- **Plotten** ausgewählter Größen gegen sinnvolle Achsen (Z, N, A, …), z. B. Massendefekt-Plot.
  Die gnuplot-Vorlage `plotmass.gp` + `nuclide_masses.csv` sind nur Anregung (CSV ungeprüft);
  Werte sollen aus den Primärquellen kommen.
- Die Datenbank wird von anderen Tools **gelesen**: plotSPE, plotRDE/radonlab, ActivityPartitioner.
- **Herkunft (Quelle) jedes Wertes** speicherbar. Herkunft der Excel-Files klärt der Nutzer noch.
- **Leicht erweiterbar** um neue Nuklid-Eigenschaften.
- **Prompt-Gammas separat** speichern (stören sonst die Auswertung normaler Zerfallsspektren,
  stehen aber für Prompt-Gamma-Spektren in plotSPE zur Verfügung).
- **Spezifikation** der Datenbank (`docs/NUCDB-SPEC.md`), die in den anderen Projekten eingelesen
  wird, damit alle Tools die DB konsistent nutzen.

## 2. Gesichtete Quelldaten (`db-source/`)

| Datei | Inhalt | Umfang | Bemerkungen |
|---|---|---|---|
| `Liste-Daten-Elemente.xls` | Z, Symbol, Name, Atomgewicht, therm. Einfangquerschnitt (Element) | 85 Elemente | **Z 84–89 und 91 fehlen** (Po, At, Rn, Fr, Ra, Ac, Pa) – relevant für Radon! 43 Zahlwerte als Text gespeichert. |
| `Liste-isotope-häufigkeiten.xls` | Isotop, Z, A, Häufigkeit %, σ(b), g-Faktor, N(gammas) | 287 Isotope, 83 Elemente | nur natürlich vorkommende Isotope |
| `Liste-Gammas-Zerfall.xls` | Zerfallsgammas von **Aktivierungsprodukten**: E(γ), σγ (partieller Querschnitt), T½, k0 | 3382 Linien, 124 Nuklide (Z 7–92) | siehe Hinweis unten |
| `Liste-promptgammas.xls` | Prompt-Gammas nach (n,γ): Target A, Produkt, E(γ), σγ, k0 | 31 616 Linien, 245 Produktnuklide (Z 1–92) | |
| `Nuklidkarte.pdf` | Karlsruher Nuklidkarte (Scan, 2007) | 1 Seite | **reines Rasterbild** (16224×11403 px, 350 dpi), kein Text extrahierbar |

### Einschätzung der Excel-Files

Format und Spalten (A=Target, Isotope=Produkt, T=`p`/`d`, Sigma, k0, „Text/Value/Uncertainty“)
entsprechen sehr wahrscheinlich der **IAEA-Datenbank „Database of Prompt Gamma Rays from Slow
Neutron Capture for Elemental Analysis“** (IAEA STI/PUB/1263, 2007, Choi/Firestone et al.,
Budapest-PGAA-Gruppe). → Vom Nutzer zu bestätigen; dann als Quelle eintragen.

**Wichtig für plotSPE:** Die Datei `Liste-Gammas-Zerfall.xls` enthält **keine Emissions­wahr­schein­lich­keiten pro Zerfall (Iγ)**,
sondern partielle Aktivierungsquerschnitte σγ (b) und k0-Faktoren – also Daten für die
Neutronenaktivierungsanalyse. Außerdem fehlen alle natürlichen Radionuklide, die für
Umwelt-/Radonspektren zentral sind (K-40, Pb-214, Bi-214, Pb-210, Pb-212, Tl-208, Ra-226, Cs-137, …).
→ Für normale Zerfallsspektren und Zerfallsketten braucht es eine **zusätzliche Quelle**
(Vorschlag: ENSDF / IAEA LiveChart, NUBASE2020, ggf. DDEP).

### Datenqualität / Import-Fallstricke

- Gemischte Typen: Zahlen teils als Float, teils als Text (`'27.20'`), teils leer.
- Isotopnamen mit Leerzeichen-Padding (`' 16-N '`, `'239-U '`) → normalisieren.
- Werte liegen dreifach vor: Originaltext mit Unsicherheit in Klammern (`787.2(6)`), Wert, Unsicherheit.
  → Originaltext beim Import mit speichern (Nachvollziehbarkeit), Wert/Unsicherheit numerisch.
- Halbwertszeiten als Text mit Einheit (`'1.69 MS'`, `'1.265E+9 Y'`) plus bereits in Sekunden.
- Zwei Header-Zeilen (Zeile 0 Gruppe, Zeile 1 Unterspalte).

### Nuklidkarte (PDF)

Rasterbild der Karlsruher Nuklidkarte – Werte nur per OCR zugänglich (kleine Schrift auf
farbigem Grund → fehleranfällig). Außerdem urheberrechtlich geschütztes Produkt.
**Empfehlung:** Massen, Halbwertszeiten, Zerfallsarten aus maschinenlesbaren, frei
zitierbaren Evaluationen importieren (**AME2020** für Massen, **NUBASE2020** für T½/Zerfallsarten/Isomere),
die Nuklidkarte nur zum stichprobenartigen Gegenprüfen nutzen.

### gnuplot-Vorlage `plotmass.gp`

(Seit 2026-12-01 mit `nuclide_masses.csv` nicht mehr im Repository, nur noch lokal in `archive/`; ersetzt durch
`nucdb plot ba` bzw. `nucdb plot mass_excess`.)

- Rechnet `Z·m_p + N·m_n − M_atom` mit **Atom**masse aber **Proton**masse → die Elektronenmassen
  (Z·0.000549 u) fehlen; korrekt wäre `Z·m(¹H) + N·m_n − M_atom`.
- Üblicher und aussagekräftiger: **Bindungsenergie pro Nukleon B/A in MeV gegen A** (Fe/Ni-Maximum),
  zusätzlich Massenexzess gegen A/Z. Wird als Plot-Preset vorgesehen.
- `nuclide_masses.csv`: 74 stabile Nuklide, N+Z=A überall konsistent; Werte trotzdem nicht übernehmen.

## 3. Architektur-Vorschlag

### Speicherformat: SQLite (eine Datei)

- In Python-Standardbibliothek enthalten, von jeder Sprache lesbar, eine Datei zum Verteilen,
  Transaktionen, Views.
- Für git: binäre DB lässt sich schlecht diffen → zusätzlich deterministischer **Text-Dump**
  (CSV je Tabelle oder SQL) im Repo, der bei jedem Speichern/Release erzeugt wird (offene Frage F3).

### Datenmodell (Details in der Spezifikation)

- `elements`, `nuclides` (Z, A, Isomerzustand) als Stammdaten.
- **Skalare Eigenschaften generisch** in `nuclide_values` (Nuklid × Größe × Quelle), Größen in
  Registry-Tabelle `quantities` (Name, Einheit, Beschreibung). → Neue Eigenschaft = neuer Eintrag
  in `quantities`, **kein Schemaumbau**. Mehrere Werte aus verschiedenen Quellen möglich, einer
  davon `preferred`.
- Komfort-View `v_nuclides` pivotiert die bevorzugten Werte in Spalten (einfaches Lesen für Konsumenten).
- Linienlisten als eigene Tabellen: `decay_gamma_lines`, **`prompt_gamma_lines` (separat)**.
- `decay_modes` (Mutter → Tochter, Verzweigungsverhältnis) für Zerfallsketten (radonlab, ActivityPartitioner).
- `sources` (Zitat, URL, Version, Lizenz, Datei-Hash, Abrufdatum) – jede Datenzeile hat `source_id`.
- `change_log` – jede Änderung über das Tool wird protokolliert (wer, wann, alt → neu, Kommentar).
- `meta` mit `schema_version` (semver) für Kompatibilitätsprüfung der Konsumenten.

### Python-Paket

```
nc-database-editor/
  src/nucdb/          # Bibliothek: Lesen/Schreiben, Nuklidnamen-Parser, Einheiten
    importers/        # je Quelle ein Importer (iaea_pgaa_xls, ame2020, nubase2020, livechart …)
    plotting/         # matplotlib-Plots + Presets
    cli.py            # Kommandozeile
    gui/              # Editor-Oberfläche (Toolkit offen, siehe F1)
  data/nucdb.sqlite   # erzeugte DB (oder als Release-Asset)
  data/dump/          # Text-Dump für git-Diffs
  db-source/          # Rohdaten (unverändert, nur gelesen)
  docs/
  tests/
```

- Konsumenten (plotSPE etc.) können **das Paket `nucdb` als Lese-Bibliothek importieren** statt
  SQL selbst zu schreiben → eine Stelle für Namensnormalisierung, Einheiten, Filter.
  Die Spezifikation beschreibt trotzdem die SQL-Ebene (für Nicht-Python-Nutzung).
- Importe sind **reproduzierbar**: DB lässt sich jederzeit aus `db-source/` + Importern neu bauen;
  manuelle Korrekturen landen als eigene Quelle („manual“, mit Kommentar) und überleben Neuimporte.

### Funktionen des Tools (Entwurf)

- Browsen/Suchen/Filtern (Nuklid, Element, Energiefenster, Mindestintensität).
- Bearbeiten mit Pflichtangabe der Quelle, Änderungsprotokoll, Undo über change_log.
- Peak-Identifikation: „welche Linien liegen bei E ± ΔE?“ – getrennt nach Zerfall/Prompt.
- Plotten: beliebige Größe X gegen Y aus `v_nuclides`; Presets: B/A vs A, Massenexzess,
  Nuklidkarte (N–Z, eingefärbt nach Zerfallsart oder log T½), Häufigkeiten, Querschnitte.
  Export PNG/PDF/SVG + Daten-CSV (auch gnuplot-tauglich).
- Import/Export: CSV, JSON; Validierung (N+Z=A, Häufigkeitssumme je Element ≈ 100 %,
  Intensitäten ≤ 1, Einheitenprüfung).

## 3a. Entscheidungen (2026-11-20, Runde 2) – haben Vorrang vor Abschnitt 3

- **Name:** NucDB. **Lizenz Code:** GPL-3.0. **GUI:** PySide6 (wie NucOffice, s. `../NucOffice/PLAN.md`).
  **Doku:** HTML.
- **Quellen:** AME2020 (Massen), NUBASE2020 (T½, Zerfallsarten, Isomere), IAEA LiveChart/ENSDF
  (Iγ pro Zerfall, Zerfallsketten) werden eingebunden. Die PGAA-Excel-Files liefern nur
  Prompt-Gammas, NAA-Daten (σγ, k0), Häufigkeiten und Element-Querschnitte; fehlende
  Zerfallsdaten/Elemente kommen aus den neuen Quellen.
- **Speicherformat: JSON** statt SQLite – Ordner mit einer JSON-Datei pro Datenart, ein Datensatz
  pro Zeile (git-diffbar, mit jedem Editor bearbeitbar). Details in `NUCDB-SPEC.md` v0.2.
  Die Lese-API darf intern einen Cache/Index bauen, das ist kein Speicherformat.
- **Prompt-Gammas** in eigener Datei `prompt_gamma_lines.json`, wird nur bei Bedarf geladen.
- **511 keV und 1022 keV** (sowie Escape-Peaks, Pb-Röntgenfluoreszenz) in `special_lines.json`.
- **Keine Umgebungsvariable:** Fundort = Pfad aus Tool-Einstellung → NucOffice-Datenordner →
  mitgelieferte Momentaufnahme im Paket. NucOffice übernimmt die Verteilung (muss dort in
  `PLAN.md` ergänzt werden: Registry-Eintrag für Daten bzw. „Daten-Paket“).
- **Keine Benutzerverwaltung**, nur Befugte bearbeiten; Änderungsprotokoll ohne Benutzerfeld.
- **Nuklidkarte:** Es gibt eine Textfassung (keine Texterkennung nötig). Wegen Datenbankrecht
  (§ 87a ff. UrhG) aber **nicht als Massenquelle** verwenden, nur für Stichproben-Gegenprüfung.
- **gnuplot-Vorlage** korrigiert: Wasserstoff-Atommasse statt Protonenmasse.

### Erkenntnisse aus den Konsumenten-Projekten

- **plotSPE** hat `plotspe/core/data/nuclides.json` (Format `plotspe-nuclides-v1`) mit
  **DDEP**-Daten (LNHB Lara): T½ und Gammalinien ≥ 0.5 %, Intensitäten in %.
- **ActivityPartitioner** hat `activity_partitioning/data/nuclides.json` (T½ + Zerfallswege mit
  Anteilen, stabile Endprodukte ausdrücklich), Nutzer können in der GUI eigene Nuklide anlegen
  (`user_db_path()`, Umgebungsvariable `ACTPART_DB`). Wird als PyInstaller-Build verteilt.
- **radonlab** (`radonEYE/src/radonlab/physics/constants.py`) hat Halbwertszeiten (Rn-222, Pb-212)
  fest im Code.
→ Alle drei sollen später auf NucDB umgestellt werden; Migrationspfad für eigene Nutzer-Nuklide
  nötig (s. Fragen).

## 4. Offene Fragen (an Nutzer)

Stand Runde 2 – erledigt: F1 (PySide6-GUI), F3 (JSON in git, s. u.), F4 (ja), F6 (NucOffice),
F7 (keine Benutzer), F8 (NucDB, GPL-3.0, HTML-Doku). Neue/offene Fragen siehe Abschnitt 6.

### Alte Fragen (Runde 1)

- **F1** Was ist NucOffice technisch (Python? GUI-Toolkit – PySide6/Qt, Tkinter, Web)? Soll der
  Editor eine GUI bekommen oder reicht zunächst Bibliothek + CLI?
- **F2** Herkunft der Excel-Files – IAEA PGAA-Datenbank 2007? (Vermutung, s. o.) → **geklärt 2026-12-18**: IAEA STI/PUB/1263, per Linienvergleich mit EGAF bestätigt (Abschnitt 14, Schritt 4). Weitergabe weiter ungeklärt, bleibt lokal.
- **F3** Git-Strategie: SQLite-Datei ins Repo + Text-Dump, oder DB nur als Release-Asset?
- **F4** Zusätzliche Quellen einbinden (AME2020, NUBASE2020, ENSDF/LiveChart für Iγ pro Zerfall
  und Zerfallsketten)? Ohne diese fehlen Radon-Folgeprodukte komplett.
- **F5** Welche Daten brauchen plotSPE, radonlab, ActivityPartitioner konkret (z. B. Röntgenlinien,
  Annihilationslinie, Summenpeaks, Dosiskoeffizienten, Alpha-Energien für radonlab)?
- **F6** Wo soll die DB bei den Konsumenten liegen (Umgebungsvariable, NucOffice-Konfig, mitgeliefert)?
- **F7** Wer editiert – nur du, oder mehrere Personen (Bedarf an Benutzernamen/Review im change_log)?
- **F8** Paket-/Repo-Name: `nucdb`? Lizenz des Repos? Englische oder deutsche Doku/Oberfläche?

## 3b. Entscheidungen (2026-11-20, Runde 3) – Design steht in `NUCDB-SPEC.md` v0.3

- G1 **DDEP bevorzugt**, sonst ENSDF/LiveChart (Feld `decay_source` je Nuklid). *Seit 2026-12-16 nur noch in
  lokalen Datenbanken, siehe Abschnitt 16.*
- G2 **Overlay** für Nutzereinträge, gemeinsam für alle Tools. Von Beginn an wird eine
  **umfangreiche Offline-DB** mitgeliefert.
- G3 Daten unter **CC BY 4.0**, Code unter GPL-3.0. *Berichtigt 2026-12-16: CC BY 4.0 nur für den eigenen
  Anteil, siehe Abschnitt 16.*
- G4 PGAA-Excel **auf Eis**: Die Quelle bekommt `redistributable: false`, `db-source/` steht in
  `.gitignore`, und `prompt_gamma.json` bleibt in der verteilten DB vorerst leer
  (freie Alternative prüfen: IAEA EGAF).
- G5 **Alle NUBASE2020-Nuklide**, Zerfallsstrahlung ab 0,1 % Intensität.
- G6 Spezifikation als Markdown **und** als HTML in der Doku.
- G7 Alpha, Beta (Endpunkt = E_max, plus mittlere Energie, Übergangstyp für LSC-Spektrenform),
  Konversions- und Auger-Elektronen, Röntgen: **alles aufnehmen**, jeweils in eigener Datei.
- G8 Editor-GUI mit PySide6. Die Lese-Bibliothek kommt nur mit der Standardbibliothek aus und
  lädt Dateien erst bei Bedarf.
- **Karlsruher Nuklidkarte: komplett weggelassen.**
- Verteilung: Die Spezifikation deckt beides ab – Verteilung durch NucOffice und eine
  Momentaufnahme im Paket. Was genutzt wird, entscheidet sich später.
- Git: Repo lokal initialisiert, `origin` = `git@github.com:symbio-n0mad/NucDB.git`.
  Noch kein Commit und kein Push.

## 6. Offene Fragen (Runde 2) – erledigt durch 3b

- **G1 DDEP:** plotSPE nutzt schon DDEP (Goldstandard für Gammaspektrometrie). DDEP als bevorzugte
  Zerfallsquelle für die ~220 dort evaluierten Nuklide, LiveChart/ENSDF für den Rest?
- **G2 Eigene Nuklide der Nutzer** (ActivityPartitioner erlaubt das): Zentrale DB schreibgeschützt +
  lokale „Ergänzungsdatei“ pro Nutzer, die die Lese-API darüberlegt?
- **G3 Lizenz der Daten:** Daten separat unter CC BY 4.0 (Code GPL-3.0) mit Quellenliste?
- **G4 PGAA-Excel:** Herkunft (IAEA 2007?) und Weitergabe-Erlaubnis klären, bevor die DB mit diesen
  Daten öffentlich auf GitHub liegt. Herkunft geklärt 2026-12-18 (IAEA STI/PUB/1263), Weitergabe nicht: bleibt lokal.
- **G5 Umfang:** alle ~3400 Nuklide aus NUBASE oder nur Nuklide mit T½ > Grenze / nur relevante?
  (Größe der Zerfallslinien-Datei: alle ≈ 10–20 MB, Schnitt ≥ 0.1 % deutlich kleiner.)
- **G6 Spezifikation:** als Markdown belassen (gut für andere Projekte/Claude lesbar) und zusätzlich
  als HTML in die Doku übernehmen?
- **G7 Weitere Strahlungsarten:** Alpha-Energien/-Intensitäten (radonlab: Po-218/Po-214/Po-212?),
  Beta-Endpunktenergien, Röntgenlinien gleich mit aufnehmen?
- **G8 Pakete:** `nucdb` (schlanke Lese-Bibliothek, keine GUI-Abhängigkeit) und Editor-GUI im selben
  Repo als Extra `nucdb[gui]` – einverstanden?

## 5. Nächste Schritte (wenn Umsetzung startet)

1. Fragen F1–F8 klären, Spezifikation auf v1.0 heben.
2. `git init`, Paketgerüst, GitHub-Repo verknüpfen.
3. Schema + Migrationen, Importer IAEA-PGAA (4 Excel-Files).
4. Importer AME2020/NUBASE2020 (+ ENSDF/LiveChart falls gewünscht).
5. Lese-API + CLI, Plot-Presets, dann Editor/GUI.
6. Spezifikation in plotSPE / radonlab / ActivityPartitioner einspielen.

## 7. Ergänzung (2026-11-20, Runde 4): Einheiten

- Man soll Halbwertszeiten und Zerfallskonstanten in beliebigen gängigen Einheiten eingeben und
  anzeigen können.
- **Zuständig ist das Paket `nucdb` (`nucdb.units`)**, nicht jedes Tool einzeln. In der DB bleibt
  alles in festen Einheiten (T½ in s). Details: `NUCDB-SPEC.md` Abschnitt 6a (Spec v0.4).
- Die bestehenden Einheiten-Module in ActivityPartitioner und plotSPE werden bei der Umstellung
  ersetzt. Sie sind brauchbare Vorlagen (Dezimalkomma, Einheitentabellen).

## 8. Etappenplan (Stand 2026-11-23)

1. **Etappe 1 – Grundlage (erledigt):** Paketgerüst (`pyproject.toml`, GPL-3.0, Daten CC BY 4.0),
   `nucdb.names` (Nuklidnamen), `nucdb.units` (Einheiten), `nucdb.fileformat` (kanonisches JSON),
   Lese-API `NucDB` mit Overlay (`db.user`), Validierung, CLI `nucdb`, Grunddatenbank in
   `src/nucdb/data/` (Elemente, Größen, Sonderlinien 511/1022 keV, Escape, Pb-Röntgen), Tests.
2. **Etappe 2 – Importer AME2020 + NUBASE2020 (erledigt):** 4454 Nuklide (253 stabil, 896 Isomere),
   Massen, Bindungsenergie, Q-Werte, T½, Spin/Parität, Häufigkeiten, 7369 Zerfallsarten.
   `nucdb import amdc2020 src/nucdb/data --src db-source/amdc2020 --download`.
   Isomer-Regel T½ ≥ 1 ms (gebräuchliche Namen). 16 Warnungen der Prüfung sind Eigenheiten der
   NUBASE-Daten (z. B. Verzweigungssumme ≠ 100 % bei Pt-182, Zn-54).
3. **Etappe 3 – Importer DDEP + IAEA LiveChart (erledigt):**
   - DDEP (Lara-Archiv): 251 Nuklide (davon 17 nur aus Mutter-Dateien, z. B. Th-227, I-132, U-233),
     T½, Zerfallsarten, Gamma/Röntgen, Alpha. α-Anteile in Lara gekürzt → als Rest berechnet. Betazweige aus `All-nuclides_Ensdf.zip` (seit 2026-12-30).
     Jahresdefinition DDEP = tropisches Jahr (aus Jahres- und Sekundenangaben bestätigt).
   - ENSDF über LiveChart-API (8902 Abfragen, Zwischenspeicher `db-source/livechart/`): alle Nuklide
     mit T½ ≥ 1 s, Gamma/Röntgen ≥ 0,1 %, Alpha, Beta⁻/⁺ (Endpunkt, Mittel, Übergangstyp),
     Elektronen. Zustände über Halbwertszeit, Spin und Energie gemeinsam zugeordnet (seit 2026-12-30).
   - Gesamt: ≈ 96 000 Gamma-/Röntgenlinien, 18 000 Beta-Zweige, 24 000 Elektronen-, 1700 Alphalinien;
     Datenbank 32 MB (JSON). Neuaufbau: `nucdb build src/nucdb/data --src db-source`.
   - Peak-Suche mit Bewertung (Intensität × Abstand), Kandidatenfilter, ANN-Linien ausgeblendet.
   - 28 Warnungen der Prüfung = Eigenheiten der Quellen (Verzweigungssummen, Intensitäten > 100 %).
4. **Etappe 4 – PGAA-Excel, nur lokal (erledigt):** `nucdb build db-local --src db-source --local`
   ergänzt 31 616 Prompt-Gammas, 3382 NAA-Aktivierungslinien (eigene Datei `activation_gamma.json`),
   σ/g-Faktor/Häufigkeit von 287 Isotopen und Atomgewicht/σ von 85 Elementen. Quelle `PGAA-XLS` mit
   `redistributable: false`; `nucdb validate --distributable` verhindert die Weitergabe. Häufigkeiten
   bleiben aus NUBASE bevorzugt. Herkunft geklärt (2026-12-18, IAEA STI/PUB/1263); der Schlüssel bleibt `PGAA-XLS` (Spezifikation 1.x), freigegeben wird erst mit Erlaubnis.
5. **Etappe 5 – Editor-GUI (PySide6) (erledigt):** `nucdb editor` bzw. `nucdb-editor` (Extra `gui`).
   - Nuklidliste mit Suche (Name, Element, `Z=`, `A=`), Detailansicht mit Werten, Zerfallswegen und
     allen Strahlungsarten (wahlweise alle Quellen), Peak-Suche, Quellen, Änderungsprotokoll.
   - Ziel wählbar: **Ergänzungsdatenbank** (eigene Werte, Linien, Nuklide über `db.user`) oder
     **zentrale Datenbank** mit Quellenpflicht. Zentrale Änderungen gehen über den Kurationsordner
     `curation/` (`nucdb.curation`), werden sofort angewandt und bei `nucdb build` erneut – sie
     überstehen also jeden Neuaufbau. Entfernen braucht eine Begründung (`removals.json`).
   - Overlay-Einträge lassen sich mit einer echten Quelle in die zentrale Datenbank übernehmen
     (eigene Nuklide samt Werten, Zerfallswegen und Linien).
   - Nicht weitergebbare Quellen gelangen nie in eine weitergebbare Datenbank (auch nicht beim Build).
   - Spezifikation unverändert (1.1): Kurationsordner ist internes Pflegeformat.
   - **Eigene Nuklidkarte** (2026-11-25): Viewer aus `nebenprojekte/show-pdf.py` als
     `nucdb.gui.chartviewer` übernommen (Deep-Zoom-Kacheln, nur sichtbare Kacheln im Hintergrund
     laden). Kacheln im Benutzer-Cache statt neben der PDF, Aufbau in eigenem Thread mit
     Fortschrittsanzeige (Karlsruher Karte 16224 × 11403 px: ≈ 30 s einmalig, 74 MB). Kalibrierung
     je **Abschnitt**, weil große Karten aus versetzten Streifen bestehen (Karlsruhe: z. B. Streifen
     ab La, Z = 57); danach springt die Karte zum gewählten Nuklid, und ein Klick wählt das Nuklid
     im Editor. Mitgeliefert wird keine Karte (Abschnitt 2, Nuklidkarte).
6. **Etappe 6 – Plots (erledigt, 2026-11-29):** Paket `nucdb.plotting`.
   - `plotting.data` (nur Standardbibliothek): plotbare Größen (Z, N, A, N − Z, N/Z, B/A und Massenexzess
     in MeV, T½, Hauptzerfallsart als Kategorie, dazu automatisch jede Zahlengröße aus
     `quantities.json`), Auswahl Grundzustände/alle/Isomere und stabil/radioaktiv, Export CSV bzw.
     `.dat` für gnuplot (Kopf mit Spalten, Datenstand und Quellen).
   - `plotting.render` (matplotlib, ohne pyplot): Punkte oder Raster (Nuklidkarte N–Z), magische
     Zahlen, log. Achsen/Farbskala (log. Farbskala auf 2.–98. Perzentil begrenzt), Quellenvermerk im Bild
     (Daten CC BY 4.0).
   - Vorlagen: B/A gegen A, Massenexzess gegen A, Nuklidkarte nach Zerfallsart bzw. T½, T½ gegen A,
     Häufigkeit gegen A, σ gegen A (σ seit Datenstand 2026.11.4 aus ENDF/B-VIII.1, siehe Etappe 6b).
   - Editor-Tab „Plots“ (Klick zeigt das Nuklid im Datenfeld mit Bearbeiten, Mausrad zoomt), `nucdb plot`
     (`--list`, Vorlage oder `--x/--y/--color`, `-o` Bild oder Daten), Extra `plot`.
   - Hauptzerfallsart = Zweig mit dem größten Verzweigungsverhältnis (z. B. B-n → β⁻, B+p → β⁺/EC).
   - Spezifikation unverändert (1.2): Plots lesen nur über die Lese-API.
   **Etappe 6b – Einfangquerschnitte aus ENDF/B-VIII.1 (erledigt 2026-11-29):** Importer
   `nucdb.importers.endf` berechnet σ(n,γ) bei 0,0253 eV für 553 Nuklide aus der NNDC-Neutronen-
   bibliothek (frei weitergebbar), Quelle `ENDF-B-VIII.1`, bevorzugt vor PGAA. Resonanzintegrale
   (`resonance_integral_b`) noch offen: bräuchten die Rekonstruktion über den ganzen Energiebereich
   inkl. unaufgelöster Resonanzen.
   **Etappe 6c – Plots erweitert, Teil A (2026-12-03):** abgeleitete Größen (Z − N, gerade/ungerade,
   λ, lg T½, Anteil und partielle Halbwertszeit je Zerfallsart α/β⁻/β⁺/EC/SF, Qα in MeV, 1/√Qα, Z/√Qα,
   Separationsenergien Sₙ, S₂ₙ, Sₚ, S₂ₚ aus den Massenexzessen), Filter (Zerfallsart, gerade/ungerade,
   Bereiche für Z/N/A), Linien je Isotop/Isoton/Isobar, Ausgleichsgerade (gesamt oder je Gruppe, in den
   geplotteten Koordinaten), Vorlagen Geiger-Nuttall (1/√Qα je Element, Z/√Qα), Qα, T½ gegen N − Z,
   S₂ₙ gegen N, σ gegen N. Spezifikation unverändert.
   **Teil B (2026-12-03):** Formeln (`plotting.formula`, Whitelist-Syntaxbaum, `^` als Potenz, alles
   float gegen Überlauf-Hänger) direkt als Achse/Farbe und als Bedingung, eigene benannte Größen und
   Vorlagen in `plots.json` im Einstellungsordner (`plotting.store`, auch für `nucdb plot` und
   `nucdb formula`), gruppierte und durchsuchbare Größenauswahl (`gui/field_combo.py`), Dialoge
   `gui/formula_dialog.py`. **Teil C (2026-12-04):** Histogramm (`plotting.data.histogram`, gestapelt
   nach Kategorie, Export als Klassentabelle), Kategorien als Achse mit fester Streuung; dazu
   Zielhilfe beim Kalibrieren der Nuklidkarte (`chartviewer.paint_reticle`, 128 px, im Fenster gezeichnet
   mit Standard-Fadenkreuz darüber: Qubes OS leitet nur Standard-Cursor weiter, eigene Cursorbilder nicht).
   **Teil D (2026-12-08):** Größen `z_magic`, `n_magic`, `a_magic`, `doubly_magic`; Schalter „Magische Zahlen“
   hebt doppelt magische Nuklide in jedem Plot hervor (`render._doubly_magic`); Verbinden nach magischen
   Zahlen, stabil, Z − N, N − Z, N/Z (`data.group_keys`, ein Nuklid kann in mehreren Gruppen stehen);
   Mehrfachauswahl im Plot-Tab („Auswahl …“, ◀ ▶, Strg+Klick; `set_highlight(..., marked)`); Hinweis
   zur Rangfolge (`formula.PRECEDENCE_NOTE`); Knopf „Externe Nuklidkarte“ farbig abgesetzt.
   **Etappe 6d – Peak-Suche erweitert (2026-12-12):** Modul `nucdb.peaksearch` (Standardbibliothek,
   bewusst nicht Teil der Lese-API; `find_gammas` bleibt die zugesagte Schnittstelle) und Editor-Tab
   `gui/peak_tab.py`. Wählbare Listen (γ, Röntgen, 511 je β⁺-Strahler, Sonderlinien, Escape-Peaks, α,
   β⁻/β⁺ nach Endpunkt- oder Mittelenergie, Konversions-/Auger-Elektronen, Prompt-γ, Aktivierungslinien;
   Prompt/NAA immer als eigene Liste gekennzeichnet), Fenster ±/nur +/nur −/Bereich, Toleranz in keV, %
   oder × FWHM, mehrere Peaks mit Rangfolge nach erklärten Peaks, Kernfilter (T½, A, Z, N, Zustand,
   Zerfallsart, nur eigene Einträge, beliebige Größen/Formeln aus dem Plot-Tab), Nuklidgruppen
   (U/Th/Np-Reihen aus den Zerfallswegen, natürliche, Spalt-/Aktivierungsprodukte, Kette ab Nuklid, eigene
   Liste), Ansicht nach Nuklid mit Gegenprobe, Live-Suche, Voreinstellungen und letzter Zustand
   (QSettings), CSV/Zwischenablage, Mehrfachmarkierung in der Nuklidkarte (`ChartWindow.mark_nuclides`).
   Spezifikation unverändert.
7. **Etappe 7 – HTML-Doku, Release, Umstellung der Konsumenten** (plotSPE, radonlab, ActivityPartitioner).
   - **NucDB-Seite erledigt (2026-11-29, v1.3.0):** Handbuch `docs/HANDBUCH.md` als HTML-Startseite,
     `CHANGELOG.md`, `python -m nucdb`, Release-Werkzeug `tools/make_release.py` (Versionen, Tests,
     `validate --distributable`, Wheel, Quellpaket, `nucdb-data-<data_version>.zip`, `SHA256SUMS`),
     GitHub-Workflows `tests.yml` (3.11–3.13) und `release.yml` (Tag `v*` → GitHub-Release).
     Paketversion und Spezifikation sind getrennt nummeriert (1.3.0 implementiert Spezifikation 1.2).
   - **Offen: Umstellung der Konsumenten** in deren eigenen Projekten nach `NUCDB-INTEGRATION.md`
     (plotSPE über die Werkstatt, ActivityPartitioner, radonlab), jeweils mit `@v1.3.0`.
8. **Etappe 8 – Vorgaben der Tool-Familie** (NucOffice TOOL-SPEC 0.2, 2026-11-30; alle Punkte
   erledigt 2026-12-18; offen nur die Prüfung des Programmpakets unter Windows): siehe Abschnitt 12.
9. **Spezifikation 1.3 – Molmassen und Atomgewichte** (2026-12-01, erledigt, Paket 1.4.0): siehe
   Abschnitt 13.
10. **Später – Eingabeformular für eigene Prompt-Gammas** (vorgemerkt 2026-12-12): im Editor
    Prompt-Gammas (und Aktivierungslinien) in die Ergänzungsdatenbank eintragen und löschen, statt
    `prompt_gamma.json`/`activation_gamma.json` von Hand anzulegen. Braucht Schreibfunktionen in
    `db.user` (Spezifikation 8, MINOR-Erweiterung) und einen Dialog wie `EmissionDialog`.
11. **Etappe 9 – Bedienung, Quellenwahl, Nachschlagen, Zerfallsreihen** (geplant 2026-12-16; Schritte 1 bis 5
    erledigt 2026-12-18; Schritt 6 erledigt 2026-12-18; Release 1.6.0 am 2026-12-18): siehe Abschnitt 15.
12. **Etappe 10 – Niveauschemata und Prompt-Gammas** (geplant 2026-12-16): siehe Abschnitt 14.
13. **Gesamtprüfung des Programms** (2026-12-19): rund 70 Funde in sechs Paketen behoben, dazu Spezifikation 1.6
    (gekürzte Zerfallsanteile) und T½-Filter mit Mutternukliden in der Peak-Suche; Release 1.7.0 am 2026-12-19; 1.7.1 am 2026-12-24 (Datenstand 2026.12.3 ohne doppelte Röntgenlinien, schnelleres Niveauschema).
14. **Etappe 11 – nicht weitergebbare Quellen beim Nutzer laden** (geplant 2026-12-25: DDEP, EGAF, PGAA aus eigener
    Datei; Niveaus vorerst nicht, später evtl. als ZIP im Release; umgesetzt 2026-12-25: `nucdb local`, Editor
    *Datei → Quellen selbst laden …*, lokale Datenbank des Nutzers, Spezifikation 1.7; Release 1.8.0 am 2026-12-28): siehe Abschnitt 17.
15. **Inhaltliche Prüfung der Daten** (2026-12-30): Isomer-Zuordnung von ENSDF berichtigt, Aktivierungsprodukte dem Isomer
    zugeordnet, Kennzeichen für Doppellinien und unmögliche EGAF-Werte (Spezifikation 1.8), erste Kurationseinträge
    (In-115m, Pt-182), Plausibilitätsprüfungen in `nucdb validate` (`src/nucdb/plausibility.py`); danach Detailprüfung häufig genutzter Nuklide (Cl-36, Pu-242, Tc-99 berichtigt, Sammelzeilen gekennzeichnet, DDEP-Zerfallswege ergänzt); lokal auch Betazweige aus DDEP (`importers/ddep_beta.py`); Datenstand 2026.12.7, Release 1.9.0 am 2026-12-30.
16. **Etappe 12 – Spaltausbeuten, Strahlenschutz, Abschirmung, Beta/LSC** (geplant 2026-12-29, Beginn nach der
    Konsistenzprüfung des Bestands): siehe Abschnitt 18.

## 9. Spezifikation 1.0 (2026-11-24)

- `docs/NUCDB-SPEC.md` ist als **1.0** festgeschrieben (Zusagen in Abschnitt 10), dazu
  `docs/NUCDB-INTEGRATION.md` mit den Umstellungsschritten für plotSPE, ActivityPartitioner,
  radonlab, das LSC-Tool und NucOffice. HTML-Fassung: `docs/html/` (`tools/build_docs.py`).
- Neu vor dem Festschreiben: `isomer_feeding.json` (297 Fütterungen aus der ENSDF-Niveaubilanz,
  z. B. Mo-99 → Tc-99m 87,8 %), automatisch in `decay_modes()`/`chain()` angewandt.
- Lizenz entschieden (2026-11-24): alles GPL-3.0-or-later, auch plotSPE (Sebastian hat zugestimmt).
- Offen: erster Push und Release-Tag `v1.0.0` (Tools binden `nucdb @ git+…@v1.0.0` ein).

## 10. Spezifikation 1.1 (2026-11-24)

- Wunsch aus plotSPE (werkstatt/VORMERKUNGEN.md): gefundene Peaks als eigene Linien speichern.
  Format konnte das schon (Overlay darf alle Dateien enthalten); ergänzt wurde nur die Schreib-API:
  `db.user.add_gamma`/`remove_gamma`, allgemein `add_emission`/`remove_emission`, `emissions`.
- Dazu Sperre gegen gleichzeitiges Schreiben (`.lock`, `OverlayLockedError`) und
  `overlay_changed()`/`reload_if_changed()` für laufende GUIs.
- Voll kompatibel zu 1.0 (MINOR); Tools binden künftig `@v1.1.0` ein.

## 11. Spezifikation 1.2 (2026-11-26)

- Rückmeldung eines Konsumenten-Tools (Migration von ICRP-107-Altdaten, 125 Nuklide geprüft, kein
  Datenfehler; 35 Halbwertszeiten weichen um > 0,1 % von ICRP-107 ab, erwartbar).
- Lücke: eigene Zerfallswege gingen nur für eigene Nuklide. Neu `db.user.set_decays`/`remove_decays`
  (plus `decays`, `has_own_decays`): Overlay-Zweige ersetzen alle zentralen Zweige des Nuklids,
  ohne Isomer-Aufteilung. Editor: Zerfall-Tab mit Ziel Overlay; Kuration übernimmt sie als Art
  „Zerfallswege“ (`Curation.set_decays` setzt dabei `decay_source`).
- Ketten an „praktisch stabilen“ Nukliden beenden: `chain(stable_above_s=…)`,
  `Chain.practically_stable`, `Nuclide.practically_stable()`, Konstante `PRACTICALLY_STABLE_S`
  = 10¹⁵ a (Bi-209 2·10¹⁹ a endet, In-115 4,4·10¹⁴ a nicht). Daten unverändert.
- Spec 4.6a: Th-234-Beispiel Rohdaten (Pa-234 100 %) gegen effektiv (Pa-234 0,0067).
- Nicht übernommen: Rechenrauschen bei U-238 war mit der aktuellen DB nicht nachstellbar;
  Hinweis auf `Value.text` in INTEGRATION 3.3.
- Voll kompatibel zu 1.1 (MINOR); Tools binden künftig `@v1.2.0` ein.

## 12. Vorgaben der Tool-Familie (TOOL-SPEC 0.2, 2026-11-30)

Vorgabe: `~/Code/NucOffice/docs/TOOL-SPEC.md` 0.2, Abschnitte 7–12 (alle Tools eigenständig,
NucOffice optional; GUI + CLI; Oberfläche Englisch, Deutsch umschaltbar; Hell/Dunkel; Hilfe im
Programm; ausführliche HTML-Doku mit Formeln; Programmpaket für Linux und Windows).
Gilt für Editor, Plots und Nuklidkarte. Die Lese-API bleibt reine Standardbibliothek –
Übersetzungen und Farbschema gehören nur in `nucdb.gui`.

| Vorgabe | Stand | Zu tun |
|---|---|---|
| Eigenständig (7) | ✅ Grunddatenbank im Paket | – |
| Kommandozeile (8) | ✅ `nucdb`, `--help`, `--version`, `--lang en\|de` und `NUCDB_LANG` (sonst Systemsprache), Meldungen und Hilfe über denselben Katalog wie der Editor (`i18n.tr`, ohne Qt), `--force` beim Überschreiben, Rückgabewerte, kein Qt-Import (Test), 2026-12-18 | – |
| Sprache (9) | ✅ Deutsch/Englisch (*Ansicht → Sprache / Language*, Neustart), erster Start nach Systemsprache, `--lang`/`NUCDB_LANG` übersteuern; Katalog `gui/i18n_en.json`, Pflege mit `tools/i18n.py`, Test auf Vollständigkeit; Elementnamen und Texte in Plots (matplotlib) übersetzt (2026-12-18) | Abweichung: Code, Bezeichner und Kommentare bleiben deutsch (9.4; Projektentscheidung, Umbenennen wäre ein Bruch der Lese-API) |
| Dunkelmodus (9) | ✅ System/Hell/Dunkel (*Ansicht → Farbschema*, sofort), Fusion-Paletten und Farbtabelle in `gui/theme.py`; Grafiken wie Oberfläche (Export hell), immer hell oder immer dunkel (auch Export); CLI `nucdb plot --dark` (2026-12-18) | Nuklidkarten-Viewer hat eigene dunkle Fläche (Karte bleibt, wie sie ist) |
| Hilfe (10) | ✅ Menü „Hilfe“: Kurzanleitung (F1) deutsch/englisch, Dokumentation, Über (`gui/help.py`) | – |
| HTML-Doku (11) | ✅ Handbuch, Physik und Rechenwege (Formeln offline als SVG), Spezifikation, Integration, API-Referenz aus Docstrings, Suche; im Paket (`src/nucdb/docs/`, `tools/build_docs.py`), Hilfe-Menü öffnet sie (2026-12-18) | Abweichungen bewusst: eigenes Bauskript statt Sphinx (11.4 ist Empfehlung; keine Abhängigkeit, Formeln als SVG statt MathJax), gebautes HTML liegt im Git, damit Wheel und CI es ohne Bauwerkzeuge enthalten – `tests/test_docs.py` erkennt veraltete Seiten (11.5/11.6) |
| Programmpaket (12) | ✅ `tools/make_exe.py`: PyInstaller-Ordner `dist/NucDB/` + `NucDB-<version>-<os>-<arch>.zip`, Linux optional AppImage (`--appimage`, appimagetool), Windows zusätzlich `nucdb-cli.exe`; ohne Argumente Editor, mit Argumenten CLI; Übersetzungen, Doku, Grunddatenbank, Lizenzen aller Bibliotheken (`licenses/`); `--selftest` (Start, Datenbank, Doku, Übersetzungen, CLI, Nuklidkarte) läuft nach dem Bauen; SIGTERM beendet sauber (2.3). Unter Linux geprüft (2026-12-18) | unter Windows prüfen; Entscheidung 2026-12-11: **keine Programmdateien veröffentlichen**, nur Quellcode, kein Workflow (12.6 entfällt) |

Formel-Kapitel (Kandidaten), jeweils mit Umsetzung im Code und Beispiel: Einheiten und
Jahresdefinitionen (`nucdb.units`), Zerfallskonstante und Halbwertszeit mit Unsicherheit,
Verzweigungen und effektive Verzweigung, Isomer-Fütterung aus der ENSDF-Niveaubilanz, Ketten
(`chain`, `min_branching`, „praktisch stabil“), Massenexzess, Bindungsenergie pro Nukleon und
Q-Werte aus AME2020, Bewertung der Peak-Suche (Intensität × Abstand), σ(n,γ) bei 0,0253 eV aus
ENDF/B-VIII.1 (Resonanzrekonstruktion), Plot-Größen (N/Z, logarithmische Farbskala,
Perzentilgrenzen).

Empfehlung: Sphinx + MyST – das Handbuch bleibt Markdown, Spezifikation und API-Referenz werden
verlinkbar.

Entscheidungen (2026-11-30): Die Doku bleibt **deutsch**. Programmpakete sind ein Komfort für die
eigenen Systeme, kein Verteilungsziel, und werden **nicht signiert**.

Für später (2026-12-11): **Datenbank aus dem Netz** – optional, wenn keine Datenbank gefunden wird,
das Datenbank-ZIP des GitHub-Releases (`nucdb-data-<version>.zip`) laden, mit `SHA256SUMS` prüfen
und in den Benutzer-Datenordner entpacken (nur Standardbibliothek). Ebenso anbieten, eine
vorhandene Datenbank zu **aktualisieren** (Datenstand im `manifest.json` mit dem neuesten Release
vergleichen; Spezifikations-MAJOR beachten). Als CLI-Befehl und im Editor.

## 13. Spezifikation 1.3 (2026-12-01)

- Anlass: ActivityPartitioner will Mengen als Masse annehmen („1 g U-238“, ROADMAP dort) und braucht
  die Molmasse je Nuklid.
- `mass_u` gab es schon für alle Grundzustände (AME2020); neu auch für die 896 Isomere, berechnet aus
  dem NUBASE2020-Massenexzess (M = A + Δ/u; Gegenprobe an allen AME-Grundzuständen: Abweichung
  ≤ 10⁻⁶ u, nur bei gerundeten Systematikwerten).
- API: `Nuclide.molar_mass`/`molar_mass_unc`/`specific_activity`/`molar_activity`, `Element.atomic_weight`
  …/`molar_mass`; M_u = m_u · N_A (CODATA 2018, 0,999 999 999 65 g/mol) statt „g/mol = u“.
- Elemente: Standardatomgewichte aus CIAAW (Atomic Weights 2021, Revisionen 2024 für Gd, Lu, Zr) für 84
  Elemente in der **verteilten** Datenbank; vorher nur lokal aus PGAA. Rohdaten `db-source/ciaaw/`
  (zwei HTML-Tabellen, `--download`). Intervall-Elemente bekommen den gekürzten Wert der CIAAW plus
  Intervall; Unsicherheiten sind CIAAW-Grenzen, keine 1σ (in der Spezifikation 4.4 vermerkt).
- Gleich miterledigt: neue Einheiten (g/mg/µg, g/mol, Bq/g, GBq/mmol …), `nucdb element`,
  Molmasse/spez. Aktivität im Editor, Plot-Größe spezifische Aktivität, Prüfungen in `validate`
  (Atomgewicht ↔ Isotopenzusammensetzung, Häufigkeitssumme = 100 %; beide ohne Befund), veraltete
  σ-Angabe in Spezifikation 4.3 korrigiert.
- Daten: Datenstand 2026.12.0, Neuaufbau mit altem Code reproduzierte vorher die Daten exakt; Änderung
  nur Elemente (Atomgewichte), Isomer-Massen, Quelle `CIAAW2021`, Beschreibung von `mass_u`.
- Voll kompatibel zu 1.2 (MINOR), Paket 1.4.0 (2026-12-01). Tag `v1.4.0` und GitHub-Release am 2026-12-01. Offen: im
  ActivityPartitioner „Mengen als Masse“ umsetzen (`NUCDB-INTEGRATION.md` 3.2 Punkt 7).

## 14. Plan: Niveauschemata und Prompt-Gammas (2026-12-16, Schritte 1 bis 4 erledigt)

Ziel: Linien über Kernniveaus deuten, Niveauschemata anzeigen, Prompt-Gammas mit zitierbarer Quelle.

### Grundregel: vorerst nur lokal
- Alle neuen Niveau- und Prompt-Daten kommen nur nach `db-local/` (gitignore), nie in `src/nucdb/data`, Releases oder Programmpakete.
- Eigene Quellen `ENSDF-LEVELS` und `EGAF` mit `redistributable: false`. `validate --distributable` sperrt sie, ein Test sichert das ab.
- Veröffentlicht wird nur Code. Bleibt die Lizenz offen, holt sich jeder Benutzer die Daten selbst (`nucdb fetch levels`, `pip install pyEGAF`; `nucdb fetch egaf` prüft das).
- Lizenz klären: Anfrage an IAEA-NDS und NNDC entwerfen, abschicken würdest du sie. Für LiveChart sind inzwischen Nutzungsbedingungen gefunden (Abschnitt 16), für EGAF nicht.

### Schritt 1: Niveaus an den Gammalinien (erledigt 2026-12-18)
- Umgesetzt: `importers/placement.py` (Bauschritt `placement`, nur mit `--local`), Spezifikation 1.5 (4.7a), API `db.placement_of()`, Spalten in der Peak-Suche, Prüfung in `validate`, Tests mit erfundenen Werten (`tests/test_placement.py`).
- Ergebnis im lokalen Bau: ENSDF 56 539 Linien exakt, 1 474 mehrdeutig (gleiche Energie und Zerfallsart, verschiedene Niveaus), 21 084 ohne Niveauangabe. DDEP 5 365 über die Energie, 343 zusätzlich über die Intensität, 286 mehrdeutig, 792 ohne passenden Übergang.
- Kaskade: gleiche Quelle und Tochter, gemeinsames Niveau auf 0,05 keV. Summenpeaks nur als Lage, ohne Wahrscheinlichkeit (bräuchte Winkelkorrelation und Ansprechvermögen).
- Ursprünglicher Plan:
- Start- und Endniveau aus dem vorhandenen LiveChart-Cache lesen (bei rund 74 % der Zeilen vorhanden), kein Download nötig.
- Ablage in eigener Datei `decay_placement.json`, nicht in `decay_gamma.json`, sonst gerieten sie in die verteilte Datenbank.
- DDEP-Linien über Nuklid und Energie zuordnen. Mehrdeutige Fälle kennzeichnen, nicht raten.
- Peak-Suche: Spalte „Übergang“ (z. B. 2505,7 → 1332,5) und Kaskadenpartner samt möglicher Summenpeaks.
- Beides ist einzeln abschaltbar, anfangs aus und wird gemerkt. Ausgeschaltet sieht die Suche aus wie heute.

### Schritt 2: Niveaudaten (erledigt 2026-12-18)
- Umgesetzt: `importers/levels_fetch.py` (`nucdb fetch levels`, Zwischenspeicher `db-source/levels/`, 7116 Abfragen in rund 25 min, 0 Fehler, 78 MB), `importers/levels.py` (Bauschritt `levels`, nur `--local`, ohne Zwischenspeicher übersprungen; auch `nucdb import levels`), Spezifikation 4.7b/4.7c, API `db.levels()`, `db.level()`, `db.level_gammas()`, CLI `nucdb levels`, Prüfung in `validate`, Tests mit erfundenen Werten (`tests/test_levels.py`).
- Ergebnis: 3373 Kerne, 194 528 Niveaus, 298 073 Übergänge; `levels.json` 25 MB, `level_gammas.json` 71 MB. Erstes Laden dauert 2,6 s bzw. 3,4 s, danach aus dem Speicher.
- Isomere: 658 von 896 einem Niveau zugeordnet (Energie, sonst T½). Der Rest widerspricht sich zwischen NUBASE und ENSDF und bleibt offen.
- 452 Übergänge verweisen auf Niveaus, die die API nicht liefert (z. B. Co-62, Pm-136); `validate` warnt, der Import behält sie.
- Mit Schritt 3 erledigt: Der Tab erklärt, wie man fehlende Niveaudaten holt. Erstes Laden im Tab rund 6 s (Wartecursor); wird das lästig, eine Index-Datei je Kern ergänzen.
- Ursprünglicher Plan:
- Abruf von `levels` und `gammas` je Nuklid über die LiveChart-API: mit Zwischenspeicher, fortsetzbar, höchstens 3 Verbindungen.
- Neue optionale Dateien `levels.json` (Energie, Spin/Parität, T½) und `level_gammas.json` (Übergang, Intensität, Multipolarität, Konversion).
- Lese-API lädt sie erst bei Bedarf. Fehlen sie, läuft alles weiter, und der Editor erklärt, wie man sie holt.
- Spezifikation 1.5 (MINOR, nur Ergänzungen; 1.4 ist die Quellenwahl aus Abschnitt 15), dazu Integration, Handbuch und HTML-Doku.

### Schritt 3: Editor-Tab „Niveauschema“ (erledigt 2026-12-18)
- Umgesetzt: Datenteil `src/nucdb/levelscheme.py` (Auswahl, Fütterung, Filter, Beschriftungen auseinanderziehen; nur Standardbibliothek), Tab `gui/levels_tab.py` auf Basis von `gui/graphics.py`, Aktionen *Niveauschema* und *Im Niveauschema zeigen* (Ansicht, Rechtsklick), Sprung aus der Peak-Suche (*Linie … keV im Niveauschema*, wählt die Tochter mit der Linie), Hilfe, Handbuch. Tests mit erfundenen Daten (`tests/test_levels_tab.py`).
- Fütterung aus `decay_beta`/`decay_alpha` mit `daughter_level_kev`; DDEP nennt bei α keine Tochterniveaus, dann ENSDF (Quelle im Tooltip). Zweige in einen anderen Kern (Tc-99m β⁻ nach Ru-99) werden über ΔZ/ΔA ausgeschlossen.
- Q-Wert aus den Nuklidwerten (AME); ist er mehr als 1,6-mal so groß wie das höchste Niveau, steht die Mutter nicht maßstäblich darüber.
- Geprüft an Co-60, Cs-137/Ba-137m, Eu-152 (beide Töchter), Ra-226 (α), Tc-99m (IT), Na-22 (β⁺/EC), hell und dunkel.
- Nicht umgesetzt: Winkel- oder Zeitkorrelationen. Primärgammas ab dem Einfangniveau kamen mit Schritt 4.
- Ursprünglicher Plan:
- Klassische Darstellung: waagrechte Niveaus, links Spin/Parität, rechts Energie und T½, senkrechte Pfeile mit Energie und Intensität.
- Zerfallsansicht: Mutterniveau versetzt, mit α-, β- und EC-Zweigen. Pfeildicke oder Farbe nach Intensität, Farbe nach Multipolarität wählbar.
- Enge Niveaus: Beschriftung auseinanderziehen, Zoom, Details beim Überfahren. Passend für Hell und Dunkel.
- Filter, kombinierbar: im Zerfall bevölkert, Energiebereich, Mindestintensität, Spin/Parität, Multipolarität, T½, Übergänge von/zu einem Niveau, Kaskaden durch eine Linie, nur platzierte Linien.
- Filter als Voreinstellungen speicherbar. Sprung aus der Peak-Suche hebt die Linie hervor. Export als SVG, PNG, CSV.

### Schritt 4: Prompt-Gammas aus EGAF (erledigt 2026-12-18)
- Umgesetzt: `importers/egaf.py` (Bauschritt `egaf`, nur `--local`, ohne pyEGAF übersprungen; Quelle `EGAF`, nicht weitergebbar), optionale Felder in Spezifikation 4.9 (`primary`, Niveaus, `per_capture` …), Vorrang EGAF vor PGAA-XLS je Target (`all_sources=True` zeigt beide), Linienvergleich `egaf.compare()`, Einfangansicht `Fe-56(n,γ)` im Tab „Niveauschema“, Primärgammas und Kaskaden in der Peak-Suche, `nucdb fetch egaf`. Tests mit erfundenen Daten (`tests/test_egaf.py`).
- Ergebnis: 37 777 Linien, 245 Targets, 8 172 primär. Vergleich mit der Excel-Liste: 245 gemeinsame Targets, 31 615 von 31 616 Excel-Linien in EGAF wiedergefunden (6 162 nur in EGAF, im Wesentlichen schwache Übergänge), Median σγ-Verhältnis 1,000, 31 198 von 31 218 innerhalb 5 %. Die Excel-Liste ist also ein Auszug aus EGAF bzw. der IAEA-PGAA-Datenbank (STI/PUB/1263), ergänzt um k0. Das k0 übernimmt der EGAF-Import (`k0_source`); für Aktivierungslinien (3 382) und Isotopenwerte bleibt PGAA-XLS die einzige Quelle.
- Einfangzustand: Neutronenseparationsenergie aus EGAF, Jπ = I ± 1/2 mit der Parität des Targets (s-Wellen-Einfang). Niveaus über Energie den ENSDF-Niveaus zugeordnet (Jπ, T½), sonst eigene Niveaus.
- Geprüft: H-1(n,γ) 2223,2 keV, Fe-56(n,γ) 7631,1 und 7645,5 keV (27 % bzw. 23 % pro Einfang), Cl-35(n,γ), Gd-157(n,γ).
- Offen: Lizenz der EGAF-Daten; CapGam als Gegenprobe nicht nötig, nachdem der Vergleich mit der Excel-Liste aufging.
- Ursprünglicher Plan:
- EGAF (IAEA/LBNL, Budapester Reaktor) ist zitierbar: 245 Nuklide, 37 777 γ, davon 8172 primäre, mit 12 564 Niveaus.
- Deine Excel-Liste hat ebenfalls 245 Produktnuklide und stammt vermutlich aus derselben Datenfamilie. Ein Linienvergleich soll das prüfen.
- Bezug über das Python-Paket `pyEGAF` (enthält die Daten als JSON). Dessen BSD-Lizenz gilt sicher für den Code, für die Daten ist das zu klären.
- Import nach `prompt_gamma.json` mit Quelle `EGAF`, weiter strikt getrennt von Zerfallslinien. Primärgammas werden gekennzeichnet und sind im Niveauschema ab dem Einfangniveau darstellbar.
- EGAF bekommt Vorrang vor `PGAA-XLS`. Die Excel-Daten bleiben lokal zum Vergleich. CapGam (NNDC) dient nur als Gegenprobe.

### Lokale Datenbank aufforsten (2026-12-18)
- Wunsch: lokal so vollständig wie möglich, weitergegeben wird nur Erlaubtes. Daher baut `build --local` ohne Importgrenzen: alle ENSDF-Linien (vorher ab 0,1 %) und die Strahlung kurzlebiger Nuklide (T½ < 1 s, einmaliger Abruf mit `--min-half-life 0`). Das Manifest nennt die Grenzen, die verteilte Datenbank bleibt unverändert.
- Der Editor startet mit `db-local` (gemerkte Wahl), `start.sh` gibt der Kommandozeile ohne `--db` ebenfalls `db-local`.

### Reihenfolge und Prüfung
- Beginn nach Abschnitt 15, Schritte 1 bis 5 (entschieden 2026-12-16).
- Reihenfolge 1, 2, 3, 4. Schritt 4 ist unabhängig und kann vorgezogen werden. Je Schritt Tests und ein eigener Commit; Push auf main erlaubt (2026-12-18).
- Prüffälle: Co-60, Cs-137/Ba-137m, Eu-152, ein α-Strahler, dazu H(n,γ) 2223 keV und Fe(n,γ).

### Entscheidungen (2026-12-16)
- Schritt 4 (Prompt-Gammas) bleibt am Ende dieses Abschnitts: Primärgammas lassen sich erst im fertigen Niveauschema zeigen.
- Fragliche Quellen bleiben grundsätzlich lokal/privat. Zur veröffentlichten Datenbank siehe Abschnitt 16.

## 15. Plan: Bedienung, Quellenwahl, Nachschlagen, Zerfallsreihen (2026-12-16, entschieden; Schritte 1 bis 6 erledigt)

Ziel: Die Oberfläche stellt das Nachsehen in den Vordergrund, nicht das Eintragen. Quellen lassen sich für alle Tools ein- und ausschalten, fremde Quellen sind vom gewählten Nuklid aus schnell erreichbar, und die vier Zerfallsreihen bekommen eine eigene, anklickbare Ansicht.

### Entscheidungen (2026-12-16)
- Nachschlagen: geteilter Knopf. Klick öffnet die zuletzt benutzte Quelle, der Pfeil das Menü.
- Tab „Eigene Einträge“ erscheint nur, wenn es welche gibt; über das Menü ist er immer erreichbar.
- Reihenfolge: Schritte 1 bis 5 vor den Niveauschemata (Abschnitt 14), eigene PDFs (Schritt 6) danach.

### Schritt 1: Neutron reparieren (erledigt 2026-12-16)
- Anzeige: `element_of()` in `gui/nuclide_panel.py` liefert auch für Z = 0 einen Namen. `db.elements()` bleibt bei Z = 1 bis 118, für andere Tools ändert sich nichts.
- Daten: `livechart_fetch.py` **und** `livechart.py` schlossen Z = 0 aus; beides behoben. Der Neubau ergab genau eine neue Zeile (β⁻, Endpunkt 781,92 keV, Mittel 301,37 keV, 100 %), sonst keine geänderten Messwerte. Datenstand 2026.12.1.
- Tests: ein Nuklid je Element samt Neutron wird im Editor und im Datenfeld der Plots angezeigt; Import der Neutronlinie.

### Schritt 2: Menüleiste, schlanke Werkzeugleiste (erledigt 2026-12-16)
- Umgesetzt wie geplant, Tests in `tests/test_menu.py`. „Nachschlagen“ als Knopf kommt mit Schritt 4, die abgeschalteten Quellen in der Statusleiste mit Schritt 3.
- Die Doku öffnet sich aus Quellordner oder Programmpaket; im Wheel ist sie nicht enthalten, dort öffnet sich das Handbuch der passenden Version auf GitHub.
- Befund, nicht behoben: Der Plot-Tab verlangt rund 1690 Pixel Fensterbreite (Peak-Suche 1330), der Editor lässt sich also nicht schmaler ziehen. War schon in 1.5.0 so.

| Menü | Inhalt |
|---|---|
| Datei | Datenbank wählen …, Neu laden (F5), Beenden (Strg+Q) |
| Bearbeiten | Neues Nuklid … (Strg+N), Wert/Linie/Zerfallsweg hinzufügen …, Bearbeiten …, Entfernen …, Eigene Einträge; nur mit Kurationsordner: Neue Quelle …, Untermenü „Ziel“ (eigene/zentrale Datenbank) |
| Nachschlagen | Externe Nuklidkarte (Strg+K), alle Ziele aus Schritt 4 |
| Ansicht | Nuklidkarte folgt, alle Quellen zeigen, Sprache; später Hell/Dunkel (Abschnitt 12) |
| Hilfe | Kurzanleitung (F1), Dokumentation, Über (Version, Spezifikation, Datenstand, Quellen, Lizenz) |

- Die Werkzeugleiste behält nur „Externe Nuklidkarte“ und „Nachschlagen“. Datenbank, Datenstand und abgeschaltete Quellen stehen in der Statusleiste.
- Die Knöpfe unter den Tabellen (Hinzufügen/Bearbeiten/Entfernen) wandern ins Menü „Bearbeiten“ und ins Kontextmenü der Tabellen. Doppelklick zum Bearbeiten bleibt.
- Steht das Ziel auf „zentrale Datenbank“, zeigt die Statusleiste das deutlich an, damit niemand versehentlich zentral schreibt.
- Reihenfolge der Tabs: Nuklide, Peak-Suche, Zerfallsreihen, Plots, Quellen, Änderungsprotokoll; „Eigene Einträge“ bei Bedarf.
- Neues Modul `gui/actions.py` für Aktionen und Menüs, damit `main_window.py` nicht weiter wächst.
- Tests: jede frühere Funktion ist über das Menü erreichbar; ohne Kurationsordner fehlen „Neue Quelle“ und „Ziel“; der Tab „Eigene Einträge“ erscheint und verschwindet mit den Einträgen.

### Schritt 3: Quellen ein- und ausschalten (erledigt 2026-12-17)
- Umgesetzt wie geplant: `selection.py` (Einstellung, Filter, Folgen), `gui/sources_tab.py`, Spezifikation 8a, Tests in `tests/test_source_selection.py`.
- Abweichung: Vor dem Abschalten stehen die Anzahlen und der Hinweis, dass Ketten abbrechen können, aber nicht, an welchem Nuklid eine Reihe endet. Das zeigt später der Tab „Zerfallsreihen“ (Schritt 5).
- Die Tabelle unten stammt aus der Datenbank mit DDEP vor dem Nachladen aus ENSDF. Heute: ohne DDEP (nur lokal) nehmen 228 Nuklide Gammalinien aus ENSDF, 2 haben keine mehr. In der verteilten Datenbank hat keine Quelle Ersatz; ohne NUBASE2020 fehlen dort alle Halbwertszeiten und Zerfallsarten.
- Tab „Quellen“: Häkchen je Quelle, dazu was sie liefert und was beim Abschalten passiert. Knopf „Alle einschalten“. Standard: alle an. Der Editor übernimmt die Änderung sofort.
- Wirkung in der heutigen Datenbank (im Programm aus den Daten berechnet, nicht fest eingetragen):

| Quelle aus | Folge |
|---|---|
| DDEP | 215 Nuklide nehmen Gammalinien aus ENSDF, 15 haben keine mehr; 234 Halbwertszeiten kommen aus NUBASE |
| ENSDF-LiveChart | 1937 Nuklide ohne Gammalinien, alle Beta- und Elektronendaten fehlen |
| NUBASE2020 | 3917 Nuklide ohne Halbwertszeit, 4035 ohne Zerfallsarten; die U-238-Reihe endet bei Th-230, die Np-237-Reihe bei U-233 |
| AME2020 | Massen der Grundzustände und alle Q-Werte fehlen |
| ENDF/B-VIII.1 | Einfangquerschnitte fehlen |

- Vor dem Abschalten von NUBASE2020 kommt eine Warnung mit diesen Folgen.
- Immer an bleiben die Grundlagen: Konstanten, Elementdaten, Sonderlinien (CODATA, CIAAW, XDB, NucDB) und die **Isomer-Aufteilung** (`isomer_feeding.json`). Letztere stammt aus ENSDF, aber ohne sie fiele Pa-234m aus der U-238-Reihe und Cs-137 führte direkt zu Ba-137 statt über Ba-137m. Der Tab weist darauf hin.
- Eine gemeinsame Einstellung für alle Tools: `source_selection.json` im Benutzer-Konfigurationsordner (`locate.user_config_dir()`), nur Standardbibliothek. Gespeichert werden die **abgeschalteten** Quellen, neue sind also automatisch an. Fehlt die Datei oder ist sie beschädigt, gelten alle Quellen. Die Datenbankdateien bleiben unverändert.
- Gefiltert wird in `NucDB` beim Laden, auch einzelne Werte in `nuclides.json`. Danach greifen die Rückfallregeln (`source_priority`) von selbst; bei Werten rückt der nächste nach. Die Nuklidliste bleibt vollständig und zeigt die tatsächlich benutzte Quelle der Zerfallsdaten.
- API: `NucDB()` beachtet die Einstellung, `NucDB(sources="all")` ignoriert sie, `db.disabled_sources` nennt die abgeschalteten, `reload_if_changed()` bemerkt Änderungen. CLI: `nucdb sources` zeigt den Zustand, `--enable`/`--disable` ändern ihn, `--all-sources` ignoriert ihn.
- Bauen, Prüfen, Importieren und Kuration laufen immer mit `sources="all"` (`curation.py`, `importers/ddep.py`, `importers/livechart.py`, `importers/livechart_fetch.py`, Overlay-Vergleich im Editor).
- Andere Tools brauchen nur die neue `nucdb`-Version. Sie übernehmen Änderungen beim nächsten Start oder bei `reload_if_changed()` und sollen abgeschaltete Quellen im Bericht nennen, sonst sind Ergebnisse nicht nachvollziehbar.
- Spezifikation 1.4 (MINOR, nur Ergänzungen) mit Versionshistorie, dazu `NUCDB-INTEGRATION.md`, Handbuch und HTML-Doku. Abschnitt 14 bekommt dadurch 1.5.
- Tests: ohne Einstellung identisches Verhalten; je Quelle aus und wieder an; Cs-137 → Ba-137m bleibt ohne ENSDF erhalten; Build und Validierung sind unabhängig von der Einstellung; die Tests lesen nie die echte Benutzereinstellung.

### Schritt 4: Nachschlagen in externen Quellen (erledigt 2026-12-17)
- Umgesetzt wie geplant: `lookup.py` (Vorlagen, Einstellung `lookup_targets.json`), `gui/lookup_menu.py` (Knopf, Menüs, Dialog), Tests in `tests/test_lookup.py`. Der Rechtsklick im Tab „Zerfallsreihen“ kommt mit Schritt 5.
- DDEP-PDFs erscheinen nur bei Nukliden mit `ddep_reference`, also in lokalen Datenbanken. Die verteilte Datenbank weiß nicht, was DDEP auswertet; dort führt ein Eintrag zur Liste des LNHB. Die PDFs aller 24 DDEP-Isomere sind unter dem kanonischen Namen vorhanden.
- Eigene Adressen werden streng geprüft: nur `http`/`https`, nur die fünf Platzhalter, keine im Servernamen.
- Geteilter Knopf „Nachschlagen: NuDat ▾“ neben der Nuklidkarte. Dasselbe Menü per Rechtsklick in Nuklidliste, Peak-Suche, Zerfallsreihen und im Datenfeld der Plots. Ohne gewähltes Nuklid ist der Knopf ausgegraut.
- Online-Ziele (Adressen am 2026-12-16 geprüft):

| Ziel | Adresse | Hinweis |
|---|---|---|
| NuDat 3, Zerfall | `https://www.nndc.bnl.gov/nudat3/decaysearchdirect.jsp?nuc=60Co&unc=NDS` | Isomere über den Grundzustand (`99mTc` findet nichts, `99Tc` schon) |
| NuDat 3, Niveaus | `https://www.nndc.bnl.gov/nudat3/getdataset.jsp?nucleus=60Co&unc=NDS` | |
| ENSDF-Datenblatt (PDF) | `https://www.nndc.bnl.gov/ensnds/60/Co/adopted.pdf` | frei, je Nuklid, auch n und Og-294; Isomere über den Grundzustand |
| DDEP-Tabelle, -Kommentar (PDF) | `https://www.lnhb.fr/nuclides/Co-60_tables.pdf`, `…_com.pdf` | nur bei Nukliden mit DDEP-Daten anbieten; Isomere haben eigene Dateien (Ba-137m, Tc-99m) |
| LiveChart (IAEA) | `https://www-nds.iaea.org/relnsd/vcharthtml/VChartHTML.html#&showtype=0&lastnuc=60Co` | im Browser geprüft (2026-12-17), auch für das Neutron; Isomere beim Grundzustand |

- Nuclear Data Sheets: Die Zeitschrift erscheint bei Elsevier; freier Volltext ist nicht gesichert. Die ENSDF-Datenblätter des NNDC enthalten die zugrunde liegenden Auswertungen und sind frei, deshalb sind sie das Standardziel für Data Sheets.
- „Ziele verwalten …“: Adressen sind Vorlagen mit Platzhaltern (`{A}`, `{symbol}`, `{Z}`, `{N}`, `{name}`). Eigene Ziele ergänzen, Ziele ausblenden und sortieren; ändert ein Anbieter seine Adresse, lässt sie sich ohne neue Version anpassen.
- Der Editor ruft selbst nichts ab, er öffnet nur den Browser. Neues Modul `lookup.py` (Standardbibliothek: Vorlagen, Adressen) und `gui/lookup_menu.py`.
- Tests: Adressen für Co-60, Tc-99m, Ba-137m, n-1 und Og-294; Sonderzeichen werden maskiert; nur `http` und `https` sind erlaubt; kein Test greift aufs Netz zu.

### Schritt 5: Tab „Zerfallsreihen“ (erledigt 2026-12-18)
- Umgesetzt wie geplant: `series.py` (Reihen, drei Stufen, Raster, Anteile, historische Namen), `gui/series_tab.py`,
  gemeinsamer Teil für das Niveauschema in `gui/graphics.py` (Zoom, Einpassen, Farben, SVG/PNG). CLI
  `nucdb chain --all-paths` und `--csv`. Tests in `tests/test_series.py` und `tests/test_series_tab.py`.
- Ergänzung: Innerhalb der vier Reihen folgt die Ansicht nur Zweigen, die die Klasse A mod 4 behalten. β⁻n von Tl-210
  (→ Pb-209) erscheint deshalb wie Cluster-Zweige als Marke „↗“. Gehört das Startnuklid einer Kette zu einer Reihe
  (Rn-222), gilt das auch dort.
- Die Zahlen der Tabelle unten gelten für die lokale Datenbank mit DDEP und stimmen dort genau. In der verteilten
  Datenbank (ohne DDEP): Thorium 12 (NUBASE kennt Ac-228 → Fr-224 nicht), Neptunium 16, Uran-Radium 20 (Rn-218 nur
  vermutet, At-218 β⁻ ohne Anteil), Uran-Actinium 19.
- Peak-Suche: Die Gruppen kommen jetzt aus `series.members()`. In der verteilten Datenbank fallen Pb-209, Bi-209 und
  Tl-205 aus der U-238-Reihe (nur über β⁻n erreichbar).
- Ergeben die Zweige eines Nuklids wegen Rundung mehr als 100 % (NUBASE: Pa-234m β⁻ ~100 %, IT 0,16 %), kürzt die
  Ansicht sie für die Anteile aus der Mutter auf 100 %. Die angezeigten Zweigwerte bleiben unverändert.
- Offen: Die Häkchen (seltene/vermutete Wege, historische Namen) werden nicht gemerkt.
- Vier Knöpfe oben, dazu ein Feld „Kette ab …“ für jedes andere Nuklid:

| Reihe | A | Start → Ende | Nuklide |
|---|---|---|---|
| Thorium | 4n | Th-232 → Pb-208 | 13 |
| Neptunium | 4n+1 | Np-237 → Bi-209 (praktisch stabil) → Tl-205 | 16 |
| Uran-Radium | 4n+2 | U-238 → Pb-206 | 21 |
| Uran-Actinium | 4n+3 | U-235 → Pb-207 | 19 |

- Die Neptunium-Reihe ist in der Natur praktisch ausgestorben und wird so gekennzeichnet. `db.chain()` nennt dort 18 Nuklide, weil es auch Clusterzerfällen folgt (Hg-205, Pb-207).

**Darstellung**
- Festes Raster: Spalten nach Element (Z), Zeilen nach Massenzahl A. α geht nach unten links, β⁻ nach rechts. So sieht jede Reihe immer gleich aus, und nichts überlappt. Isomere (Pa-234m, Tl-207m, Pb-207m) stehen versetzt in der Zelle ihres Grundzustands, der IT-Übergang als kurzer Pfeil.
- Kachel je Nuklid: Name, T½, Farbe nach Hauptzerfallsart, Endprodukte abgesetzt. Auf Wunsch die historischen Namen (RaA, ThC″, AcB …).
- Pfeile mit Zerfallsart und Anteil, Strichstärke nach Anteil, seltene Zweige gestrichelt.
- Zoom mit Mausrad, „Einpassen“, passend für Hell und Dunkel, Export als SVG und PNG.

**Alle Zerfallswege, in drei Stufen**
- *Hauptwege:* Zweige der bevorzugten Quelle wie in `db.chain()`, also dieselben Werte wie in den anderen Tools, ohne Cluster- und Spaltzweige. Immer sichtbar.
- *Seltene Wege:* nachgewiesene Zweige, die nur eine andere Quelle nennt, etwa Ra-226 → Pb-212 (¹⁴C, 2,6·10⁻¹¹), Spontanspaltung von U-238 (5,4·10⁻⁷), Bi-212 β⁻α (1,4·10⁻⁴). Standardmäßig an, jeweils mit Quelle.
- *Vermutete Wege:* Zweige ohne bekannten Anteil, etwa 2β⁻ von Th-232. Standardmäßig aus.
- Cluster-, Spalt- und 2β-Zweige erscheinen als Marke an der Kachel. Der Pfeil wird erst beim Auswählen gezeichnet und die Kette dort nicht weiterverfolgt: ¹⁴C- und Ne-Emission führen oft in andere Reihen, sonst vermischten sich diese (Thorium: 23 statt 13 Nuklide).
- Seltene Wege werden nie zu den Hauptwegen addiert, weil Zweige verschiedener Quellen sich überschneiden können.
- Bei Pb-210 → Hg-206 und Ac-228 → Fr-224 steht für α ein gerundeter Anteil 0 aus DDEP. Die Ansicht schreibt dann „sehr selten“ und zeigt den Wert einer anderen Quelle, falls vorhanden (Pb-210: 1,9·10⁻⁸ aus NUBASE2020).

**Bedienung**
- Klick auf ein Nuklid: hebt alle Wege von der Mutter dorthin und weiter zum Ende hervor. Rechts stehen Halbwertszeit, Zerfallswege mit Quelle, stärkste Linien und der Anteil der Zerfälle der Mutter, der über dieses Nuklid läuft (z. B. Tl-208: 35,9 %).
- Klick auf einen Pfeil: Zerfallsart, Anteil, Q-Wert und Quelle.
- Doppelklick öffnet das Nuklid im Tab „Nuklide“. Rechtsklick: Nachschlagen, in der Nuklidkarte zeigen, Linien in der Peak-Suche.
- Aus der Nuklidliste: „In Zerfallsreihe zeigen“; gehört das Nuklid zu keiner der vier Reihen, öffnet sich seine eigene Kette. Die Auswahl gilt gemeinsam für Nuklidliste, Nuklidkarte und Plots.
- Tastatur: Pfeiltasten folgen den Zerfallswegen, Eingabe öffnet das Nuklid.
- Sind Quellen abgeschaltet und bricht die Reihe deshalb ab, steht am offenen Ende der Grund.

**Umsetzung**
- `series.py` (Standardbibliothek): Reihen, Stufen der Wege, Rasterplätze, Anteile aus der Mutter. Die Konstante `CHAIN_GROUPS` der Peak-Suche kommt von hier, damit es nur eine Definition gibt. Wie `peaksearch` nicht Teil der zugesagten Lese-API, die Spezifikation bleibt dafür unverändert.
- `gui/series_tab.py` mit `QGraphicsView`. Zoom, Farben und Export so bauen, dass der Tab „Niveauschema“ (Abschnitt 14) sie mitbenutzt.
- CLI: `nucdb chain` bekommt `--all-paths` (mit seltenen und vermuteten Wegen) und `--csv`.
- Tests: Nuklide und Enden aller vier Reihen; Anteile an jedem Hauptende ergeben zusammen 1 (Toleranz für gerundete Zweige); keine zwei Kacheln auf demselben Platz; Cluster-Zweige ziehen keine fremden Nuklide herein; Klick, Doppelklick und Export in der GUI.

### Schritt 6: Eigene Data-Sheets als PDF (erledigt 2026-12-18)
- Umgesetzt: Datenteil `src/nucdb/datasheets.py` (Erkennung aus Name und Titel, Ausgabejahr, Zuordnung von Hand, Einlesen nur neuer und geänderter Dateien, Lücken, verschwundene Dateien; Standardbibliothek), Oberfläche `gui/datasheets.py` (Abschnitt im Menü „Nachschlagen“, Dialog „Eigene PDFs verwalten …“, Text über QtPdf, Einlesen schrittweise über einen Timer mit Abbruch). Zuordnung in `datasheets.json` im Konfigurationsordner. Tests mit im Test erzeugten PDFs (`tests/test_datasheets.py`).
- Zusätzlich erkannt: ENSDF-Datenblätter („60Ni Adopted Levels“), Ausgabejahr aus „Nuclear Data Sheets 114 (2013)“.
- Ursprünglicher Plan:
- Selten genutzt, deshalb nur ein Abschnitt im Menü „Nachschlagen“: „Eigenes PDF für A = 60“. Ohne eingerichteten Ordner steht dort nur „PDF-Ordner festlegen …“.
- Zuordnung nach **Massenzahl A**, weil die Data Sheets ganze Massenketten behandeln. Erkannt wird sie aus dem Dateinamen, sonst aus dem Titel auf der ersten Seite („Nuclear Data Sheets for A = 60“), denn heruntergeladene Dateien tragen oft nichtssagende Namen. Gelesen wird mit QtPdf aus PySide6 (an einer DDEP-PDF erprobt), ohne neue Abhängigkeit.
- Ein Einlesedialog zeigt Treffer, Unklares und Lücken. Unklares ordnet man von Hand zu, geraten wird nicht. Mehrere Ausgaben je A sind möglich, die neueste zuerst.
- Viele PDFs: Einlesen im Hintergrund mit Abbruch, danach nur neue und geänderte Dateien.
- Fehlt ein PDF, bietet der Eintrag „Datei zuordnen …“ und das freie ENSDF-Datenblatt an.
- Die PDFs bleiben, wo sie sind; gespeichert wird nur die Zuordnung im Konfigurationsordner. Geöffnet wird im PDF-Programm des Systems.
- Tests: Erkennung aus Name und Titel, Unklares bleibt offen, verschobene Dateien werden gemeldet.

### Reihenfolge und Abschluss
- 1, 2, 3, 4, 5, dann Abschnitt 14, dann 6. Je Schritt Tests, Handbuch, `CHANGELOG.md` und ein eigener Commit. Push und Tags nur auf Anweisung.
- Neue Texte gleich so anlegen, dass die Übersetzung aus Etappe 8 sie erfassen kann; neue Farben aus einer gemeinsamen Palette.
- Release: nicht nach Schritt 5, sondern am Ende von Abschnitt 14 als Paket 1.6.0 (Spezifikation 1.5, enthält 1.4); entschieden 2026-12-18; erschienen am 2026-12-18 (zusätzlich englische Oberfläche und HTML-Doku). Jetzt stellen die anderen Tools auf die Quellenwahl um. Entwickelt wird direkt auf `main`, ohne eigene Zweige.

## 16. Nutzungsrechte der veröffentlichten Quellen (geprüft 2026-12-16, DDEP geklärt 2026-12-24)

Grundregel (entschieden 2026-12-16): Was sich nicht belegen lässt, bleibt lokal (`redistributable: false`). Keine Rechtsberatung, nur der Stand der gefundenen Texte.

| Quelle | Gefunden | Einschätzung |
|---|---|---|
| ENSDF über IAEA LiveChart | Die API-Anleitung verlinkt `nucleus.iaea.org/Pages/Others/Terms-Of-Use.aspx`: Inhalte dürfen angepasst, kopiert und in kommerziellen und nichtkommerziellen Produkten genutzt werden, mit Nennung der IAEA und ohne Anschein einer Empfehlung. Rechte Dritter bleiben vorbehalten. Die Copyright-Seite der Nuclear Data Section (nur als Suchzitat gesehen, Abruf gesperrt) erlaubt die Wiedergabe mit Quellenangabe, verbietet aber Gebühren für die Daten. | Weitergabe erlaubt, kostenlos und mit Nennung |
| DDEP (LNHB/CEA) | Keine veröffentlichten Nutzungsbedingungen. Schriftliche Auskunft des LNHB vom 2026-12-24 (unten): Nutzung erlaubt, nicht in verkaufter Software, keine Weitergabe durch die Nutzer in anderer Software, Zitat je Nuklid, Daten aktuell halten. | **nur lokal**, Bedingungen unten |
| NUBASE2020, AME2020 | Artikel unter CC BY 3.0 (laut `sources.json`, hier nicht erneut geprüft) | unkritisch |
| ENDF/B-VIII.1, CIAAW, CODATA, XDB | nicht erneut geprüft; σ-Werte selbst berechnet, sonst einzelne Zahlenwerte | unkritisch |

- **Fehler in eigener Sache (inzwischen berichtigt):** `DATA-LICENSE.md` stellte die gesamten Daten unter CC BY 4.0. Das können wir nur für den eigenen Anteil (Auswahl, Aufbau, Berechnungen) zusagen; für die Quelldaten gelten deren Bedingungen. Bei DDEP stand „Frei zugänglich, Zitat erforderlich“, ein Beleg für die Erlaubnis zur Weitergabe fehlt.
- Öffentlich sind die DDEP-Daten im Repository (seit 2026-11-24), im Release v1.4.0 (Wheel, Quellpaket, Daten-ZIP) und in den Tags v1.1.0 und v1.2.0.

### Folgen ohne DDEP (Probebau vor dem Nachladen aus ENSDF)
- Keine Halbwertszeit geht verloren; 196 ändern sich, 21 davon um mehr als 1 % (At-215 63 %, Rn-217 10 %, Pd-107 9 %).
- 15 Nuklide ohne Gammalinien (u. a. Cl-36, Sr-89, Tc-99, Rn-222, Po-210, Po-214, Po-218), 13 ohne Alphalinien (u. a. Po-213 bis Po-216, Bi-214, Pu-241). Ursache sind vermutlich die Importgrenzen für ENSDF (T½ ≥ 1 s, Intensität ≥ 0,1 %); dann lassen sich die Linien von dort nachladen.
- Wichtige Linien bleiben, mit kleinen Abweichungen: Cs-137 85,01 → 85,1 %, Eu-152 (122 keV) 28,41 → 28,53 %, K-40 10,34 → 10,66 %.

### Umsetzung (2026-12-16)
- Punkte 1 und 2 sind erledigt, Datenstand 2026.12.2: DDEP steht auf `redistributable: false` und wird nur mit `--local` gebaut. Die Testdaten sind durch erfundene Werte im Lara-Format ersetzt.
- Nachgeladen aus ENSDF: die kurzlebigen Glieder der vier Reihen. Hätte ein Nuklid nur Linien unter 0,1 %, bleiben die stärksten (244 Linien). Ohne Gammalinien bleiben gegenüber v1.4.0 nur Cm-248 und Po-218 (ENSDF nennt keine), ohne Alphalinien keines.
- `decay_source` ist jetzt auch bei ENSDF gesetzt (2354 Nuklide).
- Ohne DDEP-Zweige folgt `db.chain()` ohne Schwelle den Clusterzerfällen aus NUBASE und vermischt die Reihen. Die Peak-Suche nutzt deshalb `nucdb.series`, ebenso später die Ansicht der Zerfallsreihen.
- Punkt 3: Release **1.5.0** am 2026-12-16 (nicht 1.4.1, weil neue Funktionen dazugekommen sind). Offen: Umstellung der Tools sowie Punkte 4 und 5. Betroffen sind plotSPE und NucLab_LSC (Tag v1.4.0) und radonEYE (v1.2.0).

### Vorschlag
1. DDEP auf `redistributable: false` setzen und nur noch in lokale Datenbanken bauen. ENSDF für die kurzlebigen Glieder der Zerfallsreihen nachladen.
2. `DATA-LICENSE.md`, `sources.json`, Manifest, README, Handbuch, Spezifikation und Quellenvermerke berichtigen.
3. Release 1.4.1 ohne DDEP, danach die Tools umstellen (Nuc-LSC Studio hängt an v1.4.0) und die Dateien des Releases v1.4.0 entfernen.
4. Beim LNHB schriftlich um Erlaubnis fragen. Kommt sie, wird DDEP wieder verteilt.
5. Die Git-Historie nur umschreiben, falls das LNHB es verlangt: Das bricht alle Installationen, die auf Tags oder Commits verweisen.

### Antwort des LNHB (2026-12-24, per E-Mail an den Projektinhaber; hier in eigenen Worten)
- Eine eigene Lizenz gibt es nicht. Die Daten sind frei für die Metrologie und die physikalische Forschung.
- Nicht erlaubt ist die Nutzung in Software, die verkauft wird („professionelle Software zum Verkauf“).
- NucDB darf die Daten nutzen. Die Nutzer dürfen sie aber nicht in anderer Software weiterverteilen, weil sonst die
  Rückverfolgbarkeit verloren geht.
- Zu zitieren ist je Nuklid die in der Nuklidtabelle des LNHB genannte, jeweils neueste Veröffentlichung (Spalte
  „Vol.“: Metrologia-Reihe seit 2025, davor Monographie BIPM-5 Bände 1 bis 8). Die Quelle muss für die Nutzer gut
  sichtbar und zitierbar sein.
- Der Stand ist aktuell zu halten (RSS-Feed `https://www.lnhb.fr/LNHB_news.xml`; es werden nur wenige Auswertungen im
  Jahr erneuert). Am liebsten wäre dem LNHB, die Daten würden zur Nutzungszeit geladen (feste Links je Nuklid,
  `https://www.lnhb.fr/nuclides/<Nuklid>.lara.txt`).

Folgerungen (entschieden 2026-12-24):
- Punkt 4 ist erledigt, Punkt 5 entfällt (das LNHB verlangt nichts dazu). DDEP bleibt `redistributable: false`: Das
  öffentliche Release steht unter CC BY, und die Tools liefern `nucdb/data` in ihren Programmpaketen mit; beides wäre
  Weitergabe in anderer Software.
- Umgesetzt 2026-12-25: Felder `ddep_citation` und `ddep_updated` je Nuklid (Spezifikation 1.7, aus
  `db-source/ddep/nucleides.json` und der Bandliste `VOLUMES` in `nucdb.importers.ddep`), Anzeige im Editor
  (Kopfzeile des Nuklids, Zerfallsreihen) und in `nucdb show`; `nucdb ddep-check` vergleicht mit dem LNHB
  (Nuklidtabelle, RSS) und lädt mit `--update` neu (seit 2026-12-25 ersetzt der neue Stand den alten, keine Historie); Lizenztexte
  in `sources.json`, `DATA-LICENSE.md`, Spezifikation 4.12. Stand 2026-12-24: lokal aktuell (letzte Änderung
  2026-10-06), Band 26 hat beim LNHB noch keine Literaturangabe.
- Soll eine Software der Tool-Familie einmal verkauft werden, darf sie DDEP gar nicht nutzen, auch nicht über Etappe 11.
- PGAA-Seiten der IAEA (2026-12-25): für Programme gesperrt (Cloudflare), Nutzungsbedingungen nicht lesbar; siehe
  Abschnitt 17.
- Die E-Mail selbst liegt beim Projektinhaber, nicht im Repository.

## 17. Plan: Etappe 11 – Nicht weitergebbare Quellen auf dem Rechner des Nutzers laden (geplant 2026-12-25)

Ziel: Wer eine nicht weitergebbare Quelle nutzen will, holt sie selbst von der Herausgeberin. NucDB und die Tools
verteilen nichts. Für die Aktualität ist der Nutzer selbst zuständig: NucDB baut **keine Verbindung ins Internet von
sich aus** auf, auch keine regelmäßige Prüfung (entschieden 2026-12-25); es zeigt nur, wie alt der Stand ist.
`db-local` bleibt für die Entwicklung. **Programmpakete enthalten nie Daten aus diesen Quellen.** Ausgeschlossen
ist auch alles, was die Server der Herausgeber belastet oder lange Wartezeiten bringt (Tausende API-Abfragen je Nutzer).

### Gemeinsamer Rahmen
1. **Ablage:** je Quelle ein Ordner im Benutzer-Datenordner (z. B. `<NucOffice-Daten>/data/sources/<Quelle>/`), neben
   der verteilten Datenbank. NucDB liest sie als zusätzliche, schreibgeschützte Schicht (wie das Overlay, aber mit der
   Quelle der Herausgeberin). Spezifikation: MINOR (neuer Abschnitt „Nachgeladene Quellen“, z. B.
   `db.has_source(…)`, Stand und Zitat je Quelle).
2. **Laden nur auf ausdrücklichen Befehl** (`nucdb fetch <quelle>`, Menü „Quelle laden …“) oder aus einer Datei, die
   der Nutzer selbst heruntergeladen hat (`nucdb import <quelle> <datei>`). Vorher die Bedingungen der Quelle zeigen
   und zustimmen lassen; ohne Netz bleibt alles beim verteilten Stand.
3. **Aktualität anzeigen statt prüfen:** Quellen-Tab und `nucdb sources` zeigen je Quelle, wann sie geladen wurde
   (`retrieved_at`) und den Stand bei der Herausgeberin, soweit bekannt (DDEP: neuestes `ddep_updated`). Vergleichen
   und Nachladen startet nur der Nutzer (z. B. `nucdb ddep-check`, Knopf „vergleichen/aktualisieren“).
4. **Editor:** Aktionen in `gui/actions.py`, Fortschritt und Stand im Quellen-Tab, Hilfe deutsch und englisch.
5. **Tools:** `NUCDB-INTEGRATION.md`: dieselbe Funktion anbieten, Zitate sichtbar zeigen, nie solche Daten in
   Programmpakete legen, keine automatischen Verbindungen; ein verkauftes Tool bietet DDEP nicht an.
6. **Prüfen:** Tests nur mit erfundenen Werten; `validate --distributable` bleibt unverändert.

### Je Quelle
- **DDEP (LNHB):** passt am besten, das LNHB wünscht Laden zur Nutzungszeit. Ein Download (Archiv 0,7 MB und
  `nucleides.json`), auf Wunsch einzelne Nuklide über die festen Lara-Links; Zitat je Nuklid (`ddep_citation`).
  Offen: Rückfrage beim LNHB, ob das Laden innerhalb der Tools so in Ordnung ist (E-Mail-Entwurf 2026-12-25).
- **EGAF:** geht heute schon so (`pip install pyEGAF`, dann `nucdb fetch egaf`); nur noch in die Nutzerschicht statt
  nach `db-local` schreiben. Lizenz der Daten weiter offen, Laden durch den Nutzer selbst ist davon nicht berührt.
- **ENSDF-LEVELS (Niveaus, Übergänge, Zuordnung):** **nicht** über die LiveChart-API beim Nutzer laden: 7116 Abfragen,
  rund 80 MB Rohdaten, daraus 115 MB JSON; das belastet den IAEA-Server und dauert zu lange. Vorerst bleiben die Daten
  lokal. **Später möglich (notiert 2026-12-25, vorerst nicht):** ein eigenes ZIP „Niveaus“ als optionaler Download im
  GitHub-Release, nicht im Repository und nicht im Wheel. Die Zeichen sprechen dafür, dass das erlaubt ist: Die
  Nutzungsbedingungen der IAEA erlauben Kopieren und Anpassen auch in Produkten, mit Nennung der IAEA und ohne Anschein
  einer Empfehlung; die Seite der Nuclear Data Section (nur als Suchzitat gesehen) erlaubt die Wiedergabe mit
  Quellenangabe, aber ohne Gebühren. Vorher gründlich prüfen: die NDS-Seite selbst lesen, „Rechte Dritter“ (ENSDF wird
  vom internationalen NSDD-Netz ausgewertet, verteilt vom NNDC) klären, im Zweifel bei der IAEA-NDS nachfragen.
- **PGAA (Excel-Liste, IAEA STI/PUB/1263):** geprüft 2026-12-25. Die PGAA-Seiten der IAEA (`www-nds.iaea.org/pgaa/`,
  `nds.iaea.org/pgaa/pgaa7/`) sperren Programme mit einer Cloudflare-Abfrage („Enable JavaScript and cookies“, HTTP
  403), auch ein Abruf über ein Werkzeug scheiterte. Ein automatischer Download ist damit nicht möglich und wird auch
  nicht umgangen. Laut Suchergebnissen bietet die Seite die angenommene PGAA-Datenbank als Excel, PDF und Text an
  (vermutlich die Herkunft unserer Excel-Liste), dazu die Archivdaten von Lone, Reedy und Frankle; Stand laut IAEA
  statisch (2006/2011). Weg für die Nutzer: die Datei im Browser selbst laden und mit `nucdb import pgaa <datei>`
  einlesen. Die Prompt-Gammas deckt ohnehin EGAF ab; eigen sind nur k0-Faktoren und Aktivierungslinien (NAA). Für k0
  nennt das NAA-Portal der IAEA eine Datenbank der IUPAC (k0-Datenbank) zum Herunterladen; deren Bedingungen und Format
  sind noch zu prüfen. Nutzungsbedingungen der PGAA-Seiten: nicht lesbar, weiter offen.

### Umsetzung (2026-12-25)
- **Annahmen zur ausstehenden Antwort des LNHB** (E-Mail vom 2026-12-25, Antwort steht aus; entschieden 2026-12-25,
  bei anderer Antwort anpassen): Alte Stände dürfen nicht aufbewahrt werden, also **keine Historie** (ein neuer Stand
  ersetzt den alten, `remove` löscht alles; auch `nucdb ddep-check --update` legt keine `…-bis-<Datum>`-Kopie mehr
  an). Der **eigene Download durch den Nutzer** ist erlaubt. Die **Zitierweise bei unvollständiger Bandliste** (Band ohne
  Literaturangabe, derzeit 26: allgemeiner Verweis auf die Nuklidtabelle des LNHB) reicht.
- **Statt einer zusätzlichen Schicht eine vollständige lokale Datenbank des Nutzers** `<Benutzerdaten>/nucdb-local/`:
  Kopie der Grunddatenbank (NucOffice-Datenordner, sonst mitgeliefert), darauf dieselben Importer wie bei
  `build --local` in der Reihenfolge von `BUILD_STEPS`. Grund: Eine Schicht hätte Nuklide, `decay_source`, Werte und
  Zeilenindex an vielen Stellen von `db.py`, `selection.py` und `validate.py` zusammenführen müssen. Geprüft: Kopie
  der verteilten Datenbank + DDEP ergibt dieselben Datensätze wie ein voller Aufbau mit DDEP an seiner Stelle (nur
  `retrieved_at` in `sources.json` weicht ab); Bauzeit rund 3 s, `validate` ohne Fehler.
- **Fundort:** Die lokale Datenbank des Nutzers kommt vor NucOffice (Spezifikation 2.2), aber nur, wenn es sie gibt und
  ihre Hauptversion passt. Das Manifest nennt die Grundlage (`local`); ändert sich diese (Update von NucDB oder
  NucOffice), warnt die API (`db.local_info["stale"]`), der Editor zeigt „veraltet“, `nucdb local rebuild` baut ohne Netz
  neu.
- **Befehle:** `nucdb local [status|load|check|remove|rebuild]` statt `nucdb fetch`/`nucdb import`, weil diese schon
  Pflegebefehle für `db-local` sind. Editor: *Datei → Quellen selbst laden …* (Bedingungen, Laden im Hintergrund,
  Vergleich mit dem LNHB, Entfernen, Neu bauen); der Tab **Quellen** zeigt je Quelle „abgerufen“ und „bei der
  Herausgeberin“ (`source_date`, Spezifikation 4.2). Rohdaten unter `<Benutzerdaten>/nucdb-sources/<Quelle>/` mit
  `nucdb-state.json` (geladen am, Bedingungen angenommen am).
- **Je Quelle:** DDEP lädt zwei Archive (Lara, ENSDF-Format mit Betazweigen) und die Nuklidtabelle vom LNHB (drei Abrufe); EGAF liest weiter aus pyEGAF (nichts kopiert,
  fehlt pyEGAF später, meldet der Status das); PGAA übernimmt die vier Excel-Dateien aus einem Ordner des Nutzers.
  Programmpakete: DDEP geht, EGAF und PGAA nicht (pyEGAF bzw. xlrd fehlen dort).
- **Noch offen:** ob der Excel-Download der IAEA dieselben Dateien und Spalten hat wie unsere Excel-Liste (nicht
  prüfbar, die Seite sperrt Programme); k0 aus der IUPAC-Datenbank; Korrekturen aus `curation/` für nicht weitergebbare
  Quellen werden in der lokalen Datenbank des Nutzers nicht angewandt (`curation/` wird nicht mitgeliefert; derzeit
  betrifft keine Korrektur diese Quellen). ENSDF-LEVELS bleibt wie oben „vorerst nicht“.

## 18. Plan: Etappe 12 – Spaltausbeuten, Strahlenschutz, Abschirmung, Beta/LSC (geplant 2026-12-29)

Ziel: die Datentypen ergänzen, die im radiochemischen Alltag noch fehlen. **Reihenfolge:** zuerst die Konsistenzprüfung
des Bestands, danach diese Etappe. Bewusst weggelassen (entschieden 2026-12-29): weitere Neutronenquerschnitte
und Resonanzintegrale (gearbeitet wird fast nur thermisch), Produktion mit geladenen Teilchen, chemische Daten.

### Machbarkeit und Rechte (geprüft 2026-12-29)

| Daten | Quelle | Zugang | Rechte | Einstufung |
|---|---|---|---|---|
| Spaltausbeuten, unabhängig und kumulativ | JEFF-4.0 (NEA, 2025) | eine Datei, 4,4 MB, ENDF-Format; Download getestet | CC BY 4.0 (Datensatz doi:10.82555/trtwt-k2828) | **verteilbar** |
| Gegenprobe dazu | LiveChart-API `cumulative_fy`, `independent_fy` | CSV, eine Abfrage je Spaltkern; getestet (U-235) | IAEA Terms of Use | nur Vergleich |
| Freigrenzen, Freigabewerte, HRQ-Werte, Oberflächenkontamination, Tochternuklide | StrlSchV Anlage 4, Tabellen 1 und 2 | XML von gesetze-im-internet.de; beide Tabellen lesbar (getestet) | amtliches Werk, § 5 Abs. 1 UrhG: kein Urheberrechtsschutz | **verteilbar** |
| Dosiskoeffizienten innere Exposition (für Deutschland maßgeblich) | StrlSchV Anlage 18 verweist auf BAnz 160 a/b (28.08.2001), BAnz AT 10.05.2023 B7 (beruflich) und B6, BAnz AT 04.07.2022 B13 (ungeborenes Kind) | Tabellen als PDF (BASE); hier nicht abrufbar, Lesbarkeit offen | amtliche Bekanntmachung, aber BASE nennt die Rechte der ICRP, und die ICRP verlangt eine Erlaubnis | **nur lokal** |
| Dosisleistungskoeffizienten äußere Exposition (Luft, Wasser, Boden) | EPA FGR 15 (Fassung Juli 2025, 1252 Nuklide) | ZIP mit ASCII-Tabellen | US-Behörde; Lizenztext nicht gefunden | lokal, bis geklärt |
| Photonen: μ/ρ und μen/ρ, Fluoreszenz- und Augerdaten | xraylib | Datendateien im Quellpaket | BSD (laut Projekt); Herkunft der Tabellen je Datei prüfen | voraussichtlich **verteilbar** |
| Dasselbe von NIST (XCOM, SRD 126) | NIST | Web-Tabellen lesbar | „All rights reserved“, Wiedergabe nur mit Erlaubnis | nicht übernehmen, nur Stichproben |
| Bremsvermögen und Reichweiten (ESTAR, ASTAR) | NIST SRD 124 | Web-Formular | wie oben | **selbst rechnen** (Bethe-Formel nach ICRU 37), NIST nur als Stichprobe |
| Betaspektren | LiveChart-API `bin_beta` | CSV, eine Abfrage je Nuklid; getestet (Sr-90, Y-90) | IAEA Terms of Use, Rechte Dritter vorbehalten | erst lokal |
| Dasselbe, selbst gerechnet | BetaShape 3.0 (LNHB) | Programm für Linux, Windows, macOS | Lizenz noch nicht gelesen | Reserve |

NIST ist damit kein Baustein. Die Einstufung ist eine sorgfältige Lesart, keine Rechtsberatung.

### Schritte
1. **Spaltausbeuten:** Importer für ENDF MF=8, MT=454/459; neue Datei `fission_yields.json` (Spaltkern, Energiegruppe,
   Produkt mit Isomer, unabhängige und kumulative Ausbeute mit Unsicherheit). Prüfung: Summe der unabhängigen
   Ausbeuten 2, Vergleich mit LiveChart, kumulative Werte gegen unsere Zerfallsketten. API, CLI, Editor-Tab.
   Spontanspaltung (Cf-252) aus dem eigenen JEFF-Datensatz.
2. **Freigrenzen (StrlSchV):** `regulatory.json` mit Rechtsstand und Fundstelle je Datensatz. „+“ und Tochternuklide
   übernehmen, sonst wird falsch summiert. Hilfsfunktion Summenformel. Immer sichtbar: Rechtsstand und „maßgeblich
   ist der amtliche Text“. Aktualisieren nur auf Befehl.
3. **Abschirmung und Selbstabsorption:** `photon_attenuation.json` je Element über der Energie, Gemische über
   Massenanteile (Wasser, Blei, Stahl, Beton, Glas, Szintillator). Rechenhilfen: Transmission, Halbwertsschicht,
   Selbstabsorption einfacher Probenformen, Kerma-Leistungskonstante aus unseren Linien. Aufbaufaktoren fehlen
   zunächst; das muss am Ergebnis stehen.
4. **Beta und LSC:** Betaspektren je Nuklid (ausgedünnt gespeichert), Summenspektren für Nuklide im Gleichgewicht
   (Sr-90/Y-90), Bremsvermögen, CSDA-Reichweite, Bremsstrahlungsausbeute. Prüfung: Mittelwert des Spektrums gegen
   `mean_energy_kev`. Darauf aufbauend Zählausbeute gegen Quench (Birks) für das LSC-Tool.
   In den Daten haben 1351 Nuklide (lokal 1600) Betazweige: Der Abruf läuft einmalig und gedrosselt bei der
   Entwicklung, nie beim Nutzer (Abschnitt 17).
5. **Dosiskoeffizienten:** innere Exposition aus den Bekanntmachungen, getrennt nach beruflich und Bevölkerung,
   Aufnahmeweg, Lungenabsorptionsklasse, Altersgruppe; `redistributable: false`. FGR 15 für die äußere Exposition.
   Am aufwendigsten wegen der PDF-Tabellen, daher zuletzt.

Die neuen Dateien sind Ergänzungen (Spezifikation 1.9, MINOR). Schritte 1 bis 4 sind voneinander unabhängig und können
einzeln veröffentlicht werden.

### Offen
- Anfrage an ICRP bzw. BfS, ob die Dosiskoeffizienten in einem kostenlosen Programm verteilt werden dürfen.
- PDF-Tabellen der Dosiskoeffizienten: Sind sie zuverlässig maschinell lesbar?
- Nutzungsrechte von FGR 15, Lizenz von BetaShape, Herkunft der einzelnen xraylib-Tabellen.
- H*(10) je Nuklid braucht Umrechnungskoeffizienten (ICRP/ICRU); bis dahin nur Luftkerma.
