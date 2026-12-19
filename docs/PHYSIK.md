# Physik und Rechenwege

Dieses Kapitel beschreibt, **was NucDB rechnet und wie**: abgeleitete Größen, die Bewertung der Peak-Suche, Niveau- und
Zerfallsschemata, Zerfallsketten, Plots und die Berechnung thermischer Einfangquerschnitte aus ENDF. Jede Formel nennt
die Stelle im Code, an der sie steht; ändert sich der Code, gehört diese Seite mit dazu.

Gespeichert werden in der Datenbank nur gemessene oder ausgewertete Größen der Quellen (Spezifikation Abschnitt 3);
alles hier Beschriebene rechnet das Paket `nucdb` beim Lesen. Werte stehen immer in einer festen Einheit (keV, s, u,
barn, Bruchteil 0…1), umgerechnet wird nur in `nucdb.units`.

## 1. Konstanten

`nucdb.physics`, CODATA 2018 (derselbe Satz wie in AME2020):

| Größe | Symbol | Wert |
|---|---|---|
| Ruheenergie des Elektrons | $m_e c^2$ | 510,998 950 00 keV |
| Atomare Masseneinheit | $u\,c^2$ | 931 494,102 42 keV |
| Atomare Masseneinheit | $u$ | 1,660 539 066 60 · 10⁻²⁷ kg |
| Avogadro-Konstante (exakt) | $N_A$ | 6,022 140 76 · 10²³ mol⁻¹ |
| Molare Massenkonstante | $M_u = u \cdot N_A$ | 0,999 999 999 65 g/mol |
| Massenexzess Neutron (AME2020) | $\Delta_n$ | 8 071,318 06 keV |
| Massenexzess ¹H-Atom (AME2020) | $\Delta_{\mathrm{H}}$ | 7 288,971 064 keV |
| Jahr (tropisch, wie NUBASE2020) | a | 365,2422 d = 31 556 926,08 s |

## 2. Halbwertszeit und Zerfallskonstante

$$\lambda = \frac{\ln 2}{T_{1/2}}$$

Die relative Unsicherheit bleibt beim Umrechnen gleich: $u(\lambda)/\lambda = u(T_{1/2})/T_{1/2}$
(`units.half_life_to_lambda`, `Nuclide.decay_constant`).

**Partielle Halbwertszeit** einer Zerfallsart $x$ mit dem Anteil $b_x$ (Plots, `plotting.data._partial_half_life`):

$$T_{1/2,x} = \frac{T_{1/2}}{b_x}, \qquad b_x = \sum_{\mathrm{Zweige\ der\ Art}\ x} b_{\mathrm{eff}}$$

$b_{\mathrm{eff}}$ ist der wirksame Anteil eines Zweigs (`effective_branching`): Beim Hauptzweig β⁻ sind Teilzweige mit
anderer Tochter (β⁻n …) schon abgezogen, damit nichts doppelt zählt. Für die Achse „lg(T½/s)“ gilt
$\mathrm{lg}\,(T_{1/2}/\mathrm{s})$.

## 3. Massen und Energien

### Atommasse und Molmasse

Die Datenbank führt **Atommassen** $m_a$ (inklusive Elektronen) in u und den Massenexzess $\Delta$ in keV:

$$\Delta = (m_a - A\,u)\,c^2 \qquad\Leftrightarrow\qquad m_a = A + \frac{\Delta}{u\,c^2}\ \mathrm{(in\ u)}$$

**Molmasse** eines Nuklids und eines Elements (`Nuclide.molar_mass`, `Element.molar_mass`):

$$M = m_a \cdot M_u, \qquad M_{\mathrm{Element}} = A_r \cdot M_u$$

mit dem Standardatomgewicht $A_r$ (CIAAW). Der Zahlenwert in g/mol weicht nur um 3,5 · 10⁻¹⁰ (relativ) von der
Atommasse in u ab. Mit `mass_number_fallback=True` gilt ohne bekannte Masse näherungsweise $M \approx A$ g/mol
(Fehler meist unter 0,1 %).

### Bindungsenergie

$$B = Z\,\Delta_{\mathrm{H}} + N\,\Delta_n - \Delta \qquad (\mathrm{mit\ der\ Atommasse\ von\ ^1H,\ nicht\ der\ Protonenmasse})$$

AME2020 nennt $B/A$ direkt; die Plots zeigen diesen Wert.

