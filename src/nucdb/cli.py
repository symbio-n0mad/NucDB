"""Kommandozeile ``nucdb``.

Beispiele::

    nucdb info
    nucdb sources                    # Quellen ein- und ausschalten: --disable NAME, --enable NAME, --enable-all
    nucdb show 60Co --unit a
    nucdb element U                  # Atomgewicht, Molmasse, natürliche Isotope
    nucdb find 609.3 --tol 1.5
    nucdb find 2223.2 --prompt
    nucdb chain Rn-222
    nucdb plot ba -o ba.png          # Plots: Vorlage oder --x/--y, Bild (nucdb[plot]) oder Daten (.csv/.dat)
    nucdb plot --x a --y mass_excess_mev --color decay -o me.dat
    nucdb plot --x 'z/sqrt(q_alpha_mev)' --y half_life_alpha_s --logy --where 'a % 2 == 0' -o gn.png
    nucdb formula add gn 'z/sqrt(q_alpha_mev)' --unit 'MeV^-1/2'   # eigene Größe, danach --x gn
    nucdb convert "5,27 a" d
    nucdb validate [ORDNER]
    nucdb build-base ORDNER          # Pflege: Grundgerüst erzeugen/auffrischen
    nucdb manifest ORDNER            # Pflege: Prüfsummen aktualisieren
    nucdb import amdc2020 ORDNER --src db-source/amdc2020 [--download]
    nucdb build src/nucdb/data --src db-source [--download]   # alles neu aufbauen (+ curation/)
    nucdb editor                     # Editor-Oberfläche (nucdb[gui])
"""

from __future__ import annotations

import argparse
import builtins
import os
import re
import sys

from . import SCHEMA_VERSION, __version__, units
from .gui import i18n  # nur Standardbibliothek; Qt lädt erst i18n.install() im Editor
from .db import NucDB, UnknownNuclideError
from .names import NuclideNameError

#: wie nucdb.plotting.CONNECT (hier ohne Import, damit die Hilfe schnell bleibt; ein Test prüft die Gleichheit)
CONNECT_CHOICES = ("z", "n", "a", "magic", "stable", "z_minus_n", "n_minus_z", "n_over_z")


def print(*args, **kw) -> None:  # noqa: A001 - Ausgaben in der gewählten Sprache (--lang, NUCDB_LANG)
    if i18n.language() == "de":
        builtins.print(*args, **kw)
    else:
        builtins.print(*(_translate(a) if isinstance(a, str) else a for a in args), **kw)


_COLUMNS = re.compile(r"(\s{2,})")


def _translate(text: str) -> str:
    """Ganze Zeile übersetzen; sonst Spalte für Spalte (durch zwei oder mehr Leerzeichen getrennt, Tabellenausgaben)."""
    return "\n".join(_translate_line(line) for line in text.split("\n"))


def _translate_line(line: str) -> str:
    """Tabellenzeilen zuerst Spalte für Spalte: allgemeine Muster („{} aus {}“) träfen sonst die ganze Zeile
    und übersetzten nur ein Wort."""
    if not _COLUMNS.search(line.strip()):
        return i18n.tr(line)
    if (t := i18n.exact(line)) is not None:
        return t
    cols = _translate_columns(line)
    return cols if cols != line else i18n.tr(line)


def _translate_columns(line: str) -> str:
    out = []
    for part in _COLUMNS.split(line):
        if not part.strip() or _COLUMNS.fullmatch(part):
            out.append(part)
        elif (t := i18n.tr(part)) != part or part[0] + part[-1] not in ("[]", "()"):
            out.append(t)
        else:
            out.append(part[0] + i18n.tr(part[1:-1]) + part[-1])
    return "".join(out)


def _open(args) -> NucDB:
    db = NucDB(args.db, overlay=not args.no_overlay, sources="all" if args.all_sources else "selected")
    if db.disabled_sources:                     # auf stderr, damit Ausgaben weiterverarbeitet werden können
        print(f"Hinweis: abgeschaltete Quellen: {', '.join(db.disabled_sources)} (nucdb sources)", file=sys.stderr)
    return db


def cmd_info(args) -> int:
    db = _open(args)
    rows = [("Datenbank:", str(db.location)),
            ("Schema:", f"{db.schema_version} " + i18n.tr(f"(Bibliothek {SCHEMA_VERSION})")),
            ("Datenstand:", str(db.data_version)),
            ("Ergänzungs-DB:", str(db.overlay_location or "—")),
            ("Nuklide:", str(len(db.nuclides())))]
    if db.local_info:
        rows.insert(3, ("Selbst geladen:", ", ".join(db.local_info.get("sources") or []) + "  "
                        + i18n.tr(f"(Grundlage {db.local_info.get('base')}, Datenstand "
                                  f"{db.local_info.get('base_data_version')})")
                        + ("  " + i18n.tr("VERALTET: nucdb local rebuild") if db.local_info["stale"] else "")))
    labels = [i18n.tr(label) for label, _v in rows]
    width = max(16, max(len(x) for x in labels) + 1)       # Spalte nach der Übersetzung ausrichten
    for label, (_l, value) in zip(labels, rows):
        print(label.ljust(width) + value)
    print("Quellen:")
    for s in db.sources().values():
        flag = ("" if s.redistributable else "  [nicht weitergebbar]") \
            + ("  [abgeschaltet]" if s.key in db.disabled_sources else "")
        print(f"  {s.key:16s} {s.citation}{flag}")
    return 0


