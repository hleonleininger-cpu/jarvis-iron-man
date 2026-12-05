"""M7.10 Mustererkennung: Vorschläge aus Zeitpunkt und Werkzeugname."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis_core.agent.heartbeat import TZ, Data, Finding, Heartbeat, HeartbeatState
from jarvis_core.agent.muster import find_patterns, suggestion
from jarvis_core.agent.routinen import Routine
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import HeartbeatConfig

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=TZ)


def morning_calls(
    days: int, tool: str = "list_events", hour: int = 8
) -> list[tuple[datetime, str]]:
    return [(NOW.replace(hour=hour, minute=10) - timedelta(days=n + 1), tool) for n in range(days)]


def test_four_days_in_the_same_hour_make_a_pattern() -> None:
    found = find_patterns(morning_calls(4), NOW, [])
    assert found == [("muster:list_events:8", "deine Termine", 8, 4)]


def test_three_days_or_scattered_hours_do_not() -> None:
    assert find_patterns(morning_calls(3), NOW, []) == []
    scattered = [(c[0] + timedelta(hours=n), c[1]) for n, c in enumerate(morning_calls(6))]
    assert find_patterns(scattered, NOW, []) == []


def test_old_calls_midday_and_other_tools_are_ignored() -> None:
    old = [(when - timedelta(days=20), tool) for when, tool in morning_calls(6)]
    assert find_patterns(old, NOW, []) == []
    assert find_patterns(morning_calls(6, hour=13), NOW, []) == []
    assert find_patterns(morning_calls(6, tool="add_note"), NOW, []) == []


def test_existing_routine_suppresses_the_suggestion() -> None:
    covered = [Routine("m", "morgen", "07:30")]
    assert find_patterns(morning_calls(5), NOW, covered) == []
    far = [Routine("m", "morgen", "05:00")]
    assert find_patterns(morning_calls(5), NOW, far) != []
    assert find_patterns(morning_calls(5), NOW, [Routine("a", "abend", "08:00")]) != []


def test_evening_pattern_suggests_evening_review() -> None:
    found = find_patterns(morning_calls(5, "list_notes", 21), NOW, [])
    text = suggestion(found[0][1], found[0][2], found[0][3])
    assert 'art = "abend"' in text and "21:00" in text and "Abendrückblick" in text


def test_audit_query_returns_only_user_calls_without_content(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "a.sqlite3")
    audit.record_tool_call(
        channel="voice", model="m", tool="list_events", risk="READ", decision="ALLOW", status="ok"
    )
    audit.record_tool_call(
        channel="hud", model="m", tool="list_events", risk="READ", decision="ALLOW", status="ok"
    )
    audit.record_tool_call(
        channel="system", model="m", tool="set_wake", risk="X", decision="ALLOW", status="ok"
    )
    audit.record_tool_call(
        channel="api", model="m", tool="list_notes", risk="READ", decision="ALLOW", status="error"
    )
    audit.record(channel="api", model="m", tokens=5, status="ok")  # Chat-Zeile ohne Werkzeug
    calls = audit.user_tool_calls(datetime.now(TZ) - timedelta(days=1))
    assert [tool for _when, tool in calls] == ["list_events"]
    assert audit.user_tool_calls(datetime.now(TZ) + timedelta(days=1)) == []


@pytest.mark.anyio
async def test_heartbeat_suggests_once_a_day_and_not_twice(tmp_path: Path) -> None:
    sent: list[str] = []
    calls = {"n": 0}

    def patterns(now: datetime) -> list[Finding]:
        calls["n"] += 1
        return [Finding("muster:list_events:8", "Vorschlag")]

    async def collect() -> Data | None:
        return Data(now=NOW)

    beat = Heartbeat(
        HeartbeatConfig(aktiv=True),
        HeartbeatState(tmp_path / "h.json"),
        collect,
        sent.append,
        lambda: True,
        patterns=patterns,
        now=lambda: NOW,
    )
    await beat.tick()
    await beat.tick()
    assert sent == ["Vorschlag"] and calls["n"] == 1
    off = Heartbeat(
        HeartbeatConfig(aktiv=True, muster=False),
        HeartbeatState(tmp_path / "h2.json"),
        collect,
        sent.append,
        lambda: True,
        patterns=patterns,
        now=lambda: NOW,
    )
    await off.tick()
    assert sent == ["Vorschlag"]
