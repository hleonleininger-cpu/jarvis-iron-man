"""Spiele am Mac, höre am PC (Master 22.12.): PC wach, dann Wiedergabe und große Ansicht dort."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.api import create_app, spotify_show
from jarvis_core.config import Settings
from mcp_servers.pcnode import server as pcnode
from mcp_servers.spotify import pc, server
from mcp_servers.spotify.client import Hit, SpotifyClient, SpotifyError

HIT = Hit("track", "Mr. Brightside", "The Killers", "spotify:track:1")
TOKEN = "geheimes-token-123"


class FakeClient:
    def __init__(self, devices: list[str]) -> None:
        self.devices = devices  # Antwort je Nachfrage, "" = PC-Gerät (noch) nicht da
        self.played: list[str] = []

    def device_named(self, name: str) -> str:
        assert name == "GAMEPC"
        return self.devices.pop(0) if self.devices else ""

    def play(self, hit: Hit, device: str = "") -> None:
        self.played.append(device)


def _pc(monkeypatch: pytest.MonkeyPatch, shown: list[str], awake: bool = True) -> None:
    monkeypatch.setenv("SPOTIFY_PC_DEVICE", "GAMEPC")
    monkeypatch.setattr(pcnode, "status_data", lambda: {"ok": awake})
    monkeypatch.setattr(pcnode, "show_spotify_data", lambda: shown.append("show") or {"ok": True})
    monkeypatch.setattr(pc, "WAIT_SECONDS", 0.0)


def test_song_goes_to_the_awake_pc_and_is_shown_big(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []
    _pc(monkeypatch, shown)
    client = FakeClient(["pc-id"])
    assert pc.play_on_pc(client, HIT) is True
    assert client.played == ["pc-id"]
    assert shown == ["show"]


def test_closed_spotify_is_opened_first(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []
    _pc(monkeypatch, shown)
    client = FakeClient(["", "", "pc-id"])
    assert pc.play_on_pc(client, HIT) is True
    assert client.played == ["pc-id"]
    assert shown == ["show", "show"]


@pytest.mark.parametrize(("awake", "devices"), [(False, ["pc-id"]), (True, [])])
def test_sleeping_or_missing_pc_means_normal_playback(
    monkeypatch: pytest.MonkeyPatch, awake: bool, devices: list[str]
) -> None:
    _pc(monkeypatch, [], awake)
    client = FakeClient(devices)
    assert pc.play_on_pc(client, HIT) is False
    assert client.played == []


def test_without_pc_name_nothing_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SPOTIFY_PC_DEVICE", raising=False)
    monkeypatch.setattr(pcnode, "status_data", lambda: pytest.fail("darf nicht fragen"))
    assert pc.play_on_pc(FakeClient(["pc-id"]), HIT) is False


def test_play_data_reports_the_pc(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient([])
    client.search = lambda term, kind: [HIT]  # type: ignore[attr-defined]
    monkeypatch.setattr(server, "make_client", lambda: client)

    def on_pc(player: object, hit: Hit) -> bool:
        return True

    monkeypatch.setattr(pc, "play_on_pc", on_pc)
    server._previewed.clear()  # pyright: ignore[reportPrivateUsage]
    result = server.play_data("Mr. Brightside", "track")
    assert result["ok"] is True and result["geraet"] == "PC"
    assert client.played == []


def test_client_finds_the_device_by_name_and_plays_there() -> None:
    urls: list[str] = []

    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
        from mcp_servers.spotify.client import Response

        urls.append(url)
        if url.endswith("/api/token"):
            return Response(200, json.dumps({"access_token": "z", "expires_in": 3600}))
        if url.endswith("/me/player/devices"):
            devices = [{"id": "mac", "name": "MacBook"}, {"id": "pc", "name": "GamePC"}]
            return Response(200, json.dumps({"devices": devices}))
        return Response(204, "")

    client = SpotifyClient("cid", "r", transport, lambda _t: None)
    assert client.device_named("GAMEPC") == "pc"
    assert client.device_named("Fernseher") == ""
    client.play(HIT, "pc")
    assert urls[-1].endswith("/me/player/play?device_id=pc")


def test_show_endpoint_needs_token_from_outside(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(spotify_show, "show", lambda: "gross")
    phone = settings.model_copy(update={"phone_host": "100.101.102.103", "phone_token": False})
    app = create_app(phone, TestModel(), "test", api_token=TOKEN)
    base = "http://100.101.102.103:8765"
    with TestClient(app, base_url=base, client=("100.64.0.7", 50000)) as client:
        assert client.post("/v1/spotify/show").status_code == 401
        ok = client.post("/v1/spotify/show", headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.json() == {"status": "ok", "spotify": "gross"}


def test_show_is_a_no_op_outside_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spotify_show.sys, "platform", "linux")
    assert spotify_show.show() == "fehlt"
    assert SpotifyError("no_device").reason == "no_device"
