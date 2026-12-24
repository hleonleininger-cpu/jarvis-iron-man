# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Wake Word "hey jarvis": openWakeWord (Code Apache-2.0, Modelle CC BY-NC-SA, nur privat) mit
ONNX (M2.1). Version 0.4.0 braucht nur onnxruntime (Windows und macOS); die Modelle kommen aus
`jarvis voice setup`."""

from collections import deque
from pathlib import Path

from jarvis_voice.engines import need

CHUNK_SAMPLES = 1280  # openWakeWord arbeitet mit Vielfachen von 80 ms
# Das Paket hebt 10 s Ton auf und kopiert sie bei jedem Stück ganz in eine Liste, liest davon aber
# nur das Stück und 480 Samples davor. Am M1 war das ein Viertel der Grundlast (gemessen 23.12.);
# die Werte des Modells sind mit dem kurzen Puffer genau dieselben.
RAW_SAMPLES = 2 * CHUNK_SAMPLES


class OpenWakeWordDetector:
    def __init__(
        self, wake: Path, melspectrogram: Path, embedding: Path, threshold: float = 0.5
    ) -> None:
        self._np = need("numpy", "Signalverarbeitung")
        module = need("openwakeword.model", "Wake Word")
        # Schnittstelle von openwakeword 0.4.0 (uv.lock). Neuere Versionen nennen Argumente anders.
        self._model = module.Model(
            wakeword_model_paths=[str(wake)],
            melspec_onnx_model_path=str(melspectrogram), embedding_onnx_model_path=str(embedding),
        )  # fmt: skip
        self._model.preprocessor.raw_data_buffer = deque(maxlen=RAW_SAMPLES)
        self.threshold = threshold
        self.last_score = 0.0
        self._buffer = bytearray()

    def process(self, frame: bytes) -> bool:
        np = self._np
        self._buffer += frame
        hit = False
        while len(self._buffer) >= CHUNK_SAMPLES * 2:
            chunk = np.frombuffer(bytes(self._buffer[: CHUNK_SAMPLES * 2]), dtype=np.int16)
            del self._buffer[: CHUNK_SAMPLES * 2]
            scores = self._model.predict(chunk)
            self.last_score = float(max(scores.values())) if scores else 0.0
            hit = hit or self.last_score >= self.threshold
        if hit:
            self.reset()
        return hit

    def reset(self) -> None:
        self._buffer.clear()
        self._model.reset()
