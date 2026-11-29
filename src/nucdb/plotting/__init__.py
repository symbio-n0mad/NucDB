"""Plots der Nukliddaten (Etappe 6): Presets, freie X/Y-Wahl, Export.

Auswahl und Datenexport (:mod:`nucdb.plotting.data`) brauchen nur die Standardbibliothek, das Zeichnen
(:mod:`nucdb.plotting.render`) braucht matplotlib (Extra ``plot`` bzw. ``gui``).
"""

from .data import (DECAY_CATEGORIES, MAGIC_NUMBERS, PRESETS, STATES, Field, PlotData, PlotSpec, Preset, collect,
                   decay_category, fields, main_decay, write_table)

__all__ = ["DECAY_CATEGORIES", "MAGIC_NUMBERS", "PRESETS", "STATES", "Field", "PlotData", "PlotSpec", "Preset",
           "collect", "decay_category", "fields", "main_decay", "write_table", "draw", "save_figure"]


def __getattr__(name: str):          # matplotlib erst laden, wenn wirklich gezeichnet wird
    if name in ("draw", "save_figure"):
        from . import render
        return getattr(render, name)
    raise AttributeError(name)
