"""M4.12: Volldiagnose auf Zuruf ("Jarvis, Diagnose", "/diagnose") und `jarvis doctor --voll`."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from jarvis_core.agent import TextDelta, ToolUsed, build_service, diagnose
from jarvis_core.agent.diagnose import Check
from jarvis_core.audit import AuditLog
from jarvis_core.cli.main import app
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from jarvis_core.hardware.ollama import OllamaStatus
from jarvis_core.mcp_hub import ToolInfo
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    "text",
    ["/diagnose", "Diagnose", "Jarvis, Diagnose!", "Hey Jarvis Volldiagnose", "diagnose bitte"],
)
def test_diagnose_phrases(text: str) -> None:
    assert diagnose.is_diagnose_request(text)


@pytest.mark.parametrize(
    "text", ["Wie stellt ein Arzt eine Diagnose?", "/diagnosen", "Diagnose von Krebs", ""]
)
def test_other_sentences_are_no_diagnosis(text: str) -> None:
    assert not diagnose.is_diagnose_request(text)


def test_model_checks() -> None:
    down = diagnose.model_checks(OllamaStatus(False), "http://x", {"Hauptmodell": "qwen"})
    assert [c.ok for c in down] == [False]
    up = OllamaStatus(True, ["qwen3.5:4b", "nomic-embed-text:latest"])
    checks = diagnose.model_checks(
        up,
        "http://x",
        {
            "Hauptmodell": "qwen3.5:4b",
            "Embedding-Modell": "nomic-embed-text",
            "Schnell": "fehlt:1b",
        },
    )
    assert [c.ok for c in checks] == [True, True, True, False]
    assert "ollama pull fehlt:1b" in checks[-1].detail


def test_context_check() -> None:
    assert diagnose.context_check(8192, {}).ok is False
    assert diagnose.context_check(8192, {"OLLAMA_CONTEXT_LENGTH": "4096"}).ok is False
    assert diagnose.context_check(8192, {"OLLAMA_CONTEXT_LENGTH": "8192"}).ok is True


def test_server_checks() -> None:
    tools = [
        ToolInfo(server="notes", name="add_note", description="", risk=RiskClass.WRITE_LOCAL),
        ToolInfo(server="notes", name="list_notes", description="", risk=RiskClass.READ),
    ]
    failures = ["MCP-Server 'weather' konnte nicht gestartet werden (OSError); ..."]
    checks = diagnose.server_checks(["notes", "weather"], tools, failures)
    assert [(c.name, c.ok) for c in checks] == [("Server notes", True), ("Server weather", False)]
    assert diagnose.server_checks([], [], [])[0].ok is None


def test_report_and_spoken() -> None:
    fine = [Check("Ollama", True, "läuft")]
    assert diagnose.report(fine).startswith("Diagnose: alles in Ordnung.")
    assert diagnose.spoken(fine) == "Diagnose abgeschlossen. Alles in Ordnung."
    bad = [*fine, Check("Hauptmodell", False, "qwen FEHLT"), Check("Netz", None, "?")]
    assert diagnose.report(bad).startswith("Diagnose: 1 Problem gefunden.")
    assert "✗ Hauptmodell" in diagnose.report(bad)
    spoken = diagnose.spoken(bad)
    assert "ein Problem" in spoken and "Hauptmodell" in spoken and "✗" not in spoken


def test_system_checks_have_plain_values() -> None:
    names = [c.name for c in diagnose.system_checks()]
    assert names[:3] == ["CPU", "RAM", "Festplatten"]


@pytest.mark.anyio
async def test_diagnose_runs_without_the_model(tmp_path: Path) -> None:
    """Das Modell wird nicht gefragt (es könnte gerade das Problem sein)."""
    servers = {"system": eval_servers(tmp_path / "w.jsonl")["system"]}
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers=servers,
        ollama_base_url="http://127.0.0.1:9/v1",  # absichtlich nicht erreichbar
    )
    model = TestModel(call_tools=["system_status"], custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    events = [e async for e in service.stream("Jarvis, Diagnose", channel="cli")]
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    assert "MODELL" not in text and not any(isinstance(e, ToolUsed) for e in events)
    assert "✗ Ollama: nicht erreichbar" in text
    assert "✓ Server system: 2 Werkzeuge" in text


def test_doctor_full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "jarvis.toml"
    config.write_text(
        f'data_dir = "{(tmp_path / "data").as_posix()}"\n'
        'ollama_base_url = "http://127.0.0.1:9/v1"\n'
        "[mcp_servers.system]\n"
        'command = "python"\n'
        'args = ["-m", "mcp_servers.system"]\n'
        "[mcp_servers.system.tools]\n"
        'system_status = "READ"\n'
        'convert_units = "READ"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("JARVIS_CONFIG", str(config))
    result = CliRunner().invoke(app, ["doctor", "--voll"])
    assert "✓ Server system: 2 Werkzeuge" in result.output, result.output
    assert "✓ CPU" in result.output
