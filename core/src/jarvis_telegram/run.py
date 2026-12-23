"""`jarvis telegram run` und `jarvis discord run`: Boten-Client aus Konfiguration und
Schlüsselbund."""

import asyncio
import contextlib
import sys

from jarvis_core.config import Settings
from jarvis_core.secrets import SecretsError, read_secret_field
from jarvis_telegram.bot import Bot, Telegram
from jarvis_telegram.discord import Discord, DiscordError
from jarvis_telegram.voice import load_listener
from jarvis_voice.core_client import HttpCoreClient

SETUP_HINT = (
    "Kein Bot-Token: bei @BotFather in Telegram einen Bot anlegen, dann selbst "
    "`jarvis secrets set telegram_token` eingeben."
)
DISCORD_HINT = (
    "Discord ist nicht eingerichtet: unter discord.com/developers einen Bot anlegen und auf einen "
    "eigenen Server einladen, dann selbst `jarvis secrets set discord_token` eingeben und in "
    "jarvis.toml unter [discord] deine user_id eintragen."
)


def bot_token(name: str = "telegram_token") -> str | None:
    with contextlib.suppress(SecretsError):
        return read_secret_field(name, "token") or None
    return None


async def serve(settings: Settings, token: str) -> None:
    telegram = Telegram(token)
    core = HttpCoreClient(settings.voice.core_url, bot_token("api_token"), kind="telegram")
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


async def serve_discord(settings: Settings, token: str, user_id: int) -> None:
    discord = Discord(token, user_id)
    core = HttpCoreClient(settings.voice.core_url, bot_token("api_token"), kind="discord")
    try:
        await discord.open()
        listen = load_listener(settings)
        await Bot(discord, core, user_id, listen=listen, name="Discord").run()
    finally:
        await discord.aclose()
        await core.aclose()


def main_discord(settings: Settings) -> None:
    token, user_id = bot_token("discord_token"), settings.discord.user_id
    if token is None or user_id is None:
        print(DISCORD_HINT, file=sys.stderr)
        raise SystemExit(1)
    print("Discord läuft. Beenden mit Strg+C.", file=sys.stderr)
    try:
        asyncio.run(serve_discord(settings, token, user_id))
    except DiscordError as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        pass
