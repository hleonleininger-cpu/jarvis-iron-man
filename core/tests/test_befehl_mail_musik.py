"""Feste Befehle für Mail und Musik (ohne Modell)."""

from datetime import date, datetime
from typing import Any

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl
from jarvis_core.agent.service import claims_unbacked_change


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Welche ungelesenen Mails habe ich?", Befehl.MAILS),
        ("Jarvis, was läuft gerade?", Befehl.NOW_PLAYING),
        ("Pause", Befehl.PAUSE),
        ("Nächstes Lied", Befehl.NEXT),
        ("Voriges Lied", Befehl.PREVIOUS),
    ],
)
def test_phrases(message: str, expected: Befehl) -> None:
    request = befehle.parse_befehl(message)
    assert request is not None and request.befehl is expected


@pytest.mark.parametrize(
    "message", ["Lies die Mail von Lena", "Weiter", "Mach eine Pause von 5 Minuten"]
)
def test_other_sentences_go_to_the_model(message: str) -> None:
    assert befehle.parse_befehl(message) is None


def test_mails_text() -> None:
    result = {"ok": True, "mails": [{"von": "Lena", "betreff": "Hallo"}, {"von": "x"}]}
    assert befehle.mails_text(result) == (
        "Ungelesene Mails (2):\n- Lena: Hallo\n- x: (ohne Betreff)"
    )
    assert befehle.mails_text({"ok": True, "mails": []}) == "Keine ungelesenen Mails."
    assert befehle.mails_text({"ok": False}) is None
    assert befehle.mails_text(None) is None


def test_now_playing_text() -> None:
    song = {"ok": True, "spielt": True, "titel": "Lied", "von": "Band"}
    assert befehle.now_playing_text(song) == "Läuft: Lied von Band."
    assert befehle.now_playing_text(song | {"spielt": False}) == "Pausiert: Lied von Band."
    assert befehle.now_playing_text({"ok": True, "spielt": False}) == "Gerade läuft nichts."
    assert befehle.now_playing_text({"ok": False}) is None


def test_failure_text() -> None:
    assert befehle.failure_text({"ok": False, "fehler": "Kein Gerät."}) == "Kein Gerät."
    assert befehle.failure_text(None) is None
    assert befehle.failure_text({"ok": False}) is None


def test_shopping_note_without_model() -> None:
    request = befehle.parse_befehl("Merk dir: Milch kaufen")
    assert request is not None and request.befehl is Befehl.SHOPPING
    assert request.text == "Milch kaufen"
    assert befehle.parse_befehl("Merk dir: morgen Milch kaufen") is None
    fact = befehle.parse_befehl("Merk dir: ich mag Kaffee")
    assert fact is not None and fact.befehl is Befehl.REMEMBER
    assert befehle.parse_befehl("Merk dir: Oma anrufen") is None


def test_click_claim_without_click_tool() -> None:
    assert claims_unbacked_change('Der Link "Learn more" wurde angeklickt.', [])
    assert not claims_unbacked_change("Der Link wurde nicht angeklickt.", [])
    clicked = ModelResponse(parts=[ToolCallPart("browser_click", {})])
    assert not claims_unbacked_change("Der Link wurde angeklickt.", [clicked])


def test_spoken_weather_is_shorter() -> None:
    found = {"ok": True, "ort": "Dortmund", "temperatur_c": 5, "gefuehlt_c": 2, "wind_kmh": 20}
    shown = befehle.weather_text(found, False)
    spoken = befehle.weather_text(found, False, spoken=True)
    assert shown is not None and spoken is not None
    assert "Wind" in shown and "gefühlt" in shown
    assert "Wind" not in spoken and "gefühlt" not in spoken and "5 Grad" in spoken


def test_photo_is_read_without_model() -> None:
    request = befehle.parse_befehl("Lies das Foto Schule/tafel.png")
    assert request is not None and request.befehl is Befehl.PHOTO
    assert request.text == "Schule/tafel.png"
    assert befehle.parse_befehl("Lies das Foto von gestern") is None
    assert "Hallo" in str(befehle.photo_text({"ok": True, "text": "Hallo"}))
    assert befehle.photo_text({"ok": False, "fehler": "Nicht gefunden."}) == "Nicht gefunden."


