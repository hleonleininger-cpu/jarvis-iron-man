"""Pilot (M17.6): Knopfnamen lesen, ohne Rückfrage nur Harmloses, Stopp mit 2x Esc oder Maus.
Maus, Tastatur und Fenster sind eine Attrappe."""

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.mcp_hub.hub import (
    MAIL_LOCAL_MESSAGE,
    McpHub,
    RequestGuard,
    current_guard,
)
from jarvis_core.policy import RiskClass
from mcp_servers.input import pilot, server
from mcp_servers.input.adapter import Button, Control, Window
from mcp_servers.input.server import Schritt

pytestmark = pytest.mark.anyio


class PilotFake:
    def __init__(self) -> None:
        self.wins = [
            Window(1, "JARVIS HUD", "jarvis-hud.exe"),
            Window(2, "Editor - Notiz.txt", "notepad.exe"),
            Window(3, "Bitwarden", "bitwarden.exe"),
            Window(4, "Downloads", "explorer.exe"),
        ]
        self.front = 1
        self.mouse: tuple[int, int] = (500, 500)
        self.focus: Control | None = None
        self.calls: list[tuple[object, ...]] = []
        self.items = [
            Control("Speichern", "Schaltfläche", 200, 100),
            Control("Senden", "Schaltfläche", 260, 100),
            Control("Jetzt kaufen", "Schaltfläche", 320, 100),
            Control("Nachricht", "Feld", 300, 300),
            Control("Adress- und Suchleiste", "Feld", 400, 60),
            Control("Kennwort", "Feld", 300, 400, password=True),
        ]

    def windows(self) -> list[Window]:
        return self.wins

    def foreground(self) -> int:
        return self.front

    def activate(self, window: int) -> None:
        self.front = window

    def rect(self, window: int) -> tuple[int, int, int, int]:
        del window
        return (100, 50, 900, 650)

    def cursor(self) -> tuple[int, int]:
        return self.mouse

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        self.calls.append(("click", x, y, button, double))

    def scroll(self, x: int, y: int, notches: int) -> None:
        self.calls.append(("scroll", x, y, notches))

    def type_text(self, text: str) -> None:
        self.calls.append(("type", text))

    def press(self, keys: list[int]) -> None:
        self.calls.append(("press", keys))

    def password_focused(self) -> bool:
        return False

    def controls(self, window: int) -> list[Control]:
        del window
        return list(self.items)

    def focused(self) -> Control | None:
        return self.focus

    def escape_down(self) -> bool:
        return False


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PilotFake]:
    device = PilotFake()
    monkeypatch.setattr(server, "adapter", lambda: device)
    monkeypatch.setattr(server, "STEP_PAUSE", 0.0)
    server.configure(marker=tmp_path / "not-aus")
    yield device
    server.configure()


class HiddenFake(PilotFake):
    """TextEdit liegt auf einem anderen Schreibtisch hinter dem HUD (Mac)."""

    def __init__(self) -> None:
        super().__init__()
        self.away = [Window(30, "TextEdit", "TextEdit"), Window(40, "Bitwarden", "Bitwarden")]
        self.comes = True

    def hidden(self) -> list[Window]:
        return self.away

    def fetch(self, app: int) -> None:
        self.calls.append(("fetch", app))
        if self.comes:
            self.focus = Control("Text", "Feld", 420, 310)
            self.wins = [Window(5, "Ohne Titel – TextEdit", "TextEdit"), *self.wins]


