"""HTML-Dokumentation aus den Markdown-Dateien erzeugen (offline lesbar, mit Formeln, API-Referenz und Suche).

    .venv/bin/python tools/build_docs.py

Quelle bleiben die Markdown-Dateien in ``docs/``; das Ergebnis landet im Paket unter ``src/nucdb/docs/``, damit jede
Installation (pip, Programmpaket) die Doku mitbringt und der Editor sie über *Hilfe → Dokumentation* öffnet.

* Formeln: ``$…$`` und ``$$…$$`` (TeX-Teilmenge von matplotlib mathtext) werden beim Bauen zu SVG, eingebettet als
  Bild – kein MathJax, kein Netz. Nur in Seiten mit Formeln (Dollarzeichen in Shell-Beispielen bleiben heil).
* API-Referenz: aus den Docstrings von ``nucdb.__all__`` (reST-Kleinigkeiten wie ``:meth:`` und ``:param:``).
* Suche: ``search-index.js`` mit allen Abschnitten, durchsucht im Browser (auch über file://).
* Jede Seite trägt die SHA-256 ihrer Quelle (``<meta name="nucdb-source">``); ``tests/test_docs.py`` meldet, wenn eine
  Markdown-Datei geändert, die Doku aber nicht neu gebaut wurde.

Benötigt ``markdown`` und ``matplotlib`` (``pip install -e '.[docs]'``).
"""

from __future__ import annotations

import base64
import hashlib
import html
import inspect
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "src" / "nucdb" / "docs"
sys.path.insert(0, str(ROOT / "src"))

#: (Quelle, Ziel, Titel, Beschreibung, Formeln?); "" = erzeugte Seite
PAGES = [
    ("", "index.html", "Übersicht", "", False),
    ("HANDBUCH.md", "handbuch.html", "Handbuch",
     "Installation, Kommandozeile, Editor mit allen Tabs, Plots, Pflege und Release.", False),
    ("PHYSIK.md", "physik.html", "Physik und Rechenwege",
     "Formeln hinter den abgeleiteten Größen, der Peak-Suche, den Schemata und den Einfangquerschnitten.", True),
    ("NUCDB-SPEC.md", "spezifikation.html", "Spezifikation",
     "Aufbau der Datenbank, Dateien, Felder, Einheiten und Versionsregeln (für Konsumenten).", False),
    ("NUCDB-INTEGRATION.md", "integration.html", "Einbindung in die Tools",
     "Wie plotSPE, radonlab und andere Programme NucDB finden, lesen und mitliefern.", False),
    ("", "api.html", "API-Referenz", "Lese-API des Pakets nucdb, aus den Docstrings erzeugt.", False),
]

CSS = """
:root { --bg:#ffffff; --fg:#1d1d1f; --muted:#5f6368; --line:#d9dce1; --code:#f3f4f6; --accent:#0b57d0; --hit:#fff3c4; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#16181c; --fg:#e8eaed; --muted:#9aa0a6; --line:#3c4043; --code:#23262b; --accent:#8ab4f8; --hit:#4a4224; }
  img.math { filter: invert(1) hue-rotate(180deg); }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
       font: 16px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
.wrap { display:flex; gap:2rem; max-width:1240px; margin:0 auto; padding:1.5rem 1rem 4rem; }
nav { flex:0 0 270px; position:sticky; top:1rem; align-self:flex-start; max-height:calc(100vh - 2rem);
      overflow:auto; font-size:.9rem; }
nav a { color:var(--muted); text-decoration:none; } nav a:hover { color:var(--accent); }
nav ul { list-style:none; padding-left:.8rem; margin:.2rem 0; } nav > ul { padding-left:0; }
nav .pages a { font-weight:600; color:var(--fg); } nav .pages a.here { color:var(--accent); }
#q { width:100%; padding:.45rem .6rem; border:1px solid var(--line); border-radius:6px; background:var(--bg);
     color:var(--fg); font:inherit; margin-bottom:.6rem; }
#hits { margin:0 0 .8rem; } #hits a { display:block; padding:.3rem .2rem; border-bottom:1px solid var(--line); color:var(--fg); }
#hits small { display:block; color:var(--muted); } #hits mark { background:var(--hit); color:inherit; }
main { flex:1; min-width:0; }
h1 { font-size:1.9rem; margin-top:0; } h2 { border-bottom:1px solid var(--line); padding-bottom:.3rem; margin-top:2.2rem; }
h3 code, h2 code { font-size:.95em; }
a { color:var(--accent); }
code { background:var(--code); padding:.1em .35em; border-radius:4px; font-size:.9em; }
pre { background:var(--code); padding:.9rem 1rem; border-radius:8px; overflow:auto; }
pre code { background:none; padding:0; }
table { border-collapse:collapse; display:block; overflow-x:auto; margin:1rem 0; }
th, td { border:1px solid var(--line); padding:.4rem .6rem; text-align:left; vertical-align:top; }
th { background:var(--code); }
blockquote { margin:1rem 0; padding:.6rem 1rem; border-left:4px solid var(--accent); background:var(--code); border-radius:0 6px 6px 0; }
.math-display { margin:1rem 0; overflow-x:auto; text-align:center; }
.cards { display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr)); gap:1rem; margin:1.5rem 0; }
.card { border:1px solid var(--line); border-radius:10px; padding:1rem; } .card h3 { margin:.1rem 0 .4rem; }
.card p { margin:0; color:var(--muted); }
.sig { font-family: ui-monospace, monospace; font-size:.9em; color:var(--muted); }
footer { color:var(--muted); font-size:.85rem; margin-top:3rem; }
@media (max-width: 860px) { .wrap { display:block; } nav { position:static; max-height:none; margin-bottom:1.5rem; } }
"""

