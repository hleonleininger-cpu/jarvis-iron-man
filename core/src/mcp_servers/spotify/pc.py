"""Spiele am Mac, höre am PC (Master 22.12.).

Ist `SPOTIFY_PC_DEVICE` gesetzt (Gerätename des PCs bei Spotify) und antwortet der PC-Core, läuft
die Musik dort und Spotify zeigt sich am PC groß. Sonst bleibt alles wie bisher.
"""

import os
import time
from typing import Protocol

from mcp_servers.pcnode import server as pcnode
from mcp_servers.spotify.client import Hit

WAIT_SECONDS = 1.5
ATTEMPTS = 8  # so lange darf Spotify am PC zum Starten brauchen (rund 12 s)


class Player(Protocol):
    def device_named(self, name: str) -> str: ...
    def play(self, hit: Hit, device: str = "") -> None: ...


def play_on_pc(client: Player, hit: Hit) -> bool:
    """True: läuft am PC. False: der Aufrufer spielt wie gewohnt."""
    name = os.environ.get("SPOTIFY_PC_DEVICE", "").strip()
    if not name or pcnode.status_data().get("ok") is not True:
        return False
    device = client.device_named(name)
    if not device:
        pcnode.show_spotify_data()  # Spotify ist am PC noch zu
        for _ in range(ATTEMPTS):
            time.sleep(WAIT_SECONDS)
            device = client.device_named(name)
            if device:
                break
    if not device:
        return False
    client.play(hit, device)
    pcnode.show_spotify_data()
    return True
