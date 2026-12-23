"""Beim Start am Mac fragen, ob sich das HUD auch am PC öffnen soll (Design 22.12.).

Gefragt wird nur, wenn der PC-Core antwortet. Ohne "Ja" (auch nach 20 s ohne Klick) passiert am
PC nichts. Adresse und Token kommen wie bei `pcnode` aus dem Schlüsselbund.
"""

import subprocess
from collections.abc import Callable

from mcp_servers.pcnode import server

QUESTION = (
    'display dialog "Auch auf dem PC öffnen?" with title "JARVIS" '
    'buttons {"Nein", "Ja"} default button "Nein" giving up after 20'
)


def ask_dialog() -> str:
    found = subprocess.run(  # noqa: S603
        ["/usr/bin/osascript", "-e", QUESTION],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return found.stdout


def run(send: server.Send = server.http_send, ask: Callable[[], str] = ask_dialog) -> None:
    if server.status_data(send).get("ok") is not True:
        return
    if "button returned:Ja" not in ask():
        return
    result = server.hud_data(send)
    if result.get("ok") is True:
        print(f"HUD am PC: {result['hud']}")
    else:
        print(f"HUD am PC nicht geöffnet: {result.get('fehler')}")


if __name__ == "__main__":
    run()
