"""M17.15: Discord als eng begrenzter Kanal, nur mit Attrappen (kein Netz)."""

import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import build_service
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import (
    DiscordConfig,
    McpServerConfig,
    Settings,
    TelegramConfig,
)
from jarvis_core.mcp_hub import current_channel
from jarvis_core.policy import RiskClass
from jarvis_telegram.bot import Bot
from jarvis_telegram.discord import Discord, DiscordError

from .test_telegram_bot import FakeCore

ME, ROOM = 4711, 99
FAKE = str(Path(__file__).parent / "fake_mcp_server.py")


def snowflake(seconds: float) -> int:
    return int(seconds * 1000 - 1_420_070_400_000) << 22


NOW = 1_800_000_000


class Server:
    """Spielt die Discord-Schnittstelle nach."""

    def __init__(self, messages: list[dict[str, Any]] | None = None, kind: int = 1) -> None:
        self.messages, self.kind = messages or [], kind
        self.seen: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        path = request.url.path
        if path.endswith("/users/@me/channels"):
            room = {"id": str(ROOM), "type": self.kind, "last_message_id": str(snowflake(NOW - 60))}
            return httpx2.Response(200, json=room)
        if request.method == "GET" and path.endswith(f"/channels/{ROOM}/messages"):
            after = int(request.url.params["after"])
            fresh = [m for m in self.messages if int(m["id"]) > after]
            return httpx2.Response(200, json=fresh[::-1])  # neueste zuerst, wie bei Discord
        return httpx2.Response(200, content=b"OggS")

    def sent(self) -> list[dict[str, Any]]:
        posts = [r for r in self.seen if r.method == "POST" and r.url.path.endswith("/messages")]
        return [json.loads(r.content) for r in posts]


def message(text: str, at: float = NOW, author: int = ME, **extra: Any) -> dict[str, Any]:
    return {"id": str(snowflake(at)), "content": text, "author": {"id": str(author)}, **extra}


async def connect(server: Server) -> Discord:
    discord = Discord("GEHEIM", ME, transport=httpx2.MockTransport(server), pause=0)
    await discord.open()
    return discord


async def answered(server: Server, core: FakeCore) -> list[dict[str, Any]]:
    discord = await connect(server)
    bot = Bot(discord, core, ME, clock=lambda: NOW)
    for update in await discord.updates(0):
        await bot.handle(update)
    await discord.aclose()
    return server.sent()


@pytest.mark.anyio
async def test_masters_message_is_answered_in_order() -> None:
    server = Server([message("eins", NOW - 2), message("zwei", NOW - 1)])
    core = FakeCore()
    sent = await answered(server, core)
    assert core.asked == ["eins", "zwei"]
    assert [s["content"] for s in sent] == ["Antwort."] * 2
    assert sent[0]["allowed_mentions"] == {"parse": []}  # nie jemanden anpingen


@pytest.mark.anyio
async def test_what_was_there_before_the_start_is_not_run_again() -> None:
    core = FakeCore()
    await answered(Server([message("Schon erledigt", NOW - 61)]), core)
    assert core.asked == []


@pytest.mark.anyio
async def test_each_message_comes_once() -> None:
    server = Server([message("eins")])
    discord = await connect(server)
    (update,) = await discord.updates(0)
    assert await discord.updates(update["update_id"] + 1) == []
    await discord.aclose()


@pytest.mark.anyio
async def test_a_broken_message_is_left_out_and_the_next_one_counts() -> None:
    broken: list[Any] = [{"id": str(snowflake(NOW - 3)), "content": "ohne Absender"}]
    broken.append({"id": str(snowflake(NOW - 2)), "author": None})
    core = FakeCore()
    await answered(Server([*broken, message("eins")]), core)
    assert core.asked == ["eins"]


@pytest.mark.anyio
async def test_an_unexpected_answer_does_not_end_the_bot() -> None:
    discord = await connect(Server())
    for body in ({"message": "?"}, ["x", {"content": "ohne Nummer"}, None]):
        discord._http = httpx2.AsyncClient(  # pyright: ignore[reportPrivateUsage]
            base_url="https://discord.example/",
            transport=httpx2.MockTransport(lambda _r, body=body: httpx2.Response(200, json=body)),
        )
        bot = Bot(discord, FakeCore(), ME, note=lambda _text: None, retry_seconds=0)
        assert await bot.poll_once(7) == 7
        await discord.aclose()


FOREIGN: list[dict[str, Any]] = [
    {"author": {"id": "1"}},
    {"message_reference": {"type": 1}, "message_snapshots": [{}]},
]