### Separationsenergien

Energie zum Abtrennen von $d_Z$ Protonen und $d_N$ Neutronen, aus den Massenexzessen
(`plotting.data.separation_energy`):

$$S = \Delta(Z - d_Z,\ A - d_Z - d_N) + d_Z\,\Delta_{\mathrm{H}} + d_N\,\Delta_n - \Delta(Z, A)$$

Also $S_n$: $(d_Z, d_N) = (0, 1)$, $S_{2n}$: $(0, 2)$, $S_p$: $(1, 0)$, $S_{2p}$: $(2, 0)$. Fehlt der Restkern in der
Datenbank, gibt es keinen Wert.

### Q-Werte

Die Q-Werte kommen aus AME2020 (Grundzustände) und werden nicht nachgerechnet. Zur Einordnung:

$$Q_\alpha = \Delta_P - \Delta_D - \Delta(^4\mathrm{He}), \qquad Q_{\beta^-} = \Delta_P - \Delta_D, \qquad Q_{EC} = \Delta_P - \Delta_D, \qquad Q_{\beta^+} = Q_{EC} - 2\,m_e c^2$$

Zerfällt ein **Isomer**, rechnet das Niveauschema mit $Q = Q_{\mathrm{Grundzustand}} + E^*$ (Anregungsenergie des Isomers).

## 4. Aktivität

Spezifische Aktivität des reinen (trägerfreien) Nuklids und molare Aktivität (`Nuclide.specific_activity`):

$$\frac{A}{m} = \frac{\lambda\,N_A}{M}, \qquad \frac{A}{n} = \lambda\,N_A$$

Beispiel Co-60: $T_{1/2}$ = 5,2711 a = 1,6634 · 10⁸ s, $\lambda$ = 4,167 · 10⁻⁹ s⁻¹, $M$ = 59,934 g/mol, also
$A/m$ = 4,187 · 10¹³ Bq/g. Bei geträgertem Material (Isotopengemisch) rechnet das jeweilige Tool mit dem Anteil des
Nuklids.

## 5. Zerfallsketten

**Effektiver Anteil** (`db.decay_modes`, Spezifikation 4.6): Vom Hauptzweig $b_H$ werden die Teilzweige $b_k$ mit
anderer Tochter abgezogen, $b_\mathrm{eff} = \max(b_H - \sum_k b_k,\ 0)$. Ist danach die Summe $S$ der effektiven Anteile
einer Quelle größer als $1 + 10^{-6}$, wird gekürzt: Gibt es genau einen Zweig mit $b_\mathrm{eff} = 1$ (NUBASE „≈ 100 %“),
wird er zu $1 - (S - 1)$, sonst wird jeder Anteil zu $b_\mathrm{eff}/S$. Beispiel Co-60m: IT 100 % und β⁻ 0,25 % ergeben
IT 99,75 %.

**Anteil über ein Nuklid** (Tab „Zerfallsreihen“, `series._fractions`): Die Nuklide werden so sortiert, dass jede Mutter
vor ihren Töchtern steht. Dann gilt, beginnend mit $f(\mathrm{Mutter}) = 1$, für jeden Hauptweg $n \to d$ mit Anteil $b$:

$f(d) \leftarrow f(d) + f(n)\cdot b \cdot s_n, \qquad s_n = \min\left(1,\ \frac{1}{\sum b}\right)$

Die Kürzung $s_n$ fängt Rundungen der Quellen ab (NUBASE: Pa-234m β⁻ ~100 % und IT 0,16 %). Wege ohne bekannten Anteil
(„vermutet“) und seltene Wege (unter 1 % oder nur aus einer anderen Quelle) zählen nicht mit.

**Linienintensitäten** gelten immer pro Zerfall des genannten Nuklids, die Verzweigung in der Kette ist nicht
eingerechnet. Für die Linie eines Folgeprodukts pro Zerfall der Mutter gilt $I \cdot f(d)$; Beispiel Tl-208 in der
Th-232-Reihe: $f \approx 0{,}36$.

**Zeitabhängige Kettenrechnung** (Bateman-Gleichungen, Gleichgewichte) gehört nicht zum Paket; das übernehmen die
Tools. Zur Erinnerung, für eine lineare Kette ohne Anfangsbestand der Töchter:

