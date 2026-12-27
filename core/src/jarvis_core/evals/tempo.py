"""Tempo-Messung (M14.1): Tokens pro Sekunde je Gerät und Modell, mit festen Aufträgen.

Spricht direkt mit Ollama (`/api/generate`, ohne Werkzeuge und ohne Core), damit nur das Modell
auf dem Gerät gemessen wird. Dieselben Aufträge laufen auf jedem Gerät (PC, MacBook mit Metal),
der erste Durchlauf wärmt das Modell nur auf und zählt nicht. Gespeichert werden nur Zahlen
(Gerät, Modell, Tempo), nie Fragen oder Antworten. Die Antwortqualität misst weiter
`jarvis evals live` gegen einen Core, dessen `ollama_base_url` auf das jeweilige Gerät zeigt.
"""

import json
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2

from jarvis_core.config.settings import is_private_host
from mcp_servers.ollama_names import cloud_refusal, is_cloud_model

# Feste Aufträge: kurz, mittel, lang (der lange ähnelt einer Anfrage mit Werkzeugliste).
PROMPTS: tuple[tuple[str, str], ...] = (
    ("kurz", "Wie spät ist es in Tokio, wenn es in Berlin 9 Uhr ist? Antworte in einem Satz."),
    (
        "mittel",
        "Erkläre in fünf Sätzen, warum der Himmel blau ist und warum Sonnenuntergänge rot wirken.",
    ),
    (
        "lang",
        "Du bist ein Assistent und hast diese Werkzeuge: "
        + "; ".join(
            f"werkzeug_{i}(parameter) liest oder schreibt Daten Nummer {i}" for i in range(60)
        )
        + ". Nenne in zwei Sätzen, welches Werkzeug du für einen neuen Termin nehmen würdest.",
    ),
)
MAX_NEW_TOKENS = 128
TIMEOUT_SECONDS = 600.0

Post = Callable[[str, dict[str, Any]], dict[str, Any]]


class TempoError(Exception):
    """Messung nicht möglich (deutsche Meldung)."""


@dataclass(frozen=True)
class Sample:
    auftrag: str
    antwort_tokens: int
    tokens_pro_s: float
    prompt_tokens: int
    prompt_tokens_pro_s: float
    gesamt_s: float


@dataclass(frozen=True)
class Result:
    zeit: str
    geraet: str
    modell: str
    laden_s: float  # Zeit zum Laden des Modells beim Aufwärmen
    tokens_pro_s: float  # Median über die Aufträge
    prompt_tokens_pro_s: float
    gesamt_s: float  # Mittel je Auftrag, Aufwärmen nicht eingerechnet


def native_url(base_url: str) -> str:
    """Aus der OpenAI-Adresse (…/v1) die native Ollama-Adresse; nur eigenes Netz (ADR-003)."""
    parts = urlsplit(base_url)
    if parts.scheme not in ("http", "https") or not is_private_host(parts.hostname or ""):
        raise TempoError(
            "Die Adresse muss auf diesen Rechner, das Heimnetz oder das Tailnet zeigen."
        )
    root = base_url.rstrip("/").removesuffix("/v1")
    return f"{root}/api/generate"


def http_post(url: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        reply = httpx2.post(url, json=body, timeout=TIMEOUT_SECONDS, trust_env=False)
        reply.raise_for_status()
        data: Any = reply.json()
    except (httpx2.HTTPError, ValueError) as exc:
        raise TempoError(f"Ollama antwortet nicht ({type(exc).__name__}).") from None
    if not isinstance(data, dict):
        raise TempoError("Unerwartete Antwort von Ollama.")
    return data  # pyright: ignore[reportUnknownVariableType]


def _seconds(value: Any) -> float:
    return float(value) / 1e9 if isinstance(value, int | float) else 0.0


def _tokens(value: Any) -> int:
    return int(value) if isinstance(value, int | float) else 0


def _rate(count: int, nanoseconds: Any) -> float:
    seconds = _seconds(nanoseconds)
    return count / seconds if seconds > 0 else 0.0


def _ask(post: Post, url: str, model: str, prompt: str, num_ctx: int) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_predict": MAX_NEW_TOKENS, "num_ctx": num_ctx},
    }
    return post(url, body)


def measure(
    base_url: str,
    model: str,
    geraet: str,
    num_ctx: int = 16384,
    post: Post = http_post,
    now: Callable[[], datetime] = datetime.now,
) -> Result:
    url = native_url(base_url)
    if is_cloud_model(model):
        raise TempoError(cloud_refusal(model))
    warm = _ask(post, url, model, "Sag Hallo.", num_ctx)  # lädt das Modell, zählt nicht
    loading = _seconds(warm.get("load_duration"))
    samples: list[Sample] = []
    for name, prompt in PROMPTS:
        data = _ask(post, url, model, prompt, num_ctx)
        out, prompt_n = _tokens(data.get("eval_count")), _tokens(data.get("prompt_eval_count"))
        samples.append(
            Sample(
                name, out, _rate(out, data.get("eval_duration")),
                prompt_n, _rate(prompt_n, data.get("prompt_eval_duration")),
                _seconds(data.get("total_duration")),
            )
        )  # fmt: skip
    if not any(s.antwort_tokens for s in samples):
        raise TempoError(f"Das Modell {model} hat nichts geantwortet (geladen und passend?).")
    return Result(
        zeit=now().isoformat(timespec="seconds"),
        geraet=geraet,
        modell=model,
        laden_s=round(loading, 1),
        tokens_pro_s=round(statistics.median(s.tokens_pro_s for s in samples), 1),
        prompt_tokens_pro_s=round(statistics.median(s.prompt_tokens_pro_s for s in samples), 1),
        gesamt_s=round(statistics.mean(s.gesamt_s for s in samples), 1),
    )


def append(path: Path, result: Result) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(result.__dict__, ensure_ascii=False)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def load(path: Path) -> list[Result]:
    """Alle lesbaren Zeilen; beschädigte werden übersprungen."""
    found: list[Result] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return found
    for line in lines:
        try:
            found.append(Result(**json.loads(line)))
        except (ValueError, TypeError):
            continue
    return found


def comparison(results: list[Result]) -> list[str]:
    """Tabelle: je Gerät und Modell die neueste Messung, schnellste zuerst."""
    latest: dict[tuple[str, str], Result] = {}
    for result in results:
        latest[(result.geraet, result.modell)] = result
    rows = sorted(latest.values(), key=lambda r: r.tokens_pro_s, reverse=True)
    lines = [
        f"{'Gerät':<14}{'Modell':<22}{'Tok/s':>7}{'Prompt/s':>10}{'je Auftrag':>12}{'Laden':>8}"
    ]
    lines += [
        f"{r.geraet:<14}{r.modell:<22}{r.tokens_pro_s:>7.1f}{r.prompt_tokens_pro_s:>10.0f}"
        f"{r.gesamt_s:>11.1f}s{r.laden_s:>7.1f}s"
        for r in rows
    ]
    return lines
