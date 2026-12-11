"""Nachtschicht (M7.12): Aufträge, die JARVIS über Nacht erledigt, mit Bericht am Morgen.

Aufträge kommen per Befehl "Nachtschicht: <Auftrag>" in eine kleine Warteschlange (JSON im
Datenordner). Im eingestellten Zeitfenster arbeitet JARVIS sie nacheinander ab, ohne dass jemand
dabei ist. Darum gilt: Rückfragen werden automatisch mit Nein beantwortet. Es laufen nur
Werkzeuge, die ohnehin ohne Rückfrage erlaubt sind (lesen, lokal notieren); alles andere
unterbleibt und steht im Bericht. Den Bericht gibt es morgens als Meldung und per Befehl
"Nachtbericht". Audit: wie bei jeder Anfrage ohne Inhalte; Aufträge und Antworten liegen nur in
der lokalen Datei.
"""

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from jarvis_core.agent.heartbeat import in_quiet_hours
from jarvis_core.agent.routinen import guarded
from jarvis_core.config.settings import NightConfig

log = structlog.get_logger("jarvis.nachtschicht")

TZ = ZoneInfo("Europe/Berlin")
MAX_JOBS = 20
MAX_JOB_TEXT = 500
MAX_ANSWER = 1500
JOB_SECONDS = 300.0
POLL_SECONDS = 60.0


@dataclass(frozen=True)
class Job:
    id: int
    text: str


class NightQueue:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._jobs: list[Job] = []
        self._results: list[dict[str, Any]] = []
        self._next = 1
        self._report_seen = True
        if path is not None:
            self._load(path)

    def _load(self, path: Path) -> None:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
            raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            self._jobs = [Job(int(j["id"]), str(j["text"])) for j in raw.get("jobs", [])]
            self._results = [dict(r) for r in raw.get("ergebnisse", [])]
            self._next = int(raw.get("naechste", 1))
            self._report_seen = bool(raw.get("gesehen", True))

    def _save(self) -> None:
        if self._path is None:
            return
        data = {
            "jobs": [{"id": j.id, "text": j.text} for j in self._jobs],
            "ergebnisse": self._results,
            "naechste": self._next,
            "gesehen": self._report_seen,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            with contextlib.suppress(OSError):
                temp.touch(mode=0o600)  # Antworten können Inhalte enthalten: nur für den Nutzer
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._path)
        except OSError as exc:
            log.warning("nachtschicht_save_failed", error=type(exc).__name__)

    @property
    def jobs(self) -> list[Job]:
        return list(self._jobs)

    def add(self, text: str) -> Job | None:
        """Nimmt einen Auftrag an; None, wenn die Warteschlange voll ist."""
        if len(self._jobs) >= MAX_JOBS:
            return None
        job = Job(self._next, " ".join(text.split())[:MAX_JOB_TEXT])
        self._next += 1
        self._jobs.append(job)
        self._save()
        return job

    def clear(self) -> int:
        count = len(self._jobs)
        self._jobs = []
        self._save()
        return count

    def first(self) -> Job | None:
        return self._jobs[0] if self._jobs else None

    def finish(self, job: Job, status: str, answer: str, now: datetime) -> None:
        """Auftrag aus der Warteschlange nehmen und sein Ergebnis für den Bericht merken."""
        self._jobs = [j for j in self._jobs if j.id != job.id]
        if self._report_seen:  # neuer Bericht: der alte war schon gelesen
            self._results = []
        self._results.append(
            {
                "auftrag": job.text,
                "status": status,
                "antwort": answer[:MAX_ANSWER],
                "zeit": now.isoformat(timespec="minutes"),
            }
        )
        self._report_seen = False
        self._save()

    @property
    def report_pending(self) -> bool:
        return bool(self._results) and not self._report_seen

    def mark_seen(self) -> None:
        self._report_seen = True
        self._save()

    def report_text(self) -> str:
        if not self._results:
            return "Nachtbericht: Es gibt noch keinen."
        done = sum(1 for r in self._results if r["status"] == "ok")
        lines = [f"Nachtbericht: {done} von {len(self._results)} Aufträgen erledigt."]
        for result in self._results:
            mark = (
                "erledigt" if result["status"] == "ok" else f"nicht erledigt ({result['status']})"
            )
            lines.append(f"- {result['auftrag']} — {mark}")
            if result["antwort"]:
                lines.append(f"  {result['antwort']}")
        return "\n".join(lines)

    def list_text(self) -> str:
        if not self._jobs:
            return "Nachtschicht: Keine Aufträge vorgemerkt."
        count = len(self._jobs)
        head = f"Nachtschicht: {count} {'Auftrag' if count == 1 else 'Aufträge'} vorgemerkt:"
        return "\n".join([head, *(f"- {job.text}" for job in self._jobs)])


class NightShift:
    def __init__(
        self,
        config: NightConfig,
        queue: NightQueue,
        run_job: Callable[[str], Awaitable[tuple[str, str] | None]],
        deliver: Callable[[str], None],
        listening: Callable[[], bool],
        now: Callable[[], datetime] = lambda: datetime.now(TZ),
    ) -> None:
        self._config = config
        self._queue = queue
        self._run_job = run_job
        self._deliver = deliver
        self._listening = listening
        self._now = now
        self._halted = False  # nach einem Not-Aus ruht die Nachtschicht bis zum nächsten Fenster

    @property
    def enabled(self) -> bool:
        return self._config.aktiv

    async def run(self) -> None:
        while True:
            try:
                await guarded(self.tick())
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("nachtschicht_failed", error=type(exc).__name__)
            await asyncio.sleep(POLL_SECONDS)

    async def tick(self) -> bool:
        """Ein Takt: im Nachtfenster den nächsten Auftrag erledigen, danach den Bericht
        melden. True, wenn etwas geschah."""
        now = self._now()
        if in_quiet_hours(now, self._config.start, self._config.ende):
            job = self._queue.first()
            if job is None or self._halted:
                return False
            outcome = await self._run_job(job.text)
            if outcome is None:  # jemand arbeitet gerade am Rechner: später wieder
                return False
            status, answer = outcome
            self._queue.finish(job, status, answer, now)
            if status == "Not-Aus":
                self._halted = True
            log.info("nachtschicht_job_done", status=status)
            return True
        self._halted = False
        if self._queue.report_pending and self._listening():
            results = self._queue.report_text().splitlines()[0]
            self._deliver(f"{results} Alles Weitere mit dem Befehl „Nachtbericht“.")
            self._queue.mark_seen()
            return True
        return False
