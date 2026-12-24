"""M14.8: Vinted-Bestand. Lokal, ohne Netz; hochgeladen und abgeschickt wird nie etwas."""

import ast
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass
from mcp_servers.vinted import server
from tests.test_team_rollen import say

TODAY = date(2026, 12, 23)


@pytest.fixture(autouse=True)
def _files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_file", tmp_path / "vinted.sqlite3")
    monkeypatch.setattr(server, "_listings", tmp_path / "inserate")


def _hoodie(price: float = 25) -> int:
    done = server.add_data("Hoodie schwarz", price, "Nike", "M", "wie neu", "", TODAY)
    assert done["ok"] is True
    return done["id"]


def test_from_stock_to_sold() -> None:
    _hoodie()
    assert server.vinted_list("offen")["artikel"][0]["zustand"] == "Sehr gut"
    assert server.update_data("nike", "online", None, TODAY)["ok"] is True
    done = server.update_data("hoodie", "verkauft", 22.5, TODAY)
    assert done["erledigt"] == "Hoodie schwarz: Stand verkauft, Preis 22,50 €."
    tasks = server.tasks_data(TODAY)
    assert (tasks["verkauft"], tasks["einnahmen"], tasks["aufgaben"]) == (1, "22,50 €", [])


def test_a_corrected_price_leaves_the_sale_in_its_year() -> None:
    number = _hoodie()
    server.update_data("hoodie", "verkauft", 20, TODAY)
    january = date(2027, 1, 4)
    assert server.update_data(str(number), "", 22, january)["ok"] is True
    assert server.tasks_data(TODAY)["einnahmen"] == "22 €"
    assert server.tasks_data(january)["verkauft"] == 0


def test_tasks_name_uploads_and_old_offers() -> None:
    _hoodie()
    server.add_data("Jeans", 18, "Levis", "32", "gut", "", TODAY)
    server.update_data("Jeans", "online", None, TODAY - timedelta(days=15))
    assert server.tasks_data(TODAY)["aufgaben"] == [
        "1 Artikel hochladen: Hoodie schwarz",
        "Preis senken: Jeans, jetzt 18 €",
    ]
    server.update_data("Jeans", "", 15, TODAY)  # gesenkt: die 14 Tage zählen neu
    assert len(server.tasks_data(TODAY)["aufgaben"]) == 1


def test_the_listing_invents_nothing() -> None:
    _hoodie()
    text = server.listing_data("1")["text"]
    assert "Titel: Nike Hoodie schwarz M" in text and "Zustand: Sehr gut" in text
    assert "[Hier ergänzen: Farbe, Maße, Mängel]" in text and "Nicht unter: 20 €" in text
    assert list(server._listings.iterdir())[0].name == "001-hoodie-schwarz.txt"  # pyright: ignore[reportPrivateUsage]


def test_nothing_is_guessed() -> None:
    _hoodie()
    server.add_data("Hoodie grau", 20, "Nike", "L", "gut", "", TODAY)
    assert server.update_data("hoodie", "verkauft", None, TODAY)["grund"] == "ambiguous"
    assert server.update_data("Mantel", "verkauft", None, TODAY)["grund"] == "not_found"
    assert server.add_data("X", 0, "", "", "", "", TODAY)["ok"] is False
    assert server.add_data("X", 5, "", "", "kaputt", "", TODAY)["ok"] is False
    assert server.update_data("1", "gelöscht", None, TODAY)["ok"] is False


def test_replies_are_only_templates() -> None:
    _hoodie()
    assert server.reply_data("1", "verfügbar")["antwort"].endswith("Der Preis ist 25 €.")
    assert "22,50 €" in server.reply_data("1", "preis")["antwort"]
    assert server.reply_data("1", "quatsch")["ok"] is False


def test_a_note_before_the_platform_reports_sales() -> None:
    assert "hinweis" not in server.tasks_data(TODAY)
    for _ in range(25):
        item = _hoodie()
        server.update_data(str(item), "verkauft", None, TODAY)
    assert "Finanzamt" in server.tasks_data(TODAY)["hinweis"]


