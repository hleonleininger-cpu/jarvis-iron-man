"""Google-Kalender nur lesend (M17.8, ADR-040): Serien auflösen, Adresse prüfen, Fehlerwege."""

import http.client
import json
from datetime import date, datetime
from typing import Any

import keyring
import keyring.errors
import pytest

from mcp_servers.calendar import google, server
from mcp_servers.calendar.caldav import CalDavError, Response
from mcp_servers.calendar.ics import Event
from mcp_servers.calendar.serien import expand
from mcp_servers.calendar.timeutil import TZ
from tests.test_calendar_server import MemoryKeyring

URL = "https://calendar.google.com/calendar/ical/nils%40example.org/private-abc123geheim/basic.ics"


def _ics(*events: str) -> str:
    blocks = "".join(f"BEGIN:VEVENT\r\n{e}\r\nEND:VEVENT\r\n" for e in events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{blocks}END:VCALENDAR\r\n"


def _event(rule: str, start: str = "20261102T180000", more: str = "", uid: str = "a") -> str:
    clock = "T" in start
    head = f"DTSTART;TZID=Europe/Berlin:{start}" if clock else f"DTSTART;VALUE=DATE:{start}"
    length = "PT1H" if clock else "P1D"
    lines = [f"UID:{uid}", "SUMMARY:Training", head, f"DURATION:{length}"]
    return "\r\n".join([*lines, *([f"RRULE:{rule}"] if rule else []), *([more] if more else [])])


def _days(events: list[Event]) -> list[str]:
    return [f"{e.start:%m-%d}" for e in events]


def _window(first: tuple[int, int, int], last: tuple[int, int, int]) -> tuple[datetime, datetime]:
    return datetime(*first, tzinfo=TZ), datetime(*last, tzinfo=TZ)


NOVEMBER = _window((2026, 11, 1), (2026, 12, 1))


# ------------------------------------------------------------------------------- Serien
@pytest.mark.parametrize(
    ("rule", "days"),
    [
        ("FREQ=WEEKLY", ["11-02", "11-09", "11-16", "11-23", "11-30"]),
        ("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE", ["11-02", "11-04", "11-16", "11-18", "11-30"]),
        ("FREQ=WEEKLY;COUNT=3", ["11-02", "11-09", "11-16"]),
        ("FREQ=WEEKLY;UNTIL=20261116T170000Z", ["11-02", "11-09", "11-16"]),
        ("FREQ=WEEKLY;UNTIL=20261116T165959Z", ["11-02", "11-09"]),
        ("FREQ=WEEKLY;UNTIL=20261116", ["11-02", "11-09", "11-16"]),
        ("FREQ=DAILY;INTERVAL=10", ["11-02", "11-12", "11-22"]),
        ("FREQ=DAILY;BYDAY=SA,SU;COUNT=3", ["11-07", "11-08", "11-14"]),
        ("FREQ=MONTHLY;BYDAY=-1FR", ["11-27"]),
        ("FREQ=MONTHLY;BYDAY=2TU", ["11-10"]),
        ("FREQ=MONTHLY;BYMONTHDAY=-1", ["11-30"]),
        ("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1", ["11-30"]),
        ("FREQ=YEARLY", ["11-02"]),
        ("FREQ=YEARLY;BYMONTH=11;BYDAY=4TH", ["11-26"]),
    ],
)
def test_a_series_becomes_single_days(rule: str, days: list[str]) -> None:
    found = expand([_ics(_event(rule))], *NOVEMBER)
    assert _days(found) == days
    assert all(e.recurring and not e.unexpanded for e in found)


def test_an_old_series_keeps_its_clock_time_across_summer_time() -> None:
    ics = _ics(_event("FREQ=WEEKLY", start="20200706T180000"))
    found = expand([ics], *_window((2026, 10, 19), (2026, 11, 3)))
    assert [e.start for e in found] == [
        datetime(2026, 10, 19, 18, tzinfo=TZ),
        datetime(2026, 10, 26, 18, tzinfo=TZ),
        datetime(2026, 11, 2, 18, tzinfo=TZ),
    ]
    assert found[0].end == datetime(2026, 10, 19, 19, tzinfo=TZ)


def test_a_series_from_another_time_zone_follows_that_zone() -> None:
    """New York stellt eine Woche später um: 12 Uhr dort ist dann 17 statt 18 Uhr hier."""
    event = _event("FREQ=WEEKLY", start="20261019T120000").replace(
        "Europe/Berlin", "America/New_York"
    )
    found = expand([_ics(event)], *_window((2026, 10, 19), (2026, 11, 3)))
    assert [f"{e.start:%m-%d %H}" for e in found] == ["10-19 18", "10-26 17", "11-02 18"]


def test_a_monthly_series_on_the_31st_skips_short_months() -> None:
    ics = _ics(_event("FREQ=MONTHLY", start="20260831"))
    assert _days(expand([ics], *_window((2026, 9, 1), (2027, 1, 1)))) == ["10-31", "12-31"]


def test_a_birthday_on_leap_day_only_comes_in_leap_years() -> None:
    ics = _ics(_event("FREQ=YEARLY", start="20080229"))
    assert _days(expand([ics], *_window((2026, 2, 1), (2026, 4, 1)))) == []
    assert _days(expand([ics], *_window((2028, 2, 1), (2028, 4, 1)))) == ["02-29"]


def test_a_removed_a_moved_and_a_cancelled_day() -> None:
    removed = "EXDATE;TZID=Europe/Berlin:20261109T180000"
    moved = _event("", start="20261117T200000").replace("Training", "Training spät")
    moved += "\r\nRECURRENCE-ID;TZID=Europe/Berlin:20261116T180000"
    cancelled = _event("", start="20261123T180000")
    cancelled += "\r\nRECURRENCE-ID:20261123T170000Z\r\nSTATUS:CANCELLED"
    found = expand([_ics(_event("FREQ=WEEKLY", more=removed), moved, cancelled)], *NOVEMBER)
    assert [(f"{e.start:%m-%d}", e.summary) for e in found] == [
        ("11-02", "Training"),
        ("11-17", "Training spät"),
        ("11-30", "Training"),
    ]


def test_a_day_moved_out_of_the_window_is_gone() -> None:
    moved = _event("", start="20261205T180000")
    moved += "\r\nRECURRENCE-ID;TZID=Europe/Berlin:20261130T180000"
    found = expand([_ics(_event("FREQ=WEEKLY"), moved)], *NOVEMBER)
    assert _days(found) == ["11-02", "11-09", "11-16", "11-23"]


def test_the_same_change_in_another_series_does_not_count() -> None:
    other = _event("", start="20261117T200000", uid="b")
    other += "\r\nRECURRENCE-ID;TZID=Europe/Berlin:20261109T180000"
    found = expand([_ics(_event("FREQ=WEEKLY;COUNT=2"), other)], *NOVEMBER)
    assert _days(found) == ["11-02", "11-09", "11-17"]


def test_all_day_series_and_exdate_as_a_date() -> None:
    ics = _ics(_event("FREQ=WEEKLY", start="20261102", more="EXDATE;VALUE=DATE:20261109,20261116"))
    found = expand([ics], *NOVEMBER)
    assert [(e.start, e.end) for e in found][:1] == [(date(2026, 11, 2), date(2026, 11, 3))]
    assert _days(found) == ["11-02", "11-23", "11-30"]


def test_a_running_day_of_a_series_still_counts() -> None:
    ics = _ics(_event("FREQ=WEEKLY", start="20261102T230000").replace("PT1H", "PT4H"))
    assert _days(expand([ics], *_window((2026, 11, 10), (2026, 11, 11)))) == ["11-09"]


@pytest.mark.parametrize(
    "rule",
    ["FREQ=HOURLY", "FREQ=YEARLY;BYWEEKNO=20", "FREQ=WEEKLY;INTERVAL=0", "FREQ=WEEKLY;BYDAY=XX",
     "FREQ=DAILY;COUNT=viele", "FREQ=YEARLY;BYDAY=20MO", "Unsinn", "FREQ=MONTHLY;BYMONTHDAY=0"],
)  # fmt: skip
def test_an_unknown_rule_is_marked_not_guessed(rule: str) -> None:
    (event,) = expand([_ics(_event(rule))], *NOVEMBER)
    assert event.unexpanded and event.recurring


def test_a_rule_that_never_matches_ends_quickly() -> None:
    ics = _ics(_event("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30", start="19700101"))
    assert expand([ics], *NOVEMBER) == []


# ----------------------------------------------------------------------------- Abruf
class Feed:
    def __init__(self, body: str = "", status: int = 200) -> None:
        self.body, self.status = body, status
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> Response:
        self.calls.append((method, url, headers))
        return Response(self.status, self.body, url)


def test_the_feed_is_only_read_without_any_login() -> None:
    feed = Feed(_ics(_event("")))
    (event,) = google.GoogleCalendar([URL], transport=feed).list_events(*NOVEMBER)
    assert (event.summary, event.calendar, event.event_id) == ("Training", "Google", None)
    assert [c[:2] for c in feed.calls] == [("GET", URL)]
    assert "Authorization" not in feed.calls[0][2]


@pytest.mark.parametrize(
    "bad",
    [
        URL.replace("https", "http"),
        URL.replace("calendar.google.com", "calendar.google.com.boese.example"),
        URL.replace("calendar.google.com", "evil@calendar.google.com"),
        URL.replace("calendar.google.com", "calendar.google.com:8443"),
        "https://calendar.google.com/calendar/u/0/r",
        "https://calendar.google.com:kaputt/calendar/ical/x/basic.ics",
        "",
    ],
)
def test_only_googles_own_address_is_called(bad: str) -> None:
    feed = Feed(_ics())
    with pytest.raises(CalDavError) as error:
        google.GoogleCalendar(bad.split(), transport=feed).list_events(*NOVEMBER)
    assert error.value.reason == "google_address" and feed.calls == []


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (404, "", "google_address"),
        (403, "", "google_address"),
        (429, "", "google_unavailable"),
        (500, "", "google_unavailable"),
        (200, "<html>Anmelden</html>", "google_unavailable"),
    ],
)
def test_errors_never_show_the_secret_address(
    status: int, body: str, reason: str, capfd: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(CalDavError) as error:
        google.GoogleCalendar([URL], transport=Feed(body, status)).list_events(*NOVEMBER)
    assert error.value.reason == reason
    captured = capfd.readouterr()
    assert "geheim" not in error.value.text + captured.err + captured.out


def test_no_network_is_a_clear_error() -> None:
    def offline(*_args: object) -> Response:
        raise OSError(f"cannot reach {URL}")

    with pytest.raises(CalDavError) as error:
        google.GoogleCalendar([URL], transport=offline).list_events(*NOVEMBER)
    assert error.value.reason == "google_unavailable" and error.value.__cause__ is None


# ----------------------------------------------------------------------- Werkzeug list_events
class ICloud:
    unreadable: list[str] = []

    def __init__(self, events: list[Event], error: str | None = None) -> None:
        self.events, self.error = events, error

    def list_events(self, _lo: datetime, _hi: datetime) -> list[Event]:
        if self.error:
            raise CalDavError(self.error)
        return self.events


NOW = datetime(2026, 11, 9, 10, tzinfo=TZ)
SCHOOL = Event("Schule", datetime(2026, 11, 9, 8, tzinfo=TZ), datetime(2026, 11, 9, 13, tzinfo=TZ),
               calendar="Privat", event_id="privat/1.ics")  # fmt: skip


def _today(
    monkeypatch: pytest.MonkeyPatch, icloud: Any, feed: Feed | None, name: str | None = None
) -> dict[str, Any]:
    reader = google.GoogleCalendar([URL], transport=feed) if feed else None
    monkeypatch.setattr(server, "make_client", lambda: icloud)
    monkeypatch.setattr(server, "make_google", lambda: reader)
    monkeypatch.setattr(server, "_calendar_name", name)
    return server.list_events_data("heute", NOW)


def test_both_calendars_come_in_one_sorted_list(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _today(monkeypatch, ICloud([SCHOOL]), Feed(_ics(_event("FREQ=WEEKLY"))))
    assert [(t["titel"], t["kalender"]) for t in result["termine"]] == [
        ("Schule", "Privat"),
        ("Training", "Google"),
    ]
    assert "id" not in result["termine"][1] and "hinweis" not in result


def test_an_event_in_both_calendars_is_named_once(monkeypatch: pytest.MonkeyPatch) -> None:
    same = "UID:x\r\nSUMMARY:Schule\r\nDTSTART:20261109T070000Z\r\nDTEND:20261109T120000Z"
    result = _today(monkeypatch, ICloud([SCHOOL]), Feed(_ics(same)))
    assert [t["kalender"] for t in result["termine"]] == ["Privat"]


def test_google_alone_works_without_icloud(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _today(monkeypatch, ICloud([], "not_configured"), Feed(_ics(_event("FREQ=WEEKLY"))))
    assert result["ok"] and result["anzahl"] == 1 and "hinweis" not in result


def test_one_broken_side_is_said_the_other_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _today(monkeypatch, ICloud([SCHOOL]), Feed("", 500))
    assert result["anzahl"] == 1 and "Nicht lesbare Kalender: Google" in result["hinweis"]
    result = _today(monkeypatch, ICloud([], "unavailable"), Feed(_ics(_event("FREQ=WEEKLY"))))
    assert result["anzahl"] == 1 and "Nicht lesbare Kalender: iCloud" in result["hinweis"]


def test_both_broken_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _today(monkeypatch, ICloud([], "unavailable"), Feed("", 500))["grund"] == "unavailable"
    result = _today(monkeypatch, ICloud([], "not_configured"), Feed("", 500))
    assert result["grund"] == "google_unavailable"


def test_a_single_chosen_calendar_stays_single(monkeypatch: pytest.MonkeyPatch) -> None:
    feed = Feed(_ics(_event("FREQ=WEEKLY")))
    assert _today(monkeypatch, ICloud([SCHOOL]), feed, "Privat")["anzahl"] == 1
    assert feed.calls == []


def test_a_google_event_cannot_be_deleted_and_that_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    _today(monkeypatch, ICloud([SCHOOL]), Feed(_ics(_event("FREQ=WEEKLY"))))
    result = server.preview_delete_data(suche="Training", zeitraum="2026-11-09")
    assert not result["ok"] and "Google" in result["fehler"] and "nur lesen" in result["fehler"]


def test_the_address_comes_from_the_keyring() -> None:
    before = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    try:
        assert server.make_google() is None
        backend.store[("jarvis", "google_kalender")] = json.dumps({"url": f"{URL} {URL}"})
        reader = server.make_google()
        assert reader is not None and reader.urls == [URL, URL]
        backend.store[("jarvis", "google_kalender")] = "kaputt"
        broken = server.make_google()
        assert broken is not None and broken.urls == []
    finally:
        keyring.set_keyring(before)


def test_a_locked_keyring_does_not_take_the_other_calendar_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locked(*_args: str) -> str:
        raise keyring.errors.KeyringError

    monkeypatch.setattr(keyring, "get_password", locked)
    monkeypatch.setattr(server, "make_client", lambda: ICloud([SCHOOL]))
    assert server.list_events_data("heute", NOW)["anzahl"] == 1


def test_a_cut_off_answer_is_a_clear_error() -> None:
    def cut(*_args: object) -> Response:
        raise http.client.IncompleteRead(b"BEGIN:VCAL")

    with pytest.raises(CalDavError) as caught:
        google.GoogleCalendar([URL], cut).list_events(*_window((2026, 11, 2), (2026, 11, 3)))
    assert caught.value.reason == "google_unavailable"