def cmd_sources(args) -> int:
    """Quellen anzeigen, ein- und ausschalten; die Einstellung gilt für alle Tools."""
    from . import selection
    db = NucDB(args.db, overlay=False, sources="all")
    keys = {k.lower(): k for k in db.sources()}
    stored = {k.lower(): k for k in selection.load_disabled()}
    enable, disable = [], []
    for wanted, known, out in ((args.enable, stored | keys, enable), (args.disable, keys, disable)):
        for name in wanted or ():
            if name.lower() not in known:
                print(f"Fehler: unbekannte Quelle {name}; vorhanden: {', '.join(db.sources())}", file=sys.stderr)
                return 2
            out.append(known[name.lower()])
    if both := set(enable) & set(disable):
        print(f"Fehler: {', '.join(sorted(both))} soll zugleich ein- und ausgeschaltet werden", file=sys.stderr)
        return 2
    if fixed := [k for k in disable if k in selection.ALWAYS_ON]:
        print(f"Fehler: {', '.join(fixed)} gehört zu den Grundlagen und lässt sich nicht abschalten", file=sys.stderr)
        return 2
    if enable or disable or args.enable_all:
        before = frozenset() if args.enable_all else selection.load_disabled()
        selection.save_disabled((before - set(enable)) | set(disable))
    disabled = selection.load_disabled()
    index = selection.SourceIndex(db.location)
    for key, src in db.sources().items():
        if key in selection.ALWAYS_ON:
            print(f"{i18n.tr('immer an').strip() + ' ':10s}{key:16s}  {i18n.tr(src.get('title') or '')}")
            continue
        effects = index.effects(key, disabled)
        off = key in disabled
        print(f"{i18n.tr('aus' if off else 'an').strip() + ' ':10s}{key:16s}  {i18n.tr(src.get('title') or '')}")
        if src.get("retrieved_at") or src.get("source_date"):
            print(f"{'':10s}" + i18n.tr("Stand") + ": " + ", ".join(
                [i18n.tr(f"abgerufen {src.get('retrieved_at')}")] * bool(src.get("retrieved_at"))
                + [i18n.tr(f"bei der Herausgeberin {src.get('source_date')}")] * bool(src.get("source_date"))))
        print(f"{'':10s}" + i18n.tr("liefert") + ": "
              + (", ".join(i18n.tr(f"{e.label} ({e.total})") for e in effects) or i18n.tr("derzeit nichts")))
        if off:
            for e in effects:
                print(f"{'':10s}ohne sie: {e.text}")
            if selection.breaks_chains(effects):
                print(f"{'':10s}ACHTUNG: Zerfallsketten können an Nukliden ohne Zerfallsdaten abbrechen")
    print(f"Einstellung für alle Tools: {selection.selection_path()}")
    return 0


def cmd_show(args) -> int:
    # Einheiten vorher prüfen, damit bei einem Fehler keine halbe Ausgabe entsteht
    if args.unit != "auto":
        units.lookup(args.unit, "time")
    units.lookup(args.lambda_unit, "decay_constant")
    units.lookup(args.activity_unit, "specific_activity")
    db = _open(args)
    n = db.nuclide(args.nuclide)
    print(f"{n.name}  Z={n.z} N={n.n} A={n.a}" + (f" Isomer {n.isomer}" if n.isomer else "")
          + ("  [eigener Eintrag]" if n.user else ""))
    print(f"  Halbwertszeit: {n.format_half_life(args.unit)}")
    if n.decay_source:
        print(f"  Zerfallsdaten: {n.decay_source}")
    if n.decay_source == "DDEP" and n.fields.get("ddep_citation"):
        print(f"  Zitat DDEP:    {n.fields['ddep_citation']}")
    lam = n.decay_constant()
    if lam:
        print(f"  Zerfallskonst.: {units.format_quantity(lam, args.lambda_unit, kind='decay_constant')}")
    mm = n.molar_mass()
    if mm is not None:
        print(f"  Molmasse:       {units.format_quantity(mm, 'g/mol', n.molar_mass_unc(), digits=10)}")
        sa = n.specific_activity()
        if sa:
            print(f"  Spez. Aktivität: {units.format_quantity(sa, args.activity_unit)} (reines Nuklid)")
    for q in n.quantities:
        if q == "half_life_s":
            continue
        for v in n.values(q):
            mark = "*" if v.preferred else " "
            unc = f"± {v.unc:.6g}" if v.unc is not None else ""
            flag = f" ({v.flag})" if v.flag else ""
            print(f"  {mark} {q:32s} {v.value!s:>16} {unc:14s}{flag} [{v.source}]")
    for m in db.decay_modes(n.name):
        b = "?" if m.branching is None else f"{m.branching:.6g}"
        print(f"  Zerfall {m.mode or '?':6s} → {m.daughter or '—':10s} Anteil {b}  [{m.source}]")
        if m.normalized and m.effective_branching is not None:
            print(f"    effektiv {m.effective_branching:.6g} (gekürzt, Summe {m.branching_sum:.6g})")
    for kind in ("gamma", "alpha", "beta", "electron"):
        lines = db.emissions(kind, n.name, min_intensity=args.min_intensity)
        if lines:
            print(f"  {kind}:")
            for x in lines:
                it = "—" if x.intensity is None else f"{100 * x.intensity:.4g} %"
                extra = x.fields.get("radiation") or x.fields.get("type") or ""
                print(f"    {x.energy_kev:12.4f} keV  {it:>12s}  {extra}  [{x.source}]")
    return 0


def cmd_element(args) -> int:
    db = _open(args)
    key = args.element.strip()
    el = db.element(int(key) if key.isdigit() else key)
    print(f"{el.symbol}  {el.name_de} / {el.name_en}  Z={el.z}")
    if el.atomic_weight is None:
        print("  Atomgewicht:    — (kein Standardatomgewicht, keine stabilen Isotope; "
              "Molmasse des einzelnen Nuklids verwenden)")
    else:
        text = i18n.tr(f"  Angabe: {el.get('atomic_weight_text')}") if el.get("atomic_weight_text") else ""
        unc = f" ± {el.atomic_weight_unc:g}" if el.atomic_weight_unc is not None else ""
        print(f"  Atomgewicht:    {el.atomic_weight}{unc}  ({el.get('atomic_weight_source', '?')}){text}")
        if el.atomic_weight_interval:
            lo, hi = el.atomic_weight_interval
            print(f"  Intervall:      {lo:g} … {hi:g} (natürliche Schwankung)")
        if el.get("atomic_weight_notes"):
            print(f"  Fußnoten CIAAW: {el.get('atomic_weight_notes')}")
        print(f"  Molmasse:       {el.molar_mass():.8g} g/mol")
    iso = [n for n in db.nuclides(z=el.z) if n.value("abundance_percent") is not None]
    if iso:
        print("  Natürliche Isotope:")
        for n in iso:
            mm = n.molar_mass()
            print(f"    {n.name:10s} {n.value('abundance_percent'):>10g} %   "
                  f"M = {'?' if mm is None else f'{mm:.9g}'} g/mol")
    return 0


