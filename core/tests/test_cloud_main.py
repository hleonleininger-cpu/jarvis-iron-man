"""Cloud-Modell als Hauptmodell (ADR-035): Es antwortet, das lokale Modell springt ein, und
Mail-Inhalte bleiben lokal. Kein echter Aufruf: beide Modelle sind Attrappen."""

import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel

from jarvis_core.agent import (
    Answered,
    ChatError,
    ChatService,
    Notice,
    StreamEvent,
    TextDelta,
    build_service,
)
from jarvis_core.agent import cloud as cloud_module
from jarvis_core.agent import service as service_module
from jarvis_core.agent.sessions import SessionStore
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import CloudConfig, McpServerConfig
from jarvis_core.mcp_hub import McpHub, RequestGuard, current_guard
from jarvis_core.mcp_hub.hub import MAIL_LOCAL_MESSAGE
from jarvis_core.policy import RiskClass

pytestmark = pytest.mark.anyio

FAKE_SERVER = str(Path(__file__).parent / "fake_mcp_server.py")
MAIN = CloudConfig(
    enabled=True, main=True, provider="NVIDIA", model="nvidia-fake",
    base_url="https://integrate.api.nvidia.com/v1",
)  # fmt: skip


class Fake:
    """Modell-Attrappe: merkt sich, was sie zu sehen bekam."""

    def __init__(self, name: str, fail: bool = False, status: int = 0) -> None:
        self.name = name
        self.fail = fail
        self.status = status
        self.calls = 0
        self.seen = ""
        self.tools: list[str] = []

    def model(self) -> Model:
        async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
            self.calls += 1
            if self.status:
                raise ModelHTTPError(self.status, self.name)
            if self.fail:
                raise ModelAPIError(self.name, "nicht erreichbar")
            self.seen = repr(messages)
            self.tools = [t.name for t in info.function_tools]
            yield f"Antwort von {self.name}"

        return FunctionModel(stream_function=stream, model_name=self.name)


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def _settings(tmp_path: Path, cloud: CloudConfig = MAIN, mail: bool = False) -> Settings:
    cfg = McpServerConfig(
        command="python",
        args=[FAKE_SERVER],
        tools={"get_weather": RiskClass.READ, "create_event": RiskClass.WRITE_LOCAL},
        # `mail`: derselbe Attrappen-Server gilt dann als Mailserver.
        mailinhalt=["get_weather"] if mail else [],
        sperre_nach_mail=["create_event"] if mail else [],
    )
    return Settings(data_dir=tmp_path / "data", mcp_servers={"weather": cfg}, cloud=cloud)


def _service(settings: Settings, remote: Fake | None, local: Fake) -> tuple[ChatService, Clock]:
    service = build_service(settings, AuditLog(settings.audit_db_path), local.model(), "lokal")
    model = remote.model() if remote else None
    service._cloud_model = lambda: model  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    clock = Clock()
    service.sessions = SessionStore(clock=clock)
    return service, clock


async def _ask(
    service: ChatService, message: str, channel: str = "api", session: str = "s"
) -> list[StreamEvent]:
    return [e async for e in service.stream(message, channel=channel, session_id=session)]


def _text(events: list[StreamEvent]) -> str:
    return "".join(e.text for e in events if isinstance(e, TextDelta))


def _answered(events: list[StreamEvent]) -> list[str]:
    return [e.model for e in events if isinstance(e, Answered)]


def _last_audit_model(settings: Settings) -> str:
    with sqlite3.connect(settings.audit_db_path) as conn:
        query = "SELECT model FROM audit WHERE tool IS NULL ORDER BY id DESC LIMIT 1"
        return conn.execute(query).fetchone()[0]


