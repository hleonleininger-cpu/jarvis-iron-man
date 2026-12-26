"""Gesprächsverlauf je Sitzung, ausschließlich im Arbeitsspeicher (ADR-009).

Eine Sitzung ist eine Folge abgeschlossener Runden (Frage, Werkzeugaufrufe, Antwort). Es wird
nichts auf die Platte geschrieben; mit dem Prozess endet der Verlauf. Begrenzt wird dreifach:
Runden je Sitzung, Zeichen je Sitzung (lokale Modelle haben ein kleines Kontextfenster) und
Anzahl der Sitzungen (die am längsten ungenutzte fällt weg).
"""

import json
import re
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from jarvis_core.agent.buchsaetze import ROUND_SECONDS, Draft

DEFAULT_MAX_TURNS = 10
DEFAULT_MAX_CHARS = 16_000
MAX_SESSIONS = 32
SESSION_TTL_SECONDS = 6 * 60 * 60.0
# Auch von der API geprüft: Sitzungs-IDs dürfen vom Client gewählt werden.
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
_SESSION_ID_RE = re.compile(SESSION_ID_PATTERN)


def is_valid_session_id(value: str) -> bool:
    return _SESSION_ID_RE.fullmatch(value) is not None


def _chars(messages: Sequence[ModelMessage]) -> int:
    """Grobe Größe einer Runde: Texte, Werkzeugargumente und -ergebnisse (ohne Metadaten)."""
    total = 0
    for message in messages:
        for part in message.parts:
            for value in (getattr(part, "content", None), getattr(part, "args", None)):
                if isinstance(value, str):
                    total += len(value)
                elif value is not None:
                    total += len(json.dumps(value, ensure_ascii=False, default=str))
    return total


@dataclass
class _Turn:
    messages: list[ModelMessage]
    chars: int
    local: bool = False  # Mail-Runde: geht nie an ein Cloud-Modell (ADR-035)
    seen: bool = False  # trägt Bildschirm- oder Kamerainhalt: geht nie an ein anderes Gerät


@dataclass
class _Session:
    last_used: float
    turns: list[_Turn] = field(default_factory=lambda: [])
    quote: Draft | None = None  # offene Runde "Satz merken" (J-027), nie im Verlauf
    quote_at: float = 0.0
    quote_said: str = ""  # letzte Antwort zu Buchsätzen: nie an ein anderes Gerät
    mail_read: bool = False  # Mailinhalt steht im Verlauf (M6.4): Senden bleibt gesperrt
    mail_at: float | None = None  # letzte Frage zu Mails (ADR-035)
    said: str = ""  # zuletzt ausgegebener Text, nur für "Was hast du gesagt?"
    said_seen: bool = False  # darin steht Bildschirm- oder Kamerainhalt: nur am Gerät selbst


