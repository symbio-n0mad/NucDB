import pytest

pytest.importorskip("PySide6")

from nucdb.gui import dbchoice  # noqa: E402
from nucdb.locate import PACKAGE_DATA, packaged_database  # noqa: E402


def test_resolve_modes(tmp_path):
    assert packaged_database() == PACKAGE_DATA
    assert dbchoice.resolve("bundled") == PACKAGE_DATA
    assert dbchoice.resolve("folder", str(tmp_path)) is None
    (tmp_path / "manifest.json").write_text("{}")
    assert dbchoice.resolve("folder", str(tmp_path)) == tmp_path
    assert dbchoice.resolve("auto") is not None
    assert dbchoice.describe(PACKAGE_DATA) == "mitgeliefert"
