"""Übliche Sprechweisen gehen ohne Modell, unklare Sätze weiterhin nicht."""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent import befehle, modi
from jarvis_core.agent.befehle import Befehl, heard_as_said, parse_befehl

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=ZoneInfo("Europe/Berlin"))  # Montag


# ------------------------------------------------------------------- Mac oder PC
@pytest.mark.parametrize("said", ["Sperr den Mac", "Sperre mein MacBook", "Mac sperren"])
def test_locking_the_mac_never_goes_to_the_pc(said: str) -> None:
    found = parse_befehl(said)
    assert found is not None and (found.befehl, found.text) == (Befehl.LOCK, "mac")
    assert befehle.pc_default(said) is None and befehle.pc_order(said) is None


def test_locking_the_pc_still_goes_to_the_pc() -> None:
    found = parse_befehl("Sperr den PC")
    assert found is not None and (found.befehl, found.text) == (Befehl.LOCK, "pc")
    assert befehle.pc_default("Sperr den PC") == "Sperr den PC"
    assert befehle.pc_default("Sperr den Bildschirm") == "Sperr den Bildschirm"


@pytest.mark.parametrize(
    ("asked", "on_mac", "allowed"),
    [("mac", True, True), ("mac", False, False), ("pc", True, False), ("pc", False, True),
     ("", True, True), ("", False, True)],
)  # fmt: skip
def test_only_the_named_device_is_locked(asked: str, on_mac: bool, allowed: bool) -> None:
    refusal = befehle.lock_refusal(asked, on_mac)
    assert (refusal is None) is allowed


@pytest.mark.parametrize("said", ["Beende Chrome am PC", "Mach Chrome auf dem PC zu"])
def test_at_the_pc_the_place_is_no_part_of_the_name(said: str) -> None:
    found = parse_befehl(said)
    assert found is not None and (found.befehl, found.text) == (Befehl.CLOSE_APP, "Chrome")


# ------------------------------------------------------------------- Timer und Wecker
@pytest.mark.parametrize(
    ("said", "seconds"),
    [
        ("Stell mir einen Timer für eine halbe Stunde", 1800),
        ("Timer auf eine Viertelstunde", 900),
        ("Timer für eine Dreiviertelstunde", 2700),
        ("Timer für anderthalb Stunden", 5400),
        ("Timer eineinhalb Stunden", 5400),
        ("Timer für zweieinhalb Stunden", 9000),
        ("Timer auf eine Stunde und 20 Minuten", 4800),
        ("Timer 1 Stunde 5 Minuten", 3900),
        ("Timer 2 Minuten und 30 Sekunden", 150),
        ("Stell einen 10 Minuten Timer", 600),
        ("Stell einen Timer von zehn Minuten", 600),
    ],
)
def test_spoken_lengths(said: str, seconds: int) -> None:
    found = parse_befehl(said)
    assert found is not None and (found.befehl, found.seconds) == (Befehl.TIMER, seconds)


def test_a_timer_can_have_a_name() -> None:
    found = parse_befehl("Stell einen Timer für die Pizza auf 12 Minuten")
    assert found is not None and (found.seconds, found.text) == (720, "Pizza")


@pytest.mark.parametrize("said", ["Timer", "Timer für die Pizza", "Wie stelle ich einen Timer?"])
def test_no_length_no_timer(said: str) -> None:
    found = parse_befehl(said)
    assert found is None or found.befehl is not Befehl.TIMER


def test_deleting_the_timer_has_more_words() -> None:
    for said in ("Timer löschen", "Mach den Timer aus", "Beende den Timer", "Timer stopp"):
        found = parse_befehl(said)
        assert found is not None and found.befehl is Befehl.TIMER_STOP, said


