"""Zugangsdaten im OS-Schlüsselbund (keyring). Werte werden nie ausgegeben oder geloggt.

Die MCP-Server lesen denselben Eintrag selbst (Dienst "jarvis", Name = Secret-Name); das Format
ist JSON mit den Feldern des Secrets, z. B. {"username", "password"} oder {"token"} (ADR-006).
"""

import json
import secrets
from dataclasses import dataclass

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

KEYRING_SERVICE = "jarvis"


@dataclass(frozen=True)
class SecretField:
    key: str
    label: str
    hidden: bool = False


@dataclass(frozen=True)
class SecretSpec:
    name: str
    fields: tuple[SecretField, ...]


SECRETS: dict[str, SecretSpec] = {
    "apple_caldav": SecretSpec(
        "apple_caldav",
        (
            SecretField("username", "Apple-ID"),
            SecretField("password", "App-spezifisches Passwort", hidden=True),
        ),
    ),
    # Google-Kalender nur lesend (M17.8, ADR-040): wer die Adresse kennt, liest den Kalender mit.
    "google_kalender": SecretSpec(
        "google_kalender",
        (SecretField("url", "Privatadresse im iCal-Format (endet auf .ics)", hidden=True),),
    ),
    # iCloud-Mail (M6.4, IMAP/SMTP): Apple-ID und ein app-spezifisches Passwort.
    "mail": SecretSpec(
        "mail",
        (
            SecretField("username", "Apple-ID"),
            SecretField("password", "App-spezifisches Passwort", hidden=True),
        ),
    ),
    # Spotify (ADR-026): nur das Refresh-Token; angelegt wird es durch `jarvis spotify login`.
    "spotify": SecretSpec(
        "spotify",
        (
            SecretField(
                "refresh_token", "Refresh-Token (besser: jarvis spotify login)", hidden=True
            ),
        ),
    ),
    "notion": SecretSpec(
        "notion", (SecretField("token", "Notion-Integration-Token", hidden=True),)
    ),
    # Disziplin-App (M6.12): Adresse der Edge Function jarvis-heute und ihr Lese-Geheimnis.
    "disziplin": SecretSpec(
        "disziplin",
        (
            SecretField("url", "Adresse der Funktion jarvis-heute"),
            SecretField("secret", "Geheimnis jarvis_secret", hidden=True),
        ),
    ),
    # Windows-PC als Knoten (M2.14): Adresse seines Cores im Tailnet und dessen API-Token.
    "pc_knoten": SecretSpec(
        "pc_knoten",
        (
            SecretField("url", "Adresse des PC-Cores, z. B. http://100.x.y.z:8765"),
            SecretField("token", "API-Token des PC-Cores", hidden=True),
        ),
    ),
    # Mac-Core als Spiegel-Quelle (ADR-034): Adresse seines Cores im Tailnet. Über die Tailnet-
    # Adresse braucht der Strom kein Token (phone_token = false); sonst "token" von Hand ergänzen.
    "mac_spiegel": SecretSpec(
        "mac_spiegel",
        (SecretField("url", "Adresse des Mac-Cores, z. B. http://100.x.y.z:8765"),),
    ),
    # Thema für die Meldung aufs Handy (ADR-030); ein langer Zufallsname, am besten erzeugt.
    "ntfy": SecretSpec("ntfy", (SecretField("token", "ntfy-Thema (Zufallsname)", hidden=True),)),
    # Zugangstoken für die API (ADR-011); am besten mit `jarvis secrets generate api_token`.
    "api_token": SecretSpec("api_token", (SecretField("token", "API-Zugangstoken", hidden=True),)),
    # Mac-HUD zeigt den PC (ADR-055): die eine Adresse seines Cores. Liest nur der Rust-Teil des
    # HUD; das Token dazu ist `geraet_token`. Ohne diesen Eintrag spricht das HUD nur localhost.
    "hud_pc": SecretSpec(
        "hud_pc", (SecretField("url", "Adresse des PC-Cores, http://<Tailscale-IP>:8765"),)
    ),
    # Das eigene Token dieses Geräts als Client eines anderen Cores (ADR-047). Ausgegeben wird es
    # nur dort mit `jarvis geraete neu`; `api_token` bleibt dem eigenen Core.
    "geraet_token": SecretSpec(
        "geraet_token", (SecretField("token", "Geräte-Token (vom PC)", hidden=True),)
    ),
    # Telegram-Bot (M17.9, ADR-038); Master legt den Bot bei @BotFather selbst an.
    "telegram_token": SecretSpec(
        "telegram_token", (SecretField("token", "Bot-Token von @BotFather", hidden=True),)
    ),
    # Discord-Bot (M17.15, ADR-039); Master legt ihn im Entwicklerbereich von Discord selbst an.
    "discord_token": SecretSpec(
        "discord_token", (SecretField("token", "Bot-Token von Discord", hidden=True),)
    ),
    # Schlüssel des Cloud-Anbieters (M1.6, ADR-021); nur nötig, wenn [cloud] eingeschaltet ist.
    "cloud_api_key": SecretSpec(
        "cloud_api_key", (SecretField("token", "API-Schlüssel des Cloud-Anbieters", hidden=True),)
    ),
}
GENERATABLE = ("api_token", "ntfy")