SEARCH_JS = r"""
(function () {
  var q = document.getElementById('q'), out = document.getElementById('hits');
  if (!q || !window.NUCDB_SEARCH) return;
  function esc(s) {
    return s.replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; });
  }
  function mark(s, words) {
    // Treffer im Rohtext bestimmen und erst dann stückweise escapen (sonst zerfallen &amp; und <mark>)
    var low = s.toLowerCase(), on = [];
    for (var n = 0; n < s.length; n++) on.push(false);
    words.forEach(function (w) {
      for (var i = w ? low.indexOf(w) : -1; i >= 0; i = low.indexOf(w, i + 1))
        for (var k = i; k < i + w.length; k++) on[k] = true;
    });
    var res = '', i = 0;
    while (i < s.length) {
      var j = i;
      while (j < s.length && on[j] === on[i]) j++;
      var part = esc(s.slice(i, j));
      res += on[i] ? '<mark>' + part + '</mark>' : part;
      i = j;
    }
    return res;
  }
  function run() {
    var words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) { out.innerHTML = ''; return; }
    var hits = [];
    window.NUCDB_SEARCH.forEach(function (e) {
      var t = e.t.toLowerCase(), x = e.x.toLowerCase(), score = 0;
      for (var i = 0; i < words.length; i++) {
        var inT = t.indexOf(words[i]) >= 0, inX = x.indexOf(words[i]) >= 0;
        if (!inT && !inX) return;
        score += inT ? 10 : 1;
      }
      hits.push([score, e]);
    });
    hits.sort(function (a, b) { return b[0] - a[0]; });
    out.innerHTML = hits.slice(0, 40).map(function (h) {
      var e = h[1], i = e.x.toLowerCase().indexOf(words[0]);
      var snip = e.x.substr(Math.max(0, i - 40), 120);
      return '<a href="' + e.u + '">' + mark(e.t, words) + '<small>' + esc(e.p) + ' · ' + mark(snip, words) + '</small></a>';
    }).join('') || '<small>nichts gefunden</small>';
  }
  q.addEventListener('input', run);
  var m = location.search.match(/[?&]q=([^&]*)/);
  if (m) { q.value = decodeURIComponent(m[1].replace(/\+/g, ' ')); run(); }
})();
"""


# ---------------------------------------------------------------------------------------------
# Formeln
# ---------------------------------------------------------------------------------------------
_MATH_CACHE: dict[tuple[str, bool], str] = {}


