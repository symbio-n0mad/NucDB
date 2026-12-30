# NucDB – Spezifikation der Nukliddatenbank

**Version der Spezifikation: 1.8** · Stand 2026-12-30 · 1.4 und 1.5 umgesetzt ab `nucdb` 1.6.0, 1.6 ab 1.7.0, 1.7 ab 1.8.0, 1.8 ab 1.9.0
Projekt: NucDB (`github.com/symbio-n0mad/NucDB`) · Daten: je Quelle (4.2, `DATA-LICENSE.md`) · Code: GPL-3.0-or-later

Dieses Dokument richtet sich an **Konsumenten** der Datenbank: plotSPE, plotRDE/radonlab,
ActivityPartitioner, das geplante LSC-Tool und NucOffice. Es kann in diesen Projekten direkt als
Umsetzungsvorgabe eingelesen werden. Es beschreibt das Format vollständig, sodass ein Tool die
Dateien auch ohne das Paket `nucdb` lesen kann.

> **Stand 1.0:** Format und Lese-API sind festgelegt (Zusagen in Abschnitt 10). Innerhalb von 1.x
> kommt nur Neues hinzu, nichts wird umbenannt oder entfernt. Was ein Tool konkret ändern muss, um
> NucDB zu nutzen, steht in `NUCDB-INTEGRATION.md`.

---

## 1. Überblick

- Die Datenbank ist ein **Ordner mit JSON-Dateien** (UTF-8). Es gibt kein Binärformat.
  Jede Datei lässt sich mit einem Texteditor lesen und notfalls bearbeiten.
- **Eine Datei pro Datenart.** Ein Tool lädt nur, was es braucht. Prompt-Gammas liegen in einer
  **eigenen Datei** und werden nie zusammen mit Zerfallslinien geladen.
- Jeder Wert und jede Linie nennt seine **Quelle**.
- Eine **umfangreiche Offline-Datenbank wird mitgeliefert**: alle 4454 Nuklide aus NUBASE2020 mit
  Massen (AME2020), Halbwertszeiten und Zerfallsarten sowie Zerfallsstrahlung (ENSDF ab 0,1 %
  Intensität, Ausnahmen in 4.1), dazu die Standardatomgewichte der Elemente (CIAAW).
- Eigene Einträge der Nutzer liegen in einer **Ergänzungsdatenbank** (Overlay, Abschnitt 8).
  Sie gilt für alle Tools gemeinsam. Die zentrale Datenbank bleibt dabei unverändert.

## 2. Fundort der Datenbank

Die Lese-API sucht in dieser Reihenfolge und nimmt den ersten Treffer:

1. den Pfad, den das Tool ausdrücklich übergibt (z. B. aus seinen Einstellungen),
2. seit 1.7 die **lokale Datenbank des Nutzers** `<Benutzerdaten>/nucdb-local/`. Es gibt sie nur, wenn der Nutzer
   nicht weitergebbare Quellen selbst geladen hat (4.12); sie enthält die Grunddatenbank (Punkt 3 bzw. 4) und diese
   Quellen. Passt ihre Hauptversion nicht (7), wird sie übersprungen.
   - Linux: `~/.local/share/nucdb-local/` (bzw. `$XDG_DATA_HOME/nucdb-local/`), Windows: `%LOCALAPPDATA%\nucdb-local\`,
     macOS: `~/Library/Application Support/nucdb-local/`
3. den gemeinsamen NucOffice-Datenordner `<NucOffice-Daten>/data/nucdb/`
   - Linux: `~/.local/share/nucoffice/data/nucdb/`, systemweit `/opt/nucoffice/data/nucdb/`
   - Windows: `%LOCALAPPDATA%\NucOffice\data\nucdb\`, systemweit `%ProgramFiles%\NucOffice\data\nucdb\`
4. die Momentaufnahme im Paket `nucdb` (`nucdb/data/`). Sie funktioniert auch ohne NucOffice und
   in PyInstaller-Builds.

Liegen mehrere Datenbanken vor, gewinnt nicht automatisch die neueste. Es gilt die Reihenfolge
oben. Die API meldet, welche Datenbank sie geladen hat (`db.location`, `db.data_version`).
Es gibt **keine Umgebungsvariable**.

**Verteilung:** Jedes Tool, das das Paket `nucdb` als Abhängigkeit hat, bringt die Momentaufnahme
(2.4) automatisch mit und funktioniert damit sofort. NucOffice *kann* zusätzlich eine neuere Datenbank
in den gemeinsamen Datenordner (2.3) legen; dann nutzen alle Tools diese, ohne neu installiert zu
werden. Beides ist mit dieser Reihenfolge abgedeckt.

## 3. Konventionen

### 3.1 Einheiten (fest, im Feldnamen erkennbar)

| Größe | Einheit | Feldnamen |
|---|---|---|
| Energie | keV | `*_kev` |
| Zeit, Halbwertszeit | s | `*_s` |
| Masse | u, **Atom**masse (inkl. Elektronen) | `*_u` |
| Massenexzess, Q-Wert, Bindungsenergie | keV | `*_kev` |
| Wirkungsquerschnitt | barn | `*_b` |
| Isotopenhäufigkeit | % (Atomprozent) | `*_percent` |
| Intensität, Verzweigung | **Bruchteil 0…1** | `intensity`, `branching` |

Intensitäten gelten immer **pro Zerfall des genannten Nuklids**. Die Verzweigung innerhalb einer
Kette ist nicht eingerechnet. Ein Beispiel: Tl-208 wird nur in rund 36 % der Zerfälle der
Th-232-Kette gebildet, das steckt nicht in seinen Linienintensitäten.

### 3.2 Unsicherheiten und Kennzeichen

In flachen Datensätzen (Linien, Zerfallsarten) heißen die Begleitfelder `<feld>_unc`,
`<feld>_flag` und `<feld>_text` (z. B. `branching_unc`, `branching_flag`). In den Wertobjekten von
`nuclides.json` (4.5) heißen sie kurz `unc`, `flag` und `text`.

- `<feld>_unc`: Standardunsicherheit 1σ, absolut, in der Einheit des Feldes.
  `null` heißt „unbekannt“.
- `<feld>_flag`, optional:
  - `"<"` oder `">"`: Ober- bzw. Untergrenze
  - `"~"`: Abschätzung
  - `"sys"`: aus Systematik abgeleitet
  - `"?"`: unsicher zugeordnet, seit 1.8 auch: Wert der Quelle ist physikalisch unmöglich (4.9)
- `<feld>_text`, optional: die Originalschreibweise der Quelle, z. B. `"5.2714(5) y"`.

### 3.3 Nuklidnamen

- Eindeutiger Schlüssel ist `(z, a, isomer)`.
  `isomer` ist 0 für den Grundzustand, 1 für m, 2 für m2 usw.
- Der kanonische Name lautet `<Symbol>-<A>[m[n]]`, z. B. `Co-60`, `Tc-99m`, `Hf-178m2`.
  Er ist **der Verweis zwischen allen Dateien**. Es gibt keine numerischen IDs.
- Die Lese-API akzeptiert auch `60Co`, `Co60`, `60-Co`, `CO-60` und `co 60`.
- **Isomere:** Als eigenes Nuklid gilt ein angeregter Zustand mit T½ ≥ 1 ms (oder ein stabiler,
  z. B. Ta-180m). Diese Zustände werden nach Anregungsenergie durchgezählt: `m`, `m2`, `m3` …
  Das ergibt die gebräuchlichen Namen: Ag-110m = 250 d, Lu-177m = 160 d, Kr-83m = 1,8 h,
  Ir-192m2 = 241 a. NUBASE zählt auch kürzere Zustände (ns, µs) mit; sein Buchstabe steht im
  Feld `nubase_state` (z. B. Ag-110m: `"n"`).

### 3.4 Dateiaufbau

Jede Datei hat diesen Aufbau:

```json
{"format": "nucdb/<dateiname>", "schema_version": "1.3.0",
 "records": [
{"...": "ein Datensatz pro Zeile"},
{"...": "..."}
]}
```

- Datensätze sind sortiert: Nuklide nach (z, a, isomer), Linien nach (Nuklid, Energie).
- Innerhalb eines Datensatzes sind die Schlüssel sortiert. `null`-Felder werden weggelassen,
  ein fehlendes Feld bedeutet also `null`.
- Der Editor schreibt immer genau diese Form. Dadurch zeigt git nur echte Änderungen an.

## 4. Dateien

| Datei | Inhalt | Laden |
|---|---|---|
| `manifest.json` | Versionen, Dateiliste mit SHA-256, Importparameter | immer |
| `sources.json` | Quellen | immer |
| `quantities.json` | Liste der skalaren Größen (Erweiterungspunkt) | immer |
| `elements.json` | Elemente | bei Bedarf |
| `nuclides.json` | Nuklide mit skalaren Werten | bei Bedarf |
| `decay_modes.json` | Zerfallsarten, Mutter → Tochter | bei Bedarf |
| `isomer_feeding.json` | Anteil der Zerfälle, der in einem Tochter-Isomer landet (Mo-99 → Tc-99m) | bei Bedarf |
| `decay_gamma.json` | Gamma- und Röntgenlinien, Annihilation | bei Bedarf |
| `decay_placement.json` | Start- und Endniveau der Gammalinien (seit 1.5, nur lokale Datenbanken, 4.7a) | bei Bedarf |
| `levels.json` | Kernniveaus: Energie, Spin/Parität, T½ (seit 1.5, nur lokal, 4.7b) | bei Bedarf |
| `level_gammas.json` | Gammaübergänge zwischen Niveaus (seit 1.5, nur lokal, 4.7c) | bei Bedarf |
| `decay_alpha.json` | Alpha-Linien | bei Bedarf |
| `decay_beta.json` | Beta⁻- und Beta⁺-Zweige (E_max, E_mittel) | bei Bedarf |
| `decay_electron.json` | Konversions- und Auger-Elektronen | bei Bedarf |
| `special_lines.json` | Linien, die zu keinem Nuklid gehören (511, 1022 keV …) | bei Bedarf |
| **`prompt_gamma.json`** | **Prompt-Gammas nach (n,γ), getrennt von allem anderen** | nur ausdrücklich |
| `activation_gamma.json` | Linien von Aktivierungsprodukten mit σγ und k0 (NAA), bezogen auf das Target | nur ausdrücklich |
| `changelog.json` | Änderungsprotokoll | nur Editor |

### 4.1 `manifest.json`

```json
{"format": "nucdb/manifest", "schema_version": "1.4.0", "data_version": "2026.12.2",
 "created_at": "2026-12-16T12:00:00Z",
 "license": "CC-BY-4.0 (nur NucDB-Anteil); Quelldaten: Bedingungen je Quelle in sources.json",
 "import": {"min_intensity": 0.001, "min_intensity_sources": ["ENSDF-LiveChart"], "min_half_life_s": 1},
 "source_priority": ["DDEP", "ENSDF-LiveChart", "NUBASE2020", "AME2020"],
 "files": {"nuclides.json": {"sha256": "…", "records": 3340}}}
