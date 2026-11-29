# Änderungen

Paketversionen (Git-Tags). Die Spezifikation hat eine eigene Version (`docs/NUCDB-SPEC.md`,
Abschnitt 11); Tools prüfen die Spezifikation über `schema_version`, nicht die Paketversion.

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
