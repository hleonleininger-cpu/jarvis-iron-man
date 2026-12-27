"""Offene Rückfragen und angenommene Anfrage-Nummern, dauerhaft (ADR-047).

Eine Datei im Datenordner wie `heartbeat.json`, nur mit Metadaten: nie Vorschau, Frage, Argumente
oder Nachrichtentext. Aus ihr wird nichts ausgeführt und nichts fortgesetzt; sie sagt nur, was war.
Eine Frage, die beim Laden noch offen war, ist durch den Neustart verfallen.
"""

import contextlib
import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, cast

import structlog

from jarvis_core.agent.confirmation import (
    ABORTED,
    EXPIRED,
    OPEN,
    ConfirmRequest,
)

log = structlog.get_logger("jarvis.rueckfragen")

RESTARTED = "neustart"
STALE = (EXPIRED, ABORTED, RESTARTED)  # niemand wartet mehr, ausgeführt wurde nichts
RUNNING, DONE = "laeuft", "fertig"  # Stand einer nummerierten Anfrage; sonst ABORTED

REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"
KEEP_SECONDS = 24 * 3600.0
MAX_QUESTIONS = 50
MAX_REQUESTS = 1000


@dataclass(frozen=True)
class Question:
    id: str
    tool: str
    risk: str
    only_here: bool
    since: float  # Wanduhr
    status: str


class LedgerError(Exception):
    """Die Anfrage-Nummer ließ sich nicht speichern: dann gibt es keinen Doppelschutz."""


class Ledger:
    """Nur der Server nutzt sie (ein Prozess); Aufrufe kommen aus seiner Event-Loop."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._clock = clock
        self._questions: dict[str, Question] = {}
        self._requests: dict[str, tuple[float, str]] = {}  # Hash der Nummer -> (Zeit, Stand)
        self._load()

    def _load(self) -> None:
        """Lesen ohne zu schreiben; Unlesbares wird übergangen."""
        with contextlib.suppress(OSError, ValueError, TypeError, AttributeError):
            raw = cast("dict[str, Any]", json.loads(self._path.read_text(encoding="utf-8")))
            # Nummern zuerst: ein unlesbarer Fragen-Eintrag kostet nie den Doppelschutz.
            for key, (since, status) in raw.get("anfragen", {}).items():
                self._requests[key] = (float(since), ABORTED if status == RUNNING else str(status))
            for entry in raw.get("rueckfragen", []):
                question = Question(**entry)
                if question.status == OPEN:
                    question = replace(question, status=RESTARTED)
                self._questions[question.id] = question

    # ------------------------------------------------------------------ Rückfragen
    def opened(self, request: ConfirmRequest) -> None:
        self._questions[request.id] = Question(
            request.id, request.tool, request.risk, request.only_here, self._clock(), OPEN
        )
        self._try_save()

    def closed(self, request_id: str, status: str) -> None:
        question = self._questions.get(request_id)
        if question is None or question.status != OPEN:
            return  # schon entschieden (z. B. abgelaufen), das bleibt so
        self._questions[request_id] = replace(question, status=status)
        self._try_save()

    def question(self, request_id: str) -> Question | None:
        return self._questions.get(request_id)

    def settled(self) -> list[Question]:
        """Erledigte und verfallene Fragen der letzten 24 Stunden, älteste zuerst."""
        cutoff = self._clock() - KEEP_SECONDS
        return [q for q in self._questions.values() if q.status != OPEN and q.since >= cutoff]

    # ------------------------------------------------------------------- Anfragen
    def claim(self, request_id: str) -> str | None:
        """None: neu, jetzt vorgemerkt und darf laufen. Sonst der Stand der früheren Anfrage.
        Erst gespeichert, dann ausgeführt; klappt das Speichern nicht, LedgerError."""
        key = _key(request_id)
        self._prune()
        if (earlier := self._requests.get(key)) is not None:
            return earlier[1]
        self._requests[key] = (self._clock(), RUNNING)
        try:
            self._save()
        except OSError as exc:
            del self._requests[key]
            log.warning("ledger_save_failed", error=type(exc).__name__)
            raise LedgerError from None
        return None

    def finish(self, request_id: str, ok: bool) -> None:
        key = _key(request_id)
        entry = self._requests.get(key)
        if entry is None or entry[1] != RUNNING:
            return
        self._requests[key] = (entry[0], DONE if ok else ABORTED)
        self._try_save()

    # ------------------------------------------------------------------- Speichern
    def _prune(self) -> None:
        cutoff = self._clock() - KEEP_SECONDS
        requests = [(k, v) for k, v in self._requests.items() if v[0] >= cutoff]
        self._requests = dict(requests[-MAX_REQUESTS:])
        kept = [q for q in self._questions.values() if q.status == OPEN or q.since >= cutoff]
        self._questions = {q.id: q for q in kept[-MAX_QUESTIONS:]}

    def _try_save(self) -> None:
        try:
            self._save()
        except OSError as exc:  # gilt dann nur bis zum Neustart; ausgeführt wird dadurch nichts
            log.warning("ledger_save_failed", error=type(exc).__name__)

    def _save(self) -> None:
        self._prune()
        data = {
            "rueckfragen": [asdict(q) for q in self._questions.values()],
            "anfragen": self._requests,
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as handle:
            json.dump(data, handle)
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(self._path)


def _key(request_id: str) -> str:
    """Die Nummer wählt der Client; auf der Platte steht nur ihr Hash."""
    return hashlib.sha256(request_id.encode()).hexdigest()
