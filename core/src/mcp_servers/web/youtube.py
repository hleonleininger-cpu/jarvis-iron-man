"""YouTube-Untertitel holen (M5.3) über `youtube-transcript-api`. Ins Netz geht nur die
Video-Kennung, an YouTube selbst; die Adresse, die Master nennt, wird nie direkt abgerufen.
"""

import re
import urllib.parse

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOSTS = ("youtube.com", "youtube-nocookie.com")
LANGUAGES = ("de", "en")


class YoutubeError(Exception):
    """Untertitel nicht verfügbar (deutsche Meldung)."""


def video_id(adresse: str) -> str | None:
    """Kennung aus watch?v=, youtu.be/, /shorts/, /embed/, /live/ oder die Kennung selbst."""
    value = adresse.strip()
    if VIDEO_ID.match(value):
        return value
    try:
        parts = urllib.parse.urlsplit(value if "://" in value else f"https://{value}")
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    segments = [s for s in parts.path.split("/") if s]
    candidate = ""
    if host == "youtu.be" and segments:
        candidate = segments[0]
    elif host in HOSTS or host.endswith(tuple(f".{h}" for h in HOSTS)):
        if parts.path == "/watch":
            candidate = (urllib.parse.parse_qs(parts.query).get("v") or [""])[0]
        elif len(segments) >= 2 and segments[0] in ("shorts", "embed", "live", "v"):
            candidate = segments[1]
    return candidate if VIDEO_ID.match(candidate) else None


def fetch_transcript(video: str) -> tuple[str, str, bool]:
    """(Text, Sprache, automatisch erzeugt). Deutsch, sonst Englisch, sonst die erste Sprache."""
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import (
        InvalidVideoId,
        IpBlocked,
        NoTranscriptFound,
        RequestBlocked,
        TranscriptsDisabled,
        VideoUnavailable,
        YouTubeTranscriptApiException,
    )

    api = YouTubeTranscriptApi()
    try:
        try:
            fetched = api.fetch(video, languages=LANGUAGES)
        except NoTranscriptFound:
            first = next(iter(api.list(video)), None)
            if first is None:
                raise
            fetched = first.fetch()
    except (TranscriptsDisabled, NoTranscriptFound):
        raise YoutubeError(
            "Für dieses Video gibt es keine Untertitel. Ohne Untertitel kann ich es noch nicht "
            "zusammenfassen (der Weg über die Tonspur ist nicht freigegeben)."
        ) from None
    except (VideoUnavailable, InvalidVideoId):
        raise YoutubeError("Das Video gibt es nicht, oder es ist privat.") from None
    except (RequestBlocked, IpBlocked):
        raise YoutubeError("YouTube blockiert gerade automatische Abrufe. Später erneut.") from None
    except (YouTubeTranscriptApiException, OSError):
        raise YoutubeError("YouTube ist gerade nicht erreichbar.") from None
    text = " ".join(" ".join(snippet.text for snippet in fetched).split())
    return text, fetched.language, fetched.is_generated
