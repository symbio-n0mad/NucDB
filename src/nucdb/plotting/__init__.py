"""Plots der Nukliddaten (Etappe 6): Presets, freie X/Y-Wahl, Export.

Auswahl und Datenexport (:mod:`nucdb.plotting.data`) brauchen nur die Standardbibliothek, das Zeichnen
(:mod:`nucdb.plotting.render`) braucht matplotlib (Extra ``plot`` bzw. ``gui``).
"""

from .data import (CONNECT, DECAY_CATEGORIES, DECAY_FILTERS, EVEN_ODD, FITS, KINDS, MAGIC_NUMBERS, PRESETS, STATES,
                   Field, Fit, Histogram, category_order, histogram, PlotData, PlotSpec, Preset, collect, decay_category, decay_share, even_odd, fields, fit_lines,
                   format_range, formula_errors, formula_field, groups, linear_fit, main_decay, parse_range,
                   resolve_field, separation_energy, write_table)
from .formula import CONSTANTS, FUNCTIONS, FormulaError, compile_expression
from .store import Formula, PlotStore

__all__ = ["CONNECT", "DECAY_CATEGORIES", "DECAY_FILTERS", "EVEN_ODD", "FITS", "MAGIC_NUMBERS", "PRESETS", "STATES",
           "Field", "Fit", "PlotData", "PlotSpec", "Preset", "collect", "decay_category", "decay_share", "even_odd",
           "fields", "fit_lines", "format_range", "groups", "linear_fit", "main_decay", "parse_range",
           "separation_energy", "write_table", "draw", "save_figure", "CONSTANTS", "FUNCTIONS", "FormulaError",
           "compile_expression", "KINDS", "Histogram", "category_order", "histogram", "formula_errors", "formula_field", "resolve_field", "Formula", "PlotStore"]


def __getattr__(name: str):          # matplotlib erst laden, wenn wirklich gezeichnet wird
    if name in ("draw", "save_figure"):
        from . import render
        return getattr(render, name)
    raise AttributeError(name)
