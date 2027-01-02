# Änderungen

Paketversionen (Git-Tags). Die Spezifikation hat eine eigene Version (`docs/NUCDB-SPEC.md`,
Abschnitt 11); Tools prüfen die Spezifikation über `schema_version`, nicht die Paketversion.

## Unveröffentlicht

- **Editor, Speichern:** Nach ergänzter Dateiendung wird vor dem Überschreiben gefragt; Namen mit Punkt („Probe 1.2“) bleiben
  vollständig.
- **Editor, Fehler:** Unerwartete Programmfehler erscheinen als Meldung statt nur im Terminal.
- **Editor, Zahlenfelder:** Ein Komma oder Punkt in einem Feld für ganze Zahlen fällt nicht mehr still weg (aus „5,2“ wurde 52).

## 1.9.0 – 2026-12-30

Daten inhaltlich geprüft und berichtigt (Datenstand 2026.12.7), bessere Betadaten in lokalen Datenbanken. Spezifikation **1.8**
(voll kompatibel zu 1.7): Kennzeichen für Doppellinien, Sammelzeilen und genäherte Werte.

- **Betazweige aus DDEP (lokale Datenbanken):** Endpunkte, Anteile und mittlere Energien von rund 155 Nukliden kommen jetzt aus DDEP
  statt aus ENSDF. ENSDF rechnet verbotene Übergänge mit der erlaubten Spektrenform, dadurch war die mittlere Energie z. B. bei Cl-36,
  Rb-87, Bi-210 und I-129 falsch. Unmögliche Werte der Quelle werden verworfen, Lücken aus ENSDF gefüllt (`note`). Wer DDEP schon selbst
  geladen hat, lädt es einmal neu (`nucdb local load ddep`).
- **Bi-210:** mittlere β-Energie in der verteilten Datenbank als genähert gekennzeichnet (Messungen liegen deutlich tiefer).

- **Datenfehler behoben – Strahlung beim falschen Isomer (Datenstand 2026.12.4):** Der ENSDF-Import setzte „Energie 0“
  mit dem Grundzustand von NUBASE gleich, ohne Halbwertszeit und Spin zu prüfen. Halten beide Quellen verschiedene
  Zustände für den Grundzustand, standen Linien beim falschen Nuklid (Tb-154, La-146, Eu-138, Re-170 …), manche Zustände
  entfielen (Sb-120m, Ta-178, Nb-89m, Bk-246, Es-256 …) oder wurden addiert (Ho-156m, Tc-88m). Jetzt werden alle Zustände
  eines Kerns gemeinsam nach Halbwertszeit, Spin und Energie zugeordnet, jeder höchstens einem Nuklid. In der
  verteilten Datenbank ändern sich die Strahlungsdaten von rund 60 Nukliden, 38 haben erstmals Gammalinien; alle übrigen
  bleiben gleich. Zustände, die NUBASE nicht führt (z. B. Pm-152 mit 13,8 min), fehlen weiterhin.
- **Einzelne Datenfehler behoben (Datenstand 2026.12.5):** In-115m hatte 20-fach zu hohe Betaintensitäten, Pt-182 den
  Zerfallsanteil 0,962 % statt 99,962 % (Druckfehler in NUBASE; jetzt aus ENSDF). Bei Rb-84, Tc-92 und Cd-103 nennt die Quelle den
  β⁺-Endpunkt an der Stelle der EC-Energie: Endpunkte berichtigt, der fehlende Zweig von Rb-84 (12,6 %) ist da.
- **Spezifikation 1.8 – Kennzeichen für Datenprobleme:** `repeated` bei Gammalinien, die ENSDF doppelt führt (161 Nuklide, beim
  Addieren überspringen); in lokalen Datenbanken `per_capture_flag` und `sigma_capture_b_flag` bei unmöglichen EGAF-Werten.
- **Weitere Datenfehler behoben (Datenstand 2026.12.6, Prüfung häufig genutzter Nuklide):** Cl-36 hatte einen 8-fach zu hohen
  β⁺-Anteil (jetzt 0,00166 % nach Pierson 1967, 511 keV entsprechend), Pu-242 bei 103,5 keV eine 10-fach zu hohe Intensität
  (Zehnerfehler in ENSDF), Tc-99 eine zu kleine mittlere β-Energie (jetzt gemessen: 98,51 statt 84,6 keV).
- **Sammelzeilen gekennzeichnet:** ENSDF nennt neben Einzellinien auch deren Summe (Röntgen `KB`, Auger `K`, Konversion `N+`). Sie tragen
  jetzt `sum_line`; wer Intensitäten addiert, überspringt sie (K-Röntgen war sonst rund 20 % zu hoch).
- **Genäherte Werte gekennzeichnet:** mittlere β-Energien höher verbotener Übergänge (`mean_energy_kev_flag`) und 51 Einfangquerschnitte,
  die in ENDF/B nur auf künstlichen Resonanzen beruhen (`flag: "~"`, z. B. Ca-41). Der Editor zeigt beides mit „≈“.
- **Zerfallswege mit DDEP** (lokale Datenbanken): Spontanspaltung und andere kleine Zweige, die DDEP nicht nennt, kommen aus NUBASE dazu
  (Cf-252 3,1 %, Pu-242, U-238 …); der α-Zweig von Pb-210 steht nicht mehr auf 0.
- **Aktivierungslinien** (lokale Datenbanken) nennen das Isomer, das zerfällt (`Co-60m` statt `Co-60` bei 10,5 min);
  Eigenstrahlung des Targets (K-40, Lu-176 …) ist mit `target_decay` gekennzeichnet.
- **`nucdb validate`** prüft auch die Plausibilität: Intensitäten gegen Zerfallsanteile, Energien gegen Q-Werte, Quellen
  gegeneinander, Aktivierung und Einfang. Zusammengefasst je Prüfung, mit `--details` je Nuklid.