def math_html(tex: str, display: bool) -> str:
    """TeX (mathtext) → eingebettetes SVG-Bild; das Bild trägt den TeX-Text als alt (Kopieren, Suche)."""
    key = (tex, display)
    if key not in _MATH_CACHE:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import mathtext
        from matplotlib.font_manager import FontProperties
        matplotlib.rcParams.update({"mathtext.fontset": "dejavusans", "svg.fonttype": "path",
                                    "svg.hashsalt": "nucdb"})
        buf = io.BytesIO()
        depth = mathtext.math_to_image("$" + tex + "$", buf, prop=FontProperties(size=13 if display else 12),
                                       format="svg")
        svg = re.sub(r"<metadata>.*?</metadata>", "", buf.getvalue().decode("utf-8"), flags=re.S)
        svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)
        src = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
        style = "" if display else f' style="vertical-align:-{depth:.1f}pt"'
        img = f'<img class="math" src="{src}" alt="{html.escape(tex)}"{style}>'
        _MATH_CACHE[key] = f'<div class="math-display">{img}</div>' if display else img
    return _MATH_CACHE[key]


_CODE = re.compile(r"(^```.*?^```|`[^`\n]+`)", re.S | re.M)
_DISPLAY = re.compile(r"\$\$(.+?)\$\$", re.S)
_INLINE = re.compile(r"(?<![\\$\w])\$([^$\n]+?)\$(?![\w$])")


def protect_math(text: str) -> tuple[str, list[str]]:
    """Formeln außerhalb von Code durch Platzhalter ersetzen (Markdown soll sie nicht anfassen)."""
    found: list[str] = []

    def put(h: str) -> str:
        found.append(h)
        return f"MATHPLACEHOLDER{len(found) - 1}X"

    parts = _CODE.split(text)
    for i in range(0, len(parts), 2):
        p = _DISPLAY.sub(lambda m: "\n\n" + put(math_html(" ".join(m.group(1).split()), True)) + "\n\n", parts[i])
        parts[i] = _INLINE.sub(lambda m: put(math_html(m.group(1).strip(), False)), p)
    return "".join(parts), found


def restore_math(body: str, found: list[str]) -> str:
    body = re.sub(r"<p>MATHPLACEHOLDER(\d+)X</p>", lambda m: found[int(m.group(1))], body)
    return re.sub(r"MATHPLACEHOLDER(\d+)X", lambda m: found[int(m.group(1))], body)


# ---------------------------------------------------------------------------------------------
# API-Referenz aus Docstrings
# ---------------------------------------------------------------------------------------------
def doc_to_md(doc: str | None) -> str:
    """Docstring (reST-Kleinigkeiten) → Markdown."""
    if not doc:
        return ""
    text = inspect.cleandoc(doc)
    text = re.sub(r":(?:meth|class|func|data|mod|attr|exc):`~?([^`]+)`", r"`\1`", text)
    text = re.sub(r"``([^`]+)``", r"`\1`", text)
    out: list[str] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"\s*:param (\w+):\s*(.*)", line)
        r = re.match(r"\s*:raises? (\w+):\s*(.*)", line)
        if m:
            out.append(f"- `{m.group(1)}`: {m.group(2)}")
        elif re.match(r"\s*:returns?:", line):
            out.append("- Rückgabe: " + line.split(":", 2)[2].strip())
        elif r:
            out.append(f"- Fehler `{r.group(1)}`: {r.group(2)}")
        elif line.rstrip().endswith("::"):
            head = line.rstrip()
            out.append(head[:-3] if head.endswith(" ::") else head[:-1])
            block: list[str] = []
            i += 1
            while i < len(lines) and (not lines[i].strip() or lines[i].startswith((" ", "\t"))):
                block.append(lines[i])
                i += 1
            while block and not block[-1].strip():
                block.pop()
            out += ["", "```", inspect.cleandoc("\n".join(block)), "```", ""]
            continue
        elif line.startswith(" ") and out and out[-1].startswith("- "):
            out[-1] += " " + line.strip()
        else:
            out.append(line)
        i += 1
    return "\n".join(out)


def _signature(obj) -> str:
    try:
        return str(inspect.signature(obj)).replace("'", "")
    except (TypeError, ValueError):
        return "(…)"


def _members(cls) -> list[tuple[str, object]]:
    out = []
    for name, member in cls.__dict__.items():
        if name.startswith("_"):
            continue
        if isinstance(member, (staticmethod, classmethod)):
            member = member.__func__
        if isinstance(member, property) or inspect.isfunction(member):
            out.append((name, member))
    return out


