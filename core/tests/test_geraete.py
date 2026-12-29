"""Geräte-Token (ADR-047, ADR-050): je Gerät eines, am PC nur als Hash, Rechte einzeln."""

import asyncio
import json
import os
import sqlite3
import stat
import subprocess
from collections.abc import MutableMapping
from typing import Any

import keyring
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.api import create_app
from jarvis_core.cli.main import app as cli
from jarvis_core.config import Settings
from jarvis_core.config.settings import DevicesConfig, VoiceConfig
from jarvis_core.hardware import power
from jarvis_core.secrets import SECRETS, store_secret
from jarvis_voice import cli_parts
from tests.test_calendar_server import MemoryKeyring

pytestmark = pytest.mark.anyio

API_TOKEN = "haupt-token-des-pc"
MAC = "100.64.0.7"  # ein anderes Gerät im Tailnet
PHONE_HOST = "100.64.0.1"
ON = DevicesConfig(aktiv=True)


@pytest.fixture(autouse=True)
def backend() -> MemoryKeyring:
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    return backend


def _registry(tmp_path: Any) -> DeviceRegistry:
    return DeviceRegistry(tmp_path / "data")


def _app(tmp_path: Any, api_token: str | None = API_TOKEN, **settings: Any) -> FastAPI:
    settings.setdefault("geraete", ON)
    config = Settings(data_dir=tmp_path / "data", phone_host=PHONE_HOST, **settings)
    return create_app(
        config, TestModel(call_tools=[]), "test", api_token=api_token, keepalive_seconds=0.05
    )


def _client(app: FastAPI, address: str = MAC) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1", client=(address, 5000))


def _bearer(token: str | None) -> dict[str, str]:
    return {} if token is None else {"Authorization": f"Bearer {token}"}


def _tools(data: Any) -> list[str]:
    with sqlite3.connect(Settings(data_dir=data / "data").audit_db_path) as db:
        return [row[0] for row in db.execute("SELECT tool FROM audit WHERE tool IS NOT NULL")]


def _get(app: FastAPI, token: str | None, address: str = MAC) -> int:
    return _client(app, address).get("/v1/meldungen", headers=_bearer(token)).status_code


# ---------------------------------------------------------------- Speicher
def test_only_the_hash_is_stored(tmp_path: Any) -> None:
    registry = _registry(tmp_path)
    token = registry.create("mac")
    kennung, _, secret = token.partition(".")
    path = tmp_path / "data" / "geraete.json"
    raw = path.read_text(encoding="utf-8")
    assert kennung in raw and secret not in raw and len(secret) >= 43  # 256 Bit
    if os.name != "nt":  # Windows kennt diese Rechte nicht, dort schützt das Benutzerprofil
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    device = registry.check(token)
    assert device is not None and device.name == "mac" and device.rechte == frozenset()


def test_each_device_has_its_own_token_and_rights(tmp_path: Any) -> None:
    registry = _registry(tmp_path)
    mac, phone = registry.create("mac"), registry.create("iphone")
    registry.set_right("mac", "ton", True)
    first, second = registry.check(mac), registry.check(phone)
    assert first is not None and first.rechte == {"ton"}
    assert second is not None and second.rechte == frozenset()
    assert registry.revoke("iphone")
    assert registry.check(phone) is None and registry.check(mac) is not None
    renewed = registry.renew("mac")
    assert registry.check(mac) is None
    again = registry.check(renewed)
    assert again is not None and again.rechte == {"ton"}
    registry.set_right("mac", "ton", False)
    after = registry.check(renewed)
    assert after is not None and not after.rechte


@pytest.mark.parametrize("name", ["", "Mac", "a b", "../x", "x" * 33])
def test_bad_names_and_rights_are_rejected(tmp_path: Any, name: str) -> None:
    registry = _registry(tmp_path)
    with pytest.raises(ValueError):
        registry.create(name)
    registry.create("mac")
    with pytest.raises(ValueError):
        registry.create("mac")  # doppelt
    with pytest.raises(ValueError):
        registry.set_right("mac", "alles", True)


@pytest.mark.parametrize("content", ["", "{", "[]", '{"a": 1}', '{"a": {"name": "x"}}'])
def test_a_broken_file_lets_nobody_in(tmp_path: Any, content: str) -> None:
    registry = _registry(tmp_path)
    token = registry.create("mac")
    (tmp_path / "data" / "geraete.json").write_text(content, encoding="utf-8")
    assert registry.check(token) is None


# ---------------------------------------------------------------- Server
def test_off_by_default_and_off_changes_nothing(tmp_path: Any) -> None:
    assert Settings().geraete.aktiv is False and VoiceConfig().geraet_token is False
    token = _registry(tmp_path).create("mac")
    off = _app(tmp_path, geraete=DevicesConfig())
    assert _get(off, token) == 401
    assert _get(off, API_TOKEN) == 200
    assert _get(off, None) == 401
    open_phone = _app(tmp_path, geraete=DevicesConfig(), phone_token=False)
    assert _get(open_phone, None) == 200


