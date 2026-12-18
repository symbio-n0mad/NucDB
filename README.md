# NucDB

Nukliddatenbank für die Tools von NucOffice (plotSPE, plotRDE/radonlab, ActivityPartitioner, LSC-Tool).

- **Daten** als lesbarer Ordner mit JSON-Dateien, jede Angabe mit Quelle
  (Format: [`docs/NUCDB-SPEC.md`](docs/NUCDB-SPEC.md), Spezifikation 1.4; Einbindung in die Tools:
  [`docs/NUCDB-INTEGRATION.md`](docs/NUCDB-INTEGRATION.md); Bedienung: [`docs/HANDBUCH.md`](docs/HANDBUCH.md);
  Formeln und Rechenwege: [`docs/PHYSIK.md`](docs/PHYSIK.md); HTML-Fassung mit Suche und API-Referenz im Paket unter
  `src/nucdb/docs/`, im Editor *Hilfe → Dokumentation*; Änderungen: [`CHANGELOG.md`](CHANGELOG.md)).
- **Lese-API** `nucdb` ohne Abhängigkeiten außer der Python-Standardbibliothek (Python ≥ 3.11).
- **Einheiten** zentral in `nucdb.units`: Halbwertszeiten und Zerfallskonstanten in jeder gängigen
  Einheit eingeben und anzeigen; Molmassen und spezifische Aktivität je Nuklid.
- **Ergänzungsdatenbank** für eigene Einträge, gemeinsam für alle Tools.
- Prompt-Gammas getrennt von den Zerfallslinien.

Status: Release 1.5.0, auf `main` Paket 1.6.0 in Arbeit (Spezifikation 1.5); Etappen 1–6 erledigt, von Etappe 7 die NucDB-Seite (Doku, Release), von Etappe 9 Menüs, Quellenwahl, Nachschlagen und Zerfallsreihen, von Etappe 10 Niveaus und Niveauschema (lokal); die Umstellung der Tools folgt, siehe [`docs/KONZEPT.md`](docs/KONZEPT.md)). Die mitgelieferte
Datenbank enthält alle 4454 Nuklide aus NUBASE2020 mit Massen (AME2020), Halbwertszeiten,
Zerfallsarten sowie Gamma-, Röntgen-, Alpha-, Beta- und Elektronenstrahlung (ENSDF über die IAEA
LiveChart-API), thermische Einfangquerschnitte (ENDF/B-VIII.1) und die
Standardatomgewichte der Elemente (CIAAW).

## Beispiel

```python
from nucdb import PRACTICALLY_STABLE_S, NucDB, units

db = NucDB()                                   # findet die Datenbank selbst
co = db.nuclide("60Co")
co.half_life("a"), co.decay_constant("1/h")
db.find_gammas(1332.5, tol_kev=1.0)            # Peak-Identifikation (ohne Prompt-Gammas)
db.chain("Rn-222", min_branching=1e-6, include_unknown=False)   # Zerfallskette ohne seltenste Zweige
db.chain("Np-237", stable_above_s=PRACTICALLY_STABLE_S)   # endet an Bi-209

units.parse_quantity("5,27 a", kind="half_life").value   # -> Sekunden
db.user.add_nuclide(name, half_life="…", decays=[…])   # eigenes Nuklid (nur wenn nicht in NucDB)
db.user.set_decays("Mo-99", [("Tc-99m", 0.8775), ("Tc-99", 0.1225)])   # eigene Zweige ersetzen die zentralen
```

## Kommandozeile

```
nucdb info
nucdb sources                # Quellen anzeigen, ein- und ausschalten (gilt für alle Tools)
nucdb show Co-60
nucdb find 609.3 --tol 1.5
nucdb convert "3.8235 d" 1/h
nucdb validate
nucdb plot ba -o ba.png      # Plot als Bild (Extra plot) …
nucdb plot chart_decay -o karte.dat   # … oder als Daten (CSV/gnuplot, ohne matplotlib)
nucdb plot --list            # Vorlagen und plotbare Größen
nucdb editor                 # Oberfläche, braucht das Extra gui
```

## Plots

Vorlagen: Bindungsenergie pro Nukleon B/A gegen A, Massenexzess gegen A, Nuklidkarte N–Z nach
Hauptzerfallsart bzw. nach Halbwertszeit (mit magischen Zahlen), Halbwertszeit gegen A, natürliche
Häufigkeit und Einfangquerschnitt gegen A. Daneben jede Zahlengröße der Datenbank frei auf X, Y oder
als Farbe (auch Werte aus der Ergänzungsdatenbank). Export als PNG/PDF/SVG oder als Daten (CSV bzw.
`.dat` für gnuplot, mit Quellenvermerk). Im Editor: Tab „Plots“; das gewählte Nuklid wird markiert,
ein Doppelklick auf einen Punkt öffnet es. Für Skripte: `nucdb.plotting` (`collect`, `write_table`,
`draw`).

## Editor und Pflege

![NucDB-Editor: Nuklidliste, Kopfzeile mit Molmasse und spezifischer Aktivität, Werte mit Quellen](docs/bilder/nucdb-screenshot-ger.png)

Der Editor (`nucdb editor`) zeigt Nuklide, Werte, Zerfallswege und Linien mit ihren Quellen, sucht
Peaks und schreibt wahlweise in die eigene Ergänzungsdatenbank oder – mit Quellenpflicht – in die
zentrale Datenbank. Zentrale Änderungen landen im Ordner `curation/` und werden bei
`nucdb build` nach den Importern erneut angewandt; Einträge der Ergänzungsdatenbank lassen sich mit
einer echten Quelle übernehmen.

**Eigene Nuklidkarte:** NucDB liefert keine Nuklidkarte mit (Urheber- und Datenbankrecht). Eine
eigene (z. B. die Karlsruher Nuklidkarte als PDF) lässt sich im Editor unter „Externe Nuklidkarte“ (Strg+K)
oder mit `nucdb-chart karte.pdf` anzeigen – auch riesige Scans flüssig, weil die Seite einmalig in
Kacheln zerlegt wird (Extra `chart`, Kacheln im Benutzer-Cache). Nach dem Kalibrieren
(je Streifen der Karte zwei Nuklide anklicken) springt die Karte zum gewählten Nuklid, und ein Klick
in die Karte öffnet das Nuklid im Editor.

## Entwicklung

```
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
```

## Lizenz

Code: GPL-3.0-or-later (`LICENSE`). Daten: eigener Anteil CC BY 4.0; für die übernommenen
Quelldaten gelten die Bedingungen der jeweiligen Quelle (`DATA-LICENSE.md`).