def api_markdown() -> str:
    import nucdb
    lines = ["# API-Referenz", "",
             f"Lese-API des Pakets `nucdb` {nucdb.__version__} (Spezifikation {nucdb.SCHEMA_VERSION}), erzeugt aus den "
             "Docstrings. Einstieg: `from nucdb import NucDB; db = NucDB()`; Überblick in der Spezifikation, "
             "Abschnitt 9. Gebraucht wird nur die Standardbibliothek.", ""]
    for name in nucdb.__all__:
        obj = getattr(nucdb, name)
        if inspect.ismodule(obj):
            lines += [f"## Modul `nucdb.{name}`", "", doc_to_md(obj.__doc__), ""]
            consts = [(k, v) for k, v in vars(obj).items()
                      if k.isupper() and not k.startswith("_") and isinstance(v, (int, float, str))]
            if consts:
                lines += ["| Name | Wert |", "|---|---|"] + [f"| `{k}` | `{v!r}` |" for k, v in consts] + [""]
            for fname, f in vars(obj).items():
                if fname.startswith("_") or not inspect.isfunction(f) or f.__module__ != obj.__name__:
                    continue
                lines += [f"### `{name}.{fname}`", "", f'<p class="sig">{html.escape(fname + _signature(f))}</p>', "",
                          doc_to_md(f.__doc__), ""]
        elif inspect.isclass(obj):
            kind = "Fehler" if issubclass(obj, BaseException) else "Klasse"
            lines += [f"## {kind} `{name}`", ""]
            if not issubclass(obj, BaseException):
                lines += [f'<p class="sig">{html.escape(name + _signature(obj))}</p>', ""]
            lines += [doc_to_md(obj.__doc__), ""]
            for mname, m in _members(obj):
                if isinstance(m, property):
                    lines += [f"### `{name}.{mname}`", "", "*Eigenschaft*", "", doc_to_md(m.__doc__), ""]
                else:
                    lines += [f"### `{name}.{mname}`", "",
                              f'<p class="sig">{html.escape(mname + _signature(m))}</p>', "", doc_to_md(m.__doc__), ""]
        elif inspect.isfunction(obj):
            lines += [f"## Funktion `{name}`", "", f'<p class="sig">{html.escape(name + _signature(obj))}</p>', "",
                      doc_to_md(obj.__doc__), ""]
        else:
            lines += [f"## Konstante `{name}`", "", f"`{name} = {obj!r}`", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------
# Seiten
# ---------------------------------------------------------------------------------------------
def index_markdown() -> str:
    import nucdb
    cards = "".join(f'<div class="card"><h3><a href="{h}">{html.escape(t)}</a></h3><p>{html.escape(d)}</p></div>'
                    for _s, h, t, d, _m in PAGES[1:])
    return f"""# NucDB – Dokumentation

NucDB ist eine Nukliddatenbank als Ordner mit JSON-Dateien, ein Python-Paket zum Lesen und ein Editor zum Nachschlagen,
Vergleichen und Pflegen. Diese Dokumentation gehört zu Version **{nucdb.__version__}** (Spezifikation
{nucdb.SCHEMA_VERSION}) und liegt dem Programm bei. Sie ist auf Deutsch; die Oberfläche gibt es auf Deutsch und Englisch.

<div class="cards">{cards}</div>

## Schnelleinstieg

- **Editor starten:** `nucdb editor`; F1 zeigt die Kurzanleitung, *Hilfe → Dokumentation* diese Seiten.
- **Ein Nuklid nachsehen:** im Tab „Nuklide“ `Co-60` tippen ([Handbuch, Editor](handbuch.html#4-editor)).
- **Eine Linie zuordnen:** Tab „Peak-Suche“ ([Handbuch](handbuch.html#peak-suche)); wie bewertet wird, steht in
  [Physik und Rechenwege, Abschnitt 7](physik.html#7-bewertung-in-der-peak-suche).
- **Aus einem eigenen Programm lesen:** `from nucdb import NucDB` ([API-Referenz](api.html),
  [Einbindung in die Tools](integration.html)).
- **Woher ein Wert kommt:** Jeder Wert nennt seine Quelle; Quellen und Lizenzen stehen im Tab „Quellen“ und in der
  [Spezifikation](spezifikation.html).

Das Suchfeld links durchsucht alle Seiten.
"""


def render(md_text: str, title: str, here: str, *, math: bool, digest: str, source_name: str,
           toc_depth: str = "2-3") -> tuple[str, str]:
    import markdown
    import nucdb
    found: list[str] = []
    if math:
        md_text, found = protect_math(md_text)
    md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists", "md_in_html"],
                           extension_configs={"toc": {"toc_depth": toc_depth}})
    body = restore_math(md.convert(md_text), found)
    for src, html_name, _t, _d, _m in PAGES:
        if src:
            body = body.replace(f"<code>{src}</code>", f'<a href="{html_name}"><code>{src}</code></a>')
            body = body.replace(f"<code>docs/{src}</code>", f'<a href="{html_name}"><code>docs/{src}</code></a>')
            body = re.sub(rf'href="(?:\.\./)?(?:docs/)?{re.escape(src)}(#[^"]*)?"',
                          lambda m, h=html_name: f'href="{h}{m.group(1) or ""}"', body)
    pages = "".join(f'<li><a href="{h}"{" class=here" if h == here else ""}>{html.escape(t)}</a></li>'
                    for _s, h, t, _d, _m in PAGES)
    origin = ("erzeugt mit <code>tools/build_docs.py</code>" if source_name == "tools/build_docs.py" else
              f"erzeugt aus <code>{html.escape(source_name)}</code> mit <code>tools/build_docs.py</code>")
    page = f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="nucdb-source" content="{digest}">
