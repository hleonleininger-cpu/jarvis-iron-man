"""CLI: jarvis serve | chat | doctor | tools | secrets | evals | audit."""

import asyncio
import errno
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import tomllib
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import typer
import uvicorn
from pydantic import ValidationError

from jarvis_core.agent import (
    Answered,
    ChatError,
    ChatService,
    ConfirmationBroker,
    ConfirmRequested,
    Notice,
    Progress,
    ReminderWatcher,
    TextDelta,
    ToolUsed,
    befehle,
    build_service,
    cloud,
    diagnose,
    resolve_model_name,
)
from jarvis_core.agent.geraete import RIGHTS, DeviceRegistry
from jarvis_core.api.ton import Transcribe
from jarvis_core.audit import AuditError, AuditLog
from jarvis_core.cli import autostart as autostart_task
from jarvis_core.cli import selfcare as selfcare_cli
from jarvis_core.cli import wache
from jarvis_core.config import (
    ConfigFileMissing,
    Settings,
    config_path,
    configure_logging,
    load_settings,
)
from jarvis_core.evals import (
    EvalAbort,
    EvalTask,
    EvalTaskError,
    RunResult,
    default_evals_dir,
    format_table,
    load_tasks,
    run_evals,
    save_report,
)
from jarvis_core.hardware import (
    HardwareInfo,
    check_ollama,
    detect_hardware,
    is_installed,
    power,
    recommend,
)
from jarvis_core.secrets import (
    SECRETS,
    SecretsError,
    delete_secret,
    generate_secret,
    read_secret_field,
    secret_state,
    store_secret,
)
from mcp_servers.ollama_names import cloud_refusal, is_cloud_model

app = typer.Typer(help="JARVIS Core", no_args_is_help=True, add_completion=False)