## 1.8.0 – 2026-12-28

Nicht weitergebbare Quellen selbst laden, Fehler bei eigenen Zerfallswegen behoben; Datenstand 2026.12.3 unverändert.
Spezifikation **1.7** (voll kompatibel zu 1.6): optionale Nuklidfelder `ddep_citation` und `ddep_updated`, lokale Datenbank des
Nutzers als Fundort, Manifest-Block `local`, Quellenfeld `source_date`, API `db.local_info` und `nucdb.local_sources`.

- **Nicht weitergebbare Quellen selbst laden:** `nucdb local load ddep|egaf|pgaa` bzw. im Editor *Datei → Quellen
  selbst laden …* zeigt die Bedingungen der Quelle und lädt sie nach Zustimmung für den eigenen Gebrauch: DDEP vom
  LNHB, EGAF aus pyEGAF, PGAA aus selbst geladenen Excel-Dateien. Daraus entsteht die lokale Datenbank des Nutzers
  (`~/.local/share/nucdb-local/`), die alle Programme mit NucDB von selbst nutzen. NucDB verbindet sich nie von sich
  aus; `nucdb local`, `nucdb sources` und der Tab **Quellen** zeigen, wie aktuell eine Quelle ist, `nucdb local check
  ddep` vergleicht auf Befehl mit dem LNHB. Alte Stände werden nicht aufbewahrt; `nucdb local remove` löscht alles.
  Nach einem Update von NucDB meldet NucDB die lokale Datenbank als veraltet, `nucdb local rebuild` baut sie ohne Netz neu.

- **DDEP – Bedingungen des LNHB:** Das LNHB hat am 2026-12-24 geantwortet: Nutzung erlaubt, aber nicht in Software,
  die verkauft wird, keine Weitergabe der Daten in anderer Software, Zitat je Nuklid, aktueller Stand. DDEP bleibt
  deshalb nur lokal; `sources.json`, `DATA-LICENSE.md`, Spezifikation 4.12 und `KONZEPT.md` Abschnitt 16 nennen die
  Bedingungen.
- **Zitat je Nuklid:** Der DDEP-Import schreibt die Veröffentlichung der Auswertung nach der Nuklidtabelle des LNHB
  (`ddep_citation`, Metrologia-Artikel bzw. Monographie BIPM-5) und das Datum der letzten Änderung (`ddep_updated`).
  Der Editor zeigt das Zitat in der Kopfzeile des Nuklids und in den Zerfallsreihen, `nucdb show` ebenso.
- **`nucdb ddep-check`:** vergleicht den DDEP-Zwischenspeicher mit der Nuklidtabelle und dem RSS-Feed des LNHB und
  meldet geänderte und neue Nuklide sowie Bände ohne Literaturangabe; `--update` lädt neu.

- **Fehler behoben – eigene Zerfallswege ohne Zerfallsart:** `effective_branching` war zu klein (bis hin zu 0), wenn ein
  Zweig keine Zerfallsart hatte und es weitere Zweige gab: Diese galten fälschlich als seine Teilzweige und wurden
  abgezogen (Mo-99 mit Tc-99m 87,73 % und Tc-99 12,27 % ohne Art ergab 75,46 % und 0). Betroffen waren Ketten und
  Aktivitäten in allen Programmen, die NucDB nutzen, aber nur mit solchen eigenen Einträgen im Overlay; die verteilte
  Datenbank nennt immer eine Zerfallsart, ihre Werte ändern sich nicht.

## 1.7.1 – 2026-12-24

Fehlerbehebung: Datenstand 2026.12.3 ohne doppelte Röntgenlinien, schnelleres Niveauschema. Spezifikation 1.6 und
Format der Datenbank unverändert.

- **Datenfehler behoben (Datenstand 2026.12.3):** Jede ENSDF-Röntgenlinie stand zusätzlich als Gammalinie (G) in
  `decay_gamma.json` (8507 Zeilen; Cs-137 hatte sieben statt einer Gammalinie, die 20 Nuklide der plotSPE-Bibliothek
  192 statt 116 Linien). Die LiveChart-API liefert die Röntgenlinien auch in der Gamma-Abfrage; der Importer gleicht
  sie jetzt mit der Röntgenabfrage ab. Dadurch bleiben bei 35 Nukliden ohne Gammalinie über 0,1 % deren stärkste
  schwache Gammalinien erhalten (Fe-55, Ac-227 …). Lokale Datenbanken mit DDEP zeigten den Fehler nur, wo ENSDF die
  Quelle ist. `nucdb validate` meldet solche Doppel jetzt als Fehler.
- **Import ENSDF:** Der Zwischenspeicher kann mehr Massenketten enthalten als die verteilte Datenbank braucht (für
  lokale Datenbanken auch T½ < 1 s); `nucdb build` nimmt jetzt nur die Ketten wie beim Abruf, dazu die Glieder der
  Zerfallsreihen auch über seltene Zweige (Rn-218).
- **Niveauschema lädt schnell:** Der erste Klick dauerte mit lokaler Datenbank eine halbe Minute, weil die ganzen
  Niveau-, Übergangs- und Zuordnungsdateien (über 100 MB) gelesen wurden. Jetzt liest NucDB nur die Datensätze des
  gezeigten Kerns. Neuer Zeilenindex `nucdb.lineindex` (Byte-Bereiche je Nuklid, gespeichert im Benutzer-Cache
  `~/.cache/nucdb/index/`); der Editor baut ihn nach dem Start im Hintergrund. `db.levels()`, `level_gammas()`,
  `placements()`, `placement_of()` und `prompt_gammas(target=…)` liefern dasselbe wie zuvor; Dateien in anderer
  Textform werden wie bisher ganz gelesen. Nuklidnamen werden beim Laden nur einmal je Schreibweise normalisiert.
