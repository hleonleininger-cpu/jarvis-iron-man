"""M12.4: Heimnetz-Wächter. Erfundene Tabellen, kein echtes Netz."""

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent.heartbeat import HeartbeatState
from jarvis_core.agent.heimnetz import HomeNetwork, describe, parse_gateway, parse_neighbours
from jarvis_core.agent.waechter import PcWatchdog, Sample
from jarvis_core.config.selfcare import WatchdogConfig

NOW = datetime(2026, 12, 23, 18, 0, tzinfo=ZoneInfo("Europe/Berlin"))
ROUTER, TV, PHONE = "00:11:22:33:44:55", "a0:bb:cc:dd:ee:01", "da:bb:cc:dd:ee:02"
WINDOWS = """
Schnittstelle: 192.168.0.20 --- 0xb
  Internetadresse       Physische Adresse     Typ
  192.168.0.1           00-11-22-33-44-55     dynamisch
  192.168.0.40          a0-bb-cc-dd-ee-01     dynamisch
  192.168.0.255         ff-ff-ff-ff-ff-ff     statisch
  224.0.0.22            01-00-5e-00-00-16     statisch
  8.8.8.8               a0-bb-cc-dd-ee-09     dynamisch
"""
MAC = """? (192.168.0.1) at 0:11:22:33:44:55 on en0 ifscope [ethernet]
? (192.168.0.40) at a0:bb:cc:dd:ee:1 on en0 ifscope [ethernet]
? (192.168.0.41) at (incomplete) on en0 ifscope [ethernet]
"""


@pytest.mark.parametrize("table", [WINDOWS, MAC])
def test_only_single_devices_in_the_own_net_count(table: str) -> None:
    assert parse_neighbours(table) == {"192.168.0.1": ROUTER, "192.168.0.40": TV}


def test_gateway_from_both_systems() -> None:
    assert parse_gateway("   0.0.0.0   0.0.0.0   192.168.0.1   192.168.0.20   35") == "192.168.0.1"
    assert parse_gateway("   route to: default\n    gateway: 10.0.0.1\n") == "10.0.0.1"
    assert parse_gateway("") is None


class Net:
    def __init__(self) -> None:
        self.gateway: str | None = "192.168.0.1"
        self.table = {"192.168.0.1": ROUTER, "192.168.0.40": TV}

    def __call__(self) -> tuple[str | None, dict[str, str]]:
        return self.gateway, self.table


def test_it_learns_first_and_then_reports_each_device_once(tmp_path: Path) -> None:
    net, path = Net(), tmp_path / "heimnetz.json"
    home = HomeNetwork(path, net)
    assert home.check(NOW) == []
    later = NOW + timedelta(days=4)
    net.table["192.168.0.77"] = PHONE
    net.table["172.20.0.5"] = "a0:bb:cc:dd:ee:77"  # virtuelles Netz auf diesem Rechner
    home = HomeNetwork(path, net)  # auch nach einem Neustart
    (found,) = home.check(later)
    assert "192.168.0.77" in found.text and "ee:02" in found.text and "Handy" in found.text
    assert PHONE not in found.text
    assert home.check(later) == [] and HomeNetwork(path, net).check(later) == []


def test_many_new_devices_come_in_portions_and_none_is_lost(tmp_path: Path) -> None:
    net = Net()
    home = HomeNetwork(tmp_path / "h.json", net)
    home.check(NOW)
    net.table |= {f"192.168.0.{i}": f"a0:bb:cc:dd:ee:{i}" for i in range(50, 55)}
    later = NOW + timedelta(days=4)
    portions = [len(home.check(later)) for _ in range(3)]
    assert portions == [3, 2, 0]


@pytest.mark.anyio
async def test_a_busy_pc_does_not_swallow_the_unknown_device(tmp_path: Path) -> None:
    """Drei RAM-Warnungen füllen den Takt; das fremde Gerät gilt danach trotzdem als bekannt."""
    net, sent = Net(), list[str]()
    home = HomeNetwork(tmp_path / "h.json", net)
    home.check(NOW - timedelta(days=4))
    net.table["192.168.0.77"] = PHONE
    dog = PcWatchdog(
        WatchdogConfig(aktiv=True),
        HeartbeatState(tmp_path / "w.json"),
        lambda: Sample(10.0, "", 0.0, [("a", 9.0), ("b", 9.0), ("c", 9.0)]),
        lambda: True,
        sent.append,
        lambda: True,
        now=lambda: NOW,
        network=home.check,
    )
    await dog.tick()
    assert any("192.168.0.77" in text for text in sent)


def test_a_foreign_wifi_stays_silent(tmp_path: Path) -> None:
    net = Net()
    home = HomeNetwork(tmp_path / "h.json", net)
    home.check(NOW)
    net.table = {"192.168.0.1": "00:99:99:99:99:99", "192.168.0.5": PHONE}
    assert home.check(NOW + timedelta(days=9)) == []  # anderer Router: erst lernen
    net.gateway = None
    assert home.check(NOW + timedelta(days=20)) == []


def test_a_broken_file_starts_over(tmp_path: Path) -> None:
    path = tmp_path / "h.json"
    path.write_text('{"x": 5}', encoding="utf-8")
    assert HomeNetwork(path, Net()).check(NOW) == []


def test_a_fixed_number_is_not_called_a_phone() -> None:
    assert "Handy" not in describe("192.168.0.40", TV)
