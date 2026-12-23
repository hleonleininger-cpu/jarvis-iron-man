"""PC-Pflege (M17.4): Autostart zeigen und abschalten, alte Temp-Dateien löschen, Nutzungszeit.
Registry und Uhr sind Attrappen, Dateien liegen nur im Testordner."""

import contextlib
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mcp_servers.pc import pflege
from mcp_servers.system import nutzung


class FakeRegistry:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], dict[str, object]] = {
            ("HKCU", pflege.RUN_KEY): {"Spotify": "spotify.exe", "Discord": "discord.exe"},
            ("HKLM", pflege.RUN_KEY): {"SecurityHealth": "health.exe", "Treiber": "x.exe"},
            ("HKCU", pflege.APPROVED_KEY + r"\Run"): {"Discord": bytes([3] + [0] * 11)},
        }
        self.written: list[tuple[str, str, bytes]] = []

    def read(self, hive: str, key: str) -> dict[str, object]:
        return dict(self.values.get((hive, key), {}))

    def write(self, key: str, name: str, data: bytes) -> None:
        self.written.append((key, name, data))
        self.values.setdefault(("HKCU", key), {})[name] = data


def test_autostart_lists_entries_with_state(tmp_path: Path) -> None:
    (tmp_path / "Notizen.lnk").write_bytes(b"x")
    (tmp_path / "desktop.ini").write_bytes(b"x")
    result = pflege.list_autostart_data(FakeRegistry(), tmp_path)
    state = {e["name"]: e["aktiv"] for e in result["programme"]}
    assert state == {
        "Discord": False,
        "Notizen": True,
        "SecurityHealth": True,
        "Spotify": True,
        "Treiber": True,
    }


def test_autostart_switches_only_own_entries_and_never_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pflege.sys, "platform", "win32")  # geschaltet wird nur unter Windows
    registry = FakeRegistry()
    preview = pflege.preview_set_autostart_data("spotify", False, registry, tmp_path)
    assert "Spotify" in preview["vorschau"] and registry.written == []

    assert pflege.set_autostart_data("spotify", False, registry, tmp_path)["ok"] is True
    assert registry.written == [(pflege.APPROVED_KEY + r"\Run", "Spotify", bytes([3] + [0] * 11))]
    assert pflege.set_autostart_data("Discord", True, registry, tmp_path)["ok"] is True
    assert registry.written[-1][2][0] == 2

    for name in ("SecurityHealth", "Treiber", "gibtsnicht", ""):
        assert pflege.set_autostart_data(name, False, registry, tmp_path)["ok"] is False
    assert len(registry.written) == 2


def _old(path: Path, hours: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 1024)
    stamp = (datetime.now() - timedelta(hours=hours)).timestamp()
    os.utime(path, (stamp, stamp))
    return path


def test_temp_cleanup_removes_only_old_files(tmp_path: Path) -> None:
    temp, outside = tmp_path / "temp", tmp_path / "wichtig"
    old = _old(temp / "a.tmp", 48)
    nested = _old(temp / "tief" / "b.tmp", 30)
    fresh = _old(temp / "neu.tmp", 1)
    keep = _old(outside / "c.txt", 500)
    with contextlib.suppress(OSError):  # Windows ohne Entwicklermodus: keine Verweise
        (temp / "verweis").symlink_to(outside, target_is_directory=True)

    preview = pflege.preview_clean_temp_data(temp)
    assert "2 " in preview["vorschau"] and old.exists()

    result = pflege.clean_temp_data(temp)
    assert result["ok"] is True and result["geloescht"] == 2
    assert not old.exists() and not nested.exists()
    assert fresh.exists() and keep.exists()


@pytest.mark.parametrize("folder", [Path.home(), Path(Path.home().anchor)])
def test_temp_cleanup_refuses_home_and_drive_root(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Echte Ordner: die Dateisuche ist hier abgeschaltet, so kann auch bei einem Fehler in der
    # Absage nichts gelöscht werden.
    def never(_folder: Path) -> None:
        raise AssertionError("dieser Ordner darf nie durchsucht werden")

    monkeypatch.setattr(pflege, "_old_files", never)
    assert pflege.preview_clean_temp_data(folder)["ok"] is False
    assert pflege.clean_temp_data(folder)["ok"] is False


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 23, 14, 0, 0)

    def __call__(self) -> datetime:
        return self.now

    def tick(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_usage_counts_active_time_per_app(tmp_path: Path) -> None:
    clock, app, idle = Clock(), ["chrome"], [0.0]
    tracker = nutzung.Tracker(tmp_path / "n.json", lambda: app[0], lambda: idle[0], clock)

    def run(seconds: int) -> None:
        for _ in range(seconds // 5):
            clock.tick(5)
            tracker.sample()

    tracker.sample()
    run(600)
    app[0] = "Spotify"
    run(120)
    idle[0] = 900.0  # Master ist weg: nichts zählen
    run(600)
    idle[0] = 0.0
    clock.tick(3600)  # Ruhezustand: die Lücke zählt nicht
    tracker.sample()

    today = tracker.usage("heute")
    assert today["apps"] == [{"app": "chrome", "minuten": 10}, {"app": "Spotify", "minuten": 2}]
    assert tracker.usage("gestern")["apps"] == []
    tracker.save()
    again = nutzung.Tracker(tmp_path / "n.json", lambda: None, lambda: 0.0, clock)
    assert again.usage("woche")["apps"] == today["apps"]


def test_usage_forgets_after_two_weeks(tmp_path: Path) -> None:
    clock = Clock()
    tracker = nutzung.Tracker(tmp_path / "n.json", lambda: "chrome", lambda: 0.0, clock)
    tracker.sample()
    clock.tick(5)
    tracker.sample()
    clock.tick(20 * 24 * 3600)
    tracker.sample()
    clock.tick(5)
    tracker.sample()
    tracker.save()
    assert "2026-12-23" not in (tmp_path / "n.json").read_text(encoding="utf-8")


def test_usage_rejects_unknown_range(tmp_path: Path) -> None:
    tracker = nutzung.Tracker(tmp_path / "n.json", lambda: None, lambda: 0.0, Clock())
    assert tracker.usage("jahr")["ok"] is False


def test_autostart_cannot_be_switched_on_a_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pflege.sys, "platform", "darwin")
    registry = FakeRegistry()
    result = pflege.set_autostart_data("Spotify", False, registry, tmp_path)
    assert result["grund"] == "not_supported" and registry.written == []
