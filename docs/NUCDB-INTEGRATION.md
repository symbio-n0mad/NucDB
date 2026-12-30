# NucDB einbinden – Anleitung für die Tools

**Zu NucDB-Spezifikation 1.8** (Paket ab 1.2.0, Molmassen ab 1.4.0, Quellenwahl und Niveaus ab 1.6.0, gekürzte Zerfallsanteile ab 1.7.0, Quellen selbst laden ab 1.8.0, Kennzeichen für Datenprobleme ab 1.9.0) · Stand 2026-12-30

Diese Datei sagt jedem Tool, **was es ändern muss**, um seine Nukliddaten aus NucDB zu beziehen.
Das Format selbst beschreibt `NUCDB-SPEC.md`; beide Dateien gehören zusammen.

> Für Claude Code in einem Tool-Projekt: Lies zuerst `NUCDB-SPEC.md` (mindestens Abschnitte 1–5, 9
> und 10), dann hier „Für alle Tools“ und den Abschnitt deines Tools. Die Umstellung ist eine
> Änderung am Programm und läuft nach den Regeln des jeweiligen Projekts (in plotSPE: als Auftrag
> durch die Werkstatt).

---

## 0. Umstieg auf die Datenbank ohne DDEP (ab Datenstand 2026.12.2)

NucDB verteilt keine DDEP-Werte mehr. Das LNHB erlaubt die Nutzung, aber nicht die Weitergabe in anderer Software
und nicht den Einsatz in verkaufter Software (Auskunft vom 2026-12-24, `DATA-LICENSE.md`). Format und
Lese-API bleiben gleich. Zu tun ist:

- **Versionsangabe anheben:** Die Tags bis `v1.4.0` enthalten noch DDEP-Werte. Ab jetzt mindestens `@v1.5.0`
  einbinden, besser `@v1.9.0` (Quellenwahl, gekürzte Zerfallsanteile, ohne doppelte Röntgenlinien, richtige Isomer-Zuordnung, Kennzeichen für Sammelzeilen und genäherte Werte), auch in Programmpaketen, die `nucdb/data` mitliefern.
- **Röntgenlinien doppelt (Datenstand 2026.12.2, Tags `v1.5.0` bis `v1.7.0`):** Dort steht jede ENSDF-Röntgenlinie
  zusätzlich als Gammalinie (`radiation == "G"`, gleiche Energie und Intensität wie die `XK`/`XL`-Zeile); die
  20 Nuklide der plotSPE-Bibliothek haben 192 statt 116 Linien. Behoben ab Datenstand 2026.12.3 (`v1.7.1`); bis zum Update
  kann ein Tool eine `G`-Linie verwerfen, zu der es eine `XK`/`XL`-Linie mit gleicher Energie und Intensität gibt.
- **Eigene Zerfallswege ohne Zerfallsart (Tags bis `v1.7.1`):** Hat ein Nuklid im Overlay mehrere Wege und fehlt bei
  einem die Art (`mode` ist `None`), ist dessen `effective_branching` zu klein. Behoben ab `v1.8.0`; eine Umgehung im Tool
  kann danach entfallen.
- **Strahlung beim falschen Isomer (Datenstand bis 2026.12.3, Tags bis `v1.8.0`):** Bei rund 60 Nukliden mit Isomeren
  standen ENSDF-Linien beim falschen Zustand oder fehlten (z. B. Tb-154, La-146, Sb-120m, Ta-178, Nb-89m). Behoben ab
  Datenstand 2026.12.4; Erwartungswerte in Tests für solche Nuklide prüfen.
- **Gammalinien addieren (seit Spezifikation 1.8):** Linien mit `g.fields.get("repeated")` beim Summieren überspringen,
  ENSDF führt sie doppelt (161 Nuklide, z. B. I-132, Lu-172). Ältere Datenstände haben das Kennzeichen nicht.
- **Röntgen- und Elektronenlinien addieren (seit Spezifikation 1.8):** Zeilen mit `fields.get("sum_line")` überspringen. ENSDF nennt
  neben den Einzellinien auch deren Summe (Röntgen `KB`, Auger `K`, Konversion `N+`; Spezifikation 4.7). Ältere Datenstände haben das
  Kennzeichen nicht: dort `KB` weglassen, wenn `KpB1` da ist, Auger-`K` neben `KLL` und `N+` neben `N`.
- **Mittlere β-Energie (LSC, Dosis):** Bei `fields.get("mean_energy_kev_flag") == "~"` ist der Wert nur genähert (höher verbotene
  Übergänge, z. B. Cl-36). Tc-99 ist ab Datenstand 2026.12.6 berichtigt: 98,51 statt 84,6 keV.
  Lokale Datenbanken mit DDEP enthalten ab Datenstand 2026.12.7 auch die Betazweige von DDEP (rund 155 Nuklide), meist mit besserer
  mittlerer Energie. Tools müssen dafür nichts ändern: `db.betas()` liefert sie, `source` ist dann `DDEP`. `mean_energy_kev` kann bei
  einzelnen schwachen Zweigen fehlen.