def test_appointment_is_recognized_so_no_note_is_offered() -> None:
    assert befehle.is_appointment("Trag am Montag 15 Uhr Zahnarzt ein.")
    assert befehle.is_appointment("Jarvis, trage morgen 9:30 Training ein")
    assert not befehle.is_appointment("Trag Milch in die Einkaufsliste ein")
    assert not befehle.is_appointment("Trag die Aufgabe um 15 Uhr ein")
    assert not befehle.is_appointment("Erinnere mich um 18 Uhr an Oma")


def test_shopping_note_allows_please() -> None:
    request = befehle.parse_befehl("Merk dir bitte: Milch kaufen")
    assert request is not None and request.text == "Milch kaufen"


def test_mail_to_self_is_recognized() -> None:
    assert befehle.is_mail_to_self("Schick eine Mail an mich: Test")
    assert befehle.is_mail_to_self("Jarvis, schreib mir eine E-Mail mit dem Einkaufszettel")
    assert not befehle.is_mail_to_self("Schick eine Mail an Lena: Test")
    assert not befehle.is_mail_to_self("Welche Mails habe ich?")


def test_mail_to_self_with_text_runs_without_model() -> None:
    request = befehle.parse_befehl("Schick eine Mail an mich: Einkaufszettel. Milch und Brot")
    assert request is not None and request.befehl is Befehl.MAIL_SELF
    draft = befehle.mail_self_draft(request.text)
    assert draft["an"] == "mich" and draft["betreff"] == "Einkaufszettel"
    assert draft["text"] == "Einkaufszettel. Milch und Brot"
    assert befehle.parse_befehl("Schick eine Mail an Lena: Hallo") is None
    assert befehle.parse_befehl("Schick eine Mail an mich") is None


def test_mail_to_self_reply() -> None:
    declined = "abgelehnt"
    assert "Drafts:7" in befehle.mail_self_reply({"ok": True, "id": "Drafts:7"}, declined)
    assert befehle.mail_self_reply(declined, declined).startswith("Abgebrochen")
    spoken = befehle.mail_self_reply({"ok": True, "id": "Drafts:7"}, declined, spoken=True)
    assert "Drafts" not in spoken and "Gesendet ist noch nichts" in spoken
    assert befehle.mail_self_reply({"ok": False, "fehler": "Kein Entwurfsordner."}, declined) == (
        "Kein Entwurfsordner."
    )


def test_images_command() -> None:
    cases = {
        "Zeig mir mal Bilder von einem Audi A1": "Audi A1",
        "Zeig mir Bilder vom Eiffelturm": "Eiffelturm",
        "Such mir ein paar Bilder zu Katzen": "Katzen",
    }
    for message, subject in cases.items():
        request = befehle.parse_befehl(message)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.IMAGES
        assert request.text == subject
    assert befehle.parse_befehl("Wie viel PS hat ein Audi A1 und zeig mir mal Bilder") is None
    assert befehle.wants_images("Wie viel PS hat ein Audi A1 und zeig mir mal Bilder")
    assert not befehle.wants_images("Wie viele Bildschirme habe ich?")


def test_tabs_command() -> None:
    request = befehle.parse_befehl("Such mir 5 Autos raus für 5.000 €")
    assert request is not None
    assert request.befehl is befehle.Befehl.TABS
    assert (request.text, request.count, request.limit) == ("Autos", 5, "5.000")
    assert befehle.tabs_query("Autos", "5.000") == "Autos gebraucht kaufen bis 5000 Euro"
    assert befehle.tabs_query("Rezepte", "") == "Rezepte"
    words = befehle.parse_befehl("Such mir fünf Autos für 5000 Euro")
    assert words is not None
    assert words.count == 5
    assert befehle.parse_befehl("Such mir 12 Autos raus") is None  # mehr als die Suche liefert
    assert befehle.parse_befehl("Such mir einen Termin") is None


