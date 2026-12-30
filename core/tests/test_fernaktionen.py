"""Aktionen PC -> Mac (ADR-047 Abschnitt 3, ADR-053): feste Liste, der Mac baut die Verbindung
auf, ohne Rückfrage nur bei eigener Forderung. Echter Server und echter Mac-Code, nur das
Betriebssystem ist eine Attrappe."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import fernaktionen
from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import DevicesConfig, VoiceConfig
from jarvis_core.policy.fernaktionen import check
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.fernaktionen import Executor, serve_actions
from mcp_servers.pc.adapter import StartEntry

pytestmark = pytest.mark.anyio

MAC = "100.64.0.7"


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Öffne Safari am Mac", ("app", {"name": "Safari"})),
        ("Am Mac: öffne Safari.", ("app", {"name": "Safari"})),
        ("Bitte starte die App Musik auf dem MacBook", ("app", {"name": "Musik"})),
        ("Stell die Lautstärke am Mac auf 30", ("lautstaerke", {"prozent": 30})),
        ("Lautstärke am Mac auf 100 Prozent", ("lautstaerke", {"prozent": 100})),
        ("Mach lauter am Mac", ("lautstaerke", {"richtung": "lauter"})),
        ("Mach die Musik am Mac etwas leiser.", ("lautstaerke", {"richtung": "leiser"})),
        ("Am Laptop bitte leiser", ("lautstaerke", {"richtung": "leiser"})),
        ("Mach lauter", None),
        ("Warum ist es am Mac lauter?", None),
        ("Pausiere die Musik am Mac", ("medien", {"befehl": "stopp"})),
        ("Nächstes Lied am Mac", ("medien", {"befehl": "weiter"})),
        ("Voriges Lied am Mac", ("medien", {"befehl": "zurueck"})),
        ("Musik weiter am Mac", ("medien", {"befehl": "start_pause"})),
        (
            "Zeig am Mac die Mitteilung Essen ist fertig",
            ("mitteilung", {"text": "Essen ist fertig"}),
        ),
        ("Öffne Safari", None),
        ("Öffne Safari am PC", None),
        ("Wie öffne ich Safari am Mac?", None),
        ("Öffne Safari am Mac und lösche alles", None),
        ("Stell die Lautstärke am Mac auf 300", None),
        ("Sperre den Mac", None),
        ("Schreib eine Mail an Max, dass er am Mac Safari öffnen soll", None),
    ],
)
def test_only_the_whole_sentence_is_an_order(said: str, expected: Any) -> None:
    assert fernaktionen.parse_order(said) == expected


@pytest.mark.parametrize(
    ("heard", "expected"),
    [  # so hörte Whisper "am Mac" am PC (29.12., künstliche Stimmen)
        ("Öffne Safari am Markt.", ("app", {"name": "Safari"})),
        ("Öffne Safari am Mack.", ("app", {"name": "Safari"})),
        ("Stell die Lautstärke am Markt auf 30.", ("lautstaerke", {"prozent": 30})),
        ("Stell die Lautstärke am Mack auf 30.", ("lautstaerke", {"prozent": 30})),
        ("Stell die Lautstärke am Markoff 30.", ("lautstaerke", {"prozent": 30})),
        ("Stell die Lautstärke am Markauf 30.", ("lautstaerke", {"prozent": 30})),
        ("Mach lauter am Markt.", ("lautstaerke", {"richtung": "lauter"})),
        ("Nächstes Lied am Markt.", ("medien", {"befehl": "weiter"})),
        ("Pausiere die Musik am Markt.", ("medien", {"befehl": "stopp"})),
        # Kein Auftrag an den Mac: hier ist der Markt gemeint
        ("Wo ist die Apotheke am Markt?", None),
        ("Wie wird das Wetter am Markt morgen?", None),
        ("Trag einen Termin am Markt für morgen ein.", None),
        ("Notiere Treffen am Markt um 8.", None),
        ("Öffne den Stadtplan am Markt.", None),
        ("Öffne Apotheke Nord am Markt.", None),
        ("Zeig die Nachricht Treffen am Markt", None),
        ("Zeig die Mitteilung Treffen um 8 am Markt", None),
        ("Stell die Lautstärke am Markt auf 300.", None),
    ],
)
def test_misheard_mac_counts_only_in_a_real_order(heard: str, expected: Any) -> None:
    assert fernaktionen.parse_order(heard) == expected


@pytest.mark.parametrize(
    ("action", "args"),
    [
        ("shell", {"befehl": "rm"}),
        ("app", {"name": "Safari", "extra": 1}),
        ("app", {}),
        ("app", {"name": "a\nb"}),
        ("app", {"name": "x" * 65}),
        ("lautstaerke", {"prozent": 101}),
        ("lautstaerke", {"prozent": "30"}),
        ("lautstaerke", {"prozent": True}),
        ("lautstaerke", {"richtung": "stumm"}),
        ("lautstaerke", {"richtung": 1}),
        ("lautstaerke", {"richtung": "lauter", "prozent": 30}),
        ("medien", {"richtung": "lauter"}),
        ("medien", {"befehl": "video_stopp"}),
        ("mitteilung", {"text": "x" * 201}),
        ("mitteilung", {"text": ""}),
    ],
)
def test_nothing_outside_the_fixed_list(action: str, args: Any) -> None:
    with pytest.raises(ValueError):
        check(action, args)


def test_off_by_default() -> None:
    assert VoiceConfig().aktionen == [] and VoiceConfig().aktion_apps == []
    with pytest.raises(ValidationError, match="geraet_token"):
        VoiceConfig(aktionen=["app"])


class FakeMac:
    def __init__(self) -> None:
        self.done: list[tuple[str, Any]] = []

    def start_menu(self) -> list[StartEntry]:
        return [StartEntry(n, f"/Applications/{n}.app", "") for n in ("Safari", "Musik", "Mail")]

    def launch(self, target: str) -> None:
        self.done.append(("app", target))

    def set_volume_percent(self, percent: int) -> None:
        self.done.append(("lautstaerke", percent))

    def volume(self, action: str, steps: int) -> None:
        self.done.append((action, steps))

    def media(self, action: str) -> None:
        self.done.append(("medien", action))

    def notify(self, text: str) -> None:
        self.done.append(("mitteilung", text))


def _executor(tmp_path: Path, mac: FakeMac, **kwargs: Any) -> Executor:
    kwargs.setdefault("actions", ["app", "lautstaerke", "medien", "mitteilung"])
    kwargs.setdefault("apps", ["Safari"])
    return Executor(audit=AuditLog(tmp_path / "mac-audit.db"), adapter=mac, **kwargs)


def _rows(path: Path) -> list[tuple[str, ...]]:
    with sqlite3.connect(path) as db:
        return db.execute(
            "SELECT channel, tool, risk, decision, status FROM audit WHERE tool LIKE 'mac\\_%' "
            "ESCAPE '\\' ORDER BY id"
        ).fetchall()


async def test_the_mac_decides_and_runs_each_number_once(tmp_path: Path) -> None:
    mac = FakeMac()
    executor = _executor(tmp_path, mac, actions=["app"])
    assert await executor.run("1", "app", {"name": "safari"}) == "ok"
    assert await executor.run("1", "app", {"name": "safari"}) == "abgelehnt"  # schon gelaufen
    assert await executor.run("2", "app", {"name": "Mail"}) == "abgelehnt"  # nicht in der Liste
    assert await executor.run("3", "lautstaerke", {"prozent": 10}) == "abgelehnt"
    assert await executor.run("4", "shell", {"befehl": "x"}) == "abgelehnt"
    assert mac.done == [("app", "/Applications/Safari.app")]
    rows = _rows(tmp_path / "mac-audit.db")
    assert [r[3] for r in rows] == ["ALLOW", "DENY", "DENY", "DENY", "DENY"]
    assert all("Safari" not in "".join(r) for r in rows)


async def test_louder_and_quieter_need_the_volume_right_on_the_mac(tmp_path: Path) -> None:
    mac = FakeMac()
    executor = _executor(tmp_path, mac, actions=["lautstaerke"])
    assert await executor.run("1", "lautstaerke", {"richtung": "lauter"}) == "ok"
    assert await executor.run("2", "lautstaerke", {"richtung": "leiser"}) == "ok"
    assert mac.done == [("lauter", 1), ("leiser", 1)]
    without = _executor(tmp_path, mac, actions=["app"])
    assert await without.run("3", "lautstaerke", {"richtung": "lauter"}) == "abgelehnt"
    assert len(mac.done) == 2


@dataclass
class Stack:
    app: FastAPI
    url: str
    data: Path
    mac: FakeMac
    mac_token: str
    phone_token: str

    async def ask(self, text: str, who: str = "pc", **body: Any) -> str:
        headers: dict[str, str] = {}
        if who != "pc":
            token = self.mac_token if who == "mac" else self.phone_token
            headers = {"authorization": f"Bearer {token}", "x-remote": "1"}
        async with httpx2.AsyncClient(base_url=self.url, headers=headers) as http:
            response = await http.post("/v1/chat", json={"message": text} | body, timeout=60)
            return response.text


@asynccontextmanager
async def _stack(tmp_path: Path, connect: bool = True, right: bool = True) -> AsyncGenerator[Stack]:
    data = tmp_path / "data"
    registry = DeviceRegistry(data)
    mac_token, phone_token = registry.create("mac"), registry.create("iphone")
    if right:
        registry.set_right("mac", "aktionen", True)
    settings = Settings(data_dir=data, geraete=DevicesConfig(aktiv=True))
    app = create_app(settings, TestModel(call_tools=[], custom_output_text="MODELL"), "test")

    async def remote(scope: Any, receive: Any, send: Any) -> None:
        """Wie von einem anderen Gerät im Tailnet, wenn der Test es so will."""
        if scope["type"] == "http" and (b"x-remote", b"1") in scope["headers"]:
            scope = scope | {"client": (MAC, 5000)}
        await app(scope, receive, send)

    server = uvicorn.Server(uvicorn.Config(remote, port=0, log_level="critical"))
    serving = asyncio.create_task(server.serve())
    mac = FakeMac()
    client: HttpCoreClient | None = None
    listening: asyncio.Task[None] | None = None
    try:
        async with asyncio.timeout(30):
            while not server.started:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
        if connect:
            client = HttpCoreClient(url, mac_token)
            client._http.headers["x-remote"] = "1"  # pyright: ignore[reportPrivateUsage]
            listening = asyncio.create_task(serve_actions(client, _executor(tmp_path, mac)))
            if right:
                async with asyncio.timeout(20):
                    while not app.state.fernaktionen.connected("mac"):  # noqa: ASYNC110
                        await asyncio.sleep(0.02)
        yield Stack(app, url, data, mac, mac_token, phone_token)
    finally:
        if listening is not None:
            listening.cancel()
            with suppress(asyncio.CancelledError):
                await listening
        if client is not None:
            await client.aclose()
        server.should_exit = True
        await asyncio.wait_for(serving, 30)


@pytest.mark.parametrize("who", ["pc", "mac"])
async def test_own_order_runs_at_once_without_question(tmp_path: Path, who: str) -> None:
    async with _stack(tmp_path) as stack:
        for text in (
            "Öffne Safari am Mac",
            "Zeig am Mac die Mitteilung geheimes Wort",
            "Mach lauter am Mac",
        ):
            answer = await stack.ask(text, who)
            assert "Am Mac erledigt" in answer and "event: confirm" not in answer
        assert stack.mac.done == [
            ("app", "/Applications/Safari.app"),
            ("mitteilung", "geheimes Wort"),
            ("lauter", 1),
        ]
        audit = Settings(data_dir=stack.data).audit_db_path
        assert [r[1:] for r in _rows(audit)] == [
            ("mac_app", "WRITE_LOCAL", "ALLOW", "ok"),
            ("mac_mitteilung", "WRITE_LOCAL", "ALLOW", "ok"),
            ("mac_lautstaerke", "WRITE_LOCAL", "ALLOW", "ok"),
        ]
        for path in (audit, tmp_path / "mac-audit.db"):
            assert b"geheimes" not in path.read_bytes() and b"Safari" not in path.read_bytes()


@pytest.mark.parametrize(
    ("who", "body"),
    [("iphone", {}), ("pc", {"telegram": True}), ("pc", {"discord": True})],
)
async def test_never_from_other_devices_or_channels(
    tmp_path: Path, who: str, body: dict[str, Any]
) -> None:
    async with _stack(tmp_path) as stack:
        answer = await stack.ask("Öffne Safari am Mac", who, **body)
        assert "Am Mac erledigt" not in answer and stack.mac.done == []


async def test_night_shift_and_the_model_cannot_trigger_it(tmp_path: Path) -> None:
    async with _stack(tmp_path) as stack:
        service = stack.app.state.service
        said = [e async for e in service.stream("Öffne Safari am Mac", channel="nacht")]
        assert said and stack.mac.done == []
        assert not [name for name in service.hub.offered_tools if name.startswith("mac_")]


async def test_without_the_mac_nothing_is_kept_for_later(tmp_path: Path) -> None:
    async with _stack(tmp_path, connect=False) as stack:
        assert "Der Mac ist nicht verbunden" in await stack.ask("Öffne Safari am Mac")
        client = HttpCoreClient(stack.url, stack.mac_token)
        client._http.headers["x-remote"] = "1"  # pyright: ignore[reportPrivateUsage]
        listening = asyncio.create_task(serve_actions(client, _executor(tmp_path, stack.mac)))
        await asyncio.sleep(0.5)
        listening.cancel()
        with suppress(asyncio.CancelledError):
            await listening
        await client.aclose()
        assert stack.mac.done == []


async def test_without_the_right_the_sentence_goes_its_old_way(tmp_path: Path) -> None:
    async with _stack(tmp_path, connect=False, right=False) as stack:
        answer = await stack.ask("Öffne Safari am Mac")
        assert '"MOD"' in answer and '"ELL"' in answer  # das Modell antwortet wie bisher


async def test_no_answer_is_unclear_and_the_emergency_stop_drops_it(tmp_path: Path) -> None:
    hub_timeout = 0.5
    async with _stack(tmp_path, connect=False) as stack:
        hub = stack.app.state.fernaktionen
        hub.timeout = hub_timeout
        with hub.connect("mac") as queue:  # verbunden, antwortet aber nie
            assert "unklar" in await stack.ask("Öffne Safari am Mac")
            queue.get_nowait()
            hub.timeout = 30.0
            running = asyncio.create_task(stack.ask("Öffne Safari am Mac"))
            action = await asyncio.wait_for(queue.get(), 10)
            stack.app.state.service.emergency_stop("api")
            await asyncio.wait_for(running, 10)
            assert not hub.answer(action.id, "mac", "ok")  # verworfen


async def test_an_app_opened_at_the_mac_tells_the_hud_there(tmp_path: Path) -> None:
    """Das HUD am Mac erfährt von einer Mac-Aktion, die eine App öffnet, und macht Platz. Andere
    Aktionen sagen ihm nichts, und es sieht nie, welche App."""
    async with _stack(tmp_path) as stack:
        status = stack.app.state.service.status
        with status.listen() as events:
            await stack.ask("Zeig am Mac die Mitteilung geheimes Wort")
            await stack.ask("Öffne Safari am Mac")
            seen = [events.get_nowait() for _ in range(events.qsize())]
        windows = [dict(e.data) for e in seen if e.kind == "mac_window"]
        assert windows == [{"on": True}]
