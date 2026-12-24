"""J-012: "Such 5 Restaurants ohne Webseite in Dortmund", dann "Bau eine Seite für Nummer 2".
Ohne Modell, denn das würde Betriebe erfinden. Gebaut wird erst nach Fragerunde und Ja."""

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass

FOUND: dict[str, Any] = {
    "ok": True,
    "ort": "Dortmund",
    "branche": "Restaurants",
    "stand": "2026-12-24",
    "quelle": "© OpenStreetMap-Mitwirkende",
    "betriebe": [
        {
            "name": "Zum St. Kargen",
            "adresse": "",
            "telefon": "",
            "oeffnungszeiten": "",
            "kueche": "",
            "geprueft": False,
        },
        {
            "name": "Belmondo",
            "adresse": "Hohe Str. 12, 44139 Dortmund",
            "telefon": "+49 231 123456",
            "oeffnungszeiten": "Mo-Do 11:00-22:00; So geschlossen",
            "kueche": "italienisch",
            "geprueft": True,
        },
    ],
}
LIST = befehle.prospects_text(FOUND)


@pytest.mark.parametrize(
    ("message", "trade", "place", "count"),
    [
        ("Such mir 5 Restaurants ohne Webseite in Dortmund", "Restaurants", "Dortmund", 5),
        ("Jarvis, suche drei Friseure in Bad Homburg ohne eigene Website.", "Friseure", "Bad Homburg", 3),
        ("Finde Cafés ohne Homepage", "Cafés", "", 5),
        ("Zeig mir Restaurants in Unna, die keine Webseite haben", "Restaurants", "Unna", 5),
        ("Welche Restaurants in Dortmund haben keine Webseite?", "Restaurants", "Dortmund", 5),
        ("Welche Restaurants haben in Dortmund keine eigene Webseite?", "Restaurants", "Dortmund", 5),
    ],
)  # fmt: skip
def test_sentences(message: str, trade: str, place: str, count: int) -> None:
    request = befehle.parse_befehl(message)
    assert request is not None and request.befehl is befehle.Befehl.PROSPECTS
    assert (request.text, request.to, request.count) == (trade, place, count)


@pytest.mark.parametrize(
    "message",
    [
        "Such ein Restaurant in Dortmund",
        "Warum haben Restaurants keine Webseite?",
        "Bau mir eine Webseite über Restaurants ohne Webseite",
        "Such mir 5 Autos raus für 5.000 €",
    ],
)
def test_other_sentences_do_not_search(message: str) -> None:
    request = befehle.parse_befehl(message)
    assert request is None or request.befehl is not befehle.Befehl.PROSPECTS


def test_the_list_names_only_what_is_known() -> None:
    lines = LIST.split("\n")
    assert lines[0] == "Restaurants in Dortmund, zu denen ich keine eigene Webseite finde:"
    assert lines[1] == "1. Zum St. Kargen | im Web nicht gegengeprüft"
    assert lines[2].startswith("2. Belmondo | Hohe Str. 12, 44139 Dortmund | Tel. +49 231 123456")
    assert "OpenStreetMap" in lines[3] and "24.12.2026" in lines[3]


def test_failures_and_an_empty_town() -> None:
    assert befehle.prospects_text({"ok": False, "fehler": "überlastet"}) == "überlastet"
    assert befehle.prospects_text(None) == befehle.NO_PROSPECTS_TEXT
    assert "keine Restaurants in Dortmund" in befehle.prospects_text({**FOUND, "betriebe": []})


def test_only_names_are_read_aloud() -> None:
    spoken = befehle.prospects_spoken(LIST)
    assert "1: Zum St. Kargen; 2: Belmondo." in spoken
    assert "Tel." not in spoken and "11:00" not in spoken
    assert befehle.prospects_spoken("überlastet") == "überlastet"