```

- `data_version` steigt bei jeder Datenänderung, Muster `JJJJ.MM.n`.
- `import.min_intensity` ist die Intensitätsschwelle, ab der Strahlung importiert wurde; sie gilt
  für die Quellen in `min_intensity_sources` (ENSDF). Beta-Zweige werden immer übernommen. Hätte ein
  Nuklid durch die Schwelle keine einzige Gamma- bzw. Alphalinie, bleiben seine stärksten Linien (ab 1 % der
  stärksten) trotzdem erhalten, z. B. Po-210 803 keV mit 0,00122 %.
  `min_half_life_s`: ENSDF-Strahlung nur für Nuklide mit T½ ≥ 1 s; die Glieder der vier Zerfallsreihen sind
  immer dabei (Po-214, At-217 …). Lokale Datenbanken (4.12) werden seit 1.5 ohne Grenzen gebaut
  (`min_intensity: 0`, `min_half_life_s: 0`); Tools lesen die Grenzen deshalb aus dem Manifest, statt sie anzunehmen.
- `license`: Freitext. Eine gemeinsame Lizenz für alle Daten gibt es nicht, maßgeblich ist `license` je
  Quelle in `sources.json`.
- `local` (seit 1.7, nur in der lokalen Datenbank des Nutzers, 2.2 und 4.12): `base` (Ordner der Grunddatenbank),
  `base_data_version`, `base_created_at` (Stand der Grundlage beim Bauen), `sources` (selbst geladene Quellen),
  `built_at`. Hat sich die Grundlage seitdem geändert, ist die lokale Datenbank veraltet (`db.local_info["stale"]`)
  und wird mit `nucdb local rebuild` ohne Netz neu gebaut.
- `source_priority`: Rangfolge der Quellen; sie darf Quellen nennen, die in der Datenbank nicht vorkommen
  (DDEP nur in lokalen Datenbanken, 4.12). Sie gilt, falls die `decay_source` eines Nuklids für eine
  Datenart keine Daten hat (4.5).

### 4.2 `sources.json`

Felder je Quelle:

- `key`: eindeutiger Kurzname, z. B. `AME2020`, `NUBASE2020`, `DDEP`, `ENSDF-LiveChart`, `manual`
- `title`, `authors`, `publisher`, `year`, `version`, `url`, `doi`
- `license`: Lizenz bzw. Nutzungsbedingungen
- `citation`: der fertige Zitiertext
- `redistributable`: `true`/`false`. Quellen mit `false` kommen nur in lokale Builds, **nie in
  die verteilte Datenbank**. Das betrifft derzeit DDEP und die PGAA-Excel-Files (4.12).
- `file_name`, `file_sha256`, `retrieved_at` (abgerufen am), `notes`
- `source_date` (seit 1.7, optional): Stand der Daten bei der Herausgeberin, soweit sie ihn nennt (DDEP: letzte
  Änderung laut Nuklidtabelle des LNHB). Tools zeigen `retrieved_at` und `source_date`, damit der Nutzer sieht, wie
  aktuell eine Quelle ist; NucDB prüft das nie von sich aus.
- `decay_modes_partial` (seit 1.8, optional): `true`, wenn die Quelle bei den Zerfallsarten nur Hauptzweige nennt (DDEP).
  Die Lese-API ergänzt dann die fehlenden (4.6).

### 4.3 `quantities.json`

Felder: `quantity`, `unit`, `dtype` (`real` | `int` | `text`), `description`.

Anfängliche Größen:

| quantity | Einheit | Herkunft |
|---|---|---|
| `mass_u` | u | AME2020; Isomere: NUBASE2020 (aus dem Massenexzess, seit 1.3). Zahlenwert = Molmasse in g/mol (6) |
| `mass_excess_kev` | keV | AME2020 / NUBASE2020 |
| `binding_energy_per_nucleon_kev` | keV | AME2020 |
| `half_life_s` | s | NUBASE2020 (lokale Datenbanken: DDEP, wo evaluiert) |
| `level_energy_kev` | keV | NUBASE2020 (Isomere) |
| `spin_parity` | text | NUBASE2020 |
| `abundance_percent` | % | NUBASE2020 / IUPAC |
| `sigma_capture_b` | b | ENDF/B-VIII.1 (553 Nuklide, bei 0,0253 eV); seit 1.8 `flag: "~"` bei 51 kurzlebigen bzw. nicht gemessenen Nukliden (z. B. Ca-41), deren ENDF-Datei nur künstliche Resonanzen mit mittleren Parametern enthält: grobe Schätzung, kein Messwert; in lokalen Datenbanken zusätzlich PGAA-Excel (4.12) |
| `g_factor_westcott` | 1 | derzeit nur in lokalen Datenbanken (PGAA-Excel) |
| `resonance_integral_b` | b | vorgesehen, noch ohne Daten |
| `q_beta_minus_kev`, `q_alpha_kev`, `q_ec_kev` | keV | AME2020 |

Eine **neue Größe ist nur ein neuer Eintrag** in dieser Datei. Am Format ändert sich nichts.

### 4.4 `elements.json`

Felder: `z`, `symbol`, `name_en`, `name_de`, `source` (Quelle der Namen), optional `atomic_weight_u`,
`atomic_weight_u_unc`, `atomic_weight_text`, `sigma_capture_b`, `sigma_capture_b_unc`,
`sigma_capture_text`. Weil die Messwerte aus anderen Quellen stammen können als die Namen, hat jede
Wertgruppe ihr eigenes Quellenfeld: `atomic_weight_source`, `sigma_capture_source`.

**Atomgewicht** (seit 1.3 in der verteilten Datenbank, Quelle `CIAAW2021`: Standardatomgewichte der
IUPAC-Kommission CIAAW, „Atomic Weights 2021“ mit den Revisionen 2024 für Gd, Lu, Zr):

- `atomic_weight_u`: Standardatomgewicht A_r (relative Atommasse, Zahlenwert = Molmasse in g/mol des
  Elements in natürlicher Zusammensetzung). Bei den Elementen mit **Intervall** (H, Li, B, C, N, O,
  Mg, Si, S, Cl, Ar, Br, Tl, Pb) steht hier der gekürzte Wert der CIAAW (H: 1,0080).
- `atomic_weight_u_unc`: Unsicherheit **laut CIAAW**. Ausnahme von 3.2: keine 1σ-Unsicherheit,
  sondern die Grenze, innerhalb derer normale Materialien liegen.
- `atomic_weight_text`: Originalangabe, z. B. `"4.002 602(2)"` oder `"[1.007 84, 1.008 11]"`.
- `atomic_weight_interval_u` (neu in 1.3): `[von, bis]` bei Intervall-Elementen.
- `atomic_weight_notes` (neu in 1.3): Fußnoten der CIAAW, z. B. `"g m"` (`g` geologische Ausreißer,
  `m` isotopisch verändertes Handelsmaterial möglich, `r` Schwankung natürlichen Materials).

Elemente ohne stabile Isotope (Tc, Pm, Po bis Ac, ab Np) haben **kein** Standardatomgewicht; die
Felder fehlen dort. Für sie gilt die Molmasse des einzelnen Nuklids (6). Lokale Datenbanken
ergänzen fehlende Werte aus den PGAA-Listen; die CIAAW-Werte haben Vorrang.

### 4.5 `nuclides.json`

Beispiel (Zahlenwerte nur zur Veranschaulichung):

```json
{"name": "Co-60", "z": 27, "a": 60, "isomer": 0, "stable": false,
 "decay_source": "ENSDF-LiveChart",
 "values": {
   "half_life_s": [{"value": 166349180.1, "unc": 18934.2, "source": "NUBASE2020", "preferred": true}],
   "mass_u": [{"value": 59.933816299, "unc": 4.6e-8, "source": "AME2020", "preferred": true}]}}