@pytest.mark.parametrize("channel", ["api", "voice", "cli"])
async def test_cloud_model_answers_with_tools_and_history(tmp_path: Path, channel: str) -> None:
    settings = _settings(tmp_path)
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, _ = _service(settings, remote, local)

    await _ask(service, "Erzähl etwas über Wale", channel)
    with service.status.listen() as status:
        events = await _ask(service, "Und über Haie?", channel)
    published = [status.get_nowait() for _ in range(status.qsize())]
    assert {"name": "NVIDIA/nvidia-fake"} in [e.data for e in published if e.kind == "model"]

    assert _text(events) == "Antwort von nvidia-fake"
    assert local.calls == 0
    assert "Wale" in remote.seen and "get_weather" in remote.tools
    assert _answered(events) == ["NVIDIA/nvidia-fake"]
    assert _last_audit_model(settings) == "NVIDIA/nvidia-fake"


async def test_local_model_takes_over_when_cloud_fails(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    remote, local = Fake("nvidia-fake", fail=True), Fake("lokal")
    service, _ = _service(settings, remote, local)

    first = await _ask(service, "Erzähl etwas über Wale")
    second = await _ask(service, "Und über Haie?")

    assert _text(first) == "Antwort von lokal"
    assert _answered(first) == ["lokal"] == _answered(second)
    notices = [e.message for e in first + second if isinstance(e, Notice)]
    assert notices == [cloud_module.FALLBACK_MESSAGE]  # einmal, nicht bei jeder Frage
    assert _last_audit_model(settings) == "lokal"


async def test_both_models_down_reports_the_local_one(tmp_path: Path) -> None:
    """Die Meldung nennt den lokalen Fehler, nicht den des Anbieters."""
    remote, local = Fake("nvidia-fake", status=401), Fake("lokal", fail=True)
    service, _ = _service(_settings(tmp_path), remote, local)
    with pytest.raises(ChatError) as error:
        await _ask(service, "Erzähl etwas über Wale")
    assert "401" not in str(error.value)


@pytest.mark.parametrize("cloud", [CloudConfig(), MAIN.model_copy(update={"main": False})])
async def test_without_main_switch_everything_stays_local(
    tmp_path: Path, cloud: CloudConfig
) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, _ = _service(_settings(tmp_path, cloud), remote, local)
    events = await _ask(service, "Erzähl etwas über Wale")
    assert remote.calls == 0 and local.calls == 1
    assert _answered(events) == []


async def test_without_key_the_local_model_answers(tmp_path: Path) -> None:
    local = Fake("lokal")
    service, _ = _service(_settings(tmp_path), None, local)
    events = await _ask(service, "Erzähl etwas über Wale")
    assert _text(events) == "Antwort von lokal"
    assert not [e for e in events if isinstance(e, Notice)]


@pytest.mark.parametrize("channel", ["eval", "nacht"])
async def test_evals_and_night_jobs_stay_local(tmp_path: Path, channel: str) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, _ = _service(_settings(tmp_path), remote, local)
    await _ask(service, "Erzähl etwas über Wale", channel)
    assert remote.calls == 0 and local.calls == 1


@pytest.mark.parametrize(
    "message",
    ["Fass mir die Mail von Tom zusammen", "Was steht in meinen E-Mails?", "Zeig das Postfach"],
)
async def test_mail_questions_stay_local(tmp_path: Path, message: str) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, _ = _service(_settings(tmp_path), remote, local)
    await _ask(service, message)
    assert remote.calls == 0 and local.calls == 1


async def test_mail_turns_never_reach_the_cloud(tmp_path: Path) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, clock = _service(_settings(tmp_path), remote, local)

    await _ask(service, "Fass mir die Mail von Tom Geheimwort zusammen")
    await _ask(service, "Und was wollte er?")  # Folgefrage kurz danach: lokal
    assert remote.calls == 0 and local.calls == 2

    clock.now += cloud_module.MAIL_WINDOW_SECONDS + 1
    await _ask(service, "Erzähl etwas über Wale")
    assert remote.calls == 1
    assert "Geheimwort" not in remote.seen and "Und was wollte er" not in remote.seen
    # Lokal ist der ganze Verlauf weiter da.
    await _ask(service, "Lies die Mail noch einmal")
    assert "Geheimwort" in local.seen and "Wale" in local.seen


async def test_follow_ups_do_not_extend_the_window_forever(tmp_path: Path) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, clock = _service(_settings(tmp_path), remote, local)
    await _ask(service, "Fass mir die Mail von Tom zusammen")
    for _ in range(3):
        clock.now += cloud_module.MAIL_WINDOW_SECONDS / 2
        await _ask(service, "Erzähl etwas über Wale")
    assert remote.calls > 0


async def test_cloud_model_sees_no_mail_tools(tmp_path: Path) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, _ = _service(_settings(tmp_path, mail=True), remote, local)
    await _ask(service, "Erzähl etwas über Wale")
    assert remote.calls == 1 and remote.tools == []  # der ganze Mailserver fehlt


@pytest.mark.parametrize("tool", ["list_mails", "read_mail", "send_mail", "get_weather"])
async def test_hub_refuses_mail_tools_for_a_cloud_request(tmp_path: Path, tool: str) -> None:
    cfg = McpServerConfig(
        command="python",
        tools={tool: RiskClass.READ, "send_mail": RiskClass.EXTERNAL_COMMUNICATION},
        previews={"send_mail": "preview_send"},
        mailinhalt=[tool],
        sperre_nach_mail=["send_mail"],
    )
    hub = McpHub({"post": cfg}, AuditLog(tmp_path / "audit.sqlite3"), "testmodell")
    called: list[str] = []

    async def call(name: str, args: dict[str, object]) -> object:
        called.append(name)
        return {"ok": True}

    token = current_guard.set(RequestGuard(extern=True))
    try:
        assert await hub.gated_call("post", call, tool, {}) == MAIL_LOCAL_MESSAGE
    finally:
        current_guard.reset(token)
    assert called == []


@pytest.mark.parametrize(
    "message",
    [
        "Was steht auf meinem Bildschirm?",
        "Was steht da?",
        "Lies mir die Zwischenablage vor",
        "Welche Fenster sind offen?",
    ],
)
async def test_screen_questions_stay_local(tmp_path: Path, message: str) -> None:
    remote, local = Fake("nvidia-fake"), Fake("lokal")
    service, _ = _service(_settings(tmp_path), remote, local)
    await _ask(service, message)
    assert remote.calls == 0 and local.calls == 1


@pytest.mark.parametrize("tool", ["read_screen", "read_clipboard", "list_windows"])
async def test_hub_keeps_screen_content_from_the_cloud(tmp_path: Path, tool: str) -> None:
    """Auf dem Bildschirm kann eine Mail stehen: was dort zu lesen ist, bleibt lokal."""
    cfg = McpServerConfig(command="python", tools={tool: RiskClass.READ})
    hub = McpHub({"screen": cfg}, AuditLog(tmp_path / "audit.sqlite3"), "testmodell")

    async def call(name: str, args: dict[str, object]) -> object:
        return {"ok": True}

    token = current_guard.set(RequestGuard(extern=True))
    try:
        assert await hub.gated_call("screen", call, tool, {}) == MAIL_LOCAL_MESSAGE
    finally:
        current_guard.reset(token)


async def test_factory_uses_key_short_timeout_and_extra_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import jarvis_core.secrets

    def secret(name: str, field: str) -> str:
        return "geheim"

    monkeypatch.setattr(jarvis_core.secrets, "read_secret_field", secret)
    extra = {"chat_template_kwargs": {"enable_thinking": False}}
    config = MAIN.model_copy(update={"extra_body": extra})
    model = service_module._cloud_model_factory(  # pyright: ignore[reportPrivateUsage]
        config, service_module.CLOUD_MAIN_TIMEOUT_SECONDS
    )()
    assert model is not None and model.model_name == "nvidia-fake"
    assert model.settings == {"extra_body": extra}