def cmd_find(args) -> int:
    if not args.energy > 0:
        raise ValueError(f"Energie muss größer als 0 keV sein, nicht {args.energy:g}")
    if args.tol < 0:
        raise ValueError(f"Toleranz muss ≥ 0 sein, nicht {args.tol:g}")
    db = _open(args)
    if args.prompt and args.min_intensity is not None:
        print("Hinweis: --min-intensity gilt nicht für --prompt (Prompt-Linien haben Querschnitte, keine Intensität)",
              file=sys.stderr)
    if args.prompt:
        matches = db.find_prompt_gammas(args.energy, args.tol)
    else:
        matches = db.find_gammas(args.energy, args.tol, min_intensity=args.min_intensity)
    if not matches:
        print("Keine Treffer.")
        return 1
    for m in matches:
        line = m.line
        who = getattr(line, "nuclide", None) or getattr(line, "target", None) or getattr(line, "origin", None) \
            or getattr(line, "kind", "")
        it = getattr(line, "intensity", None)
        it_s = "" if it is None else f"{100 * it:.4g} %"
        if m.kind == "prompt":
            sig = line.sigma_partial_b
            it_s = (f"→ {line.product or '?':8s} " + ("" if sig is None else f"σγ {sig:.4g} b ") + f"({line.source}"
                    + (", " + i18n.tr("primär") + ")" if line.fields.get("primary") else ")"))
        print(f"{m.energy_kev:12.4f} keV  Δ={m.delta_kev:+8.3f}  {m.kind:14s} {who!s:12s} {it_s}")
    return 0


LEVELS_HOWTO = ("Niveaudaten gibt es nur in lokalen Datenbanken. Holen und einbauen:\n"
                "  nucdb fetch levels --out db-source/levels\n"
                "  nucdb build db-local --src db-source --local    (oder: nucdb import levels db-local --src db-source/levels)\n"
                "Dann mit --db db-local aufrufen.")


def cmd_levels(args) -> int:
    db = _open(args)
    if not db.has_levels():
        print(f"Keine Niveaudaten in {db.location}.\n{LEVELS_HOWTO}", file=sys.stderr)
        return 1
    levels = [x for x in db.levels(args.nuclide) if args.max_energy is None or x.energy_kev <= args.max_energy]
    gammas = db.level_gammas(args.nuclide)
    if args.csv:
        import csv
        w = csv.writer(sys.stdout, lineterminator="\n")
        if args.gammas:
            w.writerow(["start_index", "start_level_kev", "end_index", "end_level_kev", "energy_kev",
                        "energy_kev_unc", "relative_intensity", "multipolarity", "conversion_coeff"])
            keep = {x.index for x in levels}
            for g in gammas:
                if g.start_index in keep:
                    w.writerow([g.start_index, _csv_num(g.start_level_kev), g.end_index, _csv_num(g.end_level_kev),
                                _csv_num(g.energy_kev), _csv_num(g.energy_kev_unc), _csv_num(g.relative_intensity),
                                g.multipolarity or "", _csv_num(g.conversion_coeff)])
        else:
            w.writerow(["index", "energy_kev", "energy_shift", "energy_kev_unc", "jp", "half_life_s", "stable",
                        "state"])
            for x in levels:
                w.writerow([x.index, _csv_num(x.energy_kev), x.energy_shift or "", _csv_num(x.energy_kev_unc),
                            x.jp or "", _csv_num(x.half_life_s), "1" if x.stable else "", x.state or ""])
        return 0
    by_start: dict[int, list] = {}
    for g in gammas:
        by_start.setdefault(g.start_index, []).append(g)
    every = db.levels(args.nuclide)
    nuc = every[0].nuclide if every else args.nuclide
    print(f"{nuc}: {len(every)} Niveaus, {len(gammas)} Gammaübergänge (Quelle "
          f"{every[0].source if every else '–'})")
    if every and not levels:
        print("Kein Niveau im gewählten Bereich (--max-energy).")
    for x in levels:
        hl = ("stabil" if x.stable else units.format_time(x.half_life_s, "auto", x.half_life_s_unc)
              if x.half_life_s is not None else x.fields.get("half_life_text", ""))
        if x.half_life_flag and not x.stable:
            hl = f"{x.half_life_flag} {hl}"
        state = f"  = {x.state}" if x.state and x.energy_kev else ""
        print(f"  {x.energy_text:>12s} keV  {x.jp or '':10s} {hl}{state}")
        if args.gammas:
            for g in by_start.get(x.index, []):
                ri = "" if g.relative_intensity is None else f"  I_rel {g.relative_intensity:g}"
                print(f"      γ {g.energy_kev:g} keV → {_g_or(g.end_level_kev)} keV{ri}  {g.multipolarity or ''}")
    return 0


def _g_or(x) -> str:
    return "?" if x is None else f"{x:g}"


def cmd_fetch(args) -> int:
    if args.what == "egaf":
        from .importers import egaf
        d = egaf.data_dir()
        if d is None:
            print("EGAF kommt mit dem Python-Paket pyEGAF (Daten als JSON, rund 115 MB):\n"
                  "  pip install pyEGAF\n"
                  "danach: nucdb build db-local --src db-source --local")
            return 1
        print(f"EGAF vorhanden: {d} ({len(list(d.glob('j_EGAF_*.json')))} Dateien); "
              "nucdb build db-local --src db-source --local baut sie ein")
        return 0
    from .importers import levels_fetch
    return 1 if levels_fetch.fetch(args.out, args.db, workers=args.workers) else 0


def cmd_chain(args) -> int:
    db = _open(args)
    if args.all_paths:
        return _chain_all_paths(db, args)
    ch = db.chain(args.nuclide)
    if args.csv:
        import csv
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(["parent", "mode", "daughter", "branching", "effective_branching", "q_value_kev", "source",
                    "normalized"])
        for e in ch.edges:
            w.writerow([e.parent, e.mode or "", e.daughter or "", _csv_num(e.branching),
                        _csv_num(e.effective_branching), _csv_num(e.q_value_kev), e.source,
                        "1" if e.normalized else ""])
        return 0
    for name in ch.nuclides:
        n = db.nuclide(name)
        print(f"{name:12s} {n.format_half_life()}")
        for e in ch.daughters(name):
            b = "?" if e.branching is None else f"{e.branching:.6g}"
            print(f"    → {e.daughter or '(Spaltung)':12s} {e.mode or '?':6s} {b}")
    for u in ch.unknown:
        print(f"FEHLER: Tochter {u} fehlt in der Datenbank")
    for o in ch.open_ends:
        print(f"Hinweis: {o} ist instabil, Zerfall unbekannt")
    return 0


def _csv_num(x) -> str:
    return "" if x is None else f"{x:.10g}"