- **Niveauschema – Anteile an der Fütterung:** überlagerten sich bei nahen Niveaus (O-19), obwohl Platz war. Sie
  stehen jetzt über ihrem Pfeil, bei engen Niveaus mitten auf dem eigenen Pfeil und bei Bedarf zwei nebeneinander;
  erst wenn das nicht reicht, werden sie auseinandergezogen (mit Hinweis). Neues Häkchen *Anteile an der Fütterung*
  (wird gemerkt, auch im Rechtsklickmenü) blendet sie aus.

## 1.7.0 – 2026-12-19

Spezifikation 1.6 (gekürzte Zerfallsanteile), Dunkelmodus, Peak-Suche mit T½ über Mutternuklide und die
Fehler aus der Gesamtprüfung des Programms. Format der Datenbank unverändert, voll kompatibel zu 1.6.0.

- **Spezifikation 1.6 – gekürzte Zerfallsanteile:** Ergeben die effektiven Anteile einer Mutter aus einer Quelle
  zusammen mehr als 1, kürzt `db.decay_modes()` sie auf 1 (rund 150 Mütter, 25 davon um mehr als 1 %). Der einzige
  100-%-Zweig verliert den Überschuss (Co-60m: IT 99,75 %), sonst werden alle Zweige anteilig verkleinert. Neue
  Attribute `DecayMode.normalized` und `branching_sum`; Editor (Nuklid, Zerfallstabelle) und `nucdb show` zeigen
  „gekürzt“, `nucdb chain --csv` hat die Spalte `normalized`.
- **Peak-Suche – T½ mit Mutternukliden:** Häkchen *mit Mutternukliden* am T½-Filter (zählt die längste
  Halbwertszeit der nachliefernden Nuklide) und die mitgelieferte Voreinstellung *Langlebige und Kettenglieder
  (T½ ≥ 1 h)*: Cl-40 steht bei 1460,8 keV nicht mehr vor K-40, Tl-208, Pa-234m und Bi-214 bleiben.
  `PeakSearcher.supported_half_life()`, `Query.half_life_parents`.
- **Zerfallsreihen:** Die Häkchen *Seltene Wege*, *Vermutete Wege* und *Historische Namen* werden gemerkt.
- **`nucdb info`:** Werte stehen auch auf Englisch bündig untereinander.
- Aufgeräumt: ungenutzte Importe und Variablen (pyflakes).

- **Dunkelmodus**: *Ansicht → Farbschema* mit System, Hell und Dunkel; gilt sofort und wird gemerkt. Zerfallsreihen,
  Niveauschema und Plots (matplotlib) folgen dem Schema, exportierte Plot-Bilder bleiben hell. Hervorhebungsfarben
  (Fehler, eigene Einträge, Links) kommen aus einer gemeinsamen Tabelle (`gui/theme.py`). `render.draw(theme=…)`.
- **Grafiken hell oder dunkel**: im selben Menü *Grafiken wie Oberfläche (Export hell)*, *immer hell* oder *immer
  dunkel (auch Export)* – für Plots, Zerfallsreihen und Niveauschema. Kommandozeile: `nucdb plot … --dark`.
- **Kommandozeile zweisprachig** (TOOL-SPEC 8): Ausgaben, Fehlermeldungen und Hilfe auf Englisch oder Deutsch, nach
  `--lang en|de`, `NUCDB_LANG` oder der Systemsprache; gleicher Katalog wie der Editor. `--lang` gilt auch für den
  Editor. Elementnamen und Texte in Plot-Bildern (Legende, Hinweise) erscheinen ebenfalls übersetzt.
- `nucdb plot -o` überschreibt vorhandene Dateien nur mit `--force`.
- **Programmpaket** (`tools/make_exe.py`, TOOL-SPEC 12): heißt jetzt `NucDB` (Version im Dateinamen), enthält die
  Kommandozeile (mit Argumenten gestartet; unter Windows zusätzlich `nucdb-cli.exe`) und die Lizenztexte aller
  mitgepackten Bibliotheken; unter Linux optional als AppImage. Der erweiterte `--selftest` läuft nach dem Bauen.
- Der Editor beendet sich bei SIGTERM sauber (z. B. „Stoppen“ in NucOffice).
- Behoben: nach Dunkel → Hell blieb ein zuvor markiertes Eingabefeld (T½-Filter) dunkel; `nucdb plot --help` brach
  wegen eines `%` im Hilfetext ab; `| head` hinter einem Befehl führte zu einer Fehlermeldung.
- Behoben (Gesamtprüfung, Daten): Einheiten in gemischter Schreibweise wechseln nicht mehr die Größenordnung
  (`mBq/g`, `meV`, `Mb`, `Ms` wurden als MBq/g, MeV, mb, ms gelesen; `mev`, `MS` bleiben erlaubt).
  `add_nuclide` im Overlay ersetzte ein zentrales Nuklid, wenn es schon eigene Werte hatte. Kuration: neu gesetzte
  Zerfallswege entfernen die alten derselben Quelle (vorher blieben alte Töchter stehen, Summe über 1); eine
  unbekannte Verzweigung bleibt bei der Übernahme unbekannt statt 0; erneutes `add_nuclide` behält kuratierte Werte;
  nach `remove_value` bleibt ein Wert bevorzugt; `apply` behält das Import-Protokoll in `changelog.json`.
  `nucdb build` baut in einen Nachbarordner und tauscht erst am Ende (ein Abbruch lässt die alte Datenbank stehen;
  Ordner ohne `manifest.json` werden nicht geleert). `nucdb import` nutzt dieselben Schritte und Grenzen wie
  `build`, sperrt nicht weitergebbare Quellen für `src/nucdb/data` und stürzt bei `--download` nicht mehr ab.
  Geschriebene Dateien bekommen die üblichen Rechte statt 0600. LiveChart-Abruf höchstens 3 Verbindungen, Teilausfälle
  werden gemeldet.