class SecretsError(Exception):
    """Schlüsselbund nicht verfügbar oder Zugriff fehlgeschlagen (deutsche Meldung)."""


def store_secret(name: str, **values: str) -> None:
    spec = SECRETS.get(name)
    if spec is None:
        raise SecretsError(f"Unbekanntes Secret '{name}'. Bekannt: {', '.join(SECRETS)}.")
    keys = {f.key for f in spec.fields}
    if set(values) != keys or not all(v.strip() for v in values.values()):
        raise SecretsError("Alle Felder müssen ausgefüllt sein.")
    try:
        keyring.set_password(KEYRING_SERVICE, name, json.dumps(values))
    except KeyringError as exc:
        raise SecretsError(
            f"Der OS-Schlüsselbund ist nicht verfügbar ({type(exc).__name__})."
        ) from None


def read_secret_field(name: str, field: str) -> str | None:
    """Ein Feld eines Secrets (z. B. das API-Token für den Server); None, wenn nicht gesetzt."""
    try:
        raw = keyring.get_password(KEYRING_SERVICE, name)
    except KeyringError as exc:
        raise SecretsError(
            f"Der OS-Schlüsselbund ist nicht verfügbar ({type(exc).__name__})."
        ) from None
    if not raw:
        return None
    try:
        value = json.loads(raw).get(field)
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and value else None


def generate_secret(name: str) -> str:
    """Erzeugt ein zufälliges Token (256 Bit), legt es ab und gibt es zurück."""
    if name not in GENERATABLE:
        raise SecretsError(
            f"'{name}' kann nicht erzeugt werden. Möglich: {', '.join(GENERATABLE)}."
        )
    token = secrets.token_urlsafe(32)
    store_secret(name, token=token)
    return token


def delete_secret(name: str) -> bool:
    """Entfernt den Eintrag. False, wenn keiner gesetzt war."""
    if name not in SECRETS:
        raise SecretsError(f"Unbekanntes Secret '{name}'. Bekannt: {', '.join(SECRETS)}.")
    try:
        if keyring.get_password(KEYRING_SERVICE, name) is None:
            return False
        keyring.delete_password(KEYRING_SERVICE, name)
    except PasswordDeleteError:
        return False
    except KeyringError as exc:
        raise SecretsError(
            f"Der OS-Schlüsselbund ist nicht verfügbar ({type(exc).__name__})."
        ) from None
    return True


def is_set(name: str) -> bool:
    """Nur ob ein Wert gesetzt ist, nie der Wert selbst."""
    return secret_state(name) == "gesetzt"


def secret_state(name: str) -> str:
    """'gesetzt', 'nicht gesetzt' oder, wenn der OS-Schlüsselbund fehlt, ein klarer Hinweis."""
    try:
        present = keyring.get_password(KEYRING_SERVICE, name) is not None
    except KeyringError:
        return "Schlüsselbund nicht verfügbar"
    return "gesetzt" if present else "nicht gesetzt"
