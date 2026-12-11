from nucdb.install import install_hint, requirement


def test_editable_source():
    r = requirement("chart", {"url": "file:///home/u/NucDB", "dir_info": {"editable": True}})
    assert r == '-e "/home/u/NucDB[chart]"'


def test_windows_path_and_git():
    assert "C:/Users/x y/NucDB[gui]" in requirement("gui", {"url": "file:///C:/Users/x%20y/NucDB", "dir_info": {}})
    r = requirement("chart", {"url": "https://github.com/a/b.git", "vcs_info": {"vcs": "git", "requested_revision": "v1"}})
    assert r == '"nucdb[chart] @ git+https://github.com/a/b.git@v1"'


def test_fallback_and_hint():
    assert "git+https://github.com/symbio-n0mad/NucDB.git" in requirement("chart", {})
    assert " -m pip install " in install_hint("chart")