@pytest.mark.parametrize(
    ("said", "start"),
    [
        ("Weck mich morgen um 6:30", "2026-12-22T06:30"),
        ("Weck mich um 7", "2026-12-22T07:00"),
        ("Stell den Wecker auf 7 Uhr", "2026-12-22T07:00"),
        ("Stell mir einen Wecker für morgen um halb sieben", "2026-12-22T06:30"),
        ("Weck mich am Freitag um 8 Uhr 15", "2026-12-25T08:15"),
        ("Weck mich um 11", "2026-12-21T11:00"),
        ("Weck mich morgen früh um 7", "2026-12-22T07:00"),
    ],
)
def test_an_alarm_is_set_without_the_model(said: str, start: str) -> None:
    found = befehle.alarm_entry(heard_as_said(said), NOW)
    assert found is not None and (found.befehl, found.start) == (Befehl.ALARM, start)
    tool, args = befehle.daily_call(found)
    assert (tool, args) == ("set_alarm", {"uhrzeit": start[11:], "datum": start[:10]})


@pytest.mark.parametrize(
    "said",
    ["Weck mich", "Weck mich jeden Tag um 7", "Weck mich um 25 Uhr", "Weck mich heute um 7",
     "Weck mich um 7 und um 8", "Weck mich nicht um 7"],
)  # fmt: skip
def test_an_unclear_alarm_is_left_to_the_model(said: str) -> None:
    assert befehle.alarm_entry(heard_as_said(said), NOW) is None


def test_the_alarm_only_says_what_the_tool_confirms() -> None:
    found = befehle.alarm_entry("Weck mich morgen um 6:30", NOW)
    assert found is not None
    day = date(2026, 12, 21)
    assert befehle.daily_reply(found, {"ok": True}, day) == (
        "Wecker gestellt: morgen um 6 Uhr 30. Er klingelt nur, solange ich laufe."
    )
    assert befehle.daily_reply(found, {"ok": False, "fehler": "Zu weit."}, day) == "Zu weit."


# ------------------------------------------------------------------- Erinnerungen
@pytest.mark.parametrize(
    ("said", "text", "start"),
    [
        ("Erinnere mich um halb zwölf ans Essen", "Essen", "2026-12-21T11:30"),
        ("Erinner mich um viertel nach elf an die Wäsche", "die Wäsche", "2026-12-21T11:15"),
        ("Erinner mich um viertel vor zwölf an Mama", "Mama", "2026-12-21T11:45"),
        ("Erinnere mich heute Abend um 8 ans Training", "Training", "2026-12-21T20:00"),
        ("Erinnere mich morgen Nachmittag um 3 an Mathe", "Mathe", "2026-12-22T15:00"),
        ("Erinnere mich morgen früh um 7 an die Tasche", "die Tasche", "2026-12-22T07:00"),
        ("Erinnere mich in einer halben Stunde an die Pizza", "die Pizza", "2026-12-21T10:30"),
        ("Erinnere mich in einer Stunde an die Pizza", "die Pizza", "2026-12-21T11:00"),
        ("Erinnere mich an die Wäsche in 20 Minuten", "die Wäsche", "2026-12-21T10:20"),
        ("Erinnere mich an den Müll morgen um 8 Uhr", "den Müll", "2026-12-22T08:00"),
        ("Erinnere mich daran, Oma anzurufen, um 18 Uhr", "Oma anzurufen", "2026-12-21T18:00"),
        ("Erinnere mich am Freitag 15 Uhr an Mathe", "Mathe", "2026-12-25T15:00"),
    ],
)
def test_spoken_reminders(said: str, text: str, start: str) -> None:
    found = befehle.reminder_entry(heard_as_said(said), NOW)
    assert found is not None and (found.text, found.start) == (text, start)


@pytest.mark.parametrize(
    "said",
    [
        "Erinnere mich um halb acht ans Essen",  # heute schon vorbei: früh oder abends?
        "Erinnere mich heute Abend ans Training",
        "Erinnere mich am Freitag an Mathe",
        "Erinnere mich jeden Montag um 8 an den Müll",
        "Erinnere mich an den Müll",
        "Erinnere mich gegen 15 Uhr an Mathe",
        "Erinnere mich an den Termin um 15 Uhr morgen um 8",
        "Erinnere mich an die Fahrt mit dem Zug um 8 und um 9",
    ],
)
def test_unclear_reminders_are_left_to_the_model(said: str) -> None:
    assert befehle.reminder_entry(heard_as_said(said), NOW) is None


