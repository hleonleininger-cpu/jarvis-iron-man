"""M17.8: "Morgenbriefing" und "Nachrichten" ohne Modell, aus echten Werkzeugdaten."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Morgenbriefing", befehle.Befehl.BRIEFING),
        ("Mach mir mein Briefing", befehle.Befehl.BRIEFING),
        ("Gib mir das Morgenbriefing bitte", befehle.Befehl.BRIEFING),
        ("Was gibt es Neues?", befehle.Befehl.NEWS),
        ("Die Nachrichten bitte", befehle.Befehl.NEWS),
        ("Was gibt's Neues?", befehle.Befehl.NEWS),
    ],
)
def test_briefing_and_news_are_fixed_commands(said: str, expected: befehle.Befehl) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is expected


@pytest.mark.parametrize("said", ["Schick eine Nachricht an Tom", "Was gibt es zu essen?"])
def test_other_sentences_go_elsewhere(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl not in (befehle.Befehl.BRIEFING, befehle.Befehl.NEWS)


async def _say(tmp_path: Path, said: str, with_news: bool = True) -> tuple[str, str]:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    web = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt")],
        tools={"news_briefing": RiskClass.READ},
        fremdinhalt=True,
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"web": web} if with_news else {})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(custom_output_text="MODELL", call_tools=[]), "t"
    )  # fmt: skip
    text = ""
    async for event in service.stream(said, channel="cli", session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
    return text, str(service.sessions.history("s"))


@pytest.mark.anyio
async def test_news_are_read_with_their_source_and_kept_out_of_the_history(tmp_path: Path) -> None:
    text, history = await _say(tmp_path, "Was gibt es Neues?")
    assert text == "Schlagzeilen: Erste Meldung (Tagesschau). Zweite Meldung (heise)."
    assert "Erste Meldung" not in history  # fremder Text kommt nie ins Gespräch mit dem Modell


@pytest.mark.anyio
async def test_the_briefing_has_the_day_and_then_the_news(tmp_path: Path) -> None:
    text, _ = await _say(tmp_path, "Morgenbriefing")
    assert text.startswith("Guten ") and "Termine" in text
    assert text.endswith("Zweite Meldung (heise).")


@pytest.mark.anyio
async def test_without_news_sources_the_briefing_still_works(tmp_path: Path) -> None:
    text, _ = await _say(tmp_path, "Morgenbriefing", with_news=False)
    assert "Termine" in text and "Schlagzeilen" not in text
    text, _ = await _say(tmp_path, "Nachrichten", with_news=False)
    assert "nicht eingerichtet" in text


def _with_mail(tmp_path: Path) -> Settings:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    args = [fake, str(tmp_path / "x.txt")]
    web = McpServerConfig(command="python", args=args, tools={"news_briefing": RiskClass.READ})
    mail = McpServerConfig(command="python", args=args, tools={"list_mails": RiskClass.READ})
    return Settings(data_dir=tmp_path / "data", mcp_servers={"web": web, "mail": mail})


@pytest.mark.anyio
async def test_the_briefing_counts_unread_mail_without_naming_any(tmp_path: Path) -> None:
    settings = _with_mail(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    text = ""
    async for event in service.stream("Morgenbriefing", channel="cli", session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
    assert "Du hast 2 ungelesene Mails." in text
    assert "Geheim" not in text and "Lena" not in text


@pytest.mark.anyio
async def test_telegram_learns_nothing_about_mail(tmp_path: Path) -> None:
    settings = _with_mail(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    text = ""
    async for event in service.stream("Morgenbriefing", channel="telegram", session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
    assert "ungelesen" not in text


@pytest.mark.anyio
async def test_the_scheduled_morning_routine_brings_mail_count_and_news(tmp_path: Path) -> None:
    settings = _with_mail(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    text = await service.routine_text("morgen")
    assert text is not None and text.startswith("Guten Morgen")
    assert "Du hast 2 ungelesene Mails." in text and "Schlagzeilen" in text
    evening = await service.routine_text("abend")
    assert evening is not None and "Schlagzeilen" not in evening


@pytest.mark.parametrize(
    ("count", "said"),
    [
        (0, "Keine ungelesenen Mails."),
        (1, "Du hast eine ungelesene Mail."),
        (25, "Du hast mindestens 25 ungelesene Mails."),
    ],
)
def test_the_unread_sentence(count: int, said: str) -> None:
    mails = [{"id": "x"} for _ in range(count)]
    assert befehle.unread_text({"ok": True, "mails": mails}) == said
    assert befehle.unread_text({"ok": False, "fehler": "x"}) == ""
