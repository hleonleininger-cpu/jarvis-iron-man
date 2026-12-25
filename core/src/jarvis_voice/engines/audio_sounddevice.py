# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Mikrofon und Lautsprecher über `sounddevice` (PortAudio). Das Mikrofon läuft nur, solange der
Strom geöffnet ist: `close()` schließt ihn wirklich (Schlafmodus, harte Stummschaltung)."""

import asyncio
import contextlib
import sys
import threading
import time
from typing import Any, NoReturn

from jarvis_voice.audio import tone
from jarvis_voice.engines import need
from jarvis_voice.protocols import FRAME_SAMPLES, SAMPLE_RATE, DeviceMissing, MicrophoneLost

BLOCK_FRAMES = 1024  # Schreibblöcke der Ausgabe: so schnell wirkt ein Stopp
QUEUE_FRAMES = 300  # ca. 10 s Puffer; bei Überlauf fallen die ältesten Frames weg
# So lange kein Frame: das Mikrofon ist weg (Stille liefert auch Frames). So lange kein Platz im
# Puffer: der Lautsprecher ist weg.
SILENT_SECONDS = 5.0
RELEASE_SECONDS = 1.0  # so lange darf ein Schreibvorgang beim Freigeben noch dauern
# Am Mac kehrt `write` nie zurück, wenn ein Stopp kommt, während der Puffer voll ist: Der nächste
# Ton wartete dann bis zur nächsten Antwort. Dort schreibt JARVIS nur, was gerade Platz hat.
WAITS_FOR_ROOM = sys.platform == "darwin"
ROOM_SECONDS = 0.005
CUES = {"wake": (880.0, 0.09), "listen_done": (660.0, 0.06), "listen": (520.0, 0.05)}


def find_device(sd: Any, name: str | None, kind: str) -> int | None:
    """Index des Geräts, dessen Name `name` enthält (kind: "input" oder "output").
    Mit "Name | Treiber" (z. B. "AirPods | DirectSound") zählen nur Geräte dieses Treibers."""
    if not name:
        return None
    name, _, driver = (part.strip() for part in name.partition("|"))
    key = f"max_{kind}_channels"
    devices: list[dict[str, Any]] = list(sd.query_devices())
    named = [
        index
        for index, device in enumerate(devices)
        if device[key] > 0 and name.casefold() in str(device["name"]).casefold()
    ]
    matches = [i for i in named if driver.casefold() in _hostapi_name(sd, devices[i]).casefold()]
    if matches:
        # Unter Windows gibt es dasselbe Gerät mehrfach (MME, WASAPI, ...). MME rechnet Abtastraten
        # selbst um; WASAPI und WDM-KS verlangen die Rate des Geräts. Deshalb MME zuerst.
        return next((i for i in matches if _is_mme(sd, devices[i])), matches[0])
    if named:  # Windows führt getrennte Bluetooth-Geräte bei einem anderen Treiber weiter
        raise DeviceMissing(
            f"'{name}' ist bekannt, aber nicht verbunden (nicht über {driver} erreichbar). "
            "In den Bluetooth-Einstellungen verbinden, dann noch einmal starten."
        )
    names = ", ".join(str(d["name"]) for d in devices if d[key] > 0)
    raise DeviceMissing(f"Kein {kind}-Gerät mit '{name}'. Vorhanden: {names or 'keines'}.")


def _hostapi_name(sd: Any, device: dict[str, Any]) -> str:
    try:
        return str(sd.query_hostapis(device["hostapi"])["name"])
    except Exception:  # Attrappen oder alte PortAudio-Versionen ohne Host-API-Angabe
        return ""


def _is_mme(sd: Any, device: dict[str, Any]) -> bool:
    return "MME" in _hostapi_name(sd, device)


def list_devices(sd: Any) -> list[tuple[int, str, int, int]]:
    """(Index, Name, Eingangskanäle, Ausgangskanäle) aller Geräte."""
    return [
        (i, str(d["name"]), int(d["max_input_channels"]), int(d["max_output_channels"]))
        for i, d in enumerate(sd.query_devices())
    ]


class _Converting:
    """Ausgabestrom mit Umrechnung der Abtastrate (lineare Interpolation reicht für Sprache)."""

    def __init__(self, stream: Any, rate_in: int, rate_out: int, np: Any) -> None:
        self._stream, self._in, self._out, self._np = stream, rate_in, rate_out, np

    @property
    def active(self) -> bool:
        return bool(self._stream.active)

    @property
    def write_available(self) -> int:
        return int(self._stream.write_available * self._in / self._out)

    def start(self) -> None:
        self._stream.start()

    def abort(self) -> None:
        self._stream.abort()

    def close(self) -> None:
        self._stream.close()

    def write(self, samples: Any) -> None:
        np = self._np
        data = samples[:, 0].astype(np.float32)
        count = max(1, int(len(data) * self._out / self._in))
        out = np.interp(np.linspace(0, len(data) - 1, count), np.arange(len(data)), data)
        self._stream.write(out.astype(np.int16).reshape(-1, 1))


def resample_pcm(np: Any, pcm: bytes, rate: int) -> bytes:
    """int16-Mono von `rate` auf die Modellrate (SAMPLE_RATE) umrechnen."""
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    count = max(1, int(len(samples) * SAMPLE_RATE / rate))
    out = np.interp(np.linspace(0, len(samples) - 1, count), np.arange(len(samples)), samples)
    return out.astype(np.int16).tobytes()


class SoundDeviceSource:
    def __init__(self, device: str | None = None, sink: "SoundDeviceSink | None" = None) -> None:
        self._sd = need("sounddevice", "Mikrofon und Lautsprecher")
        self._device = device
        self._sink = sink
        self._lost = False
        self._stream: Any = None
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    async def open(self) -> None:
        if self._stream is not None:
            return
        fresh = self._lost and (self._sink is None or self._sink.release())
        if fresh:
            self._read_devices_again()
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue()
        index = find_device(self._sd, self._device, "input")

        np = need("numpy", "Signalverarbeitung")

        def make_callback(rate: int) -> Any:
            def callback(indata: Any, frames: int, time: Any, status: Any) -> None:
                del frames, time, status
                loop = self._loop
                if loop is not None:
                    pcm = (
                        bytes(indata)
                        if rate == SAMPLE_RATE
                        else resample_pcm(np, bytes(indata), rate)
                    )
                    loop.call_soon_threadsafe(self._put, pcm)

            return callback

        try:
            self._stream = self._sd.RawInputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME_SAMPLES,
                device=index, callback=make_callback(SAMPLE_RATE),
            )  # fmt: skip
        except self._sd.PortAudioError:
            # Manche Windows-Treiber (WDM-KS) nehmen 16 kHz nicht an: dann mit der eigenen Rate des
            # Geräts öffnen und die Frames auf 16 kHz umrechnen.
            rate = int(self._sd.query_devices(index, "input")["default_samplerate"])
            self._stream = self._sd.RawInputStream(
                samplerate=rate, channels=1, dtype="int16",
                blocksize=FRAME_SAMPLES * rate // SAMPLE_RATE,
                device=index, callback=make_callback(rate),
            )  # fmt: skip
        self._stream.start()
        if fresh:  # erst jetzt: Fehlt das Gerät noch, liest auch der nächste Versuch neu ein
            self._lost = False

    def _read_devices_again(self) -> None:
        """PortAudio kennt nur die Geräte von seinem Start. Absichtlich ohne eigenen Thread: So
        öffnet niemand mittendrin einen Strom, den PortAudio dabei wegräumt."""
        with contextlib.suppress(Exception):
            self._sd._terminate()
        self._sd._initialize()

    def _put(self, data: bytes) -> None:
        if self._queue.qsize() >= QUEUE_FRAMES:
            self._queue.get_nowait()  # lieber alte Frames verlieren als immer weiter zurückfallen
        self._queue.put_nowait(data)

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None and self._lost:
            for end in (stream.abort, stream.close):  # ohne Gerät darf beides scheitern
                with contextlib.suppress(Exception):
                    end()
        elif stream is not None:
            stream.stop()
            stream.close()
        self._queue.put_nowait(None)

    def _lose(self, why: str) -> NoReturn:
        self._lost = True
        print(f"Hinweis: {why} Die Audiogeräte werden neu gelesen.", file=sys.stderr)
        raise MicrophoneLost

    async def frames(self):  # noqa: ANN201
        while True:
            try:
                async with asyncio.timeout(SILENT_SECONDS):
                    frame = await self._queue.get()
            except TimeoutError:
                if not self._queue.empty():  # der Core war nur kurz beschäftigt
                    continue
                self._lose("Das Mikrofon liefert keinen Ton mehr.")
            if frame is None:
                return
            if self._sink is not None and self._sink.lost:
                self._lose("Der Lautsprecher nimmt keinen Ton mehr an.")
            yield frame


class SoundDeviceSink:
    def __init__(self, device: str | None = None) -> None:
        self._sd = need("sounddevice", "Mikrofon und Lautsprecher")
        self._np = need("numpy", "Signalverarbeitung")
        self._name = device
        self._device = find_device(self._sd, device, "output")
        self._stale = False  # Gerätenummern neu nachschlagen
        self.lost = False  # der Lautsprecher nimmt nichts mehr an: Geräte neu einlesen
        self._streams: dict[int, Any] = {}
        self._generation = 0
        self._write_lock = threading.Lock()  # PortAudio-Streams vertragen keine zwei Schreiber
        self._moved = float("-inf")  # wann der Lautsprecher zuletzt etwas angenommen hat
        self._beeps: set[asyncio.Task[None]] = set()

    def _stream(self, rate: int) -> Any:
        if self._stale:
            self._device = find_device(self._sd, self._name, "output")
            self._stale = False
        stream = self._streams.get(rate)
        if stream is None:
            try:
                stream = self._sd.OutputStream(
                    samplerate=rate, channels=1, dtype="int16", device=self._device
                )
                stream.start()
            except Exception:  # das Gerät kann diese Rate nicht: mit seiner eigenen Rate spielen
                native = int(self._sd.query_devices(self._device, "output")["default_samplerate"])
                stream = _Converting(
                    self._sd.OutputStream(
                        samplerate=native, channels=1, dtype="int16", device=self._device
                    ),
                    rate,
                    native,
                    self._np,
                )
                stream.start()
            self._streams[rate] = stream
        if not stream.active:
            stream.start()
        return stream

    def _write(self, stream: Any, pcm: bytes, generation: int) -> None:
        samples = self._np.frombuffer(pcm, dtype=self._np.int16).reshape(-1, 1)
        with self._write_lock:
            start, self._moved = 0, time.monotonic()
            while start < len(samples):
                if generation != self._generation:
                    return  # inzwischen gestoppt
                try:
                    room = stream.write_available if WAITS_FOR_ROOM else BLOCK_FRAMES
                    block = samples[start : start + min(room, BLOCK_FRAMES)]
                    if len(block):
                        stream.write(block)
                except Exception:
                    if generation != self._generation:
                        return  # Stopp kam mitten im Schreiben: der Fehler gehört dazu
                    raise
                start += len(block)
                if len(block):
                    self._moved = time.monotonic()
                elif time.monotonic() - self._moved > SILENT_SECONDS:
                    self.lost = True
                    raise OSError("Der Lautsprecher nimmt keinen Ton mehr an.")
                else:
                    time.sleep(ROOM_SECONDS)

    async def play(self, pcm: bytes, sample_rate: int) -> None:
        try:
            await self._play(pcm, sample_rate)
        except Exception:
            self.lost = True  # die Quelle liest dann die Geräte neu ein, sonst bliebe er stumm
            raise

    async def _play(self, pcm: bytes, sample_rate: int) -> None:
        generation = self._generation
        stream = self._stream(sample_rate)
        await asyncio.to_thread(self._write, stream, pcm, generation)

    def stop(self) -> None:
        """Sofort verstummen: laufende Schreibvorgänge enden, gepufferter Ton wird verworfen."""
        self._generation += 1
        for stream in self._streams.values():
            with contextlib.suppress(Exception):  # schon zu: das Ziel (Ruhe) ist erreicht
                if stream.active:
                    stream.abort()

    def release(self) -> bool:
        """Schließt alle Ströme, damit PortAudio die Geräte neu einlesen darf; mit offenen stürzt es
        dabei ab. False: Er spricht gerade, oder ein Schreibvorgang hängt noch."""
        if self._write_lock.locked() and time.monotonic() - self._moved < SILENT_SECONDS:
            return False  # Timer oder Erinnerung zu Ende sprechen, dann neu einlesen
        self.stop()
        if not self._write_lock.acquire(timeout=RELEASE_SECONDS):
            return False
        try:
            for stream in self._streams.values():
                with contextlib.suppress(Exception):
                    stream.close()
            self._streams.clear()
            self._stale, self.lost = True, False
        finally:
            self._write_lock.release()
        return True

    def beep(self, name: str) -> None:
        """Kurzer Hinweiston, ohne zu warten (Aufwachen, Aufnahme beendet, Folgefrage offen)."""
        freq, seconds = CUES.get(name, (700.0, 0.05))
        pcm = tone(freq, seconds, sample_rate=SAMPLE_RATE, level=0.25)
        task = asyncio.ensure_future(self._quiet_play(pcm))
        self._beeps.add(task)
        task.add_done_callback(self._beeps.discard)

    async def _quiet_play(self, pcm: bytes) -> None:
        # Ein misslungener Hinweiston darf nichts stören: Er meldet auch den Lautsprecher nicht als
        # verloren, das risse beim Wecken die Frage ab. Das übernimmt der nächste gesprochene Satz.
        with contextlib.suppress(Exception):
            await self._play(pcm, SAMPLE_RATE)
