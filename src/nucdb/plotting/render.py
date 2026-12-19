"""Zeichnen mit matplotlib (Extra ``plot`` oder ``gui``). Arbeitet auf einer ``Figure``, ohne pyplot.

    from matplotlib.figure import Figure
    fig = Figure(figsize=(10, 6))
    artists = draw(fig, collect(db, PRESETS["chart_decay"].spec))
    fig.savefig("karte.png", dpi=150)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from matplotlib.colors import ListedColormap, LogNorm, Normalize
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from .data import DECAY_CATEGORIES, EVEN_ODD, MAGIC_NUMBERS, PlotData, category_order, group_label, groups, histogram

IMAGE_FORMATS = ("png", "pdf", "svg")

#: Farben je Schema (hell für Export und CLI, dunkel für den Editor im Dunkelmodus)
THEMES = {
    "light": {"bg": "#ffffff", "fg": "#1d1d1f", "edge": "#1d1d1f", "grid": "#d0d0d0", "legend_bg": "#ffffff",
              "missing": "#cfcfcf", "stable": "#000000", "muted": "#777777", "credit": "#666666",
              "label": "#555555", "fit_label": "#333333", "ungrouped": "#bbbbbb", "point": "#3b7dd8",
              "magic": "#c2185b", "highlight": "#d62728", "mark": "#ff7f0e", "fit": "#d62728",
              "group_line": "#888888", "label_bg": "white"},
    "dark": {"bg": "#1f2023", "fg": "#e8eaed", "edge": "#9aa0a6", "grid": "#3c4043", "legend_bg": "#2a2c30",
             "missing": "#4a4c50", "stable": "#f0f0f0", "muted": "#9aa0a6", "credit": "#9aa0a6",
             "label": "#bdc1c6", "fit_label": "#dadce0", "ungrouped": "#62656b", "point": "#5b9bf0",
             "magic": "#f06292", "highlight": "#ff6b6b", "mark": "#ffa94d", "fit": "#ff6b6b",
             "group_line": "#8a8f96", "label_bg": "#2a2c30"},
}
_T = THEMES["light"]


def _rc(t: dict) -> dict:
    return {"figure.facecolor": t["bg"], "axes.facecolor": t["bg"], "savefig.facecolor": t["bg"],
            "text.color": t["fg"], "axes.labelcolor": t["fg"], "axes.edgecolor": t["edge"],
            "axes.titlecolor": t["fg"], "xtick.color": t["fg"], "ytick.color": t["fg"], "grid.color": t["grid"],
            "legend.facecolor": t["legend_bg"], "legend.edgecolor": t["edge"], "legend.labelcolor": t["fg"]}


def __getattr__(name: str):          # alte Konstanten (_T["missing"] …) folgen dem aktuellen Schema
    old = {"MISSING_COLOR": "missing", "STABLE_COLOR": "stable", "GROUP_LINE_COLOR": "group_line",
           "FIT_COLOR": "fit", "MAGIC_COLOR": "magic", "HIGHLIGHT_COLOR": "highlight", "MARK_COLOR": "mark"}
    if name in old:
        return _T[old[name]]
    raise AttributeError(name)


@dataclass
class Drawn:
    """Was gezeichnet wurde (für Maus-Abfragen in der GUI)."""
    ax: Any
    data: PlotData
    highlight: Any = None
    extra: dict = field(default_factory=dict)


def _title(data: PlotData) -> str:
    if data.spec.title:
        return data.spec.title
    if data.spec.kind == "hist":
        return f"Verteilung: {data.x_field.label}"
    return f"{data.y_field.label} gegen {data.x_field.label}"


def _categorical_colors(data: PlotData) -> tuple[list[str], list[tuple[str, int]]]:
    """Farbe je Punkt und Legende (Kategorie, Anzahl) in fester Reihenfolge."""
    order = list(DECAY_CATEGORIES) if data.c_field.key == "decay" else category_order(data.c_field.key, data.c)
    palette = _palette(data.c_field.key, order)
    colors = [_T["missing"] if c is None else palette.get(str(c), _T["missing"]) for c in data.c]
    counts = {k: 0 for k in order}
    for c in data.c:
        counts[str(c) if c is not None else "unbekannt"] = counts.get(str(c) if c is not None else "unbekannt", 0) + 1
    return colors, [(k, counts[k]) for k in counts if counts[k]], palette


def _palette(key: str, order: list[str]) -> dict:
    if key == "decay":
        pal = dict(DECAY_CATEGORIES)
        if "stabil" in pal:
            pal["stabil"] = _T["stable"]           # Schwarz auf Weiß, hell auf Dunkel
        return pal
    import matplotlib
    cmap = matplotlib.colormaps["tab10"]
    return {k: cmap(i % 10) for i, k in enumerate(order)}


def _norm(values: list[float], log: bool):
    """Farbskala; logarithmisch bei vielen Werten auf das 2.–98. Perzentil begrenzt (Ausreißer wie
    T½ = 10³¹ s würden sonst alles in eine Farbe drücken). Die Farbleiste zeigt dann Pfeile an den Enden."""
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return Normalize(0, 1)
    lo, hi = vals[0], vals[-1]
    if log and len(vals) >= 50:
        lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    if lo == hi:
        lo, hi = (lo / 10, hi * 10) if log else (lo - 1, hi + 1)
    return LogNorm(lo, hi) if log else Normalize(lo, hi)


def _extend(norm, values) -> str:
    vals = [v for v in values if v is not None]
    low = any(v < norm.vmin for v in vals)
    high = any(v > norm.vmax for v in vals)
    return "both" if low and high else "min" if low else "max" if high else "neither"


def draw(fig: Figure, data: PlotData, *, highlight: str | None = None, marked: Iterable[str] = (),
         credit: bool = True, theme: str = "light") -> Drawn:
    """Plot in ``fig`` zeichnen (vorherigen Inhalt löschen). ``highlight``: gewähltes Nuklid (roter Ring),
    ``marked``: weitere markierte Nuklide (orangefarbene Ringe), ``theme``: ``light`` oder ``dark``."""
    global _T
    import matplotlib
    _T = THEMES.get(theme, THEMES["light"])
    fig.set_facecolor(_T["bg"])
    with matplotlib.rc_context(_rc(_T)):
        drawn = _draw(fig, data, highlight, marked, credit)
    drawn.extra["theme"] = _T
    return drawn


def _draw(fig: Figure, data: PlotData, highlight: str | None, marked: Iterable[str], credit: bool) -> Drawn:
    fig.clear()
    ax = fig.add_subplot(111)
    spec = data.spec
    drawn = Drawn(ax, data)
    ax.set_title(_title(data))
    ax.set_xlabel(data.x_field.title)
    ax.set_ylabel("Anzahl Nuklide" if spec.kind == "hist" else data.y_field.title)
    if not len(data):
        msg = "Keine Daten für diese Auswahl"
        if data.skipped:
            msg += f"\n({data.skipped} passende Nuklide ohne Wert für {data.x_field.label} bzw. {data.y_field.label})"
        ax.text(0.5, 0.5, msg, transform=ax.transAxes, ha="center", va="center", color=_T["muted"])
        ax.set_xticks([])
        ax.set_yticks([])
        return drawn
    if spec.kind == "grid":
        _draw_grid(fig, ax, data)
    elif spec.kind == "hist":
        _draw_hist(ax, data)
    else:
        _draw_scatter(fig, ax, data)
    if spec.logx and data.x_categories is None:
        ax.set_xscale("log")
    if spec.logy and data.y_categories is None:
        ax.set_yscale("log")
    _category_ticks(ax, data)
    if spec.magic:
        _magic_lines(ax, data)
        _doubly_magic(ax, data)
    if credit:
        fig.text(0.99, 0.005, f"{data.credit} · {spec.selection()}, {len(data)} Nuklide", ha="right", va="bottom",
                 fontsize=7, color=_T["credit"])
    set_highlight(drawn, highlight, marked)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    return drawn




def _group_colors(keys) -> dict:
    import matplotlib
    cmap = matplotlib.colormaps["tab10"]
    return {k: cmap(i % 10) for i, k in enumerate(keys)}


#: ab so vielen Gruppen werden Gruppen mit nur einem Punkt nicht beschriftet (z. B. N/Z)
MANY_GROUPS = 40


def _draw_groups(ax, data: PlotData, grp: dict, colors: dict | None) -> None:
    """Linien je Gruppe (nach X sortiert) mit Beschriftung am rechten Ende."""
    connect = data.spec.connect
    many = len(grp) > MANY_GROUPS
    for key, idx in grp.items():
        col = colors[key] if colors else _T["group_line"]
        xs, ys = [data.x[i] for i in idx], [data.y[i] for i in idx]
        if len(idx) > 1:
            ax.plot(xs, ys, "-", color=col, lw=0.8, alpha=0.75, zorder=1)
        elif many:
            continue
        ax.annotate(group_label(key, connect), (xs[-1], ys[-1]), xytext=(3, 0), textcoords="offset points",
                    fontsize=6.5, color=col if colors else _T["label"], va="center", zorder=2)


def _draw_fits(ax, data: PlotData, colors: dict | None) -> None:
    import numpy as np
    labels = {group_label(k, data.spec.connect): k for k in groups(data)} if colors else {}
    for f in data.fits:
        if f.logx and f.x_min > 0:
            xs = np.geomspace(f.x_min, f.x_max, 60)
        else:
            xs = np.linspace(f.x_min, f.x_max, 60)
        ys = [f(x) for x in xs]
        if f.label:
            col = colors[labels[f.label]] if f.label in labels else _T["fit_label"]
            ax.plot(xs, ys, "--", color=col, lw=1.0, alpha=0.9, zorder=3)
        else:
            ax.plot(xs, ys, "--", color=_T["fit"], lw=1.6, zorder=3)
            ax.text(0.99, 0.02, "Ausgleichsgerade: " + f.formula(), transform=ax.transAxes, ha="right",
                    va="bottom", fontsize=8, color=_T["fit"],
                    bbox={"boxstyle": "round,pad=0.3", "fc": _T["label_bg"], "ec": "none", "alpha": 0.85}, zorder=4)


def _draw_scatter(fig: Figure, ax, data: PlotData) -> None:
    size = 10 if len(data) > 1500 else 18
    f = data.c_field
    grp = groups(data) if data.spec.connect else {}
    colors = _group_colors(grp) if grp and f is None else None
    if grp:
        _draw_groups(ax, data, grp, colors)
    if f is None and colors:
        point_colors = [_T["ungrouped"]] * len(data)        # Punkte ohne Gruppe (z. B. "stabil": radioaktive)
        for key, idx in grp.items():
            for i in idx:
                point_colors[i] = colors[key]
        ax.scatter(data.x, data.y, s=size, c=point_colors, linewidths=0, zorder=2)
    elif f is None:
        ax.scatter(data.x, data.y, s=size, color=_T["point"], linewidths=0)
    elif f.categorical:
        colors, legend, palette = _categorical_colors(data)
        ax.scatter(data.x, data.y, s=size, c=colors, linewidths=0)
        ax.legend(handles=[Patch(color=palette.get(k, _T["missing"]), label=f"{k} ({n})") for k, n in legend],
                  fontsize=8, loc="best", title=f.label, title_fontsize=8)
    else:
        known = [i for i, c in enumerate(data.c) if c is not None]
        missing = [i for i, c in enumerate(data.c) if c is None]
        if missing:
            ax.scatter([data.x[i] for i in missing], [data.y[i] for i in missing], s=size, color=_T["missing"],
                       linewidths=0, label="ohne Farbwert")
        if known:
            sc = ax.scatter([data.x[i] for i in known], [data.y[i] for i in known], s=size,
                            c=[data.c[i] for i in known], cmap="viridis",
                            norm=_norm([data.c[i] for i in known], data.spec.logc), linewidths=0)
            fig.colorbar(sc, ax=ax, label=f.title, extend=_extend(sc.norm, [data.c[i] for i in known]))
    if data.fits:
        _draw_fits(ax, data, colors)
    ax.grid(True, alpha=0.3)


def _ground_last(data: PlotData) -> list[int]:
    """Zeichenreihenfolge im Raster: Isomere zuerst, damit die Zelle den Grundzustand zeigt (wie der Klick)."""
    if len(data.nuclides) != len(data):
        return list(range(len(data)))
    return sorted(range(len(data)), key=lambda i: -data.nuclides[i].isomer)


def _draw_grid(fig: Figure, ax, data: PlotData) -> None:
    import numpy as np
    xs = [int(v) for v in data.x]
    ys = [int(v) for v in data.y]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    shape = (y1 - y0 + 1, x1 - x0 + 1)
    extent = (x0 - 0.5, x1 + 0.5, y0 - 0.5, y1 + 0.5)
    f = data.c_field
    rgba = np.zeros(shape + (4,))
    import matplotlib.colors as mcolors
    if f is None or f.categorical:
        if f is None:
            colors = [_T["point"]] * len(data)
            legend, palette = [], {}
        else:
            colors, legend, palette = _categorical_colors(data)
        for i in _ground_last(data):
            rgba[ys[i] - y0, xs[i] - x0] = mcolors.to_rgba(colors[i])
        if legend:
            ax.legend(handles=[Patch(color=palette.get(k, _T["missing"]), label=f"{k} ({n})") for k, n in legend],
                      fontsize=8, loc="upper left", title=f.label, title_fontsize=8)
    else:
        import matplotlib
        cmap = matplotlib.colormaps["viridis"]
        norm = _norm([c for c in data.c], data.spec.logc)
        for i in _ground_last(data):
            x, y, c, n = xs[i], ys[i], data.c[i], data.nuclides[i]
            if c is not None:
                rgba[y - y0, x - x0] = cmap(norm(c))
            else:
                rgba[y - y0, x - x0] = mcolors.to_rgba(_T["stable"] if n.stable else _T["missing"])
        from matplotlib.cm import ScalarMappable
        fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), ax=ax, label=f.title, extend=_extend(norm, data.c))
        if any(n.stable for n in data.nuclides):
            ax.legend(handles=[Patch(color=_T["stable"], label="stabil")], fontsize=8, loc="upper left")
    ax.imshow(rgba, origin="lower", extent=extent, interpolation="nearest", aspect="equal")
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])


def _category_ticks(ax, data: PlotData) -> None:
    """Kategorie-Achsen: Namen statt Zahlen, Rand um die äußeren Kategorien."""
    for cats, axis in ((data.x_categories, ax.xaxis), (data.y_categories, ax.yaxis)):
        if cats is None:
            continue
        axis.set_ticks(range(len(cats)))
        axis.set_ticklabels(cats)
        lim = (-0.6, len(cats) - 0.4)
        (ax.set_xlim if axis is ax.xaxis else ax.set_ylim)(*lim)
        if axis is ax.xaxis:
            ax.grid(False, axis="x")
        else:
            ax.grid(False, axis="y")


def _draw_hist(ax, data: PlotData) -> None:
    """Gestapelte Balken je Farbkategorie (ohne kategoriale Farbe: ein Balken je Klasse)."""
    h = histogram(data)
    lefts = h.edges[:-1]
    widths = [b - a for a, b in zip(h.edges[:-1], h.edges[1:])]
    if h.labels is not None:
        lefts, widths = [i - 0.4 for i in range(len(h.labels))], [0.8] * len(h.labels)
    bottom = [0] * len(lefts)
    keys = list(h.counts)
    palette = _palette(data.c_field.key, keys) if keys != [""] else {}
    for k in keys:
        heights = h.counts[k]
        if not any(heights):
            continue
        col = palette.get(k, _T["missing"]) if k else _T["point"]
        label = f"{k} ({sum(heights)})" if k else None
        ax.bar(lefts, heights, width=widths, bottom=bottom, align="edge", color=col, edgecolor=_T["bg"],
               linewidth=0.3 if len(lefts) < 150 else 0, label=label)
        bottom = [b + v for b, v in zip(bottom, heights)]
    if keys != [""]:
        ax.legend(fontsize=8, loc="best", title=data.c_field.label, title_fontsize=8)
    ax.grid(True, axis="y", alpha=0.3)
    if data.spec.logy:
        ax.set_ylim(bottom=0.8)


def _magic_lines(ax, data: PlotData) -> None:
    keys = (data.x_field.key, data.y_field.key)
    for axis, key in (("x", keys[0]), ("y", keys[1])):
        if key not in ("z", "n"):
            continue
        vals = data.x if axis == "x" else data.y
        lo, hi = min(vals), max(vals)
        for m in MAGIC_NUMBERS:
            if lo <= m <= hi:
                (ax.axvline if axis == "x" else ax.axhline)(m, color=_T["label"], lw=0.6, ls="--", alpha=0.6)




def _doubly_magic(ax, data: PlotData) -> None:
    """Doppelt magische Nuklide hervorheben: im Raster ein Rahmen um das Kästchen, im Histogramm ein
    Dreieck über der Achse, sonst ein Stern um den Punkt – jeweils mit Namen."""
    idx = data.doubly_magic()
    if not idx:
        return
    xl, yl = ax.get_xlim(), ax.get_ylim()
    kind = data.spec.kind
    label = "doppelt magisch"
    if kind == "grid":
        from matplotlib.patches import Rectangle
        for k, i in enumerate(idx):
            ax.add_patch(Rectangle((data.x[i] - 0.5, data.y[i] - 0.5), 1, 1, fill=False, ec=_T["magic"], lw=1.6,
                                   zorder=4, label=label if k == 0 else None))
    elif kind == "hist":
        xs = [data.x[i] for i in idx]
        ax.plot(xs, [0.0] * len(xs), "v", color=_T["magic"], ms=7, transform=ax.get_xaxis_transform(),
                clip_on=False, zorder=4, label=label)
        for i in idx:
            ax.annotate(data.names[i], (data.x[i], 0), xycoords=("data", "axes fraction"), xytext=(0, 6),
                        textcoords="offset points", fontsize=6.5, color=_T["magic"], ha="center", rotation=90,
                        zorder=4)
    else:
        ax.plot([data.x[i] for i in idx], [data.y[i] for i in idx], "*", ms=12, mfc="none", mec=_T["magic"],
                mew=1.2, zorder=4, label=label)
    if kind != "hist":
        for i in idx:
            ax.annotate(data.names[i], (data.x[i], data.y[i]), xytext=(5, -9), textcoords="offset points",
                        fontsize=6.5, color=_T["magic"], zorder=4)
    ax.set_xlim(xl)
    ax.set_ylim(yl)
    # Hinweis in der Legende (vorhandene Legende ergänzen)
    leg = ax.get_legend()
    from matplotlib.lines import Line2D
    marker = {"grid": "s", "hist": "v"}.get(kind, "*")
    handle = Line2D([], [], ls="none", marker=marker, ms=8, mfc="none" if kind != "hist" else _T["magic"],
                    mec=_T["magic"], label=f"doppelt magisch ({len(idx)})")
    if leg is None:
        ax.legend(handles=[handle], fontsize=8, loc="best")
    else:
        old = getattr(leg, "legend_handles", None) or getattr(leg, "legendHandles", [])
        handles = list(old) + [handle]
        labels = [t.get_text() for t in leg.get_texts()] + [handle.get_label()]
        title = leg.get_title().get_text()
        ax.legend(handles=handles, labels=labels, fontsize=8, loc=leg._loc, title=title or None, title_fontsize=8)


def _clear_highlight(drawn: Drawn) -> None:
    for a in [drawn.highlight, *drawn.extra.pop("marks", [])]:
        if a is not None:
            a.remove()
    drawn.highlight = None
    label = drawn.extra.pop("label", None)
    if label is not None:
        label.remove()


def _mark(ax, data: PlotData, i: int, color: str, big: bool) -> list:
    """Ring (bzw. Linie im Histogramm) mit Namen um Punkt ``i``."""
    x, y, name = data.x[i], data.y[i], data.names[i]
    size, weight = (9, "bold") if big else (8, "normal")
    if data.spec.kind == "hist":
        line = ax.axvline(x, color=color, lw=1.6 if big else 1.1, zorder=5)
        text = ax.annotate(name, (x, 1), xycoords=("data", "axes fraction"), xytext=(4, -14),
                           textcoords="offset points", fontsize=size, color=color, fontweight=weight, zorder=6)
        return [line, text]
    (ring,) = ax.plot([x], [y], "o", ms=13 if big else 11, mfc="none", mec=color, mew=2.2 if big else 1.6,
                      zorder=5)
    text = ax.annotate(name, (x, y), xytext=(9, 9), textcoords="offset points", fontsize=size, color=color,
                       fontweight=weight, zorder=6,
                       bbox={"boxstyle": "round,pad=0.2", "fc": _T["label_bg"], "ec": "none", "alpha": 0.8})
    return [ring, text]


def set_highlight(drawn: Drawn, name: str | None, marked: Iterable[str] = ()) -> bool:
    """Ein Nuklid hervorheben (roter Ring mit Namen), dazu weitere markierte Nuklide (orange); gibt zurück,
    ob das hervorgehobene Nuklid im Plot vorkommt."""
    global _T
    _T = drawn.extra.get("theme", _T)
    _clear_highlight(drawn)
    data, ax = drawn.data, drawn.ax
    xl, yl = ax.get_xlim(), ax.get_ylim()                # Markieren soll die Ansicht nicht verändern
    marks = []
    for other in dict.fromkeys(marked):
        j = data.index(other) if other != name else None
        if j is not None:
            marks += _mark(ax, data, j, _T["mark"], big=False)
    i = data.index(name) if name else None
    if i is not None:
        ring, text = _mark(ax, data, i, _T["highlight"], big=True)
        drawn.highlight = ring
        drawn.extra["label"] = text
    drawn.extra["marks"] = marks
    ax.set_xlim(xl)
    ax.set_ylim(yl)
    return i is not None


def nearest(drawn: Drawn, px: float, py: float, max_px: float = 8.0) -> int | None:
    """Index des Punkts nahe der Bildschirmposition (Pixel); im Raster das Kästchen unter der Maus."""
    data = drawn.data
    if not len(data) or data.spec.kind == "hist":
        return None
    if data.spec.kind == "grid":
        try:
            x, y = drawn.ax.transData.inverted().transform((px, py))
        except Exception:  # noqa: BLE001
            return None
        ix, iy = round(x), round(y)
        hits = [i for i, (a, b) in enumerate(zip(data.x, data.y)) if int(a) == ix and int(b) == iy]
        if not hits:
            return None
        if len(data.nuclides) != len(data):
            return hits[0]
        return min(hits, key=lambda i: data.nuclides[i].isomer)        # Grundzustand, wie gezeichnet
    import numpy as np
    pts = drawn.ax.transData.transform(np.column_stack([data.x, data.y]))
    d = np.hypot(pts[:, 0] - px, pts[:, 1] - py)
    i = int(np.argmin(d))
    return i if math.isfinite(d[i]) and d[i] <= max_px else None


def save_figure(data: PlotData, path: str | Path, *, size: tuple[float, float] = (11, 7), dpi: int = 150,
                theme: str = "light") -> Path:
    """Plot als PNG/PDF/SVG speichern (Format aus der Endung); ``theme="dark"`` für dunklen Hintergrund."""
    path = Path(path)
    fmt = path.suffix.lstrip(".").lower()
    if fmt not in IMAGE_FORMATS:
        raise ValueError(f"Bildformat {fmt or '?'} nicht unterstützt ({', '.join(IMAGE_FORMATS)})")
    fig = Figure(figsize=size)
    draw(fig, data, theme=theme)
    fig.savefig(path, dpi=dpi)
    return path
