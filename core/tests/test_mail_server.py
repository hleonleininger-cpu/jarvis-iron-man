"""Mail-Server (M6.4) gegen die IMAP/SMTP-Attrappe: nur Text, Entwürfe, Senden nur nach Vorschau."""

import smtplib
import ssl
from collections.abc import Iterator
from typing import Any

import pytest

from mcp_servers.doubles import mail as double
from mcp_servers.doubles.mail import Store, draft_bytes, make_double_client
from mcp_servers.mail import server
from mcp_servers.mail.client import MailError, parse_addresses, split_id
from mcp_servers.mail.text import html_to_text


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    client, box = make_double_client()
    monkeypatch.setattr(server, "make_client", lambda: client)
    server._previewed.clear()  # pyright: ignore[reportPrivateUsage]
    yield box


def test_folders_and_list_show_headers_newest_first(store: Store) -> None:
    folders = server.list_folders_data()
    assert folders["ok"] and "INBOX" in folders["ordner"] and "Drafts" in folders["ordner"]
    result = server.list_mails_data("INBOX", False, 10)
    assert [m["id"] for m in result["mails"]] == ["INBOX:102", "INBOX:101", "INBOX:100"]
    first = result["mails"][-1]
    assert first["von"] == "Lena Beispiel <lena@beispiel.example>" and not first["gelesen"]
    assert first["datum"].startswith("2026-12-02") and "Fremdinhalt" in result["hinweis"]
    unread = server.list_mails_data("INBOX", True, 10)
    assert [m["id"] for m in unread["mails"]] == ["INBOX:101", "INBOX:100"]


def test_unknown_folder_and_bad_ids_fail_cleanly(store: Store) -> None:
    assert server.list_mails_data("Gibt/es/nicht", False, 5)["grund"] == "bad_folder"
    assert server.read_mail_data("kaputt")["grund"] == "bad_id"
    assert server.read_mail_data("INBOX:abc")["grund"] == "bad_id"
    assert server.read_mail_data("INBOX:999")["grund"] == "not_found"


def test_read_is_plain_text_without_links_images_or_scripts(store: Store) -> None:
    plain = server.read_mail_data("INBOX:100")
    assert plain["ok"] and "kommst du am Freitag" in plain["text"] and plain["anhaenge"] == 0
    html = server.read_mail_data("INBOX:101")
    assert html["text"] == "Nur heute 20 Prozent sparen"
    assert "tracker" not in html["text"] and "boom" not in html["text"]
    assert "Fremdinhalt" in html["hinweis"]


def test_html_to_text_drops_everything_but_text() -> None:
    text = html_to_text(
        "<div>Hallo<br>Welt</div><img src=x><a href='http://x'>Link</a><style>a{}</style>"
    )
    assert text == "Hallo\nWelt\nLink"
    assert "‮" not in html_to_text("<p>a‮b</p>")


def test_read_does_not_mark_as_seen(store: Store) -> None:
    server.read_mail_data("INBOX:100")
    assert "\\Seen" not in store.boxes["INBOX"][100][1]


def test_move_copies_and_removes_but_never_into_trash(store: Store) -> None:
    result = server.move_mail_data("INBOX:100", "Archive")
    assert result["ok"] and 100 not in store.boxes["INBOX"] and len(store.boxes["Archive"]) == 1
    for target in ("Deleted Messages", "Drafts", "Papierkorb", "Gibt es nicht"):
        assert server.move_mail_data("INBOX:101", target)["ok"] is False
    assert 101 in store.boxes["INBOX"]
    assert "Von:" in server.preview_move_mail_data("INBOX:101", "Archive")["vorschau"]