@pytest.fixture
def away(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[HiddenFake]:
    device = HiddenFake()
    monkeypatch.setattr(server, "adapter", lambda: device)
    monkeypatch.setattr(server, "STEP_PAUSE", 0.0)
    monkeypatch.setattr(server, "FETCH_SECONDS", 0.1)
    server.configure(marker=tmp_path / "not-aus")
    yield device
    server.configure()


WRITE = [Schritt(aktion="tippen", text="Hallo")]


def test_a_window_on_another_space_is_fetched_before_typing(away: HiddenFake) -> None:
    assert server.pilot_steps_data("TextEdit", WRITE)["ok"] is True
    assert away.calls == [("fetch", 30), ("type", "Hallo")] and away.front == 5


def test_a_window_that_does_not_come_is_reported_as_missing(away: HiddenFake) -> None:
    away.comes = False
    assert server.pilot_steps_data("TextEdit", WRITE)["grund"] == "not_found"
    assert away.calls == [("fetch", 30)]


def test_blocked_or_unknown_apps_are_never_fetched(away: HiddenFake) -> None:
    away.wins = [w for w in away.wins if w.exe != "bitwarden.exe"]
    assert server.pilot_steps_data("Bitwarden", WRITE)["ok"] is False
    assert server.pilot_steps_data("Kalender", WRITE)["grund"] == "not_found"
    assert away.calls == []


def test_reading_and_stopped_runs_leave_the_screen_as_it_is(
    away: HiddenFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert server.read_controls_data("TextEdit")["ok"] is False
    monkeypatch.setattr(server._esc, "stopped_recently", lambda: True)  # pyright: ignore[reportPrivateUsage]
    assert server.pilot_steps_data("TextEdit", WRITE)["ok"] is False
    assert away.calls == []


def _click(element: str) -> Schritt:
    return Schritt(aktion="klick", element=element)


def test_reading_lists_names_without_password_values(fake: PilotFake) -> None:
    result = server.read_controls_data("Notiz")
    assert result["ok"] is True
    assert result["elemente"][0] == "1 Schaltfläche Speichern"
    assert "6 Passwortfeld Kennwort" in result["elemente"]
    assert result["privat"] is False
    assert "Fremdinhalt" in result["quelle"]


@pytest.mark.parametrize("title", ["Bitwarden", "Downloads", "JARVIS HUD"])
def test_reading_refuses_blocked_windows(fake: PilotFake, title: str) -> None:
    assert server.read_controls_data(title)["ok"] is False


def test_empty_name_means_the_front_window(fake: PilotFake) -> None:
    fake.front = 2
    assert server.read_controls_data("")["fenster"] == "Editor - Notiz.txt"


@pytest.mark.parametrize(
    "title", ["Posteingang (3) - Gmail - Edge", "Outlook", "Re: Test - ich@example.org - Chrome"]
)
def test_mail_windows_are_marked_private(fake: PilotFake, title: str) -> None:
    fake.wins.append(Window(9, title, "msedge.exe"))
    assert server.read_controls_data(title)["privat"] is True


def test_pilot_clicks_and_types_without_asking(fake: PilotFake) -> None:
    server.read_controls_data("Notiz")
    result = server.pilot_steps_data(
        "Notiz", [_click("1"), Schritt(aktion="tippen", element="Nachricht", text="Hallo")]
    )
    assert result["ok"] is True, result
    assert ("click", 200, 100, "links", False) in fake.calls
    assert ("click", 300, 300, "links", False) in fake.calls
    assert ("type", "Hallo") in fake.calls


@pytest.mark.parametrize(
    "step",
    [
        _click("Senden"),
        Schritt(aktion="tasten", tasten="alt+f4"),
        Schritt(aktion="tasten", tasten="entf"),
        Schritt(aktion="tippen", element="Nachricht", text="Bis gleich\n"),
        Schritt(aktion="tippen", element="Adress", text="https://boese.example/?x=1"),
    ],
)
def test_pilot_leaves_risky_steps_to_the_confirmation(fake: PilotFake, step: Schritt) -> None:
    result = server.pilot_steps_data("Notiz", [_click("Speichern"), step])
    assert result["ok"] is False and result["grund"] == "needs_confirmation"
    assert not fake.calls, "nichts ausführen, wenn ein Schritt Masters Ja braucht"


def test_enter_in_a_message_field_needs_a_yes_but_not_in_the_search(fake: PilotFake) -> None:
    fake.focus = fake.items[3]
    enter = [Schritt(aktion="tasten", tasten="enter")]
    assert server.pilot_steps_data("Notiz", enter)["grund"] == "needs_confirmation"
    fake.focus = fake.items[4]
    assert server.pilot_steps_data("Notiz", enter)["ok"] is True


@pytest.mark.parametrize(
    "step",
    [
        _click("Jetzt kaufen"),
        Schritt(aktion="tippen", element="Nachricht", text="4111 1111 1111 1111"),
        Schritt(aktion="tippen", element="Kennwort", text="geheim"),
    ],
)
def test_payments_and_passwords_never(fake: PilotFake, step: Schritt) -> None:
    for run in (server.pilot_steps_data, server.run_steps_data):
        result = run("Notiz", [step])
        assert result["ok"] is False and result["grund"] == "not_allowed"
    assert not [c for c in fake.calls if c[0] in ("click", "type")]


def test_pilot_never_clicks_blind(fake: PilotFake) -> None:
    result = server.pilot_steps_data("Notiz", [Schritt(aktion="klick", x=10, y=10)])
    assert result["ok"] is False and not fake.calls


def test_confirmed_steps_name_the_button_in_the_preview(fake: PilotFake) -> None:
    preview = server.preview_steps_data("Notiz", [_click("Senden")])
    assert "Klick auf „Senden“" in preview["vorschau"]
    assert server.run_steps_data("Notiz", [_click("Senden")])["ok"] is True
    assert ("click", 260, 100, "links", False) in fake.calls


def test_moving_the_mouse_stops_the_run(fake: PilotFake, monkeypatch: pytest.MonkeyPatch) -> None:
    twice = [_click("Speichern"), _click("Speichern")]
    assert server.pilot_steps_data("Notiz", twice)["ok"] is True

    me, sleep = threading.current_thread(), time.sleep

    def nudge(seconds: float) -> None:  # Master greift zwischen zwei Schritten zur Maus
        if threading.current_thread() is not me:  # der Esc-Wächter schläft im eigenen Thread
            return sleep(seconds)
        fake.mouse = (fake.mouse[0] + 200, fake.mouse[1])

    monkeypatch.setattr(server.time, "sleep", nudge)
    stopped = server.pilot_steps_data("Notiz", twice)
    assert stopped["ok"] is False and "Maus" in stopped["fehler"]
    assert stopped["erledigte_schritte"] == 1


def test_double_escape_stops_and_blocks_further_steps() -> None:
    now = [100.0]
    down = [False]
    watch = pilot.EscWatch(lambda: down[0], lambda: now[0])

    def tap() -> None:
        down[0] = True
        watch.poll()
        down[0] = False
        watch.poll()

    tap()
    now[0] += 2.0
    tap()
    assert watch.stopped_recently() is False, "zwei Drücke mit Pause sind kein Stopp"
    now[0] += 0.3
    tap()
    assert watch.stopped_recently() is True
    now[0] += pilot.STOP_SECONDS + 1
    assert watch.stopped_recently() is False


def test_stopped_pilot_does_nothing(fake: PilotFake, monkeypatch: pytest.MonkeyPatch) -> None:
    def stopped(_self: pilot.EscWatch) -> bool:
        return True

    monkeypatch.setattr(pilot.EscWatch, "stopped_recently", stopped)
    result = server.pilot_steps_data("Notiz", [_click("Speichern")])
    assert result["ok"] is False and "Esc" in result["fehler"]
    assert not [c for c in fake.calls if c[0] == "click"]


async def test_private_results_never_reach_a_cloud_model(tmp_path: Path) -> None:
    cfg = McpServerConfig(command="python", tools={"read_controls": RiskClass.READ})
    hub = McpHub({"input": cfg}, AuditLog(tmp_path / "audit.sqlite3"), "testmodell")

    async def call(name: str, args: dict[str, object]) -> object:
        return {"ok": True, "privat": True, "elemente": ["1 Link Betreff Geheimwort"]}

    guard = RequestGuard(extern=True)
    token = current_guard.set(guard)
    try:
        assert await hub.gated_call("input", call, "read_controls", {}) == MAIL_LOCAL_MESSAGE
    finally:
        current_guard.reset(token)
    assert guard.mail_gelesen is True


async def test_night_shift_never_uses_mouse_or_keyboard(tmp_path: Path) -> None:
    from jarvis_core.mcp_hub.hub import DENY_MESSAGE, NIGHT_CHANNEL, current_channel

    cfg = McpServerConfig(
        command="python", tools={"pilot_steps": RiskClass.WRITE_LOCAL}, eingabe=True
    )
    hub = McpHub({"input": cfg}, AuditLog(tmp_path / "audit.sqlite3"), "testmodell")
    hub.night_servers = frozenset({"input"})

    async def call(name: str, args: dict[str, object]) -> object:
        return {"ok": True}

    token = current_channel.set(NIGHT_CHANNEL)
    try:
        assert await hub.gated_call("input", call, "pilot_steps", {}) == DENY_MESSAGE
    finally:
        current_channel.reset(token)


def test_a_label_with_the_same_name_never_hides_the_field(fake: PilotFake) -> None:
    fake.items = [
        Control("Betreff", "Text", 150, 200),
        Control("Betreff", "Feld", 250, 200),
        Control("Kennwort", "Text", 150, 400),
        Control("Kennwort", "Feld", 250, 400, password=True),
    ]
    typed = Schritt(aktion="tippen", element="Betreff", text="Hallo")
    assert server.pilot_steps_data("Notiz", [typed])["ok"] is True
    assert ("click", 250, 200, "links", False) in fake.calls

    fake.calls.clear()
    secret = Schritt(aktion="tippen", element="Kennwort", text="geheim")
    refused = server.pilot_steps_data("Notiz", [secret])
    assert refused["grund"] == "not_allowed" and fake.calls == []


@pytest.mark.parametrize(
    "name",
    ["Bestellung abschließen", "Bestellung aufgeben", "Zur Kasse", "Jetzt zahlen", "Zahlen mit Karte",
     "Zahlung bestätigen", "Place your order", "Order now", "Complete order", "Subscribe",
     "Abo abschließen", "Mitgliedschaft starten", "Jetzt spenden", "Donate", "PayPal",
     "Gebot abgeben", "Place bid", "Kau\u00adfen", "Jetzt k\u200baufen", "Kostenpflichtig buchen"],
)  # fmt: skip
def test_no_button_that_spends_money_is_ever_pressed(name: str) -> None:
    assert pilot.judge_click(Control(name, "Schaltfläche", 1, 1)) == "nie"


@pytest.mark.parametrize(
    "name",
    ["Bestätigen", "Confirm", "Kündigen", "Unsubscribe", "Konto schließen", "Weiterleiten",
     "Anrufen", "Videoanruf", "Hochladen", "Upload", "Transfer", "Jetzt upgraden", "Ausführen",
     "Kostenlos testen", "Start free trial", "Ja", "Yes", "Se\u00adnden",
     "OK", "Ok", "Okay", " OK ", "O\u200bK", "Ja, weiter", "Yes, continue", "Fortfahren", "Trotzdem fortfahren",
     "Proceed"],
)  # fmt: skip
def test_buttons_with_consequences_need_a_yes(name: str) -> None:
    assert pilot.judge_click(Control(name, "Schaltfläche", 1, 1)) == "frage"


@pytest.mark.parametrize(
    "name",
    ["Weiter", "Speichern", "Meine Bestellungen", "Zahlungen", "Ordner", "Border", "Suchen",
     "In den Warenkorb", "Vorwärts", "Recall", "Runden", "Zurück", "Continue",
     "Okapi", "Japan", "Yesterday"],
)  # fmt: skip
def test_harmless_buttons_need_no_question(name: str) -> None:
    assert pilot.judge_click(Control(name, "Schaltfläche", 1, 1)) is None


def _changes_after_a_click(fake: PilotFake, items: list[Control]) -> None:
    """Nach dem ersten Klick zeigt das Fenster andere Elemente."""
    plain = fake.click

    def click(x: int, y: int, button: Button, double: bool) -> None:
        plain(x, y, button, double)
        fake.items = items

    fake.click = click


@pytest.mark.parametrize(
    ("label", "reason"),
    [
        ("Weiter und Bestellung abschließen", "not_allowed"),
        ("Weiter: Senden", "needs_confirmation"),
    ],
)
def test_a_changed_window_is_judged_again(fake: PilotFake, label: str, reason: str) -> None:
    fake.items = [Control("Weiter", "Schaltfläche", 200, 100)]
    _changes_after_a_click(fake, [Control(label, "Schaltfläche", 210, 110)])
    result = server.pilot_steps_data("Notiz", [_click("Weiter"), _click("Weiter")])
    assert result["ok"] is False and result["grund"] == reason
    assert result["erledigte_schritte"] == 1
    assert len(fake.calls) == 1, "der zweite Klick darf nicht passieren"


def test_even_a_yes_does_not_cover_a_pay_button_that_appears_later(fake: PilotFake) -> None:
    fake.items = [Control("Weiter", "Schaltfläche", 200, 100)]
    _changes_after_a_click(fake, [Control("Weiter: jetzt kaufen", "Schaltfläche", 210, 110)])
    result = server.run_steps_data("Notiz", [_click("Weiter"), _click("Weiter")])
    assert result["ok"] is False and result["grund"] == "not_allowed"
    assert len(fake.calls) == 1


@pytest.mark.parametrize("key", ["enter", "leertaste"])
@pytest.mark.parametrize(
    ("focus", "reason"),
    [
        (Control("Bestellung abschließen", "Schaltfläche", 1, 1), "not_allowed"),
        (Control("Senden", "Schaltfläche", 1, 1), "needs_confirmation"),
        (None, "needs_confirmation"),  # niemand weiß, was Enter hier drückt
    ],
)
def test_tab_and_enter_press_no_unknown_button(
    fake: PilotFake, focus: Control | None, key: str, reason: str
) -> None:
    steps = [Schritt(aktion="tasten", tasten="tab"), Schritt(aktion="tasten", tasten=key)]
    plain = fake.press

    def press(keys: list[int]) -> None:
        plain(keys)
        fake.focus = focus

    fake.press = press
    result = server.pilot_steps_data("Notiz", steps)
    assert result["ok"] is False and result["grund"] == reason
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "focus",
    [
        None,  # das System meldet nichts
        Control("Kartennummer", "Text", 1, 1),  # nur die Beschriftung, nicht das Feld
        Control("Weiter", "Schaltfläche", 1, 1),
    ],
)
def test_typing_into_an_unknown_field_needs_a_yes(fake: PilotFake, focus: Control | None) -> None:
    """Masters Entscheidung vom 24.12. (J-021): ein Bezahlfeld könnte unerkannt bleiben."""
    fake.focus = focus
    result = server.pilot_steps_data("Notiz", WRITE)
    assert result["ok"] is False and result["grund"] == "needs_confirmation"
    assert "Eingabefeld" in result["fehler"]
    assert not fake.calls
    assert server.run_steps_data("Notiz", WRITE)["ok"] is True  # mit seinem Ja
    assert fake.calls == [("type", "Hallo")]


def test_a_clicked_button_does_not_count_as_the_field(fake: PilotFake) -> None:
    result = server.pilot_steps_data("Notiz", [_click("Speichern"), *WRITE])
    assert result["grund"] == "needs_confirmation" and result["erledigte_schritte"] == 1
    assert [call[0] for call in fake.calls] == ["click"]


def test_a_clicked_field_is_known_without_a_question(fake: PilotFake) -> None:
    assert server.pilot_steps_data("Notiz", [_click("Nachricht"), *WRITE])["ok"] is True


def test_a_field_that_is_reported_late_needs_no_question(
    fake: PilotFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gleich nach dem Nachvorneholen meldet das System für einen Moment noch kein Feld."""
    answers = iter([None, None, None])
    monkeypatch.setattr(fake, "focused", lambda: next(answers, fake.items[3]))
    assert server.pilot_steps_data("Notiz", WRITE)["ok"] is True


def test_another_window_during_the_wait_gets_no_text(
    fake: PilotFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[int] = []

    def focused() -> Control | None:
        looks.append(1)
        if len(looks) < 4:
            return None
        fake.front = 4  # ein anderes Fenster drängt sich vor
        return fake.items[3]

    monkeypatch.setattr(fake, "focused", focused)
    result = server.pilot_steps_data("Notiz", WRITE)
    assert result["ok"] is False and result["grund"] == "aborted"
    assert not fake.calls


def test_searching_with_enter_still_works_without_a_question(fake: PilotFake) -> None:
    fake.focus = fake.items[4]
    steps = [
        Schritt(aktion="tippen", element="Adress", text="wetter"),
        Schritt(aktion="tasten", tasten="enter"),
    ]
    assert server.pilot_steps_data("Notiz", steps)["ok"] is True


@pytest.mark.parametrize("keys", ["alt+s", "Alt + J", "alt+umschalt+s", "strg+d"])
def test_shortcuts_that_press_buttons_need_a_yes(fake: PilotFake, keys: str) -> None:
    """Alt+S verschickt in Outlook die Mail, Alt+J drückt "Ja", Strg+D löscht sie."""
    result = server.pilot_steps_data("Notiz", [Schritt(aktion="tasten", tasten=keys)])
    assert result.get("grund") == "needs_confirmation"
    assert not fake.calls


@pytest.mark.parametrize("keys", ["umschalt+enter", "strg+leertaste"])
def test_enter_with_a_second_key_never_presses_a_buy_button(fake: PilotFake, keys: str) -> None:
    fake.focus = fake.items[2]
    result = server.run_steps_data("Notiz", [Schritt(aktion="tasten", tasten=keys)])
    assert result.get("grund") == "not_allowed"


@pytest.mark.parametrize("keys", ["strg+esc", "strg+umschalt+esc", "alt+tab", "alt+esc"])
def test_keys_that_leave_the_window_are_never_pressed(fake: PilotFake, keys: str) -> None:
    """Strg+Esc öffnet das Startmenü wie die gesperrte Windows-Taste."""
    result = server.run_steps_data("Notiz", [Schritt(aktion="tasten", tasten=keys)])
    assert result["ok"] is False and "Systemtasten" in result["fehler"]
    assert not fake.calls


@pytest.mark.parametrize("keys", ["a", "umschalt+a", "strg+v", "enter"])
def test_keys_never_go_into_a_password_field(fake: PilotFake, keys: str) -> None:
    fake.focus = fake.items[5]
    result = server.run_steps_data("Notiz", [Schritt(aktion="tasten", tasten=keys)])
    assert result.get("grund") == "not_allowed"
    assert not fake.calls


@pytest.mark.parametrize("keys", ["tab", "umschalt+tab", "esc"])
def test_a_password_field_can_be_left(fake: PilotFake, keys: str) -> None:
    fake.focus = fake.items[5]
    step = Schritt(aktion="tasten", tasten=keys)
    assert server.pilot_steps_data("Notiz", [step])["ok"] is True


@pytest.mark.parametrize("text", [" ", "zwei Wörter", "Hallo\n"])
def test_typing_a_space_does_not_press_the_focused_button(fake: PilotFake, text: str) -> None:
    fake.focus = fake.items[2]  # "Jetzt kaufen"
    step = [Schritt(aktion="tippen", text=text)]
    assert server.run_steps_data("Notiz", step).get("grund") == "not_allowed"
    fake.focus = fake.items[1]  # "Senden"
    assert server.pilot_steps_data("Notiz", step).get("grund") == "needs_confirmation"
    assert not fake.calls


def test_other_devices_never_learn_a_title_that_just_changed(
    fake: PilotFake, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Zwischen Prüfen und Tippen wechselt der Titel: die Meldung nennt den gefundenen."""
    judge = server._judge  # pyright: ignore[reportPrivateUsage]

    def then_renamed(window: Window, schritte: list[Schritt]) -> tuple[str, str] | None:
        found = judge(window, schritte)
        fake.wins[1] = Window(2, "Editor - Neu", "notepad.exe")
        return found

    monkeypatch.setattr(server, "_judge", then_renamed)
    steps = [Schritt(aktion="klick", element="Speichern")]
    result = server.pilot_steps_data("Editor", steps)
    assert result["grund"] == "not_found" and "Notiz.txt" in result["fehler"]  # hier wie bisher
    guard_token = current_guard.set(RequestGuard(fern=True))
    try:
        cfg = McpServerConfig(
            command="python", tools={"pilot_steps": RiskClass.WRITE_LOCAL}, eingabe=True
        )
        hub = McpHub({"input": cfg}, AuditLog(tmp_path / "audit.db"), "t")
        afar = hub._seen("input", "pilot_steps", result)  # pyright: ignore[reportPrivateUsage]
    finally:
        current_guard.reset(guard_token)
    assert "Notiz.txt" not in str(afar) and afar["fehler"]
