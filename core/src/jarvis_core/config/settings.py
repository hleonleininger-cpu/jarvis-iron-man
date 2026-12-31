"""Konfiguration: jarvis.toml + Umgebungsvariablen (Präfix JARVIS_)."""

import contextlib
import ipaddress
import os
import socket
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from jarvis_core.config.selfcare import BackupConfig, WatchdogConfig
from jarvis_core.policy import RiskClass
from mcp_servers.ollama_names import cloud_refusal, is_cloud_model

# Wildcard-Adressen würden den Server in jedem Netz erreichbar machen (ADR-003).
# Pfad der Konfigurationsdatei; ohne Angabe `jarvis.toml` im aktuellen Ordner.
CONFIG_ENV = "JARVIS_CONFIG"
DEFAULT_CONFIG_FILE = "jarvis.toml"


def config_path() -> Path:
    return Path(os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG_FILE)


LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


# Namen, die nur im eigenen Netz bzw. Tailnet auflösen.
PRIVATE_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".ts.net")
TAILNET = ipaddress.ip_network("100.64.0.0/10")
TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def _dotted(name: str) -> str:
    """ "134744072" und "0x08080808" sind für Betriebssysteme 8.8.8.8, kein Rechnername."""
    try:
        return socket.inet_ntoa(socket.inet_aton(name))
    except (OSError, UnicodeError):
        return name


def is_private_host(host: str) -> bool:
    """localhost, private/Loopback-/Tailnet-Adressen oder Rechnernamen ohne öffentliche Domain."""
    name = host.strip("[]").lower().rstrip(".")
    if not name:
        return False
    try:
        ip = ipaddress.ip_address(_dotted(name))
    except ValueError:
        return name == "localhost" or "." not in name or name.endswith(PRIVATE_SUFFIXES)
    return ip.is_loopback or ip.is_private or ip in TAILNET