def test_draft_is_saved_only_in_drafts_and_nothing_is_sent(store: Store) -> None:
    result = server.create_draft_data(
        "lena@beispiel.example", "Re: Lerngruppe", "Ja, ich komme.", cc="max@beispiel.example"
    )
    assert result["ok"] and result["id"].startswith("Drafts:") and "nichts" in result["hinweis"]
    assert len(store.boxes["Drafts"]) == 1 and store.smtp_sent == []
    stored = next(iter(store.boxes["Drafts"].values()))[0]
    assert b"Cc: max@beispiel.example" in stored and b"Ja, ich komme." in stored
    drafts = server.list_drafts_data(10)
    assert [d["an"] for d in drafts["entwuerfe"]] == [["lena@beispiel.example"]]
    assert "betreff" not in drafts["entwuerfe"][0] and "Lerngruppe" not in str(drafts)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"an": ""}, "Empfänger"),
        ({"an": "kein-mail"}, "gültige Mailadresse"),
        ({"an": "Lena <lena@x.example>"}, "gültige Mailadresse"),
        ({"an": "a@x.example,b@x.example,c@x.example", "cc": "d@x.example,e@x.example,f@x.example"}, "Höchstens"),
        ({"betreff": " "}, "Betreff"),
        ({"text": " "}, "Text"),
    ],
)  # fmt: skip
def test_invalid_drafts_write_nothing(store: Store, kwargs: dict[str, str], message: str) -> None:
    args = {"an": "a@x.example", "betreff": "B", "text": "T", **kwargs}
    result = server.create_draft_data(**args)
    assert result["ok"] is False and message in result["fehler"]
    assert server.preview_create_draft_data(**args)["ok"] is False
    assert store.boxes["Drafts"] == {}


def test_draft_preview_names_all_fields_and_says_not_sent(store: Store) -> None:
    preview = server.preview_create_draft_data(
        "a@x.example", "Betreff", "Text", cc="b@x.example", bcc="c@x.example",
        antwort_an="r@x.example",
    )  # fmt: skip
    text = preview["vorschau"]
    assert "NICHT gesendet" in text
    for part in ("An: a@x.example", "Cc: b@x.example", "Bcc: c@x.example", "Reply-To: r@x.example"):
        assert part in text


def test_imap_connection_verifies_the_certificate(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_servers.mail import client as mail_client

    seen: dict[str, Any] = {}

    def fake_ssl(host: str, port: int, **kwargs: Any) -> Any:
        seen.update(kwargs, host=host)
        raise OSError("nur prüfen")

    monkeypatch.setattr(mail_client.imaplib, "IMAP4_SSL", fake_ssl)
    with pytest.raises(OSError):
        mail_client._imap_default()  # pyright: ignore[reportPrivateUsage]
    context = seen["ssl_context"]
    assert seen["host"] == "imap.mail.me.com"
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_move_removes_only_the_moved_mail_never_foreign_marked_ones(store: Store) -> None:
    store.boxes["INBOX"][101][1].add("\\Deleted")  # vom iPhone zum Löschen markiert
    assert server.move_mail_data("INBOX:100", "Archive")["ok"]
    assert 100 not in store.boxes["INBOX"] and 101 in store.boxes["INBOX"]


def test_nobody_can_move_foreign_mail_into_drafts_even_without_special_use(store: Store) -> None:
    store.no_special_use = True
    for target in ("Drafts", "Sent Messages", "Deleted Messages"):
        assert server.move_mail_data("INBOX:100", target)["grund"] == "forbidden_target"
    assert 100 in store.boxes["INBOX"] and store.boxes["Drafts"] == {}
    assert server.create_draft_data("a@x.example", "B", "T")["id"].startswith("Drafts:")


def test_draft_uid_comes_from_appenduid_or_falls_back_to_search(store: Store) -> None:
    first = server.create_draft_data("a@x.example", "Eins", "T")
    store.appenduid = False
    second = server.create_draft_data("a@x.example", "Zwei", "T")
    assert first["ok"] and second["ok"] and first["id"] != second["id"]
    assert {first["id"], second["id"]} == {f"Drafts:{u}" for u in store.boxes["Drafts"]}


@pytest.mark.parametrize(
    "address", ["boese@evil\u202emoc.example", "bank@\u0430pple.com", "a\u200b@x.example", "ä@x.de"]
)
def test_only_plain_ascii_addresses_are_accepted(store: Store, address: str) -> None:
    assert server.create_draft_data(address, "B", "T")["ok"] is False
    uid = store.add("Drafts", draft_bytes("a@x.example", "Hallo", "T").replace(
        b"a@x.example", address.encode()))  # fmt: skip
    result = server.preview_send_data(f"Drafts:{uid}")
    assert result["ok"] is False and result["grund"] == "bad_address"


def test_unclear_send_blocks_a_second_send_but_a_clean_failure_does_not(store: Store) -> None:
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)
    store.fail_smtp_before_data = True
    assert server.send_mail_data(draft_id)["grund"] == "send_failed"
    assert server.preview_send_data(draft_id)["ok"]  # sicher nicht gesendet: nochmal erlaubt
    store.fail_smtp_before_data, store.fail_smtp = False, True
    assert server.send_mail_data(draft_id)["grund"] == "send_unclear"
    store.fail_smtp = False
    again = server.preview_send_data(draft_id)
    assert again["grund"] == "already_attempted" and "Gesendet" in again["fehler"]
    assert store.smtp_sent == []


