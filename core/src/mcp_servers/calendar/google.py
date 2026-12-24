"""Google-Kalender nur lesend über die "Privatadresse im iCal-Format" (M17.8, ADR-040).

Keine Anmeldung, kein weiteres Paket, kein Schreibweg. Die Adresse selbst ist das Geheimnis: sie
steht nur im Schlüsselbund und erscheint in keiner Meldung.
"""

import dataclasses
import http.client
from datetime import datetime
from urllib.parse import urlsplit

from mcp_servers.calendar.caldav import CalDavError, Transport, log_error, urllib_transport
from mcp_servers.calendar.ics import Event
from mcp_servers.calendar.serien import expand

HOST = "calendar.google.com"
NAME = "Google"


def _is_feed(url: str) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.netloc == HOST  # genau so: kein Port, kein Benutzername davor
        and parts.path.startswith("/calendar/ical/")
        and parts.path.endswith(".ics")
    )


class GoogleCalendar:
    def __init__(self, urls: list[str], transport: Transport = urllib_transport) -> None:
        self.urls = urls
        self._transport = transport

    def list_events(self, time_min: datetime, time_max: datetime) -> list[Event]:
        if not self.urls or not all(_is_feed(url) for url in self.urls):
            log_error("GOOGLE", None, "google_address")
            raise CalDavError("google_address")
        feeds = [self._fetch(url) for url in self.urls]
        return [dataclasses.replace(e, calendar=NAME) for e in expand(feeds, time_min, time_max)]

    def _fetch(self, url: str) -> str:
        try:
            response = self._transport("GET", url, {}, None)
        except (OSError, http.client.HTTPException) as exc:
            log_error("GOOGLE", None, f"network_error:{type(exc).__name__}")
            raise CalDavError("google_unavailable") from None
        if response.status in (401, 403, 404, 410):  # Adresse in Google zurückgesetzt
            log_error("GOOGLE", response.status, "google_address")
            raise CalDavError("google_address")
        if response.status != 200 or not response.body.lstrip().startswith("BEGIN:VCALENDAR"):
            log_error("GOOGLE", response.status, "google_unavailable")
            raise CalDavError("google_unavailable")
        return response.body
