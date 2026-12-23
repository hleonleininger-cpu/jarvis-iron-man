"""Rückfall des Modells (ADR-032): PC-Ollama weg -> zweites Ollama übernimmt."""

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelRequest, TextPart, UserPromptPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.fallback import FallbackModel

from jarvis_core.agent import service as service_module
from jarvis_core.agent.service import build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings

pytestmark = pytest.mark.anyio

REPLY = {
    "id": "x",
    "object": "chat.completion",
    "created": 0,
    "model": "backup",
    "choices": [
        {
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": "Antwort vom Mac"},
        }
    ],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length", 0)))
        body = json.dumps(REPLY).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def settings(tmp_path: Path, **extra: object) -> Settings:
    return Settings(data_dir=tmp_path, **extra)  # pyright: ignore[reportArgumentType]


def test_fallback_needs_url_and_model_together(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        settings(tmp_path, ollama_fallback_url="http://127.0.0.1:11434/v1")
    with pytest.raises(ValidationError):
        settings(tmp_path, model_fallback="qwen3.5:4b")


def test_fallback_url_must_stay_in_the_own_network(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        settings(tmp_path, ollama_fallback_url="https://api.example.com/v1", model_fallback="x")
    ok = settings(tmp_path, ollama_fallback_url="http://100.64.0.2:11434/v1/", model_fallback="x")
    assert ok.ollama_fallback_url == "http://100.64.0.2:11434/v1"


def test_service_wraps_the_model_only_when_a_fallback_is_set(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit.db")
    plain = build_service(settings(tmp_path), audit)
    assert not isinstance(plain._model, FallbackModel)  # pyright: ignore[reportPrivateUsage]
    both = settings(tmp_path, ollama_fallback_url="http://127.0.0.1:11434/v1", model_fallback="m")
    assert isinstance(build_service(both, audit)._model, FallbackModel)  # pyright: ignore[reportPrivateUsage]


async def test_dead_primary_hands_over_to_the_fallback(tmp_path: Path) -> None:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        cfg = settings(
            tmp_path,
            ollama_base_url="http://127.0.0.1:9/v1",  # nichts hört dort: PC ist aus
            ollama_fallback_url=f"http://127.0.0.1:{server.server_port}/v1",
            model_fallback="backup",
        )
        service = build_service(cfg, AuditLog(tmp_path / "audit.db"), model_name="primary")
        request = ModelRequest(parts=[UserPromptPart("Hallo")])
        answer = await service._model.request(  # pyright: ignore[reportPrivateUsage]
            [request], None, ModelRequestParameters()
        )
        assert [p.content for p in answer.parts if isinstance(p, TextPart)] == ["Antwort vom Mac"]
    finally:
        server.shutdown()


def test_tool_selection_embeds_at_the_fallback_ollama(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[str] = []

    def fake(base_url: str, model: str) -> Callable[[list[str]], list[list[float]]]:
        used.append(base_url)
        return lambda texts: [[1.0] for _ in texts]

    monkeypatch.setattr("mcp_servers.memory.embed.make_embedder", fake)
    pc = "http://100.72.218.104:11434/v1"
    mac = "http://127.0.0.1:11434/v1"
    service_module._tool_selector(  # pyright: ignore[reportPrivateUsage]
        settings(tmp_path, tool_select_limit=6, ollama_base_url=pc)
    )
    service_module._tool_selector(  # pyright: ignore[reportPrivateUsage]
        settings(
            tmp_path,
            tool_select_limit=6,
            ollama_base_url=pc,
            ollama_fallback_url=mac,
            model_fallback="klein",
        )
    )
    assert used == [pc, mac]
