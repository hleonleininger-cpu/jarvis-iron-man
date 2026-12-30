"""Das Startlied zur Begrüßung ausblenden (ADR-062): nur das eigene, die Lautstärke kommt in jedem
Fall zurück."""

from dataclasses import replace
from typing import Any

import pytest

from jarvis_core.policy.engine import START_SONG_ARGS
from mcp_servers.spotify import server
from mcp_servers.spotify.client import PlayerState, SpotifyError

SONG = PlayerState("Back In Black", "AC/DC", True, "mac-id", "MacBook", 60, True)


class Mac:
    """Spotify-Attrappe. `states`: was die aufeinanderfolgenden Abfragen sehen."""

    def __init__(self, *states: PlayerState | None, fail: dict[str, Any] | None = None) -> None:
        self.states = list(states or (SONG,))
        self.fail = fail or {}  # Schritt -> Ausnahme, ab wann sie kommt
        self.did: list[tuple[Any, ...]] = []

    def player(self) -> PlayerState | None:
        self.did.append(("abfrage",))
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def volume(self, percent: int, device: str = "") -> None:
        assert device == "mac-id"
        self.did.append(("laut", percent))
        if "volume" in self.fail:
            times, error = self.fail["volume"]
            if len([d for d in self.did if d[0] == "laut"]) in times:
                raise error

    def pause(self, device: str = "") -> None:
        assert device == "mac-id"
        self.did.append(("pause",))
        if "pause" in self.fail:
            raise self.fail["pause"]


def _fade(monkeypatch: pytest.MonkeyPatch, mac: Mac) -> dict[str, Any]:
    monkeypatch.setattr(server, "make_client", lambda: mac)
    monkeypatch.setenv("SPOTIFY_MAC_DEVICE", "MacBook")
    server.forget_ready()
    return server.fade_data(sleep=lambda _: None)


def test_the_song_is_the_one_of_the_policy() -> None:
    here = {"suchbegriff": server.START_SONG, "von": server.START_ARTIST}
    assert here.items() <= START_SONG_ARGS.items()


def test_quieter_in_steps_then_pause_then_the_old_volume(monkeypatch: pytest.MonkeyPatch) -> None:
    mac = Mac()
    assert _fade(monkeypatch, mac) == {"ok": True, "pausiert": True}
    assert mac.did == [
        ("abfrage",),
        *[("laut", n) for n in (42, 27, 15, 6)],
        ("abfrage",),
        ("pause",),
        ("laut", 60),
    ]


@pytest.mark.parametrize(
    "state",
    [
        None,
        replace(SONG, playing=False),
        replace(SONG, title="Thunderstruck"),
        replace(SONG, artist="Coverband"),
        replace(SONG, device_name="iPhone"),
    ],
)
def test_anything_else_is_not_touched(
    monkeypatch: pytest.MonkeyPatch, state: PlayerState | None
) -> None:
    mac = Mac(state)
    assert _fade(monkeypatch, mac) == {"ok": True, "pausiert": False}
    assert mac.did == [("abfrage",)]


@pytest.mark.parametrize(
    "later",
    [replace(SONG, title="Thunderstruck"), replace(SONG, playing=False), None],
)
def test_changed_during_the_fade_no_pause_but_the_volume_returns(
    monkeypatch: pytest.MonkeyPatch, later: PlayerState | None
) -> None:
    mac = Mac(SONG, later)
    assert _fade(monkeypatch, mac) == {"ok": True, "pausiert": False}
    assert ("pause",) not in mac.did and mac.did[-1] == ("laut", 60)


@pytest.mark.parametrize("state", [replace(SONG, adjustable=False), replace(SONG, volume=None)])
def test_without_volume_control_it_just_pauses(
    monkeypatch: pytest.MonkeyPatch, state: PlayerState
) -> None:
    mac = Mac(state)
    assert _fade(monkeypatch, mac) == {"ok": True, "pausiert": True}
    assert mac.did == [("abfrage",), ("pause",)]


def test_a_refused_volume_step_still_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    mac = Mac(fail={"volume": ((1,), SpotifyError("restricted"))})
    assert _fade(monkeypatch, mac) == {"ok": True, "pausiert": True}
    assert mac.did[-2:] == [("pause",), ("laut", 60)]


def test_a_failed_pause_restores_the_volume(monkeypatch: pytest.MonkeyPatch) -> None:
    mac = Mac(fail={"pause": SpotifyError("unavailable")})
    assert _fade(monkeypatch, mac)["ok"] is False
    assert mac.did[-1] == ("laut", 60)


@pytest.mark.parametrize("error", [RuntimeError("x"), KeyboardInterrupt()])
def test_any_crash_restores_the_volume(
    monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    mac = Mac(fail={"volume": ((3,), error)})
    with pytest.raises(type(error)):
        _fade(monkeypatch, mac)
    assert mac.did[-1] == ("laut", 60) and ("pause",) not in mac.did


def test_restoring_is_tried_again_and_admitted_if_it_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mac = Mac(fail={"volume": ((5,), SpotifyError("rate_limited"))})  # nur das erste Zurück
    assert _fade(monkeypatch, mac) == {"ok": True, "pausiert": True}
    assert mac.did[-2:] == [("laut", 60), ("laut", 60)]
    mac = Mac(fail={"volume": ((5, 6, 7), SpotifyError("rate_limited"))})
    assert _fade(monkeypatch, mac)["ok"] is False
