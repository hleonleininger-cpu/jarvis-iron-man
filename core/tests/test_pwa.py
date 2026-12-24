"""M8.1 Web-Oberfläche als App auf dem Home-Bildschirm (PWA)."""

import json
import re
import struct
from datetime import date
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.api import create_app
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass


def _client(settings: Settings) -> TestClient:
    return TestClient(
        create_app(settings, TestModel(custom_output_text="Hallo"), "test"),
        base_url=f"http://{settings.host}",
    )


def _png_size(data: bytes) -> tuple[int, int]:
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])  # type: ignore[return-value]


def test_manifest_is_valid_and_icons_exist(settings: Settings) -> None:
    client = _client(settings)
    response = client.get("/manifest.webmanifest")
    assert response.headers["content-type"].startswith("application/manifest+json")
    manifest = json.loads(response.text)
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    assert manifest["name"] == "JARVIS" and manifest["lang"] == "de"
    for icon in manifest["icons"]:
        size = int(icon["sizes"].split("x")[0])
        assert _png_size(client.get(icon["src"]).content) == (size, size)
    assert {i["sizes"] for i in manifest["icons"]} >= {"192x192", "512x512"}


def test_touch_icon_and_index_link_everything(settings: Settings) -> None:
    client = _client(settings)
    assert _png_size(client.get("/apple-touch-icon.png").content) == (180, 180)
    html = client.get("/").text
    assert 'rel="manifest" href="/manifest.webmanifest"' in html
    assert 'rel="apple-touch-icon" href="/apple-touch-icon.png"' in html
    assert 'name="apple-mobile-web-app-capable" content="yes"' in html
    assert re.search(r'name="theme-color"', html)
    assert "manifest-src 'self'" in client.get("/").headers["content-security-policy"]


def test_manifest_and_icons_need_no_token_but_api_does(settings: Settings) -> None:
    client = TestClient(
        create_app(settings, TestModel(), "test", api_token="geheim"),
        base_url=f"http://{settings.host}",
    )
    assert client.get("/manifest.webmanifest").status_code == 200  # Safari sendet kein Token
    assert client.get("/icon-192.png").status_code == 200
    assert client.get("/v1/tiles").status_code == 401


# ------------------------------------------------------------ M8.7 gemeinsames Gespräch
def _say(client: TestClient, message: str, session_id: str | None = None) -> list[str]:
    body = {"message": message, **({"session_id": session_id} if session_id else {})}
    with client.stream("POST", "/v1/chat", json=body) as response:
        return [line for line in response.iter_lines() if line.startswith("data:")]


def test_clients_without_id_share_one_conversation(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="Hallo"), "test")
    pc = TestClient(app, base_url=f"http://{settings.host}")
    phone = TestClient(app, base_url=f"http://{settings.host}")
    done = _say(pc, "Merk dir: ich mag Tee")[-1]
    assert '"session_id": "haupt"' in done and '"neu": true' in done
    done = _say(phone, "Und jetzt?")[-1]
    assert '"neu": false' in done  # das iPhone sieht das Gespräch vom PC
    assert len(app.state.service.sessions.history("haupt")) == 4


def test_slash_neu_forgets_the_shared_conversation_for_everyone(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="Hallo"), "test")
    client = TestClient(app, base_url=f"http://{settings.host}")
    _say(client, "Hallo")
    assert app.state.service.sessions.history("haupt")
    lines = _say(client, "/neu")
    assert "Neues Gespräch." in lines[0]
    assert app.state.service.sessions.history("haupt") == []
    assert '"neu": true' in _say(client, "Hallo")[-1]  # wieder frisch, nichts Altes im Verlauf


def test_own_session_ids_stay_separate(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="Hallo"), "test")
    client = TestClient(app, base_url=f"http://{settings.host}")
    _say(client, "A", "eigene")
    assert app.state.service.sessions.history("eigene")
    assert app.state.service.sessions.history("haupt") == []


# ------------------------------------------------------- M8.3 / M8.5 Kurzbefehle: /v1/ask
def test_ask_returns_the_answer_as_plain_text(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="Guten Tag, Master."), "test")
    client = TestClient(app, base_url=f"http://{settings.host}")
    body = client.post("/v1/ask", json={"text": "Hallo"}).json()
    assert body == {
        "antwort": "Guten Tag, Master.",
        "session_id": "haupt",
        "bestaetigung_noetig": False,
    }
    assert app.state.service.sessions.history("haupt")  # gleiches Gespräch wie HUD und Web


def test_ask_runs_fixed_commands_without_the_model(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="MODELL"), "test")
    client = TestClient(app, base_url=f"http://{settings.host}")
    answer = client.post("/v1/ask", json={"text": "/countdown"}).json()["antwort"]
    assert answer.startswith("Countdown:") and "MODELL" not in answer


def test_ask_needs_a_token_off_loopback_and_validates_input(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="ok"), "test", api_token="geheim")
    client = TestClient(app, base_url=f"http://{settings.host}")
    assert client.post("/v1/ask", json={"text": "Hallo"}).status_code == 401
    auth = {"Authorization": "Bearer geheim"}
    assert client.post("/v1/ask", json={"text": "Hallo"}, headers=auth).status_code == 200
    assert client.post("/v1/ask", json={"text": "  "}, headers=auth).status_code == 422
    assert client.post("/v1/ask", json={}, headers=auth).status_code == 422


