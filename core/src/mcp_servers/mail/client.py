"""iCloud-Mail über IMAP und SMTP (nur Standardbibliothek, ADR-005-Muster wie beim Kalender).

Nur Text: HTML wird zu Text, Bilder und Links werden nie geladen. Ein Anhang wird nur auf Wunsch
gelesen, nur im Speicher und nie gespeichert oder ausgeführt (M17.16). Löschen gibt es nicht.
Senden verschickt ausschließlich einen vorhandenen Entwurf aus dem Entwurfsordner. Fehlertexte
enthalten nie Zugangsdaten oder Mailinhalte.
"""

import base64
import imaplib
import re
import smtplib
import ssl
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, getaddresses, make_msgid, parsedate_to_datetime
from typing import Any, Protocol, cast

from mcp_servers.mail.text import clean, html_to_text, one_line

IMAP_HOST = "imap.mail.me.com"
IMAP_PORT = 993
SMTP_HOST = "smtp.mail.me.com"
SMTP_PORT = 587
TIMEOUT = 30.0
MAX_FETCH_BYTES = 300_000  # größere Mails werden nur bis hierhin gelesen
MAX_ATTACHMENT_FETCH = 20_000_000  # ganze Mail samt Anhang
MAX_TEXT_CHARS = 6000
MAX_RECIPIENTS = 5  # To, Cc und Bcc zusammen
FORBIDDEN_TARGETS = ("deleted", "trash", "papierkorb", "gelöscht", "geloescht")


@dataclass(frozen=True)
class Provider:
    """Ein Mail-Anbieter. Ohne `smtp_host` sendet JARVIS über ihn nie (Gmail, M17.8)."""

    imap_host: str
    smtp_host: str | None
    forbidden: tuple[str, ...] = FORBIDDEN_TARGETS


PROVIDERS = {
    "icloud": Provider(IMAP_HOST, SMTP_HOST),
    # Gmail leert den Spam-Ordner nach 30 Tagen selbst, also ist auch er kein Ziel.
    "gmail": Provider("imap.gmail.com", None, (*FORBIDDEN_TARGETS, "spam")),
}

# Nur ASCII: Anzeigenamen, Richtungs- und unsichtbare Zeichen oder ähnlich aussehende Buchstaben
# anderer Schriften ließen eine fremde Adresse in der Vorschau vertraut aussehen.
_ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
_UID = re.compile(r"^\d{1,10}$")
_LIST_LINE = re.compile(rb'^\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$')
_APPEND_UID = re.compile(rb"APPENDUID \d+ (\d+)")
_UID_IN = re.compile(rb"UID (\d+)")
# Merker am Entwurf vor dem Senden. Ein Standardmerker, den jeder Server kennt und der bei
# Entwürfen sonst nichts bedeutet; er übersteht den Neustart des Servers je Anfrage.
SEND_TRIED = "\\Answered"
_FLAGS_IN = re.compile(rb"FLAGS \(([^)]*)\)")

