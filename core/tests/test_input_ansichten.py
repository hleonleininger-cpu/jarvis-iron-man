"""Pilot über mehrere Ansichten (M17.6): nach den Schritten sagt er selbst, was neu im Fenster ist.
So reicht eine Modellrunde je Ansicht, und die lange Liste kommt nur einmal in den Kontext."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from mcp_servers.input import server
from mcp_servers.input.adapter import Button, Control, InputError, Window
from mcp_servers.input.server import Schritt
from tests.test_input_pilot import PilotFake


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PilotFake]:
    device = PilotFake()
    device.items = [
        Control("Datei", "Menü", 120, 60),
        Control("Weiter", "Schaltfläche", 200, 100),
        Control("Nachricht", "Feld", 300, 300),
    ]
    monkeypatch.setattr(server, "adapter", lambda: device)
    monkeypatch.setattr(server, "STEP_PAUSE", 0.0)
    monkeypatch.setattr(server, "SETTLE_SECONDS", 0.0, raising=False)
    server.configure(marker=tmp_path / "not-aus")
    yield device
    server.configure()


def _click(element: str) -> Schritt:
    return Schritt(aktion="klick", element=element)


def _after_click(fake: PilotFake, items: list[Control], front: Window | None = None) -> None:
    """Nach dem Klick zeigt das Fenster andere Elemente, oder ein anderes Fenster ist vorne."""
    plain = fake.click

    def click(x: int, y: int, button: Button, double: bool) -> None:
        plain(x, y, button, double)
        fake.items = items
        if front is not None:
            fake.wins = [front, *fake.wins]
            fake.front = front.handle

    fake.click = click


def test_after_the_steps_only_what_is_new_comes_back(fake: PilotFake) -> None:
    server.read_controls_data("Notiz")
    menu = [Control("Speichern unter", "Menü", 130, 90), Control("Drucken", "Menü", 130, 110)]
    _after_click(fake, [fake.items[0], *menu, fake.items[2]])
    result = server.pilot_steps_data("Notiz", [_click("Datei")])
    assert result["ok"] is True
    assert result["neu"] == ["4 Menü Speichern unter", "5 Menü Drucken"]
    assert result["verschwunden"] == 1
    assert "Fremdinhalt" in result["quelle"]


def test_old_and_new_numbers_work_without_reading_again(fake: PilotFake) -> None:
    server.read_controls_data("Notiz")
    _after_click(fake, [fake.items[0], fake.items[2], Control("Drucken", "Menü", 130, 110)])
    assert server.pilot_steps_data("Notiz", [_click("1")])["neu"] == ["4 Menü Drucken"]
    fake.calls.clear()
    assert server.pilot_steps_data("Notiz", [_click("4"), _click("3")])["ok"] is True
    assert [call[1:3] for call in fake.calls] == [(130, 110), (300, 300)]
    assert server.pilot_steps_data("Notiz", [_click("2")])["grund"] == "not_found"


def test_a_vanished_number_never_slides_to_its_neighbour(fake: PilotFake) -> None:
    """Drei gleiche Knöpfe, der mittlere fällt weg, der dritte rückt fast an seine Stelle."""
    fake.items = [Control("Öffnen", "Schaltfläche", 200, y) for y in (100, 140, 180)]
    server.read_controls_data("Notiz")
    _after_click(fake, [fake.items[0], Control("Öffnen", "Schaltfläche", 200, 170)])
    result = server.pilot_steps_data("Notiz", [_click("1")])
    assert result["neu"] == ["4 Schaltfläche Öffnen", "5 Schaltfläche Öffnen"]
    fake.calls.clear()
    for old in "123":
        assert server.pilot_steps_data("Notiz", [_click(old)])["grund"] == "not_found"
    assert fake.calls == []
    assert server.pilot_steps_data("Notiz", [_click("5")])["ok"] is True
    assert fake.calls[0][1:3] == (200, 170)


def test_a_list_moved_by_one_row_gets_new_numbers(fake: PilotFake) -> None:
    """Nach dem Blättern sitzt an derselben Stelle ein gleichnamiger Knopf einer anderen Zeile."""

    def rows(*names: str) -> list[Control]:
        return [
            control
            for n, name in enumerate(names)
            for control in (
                Control(name, "Text", 100, 100 + 40 * n),
                Control("Löse", "Schaltfläche", 300, 100 + 40 * n),
            )
        ]

    more = Control("Mehr", "Schaltfläche", 200, 500)
    fake.items = [*rows("Anna", "Ben"), more]
    server.read_controls_data("Notiz")
    _after_click(fake, [*rows("Ben", "Cleo"), more])
    result = server.pilot_steps_data("Notiz", [_click("Mehr")])
    assert result["neu"] == ["6 Schaltfläche Löse", "7 Text Cleo", "8 Schaltfläche Löse"]
    assert server.pilot_steps_data("Notiz", [_click("4")])["grund"] == "not_found"


def test_an_added_menu_keeps_equal_names(fake: PilotFake) -> None:
    fake.items = [Control("Öffnen", "Schaltfläche", 200, y) for y in (100, 140)]
    server.read_controls_data("Notiz")
    _after_click(fake, [*fake.items, Control("Drucken", "Menü", 130, 110)])
    assert server.pilot_steps_data("Notiz", [_click("1")])["neu"] == ["3 Menü Drucken"]
    fake.calls.clear()
    assert server.pilot_steps_data("Notiz", [_click("2")])["ok"] is True
    assert fake.calls[0][1:3] == (200, 140)


def test_a_page_that_turns_into_mail_while_reading_is_not_quoted(fake: PilotFake) -> None:
    plain = fake.controls

    def controls(window: int) -> list[Control]:
        if fake.calls:  # nach dem Klick: der Titel ändert sich erst während des Lesens
            fake.wins[1] = Window(2, "Notiz - Posteingang - Gmail", "notepad.exe")
            return [Control("Geheimwort", "Text", 400, 400)]
        return plain(window)

    fake.controls = controls
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert result["ok"] is True and "Geheimwort" not in str(result) and "Gmail" not in str(result)


def test_a_dialog_of_the_same_program_is_the_next_view(fake: PilotFake) -> None:
    dialog = Window(9, "Speichern unter", "notepad.exe")
    _after_click(fake, [Control("Dateiname", "Feld", 400, 400)], dialog)
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert result["fenster"] == "Speichern unter" and result["neu"] == ["1 Feld Dateiname"]


@pytest.mark.parametrize(
    "other",
    [
        Window(9, "Posteingang", "outlook.exe"),  # drängt sich vor
        Window(9, "Neue Nachricht von Anna", "chat.exe"),
        Window(9, "JARVIS HUD", "notepad.exe"),  # gesperrt
        Window(9, "Mail an Anna", "notepad.exe"),  # kann eine Mail zeigen
    ],
)
def test_nothing_is_quoted_from_foreign_or_private_windows(fake: PilotFake, other: Window) -> None:
    _after_click(fake, [Control("Geheimwort", "Text", 400, 400)], other)
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert result["ok"] is True and "neu" not in result
    assert "Geheimwort" not in str(result) and "Anna" not in str(result)
    assert "read_controls" in result["weiter"]


def test_only_the_checked_window_is_read(fake: PilotFake) -> None:
    """Ein fremdes Fenster blitzt genau zwischen Prüfen und Lesen auf."""
    fake.wins.append(Window(9, "Neue Nachricht", "chat.exe"))
    asked: list[int] = []
    plain, read = fake.foreground, fake.controls

    def foreground() -> int:
        if not fake.calls:
            return plain()
        asked.append(1)
        return 9 if len(asked) == 2 else 2

    def controls(window: int) -> list[Control]:
        return [Control("Geheimwort", "Text", 1, 1)] if window == 9 else read(window)

    fake.foreground, fake.controls = foreground, controls
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert result["ok"] is True and "Geheimwort" not in str(result)


def test_a_mail_window_itself_is_not_quoted(fake: PilotFake) -> None:
    fake.wins.append(Window(8, "Entwurf - Outlook", "outlook.exe"))
    result = server.pilot_steps_data("Entwurf", [_click("Weiter")])
    assert result["ok"] is True and "neu" not in result


def test_a_long_view_is_shortened(fake: PilotFake) -> None:
    _after_click(fake, [Control(f"Eintrag {n}", "Eintrag", 200, n) for n in range(100)])
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert len(result["neu"]) == server.MAX_NEW
    assert "read_controls" in result["weiter"]


def test_an_unreadable_view_does_not_undo_the_success(
    fake: PilotFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_window: int) -> list[Control]:
        raise InputError("weg")

    plain = fake.click

    def click(x: int, y: int, button: Button, double: bool) -> None:
        plain(x, y, button, double)
        monkeypatch.setattr(fake, "controls", broken)

    fake.click = click
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert result["ok"] is True and "neu" not in result


def test_slow_steps_skip_the_view(fake: PilotFake, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sonst meldete der Hub eine Zeitüberschreitung, obwohl alles erledigt ist."""
    monkeypatch.setattr(server, "VIEW_BUDGET", -1.0, raising=False)
    result = server.pilot_steps_data("Notiz", [_click("Weiter")])
    assert result["ok"] is True and "neu" not in result


