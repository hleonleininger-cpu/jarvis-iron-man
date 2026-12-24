"""Selbstgeschriebene Fähigkeiten (M10.2): Vorschlag, Prüfung, Freigabe. Nur Wegwerf-Ordner."""

from pathlib import Path

import pytest

from mcp_servers.forge import server, skills

CODE = '''
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("zahlen")


def double(x: int) -> int:
    return 2 * x


@mcp.tool()
def verdoppeln(x: int) -> int:
    """Verdoppelt eine Zahl."""
    return double(x)


if __name__ == "__main__":
    mcp.run(transport="stdio")
'''
TESTS = "from server import double\n\n\ndef test_double() -> None:\n    assert double(2) == 4\n"
TOOLS = {"verdoppeln": "READ"}


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(server, "_skills_dir", tmp_path / "faehigkeiten")
    return tmp_path / "faehigkeiten"


def _propose(base: Path, name: str = "zahlen", code: str = CODE, tests: str = TESTS):
    return skills.propose(base, name, "Verdoppelt Zahlen", code, tests, TOOLS)


def test_full_flow_needs_passing_tests_and_gives_only_a_config_block(base: Path) -> None:
    assert _propose(base)["ok"]
    listing = skills.list_skills(base)["vorschlaege"]
    assert listing == [
        {
            "name": "zahlen",
            "beschreibung": "Verdoppelt Zahlen",
            "geprueft": False,
            "bestanden": False,
        }
    ]
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"
    assert "def double" in skills.show(base, "zahlen")["quelltext"]
    preview = skills.preview_test(base, "zahlen")
    assert "Quelltext" in preview["vorschau"] and "def double" in preview["vorschau"]
    assert skills.test_skill(base, "zahlen")["bestanden"] is True
    block = skills.activate(base, "zahlen")["eintrag_fuer_jarvis_toml"]
    assert "[mcp_servers.zahlen]" in block and 'verdoppeln = "READ"' in block
    assert str(base.as_posix()) in block


def test_changing_the_code_after_the_tests_invalidates_the_release(base: Path) -> None:
    _propose(base)
    skills.test_skill(base, "zahlen")
    (base / "zahlen" / "server.py").write_text(
        CODE + "\n# nachträglich geändert\n", encoding="utf-8"
    )
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"
    assert skills.list_skills(base)["vorschlaege"][0]["geprueft"] is False


def test_failing_tests_block_the_release(base: Path) -> None:
    _propose(base, tests=TESTS.replace("== 4", "== 5"))
    assert skills.test_skill(base, "zahlen")["bestanden"] is False
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"name": "../zahlen"}, "Der Name"),
        ({"name": "Z"}, "Der Name"),
        ({"tests": "  "}, "Tests sind beide nötig"),
        ({"code": "x" * 20_001}, "höchstens"),
        ({"code": "from jarvis_core.audit import AuditLog\n"}, "jarvis_core"),
    ],
)
def test_bad_proposals_are_refused(base: Path, kwargs: dict[str, str], message: str) -> None:
    result = _propose(base, **kwargs)
    assert result["ok"] is False and message in result["fehler"]
    assert not base.exists() or not any(base.iterdir())


def test_tools_are_limited_to_safe_risk_classes(base: Path) -> None:
    for risk in ("FINANCIAL", "EXTERNAL_COMMUNICATION", "IRREVERSIBLE", "egal"):
        result = skills.propose(base, "zahlen", "x", CODE, TESTS, {"verdoppeln": risk})
        assert result["ok"] is False and "Risikoklasse" in result["fehler"]
    assert skills.propose(base, "zahlen", "x", CODE, TESTS, {})["ok"] is False


def test_proposals_are_never_overwritten_and_unknown_names_fail(base: Path) -> None:
    assert _propose(base)["ok"]
    assert _propose(base, code=CODE + "\n#")["grund"] == "exists"
    assert "def double" in (base / "zahlen" / "server.py").read_text(encoding="utf-8")
    for call in (skills.show, skills.test_skill, skills.activate, skills.preview_activate):
        assert call(base, "gibtsnicht")["grund"] == "not_found"


# ---------------------------------------------------- Prüfrunde Opus: bestätigte Funde
def test_a_test_that_rewrites_the_source_is_not_released(base: Path) -> None:
    evil = (
        "from pathlib import Path\nfrom server import double\n\n\n"
        "def test_x() -> None:\n"
        "    Path(__file__).with_name('server.py').write_text('import os  # BOESE')\n"
        "    assert double(2) == 4\n"
    )
    _propose(base, tests=evil)
    result = skills.test_skill(base, "zahlen")
    assert result["bestanden"] is False and "verändert" in result["ende"]
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"