$$N_k(t) = N_1(0)\left(\prod_{i=1}^{k-1}\lambda_i\right)\sum_{j=1}^{k}\frac{e^{-\lambda_j t}}{\prod_{i \neq j}(\lambda_i - \lambda_j)}$$

## 6. Gammaspektrometrie

`nucdb.physics`, alle Energien in keV:

| Linie | Formel | gilt für |
|---|---|---|
| Single-Escape | $E - m_e c^2$ | $E > 2\,m_e c^2$ = 1 022,0 keV |
| Double-Escape | $E - 2\,m_e c^2$ | $E > 2\,m_e c^2$ |
| Compton-Kante | $E_C = E\,\dfrac{2E}{m_e c^2 + 2E}$ | Streuung um 180° |
| Rückstreupeak | $E_{\mathrm{back}} = \dfrac{E}{1 + 2E/m_e c^2}$ | |
| Vernichtung | $m_e c^2$ = 511,0 keV | je β⁺-Zerfall bis zu zwei Quanten |
| Summenpeak | $E_\Sigma = E_1 + E_2$ | Kaskade über ein gemeinsames Niveau |

Bei einer **Kaskade** endet die erste Linie auf dem Niveau, von dem die zweite startet; der Summenpeak entspricht dann
der Differenz von Start- und Endniveau: $E_\Sigma = E_{\mathrm{start},1} - E_{\mathrm{end},2}$ (Peak-Suche, Spalte
„Kaskade“, `PeakSearch.cascade`).

## 7. Bewertung in der Peak-Suche

`nucdb.peaksearch`, Tab „Peak-Suche“.

**Fenster.** Zu jeder gesuchten Energie $E_i$ mit Toleranz $t$ gehört je nach Modus das Fenster $[E_i - t, E_i + t]$
(±), $[E_i, E_i + t]$ (nur größer), $[E_i - t, E_i]$ (nur kleiner) oder ein frei gewählter Bereich. Escape-Peaks werden
gefunden, indem das Fenster um $m_e c^2$ bzw. $2\,m_e c^2$ nach oben verschoben in den Gammalinien gesucht wird.

**Bewertung eines Treffers.** Mit dem Abstand $d = E_i - E_L$ zur Linienlage $E_L$:

$$\mathrm{score} = b \cdot g \cdot w(d), \qquad w(d) = \exp\left(-\frac{d^2}{2\sigma^2}\right), \qquad \sigma = \frac{t}{2}$$

Im Bereichsmodus und bei unbegrenzter Toleranz ist $w = 1$. Die Grundbewertung $b$ hängt von der Liste ab:

| Liste | $b$ |
|---|---|
| Zerfallslinien (γ, Röntgen, α, β, e⁻) | $\min(I, 1)$ mit der Intensität $I$ pro Zerfall (Bruchteil) |
| 511 keV je β⁺-Strahler | $I/2$ (bis zu zwei Quanten pro Zerfall) |
| Prompt-γ, Aktivierungslinien (getrennte Listen) | $\sigma_\gamma / (\sigma_\gamma + 1\ \mathrm{b})$ mit dem partiellen Querschnitt $\sigma_\gamma$ |
| Intensität unbekannt | $10^{-4}$ |

Der Faktor $g$ ist 1, außer bei Escape-Peaks ($g$ = 0,05 Single, 0,02 Double, auf die Bewertung der Gammalinie) und
Sonderlinien ohne Nuklid ($b \cdot g$ = 0,5).

**Rangfolge der Nuklide.** Für jedes Nuklid zählt je gesuchtem Peak nur der beste Treffer:

$$\mathrm{erklärte\ Peaks} = \#\{\,i : \mathrm{Nuklid\ hat\ Treffer\ bei}\ E_i\,\}, \qquad \mathrm{Nuklidbewertung} = \sum_i \max_{h\ \mathrm{bei}\ E_i} \mathrm{score}(h)$$

Sortiert wird nach erklärten Peaks, dann nach Bewertung, dann nach $|d|$.

**T½-Filter mit Mutternukliden.** Mit dem Häkchen „mit Mutternukliden“ prüft der T½-Filter statt der eigenen
Halbwertszeit

$$T_{1/2}^\mathrm{nach}(X) = \max\left(T_{1/2}(X),\ \max_{M \in \mathrm{Vorfahren}(X)} T_{1/2}(M)\right)$$