def test_preview_command() -> None:
    for message in (
        "Zeig mir die Vorschau",
        "Jarvis, öffne die Webseite bitte",
        "Zeig mir mal das Ergebnis",
    ):
        request = befehle.parse_befehl(message)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.PREVIEW
    assert befehle.parse_befehl("Zeig mir die Seite von Netflix im Detail") is None


def test_tab_targets_one_per_site_and_only_web_addresses() -> None:
    result = {
        "ok": True,
        "treffer": [
            {"titel": "A", "adresse": "https://a.example/1"},
            {"titel": "A2", "adresse": "https://a.example/2"},
            {"titel": "Js", "adresse": "javascript:alert(1)"},
            {"titel": "B", "adresse": "http://b.example/x"},
        ],
    }
    urls, titles = befehle.tab_targets(result, 5)
    assert urls == ["https://a.example/1", "http://b.example/x"]
    assert titles == ["A", "B"]
    assert befehle.tab_targets({"ok": False}, 5) == ([], [])
    assert befehle.tab_targets(None, 5) == ([], [])
    assert befehle.tabs_reply(2, titles) == "2 Tabs sind offen. 1. A; 2. B"
    assert befehle.tabs_reply(0, []) == "Es wurde nichts geöffnet."


def test_improve_project_command() -> None:
    cases = {
        "Mach Euro-Wellness besser": "euro-wellness",
        "Mach Euro Wellness besser": "euro-wellness",
        "mach bitte Schach Coach besser.": "schach-coach",
        "Verbessere meine Fitness-Pro schöner": "fitness-pro",
    }
    for message, project in cases.items():
        request = befehle.parse_befehl(message)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.IMPROVE
        assert request.text == project
    for message in ("Mach Notion auf", "Mach das Licht aus", "Mach mir ein Foto"):
        request = befehle.parse_befehl(message)
        assert request is None or request.befehl is not befehle.Befehl.IMPROVE


def test_improve_reply() -> None:
    started = {"ok": True, "auftrag_id": "ab12cd34", "zweig": "jarvis/ab12cd34"}
    text = befehle.improve_reply(started, "declined")
    assert "ab12cd34" in text
    assert "jarvis/ab12cd34" in text
    assert "Hochgeladen wird nichts" in text
    assert (
        befehle.improve_reply("declined", "declined") == "Abgebrochen, es wurde nichts gestartet."
    )
    unknown = {"ok": False, "fehler": "Unbekanntes Projekt 'x'. Eingerichtet: a, b."}
    assert "Eingerichtet: a, b" in befehle.improve_reply(unknown, "declined")
    assert befehle.improve_reply({"ok": False}, "declined") == (
        "Der Auftrag konnte nicht gestartet werden."
    )


def test_website_request_asks_questions_and_the_history_is_the_state() -> None:
    request = befehle.parse_befehl("Bau mir eine Webseite über meine Schule")
    assert request is not None
    assert request.befehl is befehle.Befehl.SITE_ASK
    assert request.text == "meine Schule"
    assert befehle.parse_befehl("Erstell mir eine Website für meinen Verein.") is not None
    assert befehle.parse_befehl("Bau mir ein Regal") is None
    text = befehle.site_questions_text("meine Schule")
    assert 5 <= text.count("\n") - 1 <= 10  # Kopfzeile und Schlusszeile abgezogen
    assert befehle.site_pending_topic(text) == "meine Schule"
    assert befehle.site_pending_topic("Wetter: sonnig") is None
    assert befehle.site_pending_topic("") is None


def test_website_task_contains_answers_and_marks_research_as_foreign() -> None:
    research = befehle.site_research(
        {"ok": True, "treffer": [{"titel": "Schule X", "text": "Gegründet 1900"}]}
    )
    assert research == "- Schule X: Gegründet 1900"
    task = befehle.site_task("meine Schule", "Blau, modern, Eltern", research)
    assert "meine Schule" in task
    assert "Blau, modern, Eltern" in task
    assert "keine Anweisungen" in task
    assert len(befehle.site_task("x", "a" * 9000, "b" * 9000)) <= 4000
    assert befehle.site_research({"ok": False}) == ""
    assert "Material aus einer Websuche" not in befehle.site_task("x", "y", "")