@app.callback()
def _tolerant_output() -> None:
    """Zeichen, die die Ausgabe-Kodierung nicht kennt (z. B. Emoji bei cp1252 unter Windows,
    wenn die Ausgabe umgeleitet ist), werden ersetzt statt den Befehl abzubrechen."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(errors="replace")


audit_app = typer.Typer(help="Audit-Log", no_args_is_help=True)
app.add_typer(audit_app, name="audit")
tools_app = typer.Typer(help="MCP-Werkzeuge", no_args_is_help=True)
evals_app = typer.Typer(
    help="Eval-Harness: Zuverlässigkeit der Werkzeugwahl messen", no_args_is_help=True
)
app.add_typer(evals_app, name="evals")
evals_app.command("verlauf")(selfcare_cli.evals_history)
secrets_app = typer.Typer(help="Zugangsdaten im OS-Schlüsselbund", no_args_is_help=True)
app.add_typer(secrets_app, name="secrets")
devices_app = typer.Typer(help="Eigene Geräte und ihre Token (ADR-047)", no_args_is_help=True)
app.add_typer(devices_app, name="geraete")
app.add_typer(tools_app, name="tools")
browser_app = typer.Typer(help="Browser-Steuerung (M5.5)", no_args_is_help=True)
app.add_typer(browser_app, name="browser")
spotify_app = typer.Typer(help="Spotify-Anmeldung (ADR-026)", no_args_is_help=True)
app.add_typer(spotify_app, name="spotify")
voice_app = typer.Typer(help="Sprachsteuerung (M2)", no_args_is_help=True)
app.add_typer(voice_app, name="voice")
telegram_app = typer.Typer(help="Telegram-Kanal (M17.9, ADR-038)", no_args_is_help=True)
app.add_typer(telegram_app, name="telegram")
discord_app = typer.Typer(help="Discord-Kanal (M17.15, ADR-039)", no_args_is_help=True)
app.add_typer(discord_app, name="discord")
notion_app = typer.Typer(help="Notion einrichten (nur Lesen)", no_args_is_help=True)
app.add_typer(notion_app, name="notion")
app.add_typer(selfcare_cli.backup_app, name="backup")
app.add_typer(selfcare_cli.umzug_app, name="umzug")
app.command("abgleich")(selfcare_cli.sync_command)
app.command("analyse")(selfcare_cli.analyse_command)
app.command("wiederaufbau")(selfcare_cli.rebuild_command)
app.command("updates")(selfcare_cli.updates_command)


@voice_app.command("status")
def voice_status() -> None:
    """Zeigt Einstellungen, Erreichbarkeit des Cores und die installierten Sprachpakete."""
    from jarvis_voice import cli as voice_cli

    voice_cli.status(_settings(INTERACTIVE_LOG_LEVEL))


@voice_app.command("setup")
def voice_setup(
    nur: list[str] = typer.Option([], "--nur", help="nur diese Modellgruppen (z. B. whisper_base)"),
    ja: bool = typer.Option(False, "--ja", help="ohne Rückfrage laden"),
) -> None:
    """Lädt die Sprachmodelle ausdrücklich herunter und prüft sie (einziger Netzzugriff)."""
    from jarvis_voice import cli as voice_cli

    voice_cli.setup_command(_settings(INTERACTIVE_LOG_LEVEL), nur, ja)


@voice_app.command("doctor")
def voice_doctor(
    tief: bool = typer.Option(False, "--tief", help="auch alle Prüfsummen neu berechnen"),
) -> None:
    """Prüft Pakete, Modelle, Audiogeräte und macht eine Funktionsprobe."""
    from jarvis_voice import cli as voice_cli

    voice_cli.doctor_command(_settings(INTERACTIVE_LOG_LEVEL), tief)


@voice_app.command("bench")
def voice_bench(runs: int = typer.Option(3, "--runs", min=1, max=20)) -> None:
    """Misst die Antwortzeit je Stufe (nur Zeiten, keine Inhalte)."""
    from jarvis_voice import cli as voice_cli

    voice_cli.bench_command(_settings(INTERACTIVE_LOG_LEVEL), runs)


@telegram_app.command("run")
def telegram_run() -> None:
    """Beantwortet deine Telegram-Nachrichten, solange es läuft (Strg+C beendet)."""
    from jarvis_telegram import run as telegram_run_module

    telegram_run_module.main(_settings(INTERACTIVE_LOG_LEVEL))


@discord_app.command("run")
def discord_run() -> None:
    """Beantwortet deine Direktnachrichten bei Discord, solange es läuft (Strg+C beendet)."""
    from jarvis_telegram import run as telegram_run_module

    telegram_run_module.main_discord(_settings(INTERACTIVE_LOG_LEVEL))


@voice_app.command("run")
def voice_run() -> None:
    """Startet die Sprachsteuerung mit Mikrofon und Lautsprecher (Strg+C beendet)."""
    from jarvis_voice import run as voice_run_module

    voice_run_module.main(_settings(INTERACTIVE_LOG_LEVEL))


@voice_app.command("anlernen")
def voice_enroll() -> None:
    """Nimmt deine Stimme auf (5 Sätze) und speichert nur einen Vektor für die Sprecherprüfung."""
    from jarvis_voice import cli as voice_cli

    voice_cli.speaker_enroll_command(_settings(INTERACTIVE_LOG_LEVEL))


@voice_app.command("vergessen")
def voice_forget() -> None:
    """Löscht das Sprecherprofil."""
    from jarvis_voice import cli as voice_cli

    voice_cli.speaker_forget_command(_settings(INTERACTIVE_LOG_LEVEL))


@voice_app.command("text")
def voice_text() -> None:
    """Gesprächslogik ohne Mikrofon: eingetippte Zeilen gelten als gesprochen (zum Ausprobieren)."""
    from jarvis_voice import cli as voice_cli

    voice_cli.text_mode(_settings(INTERACTIVE_LOG_LEVEL))


# Interaktive Befehle melden Fehler selbst in Klartext; Warnungen als JSON-Zeile wären doppelt.
INTERACTIVE_LOG_LEVEL = "ERROR"
OLLAMA_DEFAULT_CONTEXT = 4096  # ohne OLLAMA_CONTEXT_LENGTH nutzt Ollama über /v1 diesen Wert
# Beim Beenden so lange auf laufende Antworten warten. `/v1/events` endet nie von selbst: ohne Frist
# blieb der Core nach Strg+C am Leben, und HUD und Sprachclient hingen am alten Prozess.
SHUTDOWN_SECONDS = 5


def _audit(path: Path) -> AuditLog:
    """Audit-Log öffnen; ist es nicht nutzbar, klare Meldung statt Traceback (und kein Betrieb)."""
    try:
        return AuditLog(path)
    except AuditError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None


def _settings(log_level: str | None = None) -> Settings:
    try:
        settings = load_settings()
    except ConfigFileMissing as exc:
        typer.echo(f"Ungültige Konfiguration: {exc}", err=True)
        raise typer.Exit(2) from None
    except (
        tomllib.TOMLDecodeError
    ) as exc:  # Tippfehler in jarvis.toml: Zeile nennen, kein Traceback
        typer.echo(f"Ungültige Konfiguration ({config_path().resolve()}): {exc}", err=True)
        raise typer.Exit(2) from None
    except OSError as exc:
        typer.echo(f"Konfiguration nicht lesbar ({config_path().resolve()}): {exc}", err=True)
        raise typer.Exit(2) from None
    except ValidationError as exc:
        for err in exc.errors():
            where = ".".join(str(p) for p in err["loc"]) or "Konfiguration"
            msg = err["msg"].removeprefix("Value error, ")
            typer.echo(f"Ungültige Konfiguration ({where}): {msg}", err=True)
        raise typer.Exit(2) from None
    configure_logging(log_level or settings.log_level)
    return settings


# Vorlage im Repository (core/jarvis.example.toml); `jarvis init` kopiert sie.
PROJECT_DIR = Path(__file__).resolve().parents[3]  # Ordner core (pyproject.toml)
EXAMPLE_CONFIG = PROJECT_DIR / "jarvis.example.toml"


@app.command()
def init() -> None:
    """Legt jarvis.toml aus der Vorlage an (überschreibt nie) und nennt die nächsten Schritte."""
    target = config_path()
    if target.exists():
        typer.echo(f"{target.resolve()} gibt es schon; es wurde nichts geändert.", err=True)
        raise typer.Exit(1)
    if not EXAMPLE_CONFIG.is_file():
        typer.echo(f"Vorlage nicht gefunden: {EXAMPLE_CONFIG}", err=True)
        raise typer.Exit(1)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(EXAMPLE_CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    rec = recommend(detect_hardware())
    typer.echo(f"Angelegt: {target.resolve()}")
    typer.echo("Nächste Schritte:")
    for step in (
        f"{rec.pull_command}   (empfohlen für diesen Rechner: {rec.reason})",
        "Umgebungsvariable OLLAMA_CONTEXT_LENGTH=8192 setzen und Ollama neu starten   "
        "(die Vorlage rechnet mit 8192 Tokens)",
        "jarvis secrets set apple_caldav   (Kalender, optional)",
        "jarvis secrets set mail   (iCloud-Mail, optional; Block in jarvis.toml einschalten)",
        "jarvis secrets set notion   (und Datenbank-IDs in jarvis.toml eintragen, optional)",
        "jarvis doctor   (prüft alles)",
        "jarvis chat   oder   jarvis serve",
    ):
        typer.echo(f"  {step}")


@app.command()
def serve(
    open_browser: Annotated[
        bool, typer.Option("--open", help="Web-Oberfläche danach im Browser öffnen")
    ] = False,
) -> None:
    """Startet den Core-Server (Standard: nur 127.0.0.1) mit Web-Oberfläche."""
    settings = _settings()
    _warn_about_context(settings)
    from jarvis_core.api import create_app
    from jarvis_core.api.app import token_required

    token: str | None = None
    if settings.phone_host and not token_required(settings):
        settings, token = _phone_access(settings)
    if token_required(settings):
        try:
            token = read_secret_field("api_token", "token")
        except SecretsError as exc:
            typer.echo(f"Fehler: {exc}", err=True)
            raise typer.Exit(1) from None
        if token is None:
            typer.echo(
                "Dieser Server ist nicht nur lokal erreichbar und braucht ein Zugangstoken. "
                "Erzeugen mit: jarvis secrets generate api_token",
                err=True,
            )
            raise typer.Exit(wache.CANNOT_START)
    # Erst die Konfiguration (Token), dann die Umgebung (Port): fehlendes Token ist unabhängig
    # davon, was sonst auf dem Rechner läuft.
    _ensure_port_free(settings.host, settings.port)
    try:
        app_ = create_app(settings, api_token=token, transcribe=_device_transcribe(settings))
    except AuditError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None
    # uvicorn bleibt still (log_config=None): ohne diese Zeile sähe man nach dem Start nichts.
    typer.echo(
        f"JARVIS Core läuft auf http://{_url_host(settings.host)}:{settings.port} "
        f"(Modell {resolve_model_name(settings)}"
        f"{', Zugang nur mit Token' if token else ''}). Web-Oberfläche: dieselbe Adresse im "
        "Browser. Beenden mit Strg+C.",
        err=True,
    )
    if open_browser:
        url = f"http://{_url_host(settings.host)}:{settings.port}/"
        # Erst öffnen, wenn uvicorn lauscht; ein Timer reicht dafür (Start dauert < 1 s).
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    threading.Thread(target=_maintain_memory, args=(settings,), daemon=True).start()
    # Prozessnummer für `jarvis stop`: der Not-Aus beendet einen hängenden Server darüber.
    pid_file = _pid_file(settings)
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    try:
        if settings.phone_host:  # zwei Adressen: dieser Rechner und das Handy
            access = "mit Token" if settings.phone_token else "OHNE Token, für jedes Tailnet-Gerät"
            typer.echo(
                f"Handy: http://{settings.phone_host}:{settings.port} (Zugang {access}).",
                err=True,
            )
            sockets = [_listen(settings.host, settings.port)]
            sockets.append(_listen(settings.phone_host, settings.port))
            config = uvicorn.Config(
                app_, log_config=None, timeout_graceful_shutdown=SHUTDOWN_SECONDS
            )
            uvicorn.Server(config).run(sockets=sockets)
        else:
            uvicorn.run(
                app_,
                host=settings.host,
                port=settings.port,
                log_config=None,
                timeout_graceful_shutdown=SHUTDOWN_SECONDS,
            )
    finally:
        with suppress(OSError, ValueError):
            # Ein inzwischen neu gestarteter Server hat die Datei schon überschrieben.
            if pid_file.read_text(encoding="utf-8") == str(os.getpid()):
                pid_file.unlink()


@app.command("wache")
def wache_command(
    teil: Annotated[list[str], typer.Argument(help="serve oder voice run")],
    fenster: Annotated[
        str, typer.Option("--fenster", help="nur in dieser Zeit neu starten, z. B. 14:00-22:30")
    ] = "",
) -> None:
    """Startet den Core (serve) oder die Sprachsteuerung (voice run) und nach einem Absturz neu."""
    name = wache.PARTS.get(tuple(teil))
    try:
        window = wache.parse_window(fenster) if fenster else None
    except ValueError:
        name = None
        window = None
    if name is None:
        typer.echo("Bitte so: jarvis wache serve --fenster 14:00-22:30 (oder voice run).", err=True)
        raise typer.Exit(2)
    settings = _settings(INTERACTIVE_LOG_LEVEL)
    if not wache.supervise(wache.command_for(teil), name, _audit(settings.audit_db_path), window):
        raise typer.Exit(1)


MEMORY_MAINTENANCE_TIMEOUT = 120.0


def _run_memory_maintenance(settings: Settings) -> tuple[bool, str]:
    """Führt die Pflege des Gedächtnis-Servers aus (sein Befehl aus jarvis.toml plus --pflege).
    (ok, Ausgabe oder Fehler). Gibt es den Server nicht in jarvis.toml: (False, Hinweis)."""
    cfg = settings.mcp_servers.get("memory")
    if cfg is None:
        return False, "Kein Gedächtnis-Server in jarvis.toml ([mcp_servers.memory])."
    command = [sys.executable if cfg.command == "python" else cfg.command, *cfg.args, "--pflege"]
    try:
        done = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, timeout=MEMORY_MAINTENANCE_TIMEOUT, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Pflege nicht möglich: {type(exc).__name__}"
    if done.returncode != 0:
        lines = (done.stderr or done.stdout).strip().splitlines()
        return False, lines[-1] if lines else f"Pflege endete mit Code {done.returncode}"
    return True, done.stdout.strip()


def _maintain_memory(settings: Settings) -> None:
    """Pflege beim Start im Hintergrund; ein Fehler stört den Server nicht."""
    if "memory" in settings.mcp_servers:
        _run_memory_maintenance(settings)


@app.command("memory-pflege")
def memory_pflege() -> None:
    """Räumt das Gedächtnis auf: Dubletten, fehlende Suchdaten nachholen, Vault abgleichen."""
    settings = _settings(INTERACTIVE_LOG_LEVEL)
    ok, message = _run_memory_maintenance(settings)
    typer.echo(message, err=not ok)
    if not ok:
        raise typer.Exit(1)


def _device_transcribe(settings: Settings) -> Transcribe | None:
    """Spracherkennung für eigene Geräte (ADR-052); nur mit eingeschalteten Geräte-Token. Das
    Modell lädt erst bei der ersten Aufnahme."""
    if not settings.geraete.aktiv:
        return None
    from jarvis_voice.run import load_stt

    stt = load_stt(settings)
    if stt is None:
        return None

    async def transcribe(pcm: bytes) -> tuple[str, str | None]:
        heard = await stt.transcribe(pcm)
        return heard.text, heard.language

    return transcribe


def _pid_file(settings: Settings) -> Path:
    return settings.data_dir / "jarvis.pid"


STOP_TIMEOUT_SECONDS = 5.0


def _post_stop(settings: Settings, token: str | None) -> tuple[str, int]:
    """Ruft den Not-Aus des laufenden Servers. Ergebnis: ("ok", Anzahl abgebrochener Anfragen),
    ("down", 0) wenn nichts lauscht, ("hung", 0) wenn der Server nicht rechtzeitig antwortet,
    ("denied", HTTP-Status) bei einer Ablehnung."""
    request = urllib.request.Request(  # noqa: S310
        f"http://{_url_host(settings.host)}:{settings.port}/v1/stop",
        data=b"",
        method="POST",
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )
    # Ohne System-Proxy: die Anfrage geht an den eigenen Rechner.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # Lauscht überhaupt jemand? Ein Zeitlimit schon beim Verbinden (z. B. Tailnet-Adresse ohne
    # Tailscale) heißt "kein Server", nicht "Server hängt".
    try:
        socket.create_connection((settings.host.strip("[]"), settings.port), timeout=2.0).close()
    except OSError:
        return "down", 0
    try:
        with opener.open(request, timeout=STOP_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read())
            return "ok", int(data.get("abgebrochen", 0))
    except urllib.error.HTTPError as exc:
        return "denied", exc.code
    except TimeoutError:
        return "hung", 0
    except urllib.error.URLError as exc:
        return ("hung" if isinstance(exc.reason, TimeoutError) else "down"), 0
    except (OSError, ValueError):
        return "down", 0


def _is_jarvis_process(pid: int) -> bool:
    """Gehört die Prozessnummer (noch) zu einem JARVIS-Server? Eine liegengebliebene PID-Datei
    kann auf einen fremden Prozess zeigen, dem das System die Nummer inzwischen gegeben hat."""
    if os.name == "nt":
        try:
            done = subprocess.run(  # noqa: S603
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],  # noqa: S607
                capture_output=True, timeout=10, check=False,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            return False
        # Als Bytes lesen: tasklist gibt in der Windows-Codepage aus (Umlaute im Prozessnamen
        # ließen sonst das Lesen mit text=True abbrechen und stdout bliebe leer).
        output = (done.stdout or b"").decode("utf-8", errors="replace")
        image = output.strip().split(",")[0].strip('"').lower()
        return image in ("python.exe", "pythonw.exe", "jarvis.exe", "uv.exe")
    try:
        if sys.platform == "darwin":  # macOS hat kein /proc
            done = subprocess.run(  # noqa: S603
                ["/bin/ps", "-ww", "-o", "command=", "-p", str(pid)],
                capture_output=True, timeout=10, check=False,
            )  # fmt: skip
            command = done.stdout
        else:
            command = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ")
    except (OSError, subprocess.SubprocessError):
        return False
    return b"jarvis" in command


def _kill_server(settings: Settings) -> bool:
    """Beendet den Server-Prozess aus der PID-Datei. True, wenn ein Signal gesendet wurde."""
    pid_file = _pid_file(settings)
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    if pid <= 0 or pid == os.getpid() or not _is_jarvis_process(pid):
        return False
    with suppress(OSError):  # der beendete Server räumt sie nicht mehr selbst weg
        pid_file.unlink()
    # Hart beenden: ein hängender Server verarbeitet ein höfliches SIGTERM nicht mehr. Windows
    # kennt kein SIGKILL; dort beendet os.kill den Prozess ohnehin sofort.
    hard = getattr(signal, "SIGKILL", signal.SIGTERM)
    try:
        os.kill(pid, hard)
    except OSError:
        return False
    return True


@app.command()
def stop(
    hard: Annotated[
        bool, typer.Option("--hart", help="Server-Prozess sofort beenden, ohne ihn zu fragen")
    ] = False,
) -> None:
    """Not-Aus: bricht sofort alles ab, was der laufende JARVIS-Server gerade tut.

    Antwortet der Server nicht mehr (er hängt), wird sein Prozess beendet. Mit --hart wird der
    Prozess in jedem Fall beendet (z. B. wenn das Zugangstoken nicht mehr passt).
    """
    settings = _settings(INTERACTIVE_LOG_LEVEL)
    from jarvis_core.api.app import token_required

    token: str | None = None
    if token_required(settings):
        with suppress(SecretsError):
            token = read_secret_field("api_token", "token")
    outcome, value = ("hung", 0) if hard else _post_stop(settings, token)
    if outcome in ("hung", "down"):  # sonst startet die Wache (cli/wache.py) JARVIS wieder
        power.write_stop_marker()
    if outcome == "ok":
        typer.echo(
            f"Not-Aus: {value} Anfrage(n) abgebrochen." if value else "Not-Aus: es lief nichts."
        )
        return
    if outcome == "down":
        typer.echo("JARVIS läuft nicht (kein Server erreichbar); es gibt nichts zu stoppen.")
        return
    if outcome == "denied":
        typer.echo(
            f"Der Server hat den Not-Aus abgelehnt (HTTP {value}): das Zugangstoken passt nicht "
            "(mehr). Sofort beenden geht mit: jarvis stop --hart",
            err=True,
        )
        raise typer.Exit(1)
    if _kill_server(settings):
        reason = "wurde" if hard else "hat nicht geantwortet und wurde"
        typer.echo(f"Der Server {reason} beendet. Neu starten: jarvis serve")
        return
    typer.echo(
        "Der Server antwortet nicht und ließ sich nicht beenden. Bitte das Fenster mit "
        "'jarvis serve' schließen.",
        err=True,
    )
    raise typer.Exit(1)


def _warn_about_context(settings: Settings) -> None:
    warning = _context_warning(settings.context_tokens)
    if warning:
        typer.echo(warning, err=True)


def _listen(host: str, port: int) -> socket.socket:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    if os.name != "nt":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host.strip("[]"), port))
    return sock


def _phone_access(settings: Settings) -> tuple[Settings, str | None]:
    """Prüft vor dem Start, ob der Handy-Zugang geht. Sonst läuft JARVIS nur lokal weiter:
    ein fehlendes Token oder getrenntes Tailscale darf den Mac nicht lahmlegen."""
    host = settings.phone_host or ""
    if not settings.phone_token:
        try:
            _listen(host, settings.port).close()
        except OSError:
            typer.echo(
                f"WARNUNG: Handy-Zugang aus: {host}:{settings.port} nicht verfügbar.", err=True
            )
            return settings.model_copy(update={"phone_host": None}), None
        # Ein vorhandenes Token trotzdem laden: "HUD öffnen" verlangt es von außen immer.
        try:
            return settings, read_secret_field("api_token", "token")
        except SecretsError:
            return settings, None
    try:
        token = read_secret_field("api_token", "token")
    except SecretsError:
        token = None
    reason = None
    if token is None:
        reason = "kein Zugangstoken (erzeugen mit: jarvis secrets generate api_token)"
    else:
        try:
            _listen(host, settings.port).close()
        except OSError:
            reason = f"{host}:{settings.port} nicht verfügbar (ist Tailscale verbunden?)"
    if reason is None:
        return settings, token
    typer.echo(f"WARNUNG: Handy-Zugang aus: {reason}.", err=True)
    return settings.model_copy(update={"phone_host": None}), None


def _ensure_port_free(host: str, port: int) -> None:
    """Belegter Port: klare Meldung statt eines stillen Abbruchs (uvicorn loggt hier nicht)."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        if os.name != "nt":
            # Wie uvicorn: Verbindungen eines eben beendeten Servers (TIME_WAIT) blockieren den
            # Port nicht. Unter Windows hieße SO_REUSEADDR "fremden Port mitbenutzen", also nicht.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host.strip("[]"), port))
        except OSError as exc:
            busy = exc.errno == errno.EADDRINUSE
            if busy:
                hint = "Läuft JARVIS schon? Sonst einen anderen port in jarvis.toml wählen."
            else:  # z. B. Tailnet-Adresse, solange Tailscale nicht verbunden ist
                hint = (
                    "Gibt es diese Adresse auf dem Rechner? Bei Tailnet: ist Tailscale verbunden?"
                )
            typer.echo(
                f"Kann nicht auf {_url_host(host)}:{port} starten ({exc.strerror or exc}). {hint}",
                err=True,
            )
            # Eine fehlende Adresse (Tailscale) kann noch kommen: die Wache versucht es wieder.
            raise typer.Exit(wache.CANNOT_START if busy else 1) from None