_TEXTS = {
    "not_configured": "Mail ist nicht eingerichtet (jarvis secrets set mail).",
    "keyring_unavailable": "Der OS-Schlüsselbund ist nicht verfügbar.",
    "login_failed": "Anmeldung bei iCloud-Mail abgelehnt (App-Passwort prüfen).",
    "connection": "iCloud-Mail ist nicht erreichbar.",
    "not_found": "Diese Mail gibt es nicht (mehr).",
    "bad_id": "Ungültige Mail-ID. Erwartet wird 'Ordner:Nummer' wie aus der Liste.",
    "bad_folder": "Diesen Ordner gibt es nicht.",
    "no_attachment": "Diesen Anhang gibt es in der Mail nicht.",
    "too_large": "Die Mail mit ihren Anhängen ist zu groß.",
    "forbidden_target": "In diesen Ordner wird nicht verschoben (Löschen gibt es nicht).",
    "no_drafts_folder": "Es gibt keinen Entwurfsordner.",
    "not_a_draft": "Gesendet werden nur Entwürfe aus dem Entwurfsordner.",
    "no_recipients": "Der Entwurf hat keinen Empfänger.",
    "too_many_recipients": f"Höchstens {MAX_RECIPIENTS} Empfänger je Mail (To, Cc, Bcc zusammen).",
    "sender_mismatch": "Der Absender des Entwurfs passt nicht zum eingerichteten Konto.",
    "send_blocked": "Über Gmail sendet JARVIS nie. Der Entwurf liegt in deinem Postfach.",
    "send_failed": "Die Mail wurde nicht gesendet (SMTP-Fehler).",
    "send_unclear": "Der Versand wurde unterbrochen. Ob die Mail rausging, ist unklar: bitte im "
    "Ordner Gesendet nachsehen, bevor sie noch einmal gesendet wird.",
    "bad_address": "Der Entwurf enthält eine Adresse, die nicht geprüft werden kann (nur ASCII).",
    "move_incomplete": "Die Mail wurde kopiert, das Original ließ sich nicht entfernen.",
}


