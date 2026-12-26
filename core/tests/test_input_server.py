"""M4.7: Server `input` (Maus und Tastatur) mit Attrappe, und der Not-Aus mit echtem Prozess."""

import asyncio
import os
import sqlite3
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from jarvis_core.agent import ConfirmRequested, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.hardware import power
from jarvis_core.policy import RiskClass
from jarvis_core.status import StatusEvent
from mcp_servers.input import server
from mcp_servers.input.adapter import Button, Control, InputError, Unsupported, Window
from mcp_servers.input.server import Schritt

FAKE_INPUT = str(Path(__file__).parent / "fake_input_server.py")


class FakeInput:
    def __init__(self) -> None:
        self.wins = [
            Window(1, "JARVIS HUD", "jarvis-hud.exe"),
            Window(2, "Editor - Notiz.txt", "notepad.exe"),
            Window(3, "Bitwarden", "bitwarden.exe"),
            Window(4, "Downloads", "explorer.exe"),
            Window(5, "Editor - Brief.txt", "notepad.exe"),
        ]
        self.front = 1  # das HUD ist vorne (Master hat gerade bestätigt)
        self.mouse: tuple[int, int] = (500, 500)
        self.password = False
        self.calls: list[tuple[object, ...]] = []
        self.after_step: list[object] = []  # Aufrufe, die nach einem Schritt etwas ändern

    def windows(self) -> list[Window]:
        return self.wins

    def foreground(self) -> int:
        return self.front

    def activate(self, window: int) -> None:
        self.calls.append(("activate", window))
        self.front = window

    def rect(self, window: int) -> tuple[int, int, int, int]:
        del window
        return (100, 50, 900, 650)

    def cursor(self) -> tuple[int, int]:
        return self.mouse

    def _log(self, *call: object) -> None:
        self.calls.append(call)
        if self.after_step:
            change = self.after_step.pop(0)
            if callable(change):
                change()

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        self._log("click", x, y, button, double)

    def scroll(self, x: int, y: int, notches: int) -> None:
        self._log("scroll", x, y, notches)

    def type_text(self, text: str) -> None:
        self._log("type", text)

    def press(self, keys: list[int]) -> None:
        self._log("press", keys)

    def password_focused(self) -> bool:
        return self.password

    def controls(self, window: int) -> list[Control]:
        del window
        return []

    def focused(self) -> Control | None:
        return None

    def escape_down(self) -> bool:
        return False


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeInput:
    fake_input = FakeInput()
    monkeypatch.setattr(server, "adapter", lambda: fake_input)
    monkeypatch.setattr(server, "STEP_PAUSE", 0.0)
    server.configure(["Steuer"], tmp_path / "not-aus")
    return fake_input


STEPS = [
    Schritt(aktion="klick", x=10, y=20),
    Schritt(aktion="tippen", text="Hallo Master"),
    Schritt(aktion="tasten", tasten="Strg + S"),
    Schritt(aktion="scrollen", menge=-3),
]


def test_preview_in_words_without_coordinates_or_typed_text(fake: FakeInput) -> None:
    preview = server.preview_steps_data("brief", STEPS)
    text = preview["vorschau"]
    assert "„Editor - Brief.txt“" in text
    assert "1. Klick, 2. Text tippen (12 Zeichen), 3. Tasten Strg+S" in text
    assert "3-mal nach unten scrollen" in text
    assert "Hallo" not in text and "10" not in text and "20" not in text
    afar = preview["vorschau_fern"]  # für andere Geräte: nur, was verlangt wurde
    assert "„brief“" in afar and "Brief.txt" not in afar and "2. Text tippen" in afar
    assert preview["frage"] == "Diese 4 Schritte ausführen?"
    assert fake.calls == []  # die Vorschau tut nichts


def test_steps_run_relative_to_the_window_after_bringing_it_forward(fake: FakeInput) -> None:
    result = server.run_steps_data("Editor", STEPS)  # vorderstes passendes Fenster: Notiz
    assert result == {"ok": True, "erledigt": "4 Schritte ausgeführt.", "erledigte_schritte": 4}
    assert fake.calls == [
        ("activate", 2),
        ("click", 110, 70, "links", False),
        ("type", "Hallo Master"),
        ("press", [0x11, 0x53]),
        ("scroll", 500, 350, -3),  # ohne Stelle: Mitte des Fensters
    ]


@pytest.mark.parametrize(
    ("steps", "message"),
    [
        ([], "Keine Schritte"),
        ([Schritt(aktion="tasten", tasten="win+r")], "Windows-Taste"),
        ([Schritt(aktion="tasten", tasten="strg+hyper")], "Unbekannte Taste"),
        ([Schritt(aktion="klick", x=5)], "x und y fehlen"),
        ([Schritt(aktion="tippen", text="a\x1bb")], "Steuerzeichen"),
        ([Schritt(aktion="tippen", text="x" * 501)], "500 Zeichen"),
        ([Schritt(aktion="scrollen", menge=0)], "menge"),
        ([Schritt(aktion="tasten", tasten="enter")] * 11, "Höchstens 10 Schritte"),
    ],
)
def test_invalid_steps_are_refused_before_anything_happens(
    fake: FakeInput, steps: list[Schritt], message: str
) -> None:
    result = server.run_steps_data("Notiz", steps)
    assert result["grund"] == "invalid_input" and message in result["fehler"]
    assert fake.calls == []


