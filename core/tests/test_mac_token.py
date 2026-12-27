"""S2 (ADR-046, ADR-048): eigenes Geräte-Token für den Mac-Client, standardmäßig aus."""

import asyncio
from collections.abc import MutableMapping
from typing import Any

import keyring
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from keyring.errors import KeyringError
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from jarvis_core.api import create_app
from jarvis_core.cli.main import app as cli
from jarvis_core.config import Settings
from jarvis_core.config.settings import VoiceConfig
from jarvis_core.secrets import delete_secret, generate_secret, read_secret_field
from jarvis_voice import cli_parts
from tests.test_calendar_server import MemoryKeyring

pytestmark = pytest.mark.anyio

API_TOKEN = "haupt-token-des-pc"
MAC = "100.64.0.7"  # ein anderes Gerät im Tailnet
PHONE_HOST = "100.64.0.1"


@pytest.fixture(autouse=True)
def backend() -> MemoryKeyring:
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    return backend


def _app(tmp_path: Any, api_token: str | None = API_TOKEN, **settings: Any) -> FastAPI:
    config = Settings(data_dir=tmp_path / "data", phone_host=PHONE_HOST, **settings)
    return create_app(
        config, TestModel(call_tools=[]), "test", api_token=api_token, keepalive_seconds=0.05
    )


def _get(app: FastAPI, token: str | None, address: str = MAC) -> int:
    client = TestClient(app, base_url="http://127.0.0.1", client=(address, 5000))
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return client.get("/v1/meldungen", headers=headers).status_code


def test_off_by_default() -> None:
    assert Settings().mac_token is False
    assert VoiceConfig().mac_token is False


def test_off_changes_nothing(tmp_path: Any) -> None:
    device = generate_secret("geraet_mac")
    strict = _app(tmp_path)
    assert _get(strict, device) == 401  # aus: das Geräte-Token gilt nicht
    assert _get(strict, API_TOKEN) == 200
    assert _get(strict, None) == 401
    assert _get(_app(tmp_path, phone_token=False), None) == 200  # Handy ohne Token wie bisher


def test_on_needs_a_valid_token_from_other_devices(tmp_path: Any) -> None:
    device = generate_secret("geraet_mac")
    app = _app(tmp_path, mac_token=True)
    assert _get(app, device) == 200
    assert _get(app, API_TOKEN) == 200
    for wrong in (None, "", "falsch", device + "x", device[:-1]):
        assert _get(app, wrong) == 401, wrong
    assert _get(app, None, "127.0.0.1") == 200  # am PC selbst wie bisher


def test_on_overrides_the_open_phone_access(tmp_path: Any) -> None:
    """Sonst sperrte ein Widerruf nichts aus: ohne Token käme jeder weiter."""
    device = generate_secret("geraet_mac")
    app = _app(tmp_path, api_token=None, mac_token=True, phone_token=False)
    assert _get(app, None) == 401
    assert _get(app, device) == 200


def test_revoking_and_renewing_work_without_restart(tmp_path: Any) -> None:
    app = _app(tmp_path, mac_token=True)
    old = generate_secret("geraet_mac")
    assert _get(app, old) == 200
    new = generate_secret("geraet_mac")
    assert old != new and _get(app, old) == 401 and _get(app, new) == 200
    assert delete_secret("geraet_mac")
    assert _get(app, new) == 401