class SessionStore:
    def __init__(
        self,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_chars: int = DEFAULT_MAX_CHARS,
        max_sessions: int = MAX_SESSIONS,
        ttl_seconds: float = SESSION_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_turns = max_turns
        self._max_chars = max_chars
        self._max_sessions = max_sessions
        self._ttl = ttl_seconds
        self._clock = clock
        self._sessions: OrderedDict[str, _Session] = OrderedDict()

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex

    def __len__(self) -> int:
        self._expire()
        return len(self._sessions)

    def history(
        self,
        session_id: str,
        max_chars: int | None = None,
        cloud: bool = False,
        afar: bool = False,
    ) -> list[ModelMessage]:
        """Bisherige Nachrichten der Sitzung (leer, wenn unbekannt oder abgelaufen).

        Mit `max_chars` nur die jüngsten ganzen Runden, die zusammen hineinpassen (das
        Kontextfenster des Modells ist knapp; ältere Runden bleiben gespeichert). Mit `cloud`
        ohne die Mail-Runden, mit `afar` (Anfrage von einem anderen Gerät) ohne die Runden, in
        denen Bildschirm- oder Kamerainhalt steckt.
        """
        self._expire()
        session = self._sessions.get(session_id)
        if session is None:
            return []
        self._touch(session_id, session)
        turns = [t for t in session.turns if not (cloud and t.local or afar and t.seen)]
        if max_chars is not None:
            kept: list[_Turn] = []
            used = 0
            for turn in reversed(turns):
                if used + turn.chars > max_chars:
                    break
                kept.append(turn)
                used += turn.chars
            turns = kept[::-1]
        return [message for turn in turns for message in turn.messages]

    def last_user_text(self, session_id: str) -> str:
        """Letzte Nutzerfrage der Sitzung (leer, wenn es keine gibt); für Folgefragen."""
        for message in reversed(self.history(session_id)):
            if isinstance(message, ModelRequest):
                for part in message.parts:
                    if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                        return part.content
        return ""

    def last_reply_text(self, session_id: str, afar: bool = False) -> str:
        """Letzte Antwort an Master in der Sitzung (leer, wenn es keine gibt)."""
        for message in reversed(self.history(session_id, afar=afar)):
            if isinstance(message, ModelResponse):
                for part in message.parts:
                    if isinstance(part, TextPart):
                        return part.content
        return ""

    def append_exchange(
        self, session_id: str, question: str, reply: str, seen: bool = False
    ) -> None:
        """Hängt eine Runde an, die ohne Modell lief (fester Befehl), damit die nächste Nachricht
        den Zusammenhang kennt (Webseite: Fragen, dann Antworten)."""
        self.append(
            session_id,
            [ModelRequest.user_text_prompt(question), ModelResponse(parts=[TextPart(reply)])],
            seen=seen,
        )

    def append(
        self,
        session_id: str,
        messages: Sequence[ModelMessage],
        local: bool = False,
        mail: bool = False,
        seen: bool = False,
    ) -> None:
        """Hängt eine abgeschlossene Runde an und kürzt den Verlauf von vorn. `local`: nie an ein
        Cloud-Modell; `mail`: es ging um Mails, Folgefragen bleiben eine Weile lokal; `seen`: nie an
        ein anderes Gerät."""
        if self._max_turns <= 0 or not messages:
            return
        self._expire()
        session = self._sessions.get(session_id)
        if session is None:
            session = self._sessions[session_id] = _Session(self._clock())
        self._touch(session_id, session)
        if mail:
            session.mail_at = self._clock()
        session.turns.append(_Turn(list(messages), _chars(messages), local, seen))
        # Immer ganze Runden entfernen, damit Werkzeugaufruf und -ergebnis zusammenbleiben.
        while len(session.turns) > self._max_turns or (
            len(session.turns) > 1 and sum(t.chars for t in session.turns) > self._max_chars
        ):
            session.turns.pop(0)
        if session.turns[0].chars > self._max_chars:
            session.turns.clear()  # eine einzelne übergroße Runde nützt dem Modell nicht
        while len(self._sessions) > self._max_sessions:
            self._sessions.popitem(last=False)

    def near_mail(self, session_id: str, seconds: float) -> bool:
        """Ging es in den letzten `seconds` Sekunden um Mails?"""
        self._expire()
        session = self._sessions.get(session_id)
        if session is None or session.mail_at is None:
            return False
        return self._clock() - session.mail_at <= seconds

    def mail_read(self, session_id: str) -> bool:
        """Wurde in dieser Sitzung Mailinhalt gelesen? "/neu" (clear) beendet die Sperre."""
        self._expire()
        session = self._sessions.get(session_id)
        return session is not None and session.mail_read

    def mark_mail_read(self, session_id: str) -> None:
        self._opened(session_id).mail_read = True

    def seen(self, session_id: str) -> bool:
        """Steht im Verlauf, was auf dem Bildschirm oder vor der Kamera war?"""
        self._expire()
        session = self._sessions.get(session_id)
        return session is not None and any(turn.seen for turn in session.turns)

    def keep_said(self, session_id: str, text: str, seen: bool = False) -> None:
        """Merkt sich die letzte Ausgabe, auch schnelle Antworten, die nicht in den Verlauf (und so
        an kein Modell) kommen."""
        session = self._opened(session_id)
        session.said, session.said_seen = text, seen

    def said_seen(self, session_id: str) -> bool:
        self._expire()
        session = self._sessions.get(session_id)
        return session is not None and session.said_seen

    def said(self, session_id: str) -> str:
        self._expire()
        session = self._sessions.get(session_id)
        return session.said if session else ""

    def quote(self, session_id: str) -> Draft | None:
        """Die offene Runde "Satz merken"; nach ROUND_SECONDS ohne Antwort ist sie weg."""
        self._expire()
        session = self._sessions.get(session_id)
        if session is None or self._clock() - session.quote_at > ROUND_SECONDS:
            return None
        return session.quote

    def set_quote(self, session_id: str, draft: Draft | None) -> None:
        session = self._opened(session_id)
        session.quote, session.quote_at = draft, self._clock()

    def keep_quote_said(self, session_id: str, reply: str) -> None:
        self._opened(session_id).quote_said = reply

    def said_quote(self, session_id: str) -> bool:
        """Ging es in der letzten Ausgabe ("Was hast du gesagt?") um Buchsätze?"""
        self._expire()
        session = self._sessions.get(session_id)
        return (
            session is not None
            and bool(session.quote_said)
            and (session.quote_said in session.said)
        )

    def end_quotes(self) -> None:
        """Not-Aus, oder die Stimme hört nicht mehr zu: Was jetzt kommt, ist kein Buchsatz mehr."""
        for session in self._sessions.values():
            session.quote = None

    def _opened(self, session_id: str) -> _Session:
        self._expire()
        session = self._sessions.get(session_id)
        if session is None:
            session = self._sessions[session_id] = _Session(self._clock())
        self._touch(session_id, session)
        while len(self._sessions) > self._max_sessions:
            self._sessions.popitem(last=False)
        return session

    def clear(self, session_id: str) -> bool:
        """Vergisst die Sitzung. False, wenn es sie nicht (mehr) gab."""
        self._expire()
        return self._sessions.pop(session_id, None) is not None

    def _touch(self, session_id: str, session: _Session) -> None:
        session.last_used = self._clock()
        self._sessions.move_to_end(session_id)

    def _expire(self) -> None:
        deadline = self._clock() - self._ttl
        for session_id in [k for k, s in self._sessions.items() if s.last_used < deadline]:
            del self._sessions[session_id]