- Behoben (Eingaben): Textgrößen wie `spin_parity` (`5+`) lassen sich setzen; Werte dürfen jede passende Einheit
  haben (`1.2 MeV`), Unsicherheiten Dezimalkomma und die Einheit des Werts; T½ ≤ 0 und „stabil“ mit T½ werden
  abgelehnt. Bearbeiten belegt nur Texte vor, die sich wieder speichern lassen (vorher scheiterten z. B. alle
  NUBASE-T½), und übernimmt „bevorzugt“ vom vorhandenen Wert. Zerfallsarten mit Ziffer (`2B-`, `14C`, `2p`) im
  Dialog „Eigene Zerfallswege“. Nuklidnamen mit typografischen Strichen (`Co–60`) und hochgestellten Ziffern (`⁶⁰Co`);
  `m0` wird abgelehnt. `12.3(1.2) keV` wird gelesen; ∞ und NaN werden angezeigt statt eine Ausnahme auszulösen.
- Behoben (Abstürze): Zerfallsreihen nach Ausblenden einer gewählten Kachel (KeyError); Mausrad-Zoom blieb nach
  „Einpassen“ großer Schemata hängen; Ausgleichsgerade auf Kategorie-Achsen bzw. mit Werten ≤ 0 bei log. Achse;
  Einfangansicht ohne Primärlinie. Eine beschädigte `manifest.json` oder falsche Typen in Overlay,
  `lookup_targets.json` und `plots.json` werden gewarnt bzw. übersprungen, statt den Start zu verhindern. Fehler beim
  Schreiben (CSV der Peak-Suche, Vorlagen, eigene Größen, Kalibrierung der Nuklidkarte, `nucdb plot -o`) erscheinen
  als Meldung; die CSV startet im Home- bzw. zuletzt benutzten Ordner statt im Arbeitsordner. Tabwechsel ohne
  Kurationsordner lud jedes Mal die zentrale Datenbank neu (mehrere Sekunden).
- Behoben (Bedienung): Niveauschema – frühere Auswahl blieb orange, Export ohne Endung bzw. mit Fehler ließ die
  Exportfarben stehen, unlesbare Filterzahlen werden markiert; Q-Wert bei Isomer-Müttern (Q des Grundzustands +
  Anregung). Plots – eine ungültige Bedingung fällt nicht mehr still weg (auch nicht in Vorlagen), der Bildexport
  übernimmt den gezoomten Ausschnitt, Fokuswechsel in Z/N/A wechselt nicht mehr die Vorlage, Raster mit allen Zuständen
  zeigt den Grundzustand (wie der Klick). Peak-Suche lehnt FWHM ≤ 0 ab. Suche „n“ findet wieder etwas; ein
  ausgefiltertes Nuklid bleibt nicht gewählt. Keine DDEP-PDF-Links für Nuklide ohne eigene DDEP-Datei. Neustart des
  Programmpakets mit Argumenten startet wieder den Editor; `--curation` auf schreibgeschützter Datenbank meldet sich.
  Ein sofortiger Abbruch des Datenblatt-Scans wird als Abbruch gemeldet.
- Behoben (Sprache): Dezimalkomma nur noch in der deutschen Oberfläche (Molmasse, Reihen, Q-Werte, Linien), T½ in
  Peak-Suche, Niveauschema und Nuklidliste mit Komma. Englische Kommandozeile: Tabellenzeilen (`plot --list`,
  `sources`) vollständig übersetzt, Reihentexte („fission products“, „very rare“) und Zahlen mit Punkt, Fehler von
  `convert` mit „Error:“; leere Felder in Meldungen verhindern die Übersetzung nicht mehr. `--lang`, `--db`,
  `--no-overlay`, `--all-sources` auch hinter dem Unterbefehl. Die im Editor gewählte Sprache gilt auch für die
  Kommandozeile (TOOL-SPEC 9.1; Datei `~/.config/nucdb/language`). Dunkles Schema: Kasten der Ausgleichsgerade und
  Histogrammränder nicht mehr weiß.
- Behoben (Kleinkram): `find` lehnt Energie ≤ 0 und negative Toleranz ab und weist auf `--min-intensity` bei
  `--prompt` hin; `show` prüft Einheiten vor der Ausgabe; `levels` nennt die Quelle auch bei leerem Filter;
  `plot --width/--height ≤ 0` und `--bins < 0` werden abgelehnt; „Unbekannte Größe“ nicht mehr doppelt.
  `validate` prüft `isomer_feeding.json` (Quelle, Mutter, Isomer, Anteil) und wertet Wahrheitswerte nicht als
  Zahlen. `build-base` behält kuratierte Sonderlinien. `tools/make_release.py` löscht in `dist/` nur die eigenen
  Dateien (das Programmpaket bleibt). Die Hervorhebung der Doku-Suche zerlegt kein HTML mehr.

## 1.6.0 – 2026-12-18

Spezifikation **1.5** (MINOR, voll kompatibel zu 1.3 und 1.4). Datenstand 2026.12.2, Werte der verteilten
Datenbank unverändert. Spezifikation 1.4 (Quellenwahl) kommt mit demselben Paket.

- **Englische Oberfläche**: *Ansicht → Sprache / Language* (Deutsch/Englisch, gilt nach Neustart, erster Start nach
  Systemsprache). Alle Menüs, Tabs, Dialoge, Meldungen, Tooltips, Plot-Vorlagen und die Kurzanleitung; Zahlen auf
  Englisch mit Dezimalpunkt. Katalog `gui/i18n_en.json`, Pflege mit `tools/i18n.py` (Handbuch Abschnitt 7).