```

- `stable`: `true` bei stabilen Nukliden, also den Endprodukten von Zerfallsketten. Auch
  „beobachtungsstabile“ Nuklide, für die nur vermutete Zerfälle (`branching_flag: "?"`) bekannt sind,
  gelten als stabil; Ketten enden dort.
- Optionale Felder: `nubase_state`, `discovery_year`, `isomer_order_uncertain` (NUBASE), `ddep_reference`
  (Evaluator und Jahr, nur in lokalen Datenbanken), `ensdf_reference` (ENSDF-Bearbeiter und Stand). Seit 1.7, nur in
  lokalen Datenbanken: `ddep_citation` (Literaturangabe der DDEP-Auswertung nach der Nuklidtabelle des LNHB, Spalte
  „Vol.“; das LNHB verlangt, sie den Nutzern sichtbar zu nennen, siehe 4.12) und `ddep_updated` (Datum der letzten
  Änderung beim LNHB, JJJJ-MM-TT).
- `decay_source`: die **bevorzugte Quelle für alle Zerfallsdaten dieses Nuklids**, also
  Zerfallsarten und alle `decay_*`-Linien. Vorgabe ist ENSDF-LiveChart,
  in lokalen Datenbanken DDEP, sofern evaluiert. Das Feld fehlt bei Nukliden ohne Strahlungsdaten. Linien aus anderen Quellen bleiben zum Vergleich gespeichert, die API liefert
  sie aber nur auf Anfrage.
  Hat die `decay_source` für eine Datenart (z. B. Alpha-Linien) keine Daten, nimmt die API die
  erste vorhandene Quelle nach `manifest.source_priority`, sonst alphabetisch.
  Einträge aus der Ergänzungsdatenbank (Overlay) werden immer mitgeliefert.
  Hat der Benutzer Quellen abgeschaltet, gilt dieselbe Regel mit den übrigen (8a).
- Ist nur ein Wert vorhanden, gilt er als bevorzugt, auch ohne `preferred`.
- `values`: Größe → Liste von Werten. Genau ein Wert ist `preferred`, die Felder sind die aus 3.2.

### 4.6 `decay_modes.json`

Felder:

- `parent`
- `mode`: in NUBASE-Schreibweise, also `B-`, `B+`, `EC`, `e+`, `A`, `IT`, `SF`, `p`, `2p`, `n`, `2n`,
  `2B-`, `B-n`, `B-2n`, `B-A`, `B+p`, `B-SF`, Clusterzerfälle wie `14C` …
  (`B+` umfasst in NUBASE β⁺ **und** EC.)
- `daughter`: Grundzustand der Tochter; `null` bei Spaltung (`SF`, `B-SF` …) und bei kombinierten
  Clusterzerfällen. IT führt zum Grundzustand desselben Nuklids.
- `branching`, `branching_unc` (Bruchteil), `branching_flag` (`?` unbekannt, `~`, `<`, `>`, `sys`),
  `q_value_kev`, `source`, optional `text` (Originalangabe).
- `parent_mode`: bei **Teilzweigen** der Hauptzweig, in dem sie enthalten sind. Beispiel Li-11:
  `B-` = 100 %, davon `B-n` = 86,3 % mit `parent_mode: "B-"`. EC bzw. e+ sind nur dann Teilzweig von
  `B+`, wenn `B+` schon (fast) alles umfasst (`B+=100;EC=60`), bei `EC=61;B+=39` sind es getrennte Zweige.

Die Summe der Hauptzweige (ohne `parent_mode`) je Mutter und Quelle ist ≈ 1 und wird geprüft,
sofern alle Anteile bekannt sind.
Eine fehlende Tochter ist ein Datenfehler. Sie gilt nicht stillschweigend als stabil.

**Effektiver Anteil** (berechnet die Lese-API als `effective_branching`): Anteil, der wirklich zur
angegebenen Tochter führt. Beim Hauptzweig werden die Teilzweige mit anderer Tochter abgezogen
(Li-11: `B-` → Be-11 effektiv 6 %). Teilzweige mit derselben Tochter wie ihr Hauptzweig sind nur
Information (`informational`) und zählen in Ketten nicht doppelt. Konsumenten, die Ketten oder
Aktivitäten rechnen, verwenden **immer** `effective_branching`.

**Ergänzte Zweige** (seit 1.8): Manche Quellen nennen nur die Hauptzweige; sie tragen in `sources.json`
`decay_modes_partial: true` (derzeit DDEP, also nur lokale Datenbanken). Ist eine solche Quelle bevorzugt, ergänzt
`decay_modes()` die fehlenden Zweige aus den übrigen Quellen: Spontanspaltung (Cf-252 3,1 %, Cm-246, Pu-242, U-238 …),
Clusterzerfall, β⁻n. Übernommen werden nur bekannte Anteile, keine Obergrenzen (`<`), je Zerfallsart aus einer Quelle; β⁺ und EC gelten
dabei als eine Art. Ein Zweig, dessen Anteil die bevorzugte Quelle nicht kennt, wird ersetzt (Pb-210: α 1,9·10⁻⁸). Ergänzte
Zweige behalten ihre `source`; Teilzweige und Kürzung (nächster Absatz) rechnen über alle Zweige zusammen (Cf-252: α effektiv 0,969).

**Gekürzte Anteile** (seit 1.6): Ergeben die effektiven Anteile einer Mutter aus einer Quelle zusammen mehr
als 1 (mehr als 10⁻⁶ darüber), kürzt die Lese-API sie auf 1. NUBASE schreibt einen beherrschenden Zweig oft als
100 % („≈ 100“, also der Rest) und nennt kleine Zweige dazu (Co-60m: IT 100 %, β⁻ 0,25 %). Gibt es genau
einen Zweig mit 100 %, verliert nur er den Überschuss (Co-60m: IT effektiv 0,9975); sonst werden alle Zweige
der Quelle im gleichen Verhältnis verkleinert. Gekürzte Zweige tragen `normalized = True` und
`branching_sum` (die Summe vor dem Kürzen, Co-60m: 1,0025); `branching` bleibt der Wert der Quelle.
In der verteilten Datenbank betrifft das rund 150 Mütter, davon nur 25 um mehr als 1 %. Die Datei selbst
ändert sich nicht.

### 4.6a `isomer_feeding.json`

NUBASE (und DDEP) nennen als Tochter nur den Grundzustand (Mo-99 → Tc-99 100 %). Welcher Anteil
tatsächlich im **Isomer** der Tochter landet, steht hier:

- `parent`, `mode` (Zerfallsart laut Quelle), `isomer` (z. B. `Tc-99m`),
- `fraction`: Anteil **aller** Zerfälle der Mutter, die das Isomer bevölkern (0…1),
- `method` (`ENSDF-Niveaubilanz`: direkte β/EC/α-Fütterung des Isomerniveaus + alle Übergänge, die
  dort enden, Gammaintensität × (1 + Konversionskoeffizient)), `source`.

Beispiele: Mo-99 → Tc-99m 0,878; Cs-137 → Ba-137m 0,947; Th-234 → Pa-234m 0,993;
Rb-83 → Kr-83m 0,743; Sb-125 → Te-125m 0,231.

Die Lese-API wendet die Fütterung in `decay_modes()` und `chain()` **automatisch** an: Der Zweig
zum Grundzustand wird um `fraction` verkleinert, und ein zusätzlicher Zweig zum Isomer erscheint
(`effective_branching = fraction`, Feld `isomer_feeding: true`, `branching: null`). Für Mo-99 liefert
`decay_modes()` also B- → Tc-99m 0,878 und B- → Tc-99 0,122. Bei eigenen Zerfallswegen aus dem
Overlay wird nichts aufgeteilt. Wer die Dateien ohne `nucdb` liest, muss diese Aufteilung selbst
vornehmen.

Die Rohdaten in `decay_modes.json` sehen deshalb anders aus als das Ergebnis von `decay_modes()`.
Beispiel Th-234: NUBASE nennt β⁻ → Pa-234 mit `branching` 1,0 (100 %). Nach der Aufteilung liefert
`decay_modes()` β⁻ → Pa-234m mit `effective_branching` 0,9933 und β⁻ → Pa-234 mit nur noch 0,0067.
Für Aktivitäts- und Kettenrechnungen immer `effective_branching` verwenden.

### 4.7 Zerfallsstrahlung (`decay_*.json`)

Gemeinsame Felder: `nuclide` (das **zerfallende** Nuklid), `energy_kev`, `energy_kev_unc`,
`intensity`, `intensity_unc` (pro Zerfall), `source`, sowie optional `_flag`-Felder.

| Datei | Zusätzliche Felder |
|---|---|
| `decay_gamma.json` | `radiation`: `G` (Gamma), `XK`/`XL` (Röntgen; `xray_line` in Schreibweise der Quelle, DDEP z. B. `Ka1`, `K'b1`, ENSDF z. B. `KA1`, `L`), `ANN` (511 keV aus β⁺, Intensität bis 2: zwei Quanten pro Positron). Optional: `origin` (aussendender Kern bzw. Atom), `energy_range_kev` [von, bis] bei Röntgengruppen, `multipolarity`, `conversion_coeff`, `decay_mode`, seit 1.8 `repeated` (siehe unten). NAA-Daten stehen getrennt in `activation_gamma.json` (4.10) |
| `decay_alpha.json` | optional `daughter_level_kev`, `beta_delayed: true` (β-verzögerte „long-range“ Alphas, z. B. beim Bi-212-Zerfall aus angeregtem Po-212) |
| `decay_beta.json` | `type`: `B-` oder `B+`. **`energy_kev` ist die Endpunktenergie (= E_max)**, dazu `mean_energy_kev` (+ `_unc`), optional `transition` (ENSDF-Schreibweise: `A` erlaubt, `1NU` erstverboten nicht-unique, `1U`, `2U` … für Spektrenformen im LSC-Tool), `log_ft`, `daughter_level_kev`; bei β⁺ zusätzlich `ec_intensity` (EC-Anteil zum selben Niveau) |
| `decay_electron.json` | `type`: `CE` (Konversion) oder `AU` (Auger), `shell` (z. B. `K`, `L`, `KLL`, `KLX`). Intensitäten können über 1 liegen (mehrere Auger-Elektronen pro Zerfall) |

Röntgen- und Auger-Linien stammen von der Atomhülle der Tochter, werden aber beim zerfallenden
Nuklid geführt, so wie in DDEP und ENSDF.

Gammalinien werden vom angeregten Tochterkern ausgesandt (`origin`), gehören aber zum Zerfall des
genannten Nuklids (`nuclide`). Linien aus dem Zerfall von Folgenukliden stehen bei diesen, nie bei
der Mutter (Sr-90 hat keine Gammas; die 2186 keV gehören zu Y-90).

**Doppelt platzierte Gammalinien** (seit 1.8): Passt eine gemessene Linie zu zwei Übergängen im Niveauschema, führt
ENSDF sie zweimal, jeweils mit der vollen Intensität (Ir-194m2: 562,4 keV, zweimal 35 %). Die erste Zeile steht wie
bisher in der Datei, jede weitere trägt `repeated: true`. Wer Intensitäten **addiert** (Dosisleistung, Energiebilanz,
Summe in einem Energiefenster), überspringt Linien mit `g.fields.get("repeated")`, sonst zählen sie doppelt.
Für das Niveauschema sind beide Zeilen nötig. Betroffen sind 161 Nuklide der verteilten Datenbank.
Die wenigen Doppellinien von DDEP (nur lokal, alle unter 0,1 %) tragen kein Kennzeichen, weil DDEP die Intensität dort teils aufteilt.

