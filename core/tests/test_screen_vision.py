"""M17.3: Das Bild geht nur an das Ollama auf diesem Rechner, nirgendwohin sonst."""

import base64
import json

import httpx2
import pytest

from mcp_servers.screen import vision
from mcp_servers.screen.adapter import ScreenError

pytestmark = pytest.mark.anyio


def _transport(seen: list[httpx2.Request], status: int = 200, content: str = " Ein Editor. "):
    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(status, json={"message": {"content": content}})

    return httpx2.MockTransport(handle)


@pytest.mark.parametrize(
    "url", ["http://192.168.1.5:11434", "http://100.116.251.1:11434", "https://api.example.com"]
)
async def test_the_picture_never_leaves_the_computer(url: str) -> None:
    seen: list[httpx2.Request] = []
    with pytest.raises(ScreenError, match="127.0.0.1"):
        await vision.describe(b"PNG", "", url, "m", transport=_transport(seen))
    assert seen == []


async def test_the_local_model_gets_picture_and_question() -> None:
    seen: list[httpx2.Request] = []
    answer = await vision.describe(
        b"PNG", "Was kostet das?", "http://127.0.0.1:11434/", "m", transport=_transport(seen)
    )
    assert answer == "Ein Editor."
    assert str(seen[0].url) == "http://127.0.0.1:11434/api/chat"
    body = json.loads(seen[0].content)
    message = body["messages"][-1]
    assert message["images"] == [base64.b64encode(b"PNG").decode()]
    assert "Was kostet das?" in message["content"]
    assert body["model"] == "m" and body["stream"] is False and body["think"] is False


@pytest.mark.parametrize(("status", "content"), [(500, "x"), (200, "   ")])
async def test_a_failing_or_silent_model_is_said_honestly(status: int, content: str) -> None:
    with pytest.raises(ScreenError, match="Bildmodell"):
        await vision.describe(
            b"PNG", "", "http://localhost:11434", "m", transport=_transport([], status, content)
        )


@pytest.mark.parametrize(("crashes", "asked"), [(1, 2), (5, 2)])
async def test_a_crashed_model_gets_one_second_chance(crashes: int, asked: int) -> None:
    """Am M1 beobachtet: das Modellprogramm stürzt ab (500) und ist beim nächsten Aufruf neu da."""
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        status = 500 if len(seen) <= crashes else 200
        return httpx2.Response(status, json={"message": {"content": "Ein Editor."}})

    call = vision.describe(
        b"PNG", "", "http://127.0.0.1:11434", "m", transport=httpx2.MockTransport(handle)
    )
    if crashes == 1:
        assert await call == "Ein Editor."
    else:
        with pytest.raises(ScreenError, match="Bildmodell"):
            await call
    assert len(seen) == asked


async def test_a_wrong_request_is_not_repeated() -> None:
    seen: list[httpx2.Request] = []
    with pytest.raises(ScreenError):
        await vision.describe(
            b"PNG", "", "http://127.0.0.1:11434", "m", transport=_transport(seen, 404)
        )
    assert len(seen) == 1