- **Ausführliche HTML-Dokumentation** im Paket (`nucdb/docs/`, auch im Programmpaket): Startseite, Handbuch, neues
  Kapitel **Physik und Rechenwege** (`docs/PHYSIK.md`, Formeln offline als SVG), Spezifikation, Einbindung,
  **API-Referenz** aus den Docstrings und eine Volltextsuche. Editor: *Hilfe → Dokumentation*, *Physik und Rechenwege*,
  *API-Referenz*. `tools/build_docs.py` baut alles; `docs/html/` entfällt.
- **Niveaus der Gammalinien** (nur lokale Datenbanken): `nucdb build … --local` schreibt `decay_placement.json` mit
  Start- und Endniveau aus dem vorhandenen LiveChart-Zwischenspeicher (Quelle `ENSDF-LEVELS`, nicht weitergebbar).
  DDEP-Linien werden über Tochter und Energie zugeordnet, notfalls über die Intensität; Mehrdeutiges bleibt markiert.
  Stand: 56 539 ENSDF- und 5 708 DDEP-Linien zugeordnet, 1 760 mehrdeutig.
- API: `db.placement_of(linie)`, `db.placements(name)`, `db.has_placements()`, Klasse `Placement`.
- **Kernniveaus** (nur lokal): `nucdb fetch levels` holt adoptierte Niveaus und Gammaübergänge je Kern von der LiveChart-API
  (Zwischenspeicher, fortsetzbar, höchstens 3 Verbindungen); `build --local` und `nucdb import levels` schreiben
  `levels.json` und `level_gammas.json`. API `db.levels()`, `db.level()`, `db.level_gammas()`, `db.has_levels()`,
  Klassen `Level`, `LevelGamma`; Niveaus von Isomeren tragen deren Namen. CLI `nucdb levels NAME [--gammas] [--csv]`.
- **Editor: Tab „Niveauschema“** (nur lokal): Niveaus eines Kerns oder Zerfallsschema mit Mutter, β-/EC-/α-Fütterung und
  Intensitäten pro Zerfall; Farbe nach Intensität oder Multipolarität; Filter (Energie, Intensität, Jπ, Multipolarität,
  T½, nur im Zerfall, nur beobachtete Linien, von/zu einem Niveau, Kaskaden durch eine Linie) als Voreinstellungen;
  Export SVG, PNG, CSV. Sprung aus der Peak-Suche hebt die Linie hervor. Datenteil `nucdb.levelscheme` (Standardbibliothek).
- Peak-Suche: Spalten „Übergang“ und „Kaskade“ (mit Summenpeaks), einzeln einschaltbar, anfangs aus, werden gemerkt.
- `nucdb validate` prüft die neue Datei.
- **Prompt-Gammas aus EGAF** (nur lokal): `build --local` liest die Daten des Python-Pakets `pyEGAF` (37 777 Linien für
  245 Targets, 8 172 primär) nach `prompt_gamma.json`, Quelle `EGAF`, mit Start-/Endniveau, Einfangzustand und
  Intensität pro Einfang. EGAF gilt vor der Excel-Liste (PGAA-XLS); `prompt_gammas(all_sources=True)` zeigt beide.
  Linienvergleich: 31 615 der 31 616 Excel-Linien finden sich in EGAF, Median des σγ-Verhältnisses 1,000. Deren k0 wird
  auf die EGAF-Linien übertragen (`k0_source: PGAA-XLS`), weil EGAF selbst keins nennt.
  `nucdb fetch egaf` prüft die Installation, `nucdb find --prompt` nennt Produkt, σγ, Quelle und „primär“.
- **Eigene Data Sheets (PDF):** Menü *Nachschlagen* → *Eigenes PDF für A = 60* öffnet eigene PDFs je Massenzahl.
  A kommt aus dem Dateinamen oder dem Titel der ersten Seite (QtPdf), Unklares wird von Hand zugeordnet; Einlesen im
  Hintergrund mit Abbruch, danach nur neue und geänderte Dateien; verschobene Dateien werden gemeldet. Datenteil
  `nucdb.datasheets` (Standardbibliothek).
- **Lokale Datenbank ohne Importgrenzen:** `build --local` übernimmt alle ENSDF-Linien (auch unter 0,1 %) und die Strahlung
  kurzlebiger Nuklide (T½ < 1 s), sofern abgerufen; das Manifest nennt die Grenzen. Die verteilte Datenbank bleibt gleich.
- **Einfang-Niveauschema** im Tab „Niveauschema“: `Fe-56(n,γ)` zeigt Primärgammas vom Einfangzustand; die Peak-Suche
  kennzeichnet Primärgammas und zeigt Übergang und Kaskade auch für Prompt-Gammas.

- **Editor mit Menüleiste:** Datei, Bearbeiten, Nachschlagen, Ansicht und Hilfe ersetzen die Knöpfe der Werkzeugleiste
  und unter den Tabellen; nur „Externe Nuklidkarte“ bleibt als Knopf. Dazu Rechtsklick-Menüs in allen Tabellen,
  Tasten F2 (Wert bearbeiten) und Entf (entfernen, mit Rückfrage).
- Datenbank und Datenstand stehen in der Statusleiste. Gehen Änderungen in die zentrale Datenbank, zeigt sie das rot an.
- Der Tab „Eigene Einträge“ erscheint nur, wenn es welche gibt; über das Menü ist er immer erreichbar.
- **Nachschlagen im Netz:** geteilter Knopf (Strg+L), Menü und Rechtsklick öffnen das gewählte Nuklid im Browser: NuDat 3,
  ENSDF-Datenblatt (PDF), LiveChart der IAEA, DDEP. Adressen sind Vorlagen; eigene Ziele lassen sich ergänzen, Ziele ausblenden
  und sortieren. Der Editor selbst ruft nichts ab. In der Peak-Suche und im Datenfeld der Plots gibt es dafür Rechtsklick-Menüs.
