"""M17.4: "Bildschirmzeit" ohne Modell, aus der gezählten Nutzungszeit."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    ("said", "span"),
    [
        ("Bildschirmzeit", "heute"),
        ("Wie lange war ich heute am PC?", "heute"),
        ("Jarvis, wie lange war ich gestern am Computer?", "gestern"),
        ("Zeig mir meine Nutzungszeit diese Woche", "woche"),
        ("Wie lange war ich diese Woche am Mac?", "woche"),
    ],
)
def test_screen_time_is_a_fixed_command(said: str, span: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.APP_USAGE
    assert request.text == span


@pytest.mark.parametrize("said", ["Wie lange war ich in Berlin?", "Wie lange dauert das am PC?"])
def test_other_questions_go_to_the_model(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl is not befehle.Befehl.APP_USAGE


def test_the_sentence_names_the_top_apps() -> None:
    result = {
        "ok": True,
        "zeitraum": "heute",
        "apps": [{"app": "Chrome", "minuten": 65}, {"app": "Code", "minuten": 1}],
    }
    assert befehle.usage_text(result) == (
        "Heute: Chrome 1 Stunde 5 Minuten, Code 1 Minute. Gezählt wird nur, während ich laufe."
    )
    assert "noch nichts gezählt" in befehle.usage_text(
        {"ok": True, "zeitraum": "heute", "apps": []}
    )


@pytest.mark.anyio
async def test_the_command_answers_without_the_model(tmp_path: Path) -> None:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    system = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt")],
        tools={"app_usage": RiskClass.READ},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"system": system})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(custom_output_text="MODELL"), "t"
    )
    text = ""
    async for event in service.stream("Bildschirmzeit", channel="cli", session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
    assert text.startswith("Heute: Editor 12 Minuten.")