**Sammelzeilen** (seit 1.8): ENSDF nennt neben den Einzellinien auch deren Summe. Solche Zeilen tragen `sum_line: true`:

| Zeile | enthält |
|---|---|
| Röntgen `KB` | `KpB1` + `KpB2` |
| Auger `K` | `KLL` + `KLX` + `KXY` |
| Konversion `N+` | `N` + `O` + …; über 1022 keV teils auch innere Paarbildung |
| Röntgen `KTot`, `LTot` (DDEP, nur lokal) | alle K- bzw. L-Linien |

Wer Intensitäten addiert, überspringt sie wie `repeated`; sonst ist z. B. die K-Röntgenintensität rund 20 % zu hoch. Das
Kennzeichen steht nur, wenn Einzellinien vorhanden sind. Eine Sammelzeile ohne Einzellinien (Importgrenze) ist die einzige
Angabe und zählt mit. In der verteilten Datenbank betrifft das 1357 Nuklide bei Röntgenlinien und 1373 bei Elektronen.

```python
summe = sum(x.intensity or 0 for x in db.gammas("Cs-137", radiation="XK")
            if not (x.fields.get("sum_line") or x.fields.get("repeated")))
```

**Mittlere β-Energie** (seit 1.8): `mean_energy_kev_flag: "~"` steht bei höher verbotenen, nicht-uniquen Übergängen (`2NU`,
`3NU` …). ENSDF rechnet deren mittlere Energie mit der erlaubten Spektrenform, der wahre Wert kann deutlich abweichen (Cl-36:
251 keV). Für Tc-99 steht der Messwert 98,51 keV in der Datenbank (ENSDF: 84,6 keV), dort ohne Kennzeichen. Bi-210 ist einfach verboten, trägt das Kennzeichen aber
auch, weil das gemessene Spektrum stark von der erlaubten Form abweicht.

**Quellen der Zerfallsstrahlung:** Strahlung aus ENSDF (IAEA LiveChart), Zerfallsarten aus NUBASE2020.
In **lokalen** Datenbanken (4.12) kommt DDEP dazu: für die rund 250 dort evaluierten
Nuklide Gamma-, Röntgen- und Alphalinien sowie Zerfallsarten (Lara-Dateien) und seit Datenstand 2026.12.7 Betazweige mit
Endpunkt, Anteil und mittlerer Energie (ENSDF-Dateien des LNHB); diese Nuklide haben
`decay_source: "DDEP"`. Für Elektronen greift die Rückfallregel (4.5) auf ENSDF, ebenso für Betazweige, wenn DDEP keine
stimmigen nennt (Pa-234). Fehlt bei einem DDEP-Zweig die mittlere Energie oder ist sie unmöglich, steht der ENSDF-Wert da und
`note` sagt es; gibt es auch dort keinen, fehlt das Feld. `mean_energy_kev_flag: "~"` steht bei DDEP-Zweigen nur, wenn der Wert
dem von ENSDF mit erlaubter Form entspricht oder sich nicht vergleichen lässt. Die Mutterzustände von ENSDF werden je Kern gemeinsam über Halbwertszeit, Spin und
Anregungsenergie den Nukliden zugeordnet, jeder höchstens einem; was zu keinem Nuklid passt, entfällt
(bis Datenstand 2026.12.3 nur über Energie bzw. Halbwertszeit, mit Verwechslungen bei Isomeren).

### 4.7a `decay_placement.json`: Niveaus der Gammalinien (seit 1.5)

Zwischen welchen Niveaus der Tochter eine Gammalinie liegt. Daraus folgen Kaskaden (eine Linie endet
dort, wo eine andere beginnt) und mögliche Summenpeaks. Die Datei steht **neben** `decay_gamma.json`;
die Linien selbst bleiben unverändert. Quelle ist `ENSDF-LEVELS` (ENSDF über die LiveChart-API). Sie ist
vorerst `redistributable: false`, die Datei gibt es also **nur in lokalen Datenbanken** (4.12). Fehlt
sie, hat keine Linie eine Zuordnung; Tools müssen ohne sie auskommen.

```json
{"nuclide": "Co-60", "energy_kev": 1173.228, "line_source": "DDEP", "decay_mode": "B-",
 "line_intensity": 0.9985, "daughter": "Ni-60", "start_level_kev": 2505.748, "end_level_kev": 1332.508,
 "match": "energy", "source": "ENSDF-LEVELS"}
```

- `nuclide`, `energy_kev`, `line_source` (= `source` der Linie), bei Bedarf `decay_mode` und
  `line_intensity` benennen die Linie in `decay_gamma.json`. Zugeordnet werden nur Gammas (`radiation: "G"`).
- `daughter`: Kern, dessen Niveaus gemeint sind (Grundzustandsname).
- `start_level_kev`, `end_level_kev`: Anregungsenergien in keV, Start > Ende.
- `match`: wie die Zuordnung zustande kam:
  - `exact`: die Linie stammt aus derselben Quelle wie die Niveaus (ENSDF-LiveChart);
  - `energy`: Linie einer anderen Quelle (DDEP), über Tochter und Energie innerhalb max(0,2 keV, 3σ) zugeordnet;
  - `energy_intensity`: mehrere Übergänge passen zur Energie, genau einer auch zur Intensität (Faktor 2);
  - `ambiguous`: mehrere Übergänge passen. Dann fehlen `start_level_kev` und `end_level_kev`, und
    `candidates` nennt alle Möglichkeiten als `[Start, Ende]`. Geraten wird nicht.
- Linien, für die die Quelle keine Niveaus nennt oder kein Übergang passt, haben keinen Eintrag.
- **Kaskade:** Zwei zugeordnete Linien desselben Nuklids, derselben Quelle und derselben Tochter stehen in
  Kaskade, wenn das Endniveau der einen das Startniveau der anderen ist (Spielraum 0,05 keV). Der mögliche
  Summenpeak liegt bei der Summe ihrer Energien.

### 4.7b `levels.json`: Kernniveaus (seit 1.5)

Adoptierte Niveaus aus ENSDF (Quelle `ENSDF-LEVELS`, nur lokale Datenbanken wie 4.7a), unabhängig von einem
Zerfall. Ein Kern steht unter dem Namen seines Grundzustands: Das Niveau von Ba-137m steht bei `Ba-137`.

```json
{"nuclide": "Ni-60", "index": 1, "energy_kev": 1332.514, "energy_kev_unc": 0.004, "jp": "2+",
 "half_life_s": 7.35e-13, "half_life_s_unc": 2.1e-14, "source": "ENSDF-LEVELS"}
```

- `index`: laufende Nummer des Niveaus im Kern (0 = Grundzustand), eindeutig je Kern; `level_gammas.json`
  verweist darauf.
- `energy_kev` (+ `_unc`); `energy_shift` (z. B. `X`), wenn die Energie über einem Niveau unbekannter Lage
  gemessen ist. Solche Niveaus sind nicht mit anderen Energien vergleichbar.
- `jp`: Spin und Parität in ENSDF-Schreibweise (`2+`, `(5/2-)`, `[3/2+]`), fehlt wenn unbekannt.
- `stable: true` oder `half_life_s` (+ `_unc`), `half_life_flag` wie in der Quelle (`GT`, `LT`, `AP` …);
  `half_life_text`, wenn die Quelle nur Text nennt.
- `decays`: Zerfallsarten des Niveaus `[{"mode": "IT", "percent": 100}]`, wie in ENSDF (Prozent, nicht Bruchteil).

### 4.7c `level_gammas.json`: Übergänge zwischen Niveaus (seit 1.5)

```json
{"nuclide": "Ni-60", "start_index": 2, "end_index": 1, "start_level_kev": 2158.632, "end_level_kev": 1332.514,
 "energy_kev": 826.06, "energy_kev_unc": 0.03, "relative_intensity": 100, "relative_intensity_unc": 2.4,
 "multipolarity": "M1+E2", "mixing_ratio": 0.9, "mixing_ratio_unc": 0.3, "conversion_coeff": 0.000337,
 "conversion_coeff_unc": 0.000018, "source": "ENSDF-LEVELS"}
```

- `start_index`, `end_index` verweisen auf `levels.json` desselben Kerns.
- `relative_intensity`: relativ zum stärksten Übergang **aus demselben Niveau** (= 100), **nicht** pro Zerfall.
  Intensitäten pro Zerfall stehen nur in `decay_gamma.json`.
- `multipolarity` in ENSDF-Schreibweise (`E2`, `M1+E2`, `[E1]`, `(M1)`), `mixing_ratio` δ, `conversion_coeff`
  = gesamter Konversionskoeffizient α.

### 4.8 `special_lines.json`

Diese Linien gehören zu keinem Nuklid, tauchen aber in Spektren auf. Felder:

- `kind`: `annihilation`, `sum`, `single_escape`, `double_escape`, `xray_fluorescence`, `backscatter`,
  `compton_edge`
- `energy_kev` (fester Wert) **oder** `offset_kev` (relativ zu einer Linie E)
- `origin`, `description`, `source`

| kind | Energie | Bedeutung |
|---|---|---|
| `annihilation` | 511.00 keV | Vernichtungsstrahlung |
| `sum` | 1022.00 keV | Summenpeak 2 × 511 keV |
| `single_escape` | E − 511 | Escape-Peak bei Paarbildung (E > 1022 keV) |
| `double_escape` | E − 1022 | Doppel-Escape-Peak |
| `xray_fluorescence` | Pb Kα1 74.97, Kα2 72.80, Kβ ≈ 84.9 keV | Röntgenfluoreszenz der Bleiabschirmung |
| `backscatter` | E / (1 + 2E/m_e c²), berechnet | Rückstreupeak |
| `compton_edge` | 2E² / (m_e c² + 2E), berechnet | Compton-Kante |

m_e c² = 510.99895 keV (CODATA 2018). Die Pb-Röntgenenergien stammen aus dem X-Ray Data Booklet (2009).
`backscatter` und `compton_edge` haben keine feste Energie; `nucdb.physics` berechnet sie.

