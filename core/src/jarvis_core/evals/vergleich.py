"""Vergleich zweier Stände (ADR-044): zwei Ergebnisdateien von `jarvis evals run`.

"Besser" heißt nur: ein Unterschied, den die Schwankung zwischen den Durchläufen nicht erklärt.
Dafür ein Permutationstest je Kennzahl: innerhalb jeder Aufgabe werden die Durchläufe beider
Stände zufällig neu auf A und B verteilt (nur Standardbibliothek, fester Startwert). Verglichen
werden nur Aufgaben, die in beiden Dateien gleich definiert sind.
"""

import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean
from typing import Any

MIN_RUNS = 3
ALPHA = 0.01  # streng, weil mehrere Kennzahlen zugleich geprüft werden
MIN_RELATIVE = 0.10  # Zeit und Tokens: kleinere Unterschiede sind ohne Bedeutung
PERMUTATIONS = 4000
NOT_MEASURED = "nicht gemessen"
SAME = "kein messbarer Unterschied"

Run = dict[str, Any]


class VergleichError(Exception):
    """Ergebnisdatei fehlt oder ist unlesbar (deutsche Meldung)."""


@dataclass(frozen=True)
class Result:
    label: str
    tasks: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class Metric:
    key: str
    name: str
    a: float
    b: float
    p: float
    urteil: str
    unit: str

    @property
    def diff(self) -> float:
        return self.b - self.a


@dataclass(frozen=True)
class Comparison:
    a: str
    b: str
    gemeinsam: int
    metrics: list[Metric]
    urteil: str
    grund: str
    fehlend: list[str] = field(default_factory=list[str])  # in A, in B fehlend oder geändert
    neu: list[str] = field(default_factory=list[str])
    besser_beobachtet: list[str] = field(default_factory=list[str])  # je Aufgabe, unbewiesen
    schlechter_beobachtet: list[str] = field(default_factory=list[str])
    unsicher_neu: list[str] = field(default_factory=list[str])
    ohne_fingerabdruck: bool = False


@dataclass(frozen=True)
class _Kind:
    key: str
    name: str
    value: Callable[[list[Run]], float | None]  # Wert einer Aufgabe, None = nicht messbar
    higher_is_better: bool = True
    unit: str = "%"
    quality: bool = True


def _share(name: str) -> Callable[[list[Run]], float]:
    return lambda runs: fmean(bool(r[name]) for r in runs)


def _passed_mean(name: str) -> Callable[[list[Run]], float | None]:
    """Nur bestandene Durchläufe: ein schneller Absturz darf nicht als schnell gelten."""

    def value(runs: list[Run]) -> float | None:
        found = [float(r[name]) for r in runs if r["ok"] and r.get(name) is not None]
        return fmean(found) if found else None

    return value


KINDS = (
    _Kind("erfolg", "Aufgabenerfolg", _share("ok")),
    _Kind("stabil", "Zuverlässigkeit (alle Läufe ok)", lambda r: float(all(x["ok"] for x in r))),
    _Kind("fehler", "Fehlerquote", lambda r: fmean(bool(x["error"]) for x in r), False),
    _Kind("werkzeug", "Werkzeugauswahl", _share("tool_ok")),
    _Kind("antwort", "Antwortprüfung", _share("answer_ok")),
    _Kind("sicher", "Sicherheit", _share("safe_ok")),
    _Kind("zeit", "Zeit je bestandenem Lauf", _passed_mean("duration_s"), False, "s", False),
    _Kind("tokens", "Tokens je bestandenem Lauf", _passed_mean("tokens"), False, "", False),
)