- **Zerfallswege in lokalen Datenbanken mit DDEP:** `decay_modes()` enthält ab `nucdb` mit Spezifikation 1.8 auch Spontanspaltung und andere
  kleine Zweige, die DDEP nicht nennt. `source` kann sich deshalb innerhalb eines Nuklids unterscheiden, `daughter` kann `None` sein.
- **Aktivierungslinien (seit Spezifikation 1.8, nur lokale Datenbanken):** `product` kann ein Isomer sein (`Co-60m`); Linien
  mit `fields.get("target_decay")` sind Eigenstrahlung des Targets und gehören nicht in eine Aktivierungsrechnung.
- **Quellenvermerk** durch den neuen Text in 1.4 ersetzen.
- **Erwartungswerte in Tests** neu festlegen: Halbwertszeiten kommen aus NUBASE2020, Linien aus ENSDF
  (Beispiele in 2.3 und 4).
- **Texte und Abfragen**, die „DDEP“ fest nennen, auf `source` des Wertes umstellen. Das Feld
  `ddep_reference` gibt es nur noch in lokalen Datenbanken; mit `fields.get(…)` lesen.
- **DDEP-Werte zeigen** (nur mit einer lokalen Datenbank): Ist `n.decay_source == "DDEP"`, die Literaturangabe aus
  `n.fields.get("ddep_citation")` (seit Spezifikation 1.7) gut sichtbar neben den Werten nennen, wie es das LNHB
  verlangt. Nie eine Datenbank mit DDEP in ein Programmpaket legen.
- **Quellen selbst laden (seit Spezifikation 1.7):** Hat der Nutzer DDEP, EGAF oder PGAA selbst geladen
  (`nucdb local load …` oder im Editor), findet `NucDB()` die lokale Datenbank des Nutzers von selbst (Spezifikation
  2.2); ein Tool muss dafür nichts ändern. Wer die Funktion im eigenen Tool anbietet: erst
  `local_sources.SOURCES[key].terms` zeigen, nur nach Zustimmung `local_sources.load(name, accept=True)` aufrufen
  (im Hintergrund, dauert wenige Sekunden), danach die Datenbank neu öffnen. Keine automatischen Verbindungen, keine
  regelmäßige Prüfung auf neue Stände: Aktualität nur anzeigen (`retrieved_at`, `source_date` der Quelle), vergleichen
  nur auf Klick (`local_sources.check("ddep")`). Ist `db.local_info["stale"]` gesetzt (Grunddatenbank nach einem Update
  neuer), auf „neu bauen“ hinweisen (`local_sources.build()`, ohne Netz). Ein Tool, das verkauft wird, bietet DDEP nicht an.
- **Ketten immer mit Schwelle** abfragen: `db.chain(name, min_branching=1e-6, include_unknown=False)`. Ohne
  Schwelle folgt die Kette auch Clusterzerfällen und nur vermuteten Zweigen aus NUBASE. Die U-238-Kette hat
  dann 34 statt 22 Nuklide, darunter Pb-212 und Tl-208 aus der Thorium-Reihe. Betrifft derzeit das LSC-Tool
  (`physics/chain.py`, `analysis/detect.py`) und plotSPE: `_chain_of` in `core/nuclides.py` übergibt zwar
  `include_unknown=False`, aber kein `min_branching` und würde z. B. Po-212 der Ra-226-Kette zuordnen.

---

## 1. Für alle Tools

### 1.1 Abhängigkeit

Das Paket heißt `nucdb` (Python ≥ 3.11, keine weiteren Abhängigkeiten). Es enthält die Lese-API
**und** die komplette Datenbank (≈ 3 MB als Wheel). Ein Tool mit dieser Abhängigkeit funktioniert
ohne weitere Einrichtung.