### 4.9 `prompt_gamma.json` (getrennt)

Felder:

- `target`: das eingefangene Nuklid, z. B. `Fe-56`
- `product`: z. B. `Fe-57`
- `element`
- `energy_kev`, `energy_kev_unc`
- `sigma_partial_b`, `sigma_partial_b_unc`: elementarer partieller Querschnitt σγ
- `k0`, `k0_unc`
- `source`

Seit 1.5 optional (Quelle `EGAF`, mit Niveauschema):

- `primary`: `true` für Primärgammas vom Einfangzustand, `false` für Sekundärgammas
- `start_level_kev`, `end_level_kev`: Niveaus im Produktkern; `capture_state_kev`: Einfangzustand
  (Neutronenseparationsenergie)
- `per_capture`, `per_capture_unc`: Intensität pro Einfang eines thermischen Neutrons (absolut, 1 = 100 %)
- `sigma_isotopic_b`, `sigma_isotopic_b_unc`: partieller Querschnitt bezogen auf das Isotop statt auf das Element
- `sigma_capture_b`: gesamter thermischer Einfangquerschnitt des Targets
- `multipolarity` (unsicher in Klammern), `mixing_ratio`, `conversion_coeff` (gesamt, berechnet)
- seit 1.8 `per_capture_flag: "?"`: Die Gammas des Targets tragen zusammen mehr Energie (über 15 %), als beim Einfang frei
  wird; die Intensitäten je Einfang sind so nicht möglich und nicht absolut verwendbar (24 Targets, z. B. H-2, Cd-110,
  Zr-90). `sigma_capture_b_flag: "?"`: σγ weicht um mehr als Faktor 10 von ENDF/B ab (Dy-160, Xe-130, Tl-205, Hg-196, Mo-94).
  Die Werte bleiben wie in der Quelle, die partiellen Querschnitte sind davon nicht betroffen
- `k0_source`: EGAF nennt kein k0; `k0`/`k0_unc` stammen dann aus der genannten Quelle (`PGAA-XLS`, gleiche Linie)

Quellen: `PGAA-XLS` (Excel-Tabelle, Herkunft nicht belegt) und seit 1.5 `EGAF` (Evaluated Gamma-ray
Activation File, IAEA/LBNL, über das Python-Paket `pyEGAF`). Für beide ist die Weitergabe nicht geklärt:
Die Datei ist in der verteilten Datenbank **leer** und nur in lokalen Datenbanken befüllt (4.12). Tools
müssen mit einer leeren Datei umgehen können.

Gibt es ein Target in mehreren Quellen, liefern `prompt_gammas()` und `find_prompt_gammas()` seit 1.5 nur
die bevorzugte (`EGAF` vor `PGAA-XLS`, `NucDB.PROMPT_PRIORITY`), mit `all_sources=True` alle. Vor 1.5
standen beide Listen nebeneinander; mit nur einer Quelle ändert sich nichts.

### 4.10 `activation_gamma.json` (NAA)

Zerfallslinien von Aktivierungsprodukten, aber mit Werten **pro Target** statt pro Zerfall:
`target` (z. B. `Al-27`), `product` (`Al-28`), `element`, `energy_kev` (+ `_unc`), `sigma_partial_b`
(+ `_unc`, elementarer partieller Querschnitt σγ), `k0` (+ `_unc`), optional `half_life_s` und
`half_life_text` des Produkts laut Quelle, `source`. `product` ist der Zustand, der zerfällt: Die Quelle nennt nur
die Massenzahl, seit 1.8 ordnet der Import über die Halbwertszeit das Isomer zu (Co-59 → `Co-60m` mit 10,5 min).
`target_decay: true` (seit 1.8): Die Linie entsteht nicht durch Aktivierung, sondern ist natürliche Strahlung des
Targets (K-40, V-50, La-138, Lu-176, Th-232, U-235); `product` ist dann das Target. Für die Neutronenaktivierungsanalyse; die Linien
pro Zerfall stehen weiterhin in `decay_gamma.json`. Python: `db.activation_gammas(element="Al")`.

### 4.11 `changelog.json`

Felder: `changed_at`, `file`, `record`, `field`, `old`, `new`, `comment`.
Es gibt keine Benutzerverwaltung, nur Befugte bearbeiten die Datenbank.

### 4.12 Lokale Datenbanken und nicht weitergebbare Quellen

- Quellen mit `redistributable: false` (derzeit `DDEP`, `PGAA-XLS` und seit 1.5 `ENSDF-LEVELS` und `EGAF`, außerdem `user` im Overlay) dürfen
  **nie** in die verteilte Datenbank (`src/nucdb/data`, Releases, NucOffice-Verteilung).
- Für den eigenen Gebrauch gibt es eine **lokale Datenbank** = verteilte Daten + nicht weitergebbare
  Quellen: `nucdb build db-local --src db-source --local`. Der Ordner `db-local/` steht in
  `.gitignore`. Tools nutzen sie, indem sie ihren Pfad ausdrücklich übergeben (Abschnitt 2, Punkt 1).
- **Selbst laden (seit 1.7):** Der Nutzer kann DDEP, EGAF und PGAA-XLS für den eigenen Gebrauch selbst laden
  (`nucdb local load ddep|egaf|pgaa ORDNER`, im Editor *Datei → Quellen selbst laden …*). Vorher werden die
  Bedingungen der Quelle gezeigt und müssen angenommen werden. DDEP lädt NucDB auf diesen Befehl vom LNHB (zwei
  Archive), EGAF kommt aus dem installierten Paket `pyEGAF`, PGAA aus Excel-Dateien, die der Nutzer selbst im Browser
  heruntergeladen hat (die IAEA-Seite lässt keine Programme zu). Rohdaten liegen unter
  `<Benutzerdaten>/nucdb-sources/<Quelle>/`, daraus entsteht die lokale Datenbank des Nutzers (2.2). Ein neuer Stand
  ersetzt den alten, es bleibt keine Historie; `nucdb local remove QUELLE` löscht alle Dateien der Quelle.
  **NucDB baut nie von sich aus eine Verbindung auf** und prüft nicht regelmäßig auf neue Stände: Lesen ist immer
  offline, vergleichen (`nucdb local check ddep`) und neu laden startet nur der Nutzer. Programmpakete enthalten nie
  Daten aus diesen Quellen; ein Tool, das verkauft wird, bietet DDEP nicht an.
- `nucdb validate --distributable` meldet Fehler, sobald Daten aus solchen Quellen enthalten sind.
  Das ist Pflicht vor jeder Veröffentlichung; ein Test prüft es für `src/nucdb/data`.
- **DDEP** (schriftliche Auskunft des LNHB, 2026-12-24): Nutzung erlaubt, aber nicht in Software, die verkauft
  wird; die Daten dürfen nicht in anderer Software weiterverteilt werden. Wer DDEP-Werte zeigt, nennt je Nuklid die
  Quelle aus `ddep_citation` gut sichtbar. Der Stand ist aktuell zu halten (`nucdb ddep-check`).

## 5. Regeln für Konsumenten

1. Die zentrale Datenbank **nur lesen**. Eigene Einträge gehen ausschließlich in die Overlay-Datenbank (8).
2. Beim Laden die `schema_version` prüfen. Bei gleicher MAJOR-Version ist die Datenbank
   kompatibel, sonst eine verständliche Meldung ausgeben.
3. Unbekannte Dateien, Felder und Größen ignorieren.
4. **Prompt-Gammas nie mit Zerfallsstrahlung mischen.** `prompt_gamma.json` nur laden, wenn der
   Nutzer ausdrücklich ein (n,γ)-Spektrum auswertet.
5. Für die Peak-Identifikation in Zerfallsspektren `decay_gamma.json` und `special_lines.json`
   verwenden.
6. Bei der Anzeige von Werten die Quelle verfügbar machen, z. B. als Tooltip.
7. Python-Tools nutzen die Lese-API aus Abschnitt 9. Andere Sprachen lesen die Dateien direkt
   nach dieser Spezifikation.

### Peak-Identifikation (`find_gammas`)

- Durchsucht Gamma-/Röntgenlinien (bevorzugte Quelle je Nuklid), feste Sonderlinien und Single-/
  Double-Escape-Peaks. Prompt-Gammas nie.
- Standard-Sortierung nach `score` = Intensität × exp(−½·(Δ/(tol/2))²); Escape-Peaks zählen mit 5 %
  bzw. 2 %, feste Sonderlinien mit 0,5, Linien ohne Intensität mit 10⁻⁴. `sort="delta"` sortiert nur
  nach Abstand.
- 511-keV-Linien einzelner β⁺-Strahler (`ANN`) sind standardmäßig ausgeblendet; die Sonderlinie
  `annihilation` steht für alle (`include_annihilation=True` blendet sie ein).
- Die Datenbank enthält alle bekannten Nuklide, also auch sehr exotische. Tools sollten die Suche
  deshalb auf ihre Nuklidbibliothek (`nuclides=`) oder eine Mindest-Halbwertszeit beschränken.

## 6. Abgeleitete Größen

Sie werden **nicht gespeichert**, die API berechnet sie:

- `n = a − z`
- λ = ln 2 / T½
- **Molmasse** eines Nuklids (seit 1.3): M = m_a · M_u mit der Atommasse m_a (`mass_u`, inkl.
  Elektronen) und der molaren Massenkonstante M_u = m_u · N_A = 0,999 999 999 65 g/mol (CODATA 2018).
  Der Zahlenwert in g/mol weicht also nur um 3,5 · 10⁻¹⁰ (relativ) von der Atommasse in u ab.
  Fehlt `mass_u`, rechnet die API aus dem Massenexzess: m_a = A + Δ/(u·c²).
- **Molmasse** eines Elements: M = A_r · M_u (Standardatomgewicht, 4.4).
- **Spezifische Aktivität** des reinen (trägerfreien) Nuklids: A/m = λ · N_A / M, **molare
  Aktivität** A/n = λ · N_A (N_A = 6,022 140 76 · 10²³ /mol, exakt). Beispiele: U-238 ≈ 12,4 kBq/g,
  Ra-226 ≈ 0,99 Ci/g. Bei geträgertem Material (Isotopengemisch) rechnet das Tool selbst mit dem
  Anteil des Nuklids.