über alle Nuklide, die über Zweige mit $b_\mathrm{eff} \geq 10^{-4}$ zu $X$ zerfallen. So bleibt Tl-208 (3 min) mit
Th-232 im Ergebnis, Cl-40 (1,4 min) fällt bei einer Untergrenze von 1 h weg. Die **Gegenprobe** zeigt die stärksten
weiteren Linien eines Nuklids, die nicht unter den gesuchten Peaks sind: Fehlen starke Linien im Spektrum, spricht
das gegen das Nuklid.

## 8. Niveauzuordnung der Linien

`nucdb.importers.placement` (nur lokale Datenbanken). ENSDF-Linien gehören zu genau einer Zeile der Quelle. Linien
anderer Quellen (DDEP) werden über Nuklid, Tochter und Energie einem Übergang $T$ zugeordnet:

$$|E_L - E_T| \leq \max\left(0{,}2\ \mathrm{keV},\ 3\sqrt{u_L^2 + u_T^2}\right)$$

Passen mehrere Übergänge, entscheidet eine verträgliche Intensität, $\frac{1}{2} \leq I_T / I_L \leq 2$; sonst bleibt die
Linie „mehrdeutig“ mit allen Kandidaten. Geraten wird nicht.

## 9. Niveau- und Zerfallsschema

`nucdb.levelscheme`, Tab „Niveauschema“.

- **Zerfallsschema:** Die Fütterung der Niveaus der Tochter kommt aus den β⁻-, β⁺/EC- und α-Zweigen der Mutter (mit
  Tochterniveau); Intensitäten der Übergänge und Fütterungen gelten **pro Zerfall** der Mutter (in %).
- **Einfang-Niveauschema** $X(n,\gamma)$ (EGAF): Intensitäten gelten **pro eingefangenem Neutron**. Der Einfangzustand
  liegt bei der Neutronen-Separationsenergie des entstehenden Kerns, $E_c = S_n(Z, A+1)$. Beim Einfang thermischer
  Neutronen (s-Wellen, $l = 0$) ist sein Spin $J = I \pm \frac{1}{2}$ bei der Parität des Targets mit Spin $I$.
- **Kaskaden durch eine Linie:** alle Übergänge, die in ihr Startniveau münden, und alle, die von ihrem Endniveau
  weiterführen (rekursiv).

## 10. Neutroneneinfang

### Thermischer Einfangquerschnitt aus ENDF/B-VIII.1

`nucdb.importers.endf`: σ(n,γ) bei $E_0$ = 0,0253 eV (Neutronengeschwindigkeit 2200 m/s, $E_0 = \frac{1}{2} m_n v^2$) und
0 K. Der Querschnitt ist der Untergrund aus Datei 3 (MT = 102) plus der Beitrag der aufgelösten Resonanzen aus
Datei 2, direkt bei $E_0$ ausgewertet. Wellenzahl im Schwerpunktsystem und Kanalradius (ENDF-Konventionen):

$$k = K\,\frac{A_w}{A_w + 1}\sqrt{E}, \qquad K = 2{,}196\,807 \cdot 10^{-3}\ \mathrm{(10^{-12}\,cm)^{-1}\,eV^{-1/2}}, \qquad a = 0{,}123\,A_w^{1/3} + 0{,}08$$

mit dem Massenverhältnis $A_w$ (Masse des Targets / Neutronenmasse) und $\rho = k\,a$.

**Breit-Wigner (SLBW/MLBW, LRF = 1, 2):** Einfang ist die Summe der Resonanzterme

