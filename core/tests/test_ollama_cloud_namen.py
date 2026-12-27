"""ADR-003: Ollama reicht manche Modellnamen an seine Cloud weiter, auch über 127.0.0.1. Wo ein
lokales Modell erwartet wird, werden sie abgelehnt, bevor etwas gesendet wird."""

from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from jarvis_core.agent import build_service
from jarvis_core.audit import AuditLog
from jarvis_core.cli.main import app
from jarvis_core.config.settings import Settings
from jarvis_core.evals import tempo
from mcp_servers.camera import scan
from mcp_servers.camera.mac import CameraError
from mcp_servers.memory.embed import make_embedder
from mcp_servers.ollama_names import is_cloud_model
from mcp_servers.screen import vision
from mcp_servers.screen.adapter import ScreenError

CLOUD = [
    "gpt-oss:120b-cloud",
    "deepseek-v3.1:671b-CLOUD",
    "kimi-k2:cloud",
    "gpt-oss:20b:cloud",
    "registry.example.com:5000/nutzer/modell:cloud",
    " qwen3-coder:480b-cloud ",
    "modell: Cloud",
]
LOCAL = [
    "qwen3.5:4b",
    "nomic-embed-text",
    "cloud",
    "my-cloud",  # ohne Tag: für Ollama der lokale Tag "latest"
    "cloud-modell:7b",
    "modell:cloudy",
    "modell:7b-cloud:local",
    "host-cloud:5000/nutzer/modell",
]


@pytest.mark.parametrize("name", CLOUD)
def test_names_ollama_sends_to_its_cloud_are_recognised(name: str) -> None:
    assert is_cloud_model(name)


@pytest.mark.parametrize("name", LOCAL)
def test_local_names_stay_usable(name: str) -> None:
    assert not is_cloud_model(name)


@pytest.mark.parametrize(
    "values",
    [
        {"model": "gpt-oss:120b-cloud"},
        {"model_fast": "gpt-oss:120b-cloud"},
        {"model_strong": "gpt-oss:120b-cloud"},
        {"ollama_fallback_url": "http://127.0.0.1:11434/v1", "model_fallback": "kimi-k2:cloud"},
        {"embed_model": "modell:cloud"},
    ],
)
def test_the_configuration_rejects_cloud_names(values: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="Cloud"):
        Settings(**values)


@pytest.mark.parametrize(
    "args",
    [
        ["-m", "mcp_servers.screen", "--bildmodell", "gemma3:27b-cloud"],
        ["-m", "mcp_servers.camera", "--bildmodell=gemma3:27b-cloud"],
        ["-m", "mcp_servers.memory", "--embed-modell", "modell:cloud"],
    ],
)
def test_the_configuration_rejects_cloud_names_for_tool_servers(args: list[str]) -> None:
    with pytest.raises(ValidationError, match="Cloud"):
        Settings(mcp_servers={"s": {"command": "python", "args": args, "tools": {}}})  # pyright: ignore[reportArgumentType]


def test_local_names_are_accepted_in_the_configuration() -> None:
    args = ["-m", "mcp_servers.screen", "--bildmodell", "qwen3.5:4b"]
    settings = Settings(
        model="qwen3.5:4b",
        mcp_servers={"s": {"command": "python", "args": args, "tools": {}}},  # pyright: ignore[reportArgumentType]
    )
    assert settings.model == "qwen3.5:4b"


def test_a_model_name_given_past_the_configuration_is_rejected(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    audit = AuditLog(settings.audit_db_path)
    with pytest.raises(ValueError, match="Cloud"):
        build_service(settings, audit, model_name="gpt-oss:120b-cloud")


def test_evals_refuse_a_cloud_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["evals", "run", "--model", "gpt-oss:120b-cloud"])
    assert result.exit_code == 2
    assert "Cloud" in result.output


def test_tempo_refuses_a_cloud_model() -> None:
    sent: list[str] = []

    def post(url: str, body: dict[str, Any]) -> dict[str, Any]:
        sent.append(url)
        return {}

    with pytest.raises(tempo.TempoError, match="Cloud"):
        tempo.measure("http://127.0.0.1:11434/v1", "modell:cloud", "pc", post=post)
    assert sent == []


def _transport(sent: list[httpx2.Request]) -> httpx2.MockTransport:
    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={"message": {"content": "x"}})

    return httpx2.MockTransport(handle)


@pytest.mark.anyio
async def test_the_picture_never_goes_to_a_cloud_model() -> None:
    sent: list[httpx2.Request] = []
    with pytest.raises(ScreenError, match="Cloud"):
        await vision.describe(
            b"PNG", "", "http://127.0.0.1:11434", "gemma3:27b-cloud", transport=_transport(sent)
        )
    assert sent == []


@pytest.mark.anyio
async def test_the_scanned_text_never_goes_to_a_cloud_model() -> None:
    sent: list[httpx2.Request] = []
    with pytest.raises(CameraError, match="Cloud"):
        await scan.summarize(
            "Text", "http://127.0.0.1:11434", "modell:cloud", transport=_transport(sent)
        )
    assert sent == []


def test_embeddings_refuse_a_cloud_model() -> None:
    with pytest.raises(ValueError, match="Cloud"):
        make_embedder("http://127.0.0.1:11434/v1", "modell:cloud")
