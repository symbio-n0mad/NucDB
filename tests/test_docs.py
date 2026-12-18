"""HTML-Dokumentation (tools/build_docs.py): vorhanden, aktuell und im Paket."""

import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "nucdb" / "docs"
SOURCES = {"handbuch.html": "HANDBUCH.md", "physik.html": "PHYSIK.md", "spezifikation.html": "NUCDB-SPEC.md",
           "integration.html": "NUCDB-INTEGRATION.md"}


def _meta(page: str) -> str:
    m = re.search(r'<meta name="nucdb-source" content="([0-9a-f]+)">', (OUT / page).read_text(encoding="utf-8"))
    assert m, page
    return m.group(1)


def test_pages_exist():
    for page in ["index.html", "api.html", *SOURCES, "search-index.js", "search.js"]:
        assert (OUT / page).is_file(), f"{page} fehlt: python tools/build_docs.py"


def test_docs_up_to_date():
    """Nach Änderungen an docs/*.md: python tools/build_docs.py (und das Ergebnis committen)."""
    for page, src in SOURCES.items():
        text = (ROOT / "docs" / src).read_text(encoding="utf-8")
        assert _meta(page) == hashlib.sha256(text.encode("utf-8")).hexdigest(), \
            f"docs/{src} geändert, {page} nicht neu gebaut: python tools/build_docs.py"


def test_formulas_rendered():
    html = (OUT / "physik.html").read_text(encoding="utf-8")
    assert html.count('class="math"') > 50
    assert "$$" not in re.sub(r"<(pre|code)>.*?</\1>", "", html, flags=re.S)


def test_package_data():
    py = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"docs/*.html"' in py and '"docs/*.js"' in py


def test_local_docs_found():
    pytest.importorskip("PySide6")
    from nucdb.gui import help
    assert help.local_docs() == OUT / "index.html"
    assert help.local_docs("physik.html") == OUT / "physik.html"
    assert help.local_docs("fehlt.html") is None
