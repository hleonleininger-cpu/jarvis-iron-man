"""Sprachclient gegen den echten Core (ASGI, ohne Netz): Strom, Kanal "voice", Stopp, CLI."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import cast

import httpx2
import pytest
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from jarvis_core.api import create_app
from jarvis_core.cli import main as cli_main
from jarvis_core.config import Settings
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import CoreDelta, CoreDone, CoreEvent

pytestmark = pytest.mark.anyio


def _client(settings: Settings, text: str = "Guten Tag, Master.") -> HttpCoreClient:
    app = create_app(settings, TestModel(call_tools=[], custom_output_text=text), "t")
    client = HttpCoreClient("http://127.0.0.1")
    client._http = httpx2.AsyncClient(  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
        transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1"
    )
    return client


async def test_ask_streams_text_and_marks_the_voice_channel(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    client = _client(settings)
    events: list[CoreEvent] = [e async for e in client.ask("Hallo", None)]
    assert "".join(e.text for e in events if isinstance(e, CoreDelta)) == "Guten Tag, Master."
    done = events[-1]
    assert isinstance(done, CoreDone) and done.session_id
    with sqlite3.connect(settings.audit_db_path) as conn:
        assert conn.execute("SELECT channel FROM audit").fetchall() == [("voice",)]
    await client.aclose()


async def test_stop_and_unknown_confirmation(tmp_path: Path) -> None:
    client = _client(Settings(data_dir=tmp_path / "data"))
    await client.stop()  # läuft nichts: darf nicht scheitern
    assert await client.confirm("gibt-es-nicht", True, by_voice=True) is False
    await client.aclose()


async def test_unreachable_core_is_reported_not_raised() -> None:
    client = HttpCoreClient("http://127.0.0.1:9")  # nichts hört zu
    events = [e async for e in client.ask("Hallo", None)]
    assert events and type(events[0]).__name__ == "CoreError"
    await client.stop()
    assert await client.confirm("x", True, by_voice=False) is False
    await client.aclose()


def test_cli_status_and_help(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(url: str, **kwargs: object) -> httpx2.Response:
        raise httpx2.ConnectError("kein Core")  # unabhängig davon, ob hier einer läuft

    monkeypatch.setattr(httpx2, "get", unreachable)
    runner = CliRunner()
    result = runner.invoke(cli_main.app, ["voice", "status"])
    assert result.exit_code == 0
    assert "Sprachclient: aus" in result.output and "Core: nicht erreichbar" in result.output
    assert "faster_whisper" in result.output
    assert "text" in runner.invoke(cli_main.app, ["voice", "--help"]).output


async def test_reminders_come_from_the_event_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis_voice import core_client

    body = (
        ": ping\n\n"
        'event: status\ndata: {"event": "state"}\n\n'
        'event: reminder\ndata: {"id": 1, "text": "Timer (5 Min.)"}\n\n'
        'event: reminder\ndata: {"id": 2, "text": "  "}\n\n'
    )
    calls: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.path)
        return httpx2.Response(200, text=body if len(calls) == 1 else "")

    monkeypatch.setattr(core_client, "RECONNECT_SECONDS", 0.0)
    client = HttpCoreClient("http://127.0.0.1")
    client._http = httpx2.AsyncClient(  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
        transport=httpx2.MockTransport(handler), base_url="http://127.0.0.1"
    )
    stream = cast(AsyncGenerator[str], client.reminders())
    assert await anext(stream) == "Timer (5 Min.)"
    await stream.aclose()
    assert calls == ["/v1/events"]
    await client.aclose()


async def test_announcer_keeps_going_when_reading_fails() -> None:
    from collections.abc import AsyncIterator

    from jarvis_voice.run import announce_reminders

    class Core:
        async def reminders(self) -> AsyncIterator[str]:
            for text in ("eins", "zwei"):
                yield text

    class Session:
        def __init__(self) -> None:
            self.heard: list[str] = []

        async def announce(self, text: str, own: bool = False) -> None:
            self.heard.append(text)
            if text == "eins":
                raise RuntimeError("Lautsprecher weg")

    session = Session()
    await announce_reminders(Core(), session)  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
    assert session.heard == ["eins", "zwei"]
    await announce_reminders(object(), session)  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]


async def test_a_core_that_falls_silent_is_noticed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Netz weg oder Rechner schläft: Niemand schließt die Verbindung. Ohne Grenze hörte der
    Sprachclient nie wieder eine Erinnerung und wartete bis zu 5 Minuten auf eine Antwort."""
    from jarvis_voice import core_client

    monkeypatch.setattr(core_client, "SILENT_SECONDS", 0.3, raising=False)
    monkeypatch.setattr(core_client, "RECONNECT_SECONDS", 0.05)
    monkeypatch.setattr(core_client, "REATTACH_SECONDS", 0.5)  # danach gilt er als weg
    monkeypatch.setattr(core_client, "REATTACH_PAUSE_SECONDS", 0.05)
    listening = 0
    release = asyncio.Event()

    async def silent_core(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal listening
        head = await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\nconnection: close\r\n\r\n"
        )
        if head.startswith(b"GET"):
            listening += 1
            if listening == 2:
                writer.write(b'event: reminder\ndata: {"text": "Tee"}\n\n')
        await writer.drain()
        await release.wait()
        writer.close()

    server = await asyncio.start_server(silent_core, "127.0.0.1", 0)
    client = HttpCoreClient(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
    stream = cast(AsyncGenerator[str], client.reminders())
    try:
        assert await asyncio.wait_for(anext(stream), 3) == "Tee"

        async def answer() -> list[CoreEvent]:
            return [event async for event in client.ask("Hallo", None)]

        events = await asyncio.wait_for(answer(), 3)
        assert [type(e).__name__ for e in events] == ["CoreError"]
    finally:
        release.set()
        await stream.aclose()
        await client.aclose()
        server.close()
