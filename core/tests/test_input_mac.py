"""Pilot am Mac (M17.7): dieselben Regeln wie am PC, dazu Cmd-Kürzel, Mac-Programme und der
Mac-Adapter. Die Systemschnittstelle ist eine Attrappe; es bewegt sich keine Maus."""

import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mcp_servers.input import mac, pilot, server
from mcp_servers.input.adapter import Button, Control, InputError, Window
from mcp_servers.input.server import CMD, Schritt


class MacFake:
    """Attrappe für die Regeln im Server; `mac` wie beim echten Mac-Adapter."""

    mac = True

    def __init__(self) -> None:
        self.wins = [Window(2, "Notiz.txt – TextEdit", "TextEdit")]
        self.front = 2
        self.focus: Control | None = None
        self.calls: list[tuple[object, ...]] = []
        self.items = [Control("Eingabefeld", "Feld", 300, 300)]

    def windows(self) -> list[Window]:
        return self.wins

    def foreground(self) -> int:
        return self.front

    def activate(self, window: int) -> None:
        self.front = window

    def rect(self, window: int) -> tuple[int, int, int, int]:
        return (100, 50, 900, 650)

    def cursor(self) -> tuple[int, int]:
        return (500, 500)

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        self.calls.append(("click", x, y))

    def scroll(self, x: int, y: int, notches: int) -> None:
        self.calls.append(("scroll", notches))

    def type_text(self, text: str) -> None:
        self.calls.append(("type", text))

    def press(self, keys: list[int]) -> None:
        self.calls.append(("press", keys))

    def password_focused(self) -> bool:
        return False

    def controls(self, window: int) -> list[Control]:
        return list(self.items)

    def focused(self) -> Control | None:
        return self.focus

    def escape_down(self) -> bool:
        return False


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MacFake]:
    device = MacFake()
    server.configure(marker=tmp_path / "not-aus", flow_dir=tmp_path / "ablaeufe")
    monkeypatch.setattr(server, "_adapter", device)
    monkeypatch.setattr(server, "STEP_PAUSE", 0)
    yield device
    server.configure()


def keys(combo: str) -> list[Schritt]:
    return [Schritt(aktion="tasten", tasten=combo)]


def test_cmd_exists_only_on_the_mac() -> None:
    assert server.parse_keys("cmd+s", mac=True) == [CMD, 0x53]
    assert server.parse_keys("Befehl + S", mac=True) == [CMD, 0x53]
    assert isinstance(server.parse_keys("cmd+s"), str)


@pytest.mark.parametrize(
    "combo",
    [
        "cmd+space",
        "befehl+leertaste",
        "cmd+alt+space",
        "cmd+tab",
        "cmd+shift+tab",
        "cmd+alt+esc",
        "ctrl+up",
        "strg+links",
        "cmd+strg+q",
        "cmd+shift+q",
    ],
)
def test_system_shortcuts_are_never_pressed(fake: MacFake, combo: str) -> None:
    assert server.run_steps_data("TextEdit", keys(combo))["ok"] is False
    assert fake.calls == []


@pytest.mark.parametrize(
    "combo",
    ["cmd+q", "cmd+w", "w+cmd", "cmd+enter", "cmd+rück", "shift+cmd+rück", "cmd+shift+d"],
)
def test_risky_mac_shortcuts_need_masters_yes(fake: MacFake, combo: str) -> None:
    result = server.pilot_steps_data("TextEdit", keys(combo))
    assert result["grund"] == "needs_confirmation" and fake.calls == []


def test_saving_is_free(fake: MacFake) -> None:
    assert server.pilot_steps_data("TextEdit", keys("cmd+s"))["ok"] is True
    assert fake.calls == [("press", [CMD, 0x53])]


def test_backspace_deletes_entries_outside_a_text_field(fake: MacFake) -> None:
    assert server.pilot_steps_data("TextEdit", keys("rück"))["grund"] == "needs_confirmation"
    fake.focus = Control("Eingabefeld", "Feld", 300, 300)
    assert server.pilot_steps_data("TextEdit", keys("rück"))["ok"] is True