def _chain_all_paths(db, args) -> int:
    """Kette mit Haupt-, seltenen und vermuteten Wegen (wie im Tab „Zerfallsreihen“)."""
    from . import series
    v = series.build(db, args.nuclide)
    if args.csv:
        import csv
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(["parent", "mode", "daughter", "branching", "tier", "followed", "marker", "very_rare",
                    "q_value_kev", "source", "fraction_of_root"])
        for b in v.branches:
            w.writerow([b.parent, b.mode or "", b.daughter or "", _csv_num(b.branching), b.tier,
                        int(b.followed), b.marker or "", int(b.very_rare), _csv_num(b.q_value_kev), b.source,
                        _csv_num(v.fractions.get(b.parent)) if v.tier_of.get(b.parent) == series.MAIN else ""])
        return 0
    head = v.info.label + f" ({v.info.a_text})" if v.info else f"Kette ab {v.root}"
    print(f"{head}: {len(v.members())} Nuklide über Hauptwege, Endprodukte {', '.join(v.ends()) or '—'}")
    for name in v.nuclides:
        n = db.nuclide(name)
        tier = v.tier_of[name]
        frac = series.format_fraction(v.fractions[name]) if tier == series.MAIN and v.fractions[name] else ""
        mark = "" if tier == series.MAIN else f"  [{series.TIER_TEXT[tier]}]"
        print(f"{name:12s} {n.format_half_life():22s} {frac:>12s}{mark}")
        for b in v.out(name):
            extra = [i18n.tr(series.TIER_TEXT[b.tier])] if b.tier != series.MAIN else []
            if b.marker:
                extra.append(i18n.tr(f"{series.MARKER_TEXT[b.marker]}, nicht weiterverfolgt"))
            print(f"    → {b.target_text:12s} {series.mode_text(b.mode):10s} {b.branching_text():24s} "
                  f"[{b.source}]" + (f"  ({'; '.join(extra)})" if extra else ""))
    for n, why in v.open_ends.items():
        print(f"Hinweis: {n}: {why}")
    for u in v.unknown:
        print(f"FEHLER: Tochter {u} fehlt in der Datenbank")
    return 0


def cmd_plot(args) -> int:
    from .plotting import (CONNECT, DECAY_FILTERS, EVEN_ODD, FITS, FUNCTIONS, PRESETS, STATES, PlotSpec, PlotStore,
                           collect, fields, formula_errors, parse_range, write_table)
    db = _open(args)
    store = PlotStore()
    if store.error:
        print(f"Warnung: {store.error}", file=sys.stderr)
    if args.list:
        print("Vorlagen:")
        for p in PRESETS.values():
            print(f"  {p.key:16s}  {p.label}")
        for p in store.presets.values():
            print(f"  {p.key:16s}  {p.label}  [eigene]")
        print("Größen (--x, --y, --color; auch Ausdrücke wie 'z/sqrt(q_alpha_mev)'):")
        for f in fields(db, store.formulas).values():
            extra = "  [Kategorie]" if f.categorical else f"  [= {f.formula}]" if f.formula else ""
            print(f"  {f.key:32s}  {f.title}{extra}")
        for key, err in formula_errors(db, store.formulas).items():
            print(f"  {key:32s} UNGÜLTIG: {err}")
        print(i18n.tr("Funktionen in Ausdrücken: ") + ", ".join(FUNCTIONS))
        print(i18n.tr("Zustände (--states): ") + ", ".join(STATES))
        print("Zerfallsart (--decay): " + ", ".join(DECAY_FILTERS) + "  (auch alpha, b-, b+, ec, sf)")
        print("Gerade/ungerade (--parity): " + ", ".join(f"{k} = {i18n.tr(v)}" for k, v in EVEN_ODD.items()))
        print("Verbinden (--connect): " + ", ".join(f"{k} = {i18n.tr(v)}" for k, v in CONNECT.items()))
        print("Ausgleichsgerade (--fit): " + ", ".join(f"{k} = {i18n.tr(v)}" for k, v in FITS.items()))
        return 0
    if not args.output:
        print("Fehler: Zieldatei fehlt (-o bild.png oder -o daten.csv)", file=sys.stderr)
        return 2
    if args.preset:
        preset = PRESETS.get(args.preset) or store.presets.get(args.preset)
        if preset is None:
            print(f"Fehler: unbekannte Vorlage {args.preset} (nucdb plot --list)", file=sys.stderr)
            return 2
        spec = preset.spec
    elif args.x and (args.y or args.kind == "hist"):
        spec = PlotSpec(args.x, args.y or args.x)
    else:
        print("Fehler: Vorlage oder --x und --y angeben (Histogramm: --kind hist --x …; nucdb plot --list)",
              file=sys.stderr)
        return 2
    kw = {k: getattr(args, k) for k in ("x", "y", "kind", "states") if getattr(args, k)}
    if args.color is not None:
        kw["color"] = None if args.color in ("", "-", "none") else args.color
    for k in ("logx", "logy", "logc", "magic"):
        if getattr(args, k):
            kw[k] = True
    if args.stable is not None:
        kw["stable"] = {"ja": True, "yes": True, "nein": False, "no": False}[args.stable]
    try:
        if args.decay is not None:
            kw["decay"] = _DECAY_ALIASES.get(args.decay.lower(), args.decay) if args.decay not in ("", "none") else None
        if args.bins is not None:
            kw["bins"] = args.bins or None
        if args.where is not None:
            kw["where"] = args.where or None
        for k in ("parity", "connect", "fit"):
            if getattr(args, k) is not None:
                kw[k] = None if getattr(args, k) in ("", "none") else getattr(args, k)
        for k in ("z", "n", "a"):
            if getattr(args, f"{k}_range") is not None:
                kw[f"{k}_range"] = parse_range(getattr(args, f"{k}_range"))
    except ValueError as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 2
    if args.title is not None:
        kw["title"] = args.title
    elif kw:
        kw["title"] = ""
    try:
        data = collect(db, spec.with_(**kw), store.formulas)
    except (KeyError, ValueError) as e:
        print(f"Fehler: {e.args[0]}", file=sys.stderr)
        return 2
    out = args.output
    if os.path.exists(out) and not args.force:
        print(f"Fehler: {out} gibt es schon (überschreiben mit --force)", file=sys.stderr)
        return 2
    fmt = out.rsplit(".", 1)[-1].lower() if "." in out else ""
    if fmt in ("csv", "dat", "txt"):
        write_table(data, out)
    else:
        try:
            from .plotting.render import save_figure
        except ImportError:
            from .install import install_hint
            print(f"Fehler: Bilder brauchen matplotlib ({install_hint('plot')}); "
                  "Daten gehen ohne: -o datei.csv oder .dat", file=sys.stderr)
            return 2
        save_figure(data, out, size=(args.width, args.height), dpi=args.dpi, theme="dark" if args.dark else "light")
    print(i18n.tr(f"{out}: {len(data)} Nuklide") + (i18n.tr(f" ({data.skipped} ohne Wert ausgelassen)") if data.skipped else ""))
    for f in data.fits:
        print(f"Ausgleichsgerade{' ' + f.label if f.label else ''}: {f.formula()}")
    return 0


