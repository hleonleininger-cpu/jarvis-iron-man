"""M17.9: Der Kanal "telegram" kommt aus dem Internet und darf deshalb nur wenig."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, build_service
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings, TelegramConfig
from jarvis_core.mcp_hub import current_channel
from jarvis_core.policy import RiskClass

FAKE = str(Path(__file__).parent / "fake_mcp_server.py")


def _service(tmp_path: Path, allowed: list[str], mail_tools: list[str] | None = None) -> Any:
    pc = McpServerConfig(
        command="python",
        args=[FAKE, str(tmp_path / "done.txt")],
        tools={
            "list_apps": RiskClass.READ,
            "get_weather": RiskClass.READ,
            "create_event": RiskClass.WRITE_LOCAL,
            "close_app": RiskClass.WRITE_REVERSIBLE,
        },
        previews={"close_app": "preview_close_app"},
        mailinhalt=mail_tools or [],
        sperre_nach_mail=["close_app"] if mail_tools else [],
    )
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"pc": pc},
        telegram=TelegramConfig(server=allowed),
    )
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    return build_service(settings, AuditLog(settings.audit_db_path), model, "t")


async def _paths(service: Any, channel: str) -> list[bool]:
    """Die drei Wege zum Werkzeug: lesen, lokal schreiben, mit Rückfrage."""
    token = current_channel.set(channel)
    try:
        async with service.hub:
            read = await service.hub.read_tool("get_weather", {"ort": "Berlin"})
            wrote = await service.hub.call_internal_args("create_event", {"titel": "x"})
            closed = await service.hub.call_confirmed("close_app", {"name": "Spotify"})
    finally:
        current_channel.reset(token)
    return [read is not None, wrote is not None, isinstance(closed, dict)]


@pytest.mark.anyio
async def test_nothing_is_allowed_that_is_not_listed(tmp_path: Path) -> None:
    assert await _paths(_service(tmp_path, []), "telegram") == [False, False, False]
    assert not (tmp_path / "done.txt").exists()


@pytest.mark.anyio
async def test_a_listed_server_reads_and_writes_locally_but_never_asks(tmp_path: Path) -> None:
    service = _service(tmp_path, ["pc"])
    assert await _paths(service, "telegram") == [True, True, False]


@pytest.mark.anyio
async def test_mail_tools_stay_local_even_on_a_listed_server(tmp_path: Path) -> None:
    service = _service(tmp_path, ["pc"], mail_tools=["get_weather"])
    assert (await _paths(service, "telegram"))[0] is False
    assert (await _paths(service, "cli"))[0] is True


@pytest.mark.anyio
async def test_a_telegram_command_asks_nothing_and_changes_nothing(tmp_path: Path) -> None:
    service = _service(tmp_path, ["pc"])
    events = [e async for e in service.stream("Schließ Spotify", channel="telegram", local=False)]
    assert not any(isinstance(e, ConfirmRequested) for e in events)
    assert not (tmp_path / "done.txt").exists()
    assert "MODELL" not in "".join(e.text for e in events if isinstance(e, TextDelta))


@pytest.mark.anyio
async def test_a_private_result_never_reaches_telegram(tmp_path: Path) -> None:
    service = _service(tmp_path, ["pc"])
    for channel, expected in (("telegram", False), ("cli", True)):
        token = current_channel.set(channel)
        try:
            async with service.hub:
                found = await service.hub.read_tool("list_apps", {"suchbegriff": "privat"})
        finally:
            current_channel.reset(token)
        assert (found is not None) is expected


@pytest.mark.anyio
@pytest.mark.parametrize("said", ["Nachtbericht", "Nachtschicht", "Nachtschicht: räum auf"])
async def test_night_jobs_are_only_for_the_computer(tmp_path: Path, said: str) -> None:
    """Der Nachtbericht liegt lokal und kann Privates enthalten."""
    service = _service(tmp_path, ["pc"])
    events = [e async for e in service.stream(said, channel="telegram", local=False)]
    assert "nur am Rechner" in "".join(e.text for e in events if isinstance(e, TextDelta))
    assert not (tmp_path / "data" / "nachtschicht.json").exists()


def test_the_api_keeps_telegram_in_its_own_conversation(tmp_path: Path) -> None:
    """Sonst käme der gemeinsame Verlauf (mit Mail oder Bildschirm) bei Telegram an."""
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={})
    client = TestClient(
        create_app(settings, TestModel(custom_output_text="ok"), "t"), base_url="http://127.0.0.1"
    )
    body = {"message": "Hallo", "telegram": True, "session_id": "haupt", "voice": True}
    text = client.post("/v1/chat", json=body).text
    assert '"session_id":"telegram"' in text.replace(" ", "")