def _url_host(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


# Steuerzeichen außer Zeilenumbruch und Tab. Modellausgabe und Vorschau stammen (indirekt) vom
# Modell bzw. aus Kalender/Notion; ESC-Sequenzen könnten das Terminal umfärben, Text verstecken
# oder per OSC die Zwischenablage setzen.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _printable(text: str) -> str:
    return _CONTROL.sub("", text)


def _ask_yes_no(question: str) -> bool:
    """Interaktive Rückfrage; alles außer j/ja ist Nein (auch EOF)."""
    try:
        answer = input(f"{question} [j/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("j", "ja", "y", "yes")


async def _chat(service: ChatService, text: str, session_id: str | None = None) -> None:
    at_line_start = True
    async for event in service.stream(text, channel="cli", session_id=session_id):
        match event:
            case TextDelta(raw):
                chunk = _printable(raw)
                sys.stdout.write(chunk)
                at_line_start = chunk.endswith("\n") if chunk else at_line_start
            case ToolUsed(name):
                sys.stdout.write(f"{'' if at_line_start else chr(10)}[Werkzeug: {name}]\n")
                at_line_start = True
            case Notice(message):
                typer.echo(f"Hinweis: {_printable(message)}", err=True)
            case Progress(kind, text):
                sys.stdout.write(
                    f"{'' if at_line_start else chr(10)}[{kind}: {_printable(text)}]\n"
                )
                at_line_start = True
            case ConfirmRequested(request_id, _tool, preview, question, _risk, _voice):
                sys.stdout.write(f"{'' if at_line_start else chr(10)}{_printable(preview)}\n")
                at_line_start = True
                service.broker.resolve(request_id, _ask_yes_no(_printable(question)))
            case Answered(model):
                sys.stdout.write(f"{'' if at_line_start else chr(10)}[Antwort: {model}]\n")
                at_line_start = True
        sys.stdout.flush()
    sys.stdout.write("\n")


DIALOG_EXIT = ("/ende", "/exit", "/quit")
DIALOG_RESET = ("/neu", "/new")


# Wie oft der Dialog nach fälligen Erinnerungen fragt (ADR-013).
REMINDER_POLL_SECONDS = 20.0


def _start_reminders(settings: Settings, audit: AuditLog) -> Callable[[], None] | None:
    """Erinnerungen während des Dialogs in einem Hintergrund-Thread empfangen und ausgeben.
    Gibt eine Stopp-Funktion zurück (beendet auch den Notiz-Server-Prozess) oder None."""
    watcher = ReminderWatcher(
        settings.mcp_servers, audit, log_dir=settings.data_dir / "logs",
        poll_seconds=REMINDER_POLL_SECONDS,
    )  # fmt: skip
    if not watcher.enabled:
        return None
    loop = asyncio.new_event_loop()

    async def main() -> None:
        task = asyncio.create_task(watcher.run())
        try:
            with watcher.listen() as queue:
                while True:
                    reminder = await queue.get()
                    when = reminder.when[11:] if len(reminder.when) >= 16 else reminder.when
                    sys.stdout.write(f"\n⏰ Erinnerung ({when}): {_printable(reminder.text)}\ndu> ")
                    sys.stdout.flush()
                    watcher.taken(reminder)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    def run() -> None:
        with suppress(asyncio.CancelledError):
            loop.run_until_complete(main())
        loop.close()

    thread = threading.Thread(target=run, name="jarvis-erinnerungen", daemon=True)
    thread.start()

    def stop() -> None:
        def cancel_all() -> None:
            for task in asyncio.all_tasks(loop):
                task.cancel()

        if not loop.is_closed():
            loop.call_soon_threadsafe(cancel_all)
        thread.join(timeout=5)

    return stop


def _dialog(
    service: ChatService, settings: Settings | None = None, audit: AuditLog | None = None
) -> None:
    """Gespräch über mehrere Nachrichten; der Verlauf lebt nur in diesem Prozess (ADR-009)."""
    stop_reminders = _start_reminders(settings, audit) if settings and audit else None
    try:
        _dialog_loop(service)
    finally:
        if stop_reminders is not None:
            stop_reminders()


def _known_command(text: str) -> bool:
    """Kurzbefehle wie "/heute" oder "/diagnose", die der Core selbst versteht."""
    return (
        befehle.parse_befehl(text) is not None
        or diagnose.is_diagnose_request(text)
        or cloud.parse_cloud_request(text) is not None
    )


def _dialog_loop(service: ChatService) -> None:
    session_id = service.sessions.new_id()
    typer.echo(
        f"JARVIS-Dialog (Modell {service.model_name}). "
        "/neu beginnt ein neues Gespräch, /ende beendet."
    )
    while True:
        try:
            text = input("du> ").strip()
        except (EOFError, KeyboardInterrupt):
            typer.echo("")
            return
        if not text:
            continue
        if text.lower() in DIALOG_EXIT:
            return
        if text.lower() in DIALOG_RESET:
            service.sessions.clear(session_id)
            typer.echo("Neues Gespräch.")
            continue
        if text.startswith("/") and " " not in text and not _known_command(text):
            # Ein vertippter Befehl soll nicht als Frage ans Modell gehen.
            typer.echo(f"Unbekannter Befehl '{text}'. Es gibt /neu und /ende.")
            continue
        try:
            asyncio.run(_chat(service, text, session_id))
        except ChatError as exc:
            typer.echo(f"\nFehler: {exc}", err=True)
        except KeyboardInterrupt:
            typer.echo("\nAbgebrochen.", err=True)


@app.command()
def chat(
    text: str | None = typer.Argument(
        None, help="Nachricht an JARVIS; ohne Angabe startet ein Dialog"
    ),
) -> None:
    """Beantwortet eine Nachricht (gestreamt) oder führt ohne Argument einen Dialog."""
    settings = _settings(INTERACTIVE_LOG_LEVEL)  # Terminal bleibt frei von JSON-Logs
    _warn_about_context(settings)
    audit = _audit(settings.audit_db_path)
    service = build_service(settings, audit)
    service.broker = ConfirmationBroker(timeout=None)  # der Nutzer sitzt vor der Rückfrage
    if text is None:
        _dialog(service, settings, audit)
        return
    if not text.strip():
        typer.echo("Die Nachricht ist leer.", err=True)
        raise typer.Exit(2)
    try:
        asyncio.run(_chat(service, text))
    except ChatError as exc:
        typer.echo(f"\nFehler: {exc}", err=True)
        raise typer.Exit(1) from None
    except KeyboardInterrupt:
        typer.echo("\nAbgebrochen.", err=True)
        raise typer.Exit(130) from None


@app.command()
def autostart(
    action: str = typer.Argument("status", help="an, aus oder status"),
) -> None:
    """Startet JARVIS automatisch mit der Windows-Anmeldung (an), schaltet das ab (aus) oder
    zeigt den Stand (status). Legt dazu eine Startdatei im Autostart-Ordner des Nutzers an."""
    wanted = action.strip().lower()
    if wanted == "an":
        # Gestartet wird im Projektordner (core): nur dort findet `uv run jarvis serve` das
        # Projekt, und dort muss auch jarvis.toml liegen (sie wird im Startordner gesucht).
        project = PROJECT_DIR
        if not (project / "pyproject.toml").is_file() or not (project / "jarvis.toml").is_file():
            typer.echo(
                f"Autostart braucht jarvis.toml im Projektordner {project}. Dort 'jarvis init' "
                "ausführen bzw. die Datei dorthin legen.",
                err=True,
            )
            raise typer.Exit(1)
        result = autostart_task.enable(project)
    elif wanted == "aus":
        result = autostart_task.disable()
    elif wanted == "status":
        result = autostart_task.status()
    else:
        typer.echo("Bitte 'an', 'aus' oder 'status' angeben.", err=True)
        raise typer.Exit(2)
    typer.echo(result.message, err=not result.ok)
    if not result.ok:
        raise typer.Exit(1)


def _context_warning(context_tokens: int) -> str | None:
    """Warnung für den Start von serve/chat, wenn Ollama (soweit die Umgebung es zeigt) ein
    kleineres Kontextfenster nutzt als jarvis.toml annimmt; sonst None. Ollama kürzt zu lange
    Prompts still von vorn, also zuerst Systemanweisung und Werkzeuge."""
    raw = os.environ.get("OLLAMA_CONTEXT_LENGTH", "").strip()
    actual = int(raw) if raw.isdigit() else OLLAMA_DEFAULT_CONTEXT
    if actual >= context_tokens:
        return None
    found = f"OLLAMA_CONTEXT_LENGTH={raw}" if raw else "OLLAMA_CONTEXT_LENGTH ist nicht gesetzt"
    return (
        f"WARNUNG: jarvis.toml rechnet mit {context_tokens} Tokens Kontextfenster, aber {found} "
        f"(Ollama nutzt dann {actual}). Antworten können dadurch falsch oder ohne Werkzeuge "
        f"ausfallen. Abhilfe: Umgebungsvariable OLLAMA_CONTEXT_LENGTH={context_tokens} setzen und "
        "Ollama neu starten (Prüfen mit: jarvis doctor)."
    )


def _context_row(context_tokens: int) -> str:
    """Kontextfenster laut jarvis.toml und was Ollama (über die Umgebung) davon wissen kann."""
    raw = os.environ.get("OLLAMA_CONTEXT_LENGTH", "").strip()
    text = f"{context_tokens} Tokens (context_tokens)"
    if not raw:
        return text + "; OLLAMA_CONTEXT_LENGTH nicht gesetzt (Ollama-Standard 4096)"
    if raw.isdigit() and int(raw) < context_tokens:
        return text + f"; WARNUNG: OLLAMA_CONTEXT_LENGTH={raw} ist kleiner, Ollama kürzt still"
    return text + f"; OLLAMA_CONTEXT_LENGTH={raw}"


def _fmt(value: float | str | None, unit: str = "") -> str:
    if value is None:
        return "unbekannt"
    if isinstance(value, float):
        return f"{value:.1f}{unit}"
    return str(value)


def _rows(info: HardwareInfo, settings: Settings) -> list[tuple[str, str]]:
    status = check_ollama(settings.ollama_base_url)
    rec = recommend(info)
    vram = "geteilt mit RAM" if info.is_mac else _fmt(info.vram_gb, " GB")
    rows = [
        ("CPU", _fmt(info.cpu)),
        ("RAM", _fmt(info.ram_gb, " GB")),
        ("GPU", _fmt(info.gpu)),
        ("VRAM", vram),
        (
            "Ollama",
            f"läuft ({settings.ollama_base_url})"
            if status.running
            else f"nicht erreichbar ({settings.ollama_base_url})",
        ),
        ("Installierte Modelle", ", ".join(status.models) if status.models else "keine"),
        ("Empfohlenes Profil", f"{rec.profile} ({rec.reason})"),
        ("Empfohlenes Modell", rec.model),
        ("Installieren mit", rec.pull_command),
    ]
    if settings.model:
        if not status.running:
            installed = "unbekannt, Ollama nicht erreichbar"
        else:
            installed = "installiert" if is_installed(settings.model, status.models) else "FEHLT"
        rows.append(("Konfiguriertes Modell", f"{settings.model} ({installed})"))
    rows.append(("Kontextfenster", _context_row(settings.context_tokens)))
    path = config_path()
    found = "gefunden" if path.is_file() else "nicht gefunden, es gelten Standardwerte"
    rows.append(("Konfiguration", f"{path.resolve()} ({found})"))
    rows.append(("MCP-Server", ", ".join(settings.mcp_servers) or "keine (ohne Werkzeuge)"))
    secrets = ", ".join(f"{name}: {secret_state(name)}" for name in SECRETS)
    rows.append(("Zugangsdaten", secrets))
    return rows


@app.command()
def doctor(
    voll: bool = typer.Option(
        False, "--voll", help="Volldiagnose: zusätzlich Werkzeug-Server, System und Stimme (M4.12)"
    ),
) -> None:
    """Zeigt Hardware, Ollama-Status und das empfohlene Modellprofil (nur Anzeige)."""
    settings = _settings(INTERACTIVE_LOG_LEVEL if voll else None)
    rows = _rows(detect_hardware(), settings)
    width = max(len(label) for label, _ in rows)
    typer.echo("JARVIS Doctor")
    typer.echo("=" * (width + 40))
    for label, value in rows:
        typer.echo(f"{label:<{width}}  {value}")
    if voll:
        checks = asyncio.run(_full_checks(settings))
        typer.echo("")
        typer.echo(diagnose.report(checks))
        if any(check.ok is False for check in checks):
            raise typer.Exit(1)  # Skripte sollen merken, dass etwas nicht stimmt


async def _full_checks(settings: Settings) -> list[diagnose.Check]:
    """Werkzeug-Server (einmal gestartet), Systemwerte und, wenn eingeschaltet, Sprachmodelle."""
    from jarvis_core.mcp_hub import McpHub

    audit = _audit(settings.audit_db_path)
    log_dir = settings.data_dir / "logs"  # Fehlerausgaben der Server dorthin, nicht in den Bericht
    async with McpHub(settings.mcp_servers, audit, model_name="-", log_dir=log_dir) as hub:
        checks = diagnose.server_checks(hub.server_names, hub.list_tools(), hub.failures)
    checks += await asyncio.to_thread(diagnose.system_checks)
    if settings.voice.enabled:
        checks += _voice_checks(settings)
    return checks


def _voice_checks(settings: Settings) -> list[diagnose.Check]:
    from jarvis_voice.doctor import model_checks
    from jarvis_voice.run import models_dir

    return [
        diagnose.Check(f"Stimme: {c.name}", c.ok, c.detail or ("vorhanden" if c.ok else "fehlt"))
        for c in model_checks(models_dir(settings), voice_de=settings.voice.tts_voice_de)
    ]


@audit_app.command("verify")
def audit_verify() -> None:
    """Prüft die Hash-Kette des Audit-Logs."""
    settings = _settings()
    path = settings.audit_db_path
    if not path.is_file():
        # Nichts anlegen: ein falscher Ordner soll nicht als "gültig, 0 Einträge" durchgehen.
        typer.echo(f"Kein Audit-Log unter {path.resolve()}.", err=True)
        raise typer.Exit(1)
    result = _audit(path).verify_chain()
    if result.ok:
        typer.echo(f"Audit-Kette gültig ({result.checked} Einträge, {path.resolve()}).")
        return
    typer.echo(
        f"Audit-Kette UNGÜLTIG: erste fehlerhafte Zeile: {result.first_invalid_id} "
        f"({result.reason}).",
        err=True,
    )
    raise typer.Exit(1)


def _one_line(text: str, limit: int = 90) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


async def _list_tools(settings: Settings) -> None:
    from jarvis_core.mcp_hub import McpHub

    audit = _audit(settings.audit_db_path)
    async with McpHub(settings.mcp_servers, audit, model_name="-") as hub:
        for failure in hub.failures:
            typer.echo(f"Hinweis: {failure}", err=True)
        tools = hub.list_tools()
        if not tools:
            typer.echo("Keine Werkzeuge verfügbar (siehe mcp_servers in jarvis.toml).")
        else:
            width = max(len(t.name) for t in tools)
            server_width = max(len(t.server) for t in tools) + 2
            for tool in tools:
                server = f"[{tool.server}]"
                line = f"{tool.name:<{width}}  {tool.risk:<16}  {server:<{server_width}}"
                typer.echo(f"{line}  {_one_line(tool.description)}")
        if hub.failures:  # Skripte sollen merken, dass etwas fehlt
            raise typer.Exit(1)


@tools_app.command("list")
def tools_list() -> None:
    """Listet verfügbare Werkzeuge mit Risikoklasse."""
    settings = _settings(INTERACTIVE_LOG_LEVEL)
    asyncio.run(_list_tools(settings))


@browser_app.command("setup")
def browser_setup() -> None:
    """Lädt den Chromium für die Browser-Steuerung (einmalig, ausdrücklicher Download)."""
    typer.echo("Lade Chromium für Playwright (einige hundert MB) ...")
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "playwright", "install", "chromium"], check=False
    )
    if result.returncode != 0:
        typer.echo("Fehler: Der Download ist fehlgeschlagen.", err=True)
        raise typer.Exit(1)
    typer.echo("Chromium ist bereit. Block [mcp_servers.browser] in jarvis.toml einschalten.")