_DECAY_ALIASES = {"a": "α", "alpha": "α", "b-": "β⁻", "beta-": "β⁻", "b+": "β⁺/EC", "beta+": "β⁺/EC",
                  "ec": "β⁺/EC", "b+/ec": "β⁺/EC", "sf": "SF", "it": "IT", "other": "andere"}


def cmd_formula(args) -> int:
    """Eigene Plot-Größen (Formeln) auflisten, anlegen, löschen."""
    from .plotting import Formula, PlotStore, formula_errors
    store = PlotStore()
    if store.error:
        print(f"Fehler: {store.error}", file=sys.stderr)
        return 2
    if args.action == "list":
        errors = formula_errors(_open(args), store.formulas) if store.formulas else {}
        if not store.formulas:
            print(f"Keine eigenen Größen ({store.path})")
        for f in store.formulas:
            unit = f" [{f.unit}]" if f.unit else ""
            print(f"{f.key} = {f.expr}{unit}" + (f"  – {f.label}" if f.label else "")
                  + (f"  UNGÜLTIG: {errors[f.key]}" if f.key in errors else ""))
        return 0
    if not args.key:
        print("Fehler: Name fehlt", file=sys.stderr)
        return 2
    if args.action == "remove":
        if not store.remove_formula(args.key):
            print(f"Fehler: keine eigene Größe {args.key}", file=sys.stderr)
            return 2
        store.save()
        print(f"{args.key} gelöscht")
        return 0
    if not args.expr:
        print("Fehler: Ausdruck fehlt: nucdb formula add NAME 'AUSDRUCK'", file=sys.stderr)
        return 2
    new = Formula(args.key, args.expr, args.label or "", args.unit or "", args.log)
    others = [f for f in store.formulas if f.key != args.key]
    err = formula_errors(_open(args), [*others, new]).get(args.key)
    if err:
        print(f"Fehler: {err}", file=sys.stderr)
        return 2
    store.set_formula(new)
    store.save()
    print(f"{args.key} = {args.expr} gespeichert ({store.path})")
    return 0


def cmd_convert(args) -> int:
    if args.to.strip().startswith(("1/", "/")) or "^-1" in args.to or "⁻¹" in args.to:
        t = units.parse_quantity(args.value, "half_life")
        lam, ulam = units.half_life_to_lambda(t.value, t.unc)
        print(units.format_quantity(lam, args.to, ulam, kind="decay_constant", digits=args.digits))
        return 0
    try:
        kind, _ = units.lookup(args.to)
    except units.UnitError as e:
        print("Fehler: " + i18n.tr(str(e)), file=sys.stderr)
        return 2
    q = units.parse_quantity(args.value, "half_life" if kind == "time" else kind)
    print(units.format_quantity(q.value, args.to, q.unc, kind=kind, digits=args.digits))
    return 0


def cmd_validate(args) -> int:
    from .locate import find_database
    from .validate import validate
    root = find_database(args.path or args.db)
    issues = validate(root, overlay=args.overlay, distributable=args.distributable, details=args.details)
    for i in issues:
        print(str(i).replace(i.message, i18n.tr(i.message)) if i.message else str(i))
    errors = sum(1 for i in issues if i.level == "error")
    print(f"{root}: {errors} Fehler, {len(issues) - errors} Warnungen")
    return 1 if errors else 0


def cmd_build_base(args) -> int:
    from .maintenance import create_base
    root = create_base(args.path, data_version=args.data_version)
    print(f"Grundgerüst geschrieben: {root}")
    return 0


IMPORTERS = {"amdc2020": "nucdb.importers.amdc2020", "ddep": "nucdb.importers.ddep",
             "livechart": "nucdb.importers.livechart", "pgaa": "nucdb.importers.pgaa_xls",
             "endf": "nucdb.importers.endf", "ciaaw": "nucdb.importers.ciaaw",
             "placement": "nucdb.importers.placement", "levels": "nucdb.importers.levels",
             "egaf": "nucdb.importers.egaf"}


def cmd_import(args) -> int:
    from .maintenance import import_step, update_manifest
    try:
        res = import_step(args.path, args.source, args.src, download=args.download)
    except ValueError as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 2
    update_manifest(args.path, data_version=args.data_version)
    print(res["summary"])
    return 0


def cmd_build(args) -> int:
    from .maintenance import build_all
    from pathlib import Path
    from .curation import default_curation_dir
    cur = Path(args.curation) if args.curation else default_curation_dir()
    build_all(args.path, args.src, data_version=args.data_version, download=args.download, local=args.local,
              curation=None if args.no_curation else cur)
    print(f"Datenbank aufgebaut: {args.path}")
    return 0


def cmd_editor(args) -> int:
    try:
        from .gui.app import main as gui_main
    except ImportError as e:  # PySide6 fehlt
        from .install import install_hint
        print(f"Der Editor braucht PySide6 ({e}). Nachinstallieren:\n  {install_hint('gui')}", file=sys.stderr)
        return 2
    if args.all_sources:
        print("Fehler: Im Editor werden Quellen im Tab „Quellen“ umgeschaltet, --all-sources gilt dort nicht",
              file=sys.stderr)
        return 2
    argv = ([args.db] if args.db else []) + (["--curation", args.curation] if args.curation else [])
    argv += ["--lang", args.lang] if args.lang else []
    return gui_main(argv + (["--no-overlay"] if args.no_overlay else []))


def cmd_ddep_check(args) -> int:
    """DDEP-Zwischenspeicher mit dem LNHB vergleichen, auf Wunsch neu laden (das LNHB bittet um aktuelle Daten)."""
    from pathlib import Path

    from .importers import ddep
    src = Path(args.src)
    try:
        res = ddep.check_updates(src)
    except OSError as e:
        print(f"LNHB nicht erreichbar: {e}", file=sys.stderr)
        return 2
    _print_ddep_check(res, f" ({src})")
    if not res["archive"]:
        print(f"  {ddep.ARCHIVE} oder {ddep.ddep_beta.ARCHIVE} fehlt")
    if res["up_to_date"]:
        print("Aktuell.")
        return 0
    if not args.update:
        print("Nicht aktuell: mit --update neu laden, danach die lokale Datenbank neu bauen "
              "(nucdb build db-local --src db-source --local).")
        return 1
    written = ddep.update(src)
    print("Neu geladen: " + (", ".join(p.name for p in written) or "nichts (Dateien unverändert)"))
    return 0


