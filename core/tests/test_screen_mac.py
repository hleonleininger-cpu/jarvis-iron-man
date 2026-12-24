"""M17.3: Bildschirm am Mac (Attrappe statt osascript, screencapture und sips)."""

import json
from pathlib import Path
from typing import Any

import pytest

from mcp_servers.screen.adapter import Area, ScreenError
from mcp_servers.screen.mac import MacScreen

WINDOWS = [
    {"id": 7, "pid": 50, "app": "Safari", "titel": "Sparkasse Banking", "breite": 900,
     "hoehe": 700, "da": True},
    {"id": 9, "pid": 60, "app": "Notizen", "titel": "", "breite": 900, "hoehe": 700, "da": True},
]  # fmt: skip


class FakeMac:
    def __init__(
        self,
        allowed: bool = True,
        windows: list[dict[str, Any]] = WINDOWS,
        front: list[int] | None = None,
        locked: bool = False,
        fails: bool = False,
    ) -> None:
        self.allowed = allowed
        self.windows = windows
        self.front = front or []  # Prozesse, vorderster zuerst
        self.locked = locked
        self.fails = fails
        self.calls: list[list[str]] = []

    def run(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[0] == "osascript":
            return json.dumps(
                {"freigabe": self.allowed, "gesperrt": self.locked, "fenster": self.windows}
            )
        if args[:2] == ["lsappinfo", "visibleProcessList"]:
            return " ".join(f'ASN:0x0-0x{pid:x}-"App_{pid}":' for pid in self.front)
        if args[0] == "lsappinfo":
            return f"    pid = {int(args[-1].rpartition('0x')[2], 16)} !signalled"
        if args[0] == "screencapture":
            if self.fails:
                raise ScreenError("kein Bild")
            Path(args[-1]).write_bytes(b"PNG-Bild")
        return ""

    def of(self, program: str) -> list[str]:
        return next(call for call in self.calls if call[0] == program)


def test_windows_are_listed_front_first_with_their_app() -> None:
    screen = MacScreen(FakeMac().run)
    assert screen.window_titles() == ["Safari Sparkasse Banking", "Notizen"]
    assert screen.foreground_title() == "Safari Sparkasse Banking"


def test_without_the_permission_nothing_is_read() -> None:
    mac = FakeMac(allowed=False)
    with pytest.raises(ScreenError, match="Bildschirmaufnahme"):
        MacScreen(mac.run).picture("bildschirm")
    assert [call[0] for call in mac.calls] == ["osascript"]  # nichts aufgenommen


@pytest.mark.parametrize(("area", "flag"), [("fenster", ["-l", "7"]), ("bildschirm", ["-m"])])
def test_picture_is_scaled_down_and_leaves_no_file(area: str, flag: list[str]) -> None:
    mac = FakeMac()
    assert MacScreen(mac.run).picture(area) == b"PNG-Bild"  # pyright: ignore[reportArgumentType]
    shot = mac.of("screencapture")
    assert "-x" in shot and " ".join(flag) in " ".join(shot)
    assert mac.of("sips")[1:3] == ["-Z", "1600"]
    assert not Path(shot[-1]).exists()


def test_text_recognition_is_not_offered_on_the_mac() -> None:
    with pytest.raises(ScreenError, match="Mac"):
        MacScreen(FakeMac().run).capture("fenster")


BEHIND = [
    {"id": 3, "pid": 50, "app": "Safari", "titel": "", "breite": 500, "hoehe": 500, "da": False},
    {"id": 4, "pid": 50, "app": "Safari", "titel": "Rezepte", "breite": 1440, "hoehe": 900,
     "da": False},
    {"id": 5, "pid": 60, "app": "Notizen", "titel": "Einkauf", "breite": 800, "hoehe": 600,
     "da": False},
]  # fmt: skip


def behind_hud(**kwargs: Any) -> FakeMac:
    """ "Hey Jarvis" holt das HUD als Vollbild nach vorn, die Apps liegen dahinter."""
    hud = {"id": 1, "pid": 40, "app": "JARVIS HUD", "titel": "JARVIS HUD", "breite": 1440,
           "hoehe": 900, "da": True}  # fmt: skip
    return FakeMac(windows=[*BEHIND, hud], front=[40, 60, 50], **kwargs)


@pytest.mark.parametrize("area", ["fenster", "bildschirm"])
def test_behind_the_hud_the_app_used_last_is_seen(area: Area) -> None:
    mac = behind_hud()
    screen = MacScreen(mac.run)
    assert screen.foreground_title() == "Notizen Einkauf"
    assert screen.window_titles() == ["Notizen Einkauf"]  # danach fragt die Sperrliste
    screen.picture(area)
    assert "-l 5" in " ".join(mac.of("screencapture"))


def test_windows_without_a_title_are_never_seen_behind_the_hud() -> None:
    """Ohne Titel ließe sich die Sperrliste nicht prüfen."""
    mac = behind_hud()
    mac.front = [40, 50]
    assert MacScreen(mac.run).window_titles() == ["Safari Rezepte"]


def test_a_failed_look_behind_the_hud_says_what_helps() -> None:
    mac = behind_hud(fails=True)
    with pytest.raises(ScreenError, match="Öffne Notizen am Mac"):
        MacScreen(mac.run).picture("bildschirm")


def test_with_nothing_behind_the_hud_the_screen_itself_is_seen() -> None:
    mac = behind_hud()
    mac.front = [40]
    MacScreen(mac.run).picture("bildschirm")
    assert "-m" in mac.of("screencapture")


def test_a_locked_mac_shows_nothing() -> None:
    mac = behind_hud(locked=True)
    with pytest.raises(ScreenError, match="gesperrt"):
        MacScreen(mac.run).picture("bildschirm")
    assert [call[0] for call in mac.calls] == ["osascript"]
