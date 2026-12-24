"""M13.9: PC-Wächter mit Attrappen (kein echtes psutil-Messen im Test)."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent.heartbeat import HeartbeatState
from jarvis_core.agent.waechter import PcWatchdog, Sample, take_sample
from jarvis_core.config.selfcare import WatchdogConfig

pytestmark = pytest.mark.anyio
TZ = ZoneInfo("Europe/Berlin")
NOON = datetime(2026, 12, 6, 12, 0, tzinfo=TZ)


class Rig:
    def __init__(self, tmp_path: Path, **config: object) -> None:
        self.sample = Sample(10.0, "", 0.0)
        self.chain_ok = True
        self.sent: list[str] = []
        self.listening = True
        self.now = NOON
        self.dog = PcWatchdog(
            WatchdogConfig(aktiv=True, cpu_messungen=3, **config),  # type: ignore[arg-type]
            HeartbeatState(tmp_path / "w.json"),
            lambda: self.sample,
            lambda: self.chain_ok,
            self.sent.append,
            lambda: self.listening,
            now=lambda: self.now,
        )


async def test_sustained_cpu_load_is_reported_once_with_process_name(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.sample = Sample(97.0, "miner.exe", 80.0)
    assert [await rig.dog.tick() for _ in range(3)] == [0, 0, 1]  # erst nach drei Messungen
    assert await rig.dog.tick() == 0  # nicht noch einmal
    assert "miner.exe" in rig.sent[0] and "90 %" in rig.sent[0]


async def test_short_spike_is_ignored(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    for cpu in (99.0, 20.0, 99.0, 99.0):
        rig.sample = Sample(cpu, "x", 50.0)
        await rig.dog.tick()
    assert rig.sent == []


async def test_big_process_and_broken_audit_chain(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.sample = Sample(5.0, "", 0.0, [("chrome.exe", 7.5)])
    rig.chain_ok = False
    assert await rig.dog.tick() == 2
    assert any("chrome.exe belegt 7.5 GB" in t for t in rig.sent)
    assert any("Audit-Logs ist ungültig" in t for t in rig.sent)
    assert await rig.dog.tick() == 0  # Kette nur einmal am Tag, Meldungen nur einmal


async def test_silent_in_quiet_hours_without_listener(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.sample = Sample(5.0, "", 0.0, [("a", 9.0)])
    rig.listening = False
    assert await rig.dog.tick() == 0
    rig.listening = True
    rig.now = datetime(2026, 12, 6, 23, 30, tzinfo=TZ)
    assert await rig.dog.tick() == 0
    rig.now = NOON
    assert await rig.dog.tick() == 1


def test_real_sampler_returns_names_and_numbers_only() -> None:
    sample = take_sample(0.0)
    assert 0.0 <= sample.cpu_percent <= 100.0
    assert all(isinstance(name, str) and len(name) <= 40 for name, _ in sample.big)


async def test_audit_warning_is_never_crowded_out_by_other_findings(tmp_path: Path) -> None:
    """Die Prüfkette wird nur einmal am Tag geprüft: fällt die Meldung weg, erfährt es niemand."""
    rig = Rig(tmp_path)
    rig.sample = Sample(5.0, "", 0.0, [("a", 9.0), ("b", 8.0), ("c", 7.0)])
    rig.chain_ok = False
    await rig.dog.tick()
    assert any("Audit-Logs ist ungültig" in t for t in rig.sent)