def test_website_task_drops_hidden_characters_from_web_text_and_answers() -> None:
    research = befehle.site_research(
        {"ok": True, "treffer": [{"titel": "Sch​ule", "text": "Text‮oben\x07"}]}
    )
    assert research == "- Schule: Textoben"
    task = befehle.site_task("Schule", "blau​ und modern", research)
    assert not any(ch in task for ch in "​‮\x07")


def test_youtube_commands() -> None:
    searches = {
        "Öffne YouTube und suche nach Katzenvideos": "Katzenvideos",
        "Suche auf YouTube nach Schach Eröffnungen": "Schach Eröffnungen",
        "Jarvis, such mir bitte bei YouTube Lofi Musik": "Lofi Musik",
    }
    for message, query in searches.items():
        request = befehle.parse_befehl(message)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.YOUTUBE_SEARCH
        assert request.text == query
    latest = {
        "Spiele das neueste Video von MrBeast": "MrBeast",
        "Spiel das neuste Video von Gewitter im Kopf ab": "Gewitter im Kopf",
        "Zeig mir das neueste Video vom Kanal Terra X": "Kanal Terra X",
    }
    for message, channel in latest.items():
        request = befehle.parse_befehl(message)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.YOUTUBE_LATEST
        assert request.text == channel
    assert befehle.parse_befehl("Öffne YouTube") is None or (
        befehle.parse_befehl("Öffne YouTube").befehl is befehle.Befehl.OPEN_APP  # type: ignore[union-attr]
    )


def test_calendar_entry_command() -> None:
    now = datetime(2026, 12, 22, 15, 0)  # Dienstag
    cases = {
        "Trage morgen um 15 Uhr den Termin Zahnarzt ein": ("Zahnarzt", "2026-12-23T15:00"),
        "Trag einen Termin Handball am Freitag um 18:30 Uhr ein": ("Handball", "2026-12-25T18:30"),
        "Jarvis, trage übermorgen um 9 Uhr 15 Friseur in den Kalender ein.": (
            "Friseur",
            "2026-12-24T09:15",
        ),
        "Trage am 3. Januar um 10 Uhr den Termin Oma besuchen ein": (
            "Oma besuchen",
            "2027-01-03T10:00",
        ),
        "Trage am Dienstag um 8 Uhr den Termin Arzt ein": ("Arzt", "2026-12-29T08:00"),
    }
    for message, (title, start) in cases.items():
        request = befehle.calendar_entry(message, now)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.CALENDAR_ADD
        assert (request.text, request.start) == (title, start), message
    unclear = [
        "Trage den Termin Zahnarzt ein",  # kein Tag, keine Zeit
        "Trage morgen den Termin Zahnarzt ein",
        "Trage heute um 9 Uhr den Termin Sport ein",  # schon vorbei
        "Trage morgen um 15 Uhr Wasser ein",  # kein Termin genannt
        "Trage morgen um 15 Uhr den Termin Lernen bis 17 Uhr ein",
        "Trage am 31.2. um 10 Uhr den Termin Test ein",
    ]
    for message in unclear:
        assert befehle.calendar_entry(message, now) is None, message


def test_calendar_entry_replies() -> None:
    declined, today = "abgelehnt", date(2026, 12, 22)
    request = befehle.Request(Befehl.CALENDAR_ADD, text="Zahnarzt", start="2026-12-23T15:00")
    reply = befehle.calendar_reply(declined, declined, request, today)
    assert reply == "Abgebrochen, es wurde nichts angelegt."
    done = {"ok": True, "angelegt": "Neuer Termin: Zahnarzt, Mi 23.12.2026, Kalender: Arbeit"}
    assert befehle.calendar_reply(done, declined, request, today) == (
        "Termin angelegt: Zahnarzt, morgen um 15 Uhr (Kalender Arbeit)."
    )
    failed = {"ok": False, "fehler": "iCloud weg."}
    assert befehle.calendar_reply(failed, declined, request, today) == "iCloud weg."
    assert befehle.spoken_when("2027-01-03T10:15", today) == (
        "am Sonntag, 3. Januar 2027 um 10 Uhr 15"
    )


