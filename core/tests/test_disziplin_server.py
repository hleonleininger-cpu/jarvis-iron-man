"""Disziplin-Server (M6.12): nur lesend, Fehler ohne Geheimnisse."""

import io
import json
import urllib.error

import pytest

from mcp_servers.disziplin import server


def _access(monkeypatch: pytest.MonkeyPatch, url: str = "https://x.supabase.co/f") -> None:
    monkeypatch.setattr(server, "load_access", lambda: (url, "geheim"))


def test_returns_data_with_source(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    seen: list[tuple[str, str]] = []

    def fetch(url: str, secret: str) -> bytes:
        seen.append((url, secret))
        return json.dumps({"heute": "2026-12-09", "serie": {"punkte": 3}}).encode()

    result = server.today_data(fetch)
    assert result["ok"] is True and result["quelle"].startswith("Disziplin-App")
    assert result["serie"] == {"punkte": 3} and seen == [("https://x.supabase.co/f", "geheim")]


def test_missing_setup_and_bad_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "load_access", lambda: None)
    assert server.today_data()["grund"] == "not_configured"
    _access(monkeypatch, "http://x")
    assert server.today_data()["grund"] == "invalid_input"


def test_errors_never_contain_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)

    def forbidden(url: str, secret: str) -> bytes:
        raise urllib.error.HTTPError(url, 403, "no", {}, None)  # type: ignore[arg-type]

    def down(url: str, secret: str) -> bytes:
        raise OSError("geheim")

    denied = server.today_data(forbidden)
    assert denied["grund"] == "forbidden" and "geheim" not in json.dumps(denied)
    unreachable = server.today_data(down)
    assert unreachable["grund"] == "unreachable" and "geheim" not in json.dumps(unreachable)


