"""Zugangsdaten gehen nur an ihr Ziel: nie über einen System-Proxy, nie einer Weiterleitung nach."""

import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx2
import pytest

from jarvis_core.agent.spiegel import http_lines
from mcp_servers.disziplin import server as disziplin
from mcp_servers.notion import client as notion
from mcp_servers.pcnode import server as pcnode


class Recorder:
    """Ein fremder Rechner, der sich merkt, was bei ihm ankommt."""

    def __init__(self, redirect_to: str = "") -> None:
        self.seen: list[str] = []
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                recorder.seen.append(str(self.headers))
                self.send_response(302 if redirect_to else 200)
                if redirect_to:
                    self.send_header("Location", redirect_to)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            do_GET = do_POST = _answer  # noqa: N815

            def log_message(self, format: str, *args: object) -> None:
                del format, args

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def stranger() -> Iterator[Recorder]:
    recorder = Recorder()
    yield recorder
    recorder.close()


@pytest.fixture
def proxy(stranger: Recorder, monkeypatch: pytest.MonkeyPatch) -> Recorder:
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, stranger.url)
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    return stranger


def test_the_pc_token_never_goes_through_a_proxy(proxy: Recorder) -> None:
    with pytest.raises(OSError):
        pcnode.http_send("GET", "http://127.0.0.1:9/health", "geheim", None, 2)
    assert proxy.seen == []


def _to_the_pc(url: str) -> bytes:
    return pcnode.http_send("GET", url, "geheim", None, 5)


def _read_app(url: str) -> bytes:
    return disziplin.http_fetch(url, "geheim")


def _write_app(url: str) -> bytes:
    return disziplin.http_post(url, "geheim", {})


@pytest.mark.parametrize("send", [_to_the_pc, _read_app, _write_app])
def test_no_secret_follows_a_redirect(stranger: Recorder, send: Callable[[str], bytes]) -> None:
    target = Recorder(redirect_to=f"{stranger.url}/weiter")
    try:
        with pytest.raises(OSError):
            send(target.url)
    finally:
        target.close()
    assert len(target.seen) == 1 and stranger.seen == []


@pytest.mark.anyio
async def test_the_mirror_never_uses_a_proxy(proxy: Recorder) -> None:
    with pytest.raises(httpx2.ConnectError):
        async for _line in http_lines("http://127.0.0.1:9", "geheim"):
            pass
    assert proxy.seen == []


def test_the_notion_token_does_not_follow_a_redirect(stranger: Recorder) -> None:
    target = Recorder(redirect_to=f"{stranger.url}/weiter")
    try:
        reply = notion.urllib_transport("GET", target.url, {"Authorization": "Bearer x"}, None)
    finally:
        target.close()
    assert reply.status == 302 and stranger.seen == []
