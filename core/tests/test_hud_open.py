"""HUD am PC öffnen (Design 22.12.): nur diese eine Aktion, von außen nur mit Token."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.api import create_app, hud
from jarvis_core.config import Settings
from mcp_servers.pcnode import hud as ask_hud
from mcp_servers.pcnode import server

TOKEN = "geheimes-token-123"
TAILNET = "100.101.102.103"


def _remote(settings: Settings, token: str | None, **update: Any) -> TestClient:
    phone = settings.model_copy(update={"phone_host": TAILNET, **update})
    app = create_app(phone, TestModel(), "test", api_token=token)
    return TestClient(app, base_url=f"http://{TAILNET}:8765", client=("100.64.0.7", 50000))


def test_remote_needs_token_even_if_phone_token_is_off(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[bool] = []
    monkeypatch.setattr(hud, "start_hud", lambda: opened.append(True) or "gestartet")
    with _remote(settings, TOKEN, phone_token=False) as client:
        assert client.post("/v1/hud/open").status_code == 401
        assert opened == []
        ok = client.post("/v1/hud/open", headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.json() == {"status": "ok", "hud": "gestartet"}
    assert opened == [True]


def test_remote_is_refused_without_configured_token(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hud, "start_hud", lambda: pytest.fail("darf nicht starten"))
    with _remote(settings, None, phone_token=False) as client:
        assert client.post("/v1/hud/open").status_code == 403


def test_start_hud_only_starts_the_built_app_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []
    exe = tmp_path / "jarvis-hud.exe"
    monkeypatch.setattr(hud, "HUD_EXE", exe)

    def launch(path: Path) -> None:
        started.append([str(path)])

    monkeypatch.setattr(hud, "_launch", launch)
    monkeypatch.setattr(hud, "_running", lambda: False)
    assert hud.start_hud() == "fehlt"
    exe.write_bytes(b"")
    assert hud.start_hud() == "gestartet"
    monkeypatch.setattr(hud, "_running", lambda: True)
    assert hud.start_hud() == "gezeigt"
    assert started == [[str(exe)]]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("button returned:Ja, gave up:false", 1),
        ("button returned:Nein, gave up:false", 0),
        ("button returned:, gave up:true", 0),
    ],  # fmt: skip
)
def test_mac_asks_and_opens_only_after_yes(
    monkeypatch: pytest.MonkeyPatch, reply: str, expected: int
) -> None:
    calls: list[str] = []

    def send(method: str, url: str, token: str, body: dict[str, object] | None, t: float) -> bytes:
        calls.append(url)
        return b'{"status": "ok", "hud": "gestartet"}'

    monkeypatch.setattr(server, "load_access", lambda: (f"http://{TAILNET}:8765", TOKEN))
    ask_hud.run(send, lambda: reply)
    assert sum(url.endswith("/v1/hud/open") for url in calls) == expected


def test_mac_does_not_ask_when_pc_is_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    def send(*_: object) -> bytes:
        raise OSError

    monkeypatch.setattr(server, "load_access", lambda: (f"http://{TAILNET}:8765", TOKEN))
    ask_hud.run(send, lambda: pytest.fail("darf nicht fragen"))
