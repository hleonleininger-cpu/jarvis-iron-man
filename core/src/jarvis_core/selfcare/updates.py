"""Update-Prüfung (M13.8): meldet, was veraltet ist. Installiert und lädt nie etwas.

Pakete: `uv pip list --outdated` (fragt den Paketindex, PyPI). Modelle: Vergleich des lokalen
Ollama-Digests mit dem Manifest-Digest der Ollama-Registry. Beides sind Abfragen ins Internet, die
nur auf Befehl laufen (ADR-027); es gehen nur Paket- und Modellnamen raus, keine privaten Daten.
"""

import json
import re
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REGISTRY = "https://registry.ollama.ai"
_MODEL = re.compile(r"(?:([a-z0-9][a-z0-9._-]*)/)?([a-z0-9][a-z0-9._-]*)(?::([A-Za-z0-9._-]+))?")
_PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
_MANIFEST = "application/vnd.docker.distribution.manifest.v2+json"
# Ollama ist lokal: nie über einen System-Proxy ansprechen. Die Registry geht normal (Proxy ok).
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@dataclass(frozen=True)
class Update:
    kind: str  # "paket" oder "modell"
    name: str
    current: str
    latest: str


def outdated_packages(project_dir: Path, python: str) -> list[Update] | None:
    """Veraltete Python-Pakete; None, wenn die Prüfung nicht lief (uv fehlt, kein Netz)."""
    try:
        run = subprocess.run(  # noqa: S603
            ["uv", "pip", "list", "--outdated", "--format", "json", "--python", python],  # noqa: S607
            cwd=project_dir, capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
        raw: object = json.loads(run.stdout) if run.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(raw, list):
        return None
    found: list[Update] = []
    for item in raw:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, dict):
            continue
        entry: dict[str, object] = item  # pyright: ignore[reportUnknownVariableType]
        name, current, latest = (
            str(entry.get(k, "")) for k in ("name", "version", "latest_version")
        )
        if _PACKAGE.fullmatch(name) and current and latest:
            found.append(Update("paket", name, current, latest))
    return sorted(found, key=lambda u: u.name.lower())


def local_models(base_url: str, timeout: float = 3.0) -> list[tuple[str, str]] | None:
    """(Name, Digest) der installierten Modelle von Ollama; None, wenn Ollama nicht antwortet."""
    root = base_url.rstrip("/").removesuffix("/v1")
    try:
        with _LOCAL.open(f"{root}/api/tags", timeout=timeout) as resp:  # noqa: S310
            data: object = json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None
    models: object = data.get("models") if isinstance(data, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    result: list[tuple[str, str]] = []
    for item in models if isinstance(models, list) else []:  # pyright: ignore[reportUnknownVariableType]
        if isinstance(item, dict) and item.get("name") and item.get("digest"):  # pyright: ignore[reportUnknownMemberType]
            result.append((str(item["name"]), str(item["digest"])))  # pyright: ignore[reportUnknownArgumentType]
    return result


def registry_digest(model: str, timeout: float = 10.0) -> str | None:
    """Manifest-Digest eines Modells in der Ollama-Registry; None bei Fehler oder fremdem Namen."""
    match = _MODEL.fullmatch(model)
    if not match:
        return None
    namespace, name, tag = match.group(1) or "library", match.group(2), match.group(3) or "latest"
    request = urllib.request.Request(  # noqa: S310
        f"{REGISTRY}/v2/{namespace}/{name}/manifests/{tag}",
        method="HEAD", headers={"Accept": _MANIFEST},
    )  # fmt: skip
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310
            # Die Ollama-Registry nennt den Digest im eigenen Header (geprüft 12/2026), andere
            # Docker-Registries im Standard-Header.
            digest = resp.headers.get("Docker-Content-Digest") or resp.headers.get(
                "Ollama-Content-Digest", ""
            )
    except (urllib.error.URLError, OSError, TimeoutError):
        return None
    return digest.removeprefix("sha256:") or None


def outdated_models(
    installed: list[tuple[str, str]],
    fetch: Callable[[str], str | None] | None = None,
) -> tuple[list[Update], list[str]]:
    """(veraltete Modelle, nicht prüfbare Namen). Verglichen werden die ersten 12 Zeichen."""
    lookup = fetch or registry_digest
    outdated: list[Update] = []
    unknown: list[str] = []
    for name, digest in installed:
        remote = lookup(name)
        if remote is None:
            unknown.append(name)
        elif not remote.startswith(digest.removeprefix("sha256:")[:12]):
            outdated.append(Update("modell", name, digest[:12], remote[:12]))
    return outdated, unknown


def format_report(
    packages: list[Update] | None,
    models: list[Update] | None,
    unknown: list[str],
    checked: int | None = None,
) -> str:
    """`checked`: Zahl der installierten Modelle; so heißt es nie "alles aktuell", wenn keines
    prüfbar war."""
    lines: list[str] = []
    if packages is None:
        lines.append(
            "Python-Pakete: Prüfung nicht möglich "
            "(uv fehlt, kein Netz oder Zeitüberschreitung; nochmal versuchen)."
        )
    elif packages:
        lines.append(f"Python-Pakete mit neuerer Version ({len(packages)}):")
        lines += [f"  {u.name}: {u.current} -> {u.latest}" for u in packages]
        lines.append(
            "  Aktualisieren erst nach Rückfrage und Tests: `uv lock --upgrade-package <Name>`"
        )
    else:
        lines.append("Python-Pakete: alles aktuell.")
    if models is None:
        lines.append("Modelle: Ollama läuft nicht, nichts geprüft.")
    elif models:
        lines.append(f"Modelle mit neuerer Fassung ({len(models)}):")
        lines += [f"  {u.name}: {u.current} -> {u.latest}" for u in models]
        lines.append("  Laden mit `ollama pull <Name>`; danach `jarvis evals run` vergleichen.")
    elif checked is not None and unknown and len(unknown) >= checked:
        lines.append("Modelle: keines ließ sich prüfen.")
    elif unknown:
        lines.append("Modelle: alle prüfbaren sind aktuell.")
    else:
        lines.append("Modelle: alles aktuell.")
    if unknown:
        lines.append(
            "Nicht prüfbar (Registry nicht erreichbar oder lokales Modell): " + ", ".join(unknown)
        )
    lines.append("Es wurde nichts installiert oder geladen.")
    return "\n".join(lines)