def test_on_with_a_phone_without_token_is_a_config_error(tmp_path: Any) -> None:
    with pytest.raises(ValidationError, match="phone_token"):
        Settings(geraete=ON, phone_host=PHONE_HOST, phone_token=False)


def test_on_every_v1_route_needs_a_device_token(tmp_path: Any) -> None:
    registry = _registry(tmp_path)
    old = registry.create("mac")
    current = registry.renew("mac")
    revoked = registry.create("alt")
    registry.revoke("alt")
    app = _app(tmp_path)
    routes = [r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/v1/")]
    assert len(routes) >= 12
    client = _client(app)
    # Jede Route mit jedem falschen Token; die Sperre zählt mit, antwortet dann 429.
    for route in routes:
        path = route.path.replace("{request_id}", "x").replace("{session_id}", "x")
        path = path.replace("{aktion_id}", "x").replace("{nummer}", "x")
        for method in sorted(route.methods or ()):
            for wrong in (None, "falsch", old, revoked, API_TOKEN, current + "x"):
                status = client.request(method, path, headers=_bearer(wrong)).status_code
                assert status in (401, 429), (method, path, wrong, status)
    assert _get(app, current) == 200
    assert _get(app, None, "127.0.0.1") == 200  # am PC wie bisher
    assert client.get("/health").status_code == 200


def test_on_a_device_is_still_not_at_the_machine(tmp_path: Any) -> None:
    registry = _registry(tmp_path)
    token = registry.create("mac")
    for right in ("aktionen", "kamerabild", "ton", "pc_anzeige"):
        registry.set_right("mac", right, True)
    client = _client(_app(tmp_path))
    headers = _bearer(token)
    assert client.post("/v1/screen", json={"on": True}, headers=headers).status_code == 403
    assert client.post("/v1/recording", json={"on": True}, headers=headers).status_code == 403


def test_actions_on_the_pc_need_their_own_right(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_core.api import hud

    monkeypatch.setattr(hud, "start_hud", lambda: "läuft")
    registry = _registry(tmp_path)
    token = registry.create("pcnode")
    client = _client(_app(tmp_path))
    assert client.post("/v1/hud/open", headers=_bearer(token)).status_code == 403
    assert client.post("/v1/hud/open", headers=_bearer(API_TOKEN)).status_code == 401
    registry.set_right("pcnode", "pc_anzeige", True)
    assert client.post("/v1/hud/open", headers=_bearer(token)).status_code == 200


def test_lock_after_failed_attempts_but_the_right_token_still_works(tmp_path: Any) -> None:
    token = _registry(tmp_path).create("mac")
    app = _app(tmp_path)
    statuses = [_get(app, "falsch") for _ in range(12)]
    assert statuses[:10] == [401] * 10 and statuses[10:] == [429, 429]
    assert _get(app, None) == 429
    assert _get(app, token) == 200
    assert _client(app).post("/v1/stop", headers=_bearer(token)).status_code == 200  # Not-Aus
    assert _get(app, None, "127.0.0.1") == 200  # am PC zählt nie mit
    assert _get(app, "falsch", "100.64.0.8") == 401  # je Gegenstelle
    assert (
        _tools(tmp_path).count("geraet_abgelehnt") == 2
    )  # je Gegenstelle und Zeitfenster höchstens einer


def test_the_audit_names_the_device_and_no_token_lands_anywhere(
    tmp_path: Any, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    token = _registry(tmp_path).create("mac")
    secret = token.partition(".")[2]
    app = _app(tmp_path)
    client = _client(app)
    body = {"message": "Erzähl mir etwas", "voice": True}
    assert client.post("/v1/chat", json=body, headers=_bearer(token)).status_code == 200
    ask = client.post("/v1/ask", json={"text": "Hallo"}, headers=_bearer(token))
    assert ask.status_code == 200
    assert _get(app, token + "x") == 401
    assert _tools(tmp_path).count("geraet_mac") == 2
    out = capsys.readouterr()
    assert secret not in out.out + out.err + caplog.text
    for path in (tmp_path / "data").rglob("*"):
        if path.is_file():
            assert secret.encode() not in path.read_bytes(), path
    seen = json.loads((tmp_path / "data" / "geraete-gesehen.json").read_text("utf-8"))
    assert list(seen) == [token.partition(".")[0]]


async def test_revoking_ends_the_open_event_stream(tmp_path: Any) -> None:
    registry = _registry(tmp_path)
    token = registry.create("mac")
    app = _app(tmp_path)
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

    headers = [(b"host", b"127.0.0.1"), (b"authorization", f"Bearer {token}".encode())]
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
    registry.revoke("mac")
    await asyncio.wait_for(stream, 10)


# ---------------------------------------------------------------- Befehle am PC
def test_managed_on_the_command_line(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "data"))
    runner = CliRunner()
    made = runner.invoke(cli, ["geraete", "neu", "mac"])
    assert made.exit_code == 0, made.output
    token = made.stdout.strip()
    assert "jarvis secrets set geraet_token" in made.stderr
    assert "aktiv = true" in made.stderr  # Schalter aus: es sagt, wie man ihn einschaltet
    registry = _registry(tmp_path)
    assert registry.check(token) is not None
    assert runner.invoke(cli, ["geraete", "recht", "mac", "ton", "an"]).exit_code == 0
    listed = runner.invoke(cli, ["geraete", "liste"])
    assert "mac" in listed.stdout and "ton" in listed.stdout
    assert token.partition(".")[2] not in listed.stdout
    renewed = runner.invoke(cli, ["geraete", "erneuern", "mac"]).stdout.strip()
    assert renewed != token and registry.check(token) is None
    assert runner.invoke(cli, ["geraete", "widerrufen", "mac"]).exit_code == 0
    assert registry.check(renewed) is None
    assert runner.invoke(cli, ["geraete", "widerrufen", "mac"]).exit_code == 1
    assert runner.invoke(cli, ["geraete", "neu", "Falsch!"]).exit_code == 2


def test_there_is_only_one_device_system() -> None:
    assert "geraet_mac" not in SECRETS and "geraet_token" in SECRETS
    assert not hasattr(Settings(), "mac_token")


# ---------------------------------------------------------------- Client
@pytest.mark.parametrize(("on", "entry"), [(False, "api_token"), (True, "geraet_token")])
def test_voice_client_picks_the_entry(on: bool, entry: str) -> None:
    store_secret("api_token", token="haupt")
    store_secret("geraet_token", token="kenn.geheim")
    client = cli_parts.core_client(Settings(voice=VoiceConfig(geraet_token=on)))
    sent = client._http.headers["authorization"]  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert sent == f"Bearer {'haupt' if entry == 'api_token' else 'kenn.geheim'}"
    assert client._http.follow_redirects is False  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


def test_voice_client_never_falls_back_to_the_main_token() -> None:
    store_secret("api_token", token="haupt")
    client = cli_parts.core_client(Settings(voice=VoiceConfig(geraet_token=True)))
    assert "authorization" not in client._http.headers  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("http://127.0.0.1:8765", True),
        ("http://100.64.0.1:8765", True),
        ("http://pc.tail1234.ts.net:8765", True),
        ("http://192.168.1.5:8765", False),
        ("http://pc.local:8765", False),
        ("http://pc:8765", False),
    ],
)
def test_the_device_token_goes_only_into_the_tailnet(url: str, ok: bool) -> None:
    if ok:
        assert VoiceConfig(core_url=url, geraet_token=True).core_url == url
    else:
        with pytest.raises(ValidationError):
            VoiceConfig(core_url=url, geraet_token=True)
        assert VoiceConfig(core_url=url).core_url == url  # aus: wie bisher