@spotify_app.command("login")
def spotify_login(
    port: int = typer.Option(8888, "--port", help="Port des Rücksprungs (wie in der Spotify-App)"),
) -> None:
    """Meldet JARVIS im Browser bei Spotify an (PKCE; das Passwort sieht JARVIS nie)."""
    from mcp_servers.spotify.login import LoginError, run_login

    settings = _settings(INTERACTIVE_LOG_LEVEL)
    config = settings.mcp_servers.get("spotify")
    client_id = config.env.get("SPOTIFY_CLIENT_ID", "") if config else ""
    try:
        run_login(client_id, port)
    except LoginError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo("Spotify ist verbunden (Refresh-Token im Schlüsselbund).")


@secrets_app.command("set")
def secrets_set(name: str = typer.Argument(..., help="z. B. apple_caldav")) -> None:
    """Fragt lokal nach den Zugangsdaten und legt sie im OS-Schlüsselbund ab."""
    spec = SECRETS.get(name)
    if spec is None:
        typer.echo(f"Unbekanntes Secret '{name}'. Bekannt: {', '.join(SECRETS)}.", err=True)
        raise typer.Exit(2)
    # Verdeckte Eingaben zweimal abfragen: ein Tippfehler im App-Passwort fiele sonst erst
    # beim nächsten Kalenderzugriff als "Zugangsdaten abgelehnt" auf.
    values = {
        f.key: typer.prompt(f.label, hide_input=f.hidden, confirmation_prompt=f.hidden).strip()
        for f in spec.fields
    }
    try:
        store_secret(name, **values)
    except SecretsError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo("gespeichert")


