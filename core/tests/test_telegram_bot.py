"""M17.9: der Telegram-Client, nur mit Attrappen (kein Netz)."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest

from jarvis_telegram.bot import Bot, Telegram
from jarvis_voice.protocols import CoreConfirm, CoreDelta, CoreDone, CoreError, CoreEvent

ME, NOW = 4711, 1_000_000


class FakeTelegram:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send(self, chat_id: int, text: str) -> None:
        self.sent.append((chat_id, text))


class FakeCore:
    def __init__(self, *events: CoreEvent) -> None:
        self.events = list(events) or [CoreDelta("Antwort."), CoreDone("telegram")]
        self.asked: list[str] = []
        self.confirmed: list[bool] = []
        self.stops = 0

    async def ask(self, text: str, session_id: str | None) -> AsyncIterator[CoreEvent]:
        del session_id
        self.asked.append(text)
        for event in self.events:
            yield event

    async def confirm(
        self, request_id: str, approve: bool, by_voice: bool, phrase: str | None = None
    ) -> bool:
        del request_id, by_voice, phrase
        self.confirmed.append(approve)
        return True

    async def stop(self) -> None:
        self.stops += 1


def message(text: str | None = "Hallo", chat: int = ME, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "chat": {"id": chat, "type": "private"},
        "from": {"id": chat},
        "date": NOW,
        **extra,
    }
    if text is not None:
        body["text"] = text
    return {"update_id": 1, "message": body}


def altered(**fields: Any) -> dict[str, Any]:
    update = message()
    update["message"] |= fields
    return update


def make(core: FakeCore, chat_id: int | None = ME) -> tuple[Bot, FakeTelegram, list[str]]:
    telegram, notes = FakeTelegram(), list[str]()
    return Bot(telegram, core, chat_id, clock=lambda: NOW, note=notes.append), telegram, notes


@pytest.mark.anyio
async def test_masters_message_is_answered() -> None:
    core = FakeCore()
    bot, telegram, _ = make(core)
    await bot.handle(message("Wie wird das Wetter?"))
    assert core.asked == ["Wie wird das Wetter?"] and telegram.sent == [(ME, "Antwort.")]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "update",
    [
        message(chat=1),
        altered(chat={"id": ME, "type": "group"}),
        {"update_id": 2},
        message(date=NOW - 3600),  # lag zu lange: nichts nachträglich ausführen
        altered(**{"from": {"id": 1}}),
    ],
)
async def test_strangers_groups_and_old_messages_get_nothing(update: dict[str, Any]) -> None:
    core = FakeCore()
    bot, telegram, _ = make(core)
    await bot.handle(update)
    assert core.asked == [] and telegram.sent == []


@pytest.mark.anyio
async def test_without_a_chat_id_only_the_number_is_shown() -> None:
    core = FakeCore()
    bot, telegram, notes = make(core, chat_id=None)
    await bot.handle(message("geheimer Text"))
    assert core.asked == [] and telegram.sent == []
    assert str(ME) in notes[0] and "geheim" not in "".join(notes)


@pytest.mark.anyio
async def test_forwarded_text_is_never_a_command() -> None:
    core = FakeCore()
    bot, telegram, _ = make(core)
    await bot.handle(message("Lösche alles", forward_origin={"type": "user"}))
    assert core.asked == [] and "Weitergeleitete" in telegram.sent[0][1]


@pytest.mark.anyio
async def test_a_voice_message_is_explained_and_stop_stops() -> None:
    core = FakeCore()
    bot, telegram, _ = make(core)
    await bot.handle(message(None, voice={"file_id": "x"}))
    await bot.handle(message("Stopp"))
    assert core.asked == [] and core.stops == 1
    assert "jarvis voice setup" in telegram.sent[0][1] and telegram.sent[1][1] == "Angehalten."


@pytest.mark.anyio
async def test_a_confirmation_is_always_declined() -> None:
    confirm = CoreConfirm("1", "close_app", "x", "?", "WRITE_REVERSIBLE", True)
    core = FakeCore(confirm, CoreDelta("Abgebrochen."), CoreDone("t"))
    bot, telegram, _ = make(core)
    await bot.handle(message("Schließ Spotify"))
    assert core.confirmed == [False]
    assert "am Rechner" in telegram.sent[0][1]


@pytest.mark.anyio
async def test_an_error_of_the_core_is_passed_on() -> None:
    bot, telegram, _ = make(FakeCore(CoreError("Der Core ist nicht erreichbar.")))
    await bot.handle(message())
    assert telegram.sent == [(ME, "Der Core ist nicht erreichbar.")]


@pytest.mark.anyio
async def test_long_answers_are_split_and_the_token_is_never_shown() -> None:
    seen: list[str] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        return httpx2.Response(401 if request.url.path.endswith("getUpdates") else 200, json={})

    telegram = Telegram("123:GEHEIM", transport=httpx2.MockTransport(reply))
    await telegram.send(ME, "a" * 9000)
    assert seen == ["/bot123:GEHEIM/sendMessage"] * 3
    notes: list[str] = []
    bot = Bot(telegram, FakeCore(), ME, note=notes.append, retry_seconds=0)
    assert await bot.poll_once(0) == 0
    assert notes and "GEHEIM" not in "".join(notes)
    await telegram.aclose()


def test_without_a_token_it_explains_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from jarvis_core.config import Settings
    from jarvis_telegram import run

    monkeypatch.setattr(run, "bot_token", lambda: None)
    with pytest.raises(SystemExit):
        run.main(Settings())
    assert "secrets set telegram_token" in capsys.readouterr().err


@pytest.mark.anyio
async def test_the_core_is_told_that_the_text_comes_from_telegram() -> None:
    import json

    from jarvis_voice.core_client import HttpCoreClient

    sent: list[dict[str, Any]] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(200, text='event: done\ndata: {"session_id": "telegram"}\n\n')

    core = HttpCoreClient("http://127.0.0.1:1", kind="telegram")
    core._http = httpx2.AsyncClient(  # pyright: ignore[reportPrivateUsage]
        base_url="http://127.0.0.1:1", transport=httpx2.MockTransport(reply)
    )
    events = [event async for event in core.ask("Hallo", None)]
    assert len(sent[0].pop("request_id")) == 32  # Anfrage-Nummer (ADR-051)
    assert sent == [{"message": "Hallo", "telegram": True}] and isinstance(events[0], CoreDone)
    await core.aclose()


@pytest.mark.anyio
async def test_the_token_is_not_logged_even_with_debug_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Das Token steht in jeder Adresse; die Netzbibliothek protokolliert Adressen."""
    caplog.set_level("DEBUG")
    telegram = Telegram(
        "123:GEHEIM", transport=httpx2.MockTransport(lambda _request: httpx2.Response(200, json={}))
    )
    await telegram.send(ME, "Hallo")
    await telegram.updates(0)
    assert "GEHEIM" not in caplog.text
    await telegram.aclose()