def _accepted(s, yes: bool) -> bool:
    """Bedingungen zeigen; angenommen mit --yes oder durch Bestätigung im Terminal."""
    print(f"{s.key}: {i18n.tr(s.title)}\n")
    print(i18n.tr("Bedingungen") + ":\n  " + i18n.tr(s.terms) + "\n")
    if s.hint:
        print(i18n.tr(s.hint) + "\n")
    if yes:
        return True
    if not sys.stdin.isatty():
        print("Fehler: Bedingungen mit --yes annehmen", file=sys.stderr)
        return False
    answer = input(i18n.tr("Bedingungen annehmen und laden? [j/N] ")).strip().lower()
    return answer in ("j", "ja", "y", "yes")


def cmd_local(args) -> int:
    """Nicht weitergebbare Quellen selbst laden; daraus die lokale Datenbank des Nutzers bauen."""
    from . import local_sources as ls
    from .locate import user_local_database
    action = args.action or "status"
    try:
        if action == "status":
            for key, s in ls.SOURCES.items():
                st = ls.status(key)
                state = i18n.tr("geladen") if st["loaded"] else i18n.tr("nicht geladen")
                print(f"{key:10s} {state}  {i18n.tr(s.title)}")
                if st["loaded"]:
                    print(f"{'':11s}" + i18n.tr(f"geladen am {st['retrieved_at'] or '—'}")
                          + (", " + i18n.tr(f"Stand bei der Herausgeberin {st['source_date']}")
                             if st["source_date"] else ""))
                if st["problem"]:
                    print(f"{'':11s}" + i18n.tr(f"ACHTUNG: {st['problem']}"))
            loc = user_local_database()
            info = ls.info(loc) if loc.is_dir() else None
            if info is None:
                print(i18n.tr("Lokale Datenbank: keine (es gilt die Grunddatenbank)"))
            else:
                print(i18n.tr(f"Lokale Datenbank: {loc}, gebaut {info.get('built_at')}, Grundlage {info.get('base')} "
                              f"(Datenstand {info.get('base_data_version')})"))
                if info["stale"]:
                    print(i18n.tr(f"ACHTUNG: Die Grunddatenbank hat sich geändert (jetzt {info.get('current_base')}, "
                                  f"Datenstand {info.get('current_base_data_version')}); nucdb local rebuild"))
            print(i18n.tr("Laden: nucdb local load ddep | egaf | pgaa ORDNER; vergleichen: nucdb local check ddep"))
            return 0
        if action == "rebuild":
            ls.build()
            return 0
        s = ls.lookup(args.source or "")
        if action == "load":
            if not _accepted(s, args.yes):
                print("Nicht geladen.")
                return 1
            ls.load(s.key, args.path, accept=True)
            return 0
        if action == "remove":
            ls.remove(s.key)
            print(i18n.tr(f"{s.key} entfernt (alle Dateien gelöscht)"))
            return 0
        if action == "check":
            if not ls.is_loaded(s.key):
                print(i18n.tr(f"{s.key} ist nicht geladen: nucdb local load {s.name}"), file=sys.stderr)
                return 2
            try:
                res = ls.check(s.key)
            except OSError as e:
                print(f"LNHB nicht erreichbar: {e}", file=sys.stderr)
                return 2
            _print_ddep_check(res)
            if res["up_to_date"]:
                print("Aktuell.")
                return 0
            print(i18n.tr(f"Nicht aktuell: neu laden mit nucdb local load {s.name}"))
            return 1
    except KeyError as e:
        print(f"Fehler: {e.args[0]}", file=sys.stderr)
        return 2
    except (ls.TermsNotAccepted, ValueError, FileNotFoundError, RuntimeError, OSError) as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 2
    return 2


def _print_ddep_check(res: dict, where: str = "") -> None:
    print(f"DDEP-Stand lokal: {res['local_date'] or '—'}, beim LNHB: {res['remote_date'] or '—'}{where}")
    for key, label in (("changed", "geändert"), ("new", "neu"), ("removed", "nicht mehr in der Tabelle")):
        if res[key]:
            print(f"  {label}: {', '.join(res[key])}")
    if res["unknown_volumes"]:
        print(f"  Bände ohne Literaturangabe in nucdb.importers.ddep.VOLUMES: {', '.join(res['unknown_volumes'])}")
    for day, title in res["news"]:
        print(f"  Meldung {day}: {title}")


def cmd_manifest(args) -> int:
    from .maintenance import update_manifest
    m = update_manifest(args.path, data_version=args.data_version)
    print(f"Manifest aktualisiert: {len(m['files'])} Dateien, Datenstand {m['data_version']}")
    return 0


def _positive(text: str) -> float:
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"keine Zahl: {text}") from None
    if not v > 0:
        raise argparse.ArgumentTypeError(f"muss größer als 0 sein: {text}")
    return v


