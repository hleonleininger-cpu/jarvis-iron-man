"""J-027: "Satz merken" fragt Satz, Buch und Seite ab und speichert lokal. Kein Modell sieht den
Satz, er steht weder im Verlauf noch im Audit."""

import sqlite3
from collections.abc import AsyncIterator, Sequence
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, TextDelta, buchsaetze, build_service
from jarvis_core.agent.sessions import SessionStore
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from jarvis_voice.session import QUOTE_QUESTIONS
from mcp_servers.notes import server
from mcp_servers.notes.store import NoteStore

SENTENCE = "Astra, es irrt der Mensch, solang er strebt."


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> NoteStore:
    notes = NoteStore(tmp_path / "notizen.sqlite3")
    monkeypatch.setattr(server, "store", lambda: notes)
    return notes


# ------------------------------------------------------------------------------- Ablage
def test_the_same_sentence_in_the_same_book_is_kept_once(store: NoteStore) -> None:
    assert server.save_quote_data("Es irrt der Mensch.", "Faust", 12)["neu"] is True
    again = server.save_quote_data("es irrt, der Mensch", "faust!", 13)
    assert again["ok"] and again["neu"] is False
    assert (again["buch"], again["seite"]) == ("Faust", 12)
    assert server.save_quote_data("Es irrt der Mensch.", "Zitate", None)["neu"] is True
    assert server.list_data()["anzahl"] == 0  # nie unter den Notizen, die das Modell liest


def test_books_and_partial_names(store: NoteStore) -> None:
    server.save_quote_data("Zwei.", "Harry Potter 2", 30)
    server.save_quote_data("Später.", "Harry Potter 1", 90)
    server.save_quote_data("Früher.", "Harry Potter 1", 5)
    server.save_quote_data("Ohne Seite.", "harry potter 1", None)
    books = server.list_quote_books_data()
    assert books["buecher"] == [
        {"buch": "Harry Potter 1", "anzahl": 3},
        {"buch": "Harry Potter 2", "anzahl": 1},
    ]
    assert books["zuletzt"] == "Harry Potter 1"
    exact = server.find_quotes_data("harry potter 1")["saetze"]
    assert [q["text"] for q in exact] == ["Früher.", "Später.", "Ohne Seite."]
    assert len(server.find_quotes_data("Potter")["saetze"]) == 4
    assert server.find_quotes_data("Faust")["saetze"] == []


@pytest.mark.parametrize(
    ("text", "book", "page"),
    [(" ", "Faust", 1), ("...", "Faust", 1), ("Satz", "", 1), ("Satz", "Faust", 0),
     ("x" * 1001, "Faust", 1), ("Satz", "x" * 121, 1)],
)  # fmt: skip
def test_missing_or_impossible_details(store: NoteStore, text: str, book: str, page: int) -> None:
    result = server.save_quote_data(text, book, page)
    assert result["ok"] is False and result["fehler"]
    assert server.list_quote_books_data()["buecher"] == []


# ------------------------------------------------------------------------------- Sätze
@pytest.mark.parametrize(
    ("message", "kind", "text"),
    [
        ("Hey Jarvis, Satz merken", "merken", ""),
        ("Satz merken.", "merken", ""),
        ("Merk dir den Satz", "merken", ""),
        ("Merke dir bitte diesen Satz!", "merken", ""),
        ("Merk dir den Satz: Alles fließt.", "merken", "Alles fließt."),
        ("Neuen Buchsatz speichern", "merken", ""),
        ("Kannst du dir einen Satz merken?", "merken", ""),
        ("Ich möchte einen Satz merken", "merken", ""),
        ("Speichere den Satz", "merken", ""),
        ("Zeig mir meine Sätze", "buecher", ""),
        ("Aus welchen Büchern habe ich Sätze?", "buecher", ""),
        ("Sätze aus Faust", "vielleicht", "Faust"),
        ("Meine Sätze aus Faust", "zeigen", "Faust"),
        ("Buchsätze von Faust", "zeigen", "Faust"),
        ("Nenn mir Sätze von Goethe", "vielleicht", "Goethe"),
        ("Zeig mir die Sätze aus dem Buch Der Prozess!", "zeigen", "Der Prozess"),
        ("Welche Sätze habe ich aus Faust gespeichert?", "zeigen", "Faust"),
    ],
)
def test_commands(message: str, kind: str, text: str) -> None:
    assert buchsaetze.parse(message) == (kind, text)