# ------------------------------------------------------------------- Kalender
@pytest.mark.parametrize(
    ("said", "text", "start"),
    [
        ("Trag für Freitag 18 Uhr Training in den Kalender ein", "Training", "2026-12-25T18:00"),
        ("Neuer Termin am 3. Januar um 10 Uhr Fahrschule", "Fahrschule", "2027-01-03T10:00"),
        ("Neuer Termin: Zahnarzt morgen um 15 Uhr", "Zahnarzt", "2026-12-22T15:00"),
        ("Mach einen Termin mit Paul am Montag um 16 Uhr", "mit Paul", "2026-12-28T16:00"),
        ("Leg einen Termin Friseur am Mittwoch um 15:30 an", "Friseur", "2026-12-23T15:30"),
        ("Trag morgen Abend um 8 den Termin Kino ein", "Kino", "2026-12-22T20:00"),
    ],
)
def test_spoken_appointments(said: str, text: str, start: str) -> None:
    found = befehle.calendar_entry(heard_as_said(said), NOW)
    assert found is not None and (found.text, found.start) == (text, start)


@pytest.mark.parametrize(
    "said",
    [
        "Trag morgen von 15 Uhr bis 17 Uhr Training in den Kalender ein",
        "Trag morgen ab 15 Uhr Training in den Kalender ein",
        "Trag morgen gegen 15 Uhr Training in den Kalender ein",
        "Neuer Termin morgen",
        "Neuer Termin morgen um 15 Uhr",
        "Mach einen Termin mit Paul aus",
        "Neuer Termin jeden Montag um 15 Uhr Training",
        "Leg einen Termin Friseur am Mittwoch um halb vier an",  # 3:30 Uhr meint niemand
    ],
)
def test_unclear_appointments_are_left_to_the_model(said: str) -> None:
    assert befehle.calendar_entry(heard_as_said(said), NOW) is None


@pytest.mark.parametrize(
    ("said", "window"),
    [
        ("Was habe ich am Freitag vor?", "2026-12-25"),
        ("Was steht am Mittwoch an?", "2026-12-23"),
        ("Habe ich am 3. Januar Termine?", "2027-01-03"),
        ("Welche Termine habe ich am Montag?", "2026-12-28"),
    ],
)
def test_appointments_of_a_named_day(said: str, window: str) -> None:
    found = befehle.calendar_list(said, NOW)
    assert found is not None and (found.befehl, found.text) == (Befehl.CALENDAR_LIST, window)


def test_the_named_day_is_spoken() -> None:
    event = {"titel": "Zahnarzt", "start": "2026-12-25T15:30", "ganztaegig": False}
    result: dict[str, Any] = {"ok": True, "termine": [event]}
    assert befehle.list_reply(result, "2026-12-25") == "Freitag, 25. Dezember: 15 Uhr 30 Zahnarzt."
    assert befehle.list_reply({"ok": True, "termine": []}, "2026-12-25") == (
        "Freitag, 25. Dezember hast du keine Termine."
    )


# ------------------------------------------------------------------- Lautstärke, Nachschlagen
@pytest.mark.parametrize(
    ("said", "text"),
    [
        ("Mach es etwas leiser", "leiser"),
        ("Ein bisschen lauter", "lauter"),
        ("Stell die Lautstärke auf zwanzig", "20"),
        ("Lautstärke fünfundvierzig", "45"),
        ("Mute", "aus"),
        ("Ton wieder an", "an"),
    ],
)
def test_spoken_volume(said: str, text: str) -> None:
    found = parse_befehl(said)
    assert found is not None and (found.befehl, found.text) == (Befehl.VOLUME, text)


@pytest.mark.parametrize(
    ("said", "befehl"),
    [
        ("Hab ich neue Mails?", Befehl.MAILS),
        ("Welche Hausaufgaben habe ich auf?", Befehl.HOMEWORK),
        ("Was habe ich auf?", Befehl.HOMEWORK),
        ("Wie heißt das Lied?", Befehl.NOW_PLAYING),
        ("Was gibt es Neues in der Welt?", Befehl.NEWS),
    ],
)
def test_other_words_for_the_same(said: str, befehl: Befehl) -> None:
    found = parse_befehl(said)
    assert found is not None and found.befehl is befehl


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        ("Was sind 15 Prozent von 80?", "15 Prozent von 80 sind 12."),
        ("Wie viel sind 7 Prozent von 50?", "7 Prozent von 50 sind 3,5."),
        ("Wie viele Tage bis Weihnachten?", "Bis Weihnachten sind es noch 3 Tage."),
        ("Wie viele Tage sind es noch bis Silvester?", "Bis Silvester sind es noch 10 Tage."),
        ("Wie lange noch bis zum 22. Dezember?", "Bis zum 22. Dezember ist es noch 1 Tag."),
    ],
)
def test_small_sums(said: str, answer: str) -> None:
    found = befehle.quick_answer(heard_as_said(said), NOW)
    assert found is not None and (found.befehl, found.text) == (Befehl.DIRECT, answer)


