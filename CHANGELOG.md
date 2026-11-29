# Änderungen

Paketversionen (Git-Tags). Die Spezifikation hat eine eigene Version (`docs/NUCDB-SPEC.md`,
Abschnitt 11); Tools prüfen die Spezifikation über `schema_version`, nicht die Paketversion.

## Unveröffentlicht

Spezifikation 1.2 (unverändert).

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