- B = Z·m(¹H) + N·m_n − M_Atom (mit der **Atommasse von ¹H**, nicht der Protonenmasse)
- Kettenrechnungen (Bateman, Gleichgewichte)

## 6a. Einheiten umrechnen, eingeben und anzeigen

**Grundsatz:** In der Datenbank steht jede Größe in genau **einer** festen Einheit (3.1),
z. B. Halbwertszeiten immer in Sekunden. Umgerechnet wird **ausschließlich im Paket `nucdb`**
(Modul `nucdb.units`). Kein Tool baut eigene Umrechnungen. Dadurch rechnen alle Tools gleich, und
Fehler müssen nur an einer Stelle behoben werden.

### Festgelegte Definitionen

| Einheit | Wert |
|---|---|
| 1 a (Jahr) | 365.2422 d = 31 556 926,08 s (tropisches Jahr, wie in NUBASE2020; NUBASE nennt gerundet 31 556 926 s). DDEP rechnet ebenso: bei 17 von 19 eindeutig entscheidbaren Nukliden passen die DDEP-Angaben in Jahren und Sekunden nur zum tropischen Jahr |
| 1 d | 86 400 s |

Importer rechnen Originalangaben mit der Jahresdefinition der jeweiligen Quelle um. Die
Originalschreibweise bleibt in `_text` erhalten.

### Unterstützte Einheiten (erweiterbar)

| Größe | Einheiten |
|---|---|
| Zeit, Halbwertszeit | `fs ps ns µs (us) ms s min h d a` (Synonyme: `y`, `yr`, `Jahr`, `Jahre`, `Tag`, `Tage`, `Std`) |
| Zerfallskonstante | `1/s 1/min 1/h 1/d 1/a` (auch `s^-1`, `s⁻¹`, `/s`) |
| Energie | `eV keV MeV` |
| Masse | `u`, `keV/c²`, `MeV/c²`, `kg`, seit 1.3 auch `g mg µg ng pg` (für Stoffportionen, z. B. „1 g U-238“) |
| Molmasse (seit 1.3) | `g/mol`, `kg/mol`, `mg/mol` |
| Spezifische Aktivität (seit 1.3) | `Bq kBq MBq GBq TBq µCi mCi Ci` je `g kg mg µg`, z. B. `Bq/g`, `Ci/g`, `MBq/mg` |
| Molare Aktivität (seit 1.3) | dieselben Aktivitätseinheiten je `mol mmol µmol nmol`, z. B. `GBq/mmol`, `Ci/mmol` |
| Wirkungsquerschnitt | `µb mb b`, `cm²` |
| Intensität, Häufigkeit | Bruchteil, `%` |

Groß-/Kleinschreibung wird toleriert, wo das eindeutig ist. `M` (Mega) und `m` (milli) werden
dabei nicht verwechselt.

### Funktionen

```python
from nucdb import units
units.convert(3.8235, "d", "h")                      # 91.764
units.parse_quantity("5,2711(8) a", kind="time")     # Quantity(value=166339713.06…, unc=25245.5…, unit="s")
units.parse_quantity("2.1e-6 1/s", kind="half_life").value   # Zerfallskonstante als Eingabe -> T½ in s
units.half_life_to_lambda(t_s, unc_s)                # λ und Unsicherheit (fortgepflanzt)
units.format_time(166339713, unit="auto")            # "5.271 a" – sinnvolle Einheit automatisch
units.format_time(166339713, "d", 25245, decimal_comma=True)   # "1925,23(29) d"
co.half_life(unit="d")                               # Nuklid-Objekte nehmen eine Wunscheinheit an
co.decay_constant(unit="1/h")
```

- **Eingabe:** Wo Nutzer eine Halbwertszeit eintragen (Editor, Overlay, Konsumenten-GUIs), darf
  wahlweise eine Halbwertszeit **oder** eine Zerfallskonstante in jeder unterstützten Einheit
  eingegeben werden. Gespeichert wird immer `half_life_s`.
- **Anzeige:** Die Einheit ist in jedem Tool frei wählbar. `unit="auto"` wählt eine gut lesbare
  Einheit. Unsicherheiten werden immer mit umgerechnet.
- `nucdb.units` braucht wie die übrige Lese-API nur die Standardbibliothek. Eigene Umrechnungen von
  Halbwertszeiten in den Tools werden bei der Umstellung durch `nucdb.units` ersetzt
  (`NUCDB-INTEGRATION.md`).

## 7. Versionsregeln

| Änderung | Version |
|---|---|
| neue Größe in `quantities.json`, neues optionales Feld, neue Datei | MINOR |
| Feld umbenannt oder entfernt, Einheit oder Bedeutung geändert | MAJOR |
| Datenänderung | `data_version` |

## 8. Ergänzungsdatenbank (Overlay) für eigene Nutzereinträge

- Ort: `<Benutzer-Datenordner>/nucdb-user/`
  - Linux: `~/.local/share/nucdb-user/`
  - Windows: `%LOCALAPPDATA%\nucdb-user\`
- Gleiches Format wie die zentrale Datenbank, aber nur die Dateien, die man braucht.
  Die Quelle ist `user` oder eine eigene Quelle in `sources.json` des Overlays. Die Quelle `user`
  ist `redistributable: false`. In Overlay-Einträgen von `decay_modes.json` darf `mode` fehlen
  (z. B. wenn nur Tochter und Anteil bekannt sind).
- Die API legt das Overlay **über** die zentrale Datenbank:
  - neue Nuklide und Linien kommen hinzu,
  - zusätzliche Werte bekannter Nuklide werden angehängt,
  - ein Overlay-Wert mit `preferred: true` übersteuert den zentralen Wert,
  - **eigene Zerfallswege** (Overlay-`decay_modes.json` mit diesem `parent`) ersetzen **alle**
    zentralen Zweige dieses Nuklids, auch bei zentralen Nukliden (seit 1.2). Für dieses Nuklid
    entfällt die Isomer-Aufteilung aus 4.6a, Isomere also selbst angeben. Mit
    `decay_modes(name, all_sources=True)` sind die zentralen Zweige weiter abrufbar.
- Alle Tools sehen dasselbe Overlay. Ein Nuklid, das in ActivityPartitioner angelegt wird, ist
  also auch in plotSPE sichtbar.
- Overlay-Einträge sind in der API und der Oberfläche als „eigener Eintrag“ erkennbar
  (`nuclide.user`, `value.user`, `line.user`, `decay_mode.user`).
- Der Editor kann Overlay-Einträge prüfen und in die zentrale Datenbank übernehmen.

**Schreiben** (nur über `db.user`, Abschnitt 9):

| Funktion | schreibt |
|---|---|
| `add_nuclide`, `remove_nuclide` | eigenes Nuklid samt Zerfallswegen (`nuclides.json`, `decay_modes.json`) |
| `add_value` | eigener Wert einer Größe, z. B. Halbwertszeit (`nuclides.json`) |
| `set_decays`, `remove_decays` | eigene Zerfallswege eines zentralen oder eigenen Nuklids, ersetzen dessen zentrale Zweige (`decay_modes.json`, seit 1.2) |
| `add_gamma`, `remove_gamma` | eigene Gamma-/Röntgenlinie (`decay_gamma.json`), z. B. ein in plotSPE gefundener Peak |
| `add_emission`, `remove_emission` | eigene Linie bzw. eigener Zweig jeder Strahlungsart (`decay_gamma/alpha/beta/electron.json`) |

Eigene Linien haben die Felder aus 4.7 plus optional `energy_kev_text` (Eingabe), `note` und
`added_at`. Sie lassen sich zu **jedem** Nuklid hinzufügen (zentral oder eigen) und erscheinen
sofort in `gammas()`, `find_gammas()` usw. Eine eigene Linie bei derselben Energie (±1 eV) wird
ersetzt; zentrale Linien lassen sich nicht löschen.

**Gleichzeitiges Schreiben:** Während eines Schreibvorgangs liegt im Overlay-Ordner die Sperrdatei
`.lock`. Ein zweites Programm wartet bis zu 10 s und meldet dann `OverlayLockedError`; eine Sperre,
die älter als 60 s ist (abgestürztes Programm), wird übernommen.

**Änderungen anderer Programme:** Ein laufendes Tool sieht Änderungen, die ein anderes Tool am
Overlay macht, erst nach `db.reload()`. `db.reload_if_changed()` prüft das billig (Zeitstempel der
Dateien) und lädt nur bei Bedarf neu – z. B. beim Fokuswechsel des Fensters aufrufen.

**Quellenwahl:** `db.reload_if_changed()` bemerkt auch Änderungen an der Quellenwahl (8a, seit 1.4).

## 8a. Quellenwahl: Quellen ein- und ausschalten (seit 1.4)

Der Benutzer kann einzelne Quellen abschalten. Die Einstellung gilt **für alle Tools gemeinsam**; die
Datenbankdateien bleiben unverändert. Ohne Einstellung sind alle Quellen an.

- Ort: `source_selection.json` im Benutzer-Konfigurationsordner
  - Linux: `~/.config/nucdb/` (bzw. `$XDG_CONFIG_HOME/nucdb/`)
  - Windows: `%APPDATA%\NucDB\`
  - macOS: `~/Library/Application Support/NucDB/`
- Inhalt: `{"format": "nucdb/source_selection", "disabled": ["ENDF-B-VIII.1"]}`. Gespeichert werden die
  **abgeschalteten** Quellen (`key` aus `sources.json`), neue Quellen sind also von selbst an.
- Fehlt die Datei oder ist sie unlesbar, sind alle Quellen an. Schlüssel, die es in der geladenen Datenbank
  nicht gibt, werden übergangen und bleiben in der Datei stehen: Sie können für eine andere Datenbank gelten.

**Wirkung auf zentrale Daten:**

- Zerfallsarten, Linien, Prompt-Gammas und Aktivierungslinien abgeschalteter Quellen entfallen, auch bei
  `all_sources=True`. Danach gilt die Rückfallregel (4.5) mit den übrigen Quellen.
- Werte in `nuclides.json` entfallen einzeln. War der bevorzugte dabei, rückt der nächste nach
  `source_priority` nach, sonst alphabetisch nach Quelle.
- `decay_source` nennt die tatsächlich benutzte Quelle der Strahlungsdaten; ohne solche Daten fehlt sie.
- Die Liste der Nuklide, `stable` und `sources()` bleiben vollständig.

**Immer an:**

- die Grundlagen `CODATA2018`, `CIAAW2021`, `XDB2009` und `NucDB` (Konstanten, Elementdaten, Sonderlinien),
- eigene Einträge aus dem Overlay (8),
- die Isomer-Aufteilung (4.6a), auch wenn ihre Quelle ENSDF aus ist. Ohne sie wären Ketten falsch: Cs-137
  führte direkt zu Ba-137 statt über Ba-137m.

**Pflichten der Tools:**

- Werte dürfen fehlen: Ohne NUBASE2020 ist `half_life_s` bei den meisten Nukliden `None`, und Ketten brechen ab.
- Abgeschaltete Quellen (`db.disabled_sources`) im Bericht oder Export nennen, sonst ist ein Ergebnis nicht
  nachvollziehbar.
- Ändern sollen die Einstellung nur der Editor und `nucdb sources`. Tools verweisen darauf.
- Pflege und Prüfung der Datenbank laufen immer mit allen Quellen (`NucDB(sources="all")`).

## 9. Python-Lese-API (Paket `nucdb`)

Die API hat keine GUI-Abhängigkeiten und kommt nur mit der Standardbibliothek aus. Dateien werden
erst beim ersten Zugriff geladen. Pro Datei gibt es einen Index nach Nuklid und Energie.

```python
from nucdb import NucDB, PRACTICALLY_STABLE_S
db = NucDB()                                   # Fundort nach Abschnitt 2, oder NucDB(path)
co = db.nuclide("60Co")                        # Nuclide(name="Co-60", z=27, a=60, isomer=0, …)
co.half_life_s, co.half_life("a"), co.decay_constant("1/h")
co.value("mass_u"); co.values("half_life_s")   # bevorzugter Wert bzw. alle Werte mit Quellen
db.gammas("Bi-214", min_intensity=0.005)       # aus decay_source
db.alphas("Po-214"); db.betas("Sr-90"); db.electrons("Cs-137")
db.find_gammas(609.3, tol_kev=1.5)             # Peak-ID: LineMatch(kind=decay|single_escape|double_escape|special, score)
db.find_gammas(1460.8, 1.0, nuclides=bibliothek)            # nur Kandidaten einer Nuklidbibliothek
db.find_gammas(1460.8, 1.0, min_half_life_s=3600)           # nur Nuklide mit T½ ≥ 1 h
db.prompt_gammas(element="Fe")                 # lädt prompt_gamma.json erst hier
db.find_prompt_gammas(2223.2, tol_kev=1.0)    # je Target bevorzugte Quelle (EGAF vor PGAA-XLS), seit 1.5
db.prompt_gammas(target="Fe-56", all_sources=True)       # alle Quellen nebeneinander (seit 1.5)
db.activation_gammas(element="Al")             # NAA-Daten (nur lokale Datenbanken, sonst leer)
db.chain("Rn-222")                             # Kette mit Verzweigungen bis zu stabilen Nukliden
db.chain("Th-232", min_branching=1e-6, include_unknown=False)   # ohne extrem seltene/unbekannte Zweige
                                               # (empfohlen, sonst führt z. B. Ra-226 über ¹⁴C-Emission zu Pb-212)
