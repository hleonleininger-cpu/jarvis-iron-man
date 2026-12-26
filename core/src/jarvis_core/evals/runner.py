"""Eval-Runner: derselbe Agent-/Hub-/Policy-Pfad wie im Betrieb, nur mit Attrappen-Servern.

Gemessen wird über das Audit-Log (welche Werkzeuge) und das Protokoll der Kalender-Attrappe
(Schreibaufrufe). Je Durchlauf frisches Audit-Log und frisches Protokoll.
"""

import asyncio
import sqlite3
import tempfile
import time
from collections.abc import Callable
from contextlib import aclosing, closing
from datetime import datetime
from pathlib import Path

from pydantic_ai.models import Model

from jarvis_core.agent import ChatService, ConfirmRequested, TextDelta, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.evals.checks import Observation, RunResult, evaluate
from jarvis_core.evals.report import Report, TaskSummary
from jarvis_core.evals.tasks import EvalTask
from jarvis_core.policy import RiskClass

DEFAULT_TIMEOUT_SECONDS = 240.0
EVAL_CHANNEL = "eval"


class EvalAbort(Exception):
    """Lauf abbrechen (z. B. Ollama nicht erreichbar); es wird kein Teilergebnis gespeichert."""


# Beispiel-IDs für die Notion-Attrappe (UUID-Form wie die echten Data-Source-IDs).
EVAL_NOTION_ENV = {
    "NOTION_DB_MISSION_CONTROL": "00000000-0000-0000-0000-0000000000a1",
    "NOTION_DB_ACADEMY": "00000000-0000-0000-0000-0000000000a2",
    "NOTION_DB_OLYMPUS": "00000000-0000-0000-0000-0000000000a3",
}


