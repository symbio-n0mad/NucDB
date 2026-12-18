#!/usr/bin/env bash
# =============================================================================
# NucDB – Editor der Nukliddatenbank starten
# =============================================================================
#
# Aufruf:
#   ./start.sh                    -> Editor-Oberfläche (PySide6)
#   ./start.sh ORDNER             -> Editor mit einer bestimmten Datenbank
#                                    (z. B. db-local mit den PGAA-Daten)
#   ./start.sh karte [karte.pdf]  -> Nuklidkarten-Betrachter (nucdb-chart)
#   ./start.sh show Co-60         -> Kommandozeile (jeder nucdb-Befehl; ohne --db
#                                    mit db-local, wenn vorhanden)
#   Der Editor merkt sich die Datenbank (Datei → Datenbank wählen), derzeit db-local.
#   ./start.sh find 609.3 --tol 1.5
#   ./start.sh --help             -> alle Befehle (info, show, find, chain,
#                                    convert, validate, build, manifest, …)
#
# WIE es gestartet wird:
#   pyproject.toml definiert drei Programme:
#     nucdb          [project.scripts]      Kommandozeile (nur Standardbibliothek)
#     nucdb-editor   [project.gui-scripts]  Editor (braucht Extra "gui")
#     nucdb-chart    [project.gui-scripts]  Nuklidkarte (braucht Extra "chart")
#   "nucdb editor" startet denselben Editor wie "nucdb-editor".
#
# BESONDERHEIT: NucDB ist in erster Linie eine BIBLIOTHEK. plotSPE,
#   radonlab und der Aktivitäts-Planer lesen die Datenbank über die Lese-API
#   (from nucdb import NucDB). Der Aktivitäts-Planer hat dieses Projekt
#   "editable" in seiner eigenen venv – Änderungen hier wirken dort sofort.
#   Der Editor ist das Werkzeug zur Pflege; zentrale Korrekturen landen in
#   curation/ (mit Quellenpflicht), eigene Einträge in der Ergänzungsdatenbank.
#
# WANN WAS:
#   - Daten ansehen/pflegen:            ./start.sh
#   - schnell nachschlagen, in Skripten: ./start.sh show|find|chain ...
#   - nach Datenänderungen:             ./start.sh manifest src/nucdb/data
#   - vor einer Veröffentlichung:       ./start.sh validate src/nucdb/data --distributable
set -euo pipefail
# Ordner dieses Skripts – auch wenn es über einen Symlink (z. B. ~/bin/...)
# aufgerufen wird. Bewusst KEIN "cd": relative Dateipfade, die du als Argument
# übergibst, gelten weiterhin relativ zu dem Ordner, in dem du gerade stehst.
HIER="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"

# Die Projekt-venv (.venv) enthält Python 3.13 und alle Abhängigkeiten.
# Wir rufen die Programme direkt aus .venv/bin auf – "source .venv/bin/activate"
# ist dafür nicht nötig (activate setzt nur PATH, mehr nicht).
if [[ ! -x "$HIER/.venv/bin/nucdb-editor" ]]; then
    echo "Fehlt: $HIER/.venv/bin/nucdb-editor" >&2
    echo "Umgebung einrichten:" >&2
    echo "  python3 -m venv .venv" >&2
    echo "  .venv/bin/pip install -e '.[gui,chart,dev]'" >&2
    exit 1
fi

BIN="$HIER/.venv/bin"
if [[ $# -eq 0 || -d ${1:-} ]]; then
    exec "$BIN/nucdb-editor" "$@"
fi
if [[ $1 == karte || $1 == chart ]]; then
    shift
    exec "$BIN/nucdb-chart" "$@"
fi
# Kommandozeile: ohne --db die lokale Datenbank (db-local, mit allen lokalen Quellen), wenn es sie gibt
if [[ -f "$HIER/db-local/manifest.json" && " $* " != *" --db "* && " $* " != *" --db="* ]]; then
    exec "$BIN/nucdb" --db "$HIER/db-local" "$@"
fi
exec "$BIN/nucdb" "$@"
