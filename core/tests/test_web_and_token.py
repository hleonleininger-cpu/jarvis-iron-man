"""Web-Client (ADR-010) und Zugangstoken für die API (ADR-011)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import keyring
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel
from typer.testing import CliRunner

from jarvis_core.api import create_app
from jarvis_core.api.app import WEB_FILES, token_required
from jarvis_core.cli.main import app as cli
from jarvis_core.config import Settings
from jarvis_core.secrets import is_set, read_secret_field
from tests.test_calendar_server import MemoryKeyring

TOKEN = "geheimes-token-123"


def _client(settings: Settings, token: str | None = None) -> TestClient:
    return TestClient(
        create_app(settings, TestModel(custom_output_text="Hallo"), "test", api_token=token),
        base_url=f"http://{settings.host}",
    )


# ------------------------------------------------------------------------------- Web-Client
@pytest.mark.parametrize("path", list(WEB_FILES))
def test_web_files_are_served_with_strict_headers(settings: Settings, path: str) -> None:
    response = _client(settings).get(path)
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-type"].startswith(WEB_FILES[path][1].split(";")[0])


def test_web_client_loads_nothing_from_outside(settings: Settings) -> None:
    client = _client(settings)
    for path in WEB_FILES:
        text = client.get(path).text
        assert not re.search(r"https?://", text), path  # kein CDN, keine Schriften, kein Tracking


def test_web_client_never_injects_html() -> None:
    from jarvis_core.api.app import WEB_DIR

    script = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script
    assert "eval(" not in script and "new Function" not in script


SILENT_JS = """
const code = require("fs").readFileSync(process.argv[2], "utf8");
const part = code.slice(code.indexOf("// Liest Server-Sent Events"), code.indexOf("// Erinnerungen (ADR-013)"));
const readEvents = new Function(part.replace("45000", "200") + "; return readEvents;")();
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function run(signs, thenSilent) {
  let cancelled = false;
  const body = new ReadableStream({
    async start(stream) {
      for (const sign of signs) {
        stream.enqueue(new TextEncoder().encode(sign));
        await pause(80);
      }
      if (!thenSilent) stream.close();
    },
    cancel() { cancelled = true; },
  });
  const events = [];
  const end = await Promise.race([
    readEvents({ body }, (name) => events.push(name)).then(() => "zu Ende", () => "aufgegeben"),
    pause(3000).then(() => "hängt"),
  ]);
  return { end, events, cancelled };
}
(async () => {
  const event = 'event: reminder\\ndata: {}\\n\\n', ping = ": ping\\n\\n";
  console.log(JSON.stringify([
    await run([event], true),
    await run([ping, ping, ping, ping, ping, event], false),  // zusammen länger als die Grenze
  ]));
  process.exit(0);
})();
"""


def test_the_phone_page_notices_a_silent_connection(tmp_path: Path) -> None:
    """Netzwechsel am iPhone: Niemand schließt die Verbindung, sie verstummt nur."""
    from jarvis_core.api.app import WEB_DIR

    node = shutil.which("node")
    if node is None:
        pytest.skip("braucht Node")
    (tmp_path / "probe.js").write_text(SILENT_JS, encoding="utf-8")
    found = subprocess.run(  # noqa: S603
        [node, str(tmp_path / "probe.js"), str(WEB_DIR / "app.js")],
        capture_output=True, encoding="utf-8", timeout=30, check=True,
    )  # fmt: skip
    silent, alive = json.loads(found.stdout)
    assert silent == {"end": "aufgegeben", "events": ["reminder"], "cancelled": True}
    assert alive == {"end": "zu Ende", "events": ["reminder"], "cancelled": False}


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_does_not_describe_itself_without_a_token(settings: Settings, path: str) -> None:
    assert _client(settings, TOKEN).get(path).status_code == 404


def test_web_pages_are_open_but_api_is_guarded(settings: Settings) -> None:
    tailnet = settings.model_copy(update={"host": "100.101.102.103"})
    client = _client(tailnet, TOKEN)
    assert client.get("/").status_code == 200
    assert client.get("/health").status_code == 200


# ------------------------------------------------------------------------------- Token
def test_token_is_required_off_localhost(settings: Settings) -> None:
    assert token_required(settings) is False
    assert token_required(settings.model_copy(update={"host": "100.101.102.103"})) is True
    assert token_required(settings.model_copy(update={"require_api_token": True})) is True
    with pytest.raises(ValueError, match="Zugangstoken"):
        create_app(settings.model_copy(update={"host": "100.101.102.103"}), TestModel(), "t")


@pytest.mark.parametrize(
    "header", [None, "Bearer falsch", "geheimes-token-12", "Bearer geheimes-token-1234", ""]
)
def test_wrong_or_missing_token_is_rejected(settings: Settings, header: str | None) -> None:
    client = _client(settings.model_copy(update={"require_api_token": True}), TOKEN)
    headers = {"Authorization": header} if header is not None else {}
    for method, path, body in (
        ("POST", "/v1/chat", {"message": "Hallo"}),
        ("POST", "/v1/confirm/abc", {"approve": True}),
        ("DELETE", "/v1/sessions/abc", None),
    ):
        response = client.request(method, path, json=body, headers=headers)
        assert response.status_code == 401, (method, path)
        assert response.headers["www-authenticate"] == "Bearer"


def test_right_token_is_accepted(settings: Settings) -> None:
    client = _client(settings.model_copy(update={"require_api_token": True}), TOKEN)
    with client.stream(
        "POST", "/v1/chat", json={"message": "Hallo"}, headers={"Authorization": f"Bearer {TOKEN}"}
    ) as response:
        body = "".join(response.iter_text())
    assert response.status_code == 200 and "event: done" in body
    texts = [
        json.loads(line[6:]).get("text", "")
        for line in body.splitlines()
        if line.startswith("data: ")
    ]
    assert "".join(texts) == "Hallo"


def test_generate_stores_a_strong_token_and_shows_it_once() -> None:
    keyring.set_keyring(MemoryKeyring())
    result = CliRunner().invoke(cli, ["secrets", "generate", "api_token"])
    assert result.exit_code == 0
    token = result.stdout.strip()
    assert len(token) >= 43 and read_secret_field("api_token", "token") == token
    again = CliRunner().invoke(cli, ["secrets", "generate", "api_token"]).stdout.strip()
    assert again != token and is_set("api_token")
    assert CliRunner().invoke(cli, ["secrets", "generate", "notion"]).exit_code == 1


def test_serve_off_localhost_refuses_without_token(
    port_free: None,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import typer
    import uvicorn

    from jarvis_core.cli import main as cli_main

    keyring.set_keyring(MemoryKeyring())
    monkeypatch.setattr(
        cli_main, "load_settings",
        lambda: settings.model_copy(update={"require_api_token": True, "model": "m"}),
    )  # fmt: skip
    started: list[object] = []

    def fake_run(app: object, **kwargs: object) -> None:
        started.append(app)

    monkeypatch.setattr(uvicorn, "run", fake_run)
    with pytest.raises(typer.Exit):
        cli_main.serve()
    assert started == [] and "jarvis secrets generate api_token" in capsys.readouterr().err

    CliRunner().invoke(cli, ["secrets", "generate", "api_token"])
    cli_main.serve()
    assert len(started) == 1 and "Zugang nur mit Token" in capsys.readouterr().err


@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER"])
def test_bearer_scheme_is_case_insensitive(settings: Settings, scheme: str) -> None:
    client = _client(settings.model_copy(update={"require_api_token": True}), TOKEN)
    response = client.delete("/v1/sessions/abc", headers={"Authorization": f"{scheme} {TOKEN}"})
    assert response.status_code == 404  # durchgelassen; die Sitzung gibt es nur nicht


def test_token_without_scheme_is_rejected(settings: Settings) -> None:
    client = _client(settings.model_copy(update={"require_api_token": True}), TOKEN)
    assert client.delete("/v1/sessions/abc", headers={"Authorization": TOKEN}).status_code == 401


def test_phone_address_needs_token_but_local_does_not(settings: Settings) -> None:
    phone = settings.model_copy(update={"phone_host": "100.101.102.103"})
    with pytest.raises(ValueError, match="Zugangstoken"):
        create_app(phone, TestModel(), "test")
    app = create_app(phone, TestModel(custom_output_text="Hallo"), "test", api_token=TOKEN)
    body = {"text": "Hallo"}
    local = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))
    remote = TestClient(app, base_url="http://100.101.102.103:8765", client=("100.64.0.7", 50000))
    with local, remote:
        assert local.post("/v1/ask", json=body).status_code == 200
        assert remote.post("/v1/ask", json=body).status_code == 401
        ok = remote.post("/v1/ask", json=body, headers={"Authorization": f"Bearer {TOKEN}"})
        assert ok.status_code == 200


def test_phone_without_token_only_when_switched_off(settings: Settings) -> None:
    phone = settings.model_copy(update={"phone_host": "100.101.102.103", "phone_token": False})
    app = create_app(phone, TestModel(custom_output_text="Hallo"), "test")
    remote = TestClient(app, base_url="http://100.101.102.103:8765", client=("100.64.0.7", 50000))
    with remote:
        assert remote.post("/v1/ask", json={"text": "Hallo"}).status_code == 200
    with pytest.raises(ValueError, match="Tailscale"):
        Settings(phone_host="192.168.0.5", phone_token=False)


@pytest.mark.parametrize(
    "value",
    ["0.0.0.0", "127.0.0.1", "8.8.8.8", "gamepc", "192.168.0.5", "10.0.0.7", "fd00::1"],
)
def test_phone_host_must_be_a_tailnet_address(value: str) -> None:
    with pytest.raises(ValueError, match="phone_host muss"):
        Settings(phone_host=value)


@pytest.mark.parametrize("value", ["100.101.102.103", "fd7a:115c:a1e0::5"])
def test_phone_host_in_the_tailnet_still_loads(value: str) -> None:
    loaded = Settings(host="127.0.0.1", phone_host=value)
    assert (loaded.host, loaded.phone_host) == ("127.0.0.1", value)


@pytest.mark.parametrize("word", ["/neu", " /New "])
def test_ask_starts_a_new_session_like_chat_does(tmp_path: Path, word: str) -> None:
    app = create_app(Settings(data_dir=tmp_path / "data"), TestModel(), "test")
    client = TestClient(app, base_url="http://127.0.0.1")
    client.post("/v1/ask", json={"text": "hallo", "session_id": "mac-zentrale"})
    assert app.state.service.sessions.history("mac-zentrale")
    reply = client.post("/v1/ask", json={"text": word, "session_id": "mac-zentrale"}).json()
    assert reply == {
        "antwort": "Neues Gespräch.",
        "session_id": "mac-zentrale",
        "bestaetigung_noetig": False,
    }
    assert not app.state.service.sessions.history("mac-zentrale")
