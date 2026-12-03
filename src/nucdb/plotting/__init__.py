"""Plots der Nukliddaten (Etappe 6): Presets, freie X/Y-Wahl, Export.

Auswahl und Datenexport (:mod:`nucdb.plotting.data`) brauchen nur die Standardbibliothek, das Zeichnen
(:mod:`nucdb.plotting.render`) braucht matplotlib (Extra ``plot`` bzw. ``gui``).
"""

from .data import (CONNECT, DECAY_CATEGORIES, DECAY_FILTERS, EVEN_ODD, FITS, MAGIC_NUMBERS, PRESETS, STATES, Field,
                   Fit, PlotData, PlotSpec, Preset, collect, decay_category, decay_share, even_odd, fields, fit_lines,
                   format_range, groups, linear_fit, main_decay, parse_range, separation_energy, write_table)

__all__ = ["CONNECT", "DECAY_CATEGORIES", "DECAY_FILTERS", "EVEN_ODD", "FITS", "MAGIC_NUMBERS", "PRESETS", "STATES",
           "Field", "Fit", "PlotData", "PlotSpec", "Preset", "collect", "decay_category", "decay_share", "even_odd",
           "fields", "fit_lines", "format_range", "groups", "linear_fit", "main_decay", "parse_range",
           "separation_energy", "write_table", "draw", "save_figure"]


def __getattr__(name: str):          # matplotlib erst laden, wenn wirklich gezeichnet wird
    if name in ("draw", "save_figure"):
        from . import render
        return getattr(render, name)
    raise AttributeError(name)