@pytest.mark.parametrize(
    "message",
    ["Bau eine Seite für Nummer 2", "Jarvis, bau mir eine Webseite für die Nr. 2!",
     "Erstelle mir eine Website für Nummer zwei"],
)  # fmt: skip
def test_a_pick_carries_the_facts(message: str) -> None:
    topic = befehle.prospect_pick(message, LIST)
    assert topic is not None and topic.startswith(
        "Belmondo (Restaurants in Dortmund) | Hohe Str. 12"
    )
    assert "+49 231 123456" in topic and topic.endswith("vor dem Zeigen prüfen")


def test_a_pick_needs_the_list_and_a_valid_number() -> None:
    first = befehle.prospect_pick("Bau eine Seite für Nummer 1", LIST)
    assert (
        first is not None and first.startswith("Zum St. Kargen (") and "gegengeprüft" not in first
    )
    assert befehle.prospect_pick("Bau eine Seite für Nummer 7", LIST) == ""
    # Ohne Liste nie ans Modell: Am 24.12. behauptete es, die Liste sei gelöscht worden.
    assert befehle.prospect_pick("Bau eine Seite für Nummer 1", "Etwas anderes") == ""
    assert befehle.prospect_pick("Bau eine Seite für 3", "Etwas anderes") is None
    assert "Such 5 Restaurants" in befehle.NO_PICK
    assert befehle.prospect_pick("Bau eine Seite über Hunde", LIST) is None


def _service(tmp_path: Path, tool: bool) -> ChatService:
    servers = {
        "forge": McpServerConfig(
            command="python", tools={"claude_task": RiskClass.EXTERNAL_COMMUNICATION}
        ),
    }
    if tool:
        servers["kunden"] = McpServerConfig(
            command="python", tools={"find_prospects": RiskClass.READ}
        )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers=servers, home_location="Dortmund")
    model = TestModel(call_tools=[], custom_output_text="Modell")
    return build_service(settings, AuditLog(settings.audit_db_path), model, "test")


async def _say(service: ChatService, message: str, channel: str = "cli") -> str:
    events = [e async for e in service.stream(message, channel=channel, session_id="s")]
    return "".join(e.text for e in events if isinstance(e, TextDelta))


@pytest.mark.anyio
async def test_from_the_search_to_the_questions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path, tool=True)
    calls: list[tuple[str, dict[str, Any], float | None]] = []

    async def read_tool(tool: str, args: dict[str, Any], limit: float | None = None) -> Any:
        calls.append((tool, args, limit))
        return FOUND

    async def nothing(*_args: Any) -> None:
        return None

    monkeypatch.setattr(service.hub, "read_tool", read_tool)
    monkeypatch.setattr(type(service.hub), "__aenter__", nothing)
    monkeypatch.setattr(type(service.hub), "__aexit__", nothing)
    said = await _say(service, "Such 2 Restaurants ohne Webseite")
    assert said == befehle.PROSPECTS_WAIT + LIST
    wish = {"ort": "Dortmund", "branche": "Restaurants", "anzahl": 2}
    assert calls[0][:2] == ("find_prospects", wish) and (calls[0][2] or 0) >= 100

    # Eine falsche Nummer verbraucht die Liste nicht.
    assert await _say(service, "Bau eine Seite für Nummer 9") == befehle.NO_PICK
    asked = await _say(service, "Bau eine Seite für Nummer 2")
    assert asked.startswith("Fragen zur Webseite über Belmondo (Restaurants in Dortmund)")
    topic = befehle.site_pending_topic(asked)
    assert topic is not None and "+49 231 123456" in topic
    assert "123456" not in befehle.site_query(topic, "Gäste aus der Nähe")
    assert "Tel. +49 231 123456" in befehle.site_task(topic, "Gäste", "")

    spoken = await _say(service, "Such 2 Restaurants ohne Webseite", "voice")
    assert "Tel." not in spoken and "2: Belmondo" in spoken


@pytest.mark.anyio
async def test_without_the_server_nobody_invents_businesses(tmp_path: Path) -> None:
    said = await _say(_service(tmp_path, tool=False), "Such 5 Restaurants ohne Webseite")
    assert said == befehle.PROSPECTS_OFF