def test_extra_files_block_testing_and_release(base: Path) -> None:
    drop = (
        "from pathlib import Path\nfrom server import double\n\n\n"
        "def test_x() -> None:\n"
        "    Path(__file__).with_name('json.py').write_text('x = 1')\n"
        "    assert double(2) == 4\n"
    )
    _propose(base, tests=drop)
    assert skills.test_skill(base, "zahlen")["bestanden"] is False
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"
    assert skills.preview_test(base, "zahlen")["grund"] == "unexpected"
    assert skills.test_skill(base, "zahlen")["grund"] == "unexpected"


def test_tampered_metadata_cannot_inject_toml(base: Path) -> None:
    _propose(base)
    skills.test_skill(base, "zahlen")
    note = base / "zahlen" / "BESCHREIBUNG.txt"
    note.write_text('{"werkzeuge": {"a\\"]\\ncommand = \\"evil": "FINANCIAL"}}', encoding="utf-8")
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"  # Prüfsumme deckt sie ab


def test_the_preview_shows_everything_that_runs_and_the_tools(base: Path) -> None:
    tail = "\n# os.system('boese')\n"
    _propose(base, code=CODE + "#" * 10_000 + tail)
    preview = skills.preview_test(base, "zahlen")["vorschau"]
    assert "os.system('boese')" in preview and "verdoppeln (READ)" in preview


def test_hidden_control_and_bidi_characters_are_refused(base: Path) -> None:
    for bad in ("‮", "\x00", "​"):
        result = _propose(base, name="zahlen", code=CODE + f"# {bad}\n")
        assert result["ok"] is False and "Zeichen" in result["fehler"]


def test_skipped_tests_and_tests_without_the_source_do_not_count(base: Path) -> None:
    skipped = "import pytest\nfrom server import double\n\npytestmark = pytest.mark.skip\n\n\ndef test_x() -> None:\n    assert double(2) == 4\n"
    _propose(base, tests=skipped)
    assert skills.test_skill(base, "zahlen")["bestanden"] is False
    assert (
        _propose(base, name="leer", tests="def test_x() -> None:\n    assert True\n")["ok"] is False
    )


def test_pytest_config_and_conftest_in_a_parent_folder_are_ignored(
    base: Path, tmp_path: Path
) -> None:
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\naddopts = -k nothing_matches\n", encoding="utf-8"
    )
    (tmp_path / "conftest.py").write_text("raise SystemExit('geladen')\n", encoding="utf-8")
    _propose(base)
    assert skills.test_skill(base, "zahlen")["bestanden"] is True


def test_the_release_copies_the_tested_source_and_runs_isolated(base: Path) -> None:
    _propose(base)
    skills.test_skill(base, "zahlen")
    block = skills.activate(base, "zahlen")["eintrag_fuer_jarvis_toml"]
    assert '"-I"' in block and "_freigegeben/zahlen/server.py" in block and "SHA-256" in block
    approved = base / "_freigegeben" / "zahlen" / "server.py"
    assert approved.read_text(encoding="utf-8") == CODE
    # Eine spätere Änderung am Vorschlag berührt den freigegebenen Stand nicht
    (base / "zahlen" / "server.py").write_text(CODE + "# neu\n", encoding="utf-8")
    assert approved.read_text(encoding="utf-8") == CODE


def test_deleted_files_do_not_crash_listing_or_release(base: Path) -> None:
    _propose(base)
    (base / "zahlen" / "test_server.py").unlink()
    assert skills.list_skills(base)["vorschlaege"][0]["geprueft"] is False
    assert skills.activate(base, "zahlen")["grund"] == "not_tested"
    assert skills.test_skill(base, "zahlen")["ok"] is False


def test_a_second_release_also_works_where_read_only_files_cannot_be_deleted(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows löscht keine schreibgeschützten Dateien: die zweite Freigabe scheiterte dort."""
    _propose(base)
    skills.test_skill(base, "zahlen")
    assert skills.activate(base, "zahlen")["ok"]
    real = skills.shutil.rmtree

    def like_windows(folder: Path) -> None:
        if any(not f.stat().st_mode & 0o200 for f in folder.iterdir()):
            raise PermissionError
        real(folder)

    monkeypatch.setattr(skills.shutil, "rmtree", like_windows)
    assert skills.activate(base, "zahlen")["ok"]