@pytest.mark.parametrize("fenster", ["JARVIS", "Bitwarden", "Downloads"])
def test_blocked_windows_are_never_touched(fake: FakeInput, fenster: str) -> None:
    assert server.run_steps_data(fenster, STEPS)["grund"] == "not_allowed"
    assert server.preview_steps_data(fenster, STEPS)["grund"] == "not_allowed"
    assert fake.calls == []
    assert server.run_steps_data("Tabelle", STEPS)["grund"] == "not_found"


def _abort(
    fake: FakeInput, change: object, steps: list[Schritt] | None = None
) -> dict[str, object]:
    fake.after_step = [change]
    return server.run_steps_data("Notiz", steps or STEPS)


def test_emergency_stop_marker_stops_before_the_next_step(fake: FakeInput, tmp_path: Path) -> None:
    old = tmp_path / "not-aus"
    old.write_text("alt")
    os.utime(old, (time.time() - 60, time.time() - 60))  # ein früherer Not-Aus stört nicht
    result = _abort(fake, lambda: power.write_stop_marker(tmp_path / "not-aus"))
    assert result["fehler"] == "Abgebrochen vor Schritt 2 von 4: Not-Aus."
    assert result["erledigte_schritte"] == 1
    assert [c[0] for c in fake.calls] == ["activate", "click"]


def test_failsafe_corner_window_change_and_password_field(fake: FakeInput) -> None:
    def corner() -> None:
        fake.mouse = (1, 0)

    assert "linken oberen Ecke" in str(_abort(fake, corner)["fehler"])
    fake.mouse = (500, 500)

    def switch() -> None:
        fake.front = 5

    assert "anderes Fenster" in str(_abort(fake, switch)["fehler"])

    def bank() -> None:
        fake.wins[1] = Window(2, "Sparkasse - Editor - Notiz.txt", "notepad.exe")

    assert "Sperrliste" in str(_abort(fake, bank)["fehler"])
    fake.wins[1] = Window(2, "Editor - Notiz.txt", "notepad.exe")

    def password() -> None:
        fake.password = True

    assert "Passwortfeld" in str(_abort(fake, password)["fehler"])
    outside = [Schritt(aktion="klick", x=900, y=10)]
    assert "außerhalb" in str(server.run_steps_data("Notiz", outside)["fehler"])
    typed = [c for c in fake.calls if c[0] == "type"]
    assert typed == []  # nie in ein Passwortfeld getippt


def test_window_that_cannot_be_brought_forward_gets_nothing(
    fake: FakeInput, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stuck(window: int) -> None:
        del window

    monkeypatch.setattr(fake, "activate", stuck)
    result = server.run_steps_data("Notiz", STEPS)
    assert result["grund"] == "os_error" and fake.calls == []


def test_other_systems_say_windows_only(fake: FakeInput, monkeypatch: pytest.MonkeyPatch) -> None:
    del fake
    with pytest.raises(InputError, match="Windows"):
        Unsupported().cursor()
    monkeypatch.setattr(server, "adapter", Unsupported)
    assert server.run_steps_data("Notiz", STEPS)["grund"] == "os_error"


# ------------------------------------------------- über Core und Policy, echter Prozess
def _input_settings(tmp_path: Path) -> Settings:
    cfg = McpServerConfig(
        command="python",
        args=[FAKE_INPUT, str(tmp_path / "steps.log"), str(tmp_path / "not-aus")],
        tools={"run_steps": RiskClass.IRREVERSIBLE},
        previews={"run_steps": "preview_run_steps"},
        eingabe=True,
    )
    return Settings(data_dir=tmp_path / "data", mcp_servers={"input": cfg})


def _ten_steps_model() -> FunctionModel:
    args = (
        '{"fenster": "Notiz", "schritte": ['
        + ",".join(['{"aktion": "tasten", "tasten": "unten"}'] * 10)
        + "]}"
    )

    async def stream(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        del info
        if len(messages) == 1:
            yield {0: DeltaToolCall(name="run_steps", json_args=args)}
        else:
            yield "fertig"

    return FunctionModel(stream_function=stream)


@pytest.mark.anyio
async def test_emergency_stop_after_step_three_stops_the_real_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(power, "STOP_MARKER", tmp_path / "not-aus")
    settings = _input_settings(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), _ten_steps_model(), "t")
    log = tmp_path / "steps.log"
    previews: list[str] = []
    with service.status.listen() as queue:

        async def run() -> None:
            async for event in service.stream("Scroll runter", channel="cli"):
                if isinstance(event, ConfirmRequested):
                    previews.append(event.preview)
                    service.broker.resolve(event.id, True)

        task = asyncio.create_task(run())
        for _ in range(200):
            if log.exists() and len(log.read_text().splitlines()) >= 3:
                break
            await asyncio.sleep(0.05)
        service.emergency_stop("cli")
        await asyncio.wait_for(task, 10)
        await asyncio.sleep(1.0)  # ein weiterlaufender Prozess hätte jetzt weitere Schritte
        events: list[StatusEvent] = []
        while not queue.empty():
            events.append(queue.get_nowait())
    steps = len(log.read_text().splitlines())
    assert 3 <= steps <= 4  # der laufende Schritt darf zu Ende gehen, danach keiner mehr
    assert (tmp_path / "not-aus").exists()
    assert "10. Tasten Unten" in previews[0]
    active = [e.data["on"] for e in events if e.kind == "input_active"]
    assert active == [True, False]  # Rahmen im HUD an und wieder aus
    with sqlite3.connect(settings.audit_db_path) as conn:
        rows = conn.execute("SELECT tool, decision FROM audit WHERE tool IS NOT NULL").fetchall()
    assert ("run_steps", "CONFIRM") in rows and ("emergency_stop", "ALLOW") in rows