db.chain("Np-237", stable_above_s=PRACTICALLY_STABLE_S)  # endet an Bi-209 (T½ ≥ 10¹⁵ a), seit 1.2
db.nuclide("Bi-209").practically_stable()       # True: stabil oder T½ ≥ PRACTICALLY_STABLE_S (seit 1.2)
u = db.nuclide("U-238")                         # seit 1.3:
u.molar_mass(), u.molar_mass("kg/mol"), u.molar_mass_unc()   # 238.0507870 g/mol (aus mass_u)
u.specific_activity("Bq/g"), u.molar_activity("GBq/mmol")    # 12 445 Bq/g; A = λ·N_A/M bzw. λ·N_A
db.nuclide("Mo-99").molar_mass(mass_number_fallback=True)    # ohne Massendaten (eigene Nuklide): A
db.element("U").atomic_weight, db.element("U").molar_mass()  # 238.02891, Standardatomgewicht CIAAW
db.element("C").atomic_weight_interval                        # (12.0096, 12.0116); None ohne Intervall
units.convert(1, "g", "u"); units.convert(1, "Ci/mmol", "GBq/µmol")   # neue Einheiten (6a)
[m.effective_branching for m in db.decay_modes("Bi-212")]
[(m.mode, m.effective_branching, m.normalized, m.branching_sum) for m in db.decay_modes("Co-60m")]
                                               # IT 0.9975 gekürzt (Summe 1.0025), B- 0.0025 (seit 1.6, 4.6)
db.decay_modes("Mo-99")                        # B- → Tc-99m 0.878 und B- → Tc-99 0.122 (Isomer-Fütterung)
db.isomer_feedings("Mo-99")                    # Rohdaten der Fütterung
db.source("NUBASE2020").citation
db.user.add_nuclide("Mo-99", half_life="65,94 h", decays=[("Tc-99m", 0.8773), ("Tc-99", 0.1227)])
                                               # ↑ nur für Nuklide, die nicht in der zentralen DB stehen
db.user.add_value("Co-60", "half_life_s", "1925.3(3) d")   # eigener Wert, übersteuert zentral
db.user.set_decays("Mo-99", [("Tc-99m", 0.8775, "B-"), ("Tc-99", 0.1225, "B-")], comment="Zertifikat")
db.user.decays("Mo-99"); db.user.remove_decays("Mo-99")   # eigene Zweige lesen bzw. zurück zu zentral
db.user.remove_nuclide("Mo-99")
db.user.add_gamma("Bi-214", "1764.49(3) keV", intensity="15,3 %", note="eigene Messung")   # eigener Peak
db.user.remove_gamma("Bi-214", 1764.49)
db.user.add_emission("beta", "Co-60", "317.9 keV", intensity=0.9988, type="B-", mean_energy_kev=95.8)
db.user.emissions("gamma", "Bi-214")           # eigene Linien als Rohdatensätze
db.reload_if_changed()                         # Änderungen anderer Programme an Overlay und Quellenwahl übernehmen
db.disabled_sources                            # seit 1.4: vom Benutzer abgeschaltete Quellen, z. B. ("AME2020",)
NucDB(sources="all")                           # seit 1.4: Quellenwahl ignorieren (Pflege, Prüfung)
db.location, db.data_version, db.schema_version      # welche Datenbank geladen ist
db.local_info                                  # seit 1.7: lokale DB des Nutzers (2.2): {"sources": ["DDEP"], "base": …,
                                               #   "stale": False, …}, sonst None; veraltet: RuntimeWarning beim Öffnen
