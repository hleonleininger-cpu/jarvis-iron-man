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
