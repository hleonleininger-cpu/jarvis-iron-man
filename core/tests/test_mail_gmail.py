"""M17.8: Gmail über denselben Mail-Server: lesen und Entwürfe, nie senden."""

from collections.abc import Iterator

import pytest

from mcp_servers.doubles.mail import Store, make_double_client
from mcp_servers.mail import client as mail_client
from mcp_servers.mail import server


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    double, box = make_double_client()
    monkeypatch.setattr(server, "make_client", lambda: double)
    monkeypatch.setattr(server, "_provider", mail_client.PROVIDERS["gmail"])
    yield box


def test_each_provider_has_its_own_hosts() -> None:
    icloud, gmail = mail_client.PROVIDERS["icloud"], mail_client.PROVIDERS["gmail"]
    assert (icloud.imap_host, icloud.smtp_host) == ("imap.mail.me.com", "smtp.mail.me.com")
    assert (gmail.imap_host, gmail.smtp_host) == ("imap.gmail.com", None)
    assert "spam" in gmail.forbidden  # Gmail löscht Spam nach 30 Tagen von selbst


def test_the_gmail_client_has_no_way_to_send() -> None:
    credentials = mail_client.Credentials("name@gmail.com", "x")
    made = mail_client.MailClient(
        credentials, "name@gmail.com", provider=mail_client.PROVIDERS["gmail"]
    )
    with pytest.raises(mail_client.MailError) as error:
        made._smtp_factory()  # pyright: ignore[reportPrivateUsage]
    assert error.value.reason == "send_blocked"


def test_gmail_never_sends_not_even_after_a_preview(store: Store) -> None:
    for result in (server.preview_send_data("Drafts:1"), server.send_mail_data("Drafts:1")):
        assert result["ok"] is False and result["grund"] == "send_blocked"
    assert store.smtp_sent == []


def test_reading_still_works(store: Store) -> None:
    assert server.list_mails_data("INBOX", True, 5)["ok"]
