"""Ginge eine Verbindung über diesen Rechner oder Tailscale? (ADR-047, ADR-057)

Vor jeder Anfrage mit einem Geräte-Token: Ist Tailscale aus, führt eine Tailnet-Adresse ins fremde
Netz, und das Token ginge dort unverschlüsselt hinaus. Ohne Abhängigkeit von jarvis_core, damit
auch MCP-Server es nutzen.
"""

import contextlib
import ipaddress
import socket
from urllib.parse import urlsplit

TAILNET = ipaddress.ip_network("100.64.0.0/10")
TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def over_tailnet(url: str) -> bool:
    """Geprüft ohne ein Paket zu senden: Das System nennt die eigene Adresse, die es nähme."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host == "localhost":
        return True
    with contextlib.suppress(ValueError):
        if ipaddress.ip_address(host).is_loopback:
            return True
    try:
        family, kind, proto, _, address = socket.getaddrinfo(
            host, parts.port or 80, type=socket.SOCK_DGRAM
        )[0]
        with socket.socket(family, kind, proto) as probe:
            probe.connect(address)
            source = ipaddress.ip_address(probe.getsockname()[0])
    except (OSError, ValueError):
        return False
    return source in TAILNET or source in TAILNET_V6