def test_ask_denies_confirmations_and_says_where_to_confirm(tmp_path: Path) -> None:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    cfg = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "writes.log")],
        tools={"create_event": RiskClass.WRITE_REVERSIBLE},
        previews={"create_event": "preview_create_event"},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"cal": cfg})
    model = TestModel(call_tools=["create_event"], custom_output_text="Erledigt.")
    client = TestClient(create_app(settings, model, "test"), base_url=f"http://{settings.host}")
    body = client.post("/v1/ask", json={"text": "Lege einen Termin an"}).json()
    assert body["bestaetigung_noetig"] is True
    assert "Bestätigung" in body["antwort"]
    assert not (tmp_path / "writes.log").exists()  # nichts wurde geschrieben


# ----------------------------------------------------------- M8.4 Meldungen für Kurzbefehle
def test_meldungen_lists_new_announcements_and_counts_the_phone_as_listener(
    settings: Settings,
) -> None:
    app = create_app(settings, TestModel(custom_output_text="ok"), "test", api_token="geheim")
    client = TestClient(app, base_url=f"http://{settings.host}")
    auth = {"Authorization": "Bearer geheim"}
    assert client.get("/v1/meldungen").status_code == 401
    first = client.get("/v1/meldungen", headers=auth).json()
    assert first == {"stand": 0, "meldungen": []}
    watcher = app.state.watcher
    assert watcher.listening  # das Handy hat gerade nachgefragt
    watcher.announce("Guten Morgen, Master.")
    watcher.announce("Warnung: Regen um 15 Uhr.")
    body = client.get("/v1/meldungen?nach=0", headers=auth).json()
    assert body["stand"] == 2
    assert [m["text"] for m in body["meldungen"]] == [
        "Guten Morgen, Master.",
        "Warnung: Regen um 15 Uhr.",
    ]
    assert [m["warnung"] for m in body["meldungen"]] == [False, True]
    assert client.get("/v1/meldungen?nach=2", headers=auth).json()["meldungen"] == []
    assert client.get("/v1/meldungen?nach=1", headers=auth).json()["meldungen"][0]["nr"] == 2


def test_recent_log_is_bounded_and_listening_expires() -> None:
    import time

    from jarvis_core.agent.reminders import RECENT_MAX, ReminderWatcher
    from jarvis_core.audit import AuditLog

    watcher = ReminderWatcher({}, AuditLog(Path(":memory:")))
    assert not watcher.listening
    watcher.touch_remote()
    assert watcher.listening
    watcher._remote_seen = time.monotonic() - 3600  # pyright: ignore[reportPrivateUsage]
    assert not watcher.listening
    for i in range(RECENT_MAX + 10):
        watcher.announce(f"m{i}")
    stand, items = watcher.recent(0)
    assert stand == RECENT_MAX + 10 and len(items) == RECENT_MAX and items[0][0] == 11


# ------------------------------------------------------------------ M8.6 Widget
def test_widget_lines_summarize_the_tiles_in_plain_text() -> None:
    from jarvis_core.agent.tiles import widget_lines

    tiles: dict[str, Any] = {
        "system": {"ok": True, "cpu": 23, "ram": 61, "akku": None},
        "termine": {
            "ok": True,
            "eintraege": [
                {"titel": "Zahnarzt", "start": "2026-11-21T15:10:00+01:00", "ganztaegig": False}
            ],
        },
        "missionen": {
            "ok": True,
            "anzahl": 3,
            "eintraege": [{"text": "Steuer", "faellig": "2026-11-20", "ueberfaellig": True}],
        },
        "fokus": {"ok": False, "grund": "x"},
    }
    today = date(2026, 11, 21)
    assert widget_lines(tiles, today) == [
        "Termin: 15:10 Zahnarzt",
        "Offene Aufgaben: 3",
        "Überfällig: Steuer",
        "PC: CPU 23 %, RAM 61 %",
    ]
    # Die Kachel reicht eine Woche voraus: ohne Tag sähe ein Termin am Freitag aus wie heute.
    assert widget_lines(tiles, date(2026, 11, 20))[0] == "Termin: morgen 15:10 Zahnarzt"
    assert widget_lines(tiles, date(2026, 11, 17))[0] == "Termin: 21.11. 15:10 Zahnarzt"
    tiles["termine"]["eintraege"] = []
    assert widget_lines(tiles, today)[0] == "Keine Termine in den nächsten 7 Tagen."
    assert widget_lines({"termine": {"ok": False}}, today) == ["Keine Daten."]


def test_widget_endpoint_needs_the_token_and_returns_text(settings: Settings) -> None:
    app = create_app(settings, TestModel(custom_output_text="ok"), "test", api_token="geheim")
    client = TestClient(app, base_url=f"http://{settings.host}")
    assert client.get("/v1/widget").status_code == 401
    body = client.get("/v1/widget", headers={"Authorization": "Bearer geheim"}).json()
    assert body["text"] == "\n".join(body["zeilen"]) and body["zeilen"]