@pytest.mark.parametrize("element", ["1 Menü Datei", "1 Datei", "Menü Datei", " menü  datei "])
def test_the_whole_line_works_as_target(fake: PilotFake, element: str) -> None:
    """Das lokale Modell schreibt gern die ganze Zeile aus read_controls ab."""
    server.read_controls_data("Notiz")
    assert server.pilot_steps_data("Notiz", [_click(element)])["ok"] is True
    assert fake.calls[0][1:3] == (120, 60)


def test_a_copied_line_picks_exactly_its_number(fake: PilotFake) -> None:
    fake.items = [Control("Öffnen", "Schaltfläche", 200, y) for y in (100, 140)]
    server.read_controls_data("Notiz")
    assert server.pilot_steps_data("Notiz", [_click("2 Schaltfläche Öffnen")])["ok"] is True
    assert fake.calls[0][1:3] == (200, 140)


def test_a_real_name_wins_and_a_wrong_line_finds_nothing(fake: PilotFake) -> None:
    fake.items.append(Control("1 Menü Datei", "Link", 700, 60))
    server.read_controls_data("Notiz")
    assert server.pilot_steps_data("Notiz", [_click("1 Menü Datei")])["ok"] is True
    assert fake.calls[0][1:3] == (700, 60)
    fake.calls.clear()
    for wrong in ("2 Menü Datei", "9 Schaltfläche Weiter"):  # Nummer und Name passen nicht
        assert server.pilot_steps_data("Notiz", [_click(wrong)])["grund"] == "not_found"
    assert fake.calls == []


def test_a_copied_line_is_judged_like_its_name(fake: PilotFake) -> None:
    fake.items = [
        Control("Senden", "Schaltfläche", 200, 100),
        Control("Jetzt kaufen", "Schaltfläche", 300, 100),
    ]
    server.read_controls_data("Notiz")
    send = server.pilot_steps_data("Notiz", [_click("1 Schaltfläche Senden")])
    buy = server.pilot_steps_data("Notiz", [_click("2 Schaltfläche Jetzt kaufen")])
    assert (send["grund"], buy["grund"]) == ("needs_confirmation", "not_allowed")
    assert fake.calls == []