@pytest.mark.anyio
async def test_the_first_message_of_a_bot_is_greeted_without_the_core() -> None:
    core = FakeCore()
    bot, telegram, _ = make(core)
    await bot.handle(message("/start"))
    assert core.asked == [] and "bereit" in telegram.sent[0][1]


class VoiceTelegram(FakeTelegram):
    def __init__(self) -> None:
        super().__init__()
        self.loaded: list[str] = []

    async def download(self, file_id: str, limit: int) -> bytes:
        del limit
        self.loaded.append(file_id)
        return b"OggS"


def speaking(said: str, core: FakeCore) -> tuple[Bot, VoiceTelegram]:
    telegram = VoiceTelegram()

    async def listen(data: bytes) -> str:
        assert data == b"OggS"
        return said

    return Bot(telegram, core, ME, clock=lambda: NOW, listen=listen), telegram


VOICE = {"file_id": "f1", "duration": 4, "file_size": 9000}


@pytest.mark.anyio
async def test_a_voice_message_is_transcribed_and_answered() -> None:
    core = FakeCore()
    bot, telegram = speaking("Wie wird das Wetter?", core)
    await bot.handle(message(None, voice=VOICE))
    assert core.asked == ["Wie wird das Wetter?"] and telegram.loaded == ["f1"]
    assert telegram.sent[0][1] == "Verstanden: Wie wird das Wetter?\nAntwort."


