"""Für Anfragen mit Zugangsdaten: urllib schickt sie sonst jeder Weiterleitung nach."""

import urllib.request
from typing import Any


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: ARG002
        return None