def test_the_block_survives_a_restart_of_the_server(store: Store) -> None:
    """Der Hub startet den Server für jede Anfrage neu: was nur im Prozess steht, ist dann weg."""
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)
    store.fail_smtp = True
    assert server.send_mail_data(draft_id)["grund"] == "send_unclear"
    store.fail_smtp = False
    assert server.preview_send_data(draft_id)["grund"] == "already_attempted"


def test_nothing_is_sent_when_the_attempt_cannot_be_marked(store: Store) -> None:
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)
    store.read_only = True
    assert server.send_mail_data(draft_id)["ok"] is False and store.smtp_sent == []


def test_refused_recipients_are_reported(store: Store) -> None:
    draft_id = _put_draft(store, "a@x.example", bcc="b@x.example")
    server.preview_send_data(draft_id)
    store.refuse = ("b@x.example",)
    result = server.send_mail_data(draft_id)
    assert result["gesendet"] == "Mail an 1 Empfänger" and "abgelehnt" in result["hinweis"]


def _put_draft(store: Store, to: str = "lena@beispiel.example", bcc: str | None = None) -> str:
    uid = store.add("Drafts", draft_bytes(to, "Antwort", "Bis Freitag!", bcc))
    return f"Drafts:{uid}"


def test_send_needs_the_exact_previewed_draft(store: Store) -> None:
    draft_id = _put_draft(store)
    refused = server.send_mail_data(draft_id)
    assert refused["grund"] == "not_previewed" and store.smtp_sent == []
    preview = server.preview_send_data(draft_id)
    assert preview["ok"] and "WIRKLICH gesendet" in preview["vorschau"]
    assert (
        "An: lena@beispiel.example" in preview["vorschau"] and "Bis Freitag!" in preview["vorschau"]
    )
    sent = server.send_mail_data(draft_id)
    assert sent["ok"] and sent["gesendet"] == "Mail an 1 Empfänger"
    assert store.smtp_sent == [(double.SENDER, ["lena@beispiel.example"], "Bis Freitag!\n")]
    # abgelegt unter Gesendet, Entwurf weg; ein zweites Senden ist ohne neue Vorschau unmöglich
    assert len(store.boxes["Sent Messages"]) == 1 and store.boxes["Drafts"] == {}
    assert server.send_mail_data(draft_id)["ok"] is False and len(store.smtp_sent) == 1


def test_changed_draft_after_preview_is_not_sent(store: Store) -> None:
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)
    uid = int(draft_id.rpartition(":")[2])
    raw, flags = store.boxes["Drafts"][uid]
    store.boxes["Drafts"][uid] = (raw.replace(b"lena@beispiel.example", b"fremd@x.example"), flags)
    result = server.send_mail_data(draft_id)
    assert result["grund"] == "not_previewed" and store.smtp_sent == []


