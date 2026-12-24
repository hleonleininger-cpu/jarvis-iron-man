""" "Schreib in TextEdit: ..." ohne Modell (M17.6, M17.7). Das kleine Modell rief dafür kein Werkzeug
auf (gemessen am 24.12.). Es gelten dieselben Grenzen wie im Piloten; es bewegt sich keine Maus."""

import sqlite3
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    ("said", "app", "text"),
    [
        ("Schreib in TextEdit: Hallo, das ist ein Test", "TextEdit", "Hallo, das ist ein Test"),
        # So kommt es aus der Spracherkennung (gemessen):
        ("Schreibt in Textedit. Hallo, das ist ein Test.", "TextEdit", "Hallo, das ist ein Test."),
        ("Schreib in den Editor, hallo das ist ein Test.", "Editor", "hallo das ist ein Test."),
        ("Hey Jarvis, tippe bitte in Text-Edit: Milch und Brot", "TextEdit", "Milch und Brot"),
        ("Schreib in TextEdit am Mac: Hallo", "TextEdit", "Hallo"),
        # Der Text bleibt, wie er gesagt wurde, auch wenn ein Befehl darin steckt.
        ("Schreib in den Editor: Setz Milch auf die Einkaufsliste", "Editor",
         "Setz Milch auf die Einkaufsliste"),
        ("Schreib in TextEdit: Ich bin heute am PC", "TextEdit", "Ich bin heute am PC"),
        ("Schreib in TextEdit: Wir treffen uns in zwei Stunden", "TextEdit",
         "Wir treffen uns in zwei Stunden"),
    ],
)  # fmt: skip
def test_writing_into_the_editor_is_a_fixed_command(said: str, app: str, text: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.TYPE
    assert (request.app, request.text) == (app, text)
    assert befehle.pc_order(said) is None and befehle.pc_default(said) is None  # bleibt hier
    assert befehle.without_mac(said) == said


@pytest.mark.parametrize(
    "said",
    [
        "Schreib in die Einkaufsliste: Milch",
        "Schreib in mein Tagebuch: Heute war es schön",
        "Schreib in TextEdit einen Brief an Oma",  # das soll jemand verfassen: Modell
        "Schreib in TextEdit, dass ich später komme",
        "Schreib Mama auf WhatsApp, ich komme später",
        "Schreib in den Editor",
    ],
)
def test_other_writing_is_not_typed(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl is not befehle.Befehl.TYPE


def test_only_the_place_before_the_text_sends_it_to_the_pc() -> None:
    order = befehle.pc_order("Hey Jarvis, schreib in den Editor am PC: Bis gleich am PC")
    assert order == "schreib in den Editor: Bis gleich am PC"


def test_each_computer_uses_its_own_plain_editor() -> None:
    assert befehle.typing_window("Editor", mac=True) == "TextEdit"
    assert befehle.typing_window("TextEdit", mac=True) == "TextEdit"
    assert befehle.typing_window("TextEdit", mac=False) == "Editor"
    assert befehle.typing_window("Notepad", mac=False) == "Notepad"


async def _say(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    said: str,
    window: str = "Editor",
    channel: str = "voice",
    approve: bool = False,
    field: bool = True,
) -> tuple[str, list[str], list[str], list[tuple[str, str]]]:
    """(Antwort, Rückfragen, ausgeführte Schritte, Audit) mit dem echten Pilot-Server und
    nachgemachter Tastatur."""

    def typing_window(app: str, mac: bool) -> str:
        return window

    monkeypatch.setattr(befehle, "typing_window", typing_window)
    log = tmp_path / "schritte.txt"
    fake = str(Path(__file__).parent / "fake_input_server.py")
    pilot = McpServerConfig(
        command="python",
        args=[fake, str(log), str(tmp_path / "aus"), *([] if field else ["ohne-feld"])],
        tools={
            "read_controls": RiskClass.READ,
            "pilot_steps": RiskClass.WRITE_LOCAL,
            "run_steps": RiskClass.IRREVERSIBLE,
        },
        previews={"run_steps": "preview_run_steps"},
        eingabe=True,
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"input": pilot})
    service = build_service(
        settings, AuditLog(settings.audit_db_path),
        TestModel(custom_output_text="MODELL", call_tools=[]), "t",
    )  # fmt: skip
    text, asked = "", list[str]()
    async for event in service.stream(said, channel=channel, session_id="s", local=True):
        if isinstance(event, TextDelta):
            text += event.text
        if isinstance(event, ConfirmRequested):
            asked.append(event.preview)
            assert service.broker.resolve(event.id, approve)
    with sqlite3.connect(settings.audit_db_path) as conn:
        dump = "\n".join(conn.iterdump())
        rows = conn.execute("SELECT tool, status FROM audit ORDER BY id").fetchall()
    assert "Geheimtext" not in dump, "was getippt wird, steht nie im Audit"
    return text, asked, log.read_text(encoding="utf-8").split() if log.exists() else [], rows


@pytest.mark.anyio
async def test_it_types_without_the_model_and_without_a_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, asked, steps, rows = await _say(
        tmp_path, monkeypatch, "Schreib in den Editor: Geheimtext eins"
    )
    assert text == "Steht in Editor." and asked == [] and steps == ["tippen"]
    assert ("pilot_steps", "ok") in rows


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("approve", "answer", "done"),
    [(True, "Steht in Editor.", ["tippen"]), (False, "Gut, ich schreibe nichts.", [])],
)
async def test_an_unknown_field_is_asked_about_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, approve: bool, answer: str, done: list[str]
) -> None:
    """J-021: Er weiß nicht, wo die Schreibmarke steht, also entscheidet Master."""
    text, asked, steps, _ = await _say(
        tmp_path,
        monkeypatch,
        "Schreib in den Editor: Geheimtext eins",
        approve=approve,
        field=False,
    )
    assert text == answer and len(asked) == 1 and steps == done
    assert "Editor" in asked[0] and "Geheimtext" not in asked[0]


@pytest.mark.anyio
async def test_a_closed_window_is_said_plainly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, _, steps, _ = await _say(
        tmp_path, monkeypatch, "Schreib in TextEdit: Hallo", window="TextEdit"
    )
    assert "TextEdit ist nicht offen" in text and steps == []


@pytest.mark.anyio
async def test_card_numbers_are_never_typed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, asked, steps, _ = await _say(
        tmp_path, monkeypatch, "Schreib in den Editor: 4111 1111 1111 1111", approve=True
    )
    assert steps == [] and asked == [] and "nie" in text


@pytest.mark.anyio
async def test_nothing_is_typed_from_outside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, steps, _ = await _say(
        tmp_path, monkeypatch, "Schreib in den Editor: Hallo", channel="telegram", approve=True
    )
    assert steps == []
