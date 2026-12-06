"""Messsystem (M13.5): Verlauf der Eval-Ergebnisse je Version.

Pro Lauf eine JSON-Zeile mit Version, Commit, Modell und den Zahlen je Aufgabe (bestanden/Läufe).
Nie Fragen, Antworten oder Werkzeugargumente: der Verlauf ist reine Statistik.
"""

import contextlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from jarvis_core.evals.report import Report


@dataclass(frozen=True)
class Entry:
    zeit: str
    version: str
    commit: str
    modell: str
    durchlaeufe: int
    bestanden: int
    gesamt: int
    aufgaben: dict[str, tuple[int, int]]  # id -> (bestanden, Läufe)

    @property
    def rate(self) -> float:
        return self.bestanden / self.gesamt if self.gesamt else 0.0


def git_commit(repo: Path) -> str:
    """Kurzer Commit-Hash des Repos, "-" ohne Git oder außerhalb eines Repos."""
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        out = subprocess.run(  # noqa: S603
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True, text=True, timeout=5, check=True,
        )  # fmt: skip
        return out.stdout.strip() or "-"
    return "-"


def entry_from_report(report: Report, version: str, commit: str) -> Entry:
    return Entry(
        zeit=report.started.isoformat(timespec="seconds"),
        version=version,
        commit=commit,
        modell=report.model,
        durchlaeufe=report.runs,
        bestanden=report.passed_runs,
        gesamt=report.total_runs,
        aufgaben={s.task.id: (s.passed, s.runs) for s in report.summaries},
    )


def append(path: Path, entry: Entry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(
        {
            "zeit": entry.zeit, "version": entry.version, "commit": entry.commit,
            "modell": entry.modell, "durchlaeufe": entry.durchlaeufe,
            "bestanden": entry.bestanden, "gesamt": entry.gesamt,
            "aufgaben": {k: list(v) for k, v in entry.aufgaben.items()},
        },
        ensure_ascii=False,
    )  # fmt: skip
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def load(path: Path) -> list[Entry]:
    """Alle lesbaren Zeilen; beschädigte werden übersprungen."""
    entries: list[Entry] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return entries
    for line in lines:
        try:
            raw = json.loads(line)
            entries.append(
                Entry(
                    str(raw["zeit"]), str(raw["version"]), str(raw["commit"]),
                    str(raw["modell"]), int(raw["durchlaeufe"]), int(raw["bestanden"]),
                    int(raw["gesamt"]),
                    {str(k): (int(v[0]), int(v[1])) for k, v in raw["aufgaben"].items()},
                )
            )  # fmt: skip
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            continue
    return entries


def worse_tasks(previous: Entry, current: Entry) -> list[str]:
    """Aufgaben, die in beiden Läufen vorkommen und jetzt schlechter bestehen (Quote)."""
    worse: list[str] = []
    for task, (passed, runs) in current.aufgaben.items():
        before = previous.aufgaben.get(task)
        if before and before[1] and runs and passed / runs < before[0] / before[1]:
            worse.append(task)
    return sorted(worse)


def format_history(entries: list[Entry]) -> str:
    """Tabelle, älteste zuerst; Änderung gegenüber dem vorigen Lauf desselben Modells."""
    if not entries:
        return "Noch keine Messungen. `jarvis evals run` legt die erste an."
    rows = [("Zeit", "Version", "Commit", "Modell", "Erfolg", "Änderung", "Schlechter")]
    last: dict[str, Entry] = {}
    for e in entries:
        before = last.get(e.modell)
        delta = "-" if before is None else f"{(e.rate - before.rate) * 100:+.1f} Pkt"
        worse = ", ".join(worse_tasks(before, e)) if before else ""
        rows.append((e.zeit.replace("T", " "), e.version, e.commit, e.modell,
                     f"{e.bestanden}/{e.gesamt} ({e.rate:.0%})", delta, worse or "-"))  # fmt: skip
        last[e.modell] = e
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(c.ljust(widths[i]) for i, c in enumerate(r)) for r in rows)