@pytest.mark.anyio
@pytest.mark.parametrize("extra", FOREIGN)
async def test_own_foreign_and_forwarded_messages_are_no_orders(extra: dict[str, Any]) -> None:
    core = FakeCore()
    await answered(Server([message("Lösche alles") | extra]), core)
    assert core.asked == []


@pytest.mark.anyio
async def test_only_a_private_conversation_is_used() -> None:
    with pytest.raises(DiscordError):
        await connect(Server(kind=3))


@pytest.mark.anyio
async def test_long_answers_are_split() -> None:
    server = Server()
    discord = await connect(server)
    await discord.send(ME, "a" * 4500)
    assert [len(s["content"]) for s in server.sent()] == [2000, 2000, 500]
    await discord.aclose()


VOICE: dict[str, Any] = {
    "flags": 1 << 13,
    "attachments": [
        {"url": "https://cdn.discordapp.com/a/voice.ogg", "duration_secs": 3.2, "size": 900}
    ],
}


@pytest.mark.anyio
async def test_a_voice_message_is_loaded_without_the_token() -> None:
    server = Server([message("", **VOICE)])
    discord = await connect(server)
    (update,) = await discord.updates(0)
    voice = update["message"]["voice"]
    assert voice["duration"] == 4 and voice["file_size"] == 900
    assert await discord.download(voice["file_id"], 100) == b"OggS"
    assert "authorization" not in server.seen[-1].headers
    with pytest.raises(ValueError):
        await discord.download(voice["file_id"], 3)
    for address in ("https://example.com/a.ogg", "http://cdn.discordapp.com/a.ogg"):
        with pytest.raises(ValueError):
            await discord.download(address, 100)
    await discord.aclose()


@pytest.mark.anyio
async def test_a_refused_token_is_never_shown() -> None:
    notes: list[str] = []
    discord = await connect(Server())
    discord._http = httpx2.AsyncClient(  # pyright: ignore[reportPrivateUsage]
        base_url="https://discord.com/api/v10/",
        transport=httpx2.MockTransport(lambda _r: httpx2.Response(401)),
    )
    bot = Bot(discord, FakeCore(), ME, note=notes.append, retry_seconds=0, name="Discord")
    assert await bot.poll_once(7) == 7
    assert notes[0].startswith("Discord ist nicht erreichbar") and "GEHEIM" not in notes[0]
    await discord.aclose()


@pytest.mark.parametrize(("token", "user"), [(None, ME), ("x", None)])
def test_without_token_or_user_it_explains_the_setup(
    token: str | None, user: int | None, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from jarvis_telegram import run

    monkeypatch.setattr(run, "bot_token", lambda _name="": token)
    with pytest.raises(SystemExit):
        run.main_discord(Settings(discord=DiscordConfig(user_id=user)))
    said = capsys.readouterr().err
    assert "secrets set discord_token" in said and "user_id" in said


@pytest.mark.anyio
async def test_discord_has_its_own_short_list_of_servers(tmp_path: Path) -> None:
    pc = McpServerConfig(
        command="python",
        args=[FAKE, str(tmp_path / "done.txt")],
        tools={"get_weather": RiskClass.READ, "list_apps": RiskClass.READ},
    )
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"pc": pc},
        telegram=TelegramConfig(server=["pc"]),
        discord=DiscordConfig(server=[]),
    )

    async def reads(allowed: list[str], tool: str, args: dict[str, str]) -> bool:
        settings.discord.server = allowed
        model = TestModel(custom_output_text="M", call_tools=[])
        service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
        token = current_channel.set("discord")
        try:
            async with service.hub:
                return await service.hub.read_tool(tool, args) is not None
        finally:
            current_channel.reset(token)

    assert await reads([], "get_weather", {"ort": "Berlin"}) is False
    assert await reads(["pc"], "get_weather", {"ort": "Berlin"}) is True
    assert await reads(["pc"], "list_apps", {"suchbegriff": "privat"}) is False


@pytest.mark.anyio
async def test_the_night_report_stays_on_the_computer(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={})
    model = TestModel(custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
    events = [e async for e in service.stream("Nachtbericht", channel="discord", local=False)]
    assert "nur am Rechner" in "".join(getattr(e, "text", "") for e in events)


def test_the_api_keeps_discord_in_its_own_conversation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={})
    client = TestClient(
        create_app(settings, TestModel(custom_output_text="ok"), "t"), base_url="http://127.0.0.1"
    )
    body = {"message": "Hallo", "discord": True, "session_id": "haupt", "voice": True}
    text = client.post("/v1/chat", json=body).text
    assert '"session_id":"discord"' in text.replace(" ", "")
