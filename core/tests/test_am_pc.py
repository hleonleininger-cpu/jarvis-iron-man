"""M17.21: gesprochene Sätze mit "am PC" gehen vom Mac an den PC, die Antwort kommt zurück."""

import sys
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    ("said", "sent"),
    [
        ("Was gibt es auf GitHub am PC?", "Was gibt es auf GitHub?"),
        ("Bildschirmzeit am PC", "Bildschirmzeit"),
        ("Wie lange war ich heute am PC?", "Wie lange war ich heute am PC?"),
        ("Hey Jarvis, was läuft gerade auf dem PC?", "Hey Jarvis, was läuft gerade?"),
        ("Am PC: zeig mir die größten Prozesse", "zeig mir die größten Prozesse"),
        ("Schließ Editor am PC", "Schließ Editor"),
    ],
)
def test_orders_for_the_pc_are_recognised(said: str, sent: str) -> None:
    assert befehle.pc_order(said) == sent


@pytest.mark.parametrize(
    "said",
    [
        "Öffne Spotify am PC",  # hat seinen eigenen festen Weg
        "Wie mache ich am PC einen Screenshot?",
        "Ich sitze gerade am PC",
        "Erinnere mich morgen um 8, am PC die Updates zu machen",
        "Was läuft gerade?",
    ],
)
def test_other_sentences_stay_here(said: str) -> None:
    assert befehle.pc_order(said) is None


def _service(tmp_path: Path, answer: str, tools: bool = True) -> ChatService:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    node = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt"), answer],
        tools={"pc_auftrag": RiskClass.WRITE_LOCAL},
        fremdinhalt=True,
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pcnode": node} if tools else {})
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    return build_service(settings, AuditLog(settings.audit_db_path), model, "t")


async def _say(service: ChatService, said: str, channel: str = "voice", local: bool = True) -> str:
    text = ""
    async for event in service.stream(said, channel=channel, session_id="s", local=local):
        if isinstance(event, TextDelta):
            text += event.text
    return text


@pytest.mark.anyio
async def test_the_answer_of_the_pc_is_spoken_and_not_remembered(tmp_path: Path) -> None:
    service = _service(tmp_path, "1 Meldung auf GitHub: a/b: Titel.")
    text = await _say(service, "Was gibt es auf GitHub am PC?")
    assert text == "Am PC: 1 Meldung auf GitHub: a/b: Titel."
    assert "Titel" not in str(service.sessions.history("s"))  # fremder Text, nie ans Modell


@pytest.mark.anyio
@pytest.mark.parametrize(("channel", "local"), [("telegram", True), ("api", False)])
async def test_from_outside_nothing_reaches_the_pc(
    tmp_path: Path, channel: str, local: bool
) -> None:
    service = _service(tmp_path, "GEHEIM")
    text = await _say(service, "Was gibt es auf GitHub am PC?", channel, local)
    assert "GEHEIM" not in text and "eigenen Gerät" in text


@pytest.mark.anyio
async def test_a_mac_without_the_link_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    service = _service(tmp_path, "", tools=False)
    text = await _say(service, "Bildschirmzeit am PC")
    assert text == "Die Verbindung zum PC ist hier noch nicht eingerichtet."


@pytest.mark.anyio
async def test_on_the_pc_itself_nothing_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    service = _service(tmp_path, "", tools=False)
    assert await _say(service, "Was läuft gerade am PC?") == "MODELL"


@pytest.mark.parametrize(
    "said",
    [
        "Öffne Spotify",
        "Öffne Schach",
        "Mach YouTube auf",
        "Schließ Spotify",
        "Bildschirmzeit",
        "Bildschirm Zeit",
        "Was gibt es auf GitHub?",
    ],
)
def test_without_a_machine_these_mean_the_pc(said: str) -> None:
    assert befehle.pc_default(said) == said


@pytest.mark.parametrize(
    "said",
    [
        "Öffne Spotify am Mac",
        "Morgenbriefing",
        "Erinnere mich morgen um 8 an Mathe",
        "Wie geht es?",
    ],
)
def test_these_stay_on_the_mac(said: str) -> None:
    assert befehle.pc_default(said) is None


@pytest.mark.parametrize(
    ("said", "here"),
    [
        ("Öffne Spotify am Mac", "Öffne Spotify"),
        ("Hey Jarvis, öffne Schach auf dem MacBook", "Hey Jarvis, öffne Schach"),
        ("Am Mac: öffne Spotify", "öffne Spotify"),
        ("Wie lange war ich heute am Mac?", "Wie lange war ich heute am Mac?"),
        ("Was kostet ein Akku am Mac?", "Was kostet ein Akku am Mac?"),
    ],
)
def test_am_mac_is_taken_off_only_for_orders(said: str, here: str) -> None:
    assert befehle.without_mac(said) == here


@pytest.mark.parametrize("said", ["Bildschirm Zeit am PC", "Bildschirmzeit am P.C."])
def test_heard_in_two_words_it_is_still_the_screen_time(said: str) -> None:
    order = befehle.pc_order(said)
    assert order is not None
    request = befehle.parse_befehl(order)
    assert request is not None and request.befehl is befehle.Befehl.APP_USAGE


@pytest.mark.anyio
async def test_on_the_mac_opening_goes_to_the_pc(tmp_path: Path) -> None:
    service = _service(tmp_path, "Spotify wird geöffnet.")
    assert await _say(service, "Öffne Spotify") == "Am PC: Spotify wird geöffnet."


@pytest.mark.anyio
async def test_from_outside_the_default_does_not_apply(tmp_path: Path) -> None:
    service = _service(tmp_path, "GEHEIM")
    assert "GEHEIM" not in await _say(service, "Öffne Spotify", "telegram")
