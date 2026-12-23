"""Apps öffnen am Mac: Adapter, Namenssuche und der feste Befehl ohne Modell."""

from pathlib import Path

import pytest

from jarvis_core.agent import befehle
from mcp_servers.pc import server
from mcp_servers.pc.mac import MacAdapter


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("Öffne die Disziplin-App", "Disziplin-App"),
        ("Öffne Spotify.", "Spotify"),
        ("Hey Jarvis, öffne bitte den Rechner", "Rechner"),
        ("Mach Notion auf", "Notion"),
        ("Öffne die App Visual Studio Code", "Visual Studio Code"),
    ],
)
def test_open_command_is_recognised(said: str, name: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is not None
    assert (found.befehl, found.text) == (befehle.Befehl.OPEN_APP, name)


@pytest.mark.parametrize(
    "said",
    ["Öffne Disziplin und trag 500 ml Wasser ein", "Wie öffne ich ein Konto?", "Starte Fokus"],
)
def test_other_sentences_are_not_an_open_command(said: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is None or found.befehl is not befehle.Befehl.OPEN_APP


def test_mac_adapter_lists_apps_with_german_names_and_hides_terminals(tmp_path: Path) -> None:
    for name in ("Calculator", "Spotify", "Terminal"):
        (tmp_path / f"{name}.app").mkdir()
    names = {e.name for e in MacAdapter([tmp_path]).start_menu()}
    assert names == {"Calculator", "Rechner", "Taschenrechner", "Spotify"}


def test_app_suffix_is_ignored_and_app_is_launched(monkeypatch: pytest.MonkeyPatch) -> None:
    launched: list[str] = []

    class Fake(MacAdapter):
        def launch(self, target: str) -> None:
            launched.append(target)

    monkeypatch.setattr(server, "_adapter", Fake([]))
    server.configure(["Disziplin=https://example.org"])
    try:
        assert server.open_app_data("Disziplin-App")["ok"] is True
        assert server.open_app_data("die unbekannte")["grund"] == "not_found"
    finally:
        server.configure([])
    assert launched == ["https://example.org"]