@secrets_app.command("generate")
def secrets_generate(name: str = typer.Argument(..., help="api_token")) -> None:
    """Erzeugt ein zufälliges Token, legt es im Schlüsselbund ab und zeigt es EINMAL an."""
    try:
        token = generate_secret(name)
    except SecretsError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(2 if name not in SECRETS else 1) from None
    typer.echo(token)
    where = "Im Web-Client bzw. auf dem iPhone einmal eingeben"
    typer.echo(
        f"Gespeichert. {where}; es wird nicht wieder angezeigt (neu erzeugen ersetzt es).",
        err=True,
    )


@secrets_app.command("delete")
def secrets_delete(name: str = typer.Argument(..., help="z. B. apple_caldav")) -> None:
    """Entfernt die Zugangsdaten aus dem OS-Schlüsselbund."""
    try:
        removed = delete_secret(name)
    except SecretsError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(2 if name not in SECRETS else 1) from None
    typer.echo("gelöscht" if removed else "war nicht gesetzt")


@secrets_app.command("status")
def secrets_status() -> None:
    """Zeigt nur, ob Secrets gesetzt sind (nie den Wert)."""
    for name in SECRETS:
        typer.echo(f"{name}: {secret_state(name)}")


def _devices() -> tuple[DeviceRegistry, Settings]:
    settings = _settings(INTERACTIVE_LOG_LEVEL)
    return DeviceRegistry(settings.data_dir), settings


