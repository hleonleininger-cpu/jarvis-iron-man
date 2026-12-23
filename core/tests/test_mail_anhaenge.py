"""M17.16: Mails durchsuchen und Anhänge lesen, gegen die IMAP-Attrappe. Nur im Speicher."""

from collections.abc import Iterator
from email.message import EmailMessage

import pytest

from mcp_servers.doubles.mail import Store, make_double_client
from mcp_servers.mail import client as mail_client
from mcp_servers.mail import server
from tests.web_samples import make_pdf


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    client, box = make_double_client()
    monkeypatch.setattr(server, "make_client", lambda: client)
    yield box


def _with_files(store: Store, padding: int = 0) -> str:
    msg = EmailMessage()
    msg["From"], msg["To"] = "Vermieter <v@beispiel.example>", "ich@beispiel.example"
    msg["Subject"] = "Nebenkosten 2026"
    msg.set_content("Anbei die Abrechnung." + "x" * padding)
    msg.add_attachment(
        make_pdf(["Nachzahlung 84 Euro bis 15.01."]),
        maintype="application", subtype="pdf", filename="abrechnung.pdf",
    )  # fmt: skip
    msg.add_attachment("Zähler;4711\n", subtype="csv", filename="zaehler.csv")
    msg.add_attachment(b"MZ", maintype="application", subtype="x", filename="setup.exe")
    return f"INBOX:{store.add('INBOX', msg.as_bytes())}"


def test_search_finds_the_mail_and_counts_as_mail_content(store: Store) -> None:
    mail_id = _with_files(store)
    found = server.search_mails_data("nebenkosten", 10)
    assert [mail["id"] for mail in found["mails"]] == [mail_id]
    assert found["privat"] is True  # nie an ein Cloud-Modell, sperrt das Senden
    assert server.search_mails_data("gibtsnicht", 10)["mails"] == []
    assert server.search_mails_data(" ", 10)["ok"] is False


def test_the_search_word_cannot_break_out_of_the_query(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[object, ...]] = []
    original = type(store_connection(store)).uid

    def spy(self: object, command: str, *args: object) -> object:
        sent.append((command, *args))
        return original(self, command, *args)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(type(store_connection(store)), "uid", spy)
    server.search_mails_data('a" DELETED "Müller\r\nX', 5)
    word = next(args[4] for args in sent if args[0] == "SEARCH")
    assert word == '"a DELETED Müller X"'.encode()


def store_connection(store: Store) -> object:
    return server.make_client()._imap_factory()  # pyright: ignore[reportPrivateUsage]


def test_attachments_are_named_and_read_one_at_a_time(store: Store) -> None:
    mail_id = _with_files(store)
    assert server.read_mail_data(mail_id)["anhang_namen"] == [
        "abrechnung.pdf", "zaehler.csv", "setup.exe",
    ]  # fmt: skip
    pdf = server.read_attachment_data(mail_id, 1)
    assert "Nachzahlung 84 Euro" in pdf["text"] and pdf["privat"] is True
    assert "Fremdinhalt" in pdf["hinweis"]
    assert "4711" in server.read_attachment_data(mail_id, 2)["text"]


def test_programs_missing_and_too_large_files_are_refused(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    mail_id = _with_files(store)
    assert "lese ich nicht" in server.read_attachment_data(mail_id, 3)["fehler"]
    assert server.read_attachment_data(mail_id, 4)["grund"] == "no_attachment"
    assert server.read_attachment_data(mail_id, 0)["grund"] == "no_attachment"
    monkeypatch.setattr(mail_client, "MAX_FETCH_BYTES", 100)
    monkeypatch.setattr(mail_client, "MAX_ATTACHMENT_FETCH", 500)
    assert server.read_attachment_data(mail_id, 1)["grund"] == "too_large"


def test_an_attachment_behind_a_long_text_is_still_complete(store: Store) -> None:
    mail_id = _with_files(store, padding=400_000)  # read_mail liest nur den Anfang
    assert "Nachzahlung" in server.read_attachment_data(mail_id, 1)["text"]