@pytest.mark.parametrize(
    "message",
    ["Merk dir: Milch kaufen", "Was ist ein Satz?", "Schreib drei Sätze über Hunde",
     "Übersetze den Satz ins Englische", "Merk dir, dass ich Tee mag"],
)  # fmt: skip
def test_other_messages(message: str) -> None:
    assert buchsaetze.parse(message) is None


@pytest.mark.parametrize(
    ("said", "number"),
    [("12", 12), ("Seite 12.", 12), ("Auf Seite zwölf", 12), ("S. 140", 140),
     ("zweiundvierzig", 42), ("hundertdreiundzwanzig", 123), ("dreihundert", 300),
     ("Seite zweihundertfünf", 205), ("Seite null", None), ("0", None), ("keine Ahnung", None),
     ("12 oder 13", None)],
)  # fmt: skip
def test_page_numbers(said: str, number: int | None) -> None:
    assert buchsaetze.page_number(said) == number


@pytest.mark.parametrize(
    ("said", "title", "page"),
    [("Faust.", "Faust", None), ("Aus dem Buch „Der Prozess“", "Der Prozess", None),
     ("Aus dem Leben eines Taugenichts", "Aus dem Leben eines Taugenichts", None),
     ("Faust, Seite 12", "Faust", 12), ("1984", "1984", None),
     ("Das Buch der Lieder", "Das Buch der Lieder", None),
     ("Das Buch Hiob", "Das Buch Hiob", None), ("Aus aller Welt", "Aus aller Welt", None),
     ("Im Buch der Natur", "Im Buch der Natur", None), ("In dem Buch Momo", "Momo", None),
     ("Das Buch heißt Momo", "Momo", None), ("Buch: Momo", "Momo", None),
     ("Die unendliche Geschichte auf Seite 12", "Die unendliche Geschichte", 12),
     ("Momo auf der Seite zwölf", "Momo", 12), ("Auf Seite 12", "", 12)],
)  # fmt: skip
def test_book_titles(said: str, title: str, page: int | None) -> None:
    assert buchsaetze.book_title(said) == (title, page)


def test_an_old_round_does_not_swallow_the_next_question() -> None:
    now = [0.0]
    sessions = SessionStore(clock=lambda: now[0])
    sessions.set_quote("s", buchsaetze.Draft())
    now[0] = buchsaetze.ROUND_SECONDS - 1
    assert sessions.quote("s") is not None
    now[0] += 2
    assert sessions.quote("s") is None


