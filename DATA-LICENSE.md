# Lizenz der Daten

Der **Programmcode** von NucDB steht unter der GNU General Public License v3 (siehe `LICENSE`).

Für die **Datenbankdateien** (`src/nucdb/data/*.json` und daraus erzeugte Datenbank-Ordner) gilt keine
einheitliche Lizenz, denn die meisten Werte stammen aus fremden Quellen:

1. **Eigener Anteil von NucDB** – Auswahl, Aufbau, Zuordnung, berechnete Werte und eigene Einträge
   (Quelle `NucDB`): **Creative Commons Namensnennung 4.0 International (CC BY 4.0)**,
   <https://creativecommons.org/licenses/by/4.0/legalcode.de>.
2. **Übernommene Quelldaten:** Es gelten die Bedingungen der jeweiligen Quelle. NucDB kann daran keine
   Rechte einräumen. Sie stehen je Quelle in `sources.json` (Felder `license` und `citation`), und jeder
   Wert nennt seine Quelle.

## Wer die Daten weiterverwendet

- nennt NucDB **und** die Primärquellen (Zitiertexte im Feld `citation`),
- beachtet für **ENSDF über die IAEA LiveChart** die
  [Nutzungsbedingungen der IAEA](https://nucleus.iaea.org/Pages/Others/Terms-Of-Use.aspx): Die IAEA ist als
  Quelle zu nennen, und es darf nicht der Eindruck entstehen, sie empfehle das Produkt. Rechte Dritter
  bleiben vorbehalten. Die Nuclear Data Section der IAEA verlangt außerdem, für die Daten selbst kein Geld
  zu nehmen (<https://www-nds.iaea.org/copyright.html>).

Die IAEA und die übrigen Herausgeber haben NucDB weder geprüft noch empfohlen.

## Nicht enthaltene Quellen

Quellen mit `"redistributable": false` sind in der verteilten Datenbank nicht enthalten. Das sind Quellen,
deren Weitergabe nicht erlaubt oder nicht belegt ist, derzeit **DDEP** (LNHB/CEA), die **PGAA-Listen**, **EGAF**
und die ENSDF-Niveaudaten (`ENSDF-LEVELS`). Sie lassen sich nur in eine lokale Datenbank für den eigenen Gebrauch
einlesen.

**DDEP** (schriftliche Auskunft des LNHB vom 2026-12-24): Die Daten dürfen genutzt werden, aber nicht in Software,
die verkauft wird. Sie dürfen nicht in anderer Software weiterverteilt werden. Wer DDEP-Werte zeigt, nennt je Nuklid
die Veröffentlichung der Auswertung gut sichtbar (Feld `ddep_citation` der Nuklide, nach der Nuklidtabelle des LNHB:
<https://www.lnhb.fr/home/nuclear-data/nuclear-data-table/>) und hält den Stand aktuell (`nucdb ddep-check`).

## Frühere Versionen

Bis einschließlich v1.4.0 enthielt die Datenbank Werte aus DDEP, und diese Datei stellte alle Daten unter
CC BY 4.0. Diese Angabe war zu weit gefasst: Für die Quelldaten galt sie nie.
