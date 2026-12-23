"""M17.3: Bildschirm am Mac (Attrappe statt osascript, screencapture und sips)."""

import json
from pathlib import Path

import pytest

from mcp_servers.screen.adapter import ScreenError
from mcp_servers.screen.mac import MacScreen


class FakeMac:
    def __init__(self, allowed: bool = True) -> None:
        self.allowed = allowed
        self.calls: list[list[str]] = []

    def run(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[0] == "osascript":
            windows = [
                {"id": 7, "app": "Safari", "titel": "Sparkasse Banking"},
                {"id": 9, "app": "Notizen", "titel": ""},
            ]
            return json.dumps({"freigabe": self.allowed, "fenster": windows})
        if args[0] == "screencapture":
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
