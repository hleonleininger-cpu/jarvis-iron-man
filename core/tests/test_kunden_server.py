"""Kunden-Pipeline (M10.5): Betriebe merken, Stand führen, Bau-Auftrag erzeugen."""

from pathlib import Path

import pytest

from mcp_servers.kunden import server


@pytest.fixture(autouse=True)
def _file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_file", tmp_path / "kunden.sqlite3")


def test_lead_roundtrip_and_state() -> None:
    added = server.add_prospect("Trattoria Roma", "Dortmund", "Restaurant", "keine Seite")
    assert added["ok"] is True
    lead_id = added["id"]
    assert server.update_prospect(lead_id, stand="geprueft", notiz="Telefon im Impressum")["ok"]
    listed = server.list_prospects("geprueft")
    assert listed["anzahl"] == 1
    assert listed["betriebe"][0]["notiz"] == "Telefon im Impressum"
    assert server.list_prospects("kunde")["anzahl"] == 0


def test_a_new_note_keeps_the_old_one() -> None:
    lead_id = server.add_prospect("Trattoria Roma", "Dortmund", "Restaurant", "keine Seite")["id"]
    server.update_prospect(lead_id, notiz="Telefon im Impressum")
    server.update_prospect(lead_id, notiz="will im Januar telefonieren")
    note = server.list_prospects()["betriebe"][0]["notiz"]
    assert note == "Telefon im Impressum\nwill im Januar telefonieren"


def test_invalid_input_is_refused() -> None:
    assert server.add_prospect("", "Dortmund", "Restaurant", "keine Seite")["ok"] is False
    assert server.add_prospect("A" * 400, "x", "y", "z")["ok"] is False
    assert server.list_prospects("quatsch")["ok"] is False
    assert server.update_prospect(99, stand="kunde")["ok"] is False


def test_auftrag_has_brief_and_manual_sending() -> None:
    lead_id = server.add_prospect("Café Eck", "Bochum", "Café", "Stand 2012")["id"]
    result = server.prospect_auftrag(lead_id)
    assert "Café Eck" in result["auftrag"]
    assert any("Nur Master schickt" in step for step in result["versand_schritte"])
    assert server.prospect_auftrag(99)["ok"] is False


def test_the_newest_are_shown_when_there_are_many() -> None:
    for number in range(server.MAX_LISTED + 3):
        server.add_prospect(f"Betrieb {number}", "Dortmund", "Friseur", "keine Seite")
    listed = server.list_prospects()
    names = [entry["name"] for entry in listed["betriebe"]]
    assert listed["anzahl"] == server.MAX_LISTED + 3 and len(names) == server.MAX_LISTED
    assert names[-1] == f"Betrieb {server.MAX_LISTED + 2}" and "neuesten" in listed["hinweis"]
    assert "hinweis" not in server.list_prospects("kunde")


def test_the_same_business_is_not_added_twice() -> None:
    first = server.add_prospect("Café Eck", "Bochum", "Café", "keine Seite")["id"]
    again = server.add_prospect("CAFÉ ECK ", "bochum", "Bäckerei", "Stand 2012")
    assert again["ok"] is False and str(first) in again["fehler"]
    assert server.list_prospects()["anzahl"] == 1
    assert server.add_prospect("Café Eck", "Essen", "Café", "keine Seite")["ok"] is True