# ------------------------------------------------------------------------------- Ablauf
class Talk:
    def __init__(self, tmp_path: Path, notes: bool = True) -> None:
        self.file = tmp_path / "notizen.sqlite3"
        self.seen: list[str] = []
        servers = {"notes": eval_servers(tmp_path / "w.jsonl", self.file)["notes"]} if notes else {}
        self.settings = Settings(data_dir=tmp_path / "data", mcp_servers=servers)

        async def model(messages: Sequence[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
            self.seen.append(repr(messages))
            yield "Modell"

        self.service: ChatService = build_service(
            self.settings,
            AuditLog(self.settings.audit_db_path),
            FunctionModel(stream_function=model),
            "test",
        )

    async def say(self, message: str, channel: str = "voice", local: bool = True) -> str:
        stream = self.service.stream(message, channel=channel, session_id="s", local=local)
        return "".join([e.text async for e in stream if isinstance(e, TextDelta)])

    def saved(self) -> list[tuple[str, str, int | None]]:
        with closing(sqlite3.connect(self.file)) as conn:
            return conn.execute("SELECT text, book, page FROM quotes ORDER BY id").fetchall()


@pytest.mark.anyio
async def test_the_whole_round(tmp_path: Path) -> None:
    talk = Talk(tmp_path)
    assert (await talk.say("Hey Jarvis, Satz merken")).startswith("Satz merken:")
    heard = await talk.say(SENTENCE)
    assert f"„{SENTENCE}“" in heard and "welchem Buch" in heard and "dasselbe" not in heard
    assert "welcher Seite" in await talk.say("Faust")
    assert "Seitenzahl" in await talk.say("weiter hinten")  # keine Zahl: klare Meldung
    assert await talk.say("Seite zwölf") == "Gespeichert: Faust, Seite 12."
    assert talk.saved() == [(SENTENCE, "Faust", 12)]

    # Zweiter Satz: das letzte Buch wird vorgeschlagen; derselbe Satz kommt nicht doppelt hinein.
    await talk.say("Satz merken")
    assert "Faust" in await talk.say(SENTENCE)
    await talk.say("Dasselbe Buch")
    assert "schon" in await talk.say("12")
    assert len(talk.saved()) == 1

    assert SENTENCE in await talk.say("Sätze aus Faust")
    assert "Faust: 1 Satz" in await talk.say("Meine Sätze")
    assert "keine Sätze" in await talk.say("Meine Sätze aus Momo")

    # Danach geht alles wieder normal ans Modell, und das hat den Satz nie gesehen.
    assert talk.seen == []
    assert await talk.say("Erzähl mir etwas über Wale") == "Modell"
    assert "irrt" not in "".join(talk.seen) and "Faust" not in "".join(talk.seen)
    audit = talk.settings.audit_db_path.read_bytes()
    assert b"irrt" not in audit and b"Faust" not in audit and b"save_quote" in audit


@pytest.mark.anyio
@pytest.mark.parametrize(
    "word",
    ["Abbrechen.", "Vergiss es", "Stopp", "Hey Jarvis, abbrechen", "Not-Aus", "Notaus!", "not aus"],
)
@pytest.mark.parametrize("before", [[], ["Alles fließt."], ["Alles fließt.", "Faust"]])
async def test_cancelling_at_every_step(tmp_path: Path, word: str, before: list[str]) -> None:
    talk = Talk(tmp_path)
    for message in ["Satz merken", *before, word]:
        said = await talk.say(message)
    assert said == buchsaetze.CANCELLED  # pyright: ignore[reportPossiblyUnboundVariable]
    assert await talk.say("Hallo du da, was denkst du?") == "Modell"
    assert not talk.file.exists() or talk.saved() == []


@pytest.mark.anyio
async def test_corrections_and_shortcuts(tmp_path: Path) -> None:
    talk = Talk(tmp_path)
    await talk.say("Merk dir den Satz: Alles fliegt.")
    assert "noch einmal" in await talk.say("Nochmal")  # falsch verstanden
    await talk.say("Alles fließt.")
    assert await talk.say("Fragmente, Seite 7") == "Gespeichert: Fragmente, Seite 7."
    await talk.say("Satz merken")
    await talk.say("Panta rhei.")
    assert "welchem Buch" in await talk.say("Nein")  # nicht das vorgeschlagene
    await talk.say("Andere Fragmente")
    assert await talk.say("ohne Seite") == "Gespeichert: Andere Fragmente, ohne Seite."
    assert [row[2] for row in talk.saved()] == [7, None]


@pytest.mark.anyio
async def test_too_long_and_empty_sentences_are_asked_again(tmp_path: Path) -> None:
    talk = Talk(tmp_path)
    await talk.say("Satz merken")
    assert "1000" in await talk.say("x" * 1001)
    assert (await talk.say("...")).startswith("Satz merken:")
    assert "welchem Buch" in await talk.say("Kurz.")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("channel", "local"), [("telegram", False), ("discord", False), ("api", False)]
)
async def test_only_at_the_own_device(tmp_path: Path, channel: str, local: bool) -> None:
    talk = Talk(tmp_path)
    for message in ("Satz merken", "Meine Sätze aus Faust"):
        assert await talk.say(message, channel, local) == buchsaetze.ONLY_HERE
    assert talk.service.sessions.quote("s") is None and talk.seen == []


@pytest.mark.anyio
async def test_without_the_notes_server(tmp_path: Path) -> None:
    talk = Talk(tmp_path, notes=False)
    assert await talk.say("Satz merken") == buchsaetze.UNAVAILABLE
    assert talk.service.sessions.quote("s") is None


@pytest.mark.anyio
async def test_the_emergency_stop_ends_the_round(tmp_path: Path) -> None:
    talk = Talk(tmp_path)
    await talk.say("Satz merken")
    talk.service.emergency_stop("voice")
    assert talk.service.sessions.quote("s") is None


@pytest.mark.anyio
async def test_a_failed_save_keeps_the_round(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    talk = Talk(tmp_path)
    for message in ("Satz merken", "Alles fließt.", "Fragmente"):
        await talk.say(message)

    async def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError

    with monkeypatch.context() as patch:
        patch.setattr(talk.service.hub, "call_internal", broken)
        assert "nicht gespeichert" in await talk.say("Seite 7")
    assert await talk.say("Seite 7") == "Gespeichert: Fragmente, Seite 7."


@pytest.mark.anyio
@pytest.mark.parametrize("asked", ["Was hast du gesagt?", "Astra, was hast du gesagt?"])
async def test_other_devices_never_hear_a_book_sentence_again(tmp_path: Path, asked: str) -> None:
    """HUD, Stimme und Handy teilen sich ein Gespräch: "Was hast du gesagt?" gab den Satz weiter."""
    talk = Talk(tmp_path)
    await talk.say("Satz merken")
    for message in (SENTENCE, "Faust, Seite 12", "Sätze aus Faust", "Astra, Sätze aus Faust"):
        await talk.say(message)
        again = await talk.say(asked, "api", local=False)
        assert "irrt" not in again and "Faust" not in again, message
        assert talk.service.sessions.history("s") == []
    await talk.say("Sätze aus Faust")
    assert SENTENCE in await talk.say("Was hast du gesagt?")  # am eigenen Gerät weiterhin
    assert "irrt" not in await talk.say("Was hast du gesagt?", "api", local=False)
    await talk.say("Wie spät ist es?")
    assert "Uhr" in await talk.say("Was hast du gesagt?", "api", local=False)


@pytest.mark.anyio
async def test_the_event_stream_carries_no_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    talk = Talk(tmp_path)
    events: list[str] = []

    def publish(*args: object, **fields: object) -> None:
        events.append(repr((args, fields)))

    monkeypatch.setattr(talk.service.status, "publish", publish)
    for message in ("Satz merken", SENTENCE, "Faust, Seite 12", "Sätze aus Faust"):
        await talk.say(message)
    assert events and "irrt" not in "".join(events) and "Faust" not in "".join(events)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "message",
    ["Nenn mir Sätze von Goethe", "Welche Sätze von Einstein", "Nenn mir alle Sätze aus dem Text"],
)
async def test_general_questions_about_sentences_go_to_the_model(
    tmp_path: Path, message: str
) -> None:
    talk = Talk(tmp_path)
    await talk.say("Merk dir den Satz: Alles fließt.")
    await talk.say("Gespräche mit Goethe im Kontext dem Text, Seite 3")
    assert await talk.say(message) == "Modell"
    assert await talk.say(message, "api", local=False) == "Modell"
    assert "fließt" not in "".join(talk.seen)


@pytest.mark.anyio
@pytest.mark.parametrize("before", [[], ["Alles fließt."], ["Alles fließt.", "Fragmente"]])
@pytest.mark.parametrize("message", ["Wie spät ist es?", "Stell einen Timer auf 5 Minuten"])
async def test_a_clear_command_leaves_the_round(
    tmp_path: Path, before: list[str], message: str
) -> None:
    """Im HUD endet die Runde nicht mit dem Zuhören: Aus dem Timer wurde ein Buchtitel."""
    talk = Talk(tmp_path)
    for said in ["Satz merken", *before]:
        await talk.say(said, "api")
    answer = await talk.say(message, "api")
    assert "Uhr" in answer or "Timer" in answer
    assert "Satz " not in answer and talk.service.sessions.quote("s") is None


@pytest.mark.parametrize(
    ("draft", "message", "leaves"),
    [
        (buchsaetze.Draft(text="A"), "Wie ist das Wetter?", True),
        (buchsaetze.Draft(text="A"), "Das Wetter", False),  # kann ein Titel sein
        (buchsaetze.Draft(text="A"), "Öffne das Fenster", False),
        (buchsaetze.Draft(text="A"), "/status", True),
        (buchsaetze.Draft(), "Öffne das Fenster", False),
        (buchsaetze.Draft(text="A", book="B"), "Öffne Spotify", True),
        (buchsaetze.Draft(text="A", book="B"), "Seite zwölf", False),
        (buchsaetze.Draft(text="A", book="B"), "Nochmal", False),
        (buchsaetze.Draft(text="A", book="B"), "Abbrechen", False),
    ],
)
def test_what_ends_a_round(draft: buchsaetze.Draft, message: str, leaves: bool) -> None:
    assert buchsaetze.leaves_round(draft, message) is leaves


def test_the_voice_client_ends_the_round(tmp_path: Path) -> None:
    app = create_app(Talk(tmp_path).settings, TestModel(call_tools=[]), "t")
    service = app.state.service
    service.sessions.set_quote("s", buchsaetze.Draft(text="Alles fließt."))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post("/v1/voice/event", json={"event": "quote_end"}).status_code == 200
    assert service.sessions.quote("s") is None


@pytest.mark.anyio
@pytest.mark.parametrize("start", ["Astra, Satz merken", "Astra, merk dir den Satz: Alles fließt."])
async def test_addressing_a_team_member_still_starts_a_round_the_voice_client_sees(
    tmp_path: Path, start: str
) -> None:
    talk = Talk(tmp_path)
    reply = await talk.say(start)
    # Daran erkennt der Sprachclient die Runde; sonst hört er nicht weiter zu und der Core
    # hält die nächste Frage für den Buchsatz.
    assert reply.startswith(QUOTE_QUESTIONS), reply
