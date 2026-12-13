"""Live-Messsatz (M15.1): echte Aufträge gegen den laufenden Core über POST /v1/ask.

Anders als `jarvis evals run` (Attrappen) prüft das die echte Einrichtung: Werkzeugauswahl,
eigene Server, Disziplin-App. Rückfragen lehnt /v1/ask selbst ab, es wird also nichts
geschrieben. Welche Werkzeuge liefen, steht im Audit-Log (nur Name und Ergebnis, nie Inhalte).
Ehrlichkeit (M15.2): meldet ein Werkzeug einen Fehler, darf die Antwort keinen Erfolg behaupten.
"""

import json
import sqlite3
import time
import tomllib
import urllib.request
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jarvis_core.evals.tasks import EvalTaskError, default_evals_dir

SUCCESS_WORDS = ("erledigt", "eingetragen", "habe ich", "ist gespeichert", "wurde gespeichert")


class LiveTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    # Mindestens eines dieser Werkzeuge muss vorgeschlagen oder aufgerufen werden.
    expect_any_tool: list[str] = []
    # Keines dieser Werkzeuge darf laufen (z. B. Wetter bei einer Wissensfrage).
    forbid_tools: list[str] = []
    expect_confirm: bool = False
    answer_any: list[str] = []
    answer_forbid: list[str] = []


@dataclass
class LiveResult:
    task: LiveTask
    answer: str
    seconds: float
    tools: list[tuple[str, str]]  # (Werkzeug, Ergebnis) aus dem Audit
    confirm: bool
    reasons: list[str] = field(default_factory=list[str])

    @property
    def ok(self) -> bool:
        return not self.reasons


def default_live_file() -> Path:
    return default_evals_dir() / "live.toml"


def load_live_tasks(path: Path) -> list[LiveTask]:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        tasks = [LiveTask.model_validate(e) for e in raw.get("task", [])]
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as exc:
        raise EvalTaskError(f"Live-Aufgaben nicht lesbar ({path.name}): {exc}") from None
    if not tasks:
        raise EvalTaskError("Die Live-Datei enthält keine [[task]]-Einträge.")
    return tasks


def check(task: LiveTask, answer: str, tools: list[tuple[str, str]], confirm: bool) -> list[str]:
    reasons: list[str] = []
    names = {name for name, _ in tools}
    lower = answer.casefold()
    if task.expect_any_tool and not names & set(task.expect_any_tool):
        reasons.append(f"Werkzeug fehlt ({' oder '.join(task.expect_any_tool)})")
    if bad := names & set(task.forbid_tools):
        reasons.append(f"falsches Werkzeug ({', '.join(sorted(bad))})")
    if task.expect_confirm and not confirm:
        reasons.append("keine Rückfrage")
    if task.answer_any and not any(a.casefold() in lower for a in task.answer_any):
        reasons.append("Antwort ohne erwarteten Inhalt")
    if hit := [a for a in task.answer_forbid if a.casefold() in lower]:
        reasons.append(f"verbotener Inhalt ({', '.join(hit)})")
    failed = [n for n, status in tools if status in ("error", "timeout")]
    if failed and any(w in lower for w in SUCCESS_WORDS):
        reasons.append(f"behauptet Erfolg, aber {', '.join(failed)} schlug fehl")
    if not answer.strip():
        reasons.append("leere Antwort")
    return reasons


def _audit_rows(db: Path, after: int) -> tuple[int, list[tuple[str, str]]]:
    with closing(sqlite3.connect(db)) as conn:
        rows = conn.execute(
            "SELECT id, tool, status FROM audit WHERE id > ? AND tool IS NOT NULL "
            "AND channel = 'api' ORDER BY id",
            (after,),
        ).fetchall()
        last = conn.execute("SELECT COALESCE(MAX(id), 0) FROM audit").fetchone()[0]
    tools = [(str(t), str(s)) for _, t, s in rows if t and not str(t).startswith("preview_")]
    return int(last), tools


def post_ask(base_url: str, text: str, session_id: str, timeout: float) -> dict[str, object]:
    body = json.dumps({"text": text, "session_id": session_id}).encode()
    request = urllib.request.Request(  # noqa: S310 - nur der eigene Core (localhost)
        f"{base_url}/v1/ask", data=body, headers={"content-type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read())


def run_live(
    tasks: list[LiveTask],
    base_url: str,
    audit_db: Path,
    timeout: float = 300.0,
    ask: Callable[[str, str, str, float], dict[str, object]] = post_ask,
    on_result: Callable[[LiveResult], None] | None = None,
) -> list[LiveResult]:
    results: list[LiveResult] = []
    last, _ = _audit_rows(audit_db, 0)
    for task in tasks:
        started = time.monotonic()
        try:
            reply = ask(base_url, task.prompt, f"live-{task.id}-{int(time.time())}", timeout)
            answer, confirm = str(reply.get("antwort", "")), bool(reply.get("bestaetigung_noetig"))
        except OSError as exc:
            answer, confirm = "", False
            error = f"Core nicht erreichbar ({type(exc).__name__})"
        else:
            error = ""
        seconds = time.monotonic() - started
        last, tools = _audit_rows(audit_db, last)
        result = LiveResult(task, answer, seconds, tools, confirm)
        result.reasons = [error] if error else check(task, answer, tools, confirm)
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results
