"""Für Anfragen mit Zugangsdaten: urllib schickt sie sonst jeder Weiterleitung nach."""

import urllib.request
from typing import Any

# Nach dem Absenden kam keine Antwort (urllib meldet alles davor als URLError).
UNCLEAR = "Ob es geklappt hat, ist offen: bitte erst nachsehen, bevor es wiederholt wird."
# Auch danach ist es offen: Fehler mittendrin oder ein Vermittler, der die Antwort nicht abwartete.
UNCLEAR_STATUS = (500, 502, 504)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: ARG002
        return None
