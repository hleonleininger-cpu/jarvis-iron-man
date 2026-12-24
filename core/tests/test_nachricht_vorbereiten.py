"""M17.15: WhatsApp und SMS vorbereiten. JARVIS öffnet nur das Fenster mit dem Text; gesendet wird
nie, das macht Master selbst."""

import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from jarvis_core.agent import befehle
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from mcp_servers.seiten import server
from mcp_servers.seiten.server import prepare_message_data


@pytest.fixture
def opened() -> Iterator[list[str]]:
    urls: list[str] = []

    def opener(url: str) -> bool:
        urls.append(url)
        return url.startswith(("https:", "sms:"))  # WhatsApp als App ist nicht installiert

    server.set_opener(opener)
    yield urls
    server.set_opener(None)


def test_whatsapp_uses_the_app_and_falls_back_to_the_web(opened: list[str]) -> None:
    result = prepare_message_data("WhatsApp", "Ich komme später & bringe Äpfel mit", an="Mama")
    assert result["ok"] is True
    assert "Mama" in result["erledigt"] and "Senden" in result["erledigt"]
    assert [urlsplit(url).scheme for url in opened] == ["whatsapp", "https"]
    for url in opened:
        assert parse_qs(urlsplit(url).query) == {"text": ["Ich komme später & bringe Äpfel mit"]}
    assert urlsplit(opened[1]).hostname == "web.whatsapp.com"
    assert "Äpfel" not in str(result)  # der Text steht nur im Fenster


def test_a_dictated_number_is_made_international(opened: list[str]) -> None:
    for said in ("0171 234-5678", "+49 (0)171 2345678", "0049 171.234.5678", "+49 0171 2345678"):
        prepare_message_data("whatsapp", "Hallo", nummer=said)
        assert parse_qs(urlsplit(opened[-1]).query)["phone"] == ["491712345678"]
    assert prepare_message_data("whatsapp", "Hallo", nummer="ruf mich an")["ok"] is False


def test_sms_only_on_the_mac(opened: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    assert prepare_message_data("sms", "Hallo")["ok"] is False
    assert opened == []
    monkeypatch.setattr(sys, "platform", "darwin")
    assert prepare_message_data("sms", "Hallo du", nummer="0171 2345678")["ok"] is True
    assert opened == ["sms:+491712345678&body=Hallo%20du"]


@pytest.mark.parametrize(("app", "text"), [("whatsapp", "  "), ("signal", "Hallo")])
def test_nothing_is_opened_without_text_or_app(opened: list[str], app: str, text: str) -> None:
    assert prepare_message_data(app, text)["ok"] is False
    assert prepare_message_data("whatsapp", "x" * 2000)["ok"] is False
    assert opened == []


@pytest.mark.parametrize(
    ("said", "app", "to", "text"),
    [
        ("Schreib Mama auf WhatsApp ich komme später", "whatsapp", "Mama", "Ich komme später"),
        ("Schreib Mama auf WhatsApp, dass ich später komme.", "whatsapp", "Mama",
         "Ich komme später"),
        ("Hey Jarvis, schreib an Tante Anna per Whats App: Bin da!", "whatsapp", "Tante Anna",
         "Bin da!"),
        ("Schreib auf WhatsApp: Bis gleich", "whatsapp", "", "Bis gleich"),
        ("Schick eine WhatsApp an Mama, dass ich um 8 da bin", "whatsapp", "Mama",
         "Ich bin um 8 da"),
        ("Schreib eine WhatsApp-Nachricht an meine Mama ich habe Hunger", "whatsapp", "meine Mama",
         "Ich habe Hunger"),
        ("Schick Papa eine SMS: Ruf mich an", "sms", "Papa", "Ruf mich an"),
    ],
)  # fmt: skip
def test_sentences_become_a_draft(said: str, app: str, to: str, text: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is not None and found.befehl is befehle.Befehl.MESSAGE
    assert (found.app, found.to, found.text) == (app, to, text)
    assert befehle.daily_call(found) == ("prepare_message", {"app": app, "text": text, "an": to})


@pytest.mark.parametrize(
    "said",
    [
        "Schreib Mama auf WhatsApp, dass ich nicht weiß wann",  # Satzbau unklar: Modell
        "Schreib Mama auf WhatsApp, ob sie Zeit hat",
        "Öffne WhatsApp",
        "Schreib auf: Milch kaufen",
        "Was hat Mama auf WhatsApp geschrieben?",
    ],
)
def test_other_sentences_are_no_draft(said: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is None or found.befehl is not befehle.Befehl.MESSAGE


def test_whatsapp_opens_on_the_pc_and_sms_stays_on_the_mac() -> None:
    said = "Schreib Mama auf WhatsApp ich komme später"
    assert befehle.pc_default(said) == said
    assert befehle.pc_default("Schick Mama eine SMS: Hallo") is None
    args = {"app": "whatsapp", "text": "Ich komme später", "an": "Mama"}
    assert befehle.pc_opening("prepare_message", args) == (
        "Schreib Mama auf WhatsApp: Ich komme später"
    )
    assert befehle.pc_opening("prepare_message", {**args, "app": "sms"}) is None
    assert befehle.pc_opening("prepare_message", {**args, "nummer": "0171"}) is None


def test_after_reading_mail_a_page_server_can_be_locked_too() -> None:
    tools = {"prepare_message": RiskClass.READ}
    locked = McpServerConfig(
        command="x", tools=tools, netz=True, sperre_nach_mail=["prepare_message"]
    )
    assert locked.sperre_nach_mail == ["prepare_message"]
    with pytest.raises(ValidationError, match="gehören zusammen"):
        McpServerConfig(command="x", tools=tools, sperre_nach_mail=["prepare_message"])


def test_the_template_locks_it_after_mail() -> None:
    template = (Path(__file__).parent.parent / "jarvis.example.toml").read_text(encoding="utf-8")
    assert 'prepare_message = "READ"' in template
    assert 'sperre_nach_mail = ["prepare_message"]' in template