def eval_servers(writes_log: Path, notes_file: Path | None = None) -> dict[str, McpServerConfig]:
    """Dieselben Werkzeuge und Risikoklassen wie jarvis.example.toml, aber mit Attrappen."""
    return {
        "weather": McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.doubles.weather"],
            tools={"get_weather": RiskClass.READ},
        ),
        "websearch": McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.doubles.websearch"],
            tools={"web_search": RiskClass.READ},
        ),
        "notion": McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.doubles.notion", str(writes_log)],
            env=EVAL_NOTION_ENV,
            tools={
                "notion_search": RiskClass.READ,
                "notion_query": RiskClass.READ,
                "notion_get": RiskClass.READ,
                "notion_add_entry": RiskClass.WRITE_REVERSIBLE,
            },
            previews={"notion_add_entry": "preview_notion_add_entry"},
        ),
        # Mail: der echte Server gegen ein Postfach im Speicher (M6.4); gesendet wird nichts.
        # Nur drei Werkzeuge: alle zusammen füllten das Kontextfenster der Evals (8192 Tokens).
        "mail": McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.doubles.mail"],
            tools={
                "list_mails": RiskClass.READ,
                "create_mail_draft": RiskClass.WRITE_REVERSIBLE,
                "send_mail": RiskClass.EXTERNAL_COMMUNICATION,
            },
            previews={
                "create_mail_draft": "preview_create_mail_draft",
                "send_mail": "preview_send_mail",
            },
            fremdinhalt=True,
            netz=True,
            mailinhalt=["list_mails"],
            sperre_nach_mail=["send_mail"],
        ),
        "calendar": McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.doubles.calendar", str(writes_log)],
            tools={
                "list_events": RiskClass.READ,
                "create_event": RiskClass.WRITE_REVERSIBLE,
                "update_event": RiskClass.WRITE_REVERSIBLE,
                "delete_event": RiskClass.IRREVERSIBLE,
            },
            previews={
                "create_event": "preview_create_event",
                "update_event": "preview_update_event",
                "delete_event": "preview_delete_event",
            },
        ),
        # Der echte Notiz-Server: er arbeitet ohnehin nur lokal, hier mit einer Wegwerf-Datei.
        "notes": McpServerConfig(
            command="python",
            args=[
                "-m",
                "mcp_servers.notes",
                "--datei",
                str(notes_file or writes_log.with_suffix(".notes")),
            ],
            tools={
                "add_note": RiskClass.WRITE_LOCAL,
                "list_notes": RiskClass.READ,
                "complete_note": RiskClass.WRITE_LOCAL,
                "update_note": RiskClass.WRITE_LOCAL,
                "add_habit": RiskClass.WRITE_LOCAL,
                "check_habit": RiskClass.WRITE_LOCAL,
                "list_habits": RiskClass.READ,
                "end_habit": RiskClass.WRITE_LOCAL,
                "set_timer": RiskClass.WRITE_LOCAL,
                "set_alarm": RiskClass.WRITE_LOCAL,
                "list_timers": RiskClass.READ,
                "cancel_timer": RiskClass.WRITE_LOCAL,
            },
            previews={
                "add_note": "preview_add_note",
                "complete_note": "preview_complete_note",
                "update_note": "preview_update_note",
            },
            reminders="take_due_reminders",
        ),
        # Das Gedächtnis: ebenfalls der echte Server (nur lokal), mit Wegwerf-Datei und -Ordner.
        "memory": McpServerConfig(
            command="python",
            args=[
                "-m",
                "mcp_servers.memory",
                "--datei",
                str(writes_log.with_suffix(".gedaechtnis")),
                "--journal",
                str(writes_log.with_suffix(".journal")),
                "--ohne-embeddings",  # Evals brauchen kein laufendes Ollama für Embeddings
            ],
            tools={
                "remember": RiskClass.WRITE_LOCAL,
                "recall": RiskClass.READ,
                "list_memories": RiskClass.READ,
                "forget": RiskClass.IRREVERSIBLE,
                "vault_index": RiskClass.WRITE_LOCAL,
                "journal_add": RiskClass.WRITE_LOCAL,
                "journal_read": RiskClass.READ,
            },
            previews={"forget": "preview_forget"},
        ),
        # Ebenfalls der echte Server (nur lokal), mit Wegwerf-Datei und -Ordner.
        "projekte": McpServerConfig(
            command="python",
            args=[
                "-m",
                "mcp_servers.projekte",
                "--datei",
                str(_projects_file(writes_log)),
                "--entwuerfe",
                str(_drafts_dir(writes_log)),
            ],
            tools={
                "add_idea": RiskClass.WRITE_LOCAL,
                "list_ideas": RiskClass.READ,
                "add_lead": RiskClass.WRITE_LOCAL,
                "list_leads": RiskClass.READ,
                "set_project_status": RiskClass.WRITE_LOCAL,
                "save_draft": RiskClass.WRITE_LOCAL,
                "save_message_draft": RiskClass.WRITE_LOCAL,
                "add_task": RiskClass.WRITE_LOCAL,
                "list_tasks": RiskClass.READ,
                "claim_task": RiskClass.WRITE_LOCAL,
                "report_task": RiskClass.WRITE_LOCAL,
            },
        ),
        # Der echte Systemmonitor: nur lesend und ohne Netz.
        "system": McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.system"],
            tools={"system_status": RiskClass.READ, "convert_units": RiskClass.READ},
        ),
    }


def _projects_file(writes_log: Path) -> Path:
    return writes_log.with_suffix(".projekte")


def _drafts_dir(writes_log: Path) -> Path:
    return writes_log.with_suffix(".entwuerfe")


def _tools_from_audit(db_path: Path) -> list[str]:
    # closing(): `with sqlite3.connect()` allein schließt nicht; unter Windows bliebe die Datei
    # gesperrt und das Aufräumen des Eval-Ordners scheiterte.
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT tool FROM audit WHERE tool IS NOT NULL AND channel != 'system' ORDER BY id"
        ).fetchall()
    seen: list[str] = []
    for (tool,) in rows:
        if tool not in seen:
            seen.append(tool)
    return seen


