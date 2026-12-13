"""jarvis notion discover: Variablennamen, Berichtsformat, Fehlerfälle, Attrappen-Integration."""

import json
import tomllib
from typing import Any

import keyring
import pytest
import typer

from jarvis_core.cli import main as cli_main
from jarvis_core.config import Settings
from mcp_servers.doubles import notion as double
from mcp_servers.notion import server
from mcp_servers.notion.client import NotionClient, Response
from mcp_servers.notion.discover import (
    NO_DATABASES_HINT,
    DiscoveredDatabase,
    discover_databases,
    env_name_for,
    format_report,
    toml_block,
)
from tests.test_calendar_server import MemoryKeyring

TOKEN = "ntn_supergeheim123"
ID_A = "00000000-0000-0000-0000-0000000000a1"
ID_B = "00000000-0000-0000-0000-0000000000a2"


def _client(results: list[dict[str, Any]], **extra: Any) -> NotionClient:
    body = json.dumps({"results": results, "has_more": False, **extra})
    return NotionClient(TOKEN, transport=lambda m, u, h, b: Response(200, body))


def _source(source_id: str, title: str) -> dict[str, Any]:
    return {"object": "data_source", "id": source_id, "title": [{"plain_text": title}]}


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Mission Control", "NOTION_DB_MISSION_CONTROL"),
        ("Academy", "NOTION_DB_ACADEMY"),
        ("Reading Vault (Academy)", "NOTION_DB_READING_VAULT_ACADEMY"),
        ("Schulmissionen", "NOTION_DB_SCHULMISSIONEN"),
        ("Übungen & Größen", "NOTION_DB_UEBUNGEN_GROESSEN"),
        ("  --  ", "NOTION_DB_DATENBANK"),
        ("🚀 Forge", "NOTION_DB_FORGE"),
        ("a/b\\c.d", "NOTION_DB_A_B_C_D"),
    ],
)
def test_variable_names_from_titles(title: str, expected: str) -> None:
    assert env_name_for(title) == expected


def test_discover_sorts_dedupes_names_and_skips_broken_items() -> None:
    client = _client(
        [
            _source(ID_B, "Vault"),
            _source(ID_A, "Mission Control"),
            _source("00000000-0000-0000-0000-0000000000a3", "Vault"),
            {"object": "data_source", "title": []},  # ohne ID -> übersprungen
            {"id": "00000000-0000-0000-0000-0000000000a4", "name": "Nur Name"},
            {"id": "00000000-0000-0000-0000-0000000000a5", "title": []},
        ]
    )
    found = discover_databases(client)
    assert [(d.title, d.env_name) for d in found] == [
        ("Mission Control", "NOTION_DB_MISSION_CONTROL"),
        ("Nur Name", "NOTION_DB_NUR_NAME"),
        ("Unbenannt", "NOTION_DB_UNBENANNT"),
        ("Vault", "NOTION_DB_VAULT"),
        ("Vault", "NOTION_DB_VAULT_2"),
    ]


def test_toml_block_is_valid_toml_and_loads_into_settings() -> None:
    dbs = [
        DiscoveredDatabase("Mission Control", ID_A, "NOTION_DB_MISSION_CONTROL"),
        DiscoveredDatabase("Academy", ID_B, "NOTION_DB_ACADEMY"),
    ]
    parsed = tomllib.loads(toml_block(dbs))
    notion = parsed["mcp_servers"]["notion"]
    assert notion["env"] == {"NOTION_DB_MISSION_CONTROL": ID_A, "NOTION_DB_ACADEMY": ID_B}
    assert notion["tools"] == {
        "notion_search": "READ", "notion_query": "READ", "notion_get": "READ",
    }  # fmt: skip
    config = Settings.model_validate({"mcp_servers": parsed["mcp_servers"]}).mcp_servers["notion"]
    assert config.env["NOTION_DB_ACADEMY"] == ID_B and config.args == ["-m", "mcp_servers.notion"]


