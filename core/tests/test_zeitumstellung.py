"""Zeitumstellung: gemeint ist immer die Uhr an der Wand (28.03.2027 eine Stunde vor)."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent import befehle
from mcp_servers.notes import server
from mcp_servers.notes.store import NoteStore

BERLIN = ZoneInfo("Europe/Berlin")


def test_a_repeated_reminder_keeps_its_time_of_day(tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "n.sqlite3")
    at_eight = datetime(2027, 3, 27, 8, 0, tzinfo=BERLIN)
    note = store.add("Tablette", date(2027, 3, 27), remind_at=at_eight, repeat="daily")
    following = store.next_instance(note, date(2027, 3, 27))
    assert following is not None and following.remind_at is not None
    assert following.remind_at.astimezone(BERLIN) == datetime(2027, 3, 28, 8, 0, tzinfo=BERLIN)


def test_a_timer_runs_for_its_real_duration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes = NoteStore(tmp_path / "n.sqlite3")
    monkeypatch.setattr(server, "store", lambda: notes)
    evening = datetime(2027, 3, 27, 23, 0, tzinfo=BERLIN)
    assert server.timer_data(stunden=8, now=evening)["ok"] is True
    ends = notes.timers()[0].remind_at
    assert ends is not None and ends - evening.astimezone(UTC) == timedelta(hours=8)


def test_in_some_hours_means_the_real_duration() -> None:
    evening = datetime(2027, 3, 27, 23, 0, tzinfo=BERLIN)
    asked = befehle.reminder_entry("Erinner mich in 8 Stunden an die Tablette", evening)
    assert asked is not None and asked.start == "2027-03-28T08:00"