def test_homework_and_water_validate_and_post(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    sent: list[tuple[str, str, dict[str, object]]] = []

    def send(url: str, secret: str, body: dict[str, object]) -> bytes:
        sent.append((url, secret, body))
        return b'{"ok": true, "id": "a1"}'

    assert server.homework_data("", "x", "", 30, send)["ok"] is False
    assert server.homework_data("Mathe", "x", "morgen", 30, send)["ok"] is False
    assert server.homework_data("Mathe", "x", "", 1, send)["ok"] is False
    assert server.water_data(0, send)["ok"] is False and sent == []
    assert server.homework_data("Mathe", "Blatt 3", "2026-12-15", 45, send)["ok"] is True
    assert server.water_data(500, send)["ok"] is True
    assert sent[0][0].endswith("/jarvis-schreiben") and sent[0][1] == "geheim"
    assert sent[0][2]["aktion"] == "hausaufgabe" and sent[1][2] == {"aktion": "wasser", "ml": 500}


def test_previews_write_nothing_and_rejections_are_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert "Hausaufgabe" in server.preview_homework_data("Mathe", "Blatt", "", 30)["vorschau"]
    assert server.preview_homework_data("Mathe", " ", "", 30)["ok"] is False
    assert "500 ml" in server.preview_water_data(500)["vorschau"]
    assert server.preview_water_data(5000)["ok"] is False
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    refused = server.water_data(500, lambda url, secret, body: b'{"error": "x"}')
    assert refused["grund"] == "rejected"
    _access(monkeypatch, "https://x.supabase.co/andere")
    assert server.water_data(500)["grund"] == "invalid_input"


def test_homework_done_and_delete_validate_and_post(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    sent: list[dict[str, object]] = []

    def unreadable(fetch: server.Fetch = server.http_fetch) -> dict[str, object]:
        return {"ok": False}

    monkeypatch.setattr(server, "today_data", unreadable)

    def send(url: str, secret: str, body: dict[str, object]) -> bytes:
        sent.append(body)
        return b'{"ok": true, "id": "a1"}'

    assert server.homework_state_data("", "erledigt", send)["grund"] == "invalid_input"
    assert server.homework_state_data("a b;", "loeschen", send)["grund"] == "invalid_input"
    assert server.homework_state_data("a1", "umbenennen", send)["grund"] == "invalid_input"
    assert sent == []
    assert server.homework_state_data("a1", "erledigt", send)["ok"] is True
    assert server.homework_state_data(" a1 ", "loeschen", send)["ok"] is True
    assert sent == [
        {"aktion": "hausaufgabe_erledigt", "id": "a1"},
        {"aktion": "hausaufgabe_loeschen", "id": "a1"},
    ]
    assert "erledigt" in server.preview_homework_state_data("a1", "erledigt")["vorschau"]
    assert "löschen" in server.preview_homework_state_data("a1", "loeschen")["vorschau"]
    assert server.preview_homework_state_data("", "erledigt")["ok"] is False
    refused = server.homework_state_data("a1", "erledigt", lambda u, s, b: b'{"error": "x"}')
    assert refused["grund"] == "rejected"


def test_deleted_homework_is_not_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    body = {"hausaufgaben": [{"id": "a", "v": None}, {"id": "b", "v": {"title": "x"}}]}
    result = server.today_data(lambda url, secret: json.dumps(body).encode())
    assert [e["id"] for e in result["hausaufgaben"]] == ["b"]


def test_homework_is_found_by_title(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    listed = {
        "hausaufgaben": [
            {"id": "a1", "v": {"subject": "Mathe", "title": "Blatt 3"}},
            {"id": "b2", "v": {"subject": "Bio", "title": "Blatt 4"}},
        ]
    }
    sent: list[dict[str, object]] = []

    def fetch(url: str, secret: str) -> bytes:
        return json.dumps(listed).encode()

    def send(url: str, secret: str, body: dict[str, object]) -> bytes:
        sent.append(body)
        return b'{"ok": true}'

    assert server.homework_state_data("blatt 3", "loeschen", send, fetch)["ok"] is True
    assert server.homework_state_data("b2", "erledigt", send, fetch)["ok"] is True
    assert [b["id"] for b in sent] == ["a1", "b2"]
    preview = server.preview_homework_state_data("Blatt 4", "loeschen", fetch)
    assert "Bio: Blatt 4" in preview["vorschau"]
    assert "Mehrere" in server.homework_state_data("Blatt", "loeschen", send, fetch)["fehler"]
    assert server.homework_state_data("Vokabeln", "loeschen", send, fetch)["ok"] is False
    assert len(sent) == 2


def test_view_reads_jarvis_api(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    seen: list[str] = []

    def fetch(url: str, secret: str) -> bytes:
        seen.append(url)
        return json.dumps({"ok": True, "v": 1, "daten": {"anzahl": 0}}).encode()

    result = server.view_data("Klausuren", fetch)
    assert result["ok"] is True and result["daten"] == {"anzahl": 0}
    assert seen == ["https://x.supabase.co/functions/v1/jarvis-api?aktion=klausuren"]


def test_view_rejects_unknown_area_and_bad_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")

    def broken(url: str, secret: str) -> bytes:
        return b'{"ok": false}'

    assert server.view_data("passwort", broken)["grund"] == "invalid_input"
    assert server.view_data("woche", broken)["grund"] == "bad_response"


ENTRIES = [
    ({"aktion": "schritte", "wert": 8000}, {"schritte": 8000}),
    ({"aktion": "schlaf", "wert": 450}, {"minuten": 450}),
    ({"aktion": "abhaken", "text": "Kreatin"}, {"was": "Kreatin"}),
    (
        {"aktion": "essen", "mahlzeit": "mittag", "text": "Nudeln"},
        {"mahlzeit": "mittag", "text": "Nudeln"},
    ),
    ({"aktion": "gewohnheit", "text": "Lesen", "wert": 20}, {"name": "Lesen", "minuten": 20}),
]


@pytest.mark.parametrize(("args", "fields"), ENTRIES)
def test_app_entries_preview_dry_and_write(
    monkeypatch: pytest.MonkeyPatch, args: dict[str, object], fields: dict[str, object]
) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    sent: list[tuple[str, dict[str, object]]] = []

    def send(url: str, secret: str, body: dict[str, object]) -> bytes:
        sent.append((url, body))
        daten: dict[str, object] = {"wirkung": "Wird eingetragen."}
        return json.dumps({"ok": True, "v": 1, "daten": daten}).encode()

    preview = server.preview_entry_data(send=send, **args)  # type: ignore[arg-type]
    assert preview["vorschau"] == "Disziplin-App: Wird eingetragen."
    done = server.entry_data(send=send, **args)  # type: ignore[arg-type]
    assert done["ok"] is True and done["wirkung"] == "Wird eingetragen."

    api = "https://x.supabase.co/functions/v1/jarvis-api"
    aktion = "schlaf_dauer" if args["aktion"] == "schlaf" else args["aktion"]
    assert sent == [
        (api, {"v": 1, "aktion": aktion, **fields, "trocken": True}),
        (api, {"v": 1, "aktion": aktion, **fields}),
    ]


@pytest.mark.parametrize(
    "args",
    [
        {"aktion": "schritte", "wert": 100_001},
        {"aktion": "schlaf", "wert": 100},
        {"aktion": "abhaken"},
        {"aktion": "essen", "mahlzeit": "brunch", "text": "Ei"},
        {"aktion": "gewohnheit", "text": "Lesen", "wert": 0},
        {"aktion": "tagebuch", "text": "geheim"},
    ],
)
def test_app_entries_reject_bad_input(
    monkeypatch: pytest.MonkeyPatch, args: dict[str, object]
) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")

    def send(url: str, secret: str, body: dict[str, object]) -> bytes:
        raise AssertionError("nichts senden")

    assert server.preview_entry_data(send=send, **args)["ok"] is False  # type: ignore[arg-type]
    assert server.entry_data(send=send, **args)["ok"] is False  # type: ignore[arg-type]


def test_app_entry_passes_the_apps_reason_on(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch, "https://x.supabase.co/functions/v1/jarvis-heute")
    answer = {"ok": False, "fehler": {"code": "konflikt", "hinweis": "Mehrere Punkte passen."}}

    def send(url: str, secret: str, body: dict[str, object]) -> bytes:
        raise urllib.error.HTTPError(url, 409, "x", {}, io.BytesIO(json.dumps(answer).encode()))  # type: ignore[arg-type]

    result = server.preview_entry_data("abhaken", text="Mag", send=send)
    assert result["ok"] is False and "Mehrere Punkte passen." in result["fehler"]
    assert "geheim" not in json.dumps(result)


def test_a_day_that_does_not_exist_is_refused() -> None:
    assert server.preview_homework_data("Mathe", "S. 12", "2026-02-31", 30)["ok"] is False
    assert server.preview_homework_data("Mathe", "S. 12", "2026-02-28", 30)["ok"] is True