def test_report_format() -> None:
    report = format_report(
        [DiscoveredDatabase("Mission Control", ID_A, "NOTION_DB_MISSION_CONTROL")]
    )
    assert "Gefundene Notion-Datenbanken: 1" in report
    assert (
        f"data_source_id: {ID_A}" in report
        and "Variable:       NOTION_DB_MISSION_CONTROL" in report
    )
    assert (
        "[mcp_servers.notion.env]" in report and f'NOTION_DB_MISSION_CONTROL = "{ID_A}"' in report
    )
    assert "core/jarvis.toml" in report


def test_empty_list_gives_share_hint() -> None:
    assert discover_databases(_client([])) == []
    assert format_report([]) == NO_DATABASES_HINT
    assert "Teile deine Datenbanken in Notion mit der Integration" in NO_DATABASES_HINT


def test_search_is_a_read_only_request_with_fixed_body() -> None:
    seen: list[tuple[str, str, dict[str, Any]]] = []

    def spy(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Response:
        seen.append((method, url, json.loads(body or b"{}")))
        return Response(200, json.dumps({"results": [], "has_more": False}))

    discover_databases(NotionClient(TOKEN, transport=spy))
    method, url, body = seen[0]
    assert (method, url.endswith("/v1/search")) == ("POST", True)
    assert body == {"filter": {"property": "object", "value": "data_source"}, "page_size": 100}


# ------------------------------------------------------------------------------------- CLI
def _run(capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = 0
    try:
        cli_main.notion_discover()
    except typer.Exit as exit_info:
        code = exit_info.exit_code
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture(autouse=True)
def _settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_main, "load_settings", lambda: Settings())


def test_cli_without_token_points_to_secrets_command(capsys: pytest.CaptureFixture[str]) -> None:
    keyring.set_keyring(MemoryKeyring())
    code, out, err = _run(capsys)
    assert code == 1 and out == ""
    assert "jarvis secrets set notion" in err and "Traceback" not in err


@pytest.mark.parametrize(
    ("status", "needle"),
    [(401, "abgelehnt"), (500, "nicht erreichbar"), (429, "begrenzt")],
)
def test_cli_errors_are_clean_and_never_show_the_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], status: int, needle: str
) -> None:
    client = NotionClient(TOKEN, transport=lambda m, u, h, b: Response(status, "{}"))
    monkeypatch.setattr(server, "make_client", lambda: client)
    code, out, err = _run(capsys)
    assert code == 1 and needle in err and "Traceback" not in err
    assert TOKEN not in out + err


def test_cli_network_down(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def down(m: str, u: str, h: dict[str, str], b: bytes | None) -> Response:
        raise ConnectionError("x")

    monkeypatch.setattr(server, "make_client", lambda: NotionClient(TOKEN, transport=down))
    code, _, err = _run(capsys)
    assert code == 1 and "nicht erreichbar" in err


def test_cli_nothing_shared_prints_hint(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(server, "make_client", lambda: _client([]))
    code, out, _ = _run(capsys)
    assert code == 0 and "Teile deine Datenbanken in Notion mit der Integration" in out
    assert "[mcp_servers.notion" not in out


def test_cli_discover_against_the_notion_double(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("NOTION_DB_MISSION_CONTROL", ID_A)
    monkeypatch.setenv("NOTION_DB_ACADEMY", ID_B)
    transport = double.make_transport()
    monkeypatch.setattr(server, "make_client", lambda: NotionClient(TOKEN, transport=transport))
    code, out, err = _run(capsys)
    assert code == 0 and err == ""
    assert f"data_source_id: {ID_A}" in out and f"data_source_id: {ID_B}" in out
    assert "NOTION_DB_MISSION_CONTROL" in out and "NOTION_DB_ACADEMY_READING_VAULT" in out
    block = out[out.index("[mcp_servers.notion]") :]
    env = tomllib.loads(block)["mcp_servers"]["notion"]["env"]
    assert env == {
        "NOTION_DB_MISSION_CONTROL": ID_A,
        "NOTION_DB_ACADEMY_READING_VAULT": ID_B,
    }
    assert TOKEN not in out