<title>NucDB – {html.escape(title)}</title><style>{CSS}</style></head>
<body><div class="wrap"><nav><input id="q" type="search" placeholder="Suchen …" aria-label="Suchen">
<div id="hits"></div><ul class="pages">{pages}</ul><hr>{md.toc}</nav>
<main>{body}<footer>NucDB {nucdb.__version__} · {origin}</footer></main>
</div><script src="search-index.js"></script><script src="search.js"></script></body></html>
"""
    return page, body


def sections(body: str, page: str, title: str) -> list[dict]:
    """Abschnitte (h1–h3 mit Text bis zur nächsten Überschrift) für die Suche."""
    out = []
    parts = re.split(r'<h([1-3]) id="([^"]+)">(.*?)</h\1>', body, flags=re.S)
    for i in range(1, len(parts) - 1, 4):
        head = re.sub(r"<[^>]+>", "", parts[i + 2])
        text = parts[i + 3] if i + 3 < len(parts) else ""
        text = re.sub(r'<img class="math"[^>]*alt="([^"]*)"[^>]*>', r" \1 ", text)
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
        out.append({"p": title, "t": html.unescape(head), "u": f"{page}#{parts[i + 1]}",
                    "x": " ".join(text.split())[:4000]})
    return out


def source_text(src: str, html_name: str) -> tuple[str, str]:
    """(Markdown, Herkunft) einer Seite."""
    if html_name == "index.html":
        return index_markdown(), "tools/build_docs.py"
    if html_name == "api.html":
        return api_markdown(), "Docstrings von nucdb"
    return (DOCS / src).read_text(encoding="utf-8"), f"docs/{src}"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build(out: Path = OUT) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.html"):
        old.unlink()
    index: list[dict] = []
    written = []
    for src, html_name, title, _d, math in PAGES:
        text, name = source_text(src, html_name)
        page, body = render(text, title, html_name, math=math, digest=digest(text), source_name=name,
                            toc_depth="2" if not src else "2-3")
        (out / html_name).write_text(page, encoding="utf-8", newline="\n")
        index += sections(body, html_name, title)
        written.append(out / html_name)
    (out / "search-index.js").write_text("window.NUCDB_SEARCH = " + json.dumps(index, ensure_ascii=False) + ";\n",
                                         encoding="utf-8", newline="\n")
    (out / "search.js").write_text(SEARCH_JS.lstrip(), encoding="utf-8", newline="\n")
    return written + [out / "search-index.js", out / "search.js"]


def main() -> None:
    for p in build():
        print(p.relative_to(ROOT))


if __name__ == "__main__":
    main()