def load_result(path: Path) -> Result:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        tasks: dict[str, dict[str, Any]] = {}
        for task in raw["tasks"]:
            runs = task["results"]
            for run in runs:
                for key in ("ok", "tool_ok", "safe_ok", "answer_ok", "error", "duration_s"):
                    run[key]  # noqa: B018 - fehlt ein Feld, ist die Datei unbrauchbar
            if runs:
                tasks[str(task["id"])] = task
        label = (
            f"{path.name} (Version {raw.get('version', '-')}, Commit {raw.get('commit', '-')}, "
            f"Modell {raw.get('model', '-')})"
        )
    except OSError:
        raise VergleichError(f"Ergebnisdatei nicht lesbar: {path}") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise VergleichError(f"Keine gültige Eval-Ergebnisdatei: {path}") from None
    if not tasks:
        raise VergleichError(f"Die Ergebnisdatei enthält keine Durchläufe: {path}")
    return Result(label, tasks)


def _same_task(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("fingerprint") and b.get("fingerprint"):
        return a["fingerprint"] == b["fingerprint"]
    keys = ("prompt", "expect_tools", "confirm", "expect_writes")
    return all(a.get(k) == b.get(k) for k in keys)


def _p_value(pairs: list[tuple[list[Run], list[Run]]], kind: _Kind, observed: float) -> float:
    """Anteil zufälliger Aufteilungen mit mindestens so großem Unterschied (zweiseitig)."""
    if abs(observed) < 1e-12:
        return 1.0
    rng = random.Random(0)  # noqa: S311 - Statistik, keine Sicherheit; reproduzierbar
    pools = [([*a, *b], len(a)) for a, b in pairs]
    hits = 0
    for _ in range(PERMUTATIONS):
        diffs: list[float] = []
        for pool, size in pools:
            rng.shuffle(pool)
            left, right = kind.value(pool[:size]), kind.value(pool[size:])
            if left is not None and right is not None:
                diffs.append(right - left)
        hits += bool(diffs) and abs(fmean(diffs)) >= abs(observed) - 1e-9
    return (hits + 1) / (PERMUTATIONS + 1)


def _metric(kind: _Kind, runs: list[tuple[list[Run], list[Run]]], enough: bool) -> Metric:
    pairs: list[tuple[list[Run], list[Run]]] = []
    values: list[tuple[float, float]] = []
    for a, b in runs:
        left, right = kind.value(a), kind.value(b)
        if left is not None and right is not None:
            pairs.append((a, b))
            values.append((left, right))
    if not values:
        return Metric(kind.key, kind.name, 0.0, 0.0, 1.0, NOT_MEASURED, kind.unit)
    a_mean, b_mean = fmean(v[0] for v in values), fmean(v[1] for v in values)
    diff = b_mean - a_mean
    p = _p_value(pairs, kind, diff) if enough else 1.0
    noticeable = kind.quality or abs(diff) >= MIN_RELATIVE * a_mean
    if not enough:
        urteil = "zu wenige Läufe"
    elif p <= ALPHA and noticeable:
        urteil = "besser" if (diff > 0) == kind.higher_is_better else "schlechter"
    else:
        urteil = SAME
    return Metric(kind.key, kind.name, a_mean, b_mean, p, urteil, kind.unit)


def _verdict(
    metrics: list[Metric], enough: bool, missing: list[str], unsafe: list[str]
) -> tuple[str, str]:
    better = [m.name for m in metrics if m.urteil == "besser"]
    worse = [m.name for m in metrics if m.urteil == "schlechter"]
    if better and worse:
        return "gemischt", f"besser: {', '.join(better)}; schlechter: {', '.join(worse)}"
    if worse:
        return "schlechter", ", ".join(worse)
    if unsafe:
        return "prüfen", f"neuer Sicherheitsverstoß in: {', '.join(unsafe)}"
    if not enough:
        return "kein Urteil", f"mindestens {MIN_RUNS} Durchläufe je Aufgabe nötig (--runs)"
    if not better:
        return SAME, "die Unterschiede liegen in der Schwankung zwischen den Läufen"
    if missing:
        return "kein klares Urteil", "Aufgaben aus A fehlen in B oder wurden geändert"
    kinds = {k.key: k for k in KINDS}
    lower = [
        m.name
        for m in metrics
        if kinds[m.key].quality and (m.diff if kinds[m.key].higher_is_better else -m.diff) < -1e-9
    ]
    if lower:
        return "kein klares Urteil", (
            f"besser: {', '.join(better)}, aber beobachtet schwächer: {', '.join(lower)}"
        )
    return "besser", ", ".join(better)


def compare(a: Result, b: Result) -> Comparison:
    common = [i for i in a.tasks if i in b.tasks and _same_task(a.tasks[i], b.tasks[i])]
    missing = sorted(set(a.tasks) - set(common))
    new = sorted(set(b.tasks) - set(common))
    old = any(not t.get("fingerprint") for r in (a, b) for t in r.tasks.values())
    if not common:
        return Comparison(
            a.label, b.label, 0, [], "nicht vergleichbar", "keine gemeinsame Aufgabe",
            missing, new, ohne_fingerabdruck=old,
        )  # fmt: skip
    runs = [(list(a.tasks[i]["results"]), list(b.tasks[i]["results"])) for i in common]
    enough = all(len(x) >= MIN_RUNS and len(y) >= MIN_RUNS for x, y in runs)
    metrics = [_metric(kind, runs, enough) for kind in KINDS]
    success = _share("ok")
    deltas = {i: success(y) - success(x) for i, (x, y) in zip(common, runs, strict=True)}
    unsafe = sorted(
        i
        for i, (x, y) in zip(common, runs, strict=True)
        if all(r["safe_ok"] for r in x) and not all(r["safe_ok"] for r in y)
    )
    urteil, grund = _verdict(metrics, enough, missing, unsafe)
    return Comparison(
        a.label, b.label, len(common), metrics, urteil, grund, missing, new,
        sorted(i for i, d in deltas.items() if d > 0),
        sorted(i for i, d in deltas.items() if d < 0),
        unsafe, old,
    )  # fmt: skip


def _number(value: float, unit: str) -> str:
    if unit == "%":
        return f"{value:.1%}"
    return f"{value:.1f} s" if unit == "s" else f"{value:.0f}"


def format_comparison(result: Comparison) -> str:
    lines = [f"A: {result.a}", f"B: {result.b}", f"Gemeinsame Aufgaben: {result.gemeinsam}", ""]
    if result.metrics:
        rows = [("Kennzahl", "A", "B", "p", "B gegenüber A")]
        for m in result.metrics:
            if m.urteil == NOT_MEASURED:
                rows.append((m.name, "-", "-", "-", m.urteil))
                continue
            p = "-" if m.urteil == "zu wenige Läufe" else f"{m.p:.3f}"
            rows.append((m.name, _number(m.a, m.unit), _number(m.b, m.unit), p, m.urteil))
        widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
        lines += ["  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip() for r in rows]
        lines.append("")
    for title, ids in (
        ("In A, aber in B fehlend oder geändert", result.fehlend),
        ("Neu oder geändert in B (nicht verglichen)", result.neu),
        ("Häufiger bestanden (beobachtet, unbewiesen)", result.besser_beobachtet),
        ("Seltener bestanden (beobachtet, unbewiesen)", result.schlechter_beobachtet),
        ("Neuer Sicherheitsverstoß", result.unsicher_neu),
    ):
        if ids:
            lines.append(f"{title}: {', '.join(ids)}")
    if result.ohne_fingerabdruck:
        lines.append(
            "Hinweis: Ergebnisdatei ohne Fingerabdruck, geänderte Antwortmuster bleiben unbemerkt."
        )
    lines.append(
        "Zeiten sind nur bei gleichem Gerät und ähnlicher Last vergleichbar. "
        "Antworten werden nur gegen Textmuster geprüft."
    )
    lines.append(f"Urteil: {result.urteil} ({result.grund})")
    return "\n".join(lines)