def test_the_server_has_no_way_into_the_net() -> None:
    tree = ast.parse(Path(server.__file__).read_text(encoding="utf-8"))
    used = {
        name.split(".")[0]
        for node in ast.walk(tree)
        for name in (
            [a.name for a in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    assert used <= {"argparse", "re", "sqlite3", "datetime", "pathlib", "typing", "mcp"}


@pytest.mark.parametrize(
    ("said", "tool", "args"),
    [
        ("Was ist bei Vinted zu tun?", "vinted_aufgaben", {}),
        ("Hey Jarvis, zeig mir den Vinted Bestand", "vinted_list", {}),
        ("Der Hoodie ist auf Vinted verkauft für 22,50 Euro", "vinted_update",
         {"artikel": "Hoodie", "stand": "verkauft", "preis": 22.5}),
        ("Hoodie ist bei Vinted online", "vinted_update",
         {"artikel": "Hoodie", "stand": "online", "preis": None}),
        ("Vinted: Nike Hoodie, Größe M, wie neu, 25 Euro", "vinted_add",
         {"titel": "Nike Hoodie", "preis": 25.0, "groesse": "M", "zustand": "wie neu"}),
        ("Vinted: Jeans für 18 Euro", "vinted_add",
         {"titel": "Jeans", "preis": 18.0, "groesse": "", "zustand": ""}),
    ],
)  # fmt: skip
def test_vinted_sentences(said: str, tool: str, args: dict[str, object]) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.VINTED
    assert befehle.vinted_call(request) == (tool, args)


@pytest.mark.parametrize("said", ["Öffne Vinted", "Was ist Vinted?", "Ist Vinted kostenlos?"])
def test_other_vinted_questions_go_on_as_before(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl is not befehle.Befehl.VINTED


@pytest.mark.anyio
async def test_the_whole_way_with_the_real_server(tmp_path: Path) -> None:
    cfg = McpServerConfig(
        command=sys.executable,
        args=["-m", "mcp_servers.vinted", "--datei", str(tmp_path / "v.sqlite3")],
        tools={
            "vinted_add": RiskClass.WRITE_LOCAL,
            "vinted_update": RiskClass.WRITE_LOCAL,
            "vinted_list": RiskClass.READ,
            "vinted_aufgaben": RiskClass.READ,
        },
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"vinted": cfg})
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
    assert "25 €" in await say(service, "Vinted: Nike Hoodie, Größe M, wie neu, 25 Euro")
    assert await say(service, "Was ist bei Vinted zu tun?") == (
        "Bei Vinted steht an: 1 Artikel hochladen: Nike Hoodie."
    )
    meeting = await say(service, "Teammeeting")
    assert "Neon: Hier ist Neon. Offen habe ich: Vinted: 1 Artikel hochladen" in meeting
    await say(service, "Nike Hoodie ist auf Vinted verkauft für 20 Euro")
    assert await say(service, "Vinted Bestand") == "Der Bestand ist leer."


@pytest.mark.parametrize("price", [0.5, 1.4, 1.45, 2.35, 25])
def test_a_counter_offer_is_never_above_the_price(price: float) -> None:
    number = str(_hoodie(price))
    offer = re.search(r"Für (.+?) € gehört", server.reply_data(number, "preis")["antwort"])
    lowest = re.search(r"Nicht unter: (.+?) €", server.listing_data(number)["text"])
    assert offer is not None and lowest is not None
    for found in (offer, lowest):
        assert float(found[1].replace(",", ".")) <= price


def test_many_articles_show_the_newest_and_say_so() -> None:
    last = [_hoodie() for _ in range(server.MAX_LISTED + 2)][-1]
    listed = server.vinted_list()
    assert listed["anzahl"] == server.MAX_LISTED + 2 and listed["artikel"][-1]["id"] == last
    assert "neuesten" in listed["hinweis"]
