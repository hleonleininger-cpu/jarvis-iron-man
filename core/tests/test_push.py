"""ADR-030: neutrale Meldung aufs Handy."""

import httpx2
import pytest

from jarvis_core.agent.push import Pusher
from jarvis_core.config.settings import PushConfig


class _Recorder:
    def __init__(self, status: int = 200) -> None:
        self.calls: list[httpx2.Request] = []
        self.status = status

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        return httpx2.Response(self.status)


def _patch(monkeypatch: pytest.MonkeyPatch, rec: _Recorder) -> None:
    real = httpx2.AsyncClient

    def factory(*args: object, **kwargs: object) -> httpx2.AsyncClient:
        kwargs["transport"] = httpx2.MockTransport(rec.handler)
        return real(*args, **kwargs)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(httpx2, "AsyncClient", factory)


@pytest.mark.anyio
async def test_sends_only_neutral_text(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _Recorder()
    _patch(monkeypatch, rec)
    cfg = PushConfig(aktiv=True, klick="http://100.64.0.1:8765")
    assert await Pusher(cfg, lambda: "geheimes-thema").notify() is True
    request = rec.calls[0]
    assert str(request.url) == "https://ntfy.sh/geheimes-thema"
    assert request.content == "JARVIS hat etwas für dich.".encode()
    assert request.headers["Click"] == "http://100.64.0.1:8765"


@pytest.mark.anyio
async def test_no_topic_or_error_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _Recorder(status=500)
    _patch(monkeypatch, rec)
    assert await Pusher(PushConfig(aktiv=True), lambda: None).notify() is False
    assert rec.calls == []
    assert await Pusher(PushConfig(aktiv=True), lambda: "t").notify() is False


def test_config_rejects_foreign_click_and_http_server() -> None:
    with pytest.raises(ValueError):
        PushConfig(klick="http://example.com:80")
    with pytest.raises(ValueError):
        PushConfig(server="http://ntfy.sh")