def test_broken_keyring_locks_out(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    device = generate_secret("geraet_mac")
    app = _app(tmp_path, mac_token=True)

    def broken(service: str, username: str) -> str | None:
        raise KeyringError("zu")

    monkeypatch.setattr(keyring.get_keyring(), "get_password", broken)
    assert _get(app, device) == 401
    assert _get(app, API_TOKEN) == 200


def test_device_token_gives_no_actions_on_the_pc(tmp_path: Any) -> None:
    device = generate_secret("geraet_mac")
    client = TestClient(
        _app(tmp_path, mac_token=True), base_url="http://127.0.0.1", client=(MAC, 5000)
    )
    headers = {"Authorization": f"Bearer {device}"}
    assert client.post("/v1/hud/open", headers=headers).status_code == 401


def test_token_appears_in_no_output_and_no_file(
    tmp_path: Any, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    device = generate_secret("geraet_mac")
    app = _app(tmp_path, mac_token=True)
    client = TestClient(app, base_url="http://127.0.0.1", client=(MAC, 5000))
    headers = {"Authorization": f"Bearer {device}"}
    body = {"message": "Erzähl mir etwas", "voice": True}
    assert client.post("/v1/chat", json=body, headers=headers).status_code == 200
    assert client.post("/v1/stop", headers=headers).status_code == 200
    assert _get(app, "x" + device) == 401

    out = capsys.readouterr()
    assert device not in out.out + out.err + caplog.text
    for path in (tmp_path / "data").rglob("*"):
        if path.is_file():
            assert device.encode() not in path.read_bytes(), path


async def test_revoking_ends_the_open_event_stream(tmp_path: Any) -> None:
    device = generate_secret("geraet_mac")
    app = _app(tmp_path, mac_token=True)
    ready = asyncio.Event()
    status: list[int] = []

    async def receive() -> dict[str, object]:
        await asyncio.Event().wait()  # der Client trennt nie
        raise AssertionError

    async def send(message: MutableMapping[str, Any]) -> None:
        if message["type"] == "http.response.start":
            status.append(message["status"])
        elif b"event: ready" in message.get("body", b""):
            ready.set()

    headers = [(b"host", b"127.0.0.1"), (b"authorization", f"Bearer {device}".encode())]
    scope = {
        "type": "http", "method": "GET", "path": "/v1/events", "raw_path": b"/v1/events",
        "query_string": b"", "headers": headers, "client": (MAC, 5000),
        "server": ("127.0.0.1", 8765), "scheme": "http", "http_version": "1.1", "root_path": "",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
    }  # fmt: skip
    stream = asyncio.create_task(app(scope, receive, send))
    await asyncio.wait_for(ready.wait(), 30)
    await asyncio.sleep(0.2)
    assert status == [200] and not stream.done()
    delete_secret("geraet_mac")
    await asyncio.wait_for(stream, 10)


@pytest.mark.parametrize(("on", "entry"), [(False, "api_token"), (True, "geraet_mac")])
def test_voice_client_picks_the_entry(
    monkeypatch: pytest.MonkeyPatch, on: bool, entry: str
) -> None:
    asked: list[str] = []

    def read(name: str, field: str) -> str:
        asked.append(name)
        return f"wert-{name}"

    monkeypatch.setattr(cli_parts, "read_secret_field", read)
    client = cli_parts.core_client(Settings(voice=VoiceConfig(mac_token=on)))
    assert asked == [entry]
    sent = client._http.headers["authorization"]  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert sent == f"Bearer wert-{entry}"


def test_voice_client_never_falls_back_to_the_main_token() -> None:
    generate_secret("api_token")
    client = cli_parts.core_client(Settings(voice=VoiceConfig(mac_token=True)))
    assert "authorization" not in client._http.headers  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


def test_managed_with_the_existing_secret_commands() -> None:
    runner = CliRunner()
    made = runner.invoke(cli, ["secrets", "generate", "geraet_mac"])
    assert made.exit_code == 0
    token = read_secret_field("geraet_mac", "token")
    assert token and made.stdout.strip() == token
    assert "jarvis secrets set geraet_mac" in made.stderr
    listed = runner.invoke(cli, ["secrets", "status"])
    assert "geraet_mac: gesetzt" in listed.stdout and token not in listed.stdout
    assert runner.invoke(cli, ["secrets", "delete", "geraet_mac"]).exit_code == 0
    assert read_secret_field("geraet_mac", "token") is None
