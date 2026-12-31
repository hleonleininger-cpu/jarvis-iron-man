"""Reißt die Verbindung mitten in der Antwort ab, holt der Sprachclient sie nach (ADR-047, 5):
dieselbe Anfrage-Nummer, kein zweiter Lauf, nichts doppelt vorgelesen."""

import json
from collections.abc import AsyncIterator

import httpx2
import pytest

from jarvis_voice import core_client
from jarvis_voice.core_client import CoreDelta, CoreDone, CoreError, HttpCoreClient


def sse(event: str, **data: object) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


class Broken(httpx2.AsyncByteStream):
    def __init__(self, *chunks: bytes) -> None:
        self.chunks = chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            yield chunk
        raise httpx2.ReadError("WLAN weg")


class Server:
    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.numbers: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.numbers.append(json.loads(request.content)["request_id"])
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, Broken):
            return httpx2.Response(200, stream=answer)
        assert isinstance(answer, bytes)
        return httpx2.Response(200, content=answer)


async def ask(server: Server) -> list[object]:
    client = HttpCoreClient("http://127.0.0.1", transport=httpx2.MockTransport(server.handle))
    return [event async for event in client.ask("Frage", "s")]


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(core_client, "REATTACH_PAUSE_SECONDS", 0.0)


FULL = sse("delta", text="Eins. ") + sse("delta", text="Zwei.") + sse("done", session_id="s")


@pytest.mark.anyio
async def test_the_rest_comes_after_the_connection_is_back() -> None:
    gone = httpx2.ConnectError("weg")
    server = Server(Broken(sse("delta", text="Eins. ")), gone, gone, FULL)
    events = await ask(server)
    assert [e.text for e in events if isinstance(e, CoreDelta)] == ["Eins. ", "Zwei."]
    assert isinstance(events[-1], CoreDone)
    assert len(server.numbers) == 4 and len(set(server.numbers)) == 1


@pytest.mark.anyio
async def test_a_different_reply_is_not_swallowed() -> None:
    again = sse("delta", text="Schon erledigt.") + sse("done", session_id="s", doppelt=True)
    events = await ask(Server(Broken(sse("delta", text="Eins. ")), again))
    assert [e.text for e in events if isinstance(e, CoreDelta)] == ["Eins. ", "Schon erledigt."]


@pytest.mark.anyio
async def test_an_answered_question_missing_from_the_replay_repeats_nothing() -> None:
    asked = sse("confirm", id="1", tool="t", preview="p", question="q", risk="WRITE_REVERSIBLE")
    server = Server(Broken(sse("delta", text="Eins. "), asked, sse("delta", text="Zwei.")), FULL)
    events = await ask(server)
    assert [e.text for e in events if isinstance(e, CoreDelta)] == ["Eins. ", "Zwei."]


@pytest.mark.anyio
async def test_without_a_first_connection_nothing_is_tried_again() -> None:
    server = Server(httpx2.ConnectError("PC aus"))
    events = await ask(server)
    assert len(server.numbers) == 1 and isinstance(events[-1], CoreError)


@pytest.mark.anyio
async def test_it_gives_up_after_a_while(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(core_client, "REATTACH_SECONDS", 0.05)
    events = await ask(Server(Broken(), httpx2.ConnectError("weg")))
    assert isinstance(events[-1], CoreError)