def test_pcnode_sends_a_device_token_only_into_the_tailnet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from mcp_servers.pcnode import server as pcnode

    # Hier zählt die Adresse; den Weg bei ausgeschaltetem Tailscale prüft test_token_weg.py.
    def connected(url: str) -> bool:
        return True

    monkeypatch.setattr(pcnode, "over_tailnet", connected)
    sent: list[str] = []

    def send(method: str, url: str, token: str, body: Any, timeout: float) -> bytes:
        sent.append(url)
        return b"{}"

    store_secret("pc_knoten", url="http://192.168.1.5:8765", token="kenn.geheim")
    assert pcnode.status_data(send).get("ok") is False and not sent
    store_secret("pc_knoten", url="http://100.64.0.1:8765", token="kenn.geheim")
    pcnode.status_data(send)
    assert sent


def test_hiding_the_hud_needs_the_same_right_as_showing_it(tmp_path: Any) -> None:
    registry = _registry(tmp_path)
    token = registry.create("mac")
    app = _app(tmp_path)
    client = _client(app)
    assert client.post("/v1/hud/close", headers=_bearer(token)).status_code == 403
    assert client.post("/v1/hud/close", headers=_bearer(API_TOKEN)).status_code == 401
    registry.set_right("mac", "pc_anzeige", True)
    assert client.post("/v1/hud/close", headers=_bearer(token)).json() == {"status": "ok"}


@pytest.mark.parametrize("on", [False, True])
def test_good_night_ends_jarvis_only_when_switched_on(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, on: bool
) -> None:
    ended: list[bool] = []
    monkeypatch.setattr("jarvis_core.hardware.power.end_jarvis", lambda: ended.append(True) or True)
    registry = _registry(tmp_path)
    token = registry.create("mac")
    app = _app(tmp_path, geraete=DevicesConfig(aktiv=True, gute_nacht_beendet=on))
    client = _client(app)
    assert client.post("/v1/hud/close", headers=_bearer(token)).status_code == 403
    assert ended == []  # ohne das Recht pc_anzeige nie
    registry.set_right("mac", "pc_anzeige", True)
    assert client.post("/v1/hud/close", headers=_bearer(token)).json() == {"status": "ok"}
    assert ended == [True] * on


def test_end_runs_only_the_fixed_stop_task(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(power.subprocess, "run", run)
    assert power.end_jarvis("win32") and seen == [["schtasks", "/Run", "/TN", "JARVIS Stop"]]
    assert not power.end_jarvis("darwin") and len(seen) == 1
