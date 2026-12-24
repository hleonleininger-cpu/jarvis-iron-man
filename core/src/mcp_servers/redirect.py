"""Für Anfragen mit Zugangsdaten: urllib schickt sie sonst jeder Weiterleitung nach."""

import urllib.request
from typing import Any

# Nach dem Absenden kam keine Antwort (urllib meldet alles davor als URLError).
UNCLEAR = "Ob es geklappt hat, ist offen: bitte erst nachsehen, bevor es wiederholt wird."


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: ARG002
        return None