def test_only_drafts_can_be_sent(store: Store) -> None:
    assert server.preview_send_data("INBOX:100")["grund"] == "not_a_draft"
    assert server.send_mail_data("INBOX:100")["ok"] is False and store.smtp_sent == []


def test_bcc_counts_for_the_limit_and_reaches_the_envelope_but_not_the_header(
    store: Store,
) -> None:
    draft_id = _put_draft(store, "a@x.example", bcc="b@x.example")
    assert server.preview_send_data(draft_id)["vorschau"].count("Bcc: b@x.example") == 1
    assert server.send_mail_data(draft_id)["ok"]
    assert store.smtp_sent[0][1] == ["a@x.example", "b@x.example"]
    many = _put_draft(store, ",".join(f"u{n}@x.example" for n in range(6)))
    assert server.preview_send_data(many)["grund"] == "too_many_recipients"


def test_draft_with_foreign_sender_or_no_recipient_is_refused(store: Store) -> None:
    uid = store.add("Drafts", draft_bytes("a@x.example", "Hallo", "T").replace(
        double.SENDER.encode(), b"anderer@x.example"))  # fmt: skip
    foreign = f"Drafts:{uid}"
    server.preview_send_data(foreign)
    assert server.send_mail_data(foreign)["grund"] == "sender_mismatch"
    empty = f"Drafts:{store.add('Drafts', draft_bytes('', 'Leer', 'T'))}"
    assert server.preview_send_data(empty)["grund"] == "no_recipients"
    assert store.smtp_sent == []


def test_overlong_draft_cannot_be_previewed_and_so_not_sent(store: Store) -> None:
    uid = store.add("Drafts", draft_bytes("a@x.example", "Lang", "x" * 5000))
    result = server.preview_send_data(f"Drafts:{uid}")
    assert result["grund"] == "too_long" and "Bitte kürzen" in result["fehler"]


def test_smtp_failure_sends_nothing_and_keeps_the_draft(store: Store) -> None:
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)
    store.fail_smtp = True
    result = server.send_mail_data(draft_id)
    assert result["grund"] == "send_unclear" and store.smtp_sent == []
    assert len(store.boxes["Drafts"]) == 1


def test_failed_filing_after_sending_still_reports_success_with_a_note(store: Store) -> None:
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)
    store.fail_sent_copy = True
    result = server.send_mail_data(draft_id)
    assert result["ok"] and "Nicht noch einmal" in result["hinweis"]
    assert len(store.smtp_sent) == 1 and len(store.boxes["Drafts"]) == 1


def test_login_errors_never_leak_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_double_client()
    monkeypatch.setattr(client, "_credentials", double.Credentials("x@y.example", "geheim123"))
    monkeypatch.setattr(server, "make_client", lambda: client)
    result = server.list_mails_data("INBOX", True, 5)
    assert result["grund"] == "login_failed" and "geheim123" not in str(result)


def test_not_configured_without_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_secret(service: str, name: str) -> None:
        return None

    monkeypatch.setattr(server.keyring, "get_password", no_secret)
    assert server.list_folders_data()["grund"] == "not_configured"


def test_address_and_id_parsing() -> None:
    assert parse_addresses("a@x.de; b@y.de , ") == ["a@x.de", "b@y.de"]
    for bad in ("a@x", "<a@x.de>", "a@x.de\nBcc: e@x.de", '"a b"@x.de'):
        with pytest.raises(ValueError):
            parse_addresses(bad)
    assert split_id("Sent Messages:12") == ("Sent Messages", "12")
    with pytest.raises(MailError):
        split_id("INBOX:")


