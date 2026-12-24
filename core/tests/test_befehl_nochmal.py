"""J-019: "Was hast du gesagt?", Gewohnheiten, Ton an und aus, Lernstand-Fragen, ohne Modell."""

from pathlib import Path
from typing import Any

import pytest

from jarvis_core.agent.befehle import Befehl, daily_call, parse_befehl
from jarvis_core.agent.service import ChatService
from mcp_servers.pc import server as pc
from tests.test_befehl_tagesablauf import _service  # pyright: ignore[reportPrivateUsage]
from tests.test_pc_mac import mac

HABITS = {
    "ok": True,
    "offen_heute": ["Lesen", "Dehnen"],
    "gewohnheiten": [{"id": 7, "name": "Lesen"}, {"id": 8, "name": "Dehnen"}],
}


async def _said(service: ChatService, text: str, session: str = "s1") -> str:
    events = [e async for e in service.stream(text, channel="cli", session_id=session)]
    return "".join(str(getattr(e, "text", "")) for e in events)


@pytest.mark.anyio
async def test_the_last_answer_is_repeated_word_for_word(tmp_path: Path) -> None:
    """Auch schnelle Antworten, die nicht im Verlauf stehen (Kopfrechnen, Uhrzeit)."""
    service = _service(tmp_path)
    first = await _said(service, "Was ist 3 mal 4?")
    assert "12" in first
    for again in ("Was hast du gesagt?", "Wiederhol das", "Sag das nochmal", "Wie bitte?"):
        assert await _said(service, again) == first
    # Jede Sitzung für sich: am Handy kommt nicht, was am Rechner gesagt wurde.
    assert await _said(service, "Was hast du gesagt?", "s2") == "Ich habe hier noch nichts gesagt."
    service.sessions.clear("s1")
    assert await _said(service, "Was hast du gesagt?") == "Ich habe hier noch nichts gesagt."


@pytest.mark.anyio
async def test_habits_are_read_and_ticked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = _service(tmp_path)
    ticked: list[object] = []

    async def read(tool: str, _args: dict[str, Any], *_rest: object) -> Any:
        return HABITS if tool == "list_habits" else {"ok": True, "eintraege": []}

    async def write(tool: str, args: dict[str, Any]) -> Any:
        ticked.append((tool, args))
        return {"ok": True}

    monkeypatch.setattr(service.hub, "read_tool", read)
    monkeypatch.setattr(service.hub, "has_read_tool", lambda _tool: True)  # pyright: ignore
    monkeypatch.setattr(service.hub, "call_internal_args", write)
    assert await _said(service, "Welche Gewohnheiten sind heute noch offen?") == (
        "Heute noch offen: Lesen, Dehnen."
    )
    assert await _said(service, "Hak Lesen ab") == "Abgehakt: Lesen."
    assert await _said(service, "Hak meine Gewohnheit Dehnen ab") == "Abgehakt: Dehnen."
    assert ticked == [("check_habit", {"id": 7}), ("check_habit", {"id": 8})]


@pytest.mark.parametrize(
    ("said", "action"),
    [("Ton an", "an"), ("Ton wieder an", "an"), ("Mach den Ton an", "an"),
     ("Ton aus", "aus"), ("Stumm", "aus"), ("Schalte stumm", "aus")],
)  # fmt: skip
def test_sound_on_never_mutes(said: str, action: str) -> None:
    """Vorher schaltete beides nur um: "Ton an" machte bei laufendem Ton stumm."""
    request = parse_befehl(said)
    assert request is not None
    assert daily_call(request) == ("set_volume", {"aktion": action})


def test_sound_on_and_off_are_set_on_the_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, rec = mac()
    monkeypatch.setattr(pc, "adapter", lambda: adapter)
    assert pc.volume_data("an")["erledigt"] == "Ton ist an."
    assert "set volume output muted false\n" in rec.last_script()
    assert pc.volume_data("aus")["erledigt"] == "Ton ist aus."
    assert "set volume output muted true\n" in rec.last_script()


@pytest.mark.parametrize(
    ("said", "wanted"),
    [("Wie viele Karten sind fällig?", Befehl.LERNSTAND),
     ("Wann ist meine nächste Klausur?", Befehl.LERNSTAND),
     ("Hilfe", Befehl.DIRECT)],
)  # fmt: skip
def test_more_questions_without_the_model(said: str, wanted: Befehl) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is wanted