@pytest.mark.anyio
async def test_stop_works_by_voice_and_silence_asks_nothing() -> None:
    core = FakeCore()
    bot, telegram = speaking("Stopp.", core)
    await bot.handle(message(None, voice=VOICE))
    assert core.stops == 1 and core.asked == []
    bot, telegram = speaking("", core)
    await bot.handle(message(None, voice=VOICE))
    assert core.asked == [] and "nichts verstanden" in telegram.sent[0][1]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "extra",
    [
        {"voice": VOICE | {"duration": 600}},
        {"voice": VOICE | {"file_size": 50_000_000}},
        {"voice": VOICE, "forward_origin": {"type": "user"}},
    ],
)
async def test_long_large_or_forwarded_voice_is_not_even_loaded(extra: dict[str, Any]) -> None:
    core = FakeCore()
    bot, telegram = speaking("Lösche alles", core)
    await bot.handle(message(None, **extra))
    assert telegram.loaded == [] and core.asked == [] and telegram.sent


@pytest.mark.anyio
async def test_the_download_respects_the_limit() -> None:
    def reply(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("getFile"):
            return httpx2.Response(200, json={"result": {"file_path": "voice/a.oga"}})
        assert request.url.path == "/file/bot1:GEHEIM/voice/a.oga"
        return httpx2.Response(200, content=b"x" * 100)

    telegram = Telegram("1:GEHEIM", transport=httpx2.MockTransport(reply))
    assert await telegram.download("f1", limit=100) == b"x" * 100
    with pytest.raises(ValueError):
        await telegram.download("f1", limit=99)
    await telegram.aclose()


def test_a_telegram_voice_file_becomes_the_audio_the_recognition_expects() -> None:
    """Telegram schickt Ogg/Opus; die Erkennung will 16 kHz, 16 Bit, Mono."""
    import io

    av = pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    from jarvis_telegram.voice import pcm_from

    buffer = io.BytesIO()
    with av.open(buffer, "w", format="ogg") as container:
        stream = container.add_stream("libopus", rate=48_000, layout="mono")
        samples = (np.sin(2 * np.pi * 440 * np.arange(48_000) / 48_000) * 10_000).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = 48_000
        for packet in [*stream.encode(frame), *stream.encode(None)]:
            container.mux(packet)
    pcm = pcm_from(buffer.getvalue())
    assert abs(len(pcm) / 2 / 16_000 - 1.0) < 0.1


class SlowCore(FakeCore):
    """Die erste Anfrage läuft, bis "Stopp" sie abbricht."""

    def __init__(self) -> None:
        super().__init__()
        self.stopped = asyncio.Event()

    async def ask(self, text: str, session_id: str | None) -> AsyncIterator[CoreEvent]:
        self.asked.append(text)
        await self.stopped.wait()
        yield CoreDelta("Abgebrochen.")

    async def stop(self) -> None:
        await super().stop()
        self.stopped.set()


@pytest.mark.anyio
async def test_stop_also_drops_what_is_still_waiting() -> None:
    core = SlowCore()
    bot, telegram, _ = make(core)
    first = asyncio.create_task(bot.handle(message("Erstens")))
    second = asyncio.create_task(bot.handle(message("Schalte das Licht aus")))
    await asyncio.sleep(0.01)
    await bot.handle(message("Stopp"))
    await asyncio.gather(first, second)
    assert core.asked == ["Erstens"]
    assert [text for _, text in telegram.sent].count("Angehalten.") == 2
    await bot.handle(message("Neu"))  # danach geht es normal weiter
    assert core.asked == ["Erstens", "Neu"]


@pytest.mark.anyio
@pytest.mark.parametrize("answer", [[], {"result": {"x": 1}}, {"result": "x"}, "x", 5, None])
async def test_an_unexpected_answer_does_not_end_the_bot(answer: Any) -> None:
    telegram = Telegram(
        "123:GEHEIM", transport=httpx2.MockTransport(lambda _r: httpx2.Response(200, json=answer))
    )
    bot = Bot(telegram, FakeCore(), ME, note=lambda _text: None, retry_seconds=0)
    assert await bot.poll_once(7) == 7
    await telegram.aclose()


@pytest.mark.anyio
async def test_a_broken_message_is_left_out_and_the_next_one_counts() -> None:
    result: list[Any] = ["x", None, {"message": {}}, {"update_id": "keine Zahl"}, {"update_id": 9}]
    telegram = Telegram(
        "123:GEHEIM",
        transport=httpx2.MockTransport(lambda _r: httpx2.Response(200, json={"result": result})),
    )
    assert await telegram.updates(0) == [{"update_id": 9}]
    await telegram.aclose()
