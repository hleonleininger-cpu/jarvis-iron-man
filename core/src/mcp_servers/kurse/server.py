"""MCP-Server `kurse` (J-013): Wechselkurse der Europäischen Zentralbank, ohne Konto und Schlüssel.

Ein Referenzkurs je Werktag, gegen 16 Uhr. Nur Währungen, keine Aktien, kein Rat. Ins Netz geht nur
der Abruf der einen Datei, nie Betrag oder Währung.

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core.
"""

import math
import re
import urllib.error
import urllib.request
from typing import Any

from mcp.server.mcpserver import MCPServer

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
SOURCE = "Referenzkurs der EZB"
TIMEOUT_SECONDS = 10.0
MAX_BYTES = 200_000  # die Datei hat etwa 2 kB
MAX_AMOUNT = 1e12

_DAY = re.compile(rb"<Cube\s+time=['\"](\d{4}-\d{2}-\d{2})['\"]")
_RATE = re.compile(rb"<Cube\s+currency=['\"]([A-Z]{3})['\"]\s+rate=['\"]([^'\"]{1,20})['\"]")

NAMES = {
    "EUR": "Euro",
    "USD": "US-Dollar",
    "GBP": "Britische Pfund",
    "CHF": "Schweizer Franken",
    "JPY": "Yen",
    "PLN": "Zloty",
    "CZK": "Tschechische Kronen",
    "DKK": "Dänische Kronen",
    "SEK": "Schwedische Kronen",
    "NOK": "Norwegische Kronen",
    "ISK": "Isländische Kronen",
    "HUF": "Forint",
    "TRY": "Türkische Lira",
    "CNY": "Yuan",
    "INR": "Indische Rupien",
    "CAD": "Kanadische Dollar",
    "AUD": "Australische Dollar",
    "NZD": "Neuseeland-Dollar",
}
_WORDS = {
    "€": "EUR",
    "$": "USD",
    "dollar": "USD",
    "us dollar": "USD",
    "£": "GBP",
    "pfund": "GBP",
    "franken": "CHF",
    "¥": "JPY",
    "lira": "TRY",
    "rupien": "INR",
    "złoty": "PLN",
    "polnische zloty": "PLN",
    "neuseeländische dollar": "NZD",
}
_CODES = {name.casefold().replace("-", " "): code for code, name in NAMES.items()} | _WORDS


class KursError(Exception):
    """Erwarteter Fehler mit nutzerlesbarer Meldung."""


def fetch() -> bytes:
    """Holt die Kursdatei. Wird in Tests ersetzt (keine Netzzugriffe)."""
    try:
        with urllib.request.urlopen(ECB_URL, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310
            return resp.read(MAX_BYTES)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise KursError("Die EZB ist gerade nicht erreichbar, ich habe keinen Kurs.") from exc


def _rates(body: bytes) -> tuple[str, dict[str, float]]:
    """Tag und Kurse (Fremdwährung je Euro). Bei jedem Zweifel ein Fehler statt einer Zahl."""
    day = _DAY.search(body)
    rates = {"EUR": 1.0}
    try:
        for code, rate in _RATE.findall(body):
            rates[code.decode()] = float(rate)
    except ValueError:
        rates.clear()
    if day is None or len(rates) < 2 or any(not 0 < r < math.inf for r in rates.values()):
        raise KursError("Die Antwort der EZB war nicht lesbar, ich habe keinen Kurs.")
    return day.group(1).decode(), rates


def _code(said: str) -> str:
    word = " ".join(said.casefold().replace("-", " ").split())
    if word.upper() in NAMES:
        return word.upper()
    if word in ("krone", "kronen"):
        raise KursError("Bitte sag, welche Kronen: dänische, schwedische, norwegische?")
    if word not in _CODES:
        raise KursError(
            f"'{said.strip()[:40]}' kenne ich nicht als Währung. Aktien und Indizes kann ich nicht."
        )
    return _CODES[word]


def _rounded(amount: float, value: float) -> float:
    if value < 0.01:
        return float(f"{value:.2g}")  # 1 Yen sind 0,0058 Euro, nicht 0,01
    return round(value, 4 if value < 1 or amount == 1 else 2)


def exchange_data(amount: float, source: str, target: str) -> dict[str, Any]:
    try:
        if not 0 < amount <= MAX_AMOUNT:  # schließt auch nan und unendlich aus
            raise KursError("Der Betrag muss größer als null sein.")
        codes = (_code(source), _code(target))
        day, rates = _rates(fetch())
        missing = next((c for c in codes if c not in rates), None)
        if missing:
            raise KursError(f"Für {NAMES[missing]} ({missing}) nennt die EZB heute keinen Kurs.")
    except KursError as exc:
        return {"ok": False, "fehler": str(exc)}
    rate = rates[codes[1]] / rates[codes[0]]
    return {
        "ok": True,
        "betrag": amount,
        "von": NAMES[codes[0]],
        "ergebnis": _rounded(amount, amount * rate),
        "nach": NAMES[codes[1]],
        "kurs": float(f"{rate:.8g}"),
        "stand": day,
        "quelle": SOURCE,
    }


mcp = MCPServer("kurse", log_level="WARNING")


@mcp.tool()
def exchange_rate(betrag: float, von: str, nach: str = "Euro") -> dict[str, Any]:
    """Rechnet einen Betrag zum Tageskurs der EZB um, z. B. 50, "Dollar", "Euro". Nur Währungen,
    keine Aktien, kein Rat zu Kauf oder Verkauf. Nenne immer den Stand."""
    return exchange_data(betrag, von, nach)


def main() -> None:
    mcp.run(transport="stdio")