- **Quellen ein- und ausschalten** (Spezifikation **1.4**, MINOR, voll kompatibel zu 1.3): im Tab „Quellen“ per Häkchen oder
  mit `nucdb sources --disable/--enable`. Gilt für alle Tools, die Datenbank bleibt unverändert; Standard: alle an. Der Tab
  zeigt, was jede Quelle liefert und was ohne sie fehlt oder aus einer anderen nachrückt. Lese-API: `NucDB(sources="all")`,
  `db.disabled_sources`, `db.sources_changed()`; `reload_if_changed()` bemerkt Änderungen. Hinweise für Tools:
  `NUCDB-INTEGRATION.md` Abschnitt 1.6a.
- **Hilfe im Programm:** Kurzanleitung (F1), Dokumentation im Browser, Über-Fenster mit Versionen, Lizenz und Quellen.
- **Tab „Zerfallsreihen“:** die vier natürlichen Reihen (Knöpfe) und jede andere Kette („Kette ab …“) als festes Raster
  nach Z und A. Hauptwege, seltene Wege anderer Quellen und vermutete Wege lassen sich zeigen; Cluster-Emission,
  Spaltung, 2β und Wege in andere Reihen sind Marken an der Kachel. Klick hebt die Wege hervor und zeigt den Anteil der
  Zerfälle der Mutter, Doppelklick öffnet das Nuklid, Pfeiltasten folgen den Zerfallswegen, Export als SVG und PNG.
  Aus der Nuklidliste: „In Zerfallsreihe zeigen“; überall per Rechtsklick: „Linien in der Peak-Suche“.
- `nucdb chain --all-paths` zeigt alle drei Stufen der Wege wie der Editor, `--csv` gibt die Zweige als Tabelle aus.
- **Peak-Suche:** Die Gruppen der Zerfallsreihen folgen keinen Zweigen mehr, die die Reihe verlassen. In der verteilten
  Datenbank gehören Pb-209, Bi-209 und Tl-205 (nur über β⁻n von Tl-210 erreichbar) nicht mehr zur U-238-Reihe.

## 1.5.0 – 2026-12-16

Spezifikation **1.3** (Format unverändert), Datenstand 2026.12.2.

- **DDEP nicht mehr in der verteilten Datenbank:** Für die Weitergabe der DDEP-Werte (LNHB/CEA) ist keine Erlaubnis
  belegt. Sie kommen nur noch in lokale Datenbanken (`nucdb build … --local`); auch der Auszug in den Testdaten ist
  entfernt. Halbwertszeiten kommen jetzt aus NUBASE2020, Linien aus ENSDF: 196 Halbwertszeiten ändern sich, 21 davon um mehr
  als 1 %. Intensitäten weichen teils ab (K-40 1460,8 keV: 10,34 → 10,66 %). Nur Cm-248 und Po-218 verlieren ihre
  Gammalinien, weil ENSDF dort keine nennt. Datenstand 2026.12.2, Hinweise für Tools: `NUCDB-INTEGRATION.md` Abschnitt 0.
- **Mehr aus ENSDF:** Die Glieder der vier Zerfallsreihen sind unabhängig von ihrer Halbwertszeit dabei (Po-214, At-217 …).
  Hätte ein Nuklid nur Gamma- oder Alphalinien unter 0,1 %, bleiben die stärksten erhalten (244 Linien).
- **Lizenz der Daten berichtigt:** CC BY 4.0 gilt nur für den eigenen Anteil von NucDB, für die Quelldaten gelten deren
  Bedingungen (`DATA-LICENSE.md`, `sources.json`, Manifest). Der Quellenvermerk für Tools ist angepasst.
- **Peak-Suche:** Die Gruppen der Zerfallsreihen folgen keinen Cluster- und nur vermuteten Zweigen mehr; Tl-208 zählt
  nicht mehr zur U-238-Reihe.

- **Neutron:** Die Auswahl des Neutrons im Editor brach mit einem Fehler ab (`KeyError`, Z = 0 steht nicht in der
  Elementliste); jetzt erscheinen alle Daten, auch die Suche nach „Neutron“ findet es. Neu in der Datenbank: die
  β⁻-Linie des Neutrons (Endpunkt 781,92 keV, ENSDF), die Abruf und Import bisher übersprangen. Datenstand 2026.12.1.

- **Peak-Suche erweitert (Editor):** mehrere Energien auf einmal (Nuklide, die mehrere Peaks erklären,
  zuerst; Ansicht nach Nuklid mit Gegenprobe der stärksten weiteren Linien), Suchfenster ±, nur
  darüber, nur darunter oder Bereich, Toleranz in keV, % oder × FWHM. Wählbare Listen: γ, Röntgen,
  511 keV je β⁺-Strahler, Sonderlinien, Escape-Peaks, α, β⁻/β⁺ (Endpunkt oder Mittelenergie),
  Konversions- und Auger-Elektronen, Prompt-γ und Aktivierungslinien (immer als eigene Liste
  gekennzeichnet). Filter: Intensität, Energieunsicherheit, T½, A, Z (auch Elementsymbol), N,
  Grundzustand/Isomer, Zerfallsart, nur eigene Einträge, beliebige Größen und Formeln aus dem
  Plot-Tab, Nuklidgruppen (Zerfallsreihen, natürliche, Spalt-/Aktivierungsprodukte, Kette ab Nuklid,
  eigene Liste). Live-Suche, Voreinstellungen, letzter Zustand bleibt erhalten, Export als CSV oder in
  die Zwischenablage, alle Treffer in der Nuklidkarte markieren. Neues Modul `nucdb.peaksearch`
  (nicht Teil der Lese-API); Spezifikation unverändert.