class MailError(Exception):
    """Fehler mit festem deutschem Text (kein Server-Text, keine Zugangsdaten)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.text = _TEXTS.get(reason, "Mail-Fehler.")


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str


@dataclass(frozen=True)
class Header:
    id: str  # "Ordner:Nummer"
    absender: str
    betreff: str
    datum: str
    gelesen: bool


@dataclass(frozen=True)
class Mail:
    header: Header
    text: str
    gekuerzt: bool
    anhaenge: int
    namen: tuple[str, ...] = ()


@dataclass(frozen=True)
class Draft:
    id: str
    absender: str
    an: tuple[str, ...]
    cc: tuple[str, ...]
    bcc: tuple[str, ...]
    antwort_an: tuple[str, ...]
    betreff: str
    text: str
    versucht: bool = False  # Senden wurde schon einmal begonnen (Merker auf dem Mailserver)

    @property
    def recipients(self) -> tuple[str, ...]:
        return self.an + self.cc + self.bcc


class Imap(Protocol):
    """Der benutzte Teil von imaplib.IMAP4_SSL (Tests setzen eine Attrappe ein)."""

    def login(self, user: str, password: str) -> Any: ...
    def list(self) -> Any: ...
    def select(self, mailbox: str, readonly: bool = False) -> Any: ...
    def uid(self, command: str, *args: Any) -> Any: ...
    def append(self, mailbox: str, flags: str, date_time: Any, message: bytes) -> Any: ...
    def expunge(self) -> Any: ...
    def logout(self) -> Any: ...


class Smtp(Protocol):
    def starttls(self, *, context: ssl.SSLContext) -> Any: ...
    def login(self, user: str, password: str) -> Any: ...
    def send_message(self, msg: EmailMessage, from_addr: str, to_addrs: list[str]) -> Any: ...
    def quit(self) -> Any: ...


def _imap_default(host: str = IMAP_HOST) -> Imap:
    # Ausdrücklich mit Zertifikats- und Hostnamenprüfung: imaplib prüft sonst nichts.
    return imaplib.IMAP4_SSL(
        host, IMAP_PORT, ssl_context=ssl.create_default_context(), timeout=TIMEOUT
    )


def _smtp_never() -> Smtp:
    raise MailError("send_blocked")


def _smtp_default() -> Smtp:
    return smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT)


def parse_addresses(value: str | None) -> list[str]:
    """Nur reine Adressen ('a@b.de', mit , oder ; getrennt), keine Anzeigenamen."""
    found: list[str] = []
    for part in re.split(r"[,;]", value or ""):
        address = part.strip()
        if not address:
            continue
        if not _ADDRESS.match(address):
            raise ValueError(f"'{one_line(address, 60)}' ist keine gültige Mailadresse.")
        found.append(address)
    return found


def split_id(mail_id: str) -> tuple[str, str]:
    folder, _, uid = mail_id.rpartition(":")
    if not folder or not _UID.match(uid):
        raise MailError("bad_id")
    return folder, uid


def _decode_folder(name: str) -> str:
    """Ordnername vom Server: "Gel&APY-scht" -> "Gelöscht" (modifiziertes UTF-7, RFC 3501)."""

    def plain(match: re.Match[str]) -> str:
        code = match[1].replace(",", "/")
        if not code:
            return "&"
        try:
            return base64.b64decode(code + "=" * (-len(code) % 4)).decode("utf-16-be")
        except ValueError:  # kein gültiges UTF-7: unverändert lassen
            return match[0]

    return re.sub(r"&([A-Za-z0-9+,]*)-", plain, name)


def _encode_folder(name: str) -> str:
    def coded(match: re.Match[str]) -> str:
        raw = base64.b64encode(match[0].encode("utf-16-be")).decode("ascii")
        return "&" + raw.rstrip("=").replace("/", ",") + "-"

    return re.sub(r"[^\x20-\x7e]+", coded, name.replace("&", "&-"))


def _quote(folder: str) -> str:
    folder = _encode_folder(folder)
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _bytes(item: Any) -> bytes:
    return item if isinstance(item, bytes) else b""


class MailClient:
    """Eine kurze Verbindung je Aufruf; nichts bleibt offen."""

    def __init__(
        self,
        credentials: Credentials,
        sender: str,
        imap_factory: Callable[[], Imap] | None = None,
        smtp_factory: Callable[[], Smtp] | None = None,
        provider: Provider | None = None,
    ) -> None:
        self._credentials = credentials
        self.sender = sender
        self.provider = provider or PROVIDERS["icloud"]
        host = self.provider.imap_host
        self._imap_factory = imap_factory or (lambda: _imap_default(host))
        if self.provider.smtp_host is None:
            self._smtp_factory: Callable[[], Smtp] = _smtp_never
        else:
            self._smtp_factory = smtp_factory or _smtp_default

    @contextmanager
    def _imap(self) -> Generator[Imap]:
        try:
            conn = self._imap_factory()
        except (OSError, imaplib.IMAP4.error):
            raise MailError("connection") from None
        try:
            try:
                conn.login(self._credentials.username, self._credentials.password)
            except imaplib.IMAP4.error:
                raise MailError("login_failed") from None
            yield conn
        except (OSError, imaplib.IMAP4.error):
            raise MailError("connection") from None
        finally:
            with suppress(Exception):  # Aufräumen darf nie den Fehler überdecken
                conn.logout()

    @staticmethod
    def _folders(conn: Imap) -> dict[str, set[str]]:
        typ, data = conn.list()
        if typ != "OK":
            raise MailError("connection")
        folders: dict[str, set[str]] = {}
        for line in data:
            match = _LIST_LINE.match(_bytes(line).strip())
            if match is None:
                continue
            name = match["name"].decode("utf-8", "replace").strip()
            if name.startswith('"') and name.endswith('"'):
                name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            flags = {f.lower() for f in match["flags"].decode("ascii", "replace").split()}
            if "\\noselect" not in flags:
                folders[_decode_folder(name)] = flags
        return folders

    @staticmethod
    def _special(folders: dict[str, set[str]], flag: str, fallback: str) -> str | None:
        for name, flags in folders.items():
            if flag in flags:
                return name
        return fallback if fallback in folders else None

    def folder_names(self) -> list[str]:
        with self._imap() as conn:
            return sorted(self._folders(conn))

    def _checked(self, folders: dict[str, set[str]], folder: str) -> str:
        if folder not in folders:
            raise MailError("bad_folder")
        return folder

    def list_messages(
        self, folder: str, unread_only: bool, limit: int, word: str = ""
    ) -> list[Header]:
        with self._imap() as conn:
            name = self._checked(self._folders(conn), folder)
            if conn.select(_quote(name), readonly=True)[0] != "OK":
                raise MailError("bad_folder")
            if word:  # Text in Kopf oder Inhalt; Anführungszeichen und Steuerzeichen fallen weg
                plain = " ".join(re.sub(r'[\x00-\x1f"\\]+', " ", word).split())
                wanted = f'"{plain}"'.encode()
                typ, data = conn.uid("SEARCH", "CHARSET", "UTF-8", "TEXT", wanted)
            else:
                typ, data = conn.uid("SEARCH", None, "UNSEEN" if unread_only else "ALL")
            if typ != "OK":
                raise MailError("connection")
            uids = _bytes(data[0]).split()[-limit:]
            if not uids:
                return []
            typ, rows = conn.uid(
                "FETCH",
                b",".join(uids).decode("ascii"),
                "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])",
            )
            if typ != "OK":
                raise MailError("connection")
            headers: list[Header] = []
            for index, item in enumerate(rows):
                if not isinstance(item, tuple):
                    continue
                meta, raw = _bytes(item[0]), _bytes(item[1])
                tail = _bytes(rows[index + 1]) if index + 1 < len(rows) else b""
                uid = _UID_IN.search(meta + tail)
                if uid is None:
                    continue
                flags = _FLAGS_IN.search(meta + tail)
                seen = flags is not None and b"\\Seen" in flags.group(1)
                msg = _parse(raw, headers_only=True)
                headers.append(self._header(f"{name}:{uid.group(1).decode()}", msg, seen))
            headers.sort(key=lambda h: int(h.id.rpartition(":")[2]), reverse=True)
            return headers

    @staticmethod
    def _header(mail_id: str, msg: EmailMessage, seen: bool) -> Header:
        date = _head(msg, "Date")
        try:
            date = f"{parsedate_to_datetime(date).astimezone():%Y-%m-%d %H:%M}"
        except (TypeError, ValueError, IndexError):
            date = one_line(date, 40)
        return Header(
            id=mail_id,
            absender=one_line(_head(msg, "From"), 120),
            betreff=one_line(_head(msg, "Subject"), 200),
            datum=date,
            gelesen=seen,
        )

    def _fetch(
        self, conn: Imap, folder: str, uid: str, limit: int = MAX_FETCH_BYTES
    ) -> EmailMessage:
        if conn.select(_quote(folder), readonly=True)[0] != "OK":
            raise MailError("bad_folder")
        typ, rows = conn.uid("FETCH", uid, f"(BODY.PEEK[]<0.{limit}>)")
        parts: list[Any] = list(rows or [])
        raw = next((_bytes(r[1]) for r in parts if isinstance(r, tuple)), b"")
        if typ != "OK" or not raw:
            raise MailError("not_found")
        if limit > MAX_FETCH_BYTES and len(raw) >= limit:
            raise MailError("too_large")
        return _parse(raw)

    def require_drafts_folder(self) -> None:
        with self._imap() as conn:
            if self._special(self._folders(conn), "\\drafts", "Drafts") is None:
                raise MailError("no_drafts_folder")

    def list_drafts(self, limit: int) -> list[tuple[Header, tuple[str, ...]]]:
        """Entwürfe mit Empfängern. Der Betreff fehlt absichtlich: bei Antworten stammt er aus
        einer fremden Mail und stünde sonst ungesperrt im Verlauf."""
        with self._imap() as conn:
            drafts = self._special(self._folders(conn), "\\drafts", "Drafts")
        if drafts is None:
            raise MailError("no_drafts_folder")
        found = self.list_messages(drafts, unread_only=False, limit=limit)
        return [(header, self._recipients_of(header.id)) for header in found]

    def _recipients_of(self, draft_id: str) -> tuple[str, ...]:
        """Leer, wenn eine Adresse noch nicht fertig getippt ist: die Liste soll trotzdem kommen."""
        try:
            return self.load_draft(draft_id).an
        except MailError as exc:
            if exc.reason not in ("bad_address", "not_found"):
                raise
            return ()

    def read(self, mail_id: str) -> Mail:
        folder, uid = split_id(mail_id)
        with self._imap() as conn:
            self._checked(self._folders(conn), folder)
            msg = self._fetch(conn, folder, uid)
        text = _body_text(msg)
        shortened = len(text) > MAX_TEXT_CHARS
        return Mail(
            header=self._header(mail_id, msg, True),
            text=text[:MAX_TEXT_CHARS],
            gekuerzt=shortened,
            anhaenge=sum(1 for _ in msg.iter_attachments()),
            namen=tuple(_name(part) for part in msg.iter_attachments()),
        )

    def attachment(self, mail_id: str, number: int) -> tuple[str, bytes]:
        """(Name, Inhalt) eines Anhangs, ab 1 gezählt. Bleibt im Speicher."""
        folder, uid = split_id(mail_id)
        with self._imap() as conn:
            self._checked(self._folders(conn), folder)
            msg = self._fetch(conn, folder, uid, MAX_ATTACHMENT_FETCH)
        parts = list(msg.iter_attachments())
        if not 1 <= number <= len(parts):
            raise MailError("no_attachment")
        part = parts[number - 1]
        content = part.get_payload(decode=True)
        return _name(part), content if isinstance(content, bytes) else b""

    def move(self, mail_id: str, target: str) -> None:
        folder, uid = split_id(mail_id)
        if any(word in target.lower() for word in self.provider.forbidden):
            raise MailError("forbidden_target")
        with self._imap() as conn:
            folders = self._folders(conn)
            self._checked(folders, folder)
            self._checked(folders, target)
            # Weder Papierkorb noch Entwürfe noch Gesendet: aus Fremdmails würden sonst "Entwürfe"
            # (auch wenn der Server keine Sonderordner-Flags liefert, gelten die Standardnamen).
            special = {
                self._special(folders, flag, name)
                for flag, name in (
                    ("\\trash", "Deleted Messages"),
                    ("\\drafts", "Drafts"),
                    ("\\sent", "Sent Messages"),
                )
            }
            if target in special or folders[target] & {"\\trash", "\\drafts", "\\sent", "\\junk"}:
                raise MailError("forbidden_target")
            if conn.select(_quote(folder))[0] != "OK":
                raise MailError("bad_folder")
            if conn.uid("COPY", uid, _quote(target))[0] != "OK":
                raise MailError("not_found")
            if not self._remove(conn, uid):
                raise MailError("move_incomplete")

    @staticmethod
    def _remove(conn: Imap, uid: str) -> bool:
        """Genau diese eine Nachricht aus dem gewählten Ordner entfernen (UID EXPUNGE). Nie ein
        nacktes EXPUNGE: das löschte auch Nachrichten, die ein anderes Gerät markiert hat."""
        conn.uid("STORE", uid, "+FLAGS.SILENT", "(\\Deleted)")
        try:
            typ = conn.uid("EXPUNGE", uid)[0]
        except imaplib.IMAP4.error:
            typ = "NO"
        if typ != "OK":
            conn.uid("STORE", uid, "-FLAGS.SILENT", "(\\Deleted)")  # Markierung zurücknehmen
            return False
        return True

    def save_draft(
        self,
        an: list[str],
        betreff: str,
        text: str,
        cc: list[str],
        bcc: list[str],
        antwort_an: list[str],
    ) -> str:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = ", ".join(an)
        if cc:
            msg["Cc"] = ", ".join(cc)
        if bcc:
            msg["Bcc"] = ", ".join(bcc)
        if antwort_an:
            msg["Reply-To"] = ", ".join(antwort_an)
        msg["Subject"] = betreff
        msg["Date"] = formatdate(localtime=True)
        message_id = make_msgid(domain="jarvis.local")
        msg["Message-ID"] = message_id
        msg.set_content(text)
        with self._imap() as conn:
            folders = self._folders(conn)
            drafts = self._special(folders, "\\drafts", "Drafts")
            if drafts is None:
                raise MailError("no_drafts_folder")
            typ, reply = conn.append(
                _quote(drafts), "\\Draft", imaplib.Time2Internaldate(time.time()), msg.as_bytes()
            )
            if typ != "OK":
                raise MailError("connection")
            replies: list[Any] = list(reply or [])
            appended = _APPEND_UID.search(b" ".join(_bytes(r) for r in replies))
            if appended is not None:  # UIDPLUS: der Server nennt die Nummer selbst
                return f"{drafts}:{appended.group(1).decode()}"
            conn.select(_quote(drafts), readonly=True)
            typ, data = conn.uid("SEARCH", None, "HEADER", "Message-ID", message_id)
            uids = _bytes(data[0]).split() if typ == "OK" and data else []
            if not uids:
                raise MailError("not_found")
            return f"{drafts}:{uids[-1].decode()}"

    def load_draft(self, draft_id: str) -> Draft:
        folder, uid = split_id(draft_id)
        with self._imap() as conn:
            folders = self._folders(conn)
            self._checked(folders, folder)
            if folder != self._special(folders, "\\drafts", "Drafts"):
                raise MailError("not_a_draft")
            msg = self._fetch(conn, folder, uid)
            typ, rows = conn.uid("FETCH", uid, "(FLAGS)")
            if typ != "OK":
                raise MailError("connection")
            found: list[Any] = list(rows or [])
            tried = any(SEND_TRIED.lower().encode() in _bytes(row).lower() for row in found)
        return Draft(
            id=draft_id,
            absender=_addresses(msg, "From")[0] if _addresses(msg, "From") else "",
            an=tuple(_addresses(msg, "To")),
            cc=tuple(_addresses(msg, "Cc")),
            bcc=tuple(_addresses(msg, "Bcc")),
            antwort_an=tuple(_addresses(msg, "Reply-To")),
            betreff=one_line(_head(msg, "Subject"), 200),
            text=_body_text(msg),
            versucht=tried,
        )

    def _mark_tried(self, draft_id: str, on: bool) -> None:
        folder, uid = split_id(draft_id)
        with self._imap() as conn:
            if conn.select(_quote(folder))[0] != "OK":
                raise MailError("connection")
            change = "+FLAGS.SILENT" if on else "-FLAGS.SILENT"
            if conn.uid("STORE", uid, change, f"({SEND_TRIED})")[0] != "OK":
                raise MailError("connection")

    def send(self, draft: Draft) -> tuple[int, str | None]:
        """Verschickt genau diesen (zuvor geladenen und geprüften) Entwurf. Gibt die Zahl der
        angenommenen Empfänger und einen Hinweis zurück, wenn etwas danach nicht klappte (die
        Mail ist dann trotzdem raus und wird nie ein zweites Mal gesendet)."""
        if not draft.recipients:
            raise MailError("no_recipients")
        if len(draft.recipients) > MAX_RECIPIENTS:
            raise MailError("too_many_recipients")
        if draft.absender.lower() != self.sender.lower():
            raise MailError("sender_mismatch")
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = ", ".join(draft.an)
        if draft.cc:
            msg["Cc"] = ", ".join(draft.cc)
        if draft.antwort_an:
            msg["Reply-To"] = ", ".join(draft.antwort_an)
        msg["Subject"] = draft.betreff
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="jarvis.local")
        msg.set_content(draft.text)
        self._mark_tried(draft.id, True)  # geht das nicht, wird auch nichts gesendet
        started = False  # ab dem Übertragen der Nachricht ist der Ausgang bei einem Abbruch unklar
        try:
            smtp = self._smtp_factory()
            try:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(self._credentials.username, self._credentials.password)
                started = True
                refused: Any = smtp.send_message(msg, self.sender, list(draft.recipients))
            finally:
                with suppress(Exception):
                    smtp.quit()
        except smtplib.SMTPAuthenticationError:
            with suppress(MailError):
                self._mark_tried(draft.id, False)
            raise MailError("login_failed") from None
        except (smtplib.SMTPException, OSError) as exc:
            if isinstance(exc, smtplib.SMTPRecipientsRefused | smtplib.SMTPSenderRefused):
                started = False  # abgelehnt, bevor der Text übertragen wurde
            if not started:  # sicher nicht gesendet: ein neuer Versuch ist erlaubt
                with suppress(MailError):
                    self._mark_tried(draft.id, False)
            raise MailError("send_unclear" if started else "send_failed") from None
        rejected = len(cast("dict[str, Any]", refused)) if isinstance(refused, dict) else 0
        accepted = len(draft.recipients) - rejected
        notes: list[str] = []
        if rejected:
            notes.append(f"{rejected} Empfänger wurden vom Mailserver abgelehnt.")
        try:
            self._file_sent(draft, msg)
        except (MailError, OSError, imaplib.IMAP4.error):
            notes.append(
                "Das Ablegen unter Gesendet ist fehlgeschlagen; der Entwurf bleibt liegen. "
                "Nicht noch einmal senden."
            )
        return accepted, " ".join(notes) or None

    def _file_sent(self, draft: Draft, msg: EmailMessage) -> None:
        """Kopie unter Gesendet ablegen und erst danach den Entwurf entfernen."""
        folder, uid = split_id(draft.id)
        with self._imap() as conn:
            sent = self._special(self._folders(conn), "\\sent", "Sent Messages")
            if sent is None:
                raise MailError("connection")
            stamp = imaplib.Time2Internaldate(time.time())
            if conn.append(_quote(sent), "\\Seen", stamp, msg.as_bytes())[0] != "OK":
                raise MailError("connection")
            if conn.select(_quote(folder))[0] == "OK":
                self._remove(conn, uid)


def _parse(raw: bytes, headers_only: bool = False) -> EmailMessage:
    parsed = BytesParser(policy=policy.default).parsebytes(raw, headersonly=headers_only)
    assert isinstance(parsed, EmailMessage)
    return parsed


def _head(msg: EmailMessage, name: str) -> str:
    """Eine Kopfzeile als Text. An kaputten Kopfzeilen (oft Spam) scheitert die Standardbibliothek
    mit beliebigen Fehlern; dann gilt die rohe Zeile, damit die übrigen Mails lesbar bleiben."""
    try:
        return str(msg.get(name, ""))
    except Exception:
        raw = next((v for k, v in msg.raw_items() if k.lower() == name.lower()), "")
        return str(raw).encode("utf-8", "replace").decode()


def _name(part: Any) -> str:
    return one_line(str(part.get_filename() or "ohne Namen"), 120)


def _addresses(msg: EmailMessage, name: str) -> list[str]:
    """Alle Adressen eines Kopffelds. Eine, die sich nicht sicher prüfen lässt, macht den ganzen
    Entwurf unsendbar, statt still wegzufallen (sonst ginge die Mail an weniger Leute)."""
    try:
        lines = [str(v) for v in msg.get_all(name, [])]
    except Exception:  # kaputte Kopfzeile, siehe _head
        raise MailError("bad_address") from None
    found = [a for _, a in getaddresses(lines) if a]
    if not all(_ADDRESS.match(a) for a in found):
        raise MailError("bad_address")
    return found


def _body_text(msg: EmailMessage) -> str:
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    try:
        content = str(body.get_content())
    except (LookupError, UnicodeError, ValueError):
        return ""
    return html_to_text(content) if body.get_content_type() == "text/html" else clean(content)
