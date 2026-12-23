"""`jarvis telegram run`: baut den Telegram-Client aus Konfiguration und Schlüsselbund."""

import asyncio
import contextlib
import sys

from jarvis_core.config import Settings
from jarvis_core.secrets import SecretsError, read_secret_field
from jarvis_telegram.bot import Bot, Telegram
from jarvis_telegram.voice import load_listener
from jarvis_voice.core_client import HttpCoreClient

SETUP_HINT = (
    "Kein Bot-Token: bei @BotFather in Telegram einen Bot anlegen, dann selbst "
    "`jarvis secrets set telegram_token` eingeben."
)


def bot_token() -> str | None:
    with contextlib.suppress(SecretsError):
        return read_secret_field("telegram_token", "token") or None
    return None


async def serve(settings: Settings, token: str) -> None:
    api_token: str | None = None
    with contextlib.suppress(SecretsError):
        api_token = read_secret_field("api_token", "token")
    telegram = Telegram(token)
    core = HttpCoreClient(settings.voice.core_url, api_token, kind="telegram")
    try:
        listen = load_listener(settings)
        await Bot(telegram, core, settings.telegram.chat_id, listen=listen).run()
    finally:
        await telegram.aclose()
        await core.aclose()


def main(settings: Settings) -> None:
    token = bot_token()
    if token is None:
        print(SETUP_HINT, file=sys.stderr)
        raise SystemExit(1)
    print("Telegram läuft. Beenden mit Strg+C.", file=sys.stderr)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(settings, token))
