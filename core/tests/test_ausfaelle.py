"""Ausfälle bei festen Befehlen (J-016): klare Meldung, keine doppelte Aktion durch das Modell."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import befehle
from jarvis_core.agent.service import ChatService, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from jarvis_core.mcp_hub import current_channel
from jarvis_core.mcp_hub.hub import WRITE_TIMEOUT_MESSAGE

MODEL_SAID = "das Modell hat geantwortet"


def _service(tmp_path: Path) -> ChatService:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"notes": servers["notes"]})
    model = TestModel(call_tools=[], custom_output_text=MODEL_SAID)
    return build_service(settings, AuditLog(settings.audit_db_path), model, "test")


async def _said(service: ChatService, message: str) -> str:
    return "".join(
        [str(getattr(e, "text", "")) async for e in service.stream(message, channel="cli")]
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "message",
    [
        "Erinner mich morgen um 15 Uhr an den Müll",
        "Stell einen Timer auf 5 Minuten",
        "Setz Milch auf die Einkaufsliste",
        "Notiere: Fahrrad abholen",
    ],
)
async def test_a_write_without_an_answer_never_goes_to_the_model(
    tmp_path: Path, message: str
) -> None:
    service = _service(tmp_path)
    service.hub.tool_timeout = 0.0
    said = await _said(service, message)
    assert WRITE_TIMEOUT_MESSAGE in said
    assert MODEL_SAID not in said


@pytest.mark.anyio
async def test_a_server_that_does_not_start_is_named_and_nothing_is_claimed(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    service.hub._servers["notes"].args = ["-c", "raise SystemExit(1)"]  # pyright: ignore[reportPrivateUsage]
    said = await _said(service, "Notiere: Fahrrad abholen")
    assert "nicht gestartet" in said and MODEL_SAID not in said


@pytest.mark.anyio
async def test_focus_is_not_called_ended_when_the_timer_still_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    assert (await _said(service, "Fokus 30")).startswith("Fokus läuft")
    real = service.hub.call_internal_args

    async def failing(tool: str, args: dict[str, object]) -> object:
        if tool == "cancel_timer":
            return {"ok": False, "fehler": "Datenbank gesperrt."}
        return await real(tool, args)

    monkeypatch.setattr(service.hub, "call_internal_args", failing)
    assert "Datenbank gesperrt." in await _said(service, "Fokus beenden")


@pytest.mark.anyio
async def test_missing_tools_still_leave_the_sentence_to_the_model(tmp_path: Path) -> None:
    service = _service(tmp_path)
    token = current_channel.set("cli")
    try:
        async with service.hub:
            assert await service.hub.call_internal_args("gibt_es_nicht", {}) is None
    finally:
        current_channel.reset(token)


def test_spotify_timeout_is_not_reported_as_declined() -> None:
    song = befehle.Request(befehle.Befehl.SONG, text="x")
    assert befehle.spotify_reply(song, "nein", "nein") == "Gut, ich lasse es."
    assert befehle.spotify_reply(song, WRITE_TIMEOUT_MESSAGE, "nein") == WRITE_TIMEOUT_MESSAGE