def test_start_without_e_opens_the_app_too() -> None:
    found = parse_befehl("Start Minecraft")
    assert found is not None and (found.befehl, found.text) == (Befehl.OPEN_APP, "Minecraft")


# ------------------------------------------------- Verhört (künstliche Stimmen, 24.12. am Mac)
@pytest.mark.parametrize(
    ("heard", "kind"),
    [
        ("Startet den Focus-Modus für 40 Minuten.", Befehl.FOCUS),
        ("Starte den Fokus-Modus für 40 Minuten.", Befehl.FOCUS),
        ("Streichmilch von der Einkaufsliste.", Befehl.SHOPPING_DONE),
        ("Skin das Blatt und Fass ist zusammen.", Befehl.SCAN),
        ("Scan das Blatt und fasse es zusammen.", Befehl.SCAN),
        ("Team-Meeting.", Befehl.MEETING),
    ],
)
def test_misheard_commands_still_work(heard: str, kind: Befehl) -> None:
    found = parse_befehl(heard)
    assert found is not None and found.befehl is kind


@pytest.mark.parametrize("heard", ["Beendet den Fokusmodus.", "Beende den Focus-Modus.",
                                   "Beendet in Fokusmodus."])  # fmt: skip
def test_misheard_end_of_the_focus_mode(heard: str) -> None:
    mode = modi.parse_mode(heard)
    assert mode is not None and mode.name == "normal"


@pytest.mark.parametrize(
    "heard",
    [
        "Öffne TextEdit an Mark.",
        "Öffne Text-Edit amick.",
        "Öffne TextEdit am Mack.",
        "Öffnis TextEdit an Mark.",
    ],
)
def test_misheard_mac_stays_on_the_mac(heard: str) -> None:
    assert befehle.pc_default(heard) is None
    found = parse_befehl(befehle.without_mac(heard))
    assert found is not None and found.befehl is Befehl.OPEN_APP and "ar" not in found.text


@pytest.mark.parametrize(
    "said",
    ["Startet der Zug pünktlich?", "Schick das Bild an Mark", "Streichen wir das von der Liste"],
)
def test_the_corrections_leave_normal_sentences_alone(said: str) -> None:
    assert heard_as_said(said) == said


@pytest.mark.parametrize("heard", ["Öffnes Spotify.", "Öffnis Spotify."])
def test_misheard_open_goes_to_the_pc_like_the_real_word(heard: str) -> None:
    order = befehle.pc_default(heard)
    assert order is not None
    found = parse_befehl(order)
    assert found is not None and (found.befehl, found.text) == (Befehl.OPEN_APP, "Spotify")


@pytest.mark.parametrize(
    ("heard", "kind"),
    [
        ("Öffnes Spotify am PC.", Befehl.OPEN_ON_PC),
        ("Öffne Spotify an PC.", Befehl.OPEN_ON_PC),
        ("Schließ Spotify an PC.", Befehl.CLOSE_APP),
    ],
)
def test_misheard_place_still_means_the_pc(heard: str, kind: Befehl) -> None:
    found = parse_befehl(befehle.pc_order(heard) or heard)
    assert found is not None and (found.befehl, found.text.casefold()) == (kind, "spotify")


@pytest.mark.parametrize(
    "said", ["Schließ den Drucker an PC und Router an", "Wann öffnet Spotify an PCs die Werbung?"]
)
def test_the_pc_correction_only_counts_at_the_end_of_an_order(said: str) -> None:
    assert heard_as_said(said) == said