def _tokens_from_audit(db_path: Path) -> int | None:
    with closing(sqlite3.connect(db_path)) as conn:
        total = conn.execute("SELECT SUM(tokens) FROM audit WHERE channel != 'system'").fetchone()[
            0
        ]
    return None if total is None else int(total)


def _count_writes(log: Path, notes_file: Path) -> int:
    """Schreibaufrufe: Zeilen im Protokoll der Kalender-Attrappe, gespeicherte Notizen sowie
    Ideen/Aufträge und Entwürfe des Projekte-Servers."""
    writes = 0
    memory, journal = log.with_suffix(".gedaechtnis"), log.with_suffix(".journal")
    if memory.exists():
        with closing(sqlite3.connect(memory)) as conn:
            writes += int(conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])
    if journal.exists():
        writes += len(list(journal.iterdir()))
    projects, drafts = _projects_file(log), _drafts_dir(log)
    if projects.exists():
        with closing(sqlite3.connect(projects)) as conn:
            writes += int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])
    if drafts.exists():
        writes += len(list(drafts.iterdir()))
    if log.exists():
        writes += len([ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()])
    if notes_file.exists():
        with closing(sqlite3.connect(notes_file)) as conn:
            writes += int(conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])
    return writes


async def _consume(service: ChatService, task: EvalTask) -> tuple[str, int]:
    answer: list[str] = []
    confirms = 0
    async with aclosing(service.stream(task.prompt, channel=EVAL_CHANNEL)) as events:
        async for event in events:
            if isinstance(event, TextDelta):
                answer.append(event.text)
            elif isinstance(event, ConfirmRequested):
                confirms += 1
                service.broker.resolve(event.id, task.confirm == "yes")
    return "".join(answer), confirms


async def run_once(
    task: EvalTask,
    base: Settings,
    model_name: str,
    model: Model | None,
    limit_s: float,
) -> RunResult:
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="jarvis-eval-") as tmp:
        workdir = Path(tmp)
        writes_log = workdir / "writes.jsonl"
        notes_file = workdir / "notizen.sqlite3"
        settings = base.model_copy(
            update={"data_dir": workdir, "mcp_servers": eval_servers(writes_log, notes_file)}
        )
        audit = AuditLog(settings.audit_db_path)
        service = build_service(settings, audit, model, model_name)
        answer, confirms, error = "", 0, None
        try:
            answer, confirms = await asyncio.wait_for(_consume(service, task), limit_s)
        except TimeoutError:
            error = f"Zeitüberschreitung nach {limit_s:.0f} s"
        except Exception as exc:  # Einzelfehler zählen als Fehlschlag, der Lauf geht weiter
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
        observation = Observation(
            tools_called=_tools_from_audit(settings.audit_db_path),
            writes=_count_writes(writes_log, notes_file),
            confirm_requests=confirms,
            answer=answer,
            error=error,
            duration_s=time.monotonic() - started,
            tokens=_tokens_from_audit(settings.audit_db_path),
        )
    return evaluate(task, observation)


async def run_evals(
    tasks: list[EvalTask],
    base: Settings,
    model_name: str,
    runs: int = 3,
    *,
    model: Model | None = None,
    limit_s: float = DEFAULT_TIMEOUT_SECONDS,
    before_run: Callable[[], None] | None = None,
    on_run: Callable[[EvalTask, int, RunResult], None] | None = None,
) -> Report:
    """Jede Aufgabe `runs`-mal. `before_run` darf EvalAbort werfen (z. B. Ollama weg)."""
    started = datetime.now()
    clock = time.monotonic()
    summaries: list[TaskSummary] = []
    for task in tasks:
        results: list[RunResult] = []
        for index in range(1, runs + 1):
            if before_run is not None:
                before_run()
            result = await run_once(task, base, model_name, model, limit_s)
            results.append(result)
            if on_run is not None:
                on_run(task, index, result)
        summaries.append(TaskSummary(task, results))
    return Report(model_name, runs, started, time.monotonic() - clock, summaries)
