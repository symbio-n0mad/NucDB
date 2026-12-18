# nc-database-editor

Python-Tool zur Pflege einer Nukliddatenbank (JSON-Ordner, siehe Spezifikation), später Teil von NucOffice; Konsumenten:
plotSPE, plotRDE/radonlab, ActivityPartitioner.

- Konzept, Quellanalyse, offene Fragen: `docs/KONZEPT.md`
- Schnittstellen-Spezifikation für Konsumenten: `docs/NUCDB-SPEC.md` (Änderungen dort immer mit
  Versionshistorie und Semver-Regel aus Abschnitt 4 pflegen)
- `db-source/` enthält Rohdaten (Excel .xls, Nuklidkarte als Rasterbild) – nur lesen, nie ändern.
  `.xls` braucht `xlrd`.
- Prompt-Gammas immer getrennt von Zerfallslinien halten.
- Code: `src/nucdb/` (Lese-API nur mit der Standardbibliothek; GUI später mit PySide6 als Extra `gui`).
  Grunddatenbank: `src/nucdb/data/` (wird mit `nucdb build-base` erzeugt, nach Datenänderungen
  `nucdb manifest` ausführen).
- Entwickeln: `.venv/bin/pip install -e '.[dev]'`, Tests: `.venv/bin/pytest -q`.
- `SCHEMA_VERSION` in `src/nucdb/schema.py` = Version der Spezifikation; beide zusammen ändern.
- Datenbank neu bauen: `nucdb build src/nucdb/data --src db-source` (verteilt) bzw.
  `nucdb build db-local --src db-source --local` (zusätzlich DDEP und PGAA, nie ins Repo).
  Quellen ohne belegte Erlaubnis zur Weitergabe nur lokal (`redistributable: false`, `LOCAL_ONLY` in
  `maintenance.py`); auch keine Auszüge als Testdaten. Begründung: `docs/KONZEPT.md` Abschnitt 16.
  Vor jeder Veröffentlichung: `nucdb validate src/nucdb/data --distributable`.
