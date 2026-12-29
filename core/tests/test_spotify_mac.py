""" "Spiele ... am Mac": nur das Spotify-Gerät des Mac, nie ein anderes (ADR-026, Nachtrag)."""

import pytest

from jarvis_core.agent import befehle
from mcp_servers.spotify import pc, server
from mcp_servers.spotify.client import Hit

HIT = Hit("track", "Back In Black", "AC/DC", "spotify:track:1")
SONG = "Spiele Back in Black von AC/DC"


class FakeClient:
    def __init__(self, devices: dict[str, str]) -> None:
        self.devices = devices
        self.played: list[str] = []

    def search(self, term: str, kind: str) -> list[Hit]:
        return [HIT]

    def device_named(self, name: str) -> str:
        return self.devices.get(name, "")

    def play(self, hit: Hit, device: str = "") -> None:
        self.played.append(device)


def forbidden(player: pc.Player, hit: Hit) -> bool:
    pytest.fail("am Mac nie zum PC")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    fake = FakeClient({"MacBook": "mac-id"})
    monkeypatch.setattr(server, "make_client", lambda: fake)
    monkeypatch.setattr(pc, "play_on_pc", forbidden)
    monkeypatch.setenv("SPOTIFY_MAC_DEVICE", "MacBook")
    server._previewed.clear()  # pyright: ignore[reportPrivateUsage]
    return fake


@pytest.mark.parametrize("said", [f"{SONG} am Mac", f"{SONG} auf dem MacBook."])
def test_sentence_names_the_mac(said: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is not None
    assert (found.befehl, found.text, found.app) == (
        befehle.Befehl.SONG,
        "Back in Black AC/DC",
        "mac",
    )


def test_without_the_mac_nothing_changes() -> None:
    found = befehle.parse_befehl(SONG)
    assert found is not None and found.app == ""


@pytest.mark.parametrize("said", [f"{SONG} am Mac", f"Am Mac: {SONG}"])
def test_mac_core_keeps_the_place(said: str) -> None:
    found = befehle.parse_befehl(befehle.without_mac(said))
    assert found is not None and found.app == "mac"


def test_plays_on_the_named_mac_and_says_so_before_asking(client: FakeClient) -> None:
    shown = server.preview_play_data("Back in Black AC/DC", "track", "mac")
    assert shown["vorschau"].endswith("am Mac.")
    result = server.play_data("Back in Black AC/DC", "track", "mac")
    assert result["ok"] is True and result["geraet"] == "Mac"
    assert client.played == ["mac-id"]


@pytest.mark.parametrize(("name", "reason"), [("", "mac_not_configured"), ("Weg", "mac_not_open")])
def test_never_falls_back_to_another_device(
    client: FakeClient, monkeypatch: pytest.MonkeyPatch, name: str, reason: str
) -> None:
    monkeypatch.setenv("SPOTIFY_MAC_DEVICE", name)
    for call in (server.preview_play_data, server.play_data):
        result = call("Back in Black AC/DC", "track", "mac")
        assert result["ok"] is False and result["grund"] == reason
    assert client.played == []


def test_unknown_device_is_refused(client: FakeClient) -> None:
    assert server.play_data("x", "track", "kueche")["ok"] is False
    assert client.played == []