- **Eigene Programmdatei:** `tools/make_exe.py` (Extra `bundle`, PyInstaller) baut den Editor mit Plots,
  Nuklidkarte und mitgelieferter Datenbank als Ordner + ZIP, ohne Python. `NucDB-Editor --selftest`.
  Programmdateien werden nicht veröffentlicht.
- **Nuklidkarte unter Windows:** gerenderte Zwischenstreifen (`*.v`) blieben im Kachelordner liegen,
  weil der libvips-Cache sie offen hielt; jetzt wird er nach dem Kacheln geleert. `--selftest` stürzte
  daran beim Aufräumen ab.
- **Datenbank wählen im Editor:** „Datenbank …“ – automatisch, mitgeliefert, NucOffice oder eigener
  Ordner (gemerkt, ab nächstem Start). Lese-API: `locate.packaged_database()`, `nucoffice_database()`.
- **Fehlende Extras (Windows):** Hinweise schlugen `pip install 'nucdb[chart]'` vor – NucDB liegt
  nicht auf PyPI, das fand nichts. Jetzt nennt NucDB den Befehl für genau diese Installation
  (laufender Python-Interpreter, Quellordner bzw. Git-URL der Installation; `nucdb.install`), im
  Dialog zum Kopieren markierbar. Gilt für Nuklidkarte, Editor, Plots und PGAA-Import.
- **Plots erweitert:** abgeleitete Größen Z − N, gerade/ungerade (gg/gu/ug/uu), λ, lg T½, Anteil
  und partielle Halbwertszeit je Zerfallsart (α, β⁻, β⁺/EC, SF), Qα in MeV, 1/√Qα, Z/√Qα,
  Separationsenergien Sₙ, S₂ₙ, Sₚ, S₂ₚ (aus den Massenexzessen). Filter nach Zerfallsart,
  gerade/ungerade und Bereichen für Z, N, A; Linien je Isotop/Isoton/Isobar; Ausgleichsgerade über alle
  Punkte oder je Gruppe (mit R²). Neue Vorlagen `geiger_nuttall`, `geiger_nuttall_z`, `q_alpha`,
  `halflife_nz`, `s2n`, `sigma_n`. CLI: `nucdb plot --decay --parity --z --n --a --connect --fit`.
  Spezifikation unverändert.
- **Formeln in Plots:** Ausdrücke direkt als Achse oder Farbe (`log10(half_life_s) * n / sqrt(a)`),
  Bedingung als Filter (`--where`), eigene benannte Größen (Editor „Eigene Größen …“,
  `nucdb formula list|add|remove`) und eigene Vorlagen (Editor „Als Vorlage speichern …“, im CLI per
  Name). Sicherer Ausdrucksparser (geprüfter Syntaxbaum, nur Standardbibliothek). Gespeichert in
  `plots.json` im Einstellungsordner (`nucdb.locate.user_config_dir()`).
- Größenauswahl im Plot-Tab nach Gruppen geordnet und durch Tippen durchsuchbar; neue Größe „Stabil“
  (1/0).
- **Histogramme** (Darstellung „Histogramm“, `--kind hist`, `--bins`): Klassen je ganzer Zahl,
  automatisch (Freedman–Diaconis) oder fest, logarithmisch bei log. X, gestapelt nach einer Kategorie;
  Export als Klassentabelle. **Kategorien als Achse** (Zerfallsart, gerade/ungerade) mit fester
  Streuung. Neue Vorlagen `halflife_hist`, `decay_count`, `halflife_by_decay`.
- **Plots, magische Zahlen und Auswahl:** neue Größen `z_magic`, `n_magic`, `a_magic`, `doubly_magic`
  (1/0, auch in Bedingungen und eigenen Größen). Der Schalter „Magische Zahlen“ hebt in jedem Plot die
  doppelt magischen Nuklide hervor (Stern, Rahmen im Raster, Dreieck im Histogramm). „Verbinden“ auch
  nach magischen Zahlen, stabilen Nukliden, gleichem Z − N, N − Z oder N/Z (`--connect magic|stable|
  z_minus_n|n_minus_z|n_over_z`). Mehrfachauswahl im Plot-Tab: „Auswahl …“ nimmt ein Nuklid oder eine
  Liste (`C-12, Sn-132, Pb-208`), alle werden markiert, ◀ ▶ wählt, welches das Datenfeld zeigt;
  Strg+Klick fügt hinzu bzw. entfernt. Hinweis zu Klammern und Rangfolge (and vor or) in der Hilfe.
- Knopf „Nuklidkarte“ heißt jetzt **„Externe Nuklidkarte“** und ist farblich abgesetzt.
- **Nuklidkarte:** Beim Kalibrieren folgt dem Mauszeiger eine Zielhilfe (großes Quadrat aus
  haarfeinen Linien, neongrüner Ring mit schwarzem Punkt in der Mitte), darüber das Standard-Fadenkreuz.
  Sie wird im Fenster gezeichnet, weil z. B. Qubes OS eigene Cursorbilder nicht anzeigt.
  Markierung eines Nuklids als neongrüne Eckwinkel (Inhalt bleibt frei), Beschriftungen auf dunklem
  Grund; Rechtsklick „Markierung korrigieren“ übernimmt die richtige Stelle als Kalibrierpunkt;
  Kalibrierpunkte einzeln löschen (Rechtsklick oder „Kalibrierpunkte …“), „Kalibrierung löschen“ mit
  Rückfrage.

## 1.4.0 – 2026-12-01

Spezifikation **1.3** (MINOR, voll kompatibel zu 1.2), Datenstand 2026.12.0.