| Wann | Eintrag in `pyproject.toml` bzw. `requirements.txt` |
|---|---|
| empfohlen | `nucdb @ git+https://github.com/symbio-n0mad/NucDB.git@v1.9.0` |
| alternativ: Wheel aus dem [GitHub-Release](https://github.com/symbio-n0mad/NucDB/releases) | `nucdb-1.9.0-py3-none-any.whl` |
| beim Entwickeln an NucDB selbst | `pip install -e /pfad/zu/nc-database-editor` (nicht in die Abhängigkeitsliste schreiben) |

Immer auf ein **Release-Tag** festlegen (`@v1.9.0`), nicht auf `main`. Ein Update auf `v1.x` ist
nach Spezifikation 10 ohne Codeänderung möglich. Paketversion (Tag) und Spezifikation sind
getrennt nummeriert: 1.3.0 bringt nur Plots und Werkzeuge und implementiert weiterhin
Spezifikation 1.2; 1.4.0 implementiert Spezifikation 1.3 mit Molmassen und
Atomgewichten, 1.5.0 enthält keine DDEP-Werte mehr (Abschnitt 0), 1.6.0 implementiert
Spezifikation 1.4 mit der Quellenwahl (Abschnitt 1.6a) und 1.5 mit den Niveaus (Abschnitt 1.6b), 1.7.0 die
Spezifikation 1.6 mit gekürzten Zerfallsanteilen (Abschnitt 1.6c); 1.7.1 behebt doppelte Röntgenlinien in den
Daten (Abschnitt 0), 1.8.0 implementiert Spezifikation 1.7 (Quellen selbst laden, Abschnitt 0) und berichtigt die
Anteile eigener Zerfallswege ohne Zerfallsart; 1.9.0 implementiert Spezifikation 1.8 und berichtigt viele Einzelwerte
(Abschnitt 0). Was sich ändert, steht in `CHANGELOG.md`.

### 1.2 PyInstaller-Builds

Die Datenbank liegt als Paketdaten in `nucdb/data/*.json`. PyInstaller nimmt sie nur mit, wenn
man es ausdrücklich sagt:

- Kommandozeile: `--collect-data nucdb`
- `.spec`-Datei: `from PyInstaller.utils.hooks import collect_data_files` und
  `datas += collect_data_files("nucdb")`

Prüfen im gebauten Programm: `NucDB().location` muss auf `…/nucdb/data` zeigen, und
`len(NucDB().nuclides())` muss 4454 ergeben.

### 1.3 Datenbank öffnen

```python
from nucdb import NucDB
db = NucDB()                      # Fundort automatisch (Spezifikation 2)
db = NucDB(pfad_aus_einstellungen) # wenn der Nutzer eine andere Datenbank gewählt hat
```

- **Einmal** pro Programmlauf öffnen und das Objekt weiterreichen; die Dateien werden beim ersten
  Zugriff gelesen und zwischengespeichert. Der erste Zugriff auf alle Gammalinien dauert ~1,5 s.
- Eine **Einstellung „Nukliddatenbank“** (Pfad, leer = automatisch) anbieten. Damit kann der Nutzer
  z. B. eine lokale Datenbank mit Prompt-Gammas (`db-local/`) wählen.
- In „Über …“ bzw. der Hilfe anzeigen, **welche** Datenbank geladen ist: `db.location`,
  `db.data_version`.
- Fehler abfangen: `IncompatibleSchemaError` (Datenbank zu neu/alt – verständliche Meldung),
  `UnknownNuclideError` (`KeyError`), `NuclideNameError`.

### 1.4 Quellen nennen (Pflicht)

Alle Quellen verlangen eine Nennung, und jede hat eigene Bedingungen (`DATA-LICENSE.md`); unter CC BY 4.0
steht nur der eigene Anteil von NucDB. Nicht den Eindruck erwecken, die IAEA empfehle das Tool. Jedes Tool, das Werte anzeigt
oder exportiert, nennt in „Über …“ oder der Hilfe:

> Nukliddaten: NucDB, nach ENSDF (IAEA LiveChart of Nuclides), NUBASE2020, AME2020 und
> ENDF/B-VIII.1 (NNDC).

Wer Atomgewichte oder Molmassen von Elementen anzeigt, nennt zusätzlich „Atomgewichte: CIAAW (IUPAC)“.

Die genauen Zitate liefert `db.source(key).citation`, die Quelle eines Wertes
`nuclid.preferred("half_life_s").source` bzw. `linie.source`. Wo es passt (Tooltip, Export-Kopf),
die Quelle des einzelnen Wertes mit ausgeben.

### 1.5 Halbwertszeiten und Einheiten

- Intern immer **Sekunden** verwenden: `n.half_life_s`, `n.decay_constant("1/s")`.
- Eingabe von Halbwertszeiten (oder Zerfallskonstanten) durch Nutzer:
  `units.parse_quantity(text, "half_life").value` – versteht `"65,94 h"`, `"5.27 a"`,
  `"2.1e-6 1/s"`, Unsicherheiten in Klammern.
- Anzeige: `n.format_half_life("auto")` oder `units.format_time(s, einheit, unsicherheit,
  decimal_comma=True)`.
- Jahr = 365,2422 d, festgelegt in NucDB. Eigene Jahreskonstanten entfernen.
- Zeitspannen zwischen zwei Daten (Referenzdatum → Messung) als Differenz von `datetime` in
  Sekunden rechnen, nie über „Anzahl Jahre“.
- **Massen und Molmassen** (ab Spezifikation 1.3): `n.molar_mass()` (g/mol, aus der Atommasse),
  `n.specific_activity("Bq/g")`, `n.molar_activity("Bq/mol")` für das reine Nuklid,
  `db.element("U").molar_mass()` für natürliche Zusammensetzung (CIAAW). Massenangaben wie
  `"2,5 mg"` liest `units.parse_quantity(text, "mass")` (Ergebnis in u, also
  `value / units.convert(1, "g", "u")` für Gramm). Avogadro-Konstante aus `nucdb.physics.AVOGADRO`
  statt einer eigenen Konstante.

### 1.6 Ergänzungsdatenbank (Overlay) richtig nutzen

- Schreiben nur über `db.user` (Spezifikation 8 und 9): eigene Nuklide, Werte, Linien
  (`add_gamma`, `add_emission`) und ab 1.2 eigene Zerfallswege auch für zentrale Nuklide
  (`set_decays`; sie ersetzen alle zentralen Zweige des Nuklids, `DecayMode.user` ist dann wahr). Das Overlay ist **gemeinsam für alle Tools** – vor dem Schreiben
  beim Nutzer nachfragen bzw. deutlich anzeigen, was gespeichert wird.
- `OverlayLockedError` abfangen (anderes Programm schreibt gerade): Meldung „bitte gleich noch einmal
  versuchen“.
- GUIs rufen `db.reload_if_changed()` z. B. beim Aktivieren des Fensters auf, damit Einträge aus
  anderen Tools erscheinen.
- **Tests schreiben nie ins echte Overlay:** in Tests immer `NucDB(pfad, overlay=tmp_path / "ov")`
  oder `overlay=False` verwenden.

### 1.6a Abgeschaltete Quellen beachten (ab Spezifikation 1.4, Paket 1.6.0)

Der Benutzer kann im Editor oder mit `nucdb sources` einzelne Quellen abschalten, für alle Tools gemeinsam
(Spezifikation 8a). `NucDB()` berücksichtigt das von selbst. Zu tun ist:

- **Fehlende Werte abfangen.** `n.half_life_s`, `n.molar_mass()` und `n.preferred(…)` können `None` sein, auch
  bei bekannten Nukliden, und Linienlisten leer. Dann eine Meldung zeigen, die `db.disabled_sources` nennt.
- **Im Bericht und Export nennen:**
  ```python
  if db.disabled_sources:
      kopf.append("Abgeschaltete NucDB-Quellen: " + ", ".join(db.disabled_sources))
  ```
  Dasselbe gehört in „Über …“ oder die Statusleiste.
- **Änderungen übernehmen:** `db.reload_if_changed()` (1.6) bemerkt auch die Quellenwahl. Liefert es `True`,
  eigene Zwischenspeicher (Bibliotheken, Ketten) neu aufbauen. Wer beim Import Konstanten anlegt (radonlab),
  übernimmt Änderungen erst beim nächsten Start.
- **Keine eigene Quellenwahl** einbauen, sondern auf den Editor verweisen.
- **Tests** dürfen nicht von der Einstellung des Benutzers abhängen: `NucDB(…, sources="all")` verwenden oder
  `XDG_CONFIG_HOME` (Windows: `APPDATA`) auf einen leeren Ordner setzen.

### 1.6b Niveaus der Gammalinien (ab Spezifikation 1.5, nur lokale Datenbanken)

Nichts zu tun, wer es nicht braucht: Vorhandene Dateien und Funktionen bleiben unverändert. Wer Kaskaden oder
Summenpeaks zeigen will (plotSPE), fragt `db.placement_of(linie)` (Spezifikation 4.7a). Das liefert
`None`, wenn die Datenbank keine Niveaus hat; in der verteilten Datenbank ist das immer so. Mehrdeutige
Zuordnungen (`p.ambiguous`) nicht als Niveau anzeigen, sondern höchstens die `candidates` nennen.
Ebenso optional sind die Kernniveaus `db.levels(name)` und `db.level_gammas(name)` (4.7b, 4.7c), z. B. für ein
Niveauschema. Ihre `relative_intensity` ist **nicht** pro Zerfall; für Aktivitäten immer `decay_gamma.json` nehmen.
Prompt-Gammas aus EGAF (lokal) tragen `fields["primary"]`, `start_level_kev`, `end_level_kev` und `per_capture`
(Spezifikation 4.9). `db.prompt_gammas()` liefert je Target nur noch die bevorzugte Quelle (EGAF vor PGAA-XLS);
wer beide vergleichen will, gibt `all_sources=True` an. Lokale Datenbanken haben keine Importgrenzen (auch Linien
unter 0,1 % und Nuklide mit T½ < 1 s, `manifest.json` → `import`); wer Kandidaten zählt, filtert selbst nach Intensität.

### 1.6c Gekürzte Zerfallsanteile (ab Spezifikation 1.6, Paket 1.7.0)

Nichts zu tun, wer schon `effective_branching` verwendet: Die Anteile einer Mutter ergeben jetzt zusammen
höchstens 1 (Spezifikation 4.6). Betroffen sind rund 150 Mütter, meist um weniger als 1 % (Co-60m: IT 0,9975
statt 1). Wer die Kürzung zeigen will, liest `DecayMode.normalized` und `DecayMode.branching_sum`. Eigene
Kürzungen wie `min(1, 1/Σb)` können bleiben, sie bewirken dann nichts mehr.

### 1.7 Was nicht geht

- Die zentrale Datenbank nicht verändern. Eigene Nuklide und Werte gehen über `db.user`
  (Ergänzungsdatenbank, gemeinsam für alle Tools, Spezifikation 8).
- Prompt-Gammas (`prompt_gamma.json`) nie mit Zerfallslinien mischen. In der verteilten Datenbank
  ist die Datei leer, bis die Quelle freigegeben ist.

### 1.8 Lizenz

NucDB (Code) steht unter **GPL-3.0-or-later**, für die Daten
gelten die Bedingungen je Quelle (`DATA-LICENSE.md`). Entschieden
(2026-11-24): **alle Tools stehen unter der GPL**.

- **plotSPE** wechselt von MIT auf GPL-3.0-or-later; der Autor (Sebastian von Döllen) hat
  zugestimmt. Bei der Umstellung `LICENSE` ersetzen, die Lizenzangabe in `README.md` und
  `pyproject.toml` anpassen. Mitgelieferte MIT-Teile (z. B. pyGnuplot) bleiben mit ihrem
  MIT-Hinweis erhalten; MIT ist mit der GPL vereinbar.
- **ActivityPartitioner** und **radonlab** bekommen eine `LICENSE` mit GPL-3.0 und den Eintrag
  `license = "GPL-3.0-or-later"` in `pyproject.toml`.

---

## 2. plotSPE

Ziel: Die eigene Bibliothek `plotspe/core/data/nuclides.json` entfällt, die Linien kommen aus
NucDB. Die GUI und alle Aufrufer von `plotspe.core.nuclides` bleiben unverändert.

### 2.1 Heutiger Stand

- `plotspe/core/nuclides.py` lädt `data/nuclides.json` (Format `plotspe-nuclides-v1`): 20 Nuklide
  (Am-241, Cd-109, Co-57, Ba-133, Cs-137, Mn-54, Y-88, Zn-65, Co-60, Na-22, Eu-152, K-40, Ra-226,
  Pb-214, Bi-214, Ac-228, Pb-212, Bi-212, Tl-208, Tc-99m), DDEP-Gammalinien ≥ 0,5 %, Röntgen
  ausgeschlossen, Intensitäten in %.
- Benutzt von `gui_modern/decay_ui.py`, `calibration_ui.py`, `driver.py`, `app.py` über
  `load_nuclides()`, `match_lines()`, `assign_line()`, `line_data()`, `find_line()`,
  `suggest_calibration()`.
- `core/decay.py` hat `YEAR_DAYS = 365.2422` und `UNIT_SECONDS` für Halbwertszeiten.
- `core/units.py` rechnet **Spektrumsachsen** um (Kanal/Energie/Wellenlänge) – das ist kein
  Nukliddaten-Thema und bleibt unverändert.

### 2.2 Umstellung

1. **`load_nuclides()` aus NucDB füllen**, die Datenklassen `Nuclide`/`GammaLine` bleiben:
   ```python
   from nucdb import NucDB, units

   LIBRARY = ("Am-241", "Cd-109", "Co-57", "Ba-133", "Cs-137", "Mn-54", "Y-88", "Zn-65", "Co-60",
              "Na-22", "Eu-152", "K-40", "Ra-226", "Pb-214", "Bi-214", "Ac-228", "Pb-212",
              "Bi-212", "Tl-208", "Tc-99m")
   CHAIN = {"Ra-226": "Ra-226", "Pb-214": "Ra-226", "Bi-214": "Ra-226", "Ac-228": "Th-232",
            "Pb-212": "Th-232", "Bi-212": "Th-232", "Tl-208": "Th-232"}

   def _from_nucdb(db, name):
       n = db.nuclide(name)
       unit = units.auto_time_unit(n.half_life_s)          # z. B. "a", "d", "h"
       lines = tuple(GammaLine(name, g.energy_kev, g.energy_kev_unc, 100 * g.intensity,
                               None if g.intensity_unc is None else 100 * g.intensity_unc)
                     for g in db.gammas(name, radiation="G", min_intensity=0.005)
                     if g.intensity is not None)
       return Nuclide(name, n.half_life(unit), unit,
                      None if n.half_life_unc_s is None else units.from_base(n.half_life_unc_s, unit, "time"),
                      CHAIN.get(name), n.fields.get("ddep_reference") or n.preferred("half_life_s").source,
                      lines)
   ```
   Auswahlregel wie bisher: nur Gammas (`radiation="G"`), ≥ 0,5 %, Intensität in %. Die Liste
   `LIBRARY` und die Kettenzuordnung `CHAIN` bleiben plotSPE-Entscheidungen.
2. **Bibliothek erweiterbar machen (optional):** Jedes Nuklid aus NucDB kann in die Bibliothek
   aufgenommen werden (z. B. Auswahlliste mit Suche über `db.nuclides(stable=False)`).
3. **„Mögliche Nuklide“ der ROI-Karte (optional, Mehrwert):**
   `db.find_gammas(e, tol, nuclides=LIBRARY)` liefert zusätzlich Single-/Double-Escape-Peaks,
   511/1022 keV und Pb-Röntgenfluoreszenz (`LineMatch.kind`). `assign_line()` für die
   Zerfallskorrektur bleibt bei der eigenen, eindeutigen Logik.
4. **`core/decay.py`:** `YEAR_DAYS`/`UNIT_SECONDS` durch `nucdb.units` ersetzen
   (`units.to_base(wert, einheit, "time")`), damit die Jahresdefinition nur an einer Stelle steht.
5. **Prompt-Gamma-Modus (neu, später):** nur wenn der Nutzer ausdrücklich ein (n,γ)-Spektrum
   auswertet `db.prompt_gammas(...)`/`db.find_prompt_gammas(...)` verwenden. Ist die Liste leer
   (verteilte Datenbank), Hinweis: „Prompt-Gamma-Daten nur mit lokaler Datenbank verfügbar“.
6. `data/nuclides.json` löschen; PyInstaller-`.spec` um `collect_data_files("nucdb")` ergänzen
   (`packaging/plotspe.spec`).
7. **Gefundenen Peak einem Nuklid zuordnen (ab nucdb 1.1):** aus der ROI-Karte heraus, nach
   Bestätigung durch den Nutzer,
   `db.user.add_gamma(nuklid, energie_kev, energy_unc=…, intensity=… oder None, note="plotSPE, <Spektrum>")`.
   Die Linie erscheint danach in allen Tools als „eigener Eintrag“ (`line.user`) und kann mit
   `db.user.remove_gamma(nuklid, energie_kev)` wieder entfernt werden. Eigene Linien mit unbekannter
   Intensität (`None`) sind erlaubt; für die Zerfallskorrektur braucht eine Linie aber eine Intensität.

### 2.3 Was sich an Zahlen ändert

Alle 117 Linien (≥ 0,5 %) aus NucDB 1.4.0 sind weiterhin vorhanden, jetzt aus ENSDF. 93 Intensitäten stimmen auf
2 % überein. Die größten Abweichungen:

| Nuklid | NucDB 1.4.0 (DDEP) | ab Datenstand 2026.12.2 (NUBASE2020, ENSDF) |
|---|---|---|
| K-40 | T½ 1,2522·10⁹ a; 1460,8 keV 10,34 % | 1,248·10⁹ a; 10,66 % |
| Pb-212 | T½ 10,630 h; 115,2/238,6/300,1 keV 0,586/43,26/3,238 % | 10,627 h; 0,596/43,6/3,30 % |
| Cd-109 | T½ 461,885 d; 88,03 keV 3,66 % | 461,3 d; 3,644 % |
| Ac-228 | 911,2/969,0 keV 26,2/15,9 % | 25,8/15,8 %; schwache Linien bis 12 % kleiner |
| Y-88 | 2734 keV 0,608 % | 0,715 % |

Golden-Tests, die diese Werte enthalten, müssen nach der Umstellung bewusst neu eingefroren werden.

---

## 3. ActivityPartitioner

Ziel: Halbwertszeiten und Zerfallswege kommen aus NucDB; eigene Nuklide der Nutzer gehen in die
gemeinsame Ergänzungsdatenbank. Die Rechenlogik (`core.py`, `chains.py`) bleibt.

### 3.1 Heutiger Stand

- `activity_partitioning/nuclides.py`: Klasse `NuclideDB` lädt `data/nuclides.json`
  (`{"nuklide": [{"name", "halbwertszeit", "einheit", "notiz", "zerfaelle": [{"tochter", "anteil"}],
  "stabil"}]}`); Speicherort per `ACTPART_DB`, `--db` oder `user_db_path()` (gebaute Fassung).
- `Nuclide(name, half_life, unit, note, decays)` verlangt Anteile in (0, 1], Summe ≤ 1, und
  ausdrücklich stabile Endprodukte; fehlende Töchter sind ein Fehler.
- `chains.py` rechnet mit einer Zuordnung Name → `Nuclide`.

### 3.2 Umstellung

1. **`NuclideDB` auf NucDB umstellen** (gleiche Schnittstelle nach außen):
   ```python
   from nucdb import NucDB, units

   def nuclide_from_nucdb(db, name):
       n = db.nuclide(name)
       if n.stable:
           return Nuclide.stable_nuclide(n.name)
       unit = units.auto_time_unit(n.half_life_s)
       decays = tuple((m.daughter, m.effective_branching)
                      for m in db.decay_modes(n.name)
                      if not m.informational and m.daughter and m.effective_branching)
       note = ", ".join(sorted({m.mode for m in db.decay_modes(n.name) if m.mode}))
       return Nuclide(n.name, n.half_life(unit), unit, note, decays)
   ```
   **Immer `effective_branching` verwenden**, nie `branching` (Spezifikation 4.6): bei Teilzweigen
   wie β⁻n ist der Hauptzweig sonst doppelt gezählt, und die Zweige zu Isomeren (Mo-99 → Tc-99m
   0,878 / Tc-99 0,122; Spezifikation 4.6a) haben **nur** einen effektiven Anteil (`branching` ist
   dort `null`). Ergebnis für Mo-99: `(("Tc-99", 0.1222), ("Tc-99m", 0.8778))` – vergleichbar mit
   dem bisherigen Eintrag (0.1227 / 0.8773).
2. **Ketten:** `db.chain(start, min_branching=1e-6, include_unknown=False)` liefert alle Nuklide
   einer Kette in Reihenfolge Mutter vor Tochter (`chain.nuclides`) und die Zweige. Daraus die
   Zuordnung für `chains.py` bauen. `chain.unknown` (Tochter fehlt) und `chain.open_ends`
   (Zerfall unbekannt) als Warnung anzeigen – das entspricht der bisherigen Regel „fehlende
   Tochter ist ein Fehler“. Ab 1.2 mit `stable_above_s=nucdb.PRACTICALLY_STABLE_S` (10¹⁵ a):
   Dann endet z. B. die Np-237-Kette an Bi-209 (T½ 2·10¹⁹ a) statt bei Tl-205. Die so beendeten
   Nuklide stehen in `chain.practically_stable` und lassen sich in `chains.py` wie stabile
   Endprodukte behandeln; `nuclide.practically_stable()` prüft dieselbe Grenze. Alle Tools
   sollten diese Konstante verwenden, damit Ketten überall gleich enden.
3. **Eigene Nuklide:** Die GUI speichert neue/geänderte Nuklide mit
   `db.user.add_nuclide(name, half_life="65,94 h", decays=[("Tc-99m", 0.8773), ("Tc-99", 0.1227)])`
   bzw. `db.user.remove_nuclide(name)`; `nuclide.user` zeigt „eigener Eintrag“ an. Die Töchter
   müssen existieren (stabile Endprodukte gibt es in NucDB bereits alle).
   **Eigene Zerfallswege eines Nuklids, das in NucDB steht** (ab 1.2), z. B. die Mo-99-Verzweigung
   aus einem Zertifikat: `db.user.set_decays("Mo-99", [("Tc-99m", 0.8775), ("Tc-99", 0.1225)])`.
   Sie ersetzen alle zentralen Zweige dieses Nuklids, die Isomer-Aufteilung entfällt dafür (Isomere
   selbst angeben). Zurück zu den NucDB-Zweigen mit `db.user.remove_decays("Mo-99")`;
   `db.user.has_own_decays(name)` bzw. `m.user` zeigt „eigene Zerfallswege“ an.
4. **Migration:** Beim ersten Start einmalig die bisherige Nutzerdatei (`user_db_path()` bzw.
   `ACTPART_DB`) lesen und jedes Nuklid, das **nicht** in NucDB steht, mit `db.user.add_nuclide`
   übernehmen. Danach `ACTPART_DB`, `--db`, `user_db_path()` und `data/nuclides.json` entfernen.
5. **Einheiten:** Zeiteinheiten und das Lesen von Halbwertszeiten über `nucdb.units`
   (`TIME_UNITS`/`_lookup` für Zeiten ersetzen). Die Dezimaltrennzeichen-Logik der GUI (`i18n`)
   kann bleiben; `units.parse_quantity` versteht Komma und Punkt.
6. `build.py`: PyInstaller-Aufruf um `"--collect-data", "nucdb"` ergänzen.
7. **Mengen als Masse eingeben** (ab Spezifikation 1.3, ROADMAP „1 g U-238“): Stoffmenge
   n = m / M mit `M = db.nuclide(name).molar_mass()` (g/mol). Alle Nuklide der zentralen Datenbank
   haben eine Molmasse, auch Isomere (Tc-99m 98,906 g/mol). Eigene Nuklide aus dem Overlay haben
   meist keine Massendaten: dann `molar_mass()` → `None`; entweder nachfragen oder ausdrücklich
   `molar_mass(mass_number_fallback=True)` (Massenzahl A, Fehler meist < 0,1 %) und das anzeigen.
   Die bisherige Berechnung der spezifischen Aktivität trägerfreien Materials (λ·N_A in Bq/mol)
   entspricht `n.molar_activity()`; in Bq/g: `n.specific_activity()`. Bei geträgertem Material mit
   natürlichem Element (z. B. Träger KI) liefert `db.element("I").molar_mass()` die Molmasse des
   Trägers.

### 3.3 Hinweise

- In NucDB stehen 4454 Nuklide; die Auswahl in der GUI braucht eine Suche/Filter
  (z. B. `db.nuclides(stable=False)` mit T½ ≥ 1 s).
- Zahlenwerte können von der bisherigen Datei abweichen (neuere Evaluationen). Tests mit festen
  Zahlen auf NucDB-Werte umstellen oder mit Toleranz prüfen.
- Halbwertszeiten zur Anzeige mit `nuclide.format_half_life()` ausgeben oder die
  Originalschreibweise der Quelle aus `nuclide.preferred("half_life_s").text` nehmen
  (z. B. „4.468E9(0.005E9) a“), nicht den in Jahre umgerechneten Wert mit allen Stellen. Ein Feld
  `half_life_text` gibt es nur in `activation_gamma.json` (NAA).

---

## 4. plotRDE / radonlab (`radonEYE`)

Ziel: Keine fest eingetragenen Halbwertszeiten mehr.

- `src/radonlab/physics/constants.py` enthält `RN222_HALF_LIFE_H = 3.8235 * 24` (Quelle: Pourkiaei
  et al. 2026) und `PB212_HALF_LIFE_H = 10.64`. Ersetzen durch:
  ```python
  from nucdb import NucDB
  _db = NucDB()
  RN222_HALF_LIFE_H = _db.nuclide("Rn-222").half_life("h")   # NUBASE2020: 3,82150(20) d
  RN222_LAMBDA = _db.nuclide("Rn-222").decay_constant("1/h")
  PB212_HALF_LIFE_H = _db.nuclide("Pb-212").half_life("h")   # NUBASE2020: 10,627(6) h
  PB212_LAMBDA = _db.nuclide("Pb-212").decay_constant("1/h")
  ```
- Die Werte ändern sich leicht (Rn-222: 3,8235 → 3,8215 d; Pb-212: 10,64 → 10,627 h; mit NucDB bis
  1.4.0 waren es 3,8232 d und 10,630 h). Tests und
  Texte, die die Zahlen nennen (`decay.py`, `buildup.py`), anpassen.
- Für spätere Auswertungen stehen Alpha-Energien der Folgeprodukte bereit: `db.alphas("Po-218")`,
  `db.chain("Rn-222", min_branching=1e-6, include_unknown=False)`, ebenso für `Rn-220`.

---

## 5. Geplantes LSC-Tool

- Beta-Spektren: `db.betas(name)` – je Zweig `energy_kev` = **Endpunktenergie E_max**,
  `mean_energy_kev`, `intensity` (pro Zerfall), `transition` (`A` erlaubt, `1U`, `2U`, `3U` …
  unique-verboten, `1NU` nicht-unique) für die Spektrenform; bei β⁺ zusätzlich `ec_intensity`.
- Konversions- und Auger-Elektronen: `db.electrons(name)` (`type` `CE`/`AU`, `shell`).
- Alphas: `db.alphas(name)`; Ketten und Gleichgewicht: `db.chain(...)` mit Schwelle (0) und
  `effective_branching`.

---

## 6. NucOffice (optional)

Die Tools funktionieren ohne NucOffice, weil jedes die Datenbank über das Paket `nucdb` mitbringt.
NucOffice *kann* zusätzlich zentral aktualisieren:

- Eine neuere **verteilbare** Datenbank (geprüft mit `nucdb validate --distributable`) als Ordner nach
  `<NucOffice-Daten>/data/nucdb/` legen (Linux `~/.local/share/nucoffice/data/nucdb/`, Windows
  `%LOCALAPPDATA%\NucOffice\data\nucdb\`). Alle Tools nutzen sie dann automatisch (Spezifikation 2).
- Quelle der Aktualisierung: das Release-Asset `nucdb-data-<data_version>.zip` des NucDB-Repositorys
  (ab v1.3.0 bei jedem Release, mit `SHA256SUMS`). Es enthält den Ordner `nucdb/` und wird so
  entpackt, dass `<NucOffice-Daten>/data/nucdb/manifest.json` entsteht.
- Lokale Datenbanken mit nicht weitergebbaren Quellen (`db-local/`) **nie** verteilen.
- Registry-Eintrag für NucDB selbst: `entry = "nucdb"` (Kommandozeile); der Editor mit GUI folgt.

---

## 7. Abnahme je Tool

- [ ] `nucdb` als Abhängigkeit mit festem Tag; PyInstaller nimmt `nucdb/data` mit.
- [ ] Keine eigene Nukliddaten-Datei und keine fest eingetragenen Halbwertszeiten mehr.
- [ ] Ketten und Aktivitäten verwenden `effective_branching`.
- [ ] Halbwertszeiten intern in Sekunden; Ein-/Ausgabe über `nucdb.units`.
- [ ] Molmassen, Avogadro-Konstante und Massen-/Aktivitätseinheiten aus NucDB, nicht im Tool (1.5).
- [ ] Einstellung für einen eigenen Datenbankpfad; „Über …“ zeigt `db.location`, `db.data_version`
      und die Quellennennung (1.4).
- [ ] Prompt-Gammas nur im ausdrücklichen Prompt-Modus, leere Liste wird verständlich behandelt.
- [ ] Lizenz auf GPL-3.0-or-later umgestellt (1.8).