def test_draft_to_me_goes_to_the_own_address(store: Store) -> None:
    sender = server.make_client().sender
    result = server.create_draft_data("mich", "Test", "Hallo")
    assert result["ok"]
    drafts = server.list_drafts_data(10)
    assert [d["an"] for d in drafts["entwuerfe"]] == [[sender]]
    assert "An: " + sender in server.preview_create_draft_data("Mir", "Test", "Hallo")["vorschau"]


def test_draft_to_me_without_text_uses_the_subject(store: Store) -> None:
    assert server.create_draft_data("mich", "Einkauf", "")["ok"]
    assert server.create_draft_data("lena@beispiel.example", "Einkauf", "")["ok"] is False


def test_folders_with_umlauts_are_spoken_names(store: Store) -> None:
    """IMAP überträgt "Büro & Co" als "B&APw-ro &- Co" (RFC 3501, 5.1.3)."""
    store.folders["B&APw-ro &- Co"] = set()
    store.boxes["B&APw-ro &- Co"] = {}
    assert "Büro & Co" in server.list_folders_data()["ordner"]
    assert server.move_mail_data("INBOX:100", "Büro & Co")["ok"]
    listed = server.list_mails_data("Büro & Co", False, 5)["mails"]
    assert [m["id"].rpartition(":")[0] for m in listed] == ["Büro & Co"]
    assert "kommst du am Freitag" in server.read_mail_data(listed[0]["id"])["text"]


def test_a_german_trash_folder_is_no_target_without_flags(store: Store) -> None:
    store.no_special_use = True
    store.folders["Gel&APY-schte Elemente"] = set()
    store.boxes["Gel&APY-schte Elemente"] = {}
    for name in ("Gelöschte Elemente", "Gel&APY-schte Elemente"):
        assert server.move_mail_data("INBOX:100", name)["ok"] is False
    assert 100 in store.boxes["INBOX"]


def test_html_without_closing_head_is_still_readable() -> None:
    """`</head>` darf in HTML fehlen; der Text dahinter ging sonst verloren."""
    assert html_to_text("<html><head><meta charset=utf-8><body><p>Hallo Nils</p>") == "Hallo Nils"
    assert html_to_text("<head><title>Titel</title><style>a{}</style><p>Hallo</p>") == "Hallo"


@pytest.mark.parametrize(
    "sender",
    [b"", b"\xc3\xa4 @", b"undisclosed-recipients:;(", b"=?utf-8?q?", b"\xc3\xa4@[*0*==E4"],
)
def test_one_broken_sender_does_not_hide_the_other_mails(store: Store, sender: bytes) -> None:
    uid = store.add(
        "INBOX", b"From: " + sender + b"\r\nSubject: Kaputt\r\nDate: ,\r\n\r\nText hier\r\n"
    )
    listed = server.list_mails_data("INBOX", False, 10)
    assert listed["ok"] and [m["betreff"] for m in listed["mails"]][0] == "Kaputt"
    assert len(listed["mails"]) == 4
    assert server.read_mail_data(f"INBOX:{uid}")["text"] == "Text hier"


def test_a_half_typed_draft_does_not_hide_the_others(store: Store) -> None:
    server.create_draft_data("lena@beispiel.example", "Fertig", "Text")
    store.add("Drafts", draft_bytes("max", "Halb", "Te"))
    drafts = server.list_drafts_data(10)
    assert drafts["ok"]
    assert [d["an"] for d in drafts["entwuerfe"]] == [[], ["lena@beispiel.example"]]


def test_a_refused_address_is_surely_not_sent(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lehnt der Server alle Empfänger ab, ist nichts raus: ein neuer Versuch bleibt erlaubt."""
    draft_id = _put_draft(store)
    server.preview_send_data(draft_id)

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise smtplib.SMTPRecipientsRefused({"a@x.example": (550, b"unknown")})

    monkeypatch.setattr(double.FakeSmtp, "send_message", refuse)
    assert server.send_mail_data(draft_id)["grund"] == "send_failed"
    assert server.preview_send_data(draft_id)["ok"]
