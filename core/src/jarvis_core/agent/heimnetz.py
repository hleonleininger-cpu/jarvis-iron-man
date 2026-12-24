"""Heimnetz-Wächter (M12.4): meldet Geräte, die im eigenen Netz neu auftauchen.

Liest nur die Nachbartabelle des Betriebssystems (`arp -a`) und schickt selbst nichts ins Netz.
Dadurch sieht er nur Geräte, mit denen dieser Rechner zu tun hatte, nicht zwingend alle. Jedes
Netz wird am Router erkannt und die ersten drei Tage still gelernt; ein fremdes WLAN löst so keine
Meldungen aus. Gerätenummern bleiben in einer Datei im Datenordner, nie in Logs oder im Audit.
"""

import contextlib
import ipaddress
import json
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import structlog

from jarvis_core.agent.heartbeat import Finding

log = structlog.get_logger("jarvis.heimnetz")
LEARN = timedelta(days=3)
MAX_PER_CHECK = 3  # der Rest kommt beim nächsten Takt und gilt bis dahin nicht als bekannt
MAX_DEVICES = 500  # je Netz; mehr hat kein Zuhause
_ENTRY = re.compile(
    r"\(?(?P<ip>\d{1,3}(?:\.\d{1,3}){3})\)?(?: at)?\s+"
    r"(?P<mac>[0-9a-f]{1,2}(?:[:-][0-9a-f]{1,2}){5})\b",
    re.IGNORECASE,
)
_GATEWAY = re.compile(
    r"(?:gateway:\s*|^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+)(\d{1,3}(?:\.\d{1,3}){3})", re.MULTILINE
)


def parse_neighbours(text: str) -> dict[str, str]:
    """IP -> Gerätenummer, nur private Adressen und einzelne Geräte (kein Rundruf)."""
    found: dict[str, str] = {}
    for match in _ENTRY.finditer(text):
        parts = [int(part, 16) for part in re.split("[:-]", match["mac"])]
        try:
            ip = ipaddress.ip_address(match["ip"])
        except ValueError:
            continue
        if parts[0] & 1 or not any(parts) or not ip.is_private or ip.is_multicast:
            continue
        found[str(ip)] = ":".join(f"{part:02x}" for part in parts)
    return found


def parse_gateway(text: str) -> str | None:
    match = _GATEWAY.search(text)
    return match.group(1) if match else None


def _output(args: list[str]) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            args, capture_output=True, timeout=10, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.decode("utf-8", "replace")


def read_network() -> tuple[str | None, dict[str, str]]:
    """(Adresse des Routers, Nachbarn). Nur Lesen, ohne ein Paket zu schicken."""
    if sys.platform == "win32":
        return parse_gateway(_output(["route", "print", "-4", "0.0.0.0"])), parse_neighbours(  # noqa: S104
            _output(["arp", "-a"])
        )
    return parse_gateway(_output(["/sbin/route", "-n", "get", "default"])), parse_neighbours(
        _output(["/usr/sbin/arp", "-an"])
    )


def describe(ip: str, mac: str) -> str:
    changing = int(mac[:2], 16) & 2  # selbst vergebene Nummer: Handys wechseln sie je Netz
    kind = " (vermutlich ein Handy oder Tablet mit wechselnder Nummer)" if changing else ""
    return (
        f"Neues Gerät im Heimnetz: {ip}, Gerätenummer endet auf {mac[-5:]}{kind}. "
        "Kennst du es nicht, sieh im Router nach."
    )


class HomeNetwork:
    def __init__(
        self,
        path: Path,
        read: Callable[[], tuple[str | None, dict[str, str]]] = read_network,
    ) -> None:
        self._path = path
        self._read = read
        # Router -> {"seit": Beginn, "geraete": bekannte Nummern}
        self._nets: dict[str, tuple[datetime, set[str]]] = {}
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
            for router, net in json.loads(path.read_text(encoding="utf-8")).items():
                self._nets[router] = (datetime.fromisoformat(net["seit"]), set(net["geraete"]))

    def check(self, now: datetime) -> list[Finding]:
        gateway, neighbours = self._read()
        router = neighbours.get(gateway or "")
        if router is None:  # kein Netz oder Router (noch) unbekannt: kein Urteil
            return []
        if router not in self._nets:
            self._nets[router] = (now, set())
        since, known = self._nets[router]
        # nur das Netz des Routers: virtuelle Netze (WSL, Tailscale) sind keine Nachbarn
        home = ipaddress.ip_network(f"{gateway}/24", strict=False)
        new = {
            mac: ip
            for ip, mac in neighbours.items()
            if mac not in known and ipaddress.ip_address(ip) in home
        }
        if not new or len(known) >= MAX_DEVICES:
            return []
        learning = now - since < LEARN
        if not learning:
            new = dict(sorted(new.items())[:MAX_PER_CHECK])
        known.update(new)
        self._save()
        if learning:
            return []
        return [Finding(f"heimnetz:{mac}", describe(ip, mac)) for mac, ip in new.items()]

    def _save(self) -> None:
        data = {
            router: {"seit": since.isoformat(timespec="seconds"), "geraete": sorted(known)}
            for router, (since, known) in self._nets.items()
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            temp.replace(self._path)
        except OSError as exc:
            log.warning("heimnetz_state_failed", error=type(exc).__name__)