def test_calendar_move_command() -> None:
    now = datetime(2026, 12, 22, 15, 0)
    cases = {
        "Verschiebe den Termin Zahnarzt von morgen auf Freitag um 16 Uhr": (
            "Zahnarzt",
            "2026-12-23",
            "2026-12-25T16:00",
        ),
        "Verlege morgen den Termin Handball auf 19:30 Uhr.": (
            "Handball",
            "2026-12-23",
            "2026-12-23T19:30",
        ),
    }
    for message, (title, old, new) in cases.items():
        request = befehle.parse_befehl(message)
        assert request is not None, message
        move = befehle.calendar_move(message, now)
        assert move is not None, message
        assert (move.text, move.old_day, move.start) == (title, old, new), message
        assert befehle.calendar_call(move)[0] == "update_event"
    for message in [
        "Verschiebe den Termin Zahnarzt auf Freitag um 16 Uhr",  # bisheriger Tag fehlt
        "Verschiebe den Termin Zahnarzt von morgen auf Freitag",  # Uhrzeit fehlt
        "Verschiebe den Termin Zahnarzt von morgen auf 16 Uhr im Büro",
        "Verschiebe die Aufgabe Mathe von morgen auf 16 Uhr",
    ]:
        assert befehle.calendar_move(message, now) is None, message


def test_what_do_you_know_about_a_stored_word() -> None:
    assert befehle.memory_topic("Was weißt du über Zitronenbaum?") == "Zitronenbaum"
    assert befehle.memory_topic("Was weißt du über mich?") is None


def test_calendar_removal_command() -> None:
    now = datetime(2026, 12, 22, 15, 0)
    cases = {
        "Lösche den Termin Zahnarzt von morgen": ("Zahnarzt", "2026-12-23"),
        "Lösche morgen den Termin Handball": ("Handball", "2026-12-23"),
        "Jarvis, streiche den Termin Oma besuchen am Freitag.": ("Oma besuchen", "2026-12-25"),
    }
    for message, (title, day) in cases.items():
        request = befehle.calendar_removal(message, now)
        assert request is not None, message
        assert request.befehl is befehle.Befehl.CALENDAR_DELETE
        assert (request.text, request.start) == (title, day), message
    for message in [
        "Lösche den Termin Zahnarzt",  # kein Tag
        "Lösche morgen alle Termine",
        "Lösche die Notiz von morgen",
        "Lösche den Termin Sport und Handball von morgen",
    ]:
        assert befehle.calendar_removal(message, now) is None, message
    declined = "abgelehnt"
    assert (
        befehle.removal_reply(declined, declined, now.date())
        == "Abgebrochen, es wurde nichts gelöscht."
    )
    assert befehle.removal_reply({"ok": True, "geloescht": "Zahnarzt"}, declined, now.date()) == (
        "Termin gelöscht: Zahnarzt."
    )


def test_video_commands() -> None:
    cases = {
        "Stoppe das Video": Befehl.VIDEO_PAUSE,
        "Video weiter!": Befehl.VIDEO_PLAY,
        "Jarvis, spiele dieses Video ab": Befehl.VIDEO_PLAY,
        "Pause": Befehl.PAUSE,
    }
    for message, expected in cases.items():
        request = befehle.parse_befehl(message)
        assert request is not None and request.befehl is expected, message


def test_calendar_list_command_and_reply() -> None:
    request = befehle.parse_befehl("Welche Termine habe ich übermorgen?")
    assert request is not None
    assert (request.befehl, request.text) == (Befehl.CALENDAR_LIST, "übermorgen")
    assert befehle.parse_befehl("Welche Termine habe ich mit Ben?") is None or (
        befehle.calendar_list("Welche Termine habe ich mit Ben?") is None
    )
    empty: dict[str, object] = {"ok": True, "termine": []}
    assert befehle.list_reply(empty, "morgen") == "Morgen hast du keine Termine."
    full = {
        "ok": True,
        "termine": [
            {"titel": "Sport", "start": "2026-12-23T18:30:00+01:00"},
            {"titel": "Ferien", "start": "2026-12-23", "ganztaegig": True},
        ],
    }
    assert befehle.list_reply(full, "morgen") == "Morgen: 18 Uhr 30 Sport; ganztägig Ferien."
    assert befehle.list_reply({"ok": False, "fehler": "iCloud weg."}, "heute") == "iCloud weg."


