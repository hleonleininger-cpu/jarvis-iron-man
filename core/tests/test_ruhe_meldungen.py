"""In der Ruhe (ADR-023, Ergänzung): Wecker, Timer und eigene Erinnerungen klingeln, alles, was
von selbst kommt, bleibt stumm und gilt möglichst nicht als zugestellt."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx2
import pytest

from jarvis_core.agent.reminders import Reminder, ReminderWatcher
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig
from jarvis_voice.core_client import Announcement, HttpCoreClient
from jarvis_voice.protocols import State
from tests.test_ruhe import CHATTER, Night
from tests.test_voice_session import WAKE

pytestmark = pytest.mark.anyio

VOICE = "a" * 32


def _watcher(tmp_path: Path) -> ReminderWatcher:
    servers = {
        name: McpServerConfig(command="python", reminders=tool, tools={})
        for name, tool in (("notes", "take_due_reminders"), ("system", "take_warnings"))
    }
    return ReminderWatcher(servers, AuditLog(tmp_path / "a.sqlite3"))


class Hub:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def call_internal(self, server: str, tool: str, *_: Any, **__: Any) -> Any:
        self.asked.append(tool)
        entry = {"id": len(self.asked), "text": tool, "zeitpunkt": "2026-12-30T07:00"}
        return {"ok": True, "erinnerungen": [entry]}


def _texts(queue: "asyncio.Queue[Reminder]") -> list[str]:
    return [queue.get_nowait().text for _ in range(queue.qsize())]


async def test_a_resting_voice_gets_only_what_was_set_by_hand(tmp_path: Path) -> None:
    watcher = _watcher(tmp_path)
    with watcher.listen(spoken=True, kennung=VOICE) as voice:
        watcher.set_resting(VOICE, True)
        assert watcher.listening and not watcher.attentive and not watcher.voice_listening
        hub = Hub()
        await watcher._poll_once(hub)  # type: ignore[arg-type]
        assert hub.asked == ["take_due_reminders"]  # Warnungen bleiben unabgeholt beim Server
        watcher.announce("Briefing")
        watcher.speak("Du hast noch nicht trainiert")
        assert _texts(voice) == ["take_due_reminders"]
        watcher.set_resting(VOICE, False)
        assert watcher.attentive and watcher.voice_listening
        await watcher._poll_once(hub)  # type: ignore[arg-type]
        assert "take_warnings" in hub.asked and len(_texts(voice)) == 2


async def test_other_listeners_still_get_everything(tmp_path: Path) -> None:
    watcher = _watcher(tmp_path)
    with watcher.listen(spoken=True, kennung=VOICE) as voice, watcher.listen() as screen:
        watcher.set_resting(VOICE, True)
        assert watcher.attentive
        watcher.announce("Warnung: Platte voll")
        assert _texts(screen) == ["Warnung: Platte voll"] and _texts(voice) == []


def test_the_event_stream_marks_own_reminders_and_takes_the_rest_state(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from pydantic_ai.models.test import TestModel

    from jarvis_core.api import create_app
    from jarvis_core.config import Settings

    app = create_app(Settings(data_dir=tmp_path), TestModel(call_tools=[]), "test")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as client:
        body = {"event": "ruhe", "on": True, "kennung": VOICE}
        assert client.post("/v1/voice/event", json=body).status_code == 200
        assert client.post("/v1/voice/event", json={**body, "kennung": "x"}).status_code == 422
        assert client.post("/v1/voice/event", json={"event": "ruhe"}).status_code == 422


async def test_the_client_names_its_stream_and_repeats_the_rest_state() -> None:
    seen: list[tuple[str, str]] = []
    stream = (
        "event: ready\ndata: {}\n\n"
        'event: reminder\ndata: {"text": "Wecker", "eigen": true}\n\n'
        'event: reminder\ndata: {"text": "Warnung"}\n\n'
    )

    def handle(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST":
            seen.append(("post", request.content.decode()))
            return httpx2.Response(200, json={"status": "ok"})
        seen.append(("get", request.url.params["kennung"]))
        return httpx2.Response(200, text=stream)

    client = HttpCoreClient("http://127.0.0.1:8765", transport=httpx2.MockTransport(handle))
    await client.status("ruhe", on=True)
    got: list[tuple[str, bool]] = []
    async for text in client.reminders():
        assert isinstance(text, Announcement)
        got.append((str(text), text.own))
        if len(got) == 2:
            break
    assert got == [("Wecker", True), ("Warnung", False)]
    bodies = [json.loads(body) for kind, body in seen if kind == "post"]
    kennung = next(value for kind, value in seen if kind == "get")
    assert bodies == [{"event": "ruhe", "on": True, "kennung": kennung}] * 2
    await client.aclose()


# ---------------------------------------------------------------- Sprache
async def test_an_alarm_rings_and_the_rest_goes_on() -> None:
    night = Night()
    night.session.sleep(rest=True)
    await night.session.announce("Warnung: Platte voll")
    assert night.rig.tts.said == []
    await night.session.announce("Wecker", own=True)
    assert [said[0] for said in night.rig.tts.said] == [
        "Erinnerung: Wecker."
    ] and night.rig.sink.played
    assert night.session.state is State.SLEEP and night.session.resting
    await night.hear(WAKE, *CHATTER)  # "Stopp" ohne Klatschen hört niemand
    assert night.stt.calls == 0 and night.name_stt.calls == 0 and night.opened == []


async def test_the_interrupt_key_ends_a_ringing_alarm_in_rest() -> None:
    night = Night()
    night.session.sleep(rest=True)
    cuts = night.session._cuts  # pyright: ignore[reportPrivateUsage]
    await night.session.interrupt()
    assert night.session._cuts > cuts  # pyright: ignore[reportPrivateUsage]
    assert night.session.resting and night.rig.sink.stops >= 1


async def test_the_core_hears_about_rest_and_its_end() -> None:
    night = Night()
    reports: dict[str, dict[str, Any]] = {}
    night.session._reports = reports  # pyright: ignore[reportPrivateUsage]
    night.session.sleep(rest=True)
    assert reports["ruhe"] == {"on": True}
    night.session.toggle_mute()  # stumm: keine Ruhe mehr
    assert reports["ruhe"] == {"on": False}