def test_an_old_esc_watch_ends_and_never_fetches_the_real_devices(
    fake: MacFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Am 24.12. am PC gesehen: Der Wächter eines früheren Tests holte sich die echte Steuerung, und
    der nächste Test hatte Masters Maus und Tastatur statt der Attrappe."""
    fetched: list[bool] = []

    def real() -> MacFake:
        fetched.append(True)
        return MacFake()

    monkeypatch.setattr(server, "default_adapter", real)
    fake.focus = Control("Eingabefeld", "Feld", 300, 300)
    assert server.pilot_steps_data("TextEdit", keys("rück"))["ok"] is True
    watching = [t for t in threading.enumerate() if t.name == "pilot-esc"]
    assert watching
    server.configure()
    monkeypatch.setattr(server, "_adapter", None)
    for thread in watching:
        thread.join(2)
    assert fetched == [] and not any(t.is_alive() for t in watching)


@pytest.mark.parametrize("combo", ["Strg+Umschalt+W", "Umschalt+Entf", "W+Strg", "Strg+Shift+W"])
def test_risky_windows_shortcuts_ask_in_every_spelling(combo: str) -> None:
    assert pilot.judge_keys(combo, None) == "frage"


@pytest.mark.parametrize("name", ["In den Papierkorb legen", "Move to Trash", "Nicht sichern"])
def test_mac_button_words_need_masters_yes(name: str) -> None:
    assert pilot.judge_click(Control(name, "Schaltfläche", 1, 1)) == "frage"


@pytest.mark.parametrize(
    "app",
    [
        "Terminal",
        "iTerm2",
        "Finder",
        "System Settings",
        "Keychain Access",
        "Passwords",
        "Script Editor",
        "Visual Studio Code",
        "Claude",
        "SecurityAgent",
        "UserNotificationCenter",
    ],
)
def test_apps_that_run_commands_or_grant_rights_are_blocked(fake: MacFake, app: str) -> None:
    fake.wins = [Window(2, f"Fenster – {app}", app)]
    assert server.read_controls_data("Fenster")["grund"] == "not_allowed"


def test_on_the_pc_the_mac_names_block_nothing(fake: MacFake) -> None:
    fake.mac = False
    fake.wins = [Window(2, "main.py - Code", "Code.exe")]
    assert server.read_controls_data("main.py")["ok"] is True


@pytest.mark.parametrize("app", ["Mail", "Messages"])
def test_mail_and_messages_stay_with_the_local_model(app: str) -> None:
    assert pilot.is_private(Window(1, f"Eingang – {app}", app)) is True


# ------------------------------------------------------------------ Mac-Adapter
def control(**attrs: Any) -> Control | None:
    base: dict[str, Any] = {"role": "AXButton", "frame": (10, 20, 30, 40)}
    return mac.control_from(**{**base, **attrs})


def test_controls_get_the_kinds_the_rules_expect() -> None:
    assert control(title="Speichern") == Control("Speichern", "Schaltfläche", 25, 40)
    assert control(description="Senden") == Control("Senden", "Schaltfläche", 25, 40)
    assert control(role="AXStaticText", value="Name:").kind == "Text"  # type: ignore[union-attr]
    assert control(role="AXLink", title="Mehr").kind == "Link"  # type: ignore[union-attr]
    assert control(role="AXGroup", title="Gruppe") is None
    assert control(title="") is None
    assert control(title="Weg", frame=(10, 20, 0, 40)) is None
    assert control(title="Draußen", frame=(2000, 20, 30, 40), area=(0, 0, 800, 600)) is None


def test_password_fields_are_marked_and_field_content_is_never_the_name() -> None:
    secret = control(role="AXTextField", subrole="AXSecureTextField", value="hunter2")
    assert secret is not None and secret.password and secret.kind == "Feld"
    assert secret.name == "Eingabefeld"
    plain = control(role="AXTextArea", value="mein Tagebuch")
    assert plain == Control("Eingabefeld", "Feld", 25, 40)


def test_search_fields_are_recognisable() -> None:
    bare = control(role="AXTextField", subrole="AXSearchField")
    named = control(role="AXTextField", subrole="AXSearchField", description="Kontakte")
    assert pilot.is_search_field(bare) and pilot.is_search_field(named)


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/System/Applications/TextEdit.app/Contents/MacOS/TextEdit", "TextEdit"),
        (
            "/Applications/Visual Studio Code.app/Contents/Frameworks/Code Helper.app/"
            "Contents/MacOS/Code Helper",
            "Visual Studio Code",
        ),
        ("/usr/local/bin/python3", "python3"),
        ("", ""),
    ],
)
def test_the_program_is_named_after_its_app(path: str, name: str) -> None:
    assert mac.app_name(path) == name


def test_titles_name_the_app_so_master_can_say_it() -> None:
    assert mac.window_title("TextEdit", "Notiz.txt") == "Notiz.txt – TextEdit"
    assert mac.window_title("TextEdit", "") == "TextEdit"
    assert mac.window_title("Safari", "Safari – Start") == "Safari – Start"


def test_windows_key_codes_become_mac_key_codes_for_the_active_layout() -> None:
    german = {"z": 16, "s": 1}
    assert mac.mac_key(0x5A, german) == 16  # Z liegt auf der deutschen Tastatur woanders
    assert mac.mac_key(0x0D, german) == 36
    assert mac.mac_key(CMD, german) == 55
    with pytest.raises(InputError):
        mac.mac_key(0x51, german)


class Node:
    def __init__(self, role: str, children: "list[Node] | None" = None, **attrs: Any) -> None:
        self.attrs: dict[str, Any] = {"AXRole": role, "AXChildren": children or [], **attrs}


class ApiFake:
    """Attrappe der Systemschnittstelle: ein TextEdit-Fenster vor einem Safari-Fenster."""

    def __init__(self) -> None:
        self.allowed = True
        self.is_locked = False
        self.elsewhere: list[tuple[int, int, tuple[int, int, int, int], str]] = []
        self.events: list[tuple[object, ...]] = []
        self.on_top = 10  # Prozess, dem das Element an der Klickstelle gehört
        self.secure = False
        button = Node("AXButton", AXTitle="Sichern", AXPosition=(120, 80), AXSize=(60, 20))
        area = Node("AXTextArea", AXPosition=(100, 120), AXSize=(700, 400))
        self.text = Node(
            "AXWindow",
            [button, Node("AXScrollArea", [area])],
            AXTitle="Notiz.txt",
            AXPosition=(100, 50),
            AXSize=(800, 600),
        )
        web = Node("AXWindow", AXTitle="Start", AXPosition=(0, 0), AXSize=(500, 500))
        self.apps = {
            10: Node("AXApplication", AXWindows=[self.text], AXFocusedWindow=self.text),
            20: Node("AXApplication", AXWindows=[web], AXFocusedWindow=web),
        }

    def trusted(self) -> bool:
        return self.allowed

    def locked(self) -> bool:
        return self.is_locked

    def cg_windows(
        self, everywhere: bool = False
    ) -> list[tuple[int, int, tuple[int, int, int, int], str]]:
        shown = [(7, 10, (100, 50, 900, 650), ""), (8, 20, (0, 0, 500, 500), "")]
        return shown + (self.elsewhere if everywhere else [])

    def app_path(self, pid: int) -> str:
        name = {10: "TextEdit", 20: "Safari", 30: "Notizen"}[pid]
        return f"/Applications/{name}.app/Contents/MacOS/{name}"

    def app(self, pid: int) -> Node:
        return self.apps[pid]

    def attr(self, element: Node, name: str) -> Any:
        return element.attrs.get(name)

    def set_attr(self, element: Node, name: str, value: bool) -> None:
        self.events.append(("set", name))

    def perform(self, element: Node, action: str) -> None:
        self.events.append(("do", action))

    def focused_app_pid(self) -> int | None:
        return 10

    def window_pid_at(self, x: int, y: int) -> int | None:
        return self.on_top

    def cursor(self) -> tuple[int, int]:
        return (400, 300)

    def post_mouse(self, kind: str, x: int, y: int, count: int = 1) -> None:
        self.events.append((kind, x, y, count))

    def post_scroll(self, notches: int) -> None:
        self.events.append(("wheel", notches))

    def post_key(self, code: int, down: bool, flags: int = 0) -> None:
        self.events.append(("key", code, down, flags))

    def post_char(self, char: str) -> None:
        self.events.append(("char", char))

    def key_down(self, code: int) -> bool:
        return code == 53

    def layout(self) -> dict[str, int]:
        return {"s": 1}

    def secure_input(self) -> bool:
        return self.secure


def test_windows_are_listed_front_first_with_app_names() -> None:
    device = mac.MacInput(ApiFake())
    assert device.windows() == [
        Window(7, "Notiz.txt – TextEdit", "TextEdit"),
        Window(8, "Start – Safari", "Safari"),
    ]
    assert device.foreground() == 7
    assert device.rect(7) == (100, 50, 900, 650)


def test_without_the_accessibility_permission_it_says_what_to_do() -> None:
    api = ApiFake()
    api.allowed = False
    with pytest.raises(InputError, match="Bedienungshilfen"):
        mac.MacInput(api).windows()
    assert api.events == []


def test_a_locked_mac_is_named_as_the_reason() -> None:
    """Gesperrt meldet macOS kein Fenster: ohne diese Prüfung hieße es "TextEdit ist nicht offen"."""
    api = ApiFake()
    api.is_locked = True
    device = mac.MacInput(api)
    for attempt in (device.windows, lambda: device.type_text("Hallo"), lambda: device.press([65])):
        with pytest.raises(InputError, match="Bildschirm ist gesperrt"):
            attempt()
    assert api.events == []


@pytest.mark.skipif(sys.platform != "darwin", reason="nur am Mac")
def test_the_real_mac_says_whether_it_is_locked() -> None:
    from mcp_servers.input.macapi import MacApi

    script = """
ObjC.import('CoreGraphics');
const now = ObjC.deepUnwrap(ObjC.castRefToObject($.CGSessionCopyCurrentDictionary()));
String(Boolean(now && now.CGSSessionScreenIsLocked))"""
    seen = subprocess.run(
        ["/usr/bin/osascript", "-l", "JavaScript", "-e", script],
        capture_output=True, text=True, timeout=20, check=True,
    ).stdout.strip()  # fmt: skip
    assert MacApi().locked() is (seen == "true")


def test_windows_on_another_space_or_in_the_dock_are_found_and_fetched() -> None:
    """Hinter dem HUD im Vollbild meldet macOS die Fenster der anderen Schreibtische nicht."""
    api = ApiFake()
    kept = Node("AXWindow", AXTitle="Einkauf", AXMinimized=True)
    api.apps[30] = Node("AXApplication", AXWindows=[kept])
    api.elsewhere = [
        (9, 30, (0, 0, 800, 600), ""),
        (11, 30, (0, 0, 700, 500), ""),  # dieselbe App zählt einmal
        (12, 20, (0, 0, 60, 20), ""),  # kleine Hilfsfenster zählen nicht
    ]
    device = mac.MacInput(api)
    assert device.hidden() == [Window(30, "Notizen", "Notizen")]
    assert "Notizen" not in [w.exe for w in device.windows()]
    assert api.events == []  # Nachsehen holt nichts nach vorne
    device.fetch(30)
    assert api.events == [("set", "AXFrontmost"), ("set", "AXMinimized")]


def test_controls_of_the_window_are_read_without_their_content() -> None:
    device = mac.MacInput(ApiFake())
    device.windows()
    assert device.controls(7) == [
        Control("Sichern", "Schaltfläche", 150, 90),
        Control("Eingabefeld", "Feld", 450, 320),
    ]


def test_clicking_hits_only_the_window_that_was_brought_forward() -> None:
    api = ApiFake()
    device = mac.MacInput(api)
    device.windows()
    device.activate(7)
    assert ("do", "AXRaise") in api.events
    api.events.clear()
    device.click(150, 90, "links", False)
    assert api.events == [
        ("move", 150, 90, 1),
        ("left_down", 150, 90, 1),
        ("left_up", 150, 90, 1),
    ]
    api.events.clear()
    api.on_top = 99  # zum Beispiel eine Systemabfrage davor
    with pytest.raises(InputError, match="liegt etwas anderes"):
        device.click(150, 90, "links", False)
    with pytest.raises(InputError):
        device.scroll(150, 90, -3)
    assert api.events == []


def test_nothing_is_clicked_before_a_window_was_brought_forward() -> None:
    api = ApiFake()
    with pytest.raises(InputError):
        mac.MacInput(api).click(150, 90, "links", False)
    assert api.events == []


def test_typing_and_shortcuts() -> None:
    api = ApiFake()
    device = mac.MacInput(api)
    device.windows()
    device.activate(7)
    api.events.clear()
    device.type_text("a\nß")
    assert api.events == [
        ("char", "a"),
        ("key", 36, True, 0),
        ("key", 36, False, 0),
        ("char", "ß"),
    ]
    api.events.clear()
    device.press([CMD, 0x53])
    command = mac.MODIFIER_FLAGS[55]
    assert api.events == [
        ("key", 55, True, command),
        ("key", 1, True, command),
        ("key", 1, False, command),
        ("key", 55, False, 0),
    ]
    assert device.escape_down() is True


def test_keys_go_only_to_the_app_that_was_brought_forward() -> None:
    """Zwischen der Prüfung und dem Tippen kann eine andere App nach vorne kommen."""

    class Switching(ApiFake):
        front: int | None = 10
        leaves = False  # nach dem ersten Zeichen kommt Safari nach vorne

        def focused_app_pid(self) -> int | None:
            return self.front

        def post_char(self, char: str) -> None:
            super().post_char(char)
            self.front = 20 if self.leaves else self.front

    api = Switching()
    device = mac.MacInput(api)
    with pytest.raises(InputError):  # noch kein Fenster nach vorne geholt
        device.type_text("a")
    device.windows()
    device.activate(7)
    for front in (20, None):
        api.front = front
        api.events.clear()
        with pytest.raises(InputError, match="nichts getippt"):
            device.type_text("a")
        with pytest.raises(InputError, match="nichts getippt"):
            device.press([CMD, 0x53])
        assert api.events == []
    for text in ("ab", "a"):  # mittendrin und nach dem letzten Zeichen
        api.front, api.leaves = 10, True
        api.events.clear()
        with pytest.raises(InputError, match="vielleicht nicht ganz angekommen"):
            device.type_text(text)
        assert api.events == [("char", "a")]  # der Rest geht nicht an Safari


def test_the_field_is_known_even_if_macos_does_not_name_the_front_app() -> None:
    """Gemessen am 24.12.: die systemweite Frage scheitert dauerhaft (Fehler -25204), die App
    selbst antwortet. Ohne das Feld sähen die Regeln für Bezahl- und Mailfelder nichts."""

    class Silent(ApiFake):
        def focused_app_pid(self) -> int | None:
            return None

    api = Silent()
    device = mac.MacInput(api)
    assert device.focused() is None  # keine App sagt, dass sie vorne ist: nicht raten
    field = Node("AXTextField", AXDescription="Kartennummer", AXPosition=(9, 9), AXSize=(80, 20))
    api.apps[20].attrs.update(AXFrontmost=True, AXFocusedUIElement=field)
    found = device.focused()
    assert found is not None and "Kartennummer" in found.name
    assert device.foreground() == 8  # das Fenster von Safari, nicht einfach das oberste
    field.attrs["AXSubrole"] = "AXSecureTextField"
    assert device.password_focused()


def test_secure_input_counts_as_a_password_field() -> None:
    api = ApiFake()
    device = mac.MacInput(api)
    assert device.password_focused() is False
    api.secure = True
    assert device.password_focused() is True