def _in_tailnet(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return ip in TAILNET or ip in TAILNET_V6


def is_listen_host(host: str) -> bool:
    """Adressen, an denen der Server lauschen darf: localhost oder Tailnet, nie das Heimnetz
    (ADR-003). Strenger als `is_private_host`, das für ausgehende Ziele gilt."""
    name = host.strip("[]").lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(_dotted(name))
    except ValueError:
        return name == "localhost" or name.endswith(".ts.net")
    return ip.is_loopback or _in_tailnet(ip)


def _on_this_computer(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    try:
        return ipaddress.ip_address(_dotted(host)).is_loopback
    except ValueError:
        return host == "localhost"


def _ollama_urls(args: list[str]) -> list[str]:
    """Werte von `--ollama-url` bzw. `--ollama` in Server-Argumenten; argparse nimmt auch
    Abkürzungen wie `--ollama-u` an."""
    found: list[str] = []
    for index, arg in enumerate(args):
        flag, equals, value = arg.partition("=")
        if flag.startswith("--ol") and "--ollama-url".startswith(flag):
            found.append(value if equals else "".join(args[index + 1 : index + 2]))
    return found


class ModeConfig(BaseModel):
    """Profil eines Modus (M6.8, [modi.match] usw. in jarvis.toml). Ein Modus ändert nie Rechte."""

    model_config = ConfigDict(extra="forbid")

    # Zusatz zur Systemanweisung (Stil, Länge); leer = keiner.
    antwort: str = Field(default="", max_length=300)
    # Werkzeuge, die im Modus angeboten werden; nur Einschränkung, nie Erweiterung. None = alle.
    tools: list[str] | None = None
    # "stumm": Erinnerungen zu Aufgaben werden zurückgehalten und nach dem Modus nachgereicht.
    # Timer und Warnungen kommen immer sofort.
    erinnerungen: Literal["alle", "stumm"] = "alle"


# Das Team und seine Tonlagen (M14.4): dieselbe Stimme, höher oder tiefer gesprochen.
TEAM_PITCH = {"Jarvis": 1.0, "Astra": 1.14, "Neon": 0.9, "Qwen": 1.24, "Athena": 1.07}
TEAM = tuple(name.casefold() for name in TEAM_PITCH)


class RoleConfig(BaseModel):
    """Rolle im Agenten-Team (M14.2, [team.astra] usw. in jarvis.toml). Ändert nie Rechte."""

    model_config = ConfigDict(extra="forbid")

    auftrag: str = Field(default="", max_length=600)
    # Werkzeuge, die die Rolle bekommt; nur Einschränkung, nie Erweiterung. None = alle.
    werkzeuge: list[str] | None = None
    farbe: str = Field(default="", max_length=20)  # Farbschema des HUD, z. B. "violett"
    # Tonlage der Stimme: 1.0 = JARVIS, mehr = höher. None = Vorbelegung.
    tonhoehe: float | None = Field(default=None, ge=0.75, le=1.35)


class RoutineConfig(BaseModel):
    """Geplante Routine (M7, [[routinen]] in jarvis.toml)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    art: Literal["morgen", "abend", "woche", "monat", "jahr", "meeting"]
    zeit: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # HH:MM, Europe/Berlin
    # Wochentage ("mo" bis "so"); leer = Vorgabe der Art (täglich, Woche: Sonntag). Monat und
    # Jahr laufen am Ersten bzw. am 1. Januar.
    tage: list[Literal["mo", "di", "mi", "do", "fr", "sa", "so"]] = []
    # M7.3: den PC vor dieser Routine aus dem Energiesparmodus wecken (Windows-Aufgabenplaner,
    # Werkzeug set_wake des pc-Servers). Diese Zeile ist die dauerhafte Freigabe dafür.
    wecken: bool = False
    wecken_minuten_vorher: int = Field(default=10, ge=3, le=60)


class NightConfig(BaseModel):
    """Nachtschicht (M7.12, [nachtschicht] in jarvis.toml): Aufträge über Nacht, Bericht am Morgen.
    Standardmäßig aus. Läuft unbeaufsichtigt: Rückfragen werden mit Nein beantwortet."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False
    start: str = Field(default="23:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    ende: str = Field(default="06:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # Server, deren lesende und lokal schreibende Werkzeuge nachts laufen dürfen. Nie Server mit
    # Netz (Kalender, Web, Mail ...) oder Bildschirm: Fremdinhalt könnte sonst unbeaufsichtigt
    # etwas auslösen.
    server: list[str] = ["notes", "memory", "projekte"]


class HeartbeatConfig(BaseModel):
    """Heartbeat (M7.4, [heartbeat] in jarvis.toml): prüft regelmäßig, ob etwas ansteht, und
    schweigt, wenn nichts ist. Standardmäßig aus."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False
    minuten: int = Field(default=15, ge=5, le=240)
    # Ruhezeit (Europe/Berlin): in dieser Zeit meldet JARVIS nichts von sich aus.
    ruhe_von: str = Field(default="22:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    ruhe_bis: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    termine: bool = True  # Warnung bei überschneidenden Terminen (M7.9)
    fristen: bool = True  # Warnung bei fälligen und überfälligen Aufgaben (M7.9)
    wetter: bool = True  # Warnung bei Unwetter und Extremtemperaturen am Wohnort (M7.9)
    # M7.11: nach so vielen Stunden ohne Anfrage ein Anstupser, wenn Aufgaben fällig sind. 0 = aus.
    anstupsen_stunden: int = Field(default=0, ge=0, le=24)
    # M7.10: schlägt eine Routine vor, wenn du dieselbe Übersicht an mindestens vier der letzten
    # 14 Tage um dieselbe Zeit abrufst. Nur Werkzeugname und Uhrzeit, nie Inhalte.
    muster: bool = True
    # ADR-059: alle so vielen Stunden gesprochen erinnern, was in der Disziplin-App noch offen ist
    # (nur an einen Sprachclient, nie aufs Handy). 0 = aus.
    disziplin_stunden: int = Field(default=0, ge=0, le=12)
    # Name der Seite, die bei "Status" und bei dieser Erinnerung hier im Browser aufgeht. Die
    # Adresse steht beim Server `seiten` (`--seite NAME=ADRESSE`). Leer = nichts öffnen.
    disziplin_seite: str = Field(default="", max_length=60)


class MirrorConfig(BaseModel):
    """Spiegel (ADR-034, [spiegel] in jarvis.toml): zeigt im HUD dieses Rechners, was der Core eines
    anderen Rechners tut (Adresse und Token im Schlüsselbund, Eintrag mac_spiegel). Standard aus."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False


class PushConfig(BaseModel):
    """Meldung aufs Handy ([push] in jarvis.toml, ADR-030): neutrale ntfy-Benachrichtigung, wenn
    der Heartbeat etwas findet. Das Thema liegt im Schlüsselbund (Eintrag "ntfy"). Standardmäßig
    aus."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False
    server: str = Field(default="https://ntfy.sh", pattern=r"^https://[^\s/]+$")
    # Adresse der JARVIS-Seite im Tailnet; ein Tipp auf die Meldung öffnet sie.
    klick: str | None = Field(default=None, pattern=r"^http://100\.[0-9.]+:[0-9]+$")


class McpServerConfig(BaseModel):
    """Ein in jarvis.toml deklarierter MCP-Server (stdio). Nur deklarierte werden gestartet.

    `tools` ist die einzige Stelle für Werkzeug-Metadaten: nur dort genannte Werkzeuge werden dem
    Modell angeboten, jeweils mit ihrer Risikoklasse.
    """

    model_config = ConfigDict(extra="forbid")

    command: str
    args: list[str] = []

    @field_validator("args")
    @classmethod
    def _local_models_only(cls, value: list[str]) -> list[str]:
        for index, arg in enumerate(value):
            flag, equals, name = arg.partition("=")
            if flag not in ("--bildmodell", "--embed-modell"):
                continue
            name = name if equals else "".join(value[index + 1 : index + 2])
            if is_cloud_model(name):
                raise ValueError(cloud_refusal(name))
        return value

    # Umgebungsvariablen für den Server-Prozess (keine Secrets; die liegen im Schlüsselbund).
    env: dict[str, str] = {}
    tools: dict[str, RiskClass]
    # Optional: CONFIRM-Werkzeug -> Vorschau-Werkzeug desselben Servers (schreibt nichts). Das
    # Vorschau-Werkzeug steht nicht in `tools` und wird dem Modell nie angeboten.
    previews: dict[str, str] = {}
    # Optional: internes Werkzeug, das fällige Erinnerungen abholt (ADR-013). Der Core ruft es
    # selbst auf; dem Modell wird es nie angeboten.
    reminders: str | None = None
    # Optional (ADR-025): darf die Rückfrage dieses Werkzeugs per Stimme beantwortet werden?
    # Ohne Eintrag gilt die Risikoklasse: nur WRITE_REVERSIBLE (ADR-023). `true` erlaubt es auch
    # für IRREVERSIBLE (dann mit "Ja, ausführen"), `false` verbietet es auch für WRITE_REVERSIBLE.
    voice_confirm: dict[str, bool] = {}
    # Optional: Zeitgrenze je Werkzeugaufruf in Sekunden (Standard des Hubs: 90). Für Werkzeuge, die
    # legitim lange laufen, etwa Testläufe (M10.1).
    tool_timeout: float | None = Field(default=None, gt=0, le=1800)
    # Liefert dieser Server Inhalte von außen (Web, Dateien, Bildschirm)? Nach so einem Ergebnis
    # gilt in derselben Anfrage keine Bestätigung per Stimme (ADR-025, Fremdinhalt).
    fremdinhalt: bool = False
    # Werkzeuge, deren Ergebnis Mailinhalt ist (M6.4). Wurde so etwas in einer Sitzung geliefert,
    # sind die Werkzeuge aus `sperre_nach_mail` (Senden) in dieser Sitzung gesperrt, bis Master
    # mit "neu" ein neues Gespräch beginnt: der Mailtext bleibt sonst im Verlauf stehen.
    mailinhalt: list[str] = []
    sperre_nach_mail: list[str] = []
    # Hat dieser Server Netz (Websuche, Wetter, Notion)? Nach Fremdinhalt in derselben Anfrage
    # laufen seine Werkzeuge nur mit Rückfrage (PLAN-M4 Abschnitt 2, Fremdinhalt-Regel).
    netz: bool = False
    # "screen": nur, solange der Bildschirm-Schalter im Core an ist (M4.8). Der Hub prüft das.
    requires: Literal["screen"] | None = None
    # Bedient dieser Server Maus und Tastatur (M4.7)? Dann meldet der Hub `input_active` ans HUD
    # (Rahmen), und der Not-Aus legt die Marke an, die der Server vor jedem Schritt prüft.
    eingabe: bool = False
    # Ohne Rückfrage, wenn Master es im Sprachgespräch am selben Rechner selbst sagt (ADR-041).
    # Nur das Foto ist möglich; das Modell von sich aus und jeder andere Weg fragen weiter.
    im_gespraech_frei: list[Literal["look_at_camera"]] = []

    @property
    def internal_tools(self) -> list[str]:
        """Werkzeuge, die nur der Core aufruft (Vorschau, Erinnerungen)."""
        return [*self.previews.values(), *([self.reminders] if self.reminders else [])]

    @model_validator(mode="after")
    def _previews_belong_to_tools(self) -> "McpServerConfig":
        if self.reminders and self.reminders in self.tools:
            raise ValueError(
                f"reminders: '{self.reminders}' darf nicht selbst als Werkzeug angeboten werden"
            )
        for tool in self.voice_confirm:
            if tool not in self.tools:
                raise ValueError(f"voice_confirm: '{tool}' ist nicht in tools deklariert")
        for tool in self.im_gespraech_frei:
            if tool not in self.tools:
                raise ValueError(f"im_gespraech_frei: '{tool}' ist nicht in tools deklariert")
        # Ein Netz-Server (seiten) liest selbst keine Mail, darf sich danach aber auch sperren.
        lock_alone = self.netz and not self.mailinhalt
        if bool(self.mailinhalt) != bool(self.sperre_nach_mail) and not lock_alone:
            raise ValueError(
                "mailinhalt und sperre_nach_mail gehören zusammen: ohne beides gäbe es keine Sperre"
            )
        for tool in [*self.mailinhalt, *self.sperre_nach_mail]:
            if tool not in self.tools:
                raise ValueError(f"mailinhalt/sperre_nach_mail: '{tool}' ist nicht deklariert")
        for tool, preview in self.previews.items():
            if tool not in self.tools:
                raise ValueError(f"previews: '{tool}' ist nicht in tools deklariert")
            if preview in self.tools:
                raise ValueError(
                    f"previews: '{preview}' darf nicht selbst als Werkzeug angeboten werden"
                )
        return self


class CloudConfig(BaseModel):
    """Abschnitt `[cloud]` in jarvis.toml. Ohne Anbieter bleibt die Stufe unbenutzbar."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    provider: str | None = Field(default=None, max_length=40)  # nur Anzeigename
    model: str | None = Field(default=None, max_length=80)
    # OpenAI-kompatible Schnittstelle des Anbieters; nur verschlüsselt (https).
    base_url: str | None = None
    # Hauptmodell (ADR-035): antwortet im Gespräch, das lokale springt bei Ausfall ein.
    # Mail-Inhalte bleiben lokal.
    main: bool = False
    # Zusätzliche Felder der Anfrage, z. B. um bei NVIDIA das lange Nachdenken abzuschalten.
    extra_body: dict[str, Any] = {}

    @field_validator("base_url")
    @classmethod
    def _https_only(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("cloud.base_url muss mit https:// beginnen.")
        return value.rstrip("/") if value else value

    @property
    def usable(self) -> bool:
        """Eingeschaltet UND vollständig eingerichtet."""
        return self.enabled and bool(self.provider and self.model and self.base_url)


class TelegramConfig(BaseModel):
    """Abschnitt `[telegram]` (M17.9, ADR-038). Ohne `chat_id` antwortet niemandem."""

    model_config = ConfigDict(extra="forbid")

    # Nur dieser private Chat wird beantwortet.
    chat_id: int | None = None
    # Nur diese Werkzeug-Server, und dort nur Lesen und lokales Schreiben ohne Rückfrage.
    server: list[str] = ["weather", "notes"]


class DiscordConfig(BaseModel):
    """Abschnitt `[discord]` (M17.15, ADR-039). Ohne `user_id` startet der Kanal nicht."""

    model_config = ConfigDict(extra="forbid")

    # Nur die Direktnachrichten dieses Kontos werden beantwortet.
    user_id: int | None = None
    # Wie bei Telegram: nur diese Server, dort nur Lesen und lokales Schreiben ohne Rückfrage.
    server: list[str] = ["weather", "notes"]


class DevicesConfig(BaseModel):
    """Abschnitt `[geraete]` (ADR-047): eigene Token je Gerät. Standardmäßig aus."""

    model_config = ConfigDict(extra="forbid")

    # An: andere Geräte brauchen für jede /v1/*-Anfrage ihr eigenes Token (`jarvis geraete neu`);
    # `api_token` gilt dann nur noch auf diesem Rechner.
    aktiv: bool = False
    # Lokales Ollama-Modell mit Bildern für Fotos vom Mac (ADR-054). Ohne: kein Foto.
    bildmodell: str | None = None
    # "Gute Nacht" am Mac beendet JARVIS an diesem Windows-PC ganz, statt nur das HUD auszublenden
    # (ADR-023). Danach hat auch der Mac bis zum nächsten Start hier keinen Core mehr.
    gute_nacht_beendet: bool = False

    @field_validator("bildmodell")
    @classmethod
    def _local_picture_model(cls, value: str | None) -> str | None:
        if value and is_cloud_model(value):
            raise ValueError(cloud_refusal(value))
        return value


class VoiceConfig(BaseModel):
    """Abschnitt `[voice]` in jarvis.toml (M2, ADR-023). Der Sprachclient ist standardmäßig aus."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    # Adresse des Cores; wie ollama_base_url nur eigener Rechner, Heimnetz oder Tailnet.
    core_url: str = "http://127.0.0.1:8765"
    # Reisemodus (ADR-057): fehlt der PC, fragt der Sprachclient den Core auf diesem Rechner, wenn
    # der sich als Reise-Core meldet ([reise] aktiv), und sagt "Getrennt vom PC, Reisemodus".
    reisemodus: bool = False
    # Als Client eines anderen Cores (ADR-047): das Token dieses Geräts (Eintrag `geraet_token`)
    # statt `api_token`. Es geht nur an diesen Rechner oder ins Tailnet.
    geraet_token: bool = False
    # Die Äußerung direkt nach "Hey Jarvis" am PC erkennen lassen (ADR-047). Braucht am PC das
    # Recht `ton` für dieses Gerät.
    erkennung_am_pc: bool = False
    # Was der PC auf diesem Rechner auslösen darf (ADR-047); leer = nichts. Nur dieser Rechner
    # ändert die Liste. Apps öffnen nur mit Namen aus `aktion_apps`.
    aktionen: list[Literal["app", "lautstaerke", "medien", "mitteilung"]] = []
    aktion_apps: list[str] = []
    # Ein Foto dieses Rechners an den PC (ADR-054), jedes Mal mit Rückfrage hier.
    kamera_an_pc: bool = False
    # "auto" (nur Deutsch und Englisch) riet oft die falsche Sprache. "en", "hi" (Hindi) und "pt"
    # (brasilianisches Portugiesisch): verstehen, antworten und sprechen in dieser Sprache; feste
    # Befehle bleiben deutsch. Nach dem Wechsel einmal `jarvis voice setup` (lädt die Stimme).
    language: Literal["auto", "de", "en", "hi", "pt"] = "de"
    # Sprechpausen: so lange Stille beendet einen Satz (nur der Platzhalter-Erkenner; M2.4).
    end_silence_seconds: float = Field(default=0.8, ge=0.2, le=3.0)
    listen_timeout_seconds: float = Field(default=6.0, ge=1.0, le=30.0)
    max_utterance_seconds: float = Field(default=30.0, ge=5.0, le=120.0)
    # Folgefragen ohne Wake Word: so lange bleibt das Mikrofon nach der Antwort offen.
    follow_up_seconds: float = Field(default=8.0, ge=0.0, le=60.0)
    # Unterbrechen: "off" gar nicht, "key" nur per Tastenkürzel, "voice" per Stimme (Kopfhörer).
    barge_in: Literal["off", "key", "voice"] = "key"
    # Handstopp (M17.10, nur Mac): eine offene Hand vor der Kamera unterbricht das Sprechen. Die
    # Kamera läuft dafür, solange JARVIS spricht; Bilder bleiben im Speicher des Hilfsprogramms.
    hand_stop: bool = False
    # Per Stimme bestätigen (nur WRITE_REVERSIBLE, nur mit Sprecherprüfung; ADR-023).
    confirm_by_voice: bool = False
    # Globale Tastenkürzel (pynput-Schreibweise). Leer = ausgeschaltet.
    hotkey_listen: str = (
        "<ctrl>+<alt>+j"  # sofort zuhören (wie das Wake Word), weckt aus dem Schlaf
    )
    # Mikrofon ganz schließen / wieder öffnen. Nicht Strg+Alt+M: das ist AltGr+M ("µ").
    hotkey_mute: str = "<ctrl>+<alt>+s"
    hotkey_interrupt: str = "<ctrl>+<alt>+x"  # Sprechen und laufende Anfrage beenden
    hotkey_dictation: str = "<ctrl>+<alt>+d"  # Diktiermodus an/aus
    # Doppelklatschen als Start (aus, weil es auch auf Geräusche anspricht); Schwelle 0 bis 1.
    # "Hey Ultron" und das Team ("Hey Athena") zusätzlich zu "Hey Jarvis" (M17.13). Dafür geht in
    # Bereitschaft JEDER gehörte Satz lokal durch die Spracherkennung; behalten wird nur, was mit
    # dem Namen beginnt.
    wake_ultron: bool = False
    clap_wake: bool = False
    clap_threshold: float = Field(default=0.3, ge=0.05, le=0.95)
    # Nur Mac: Doppelklatschen, dann binnen 5 s "Hey Jarvis" öffnet HUD, Startlied und HUD am PC.
    klatsch_start: bool = False
    # Zum Einstellen von `clap_threshold`: Zeit, Pegel, Dauer, Abstand und Grund je Klatschen ins
    # lokale Log des Sprachclients. Nur Zahlen, kein Ton, kein Text.
    klatsch_messen: bool = False
    # Mit `klatsch_start`: danach Lied anhalten, fragen, zuhören, Disziplin-App am PC (ADR-062).
    klatsch_begruessung: bool = False
    # Schweigt der PC bei dieser Geste, weckt der Mac ihn (Wake-on-LAN, ADR-003 Nachtrag). Nur
    # mit beiden Gerätenummern (PC-Netzwerkkarte, Router zu Hause); leer = aus.
    pc_wecken_mac: str = Field(default="", repr=False)
    pc_wecken_router: str = Field(default="", repr=False)
    # Wake Word mitten im Satz (M2.10): so viele Sekunden Audio vor dem Wake Word bleiben NUR im
    # Arbeitsspeicher und gehen mit in die Erkennung. 0 = aus (es wird dann nichts vorgehalten).
    pre_roll_seconds: float = Field(default=0.0, ge=0.0, le=15.0)
    # Sprecherprüfung (M2.9): nur Masters Stimme zählt. Braucht `jarvis voice anlernen`.
    speaker_check: bool = False
    speaker_threshold: float = Field(default=0.5, ge=0.1, le=0.95)
    # Diktiermodus (M2.12): endet nach so vielen Sekunden Stille von selbst.
    dictation_idle_seconds: float = Field(default=60.0, ge=5.0, le=600.0)
    # Geräte (Name oder Teil davon); None = Standardgerät.
    mic_device: str | None = None
    speaker_device: str | None = None
    models_dir: Path = Path("voice")
    stt_model: str = "base"
    # Spracherkennung auf "cpu" oder der NVIDIA-Grafikkarte ("cuda", braucht CUDA 12 und cuDNN 9).
    stt_device: Literal["cpu", "cuda"] = "cpu"
    # Ab diesem Wert (0 bis 1) gilt das Wake Word als erkannt; niedriger = empfindlicher.
    wake_threshold: float = Field(default=0.5, ge=0.05, le=0.99)
    # Stimme Deutsch: Frauenstimme "de_DE-kerstin-low" (Standard) oder Männerstimme
    # "de_DE-thorsten-medium". Nach dem Wechsel einmal `jarvis voice setup` (lädt die Stimme).
    tts_voice_de: str = "de_DE-kerstin-low"
    tts_voice_en: str = "en_GB-northern_english_male-medium"
    # Stimmlage der Sprachausgabe: 1.0 = wie aufgenommen, 1.1 = etwas heller (Tempo bleibt).
    tts_pitch: float = Field(default=1.0, ge=0.85, le=1.2)
    # Stimme wie Ultron (tiefer, metallisch) gleich beim Start; sonst "Ultron-Stimme an".
    tts_metallic: bool = False

    @field_validator("hotkey_listen", "hotkey_mute", "hotkey_interrupt", "hotkey_dictation")
    @classmethod
    def _hotkey_format(cls, value: str) -> str:
        import re

        pattern = (
            r"(<(ctrl|alt|shift|cmd|alt_gr)>\+)+"
            r"([a-z0-9]|<f([1-9]|1[0-9]|2[0-4])>|<(space|home|end|insert|delete|page_up|page_down)>)"
        )
        if value and not (
            re.fullmatch(pattern, value) and any(m in value for m in ("ctrl", "alt", "cmd"))
        ):
            raise ValueError(
                "Tastenkürzel wie <ctrl>+<alt>+j, mit Strg, Alt oder Cmd (oder leer lassen)."
            )
        plain = "<ctrl>" in value and "<alt>" in value and "<shift>" not in value
        if plain and value.rsplit("+", 1)[-1] in "qem237890":
            raise ValueError(
                f"{value} ist auf deutscher Tastatur ein AltGr-Zeichen (z. B. @, €, µ) und "
                "würde beim Tippen auslösen. Bitte eine andere Taste wählen."
            )
        return value

    @model_validator(mode="after")
    def _hotkeys_are_distinct(self) -> "VoiceConfig":
        used = [
            k
            for k in (
                self.hotkey_listen,
                self.hotkey_mute,
                self.hotkey_interrupt,
                self.hotkey_dictation,
            )
            if k
        ]
        if len(used) != len(set(used)):
            raise ValueError("Jedes Tastenkürzel darf nur einmal vergeben sein.")
        return self

    @field_validator("core_url")
    @classmethod
    def _local_core(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("voice.core_url muss mit http:// oder https:// beginnen.")
        if not is_private_host(urlsplit(value).hostname or ""):
            raise ValueError(
                "voice.core_url muss auf diesen Rechner, das Heimnetz oder das Tailnet zeigen."
            )
        return value.rstrip("/")

    @model_validator(mode="after")
    def _remote_recognition_needs_a_device(self) -> "VoiceConfig":
        if self.erkennung_am_pc and not self.geraet_token:
            raise ValueError("erkennung_am_pc braucht geraet_token = true.")
        if self.erkennung_am_pc and self.pre_roll_seconds > 0:
            raise ValueError(
                "erkennung_am_pc geht nicht mit pre_roll_seconds: Ton von vor dem Weckwort "
                "verlässt diesen Rechner nicht (pre_roll_seconds = 0)."
            )
        return self

    @model_validator(mode="after")
    def _travel_needs_a_device(self) -> "VoiceConfig":
        if self.reisemodus and not self.geraet_token:
            raise ValueError("voice.reisemodus braucht geraet_token = true (Client des PC).")
        return self

    @model_validator(mode="after")
    def _actions_need_a_device(self) -> "VoiceConfig":
        if (self.aktionen or self.kamera_an_pc) and not self.geraet_token:
            raise ValueError("voice.aktionen und voice.kamera_an_pc brauchen geraet_token = true.")
        return self

    @model_validator(mode="after")
    def _device_token_only_in_tailnet(self) -> "VoiceConfig":
        if self.geraet_token and not is_listen_host(urlsplit(self.core_url).hostname or ""):
            raise ValueError(
                "Mit geraet_token muss voice.core_url auf diesen Rechner oder ins Tailnet zeigen "
                "(100.x.y.z oder *.ts.net), sonst ginge das Token unverschlüsselt durchs Netz."
            )
        return self


class StartSongConfig(BaseModel):
    """Abschnitt `[startmusik]` (ADR-026): das feste Startlied des Mac-HUD. Standardmäßig fragt
    JARVIS auch dafür."""

    model_config = ConfigDict(extra="forbid")

    ohne_rueckfrage: bool = False
    # Die Begrüßung nach der Klatsch-Geste darf genau dieses selbst gestartete Lied anhalten
    # (ADR-062). Wirkt nur mit `ohne_rueckfrage`.
    pause_zur_begruessung: bool = False


class TravelConfig(BaseModel):
    """Abschnitt `[reise]` (ADR-057): dieser Core ist der Reise-Core am Mac. An: nur Modelle auf
    diesem Rechner, nie ein Cloud-Modell, nur die genannten Werkzeug-Server."""

    model_config = ConfigDict(extra="forbid")

    aktiv: bool = False
    server: list[str] = ["notes", "memory", "projekte", "system"]

    @field_validator("server")
    @classmethod
    def _never_forge(cls, value: list[str]) -> list[str]:
        if "forge" in value:
            raise ValueError("reise.server: forge startet Claude Code, ein Cloud-Modell.")
        return value


class ConfigFileMissing(Exception):
    """Die über JARVIS_CONFIG genannte Datei fehlt (deutsche Meldung)."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="JARVIS_",
        toml_file="jarvis.toml",
        extra="forbid",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    # Rückfall (ADR-032): antwortet das Ollama unter `ollama_base_url` nicht (PC aus, Tailscale
    # weg), fragt JARVIS dieses zweite Ollama mit `model_fallback`. Beides oder nichts.
    ollama_fallback_url: str | None = None
    model_fallback: str | None = None
    model: str | None = None
    # Zwei Modelle (M1.1): kurze Fragen ohne Werkzeugbedarf gehen an `model_fast`, alles andere an
    # `model_strong` (Alias für `model`). Ohne `model_fast` gibt es keinen Router.
    model_fast: str | None = None
    model_strong: str | None = None
    # Nachdenken (Thinking) von Modellen wie qwen3.5: aus, damit Antworten in Sekunden statt Minuten
    # kommen. Auf schnellerer Hardware einschaltbar (bessere Antworten bei schweren Aufgaben).
    model_thinking: bool = False
    # Sub-Agenten (M1.2): so viele laufen zugleich. 1 = nacheinander (ein lokales Modell).
    subagent_parallel: int = Field(default=1, ge=1, le=4)
    router_tool_match: float = Field(default=0.6, gt=0.0, le=1.0)
    data_dir: Path = Path("data")
    log_level: str = "INFO"
    # Gesprächsverlauf je Sitzung (nur im Arbeitsspeicher, ADR-009). 0 Runden = kein Verlauf.
    history_max_turns: int = Field(default=10, ge=0, le=100)
    history_max_chars: int = Field(default=16_000, ge=1_000, le=200_000)
    # Kontextfenster des Modells in Tokens. Ollama nutzt über die OpenAI-Schnittstelle seinen
    # Server-Standard (4096, außer OLLAMA_CONTEXT_LENGTH ist gesetzt) und kürzt längere Prompts
    # still von vorn, also zuerst die Systemanweisung. Der Verlauf wird daran angepasst.
    context_tokens: int = Field(default=4096, ge=2048, le=1_048_576)
    mcp_servers: dict[str, McpServerConfig] = {}
    # Werkzeugauswahl (M1.4): so viele der passendsten Werkzeuge bekommt das Modell je Anfrage.
    # 0 = alle anbieten. Braucht das Embedding-Modell von Ollama; ohne es werden alle angeboten.
    tool_select_limit: int = Field(default=0, ge=0, le=100)
    # Werkzeuge, die die Auswahl IMMER mit anbietet (zusätzlich zu den passendsten), z. B. die
    # Notiz-Werkzeuge: ein kleines Modell findet sie sonst bei kurzen Aufträgen nicht.
    tool_select_always: list[str] = Field(default_factory=list, max_length=50)
    embed_model: str = Field(default="nomic-embed-text", min_length=1, max_length=80)
    # Wohnort für Fragen ohne Ortsangabe (z. B. "Wie ist das Wetter?"), etwa "Dortmund".
    home_location: str | None = Field(default=None, max_length=80)
    # Wie sich der Assistent nennt und zeigt (M17.13). Hören auf "Hey Ultron": voice.wake_ultron.
    name: Literal["JARVIS", "Ultron"] = "JARVIS"
    # Wie JARVIS den Nutzer anspricht (Masterauftrag: "Master").
    anrede: str = Field(default="Master", min_length=1, max_length=40)
    # Geplante Routinen (M7): Morgenbriefing, Abendrückblick, Wochen-/Monats-/Jahresrückblick.
    routinen: list[RoutineConfig] = []
    heartbeat: HeartbeatConfig = HeartbeatConfig()
    push: PushConfig = PushConfig()
    nachtschicht: NightConfig = NightConfig()
    backup: BackupConfig = BackupConfig()  # M13.3
    waechter: WatchdogConfig = WatchdogConfig()  # M13.9
    spiegel: MirrorConfig = MirrorConfig()  # ADR-034
    # Stichworte für den Befehl "Countdown" (M7.8): Termine mit einem dieser Wörter im Titel.
    countdown_stichworte: list[str] = ["klausur", "prüfung", "abgabe", "spiel", "match", "turnier"]
    # Modi (M6.8): Einstellungen je Modus; fehlende Modi behalten ihre Vorbelegung.
    modi: dict[str, ModeConfig] = {}
    # Agenten-Team (M14.2): fehlende Rollen und Felder behalten ihre Vorbelegung.
    team: dict[str, RoleConfig] = {}
    # Cloud-Stufe (M1.6, ADR-021): ein abgeschaltetes Gerüst, standardmäßig aus und ohne Anbieter.
    cloud: CloudConfig = CloudConfig()
    reise: TravelConfig = TravelConfig()  # ADR-057
    startmusik: StartSongConfig = StartSongConfig()  # ADR-026
    # Sprachclient (M2, ADR-023): standardmäßig aus.
    voice: VoiceConfig = VoiceConfig()
    telegram: TelegramConfig = TelegramConfig()
    discord: DiscordConfig = DiscordConfig()
    # Zugangstoken für /v1/* (ADR-011). None = automatisch: Pflicht, sobald host nicht lokal ist.
    require_api_token: bool | None = None
    # Zweite Adresse nur fürs Handy (Tailnet-IP dieses Rechners). Lokal geht weiter alles ohne
    # Token, über diese Adresse ist das Token Pflicht (M15.3).
    phone_host: str | None = None
    # Masters Entscheidung 17.12.: false = das Handy braucht kein Token. Dann darf JEDES Gerät im
    # Tailnet JARVIS bedienen; erlaubt nur für eine Tailscale-Adresse (100.64.0.0/10).
    phone_token: bool = True
    # Eigene Token je Gerät (ADR-047). Aus: wie bisher.
    geraete: DevicesConfig = DevicesConfig()
    # Aufgabe ohne Client (ADR-047): an läuft eine nummerierte Anfrage weiter, wenn die Verbindung
    # abreißt, höchstens 10 Minuten. Aus: sie wird wie bisher abgebrochen.
    aufgabe_ohne_client: bool = False

    @field_validator("phone_host")
    @classmethod
    def _phone_host_in_tailnet(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ip = ipaddress.ip_address(value.strip())
        except ValueError:
            raise ValueError("phone_host muss eine IP-Adresse sein (tailscale ip -4).") from None
        if not _in_tailnet(ip):
            raise ValueError(
                "phone_host muss die Tailscale-Adresse dieses Rechners sein (tailscale ip -4), "
                "keine Heimnetz-Adresse wie 192.168.x.x."
            )
        return str(ip)

    @model_validator(mode="after")
    def _open_phone_only_in_tailnet(self) -> Self:
        tailnet = ipaddress.ip_network("100.64.0.0/10")
        open_phone = None if self.phone_token else self.phone_host
        if open_phone and ipaddress.ip_address(open_phone) not in tailnet:
            raise ValueError("phone_token = false geht nur mit einer Tailscale-Adresse.")
        return self

    @model_validator(mode="after")
    def _devices_need_a_token_everywhere(self) -> Self:
        if self.geraete.aktiv and not self.phone_token:
            raise ValueError(
                "[geraete] aktiv = true verlangt auch vom iPhone ein Token: phone_token = false "
                "entfernen und dem iPhone eines geben (jarvis geraete neu iphone)."
            )
        return self

    @field_validator("host")
    @classmethod
    def _only_localhost_or_tailnet(cls, value: str) -> str:
        host = value.strip()
        if not is_listen_host(host):
            raise ValueError(
                "host muss localhost oder eine Tailnet-Adresse sein (127.0.0.1, 100.x.y.z aus "
                "tailscale ip -4 oder ein Name auf .ts.net). Heimnetz-Adressen wie 192.168.x.x "
                "und alle Schnittstellen (0.0.0.0) sind nicht erlaubt."
            )
        return host

    @model_validator(mode="after")
    def _tailnet_host_needs_token(self) -> Self:
        name = self.host.strip("[]").lower().rstrip(".")
        with contextlib.suppress(ValueError):
            if ipaddress.ip_address(_dotted(name)).is_loopback:
                name = "localhost"
        if self.require_api_token is False and name != "localhost":
            raise ValueError(
                "require_api_token = false geht nur, wenn host auf localhost steht: "
                "Zugriffe aus dem Netz brauchen das Zugangstoken."
            )
        return self

    @field_validator("routinen")
    @classmethod
    def _unique_routines(cls, value: list[RoutineConfig]) -> list[RoutineConfig]:
        names = [routine.name for routine in value]
        if any(name.startswith("_") for name in names):
            raise ValueError("Routinennamen dürfen nicht mit _ beginnen.")
        if len(set(names)) != len(names):
            raise ValueError("Jede Routine braucht einen eigenen Namen.")
        return value

    @field_validator("modi")
    @classmethod
    def _known_modes(cls, value: dict[str, ModeConfig]) -> dict[str, ModeConfig]:
        unknown = sorted(set(value) - {"match", "gym", "school", "focus", "erklaeren"})
        if unknown:
            raise ValueError(
                f"Unbekannter Modus {unknown}; erlaubt: match, gym, school, focus, erklaeren."
            )
        return value

    def team_pitches(self) -> dict[str, float]:
        own = {name: role.tonhoehe for name, role in self.team.items()}
        return {name: own.get(name.casefold()) or pitch for name, pitch in TEAM_PITCH.items()}

    @field_validator("team")
    @classmethod
    def _known_agents(cls, value: dict[str, RoleConfig]) -> dict[str, RoleConfig]:
        unknown = sorted(set(value) - set(TEAM))
        if unknown:
            raise ValueError(f"Unbekannter Agent {unknown}; erlaubt: {', '.join(TEAM)}.")
        return value

    @field_validator("log_level")
    @classmethod
    def _known_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in LOG_LEVELS:
            raise ValueError(f"log_level muss eines von {', '.join(LOG_LEVELS)} sein.")
        return level

    @field_validator("ollama_base_url", "ollama_fallback_url")
    @classmethod
    def _require_http_url(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        if not value.startswith(("http://", "https://")):
            raise ValueError(f"{info.field_name} muss mit http:// oder https:// beginnen.")
        if not is_private_host(urlsplit(value).hostname or ""):
            # Gesprächsinhalte verlassen nie das eigene Netz: keine Cloud-Modelle (ADR-003).
            raise ValueError(
                f"{info.field_name} muss auf diesen Rechner, das Heimnetz oder das Tailnet zeigen "
                "(keine Cloud-Modelle)."
            )
        return value.rstrip("/")

    @field_validator("model", "model_fast", "model_strong", "model_fallback", "embed_model")
    @classmethod
    def _local_model_name(cls, value: str | None) -> str | None:
        if value is not None and is_cloud_model(value):
            raise ValueError(cloud_refusal(value))
        return value

    @model_validator(mode="after")
    def _fallback_is_complete(self) -> Self:
        if bool(self.ollama_fallback_url) != bool(self.model_fallback):
            raise ValueError("ollama_fallback_url und model_fallback gehören zusammen.")
        return self

    @model_validator(mode="after")
    def _travel_core_stays_here(self) -> Self:
        """Hier statt an den Aufrufstellen: kein Weg (Server, Chat, Sprache) kommt daran vorbei."""
        if not self.reise.aktiv:
            return self
        for url in (self.ollama_base_url, self.ollama_fallback_url):
            if url and not _on_this_computer(url):
                raise ValueError(
                    "Reisemodus ([reise] aktiv): ollama_base_url und ollama_fallback_url müssen "
                    "auf diesen Rechner zeigen (127.0.0.1)."
                )
        self.cloud = CloudConfig()
        self.mcp_servers = {
            name: server
            for name, server in self.mcp_servers.items()
            # forge auch unter anderem Namen: am Modulnamen oder am Werkzeug erkannt
            if name in self.reise.server
            and not any("mcp_servers.forge" in arg for arg in server.args)
            and "claude_task" not in server.tools
        }
        for name, server in self.mcp_servers.items():
            if not all(_on_this_computer(url) for url in _ollama_urls(server.args)):
                raise ValueError(
                    f"Reisemodus ([reise] aktiv): mcp_servers.{name} muss das Ollama auf diesem "
                    "Rechner nutzen (127.0.0.1)."
                )
        return self

    @model_validator(mode="after")
    def _tool_names_are_unique(self) -> Self:
        """Werkzeugnamen sind global: das Modell ruft sie ohne Servernamen auf."""
        owner: dict[str, str] = {}
        for server, cfg in self.mcp_servers.items():
            for tool in (*cfg.tools, *cfg.internal_tools):
                if tool in owner:
                    raise ValueError(
                        f"Werkzeug '{tool}' ist doppelt deklariert "
                        f"(mcp_servers.{owner[tool]} und mcp_servers.{server})."
                    )
                owner[tool] = server
        return self

    @property
    def audit_db_path(self) -> Path:
        return self.data_dir / "audit.sqlite3"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Reihenfolge = Priorität: init > Umgebung > jarvis.toml. Kein .env-Laden.
        toml = TomlConfigSettingsSource(settings_cls, toml_file=config_path())
        return (init_settings, env_settings, toml)

    @classmethod
    def load(cls) -> Self:
        explicit = os.environ.get(CONFIG_ENV)
        if explicit and not Path(explicit).is_file():
            # Eine ausdrücklich genannte Datei darf nicht still durch Standardwerte ersetzt werden.
            raise ConfigFileMissing(
                f"{CONFIG_ENV} zeigt auf '{explicit}', die Datei gibt es nicht."
            )
        settings = cls()
        path = config_path()
        if not settings.data_dir.is_absolute() and path.is_file():
            # Ein Audit-Log je Installation, nicht eins je Ordner, aus dem `jarvis` gestartet wird.
            settings.data_dir = path.resolve().parent / settings.data_dir
        return settings


def load_settings() -> Settings:
    return Settings.load()
