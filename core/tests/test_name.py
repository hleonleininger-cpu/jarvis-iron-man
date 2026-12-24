"""Name des Assistenten (M17.13): per Einstellung, Vorgabe bleibt JARVIS."""

from pathlib import Path

import httpx2
import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent.push import Pusher
from jarvis_core.agent.service import build_service, system_prompt
from jarvis_core.api.app import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings


def test_the_prompt_names_the_assistant() -> None:
    assert system_prompt().startswith("Du bist JARVIS,")
    assert system_prompt(name="Ultron").startswith("Du bist Ultron,")


@pytest.mark.anyio
@pytest.mark.parametrize("name", ["JARVIS", "Ultron"])
async def test_it_says_its_name_without_the_model(tmp_path: Path, name: str) -> None:
    settings = Settings(data_dir=tmp_path, name=name)  # pyright: ignore[reportArgumentType]
    model = TestModel(call_tools=[], custom_output_text="Modell")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    events = [e async for e in service.stream("Wie heißt du?", channel="cli")]
    said = "".join(str(getattr(e, "text", "")) for e in events)
    assert said == f"Ich bin {name}, dein Assistent."


def test_the_hud_learns_another_name_only(tmp_path: Path) -> None:
    for name, shown in (("JARVIS", None), ("Ultron", {"name": "Ultron"})):
        settings = Settings(data_dir=tmp_path / name, name=name)  # pyright: ignore[reportArgumentType]
        app = create_app(settings, model=TestModel(), model_name="test")
        assert app.state.service.status.snapshot().get("assistant") == shown


def test_only_the_two_names_are_possible() -> None:
    with pytest.raises(ValidationError):
        Settings(name="Skynet")  # pyright: ignore[reportArgumentType]


@pytest.mark.anyio
async def test_the_phone_message_uses_the_name(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200)

    real = httpx2.AsyncClient

    def client(**_kw: object) -> httpx2.AsyncClient:
        return real(transport=httpx2.MockTransport(answer))

    monkeypatch.setattr("jarvis_core.agent.push.httpx2.AsyncClient", client)
    assert await Pusher(Settings().push, lambda: "thema", "Ultron").notify()
    assert seen[0].headers["Title"] == "Ultron"
    assert seen[0].content.decode() == "Ultron hat etwas für dich."


@pytest.mark.anyio
async def test_the_greeting_uses_the_chosen_address(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, anrede="Chef")
    model = TestModel(call_tools=[], custom_output_text="Modell")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    events = [e async for e in service.stream("Guten Morgen, Jarvis", channel="cli")]
    said = "".join(str(getattr(e, "text", "")) for e in events)
    assert said.startswith("Guten ") and said.endswith(", Chef.")