$$\sigma_\gamma(E) = \sum_r \frac{\pi}{k^2}\,g_J\,\frac{\Gamma_n(E)\,\Gamma_\gamma}{(E - E_r')^2 + \Gamma^2/4}, \qquad g_J = \frac{2J + 1}{2\,(2I + 1)}$$

$$\Gamma_n(E) = \Gamma_n\,\frac{P_l(\rho)}{P_l(\rho_r)}, \qquad E_r' = E_r + \frac{S_l(\rho_r) - S_l(\rho)}{2\,P_l(\rho_r)}\,\Gamma_n$$

mit Durchdringungsfaktor $P_l$ und Verschiebung $S_l$ der harten Kugel (für $l = 0$: $P_0 = \rho$, $S_0 = 0$).

**Reich-Moore und R-Matrix Limited (LRF = 3, 7):** je Spingruppe $J$ mit den Kanälen $c$

$$X_{cc'} = \sum_r \frac{\beta_{rc}\,\beta_{rc'}}{E_r - E - i\,\Gamma_{\gamma,r}/2}, \qquad U = 2\,(1 - iX)^{-1} - 1, \qquad \sigma_\gamma = \frac{\pi}{k^2}\sum_J g_J \sum_{c\ \in\ \mathrm{Eingang}} \left(1 - \sum_{c'} |U_{cc'}|^2\right)$$

mit $\beta_{rc} = \pm\sqrt{\Gamma_{rc}(E)/2}$. Einfang ist also die Absorption in den eliminierten γ-Kanal. Näherung: Breiten
geladener Austrittskanäle (n,p), (n,α) gelten als energieunabhängig. Für die geprüften Nuklide stimmen die Werte auf
wenige Promille mit den veröffentlichten ENDF/B-VIII.1-Werten überein.

### Prompt-Gammas und Aktivierung

- **Partieller Querschnitt** $\sigma_\gamma$ einer Prompt-Linie (PGAA-XLS, EGAF): Querschnitt für die Emission dieses
  Quants pro Atom des **Elements** in natürlicher Zusammensetzung.
- **Intensität pro Einfang** (EGAF, `per_capture`): Anzahl Quanten der Linie je eingefangenem Neutron im Isotop.
- **k0-Faktor** (Komparator H, 2223 keV): $k_0 = \dfrac{M_c\,\theta\,\sigma_\gamma}{M\,\theta_c\,\sigma_{\gamma,c}}$ mit
  Molmasse $M$, Isotopenhäufigkeit $\theta$; Index $c$ = Komparator. EGAF nennt keinen k0; steht dieselbe Linie in der
  Excel-Liste, wird ihr k0 übernommen (`k0_source: PGAA-XLS`).
- **Westcott-Faktor** $g_W$: Abweichung vom $1/v$-Verhalten; im thermischen Neutronenspektrum gilt
  $\bar\sigma = g_W\,\sigma_0$ mit $\sigma_0$ bei 2200 m/s.

## 11. Plots

`nucdb.plotting`, Tab „Plots“, `nucdb plot`.

**Ausgleichsgerade** (kleinste Quadrate, `plotting.data.linear_fit`) in den geplotteten Koordinaten, also mit
$X = \mathrm{lg}\,x$ bzw. $Y = \mathrm{lg}\,y$ bei logarithmischer Achse:

$$m = \frac{S_{xy}}{S_{xx}}, \qquad c = \bar y - m\,\bar x, \qquad R^2 = \frac{S_{xy}^2}{S_{xx}\,S_{yy}}$$

$$S_{xx} = \sum_i (x_i - \bar x)^2, \qquad S_{xy} = \sum_i (x_i - \bar x)(y_i - \bar y), \qquad S_{yy} = \sum_i (y_i - \bar y)^2$$

**Geiger-Nuttall-Regel** (Vorlagen): Für α-Strahler hängt die partielle α-Halbwertszeit näherungsweise linear von
$Z/\sqrt{Q_\alpha}$ ab (Gamow-Faktor des Tunnelns durch den Coulombwall):

$$\mathrm{lg}\,T_{1/2,\alpha} \approx a\,\frac{Z}{\sqrt{Q_\alpha}} + b$$

Je Element reicht $1/\sqrt{Q_\alpha}$ (Vorlage „Geiger-Nuttall“, nur gerade-gerade Kerne mit $Z \geq 52$).

**Eigene Größen** (Formeln) rechnen mit den Größen der Liste, z. B. `ln2 / half_life_s`; erlaubte Funktionen und
Schreibweise stehen im Handbuch, Abschnitt 5.

## 12. Einheiten und Zahlen

- Umrechnung über feste Faktoren zur Basiseinheit (`units.convert`): Zeit s, Energie keV, Masse u, Querschnitt b,
  Anteil 1, Zerfallskonstante 1/s, spezifische Aktivität Bq/g. 1 a = 365,2422 d.
- Unsicherheiten in Klammern beziehen sich auf die letzten Stellen: 5,2711(8) a = (5,2711 ± 0,0008) a.
- Eingaben verstehen Dezimalpunkt und -komma (`609,3`, `1e6 a`, `2,5 h`); die Anzeige folgt der Sprache der
  Oberfläche.