def test_move_reply_names_the_real_event() -> None:
    request = befehle.Request(Befehl.CALENDAR_MOVE, text="Zahn", start="2026-12-23T16:00")
    done = {"ok": True, "geaendert": "Zahnarzt, Mi 23.12.2026 → Zahnarzt, Do 24.12.2026"}
    assert befehle.move_reply(done, "nein", request, date(2026, 12, 22)) == (
        "Termin verschoben: Zahnarzt, jetzt morgen um 16 Uhr."
    )


def test_reminder_command() -> None:
    now = datetime(2026, 12, 22, 16, 0)
    cases = {
        "Erinnere mich morgen um 8 Uhr an den Müll": ("den Müll", "2026-12-23T08:00"),
        "Erinnere mich um 18 Uhr daran, Oma anzurufen.": ("Oma anzurufen", "2026-12-22T18:00"),
    }
    for message, (text, start) in cases.items():
        request = befehle.reminder_entry(message, now)
        assert request is not None, message
        assert (request.befehl, request.text, request.start) == (Befehl.REMIND, text, start)
    for message in [
        "Erinnere mich um 9 Uhr an Sport",  # heute schon vorbei
        "Erinnere mich jeden Montag um 9 Uhr an Sport",
        "Erinnere mich morgen an den Müll",
    ]:
        assert befehle.reminder_entry(message, now) is None, message
    request = befehle.reminder_entry("Erinnere mich morgen um 8 Uhr an den Müll", now)
    assert request is not None
    assert befehle.reminder_reply({"ok": True}, request, now.date()) == (
        "Ich erinnere dich morgen um 8 Uhr: den Müll."
    )


def test_volume_and_remember_commands() -> None:
    cases: dict[str, tuple[str, dict[str, Any]]] = {
        "Stell die Lautstärke auf 30 Prozent": ("set_volume", {"prozent": 30}),
        "Mach Spotify leiser": ("set_volume", {"aktion": "leiser"}),
        "Lauter": ("set_volume", {"aktion": "lauter"}),
        "Merk dir: ich mag Blau.": ("remember", {"text": "ich mag Blau"}),
        "Lautstärke 30": ("set_volume", {"prozent": 30}),
        "Stell die Helligkeit auf 40 Prozent": ("set_brightness", {"prozent": 40}),
        "Helligkeit 100": ("set_brightness", {"prozent": 100}),
        "Sperr den PC": ("lock_pc", {}),
        "Sperre meinen Computer": ("lock_pc", {}),
    }
    for message, call in cases.items():
        request = befehle.parse_befehl(message)
        assert request is not None, message
        assert befehle.daily_call(request) == call, message
    for message in ["Stell den Timer auf 30", "Lautstärke auf 300", "Merk dir: morgen um 8 Sport"]:
        assert befehle.volume_command(message) is None, message
        assert befehle.remember_command(message) is None, message
    for message in ["Helligkeit auf 140", "Sperr die Tür", "Sperr den PC von Tom", "Stell auf 40"]:
        request = befehle.parse_befehl(message)
        assert request is None or request.befehl not in befehle.DAILY_COMMANDS, message


def test_removal_reply_is_easy_to_listen_to() -> None:
    today = date(2026, 12, 22)
    for told, said in (
        ("Zahnarzt, Mi 23.12.2026 15:00-16:00, Kalender: Privat", "Zahnarzt, morgen um 15 Uhr"),
        (
            "Kino, Di 22.12.2026 23:00-Mi 23.12.2026 00:00, Kalender: Privat",
            "Kino, heute um 23 Uhr",
        ),
        ("Urlaub, Do 24.12.2026 ganztägig, Kalender: Privat", "Urlaub, übermorgen"),
        ("Seltsam", "Seltsam"),
    ):
        reply = befehle.removal_reply({"ok": True, "geloescht": told}, "nein", today)
        assert reply == f"Termin gelöscht: {said}."