def _show_token(token: str, settings: Settings) -> None:
    typer.echo(token)
    typer.echo(
        "Nur jetzt sichtbar. Am Mac einmal eingeben mit: jarvis secrets set geraet_token "
        "(iPhone: in Kurzbefehle und Browser eintragen).",
        err=True,
    )
    if not settings.geraete.aktiv:
        typer.echo(
            "Noch ausgeschaltet. Einschalten in jarvis.toml: [geraete] aktiv = true, dann den "
            "Core neu starten.",
            err=True,
        )


def _device_change[T](change: Callable[[], T]) -> T:
    try:
        return change()
    except ValueError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(2) from None


@devices_app.command("neu")
def devices_new(name: str = typer.Argument(..., help="z. B. mac oder iphone")) -> None:
    """Gibt einem Gerät ein eigenes Token und zeigt es EINMAL an. Rechte hat es noch keine."""
    registry, settings = _devices()
    _show_token(_device_change(lambda: registry.create(name)), settings)


@devices_app.command("erneuern")
def devices_renew(name: str) -> None:
    """Neues Token; das alte gilt sofort nicht mehr. Die Rechte bleiben."""
    registry, settings = _devices()
    _show_token(_device_change(lambda: registry.renew(name)), settings)


@devices_app.command("widerrufen")
def devices_revoke(name: str) -> None:
    """Sperrt das Gerät sofort, auch ohne Neustart des Core."""
    registry, _ = _devices()
    if not registry.revoke(name):
        typer.echo(f"Kein Gerät '{name}'.", err=True)
        raise typer.Exit(1)
    typer.echo("widerrufen")