- **Molmassen** (Wunsch aus ActivityPartitioner: Mengen als Masse eingeben, „1 g U-238“):
  `Nuclide.molar_mass()`, `molar_mass_unc()`, `specific_activity()` (Bq/g, reines Nuklid) und
  `molar_activity()` (Bq/mol); Molmasse aus der Atommasse mit M_u nach CODATA 2018, sonst aus dem
  Massenexzess, auf Wunsch die Massenzahl als Näherung (`mass_number_fallback=True`).
- **Isomere haben eine Atommasse:** `mass_u` für alle 896 Isomere aus dem NUBASE2020-Massenexzess
  (bisher nur Grundzustände aus AME2020).
- **Standardatomgewichte der Elemente** in der verteilten Datenbank: neuer Importer
  `nucdb.importers.ciaaw` (Quelle `CIAAW2021`, Atomic Weights 2021 mit den Revisionen 2024), 84
  Elemente; Intervall-Elemente mit gekürztem Wert und `atomic_weight_interval_u`, Fußnoten in
  `atomic_weight_notes`. API: `Element.atomic_weight`, `atomic_weight_unc`, `atomic_weight_interval`,
  `molar_mass()`. Bisher gab es Atomgewichte nur in lokalen Datenbanken (PGAA-Excel); CIAAW hat Vorrang.
- **Einheiten:** Masse auch in `g mg µg ng pg`, neue Größenarten Molmasse (`g/mol`), spezifische
  Aktivität (`Bq/g`, `Ci/g` …) und molare Aktivität (`GBq/mmol`, `Ci/mmol` …); Konstanten
  `physics.AVOGADRO` und `physics.MOLAR_MASS_CONSTANT_G`.
- Kommandozeile: `nucdb show` zeigt Molmasse und spezifische Aktivität (`--activity-unit`), neu
  `nucdb element U` (Atomgewicht, Molmasse, natürliche Isotope). Editor und Datenfeld im Plot-Tab
  zeigen Molmasse, spezifische Aktivität und Atomgewicht; neue Plot-Größe „Spezifische Aktivität“.
- `nucdb validate` prüft die Atomgewichte gegen Häufigkeit × Atommasse der Isotope und die Summe der
  Isotopenhäufigkeiten je Element (100 %).
- Spezifikation: veraltete Angabe korrigiert, `sigma_capture_b` stammt seit Datenstand 2026.11.4 aus
  ENDF/B-VIII.1 (nicht nur aus lokalen PGAA-Daten).

- **Plots im Editor:** Klick auf einen Punkt zeigt alle Daten des Nuklids in einem Datenfeld neben
  dem Plot (Werte mit Quelle, Zerfall, stärkste γ-Linien); von dort bearbeiten, hinzufügen oder
  „Im Editor öffnen“. Bisher war der Klick nur mit Doppelklick verbunden und im Lupen-/
  Verschiebemodus der Werkzeugleiste wirkungslos. Markiertes Nuklid mit Namen beschriftet.
- Mausrad-Zoom um den Mauszeiger (Umschalt: nur X, Strg: nur Y), Verschieben durch Ziehen.
- Hinweis unter leeren Plots, wenn eine Größe in der Datenbank gar keine Werte hat (z. B. σ in der
  verteilten Datenbank).
- **Werte bearbeiten** im Reiter „Nuklide“ (Doppelklick/„Bearbeiten …“) und im Datenfeld;
  `UserDB.add_value(..., replace=True)` ersetzt eigene Werte einer Größe.
- T½-Filter im Reiter „Nuklide“ frei wählbar (Vorschläge oder Eingabe wie `10 min`) statt fest ≥ 1 s.
- **Thermische Einfangquerschnitte aus ENDF/B-VIII.1** für 553 Nuklide (Datenstand 2026.11.4),
  frei weitergebbar: neuer Importer `nucdb.importers.endf` (`nucdb import endf`, Teil von
  `nucdb build`), wertet die Resonanzparameter selbst aus (MLBW, Reich-Moore, R-Matrix Limited).
  Der Plot „Einfangquerschnitt σ gegen A“ ist damit auch in der verteilten Datenbank gefüllt.
  Quellennennung ergänzt um ENDF/B-VIII.1.

## 1.3.0 – 2026-11-29

Spezifikation 1.2 (unverändert), Datenstand 2026.11.3 (unverändert).

- **Plots** (`nucdb.plotting`): B/A gegen A, Massenexzess, Nuklidkarte N–Z nach Zerfallsart oder
  Halbwertszeit, Halbwertszeit, Häufigkeit, Querschnitt; freie Wahl von X, Y und Farbe aus allen
  Zahlengrößen; Export als PNG/PDF/SVG oder CSV/gnuplot mit Quellenvermerk.
- Editor-Tab „Plots“, Kommandozeile `nucdb plot`, Extra `plot` (matplotlib).
- Handbuch (`docs/HANDBUCH.md`, HTML-Startseite), `CHANGELOG.md`.
- Release-Werkzeug `tools/make_release.py` und GitHub-Workflows (Tests, Release mit Wheel und
  Datenbank-ZIP `nucdb-data-<data_version>.zip` für NucOffice).

## 1.2.0 – 2026-11-28

Spezifikation 1.2.

- Eigene Zerfallswege für zentrale Nuklide im Overlay (`db.user.set_decays`/`remove_decays`),
  im Editor und in der Kuration.
- Ketten an praktisch stabilen Nukliden beenden (`chain(stable_above_s=…)`,
  `PRACTICALLY_STABLE_S` = 10¹⁵ a).
- Eigene Nuklidkarte im Editor (`nucdb-chart`, Extra `chart`).

## 1.1.0 – 2026-11-24

Spezifikation 1.1. Erste Veröffentlichung: Datenbank mit 4454 Nukliden (AME2020, NUBASE2020,
DDEP, ENSDF über IAEA LiveChart), Lese-API, Ergänzungsdatenbank mit Schreib-API und Sperre,
Importer, Editor mit Kurationsordner.