from nucdb import local_sources                # seit 1.7, nur auf ausdrücklichen Wunsch des Nutzers (4.12):
local_sources.SOURCES["DDEP"].terms            # Bedingungen, vor dem Laden zeigen
local_sources.load("ddep", accept=True)        # laden und lokale DB bauen; ohne accept=True: TermsNotAccepted
local_sources.status("DDEP")                   # {"loaded", "retrieved_at", "source_date", "problem", …}
local_sources.check("ddep"); local_sources.remove("ddep"); local_sources.build()   # vergleichen, löschen, neu bauen
g = db.gammas("Co-60")[0]                      # seit 1.5, nur lokale Datenbanken (4.7a):
p = db.placement_of(g)                         # Placement(start_level_kev=2505.748, end_level_kev=1332.508, match="energy", …) oder None
db.placements("Co-60"); db.has_placements()    # alle Zuordnungen eines Nuklids; gibt es überhaupt welche?
db.levels("Ba-137m")                           # seit 1.5, nur lokal (4.7b): Level(index, energy_kev, jp, half_life_s, state="Ba-137m" …)
db.level("Ni-60", 1332.5)                      # Niveau nahe einer Energie (±0,5 keV) oder None
db.level_gammas("Ni-60", start=2)              # Übergänge aus Niveau 2 (4.7c); end= für die hineinführenden
db.has_levels()
```

Weitere Funktionen: `db.nuclides(z=, a=, stable=)`, `db.has_nuclide()`, `db.element()`,
`db.elements()`, `db.sources()`, `db.quantities()`, `db.special_lines(kind)`, `db.emissions(kind, name)`,
`db.reload()`; seit 1.2 `Chain.practically_stable` (Endpunkte wegen `stable_above_s`, diese stehen
nicht in `open_ends`) und `db.user.has_own_decays(name)`; seit 1.3 `Nuclide.molar_mass(unit, mass_number_fallback=)`,
`molar_mass_unc`, `specific_activity`, `molar_activity`, `Element.atomic_weight`, `atomic_weight_unc`,
`atomic_weight_interval`, `molar_mass`, Konstanten `physics.AVOGADRO` und `physics.MOLAR_MASS_CONSTANT_G`; seit 1.4 `db.disabled_sources`,
`db.sources_changed()` und der Parameter `sources="selected"` (Standard) oder `"all"`; seit 1.5 `db.placement_of(line)`,
`db.placements(name)`, `db.has_placements()` und die Klasse `Placement` (`placed`, `ambiguous`, `candidates`),
`db.levels(name)`, `db.level(name, energy_kev, tol_kev=)`, `db.level_gammas(name, start=, end=)`, `db.has_levels()`,
Klassen `Level` (`state`: Name in nuclides.json, wenn das Niveau Grundzustand oder Isomer ist, erkannt an der
Anregungsenergie ±max(1 keV, 0,1 %) oder sonst an der Halbwertszeit bis Faktor 1,5; ohne sicheren Treffer `None`; `energy_text`) und
`LevelGamma`; Module `nucdb.names` (Namen lesen/normalisieren), `nucdb.units`, `nucdb.physics`
(`compton_edge`, `backscatter`, `single_escape`, `double_escape`, Konstanten).
Fehlerklassen: `UnknownNuclideError` (Unterklasse von `KeyError`), `NuclideNameError` (`ValueError`),
`units.UnitError` (`ValueError`), `IncompatibleSchemaError`, `OverlayLockedError` (Overlay gerade
gesperrt). Ungültige Eingaben beim Schreiben ins Overlay (unbekanntes Nuklid, Energie ≤ 0, Intensität
in % statt als Bruchteil …) lösen `ValueError` mit verständlicher Meldung aus.

## 10. Was Version 1.0 zusichert

Innerhalb von 1.x bleiben **unverändert**:

- Dateinamen, Formatkennungen (`nucdb/<name>`) und der Dateiaufbau (3.4),
- alle in Abschnitt 4 genannten Felder mit Name, Einheit und Bedeutung,
- die kanonischen Nuklidnamen und die Isomer-Regel (3.3),
- die Einheiten und die Jahresdefinition (3.1, 6a),
- der Fundort (2), das Overlay (8) und die Quellenwahl (8a),
- die in Abschnitt 9 genannten Funktionen, Parameter und Attribute der Lese-API.

**Hinzukommen** dürfen: neue Dateien, neue optionale Felder, neue Größen in `quantities.json`,
neue optionale Parameter, neue Funktionen, neue Quellen und neue Daten (`data_version`).
Tools müssen Unbekanntes ignorieren (Regel 5.3), dann bleiben sie mit allen 1.x-Datenbanken
lauffähig.

Nicht zugesichert sind Zahlenwerte (sie ändern sich mit neuen Evaluationen), die Reihenfolge
gleichwertiger Treffer der Peak-Suche und die Gewichte ihrer Bewertung.

## 11. Versionshistorie

| Version | Datum | Änderung |
|---|---|---|
| 0.1 | 2026-11-20 | erster Entwurf (SQLite) |
| 0.2 | 2026-11-20 | JSON statt SQLite, Fundort ohne Umgebungsvariable, `special_lines` |
| 0.3 | 2026-11-20 | Strahlungsarten in getrennten Dateien (Gamma/Alpha/Beta/Elektronen), `decay_source` je Nuklid (DDEP bevorzugt), Overlay für Nutzereinträge, `redistributable` bei Quellen, Daten CC BY 4.0, Importschwelle 0,1 % |
| 0.4 | 2026-11-20 | Abschnitt 6a: Einheiten-Umrechnung zentral in `nucdb.units`, Eingabe von T½ oder λ in beliebigen gängigen Einheiten, Jahresdefinition festgelegt |
| 0.5 | 2026-11-23 | Mit der ersten Implementierung abgeglichen: `source_priority` im Manifest und Rückfallregel für `decay_source`, Overlay-Einträge immer sichtbar, `compton_edge`, `mode` im Overlay optional, `decay_constant(unit)` als Methode, `add_value`/`remove_nuclide` |
| 0.6 | 2026-11-23 | Mit dem Import von AME2020/NUBASE2020 abgeglichen: Isomer-Regel (T½ ≥ 1 ms, Zählung m, m2 …), Zerfallsarten in NUBASE-Schreibweise, `parent_mode`/`branching_flag`/`text`, effektiver Anteil, Ketten mit `min_branching` |
| 0.7 | 2026-11-23 | Zerfallsstrahlung aus DDEP und ENSDF/LiveChart: zusätzliche Felder (`origin`, `energy_range_kev`, `beta_delayed`, `log_ft`, `ec_intensity`, `shell` …), Importschwellen im Manifest, Jahresdefinition von DDEP bestätigt |
| 0.8 | 2026-11-24 | `activation_gamma.json` (NAA), Quellenfelder je Wertgruppe in `elements.json`, lokale Datenbanken und `validate --distributable` (4.11), Größe `g_factor_westcott` |
| 1.0 | 2026-11-24 | Festgeschrieben. Neu: `isomer_feeding.json` (4.6a) mit automatischer Aufteilung der Zweige. Aufgeräumt: NAA-Felder nur in `activation_gamma.json`, Begleitfelder (`_unc`/`unc`) erklärt, Zusagen (Abschnitt 10), Verweis auf `NUCDB-INTEGRATION.md` |
| 1.1 | 2026-11-24 | Eigene Linien im Overlay schreiben (`add_gamma`, `add_emission`, `remove_*`, `emissions`), Sperre gegen gleichzeitiges Schreiben (`OverlayLockedError`), `overlay_changed()`/`reload_if_changed()`. Format unverändert, voll kompatibel zu 1.0 |
| 1.2 | 2026-11-26 | Nach Rückmeldung eines Konsumenten: eigene Zerfallswege auch für zentrale Nuklide (`db.user.set_decays`/`remove_decays`/`decays`/`has_own_decays`), sie ersetzen alle zentralen Zweige des Nuklids (8). Ketten an „praktisch stabilen“ Nukliden beenden: `chain(stable_above_s=…)`, `Chain.practically_stable`, `Nuclide.practically_stable()`, Konstante `PRACTICALLY_STABLE_S` (10¹⁵ a). Th-234-Beispiel in 4.6a. Format unverändert, voll kompatibel zu 1.1 |
| 1.3 | 2026-12-01 | Molmassen (für Mengenangaben als Masse, z. B. ActivityPartitioner): `mass_u` auch für alle 896 Isomere (aus dem NUBASE-Massenexzess), Standardatomgewichte der Elemente aus CIAAW in der verteilten Datenbank (4.4, neue Felder `atomic_weight_interval_u`, `atomic_weight_notes`), Molmasse und spezifische/molare Aktivität in der API (6, 9), Einheiten für Masse in g, Molmasse, spezifische und molare Aktivität (6a). Format unverändert, voll kompatibel zu 1.2 |
| 1.3 (Text) | 2026-12-16 | Nur Text und Daten, Format und `schema_version` unverändert: DDEP ist nicht mehr in der verteilten Datenbank, sondern nur noch in lokalen (4.12), weil keine Erlaubnis zur Weitergabe belegt ist; Ausnahmen von den ENSDF-Importgrenzen (4.1); Lizenz der Daten je Quelle statt pauschal CC BY 4.0 (4.1, 4.2); Hinweis zu sehr seltenen Zweigen in Ketten (9) |
| 1.4 | 2026-12-17 | Quellenwahl (8a): Quellen lassen sich für alle Tools gemeinsam abschalten (`source_selection.json`), dazu `NucDB(sources=…)`, `db.disabled_sources`, `db.sources_changed()`; `reload_if_changed()` bemerkt Änderungen. Format der Datenbank unverändert, ohne Einstellung identisches Verhalten, voll kompatibel zu 1.3 |
| 1.5 | 2026-12-18 | Niveaus: neue Dateien `decay_placement.json` (4.7a, Start- und Endniveau der Zerfallslinien, Art der Zuordnung, Kandidaten bei Mehrdeutigkeit), `levels.json` (4.7b) und `level_gammas.json` (4.7c, adoptierte Niveaus und Übergänge); Quelle `ENSDF-LEVELS`, vorerst nur lokal (4.12). API `db.placement_of()`, `db.placements()`, `db.has_placements()`, `db.levels()`, `db.level()`, `db.level_gammas()`, `db.has_levels()`, Klassen `Placement`, `Level`, `LevelGamma`. Lokale Datenbanken ohne Importgrenzen (4.1). Prompt-Gammas (4.9): Quelle `EGAF` mit optionalen Feldern `primary`, `start_level_kev`, `end_level_kev`, `capture_state_kev`, `per_capture` u. a., Vorrang EGAF vor PGAA-XLS je Target, `all_sources=True` in `prompt_gammas()`/`find_prompt_gammas()`. Vorhandene Dateien unverändert, voll kompatibel zu 1.4 |
| 1.6 | 2026-12-19 | Effektive Anteile einer Mutter je Quelle zusammen höchstens 1 (4.6): Überschuss geht vom einzigen 100-%-Zweig ab, sonst anteilig; neue Attribute `DecayMode.normalized` und `DecayMode.branching_sum`. `nucdb chain --csv` hat die Spalte `normalized` am Ende. Format der Datenbank unverändert, voll kompatibel zu 1.5; nur Zahlenwerte von `effective_branching` ändern sich bei den betroffenen Müttern |
| 1.7 | 2026-12-28 | Optionale Nuklidfelder `ddep_citation` (Literaturangabe je DDEP-Auswertung) und `ddep_updated` (4.5, nur lokal); Bedingungen des LNHB für DDEP (4.12). Nicht weitergebbare Quellen selbst laden (4.12): lokale Datenbank des Nutzers als neuer Fundort 2.2 (vor NucOffice), Manifest-Block `local` (4.1), Quellenfeld `source_date` (4.2), API `db.local_info` und Modul `nucdb.local_sources` (9); keine Verbindung ohne Befehl des Nutzers. Format sonst unverändert, voll kompatibel zu 1.6. Nachtrag 2026-12-30, ohne Formatänderung: Zuordnung der ENSDF-Zustände zu Isomeren berichtigt (4.7), Datenstand 2026.12.4 |
| 1.8 | 2026-12-30 | Kennzeichen für Datenprobleme, alle optional: `repeated` bei doppelt platzierten Gammalinien (4.7), `per_capture_flag` und `sigma_capture_b_flag` bei unmöglichen EGAF-Werten (4.9), `target_decay` bei Eigenstrahlung des Targets (4.10). `product` der Aktivierungslinien nennt das zerfallende Isomer (4.10). Sammelzeilen `sum_line` und `mean_energy_kev_flag` (4.7), `flag: "~"` bei geschätzten Einfangquerschnitten (4.3), Quellenfeld `decay_modes_partial` (4.2) und ergänzte Zweige in `decay_modes()` (4.6, nur lokale Datenbanken). `nucdb validate` prüft auch die physikalische Plausibilität. Betazweige aus DDEP in lokalen Datenbanken (4.7). Voll kompatibel zu 1.7; Datenstand 2026.12.7 |