def _non_negative_int(text: str) -> int:
    try:
        v = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"keine ganze Zahl: {text}") from None
    if v < 0:
        raise argparse.ArgumentTypeError(f"darf nicht negativ sein: {text}")
    return v


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nucdb", description="NucDB – Nukliddatenbank")
    p.add_argument("--version", action="version", version=f"nucdb {__version__} (Schema {SCHEMA_VERSION})")
    p.add_argument("--db", help="Datenbankordner (Standard: automatisch suchen)")
    p.add_argument("--no-overlay", action="store_true", help="Ergänzungsdatenbank nicht verwenden")
    p.add_argument("--all-sources", action="store_true", help="auch abgeschaltete Quellen verwenden")
    p.add_argument("--lang", choices=tuple(i18n.LANGUAGES),
                   help="Sprache der Ausgaben (Standard: NUCDB_LANG, sonst Systemsprache)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("info", help="Datenbank, Version und Quellen anzeigen").set_defaults(func=cmd_info)

    s = sub.add_parser("sources", help="Quellen anzeigen, ein- und ausschalten (gilt für alle Tools)")
    s.add_argument("--disable", metavar="NAME", nargs="+", help="Quellen abschalten, z. B. ENDF-B-VIII.1")
    s.add_argument("--enable", metavar="NAME", nargs="+", help="Quellen wieder einschalten")
    s.add_argument("--enable-all", action="store_true", help="alle Quellen einschalten")
    s.set_defaults(func=cmd_sources)

    s = sub.add_parser("show", help="Nuklid anzeigen")
    s.add_argument("nuclide")
    s.add_argument("--unit", default="auto", help="Zeiteinheit der Halbwertszeit (Standard: auto)")
    s.add_argument("--lambda-unit", default="1/s", help="Einheit der Zerfallskonstante")
    s.add_argument("--min-intensity", type=float, default=None, help="Bruchteil, z. B. 0.01")
    s.add_argument("--activity-unit", default="Bq/g", help="Einheit der spezifischen Aktivität, z. B. Ci/g")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("element", help="Element anzeigen (Atomgewicht, Molmasse, natürliche Isotope)")
    s.add_argument("element", help="Symbol oder Ordnungszahl, z. B. U oder 92")
    s.set_defaults(func=cmd_element)

    s = sub.add_parser("find", help="Linien bei einer Energie suchen (Peak-Identifikation)")
    s.add_argument("energy", type=float, help="Energie in keV")
    s.add_argument("--tol", type=float, default=1.0, help="Toleranz in keV")
    s.add_argument("--min-intensity", type=float, default=None)
    s.add_argument("--prompt", action="store_true", help="Prompt-Gammas statt Zerfallslinien durchsuchen")
    s.set_defaults(func=cmd_find)

    s = sub.add_parser("chain", help="Zerfallskette anzeigen")
    s.add_argument("nuclide")
    s.add_argument("--all-paths", action="store_true",
                   help="auch seltene und vermutete Wege; Cluster, Spaltung und 2β als Marke (wie im Editor)")
    s.add_argument("--csv", action="store_true", help="Zweige als CSV ausgeben")
    s.set_defaults(func=cmd_chain)

    s = sub.add_parser("levels", help="Kernniveaus und Gammaübergänge eines Kerns (nur lokale Datenbanken)")
    s.add_argument("nuclide", help="Nuklid; Isomere zeigen die Niveaus ihres Kerns")
    s.add_argument("--gammas", action="store_true", help="Übergänge unter jedem Niveau zeigen")
    s.add_argument("--max-energy", type=float, help="nur Niveaus bis zu dieser Energie (keV)")
    s.add_argument("--csv", action="store_true", help="als CSV (mit --gammas: die Übergänge)")
    s.set_defaults(func=cmd_levels)

    s = sub.add_parser("plot", help="Plot (B/A, Massenexzess, Nuklidkarte …) als Bild oder Daten speichern")
    s.add_argument("preset", nargs="?", help="Vorlage, z. B. ba, mass_excess, chart_decay (--list)")
    s.add_argument("-o", "--output", help="Zieldatei: .png/.pdf/.svg (Bild) oder .csv/.dat (Daten, gnuplot)")
    s.add_argument("--list", action="store_true", help="Vorlagen und Größen auflisten")
    s.add_argument("--x", help="Größe auf der X-Achse")
    s.add_argument("--y", help="Größe auf der Y-Achse")
    s.add_argument("--color", help="Größe für die Farbe ('none' = keine)")
    s.add_argument("--kind", choices=("scatter", "grid", "hist"),
                   help="Punkte, Raster (Nuklidkarte) oder Histogramm (nur --x, gestapelt nach --color)")
    s.add_argument("--bins", type=_non_negative_int, help="Histogramm: Zahl der Klassen (0 = automatisch)")
    s.add_argument("--states", choices=("ground", "all", "isomers"), help="Standard: ground (nur Grundzustände)")
    s.add_argument("--stable", choices=("ja", "nein", "yes", "no"), help="nur stabile bzw. nur radioaktive")
    s.add_argument("--logx", action="store_true")
    s.add_argument("--logy", action="store_true")
    s.add_argument("--logc", action="store_true", help="logarithmische Farbskala")
    s.add_argument("--magic", action="store_true", help="magische Zahlen einzeichnen")
    s.add_argument("--decay", help="nur Nuklide mit dieser Zerfallsart: alpha, b-, b+, sf, p, n, it, andere")
    s.add_argument("--parity", choices=("gg", "gu", "ug", "uu", "none"), help="gerade/ungerade (Z, N)")
    s.add_argument("--z", dest="z_range", metavar="RANGE", help="Bereich für Z, z. B. 82-92, 82-, -20")
    s.add_argument("--n", dest="n_range", metavar="RANGE", help="Bereich für N")
    s.add_argument("--a", dest="a_range", metavar="RANGE", help="Bereich für A")
    s.add_argument("--connect", choices=(*CONNECT_CHOICES, "none"),
                   help="Linien: Isotope (z), Isotone (n), Isobare (a), magische Zahlen (magic), stabile (stable), "
                        "gleiches Z − N (z_minus_n), N − Z (n_minus_z) oder N/Z (n_over_z)")
    s.add_argument("--fit", choices=("all", "groups", "none"), help="Ausgleichsgerade über alle Punkte oder je Gruppe")
    s.add_argument("--where", metavar="EXPR", help="Bedingung, z. B. 'q_alpha_kev > 0 and a %% 4 == 0'")
    s.add_argument("--title")
    s.add_argument("--width", type=_positive, default=11, help="Bildbreite in Zoll")
    s.add_argument("--height", type=_positive, default=7, help="Bildhöhe in Zoll")
    s.add_argument("--dpi", type=int, default=150)
    s.add_argument("--dark", action="store_true", help="dunkles Farbschema (Standard: hell, druckfreundlich)")
    s.add_argument("--force", action="store_true", help="vorhandene Zieldatei überschreiben")
    s.set_defaults(func=cmd_plot)

    s = sub.add_parser("formula", help="Eigene Plot-Größen (Formeln): list, add NAME AUSDRUCK, remove NAME")
    s.add_argument("action", choices=("list", "add", "remove"))
    s.add_argument("key", nargs="?", help="Name der Größe (Buchstaben, Ziffern, _)")
    s.add_argument("expr", nargs="?", help="Ausdruck, z. B. 'z / sqrt(q_alpha_mev)'")
    s.add_argument("--label", help="Beschriftung der Achse")
    s.add_argument("--unit", help="Einheit")
    s.add_argument("--log", action="store_true", help="logarithmische Achse vorschlagen")
    s.set_defaults(func=cmd_formula)

    s = sub.add_parser("convert", help='Einheiten umrechnen, z. B. convert "5,27 a" d')
    s.add_argument("value", help='Wert mit Einheit, z. B. "3.8235 d" oder "2.1e-6 1/s"')
    s.add_argument("to", help="Zieleinheit")
    s.add_argument("--digits", type=int, default=6)
    s.set_defaults(func=cmd_convert)

    s = sub.add_parser("validate", help="Datenbank prüfen")
    s.add_argument("path", nargs="?")
    s.add_argument("--overlay", action="store_true", help="Ordner ist eine Ergänzungsdatenbank")
    s.add_argument("--distributable", action="store_true",
                   help="Fehler bei Daten aus nicht weitergebbaren Quellen (vor jeder Veröffentlichung)")
    s.add_argument("--details", action="store_true", help="Plausibilitätsbefunde einzeln je Nuklid statt zusammengefasst")
    s.set_defaults(func=cmd_validate)

    s = sub.add_parser("build-base", help="(Pflege) Grundgerüst erzeugen bzw. auffrischen")
    s.add_argument("path")
    s.add_argument("--data-version")
    s.set_defaults(func=cmd_build_base)

    s = sub.add_parser("build", help="(Pflege) Datenbank vollständig aus den Rohdaten neu aufbauen")
    s.add_argument("path", help="Zielordner (wird geleert)")
    s.add_argument("--src", default="db-source", help="Ordner mit den Rohdaten-Unterordnern")
    s.add_argument("--download", action="store_true", help="fehlende Rohdaten herunterladen (LiveChart: ~1 h)")
    s.add_argument("--local", action="store_true",
                   help="auch nicht weitergebbare Quellen (PGAA-Excel) aufnehmen – nur für db-local/")
    s.add_argument("--curation", help="Kurationsordner (Standard: curation/ im Repository)")
    s.add_argument("--no-curation", action="store_true", help="Korrekturen aus dem Editor nicht anwenden")
    s.add_argument("--data-version")
    s.set_defaults(func=cmd_build)

    s = sub.add_parser("editor", help="Editor-Oberfläche starten (braucht nucdb[gui])")
    s.add_argument("--curation", help="Kurationsordner für Änderungen an der zentralen Datenbank")
    s.set_defaults(func=cmd_editor)

    s = sub.add_parser("import", help="(Pflege) Primärquelle in eine Datenbank importieren")
    s.add_argument("source", choices=sorted(IMPORTERS))
    s.add_argument("path", help="Datenbankordner")
    s.add_argument("--src", required=True, help="Ordner mit den Originaldateien der Quelle")
    s.add_argument("--download", action="store_true", help="fehlende Originaldateien herunterladen")
    s.add_argument("--data-version")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("fetch", help="Daten nicht weitergebbarer Quellen selbst herunterladen (nur für db-local)")
    s.add_argument("what", choices=["levels", "egaf"],
                   help="levels: Kernniveaus und Übergänge (ENSDF über LiveChart, ~25 min); "
                        "egaf: prüft, ob pyEGAF (Prompt-Gammas) installiert ist")
    s.add_argument("--out", default="db-source/levels", help="Zwischenspeicher (Standard: db-source/levels)")
    s.add_argument("--workers", type=int, default=3, help="gleichzeitige Verbindungen (höchstens 3)")
    s.set_defaults(func=cmd_fetch)

    s = sub.add_parser("local", help="Nicht weitergebbare Quellen (DDEP, EGAF, PGAA) selbst laden: lokale Datenbank")
    s.add_argument("action", nargs="?", choices=["status", "load", "check", "remove", "rebuild"],
                   help="status (Standard): was geladen ist und wie alt; load QUELLE [ORDNER]: laden (nach Annahme "
                        "der Bedingungen); check ddep: Stand mit dem LNHB vergleichen; remove QUELLE: löschen; "
                        "rebuild: lokale Datenbank neu bauen (ohne Netz)")
    s.add_argument("source", nargs="?", help="ddep, egaf oder pgaa")
    s.add_argument("path", nargs="?", help="pgaa: Ordner mit den selbst geladenen Excel-Dateien")
    s.add_argument("--yes", action="store_true", help="Bedingungen der Quelle annehmen, ohne nachzufragen")
    s.set_defaults(func=cmd_local)

    s = sub.add_parser("ddep-check", help="(Pflege) DDEP-Stand mit dem LNHB vergleichen, mit --update neu laden")
    s.add_argument("--src", default="db-source/ddep", help="Ordner mit All-nuclides_lara.zip und nucleides.json")
    s.add_argument("--update", action="store_true", help="geänderte Dateien neu laden (der alte Stand wird ersetzt)")
    s.set_defaults(func=cmd_ddep_check)
    s = sub.add_parser("manifest", help="(Pflege) Manifest mit Prüfsummen aktualisieren")
    s.add_argument("path")
    s.add_argument("--data-version")
    s.set_defaults(func=cmd_manifest)
    _global_options_everywhere(sub)
    return p


def _global_options_everywhere(sub) -> None:
    """--db, --no-overlay, --all-sources und --lang auch hinter dem Unterbefehl („nucdb show Co-60 --lang en“).
    Ohne Angabe dort bleibt der Wert von vor dem Unterbefehl (SUPPRESS)."""
    for s in sub.choices.values():
        have = {o for a in s._actions for o in a.option_strings}
        for opts, kw in ((("--db",), {"help": argparse.SUPPRESS}),
                         (("--no-overlay",), {"action": "store_true", "help": argparse.SUPPRESS}),
                         (("--all-sources",), {"action": "store_true", "help": argparse.SUPPRESS}),
                         (("--lang",), {"choices": tuple(i18n.LANGUAGES), "help": argparse.SUPPRESS})):
            if not have.intersection(opts):
                s.add_argument(*opts, default=argparse.SUPPRESS, **kw)


def _lang_arg(argv: list[str]) -> str | None:
    """--lang vor dem eigentlichen Parsen lesen (die Hilfe soll schon übersetzt sein)."""
    for i, a in enumerate(argv):
        if a == "--lang" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--lang="):
            return a.split("=", 1)[1]
    return None


def _translate_parser(p: argparse.ArgumentParser, seen: set | None = None) -> None:
    """Hilfetexte, Beschreibungen und Platzhalter aller (Unter-)Befehle übersetzen."""
    seen = set() if seen is None else seen
    if id(p) in seen:
        return
    seen.add(id(p))
    if p.description:
        p.description = i18n.tr(p.description)
    for a in p._actions:
        if isinstance(a.help, str) and a.help != argparse.SUPPRESS:
            a.help = i18n.tr(a.help)
        if isinstance(a.metavar, str):
            a.metavar = i18n.tr(a.metavar)
        if isinstance(a, argparse._SubParsersAction):
            for ca in a._choices_actions:
                if isinstance(ca.help, str):
                    ca.help = i18n.tr(ca.help)
            for sp in a.choices.values():
                _translate_parser(sp, seen)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    i18n.activate(i18n.cli_language(_lang_arg(argv)))
    parser = build_parser()
    if i18n.language() != "de":
        _translate_parser(parser)
        i18n.install_matplotlib()                # Achsentitel, Legenden und Hinweise in Bildern
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:                     # Ausgabe in „| head“ o. Ä. abgebrochen
        sys.stdout = open(os.devnull, "w")      # noqa: SIM115 - nur damit das Beenden nicht noch einmal scheitert
        return 0
    except (UnknownNuclideError, NuclideNameError, units.UnitError, OSError, ValueError) as e:
        print("Fehler: " + i18n.tr(str(e)), file=sys.stderr)
        return 2
    except KeyError as e:                       # z. B. unbekanntes Element
        print("Fehler: " + i18n.tr(str(e.args[0] if e.args else e)), file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