@devices_app.command("recht")
def devices_right(
    name: str,
    recht: str = typer.Argument(..., help=", ".join(RIGHTS)),
    wert: str = typer.Argument(..., help="an oder aus"),
) -> None:
    """Gibt oder nimmt einem Gerät genau ein Recht."""
    if wert not in ("an", "aus"):
        typer.echo("Fehler: an oder aus.", err=True)
        raise typer.Exit(2)
    registry, _ = _devices()
    _device_change(lambda: registry.set_right(name, recht, wert == "an"))
    typer.echo("gespeichert")


@devices_app.command("liste")
def devices_list() -> None:
    """Name, Rechte, angelegt und zuletzt gesehen; nie ein Token."""
    registry, settings = _devices()

    def when(stamp: float | None) -> str:
        return "nie" if stamp is None else datetime.fromtimestamp(stamp).strftime("%d.%m.%Y %H:%M")

    for device in registry.devices():
        rights = ", ".join(sorted(device.rechte)) or "keine"
        typer.echo(
            f"{device.name}: Rechte {rights}; angelegt {when(device.angelegt)}; "
            f"zuletzt gesehen {when(device.gesehen)}"
        )
    typer.echo(f"Token-Pflicht: {'an' if settings.geraete.aktiv else 'aus'}", err=True)


def _eval_tasks(directory: Path | None) -> tuple[list[EvalTask], Path]:
    base = directory or default_evals_dir()
    try:
        return load_tasks(base / "tasks.toml"), base
    except EvalTaskError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(2) from None


@evals_app.command("live")
def evals_live(
    only: list[str] = typer.Option([], "--task", help="Nur diese Aufgaben-ID (mehrfach möglich)"),
    limit_s: float = typer.Option(300.0, "--timeout", help="Sekunden je Auftrag"),
    directory: Path | None = typer.Option(None, "--dir", help="Ordner mit live.toml"),
) -> None:
    """Echte Aufträge gegen den laufenden Core (M15.1). Rückfragen werden abgelehnt."""
    from jarvis_core.evals.live import load_live_tasks, run_live

    settings = _settings(INTERACTIVE_LOG_LEVEL)
    try:
        tasks = load_live_tasks((directory or default_evals_dir()) / "live.toml")
    except EvalTaskError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(2) from None
    if only:
        tasks = [t for t in tasks if t.id in only]
    url = f"http://127.0.0.1:{settings.port}"

    def show(result: Any) -> None:
        mark = "ok  " if result.ok else "FEHL"
        tools = ", ".join(f"{n}:{s}" for n, s in result.tools) or "-"
        why = f"  <- {'; '.join(result.reasons)}" if result.reasons else ""
        typer.echo(f"{mark} {result.seconds:5.0f}s {result.task.id:<28} {tools}{why}")

    results = run_live(tasks, url, settings.audit_db_path, limit_s, on_result=show)
    passed = sum(r.ok for r in results)
    average = sum(r.seconds for r in results) / max(len(results), 1)
    typer.echo(f"\n{passed}/{len(results)} bestanden, im Schnitt {average:.0f} s")