- Spezifikation ist 1.5 (`docs/NUCDB-SPEC.md`, Zusagen in Abschnitt 10): innerhalb 1.x nichts
  umbenennen/entfernen, nur ergänzen (MINOR). Bei jeder Änderung auch `docs/NUCDB-INTEGRATION.md`
  prüfen und `tools/build_docs.py` laufen lassen (HTML mit Formeln, Suche, API-Referenz nach `src/nucdb/docs/`,
  wird mitgeliefert; `tests/test_docs.py` merkt veraltete HTML). Rechenwege und Formeln: `docs/PHYSIK.md` (bei Änderungen
  an Berechnungen mitpflegen; Formeln als `$…# nc-database-editor

Python-Tool zur Pflege einer Nukliddatenbank (JSON-Ordner, siehe Spezifikation), später Teil von NucOffice; Konsumenten:
plotSPE, plotRDE/radonlab, ActivityPartitioner.

- Konzept, Quellanalyse, offene Fragen: `docs/KONZEPT.md`
- Schnittstellen-Spezifikation für Konsumenten: `docs/NUCDB-SPEC.md` (Änderungen dort immer mit
  Versionshistorie und Semver-Regel aus Abschnitt 4 pflegen)
- `db-source/` enthält Rohdaten (Excel .xls, Nuklidkarte als Rasterbild) – nur lesen, nie ändern.
  `.xls` braucht `xlrd`.
- Prompt-Gammas immer getrennt von Zerfallslinien halten.
- Code: `src/nucdb/` (Lese-API nur mit der Standardbibliothek; GUI später mit PySide6 als Extra `gui`).
  Grunddatenbank: `src/nucdb/data/` (wird mit `nucdb build-base` erzeugt, nach Datenänderungen
  `nucdb manifest` ausführen).
- Entwickeln: `.venv/bin/pip install -e '.[dev]'`, Tests: `.venv/bin/pytest -q`.
- `SCHEMA_VERSION` in `src/nucdb/schema.py` = Version der Spezifikation; beide zusammen ändern.
- Datenbank neu bauen: `nucdb build src/nucdb/data --src db-source` (verteilt) bzw.
  `nucdb build db-local --src db-source --local` (zusätzlich DDEP und PGAA, nie ins Repo).
  Quellen ohne belegte Erlaubnis zur Weitergabe nur lokal (`redistributable: false`, `LOCAL_ONLY` in
  `maintenance.py`); auch keine Auszüge als Testdaten. Begründung: `docs/KONZEPT.md` Abschnitt 16.
  Vor jeder Veröffentlichung: `nucdb validate src/nucdb/data --distributable`.
- Spezifikation ist 1.4 (`docs/NUCDB-SPEC.md`, Zusagen in Abschnitt 10): innerhalb 1.x nichts
  umbenennen/entfernen, nur ergänzen (MINOR). Bei jeder Änderung auch `docs/NUCDB-INTEGRATION.md`
  , matplotlib-mathtext).
- Editor: `nucdb editor` (PySide6, `src/nucdb/gui/`). Zentrale Korrekturen nur über `curation/`
  (`nucdb.curation`, Quellenpflicht); `nucdb build` wendet `curation/` automatisch an.
- Neue Funktionen im Editor: Aktion und Menüeintrag in `gui/actions.py`, Hilfe-Texte in `gui/help.py` (Kurzanleitung
  deutsch und `QUICK_GUIDE_EN`); Farben nur aus `gui/theme.py` (`theme.color(…)`, hell und dunkel), Oberflächentexte deutsch schreiben, danach `python tools/i18n.py` und die neuen Einträge in
  `gui/i18n_en.json` übersetzen (`tests/test_i18n.py` prüft); keine
  Knöpfe in der Werkzeugleiste außer Nuklidkarte und Nachschlagen (Ziele: `lookup.py`, `gui/lookup_menu.py`). Plan: `docs/KONZEPT.md` Abschnitt 15.
- Quellenwahl: `src/nucdb/selection.py` (Spezifikation 8a), Tab `gui/sources_tab.py`. Pflege, Prüfung und Import öffnen die
  Datenbank immer mit `NucDB(…, sources="all")`.
- Plots: `src/nucdb/plotting/` (`data.py` nur Standardbibliothek, `render.py` matplotlib), Editor-Tab
  `gui/plot_tab.py`, CLI `nucdb plot`. Neue Größen in `quantities.json` erscheinen dort automatisch.
- Eigene Nuklidkarte: `src/nucdb/gui/chartviewer.py` (aus `nebenprojekte/show-pdf.py`), Extra `chart`.
  Kacheln nur im Benutzer-Cache (`~/.cache/nucdb/charts/`), nie neben die PDF (db-source bleibt
  unberührt). Test-PDF: `db-source/Nuklidkarte.pdf` (Karlsruher Karte, nicht verteilen).
- Release: Version in `pyproject.toml` und `src/nucdb/__init__.py` (Paketversion ≠ Spezifikation),
  `CHANGELOG.md`, dann `tools/make_release.py`; Tag `vX.Y.Z` pushen → `.github/workflows/release.yml`
  legt das GitHub-Release an. Bedienungsanleitung: `docs/HANDBUCH.md`.
- Status und Etappenplan: `docs/KONZEPT.md` Abschnitte 8 und 9.
- Gemeinsame Vorgaben der Tool-Familie (CLI, Oberfläche Englisch/Deutsch, Hell/Dunkel, Hilfe-Menü,
  HTML-Doku mit Formeln, Programmpaket ohne Python): `~/Code/NucOffice/docs/TOOL-SPEC.md` 0.2;
  offene Punkte in `docs/KONZEPT.md` Abschnitt 12.