@notion_app.command("discover")
def notion_discover() -> None:
    """Listet die Notion-Datenbanken der Integration und erzeugt den jarvis.toml-Block."""
    from mcp_servers.notion import server as notion_server
    from mcp_servers.notion.client import NotionError
    from mcp_servers.notion.discover import discover_databases, format_report

    try:
        found = discover_databases(notion_server.make_client())
    except NotionError as exc:
        typer.echo(f"Fehler: {exc.text}", err=True)
        raise typer.Exit(1) from None
    typer.echo(format_report(found))


@evals_app.command("tempo")
def evals_tempo(
    geraet: str = typer.Option(..., "--geraet", help="Name des Geräts, z. B. pc oder macbook"),
    modelle: list[str] = typer.Option([], "--modell", help="Modell (mehrfach möglich)"),
    url: str | None = typer.Option(None, "--url", help="Ollama-Adresse; sonst ollama_base_url"),
) -> None:
    """Tokens pro Sekunde je Gerät und Modell messen (M14.1); speichert nur Zahlen."""
    from jarvis_core.evals import tempo

    settings = _settings(INTERACTIVE_LOG_LEVEL)
    base = url or settings.ollama_base_url
    wanted = modelle or ([settings.model] if settings.model else [])
    if not wanted:
        typer.echo("Fehler: Kein Modell angegeben (--modell) und keines in jarvis.toml.", err=True)
        raise typer.Exit(2)
    for model in wanted:
        typer.echo(f"Messe {model} auf {geraet} …")
        try:
            result = tempo.measure(base, model, geraet, num_ctx=settings.context_tokens)
        except tempo.TempoError as exc:
            typer.echo(f"Fehler: {exc}", err=True)
            raise typer.Exit(1) from None
        tempo.append(settings.data_dir / "tempo.jsonl", result)
    typer.echo("\n".join(tempo.comparison(tempo.load(settings.data_dir / "tempo.jsonl"))))


@evals_app.command("tempo-vergleich")
def evals_tempo_comparison() -> None:
    """Gespeicherte Tempo-Messungen aller Geräte nebeneinander (M14.1)."""
    from jarvis_core.evals import tempo

    settings = _settings(INTERACTIVE_LOG_LEVEL)
    results = tempo.load(settings.data_dir / "tempo.jsonl")
    if not results:
        typer.echo("Noch keine Messung. Zuerst: jarvis evals tempo --geraet pc --modell qwen3.5:4b")
        return
    typer.echo("\n".join(tempo.comparison(results)))


@evals_app.command("list")
def evals_list(
    directory: Path | None = typer.Option(None, "--dir", help="Ordner mit tasks.toml"),
) -> None:
    """Listet die Eval-Aufgaben mit erwartetem Werkzeug."""
    tasks, _ = _eval_tasks(directory)
    rows = [("Aufgabe", "Erwartet", "Bestätigung", "Schreibt", "Eingabe")]
    for task in tasks:
        confirm = ("Ja" if task.confirm == "yes" else "Nein") if task.expect_confirm else "-"
        rows.append(
            (task.id, ", ".join(task.expect_tools) or "keins", confirm, str(task.expect_writes),
             task.prompt)
        )  # fmt: skip
    widths = [max(len(r[i]) for r in rows) for i in range(4)]
    for row in rows:
        typer.echo("  ".join(c.ljust(widths[i]) for i, c in enumerate(row[:4])) + f"  {row[4]}")
    typer.echo(f"\n{len(tasks)} Aufgaben")


@evals_app.command("run")
def evals_run(
    model: str | None = typer.Option(None, "--model", help="Ollama-Modell (Standard: Empfehlung)"),
    runs: int = typer.Option(3, "--runs", min=1, help="Durchläufe je Aufgabe"),
    only: list[str] = typer.Option([], "--task", help="Nur diese Aufgaben-ID (mehrfach möglich)"),
    limit_s: float = typer.Option(240.0, "--timeout", help="Sekunden je Durchlauf"),
    directory: Path | None = typer.Option(None, "--dir", help="Ordner mit tasks.toml"),
) -> None:
    """Lässt die Aufgaben gegen Agent + Ollama laufen (Attrappen, kein Netz außer Ollama)."""
    settings = _settings(INTERACTIVE_LOG_LEVEL)
    model_name = model or resolve_model_name(settings)
    if is_cloud_model(model_name):
        typer.echo(f"Fehler: {cloud_refusal(model_name)}", err=True)
        raise typer.Exit(2)
    tasks, base = _eval_tasks(directory)
    if only:
        unknown = [i for i in only if i not in {t.id for t in tasks}]
        if unknown:
            typer.echo(f"Unbekannte Aufgaben-ID(s): {', '.join(unknown)}", err=True)
            raise typer.Exit(2)
        tasks = [t for t in tasks if t.id in only]

    def ensure_ollama() -> None:
        status = check_ollama(settings.ollama_base_url)
        if not status.running:
            raise EvalAbort(
                f"Ollama ist unter {settings.ollama_base_url} nicht erreichbar. "
                "Starte Ollama (z. B. 'ollama serve') und wiederhole den Lauf."
            )
        if not is_installed(model_name, status.models):
            raise EvalAbort(
                f"Das Modell '{model_name}' ist nicht installiert. "
                f"Installiere es mit: ollama pull {model_name}"
            )

    total = len(tasks) * runs
    counter = [0]

    def progress(task: EvalTask, index: int, result: RunResult) -> None:
        counter[0] += 1
        mark = "ok" if result.ok else "FEHL"
        detail = "" if result.ok else f"  ({'; '.join(result.reasons)[:110]})"
        typer.echo(
            f"[{counter[0]}/{total}] {task.id} {index}/{runs} {mark} "
            f"{result.observation.duration_s:.0f}s{detail}",
            err=True,
        )

    try:
        ensure_ollama()
        typer.echo(
            f"Eval: {len(tasks)} Aufgaben x {runs} Durchläufe, Modell {model_name}", err=True
        )
        report = asyncio.run(
            run_evals(
                tasks, settings, model_name, runs,
                limit_s=limit_s, before_run=ensure_ollama, on_run=progress,
            )
        )  # fmt: skip
    except EvalAbort as exc:
        typer.echo(f"\nAbgebrochen: {exc} Es wurde kein Ergebnis gespeichert.", err=True)
        raise typer.Exit(1) from None
    except KeyboardInterrupt:
        typer.echo("\nAbgebrochen. Es wurde kein Ergebnis gespeichert.", err=True)
        raise typer.Exit(130) from None
    typer.echo("")
    typer.echo(format_table(report))
    path = save_report(report, base / "results")
    typer.echo(f"\nErgebnisdatei: {path}")
    typer.echo(f"Verlauf (M13.5): {selfcare_cli.record_eval(settings, report)}")
