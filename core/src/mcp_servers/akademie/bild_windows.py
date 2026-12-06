# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Windows-Umsetzung für Fotos (M9.5): Bilddecoder und Texterkennung über die winrt-Pakete.
Läuft nur auf Windows und nur mit Bildern, die `bild.inspect` schon geprüft hat."""

from mcp_servers.akademie.bild import ImageError

OCR_LANGUAGES = ("de-DE", "de", "en-US")


class WindowsReader:
    """Nur am PC prüfbar (T17)."""

    async def read(self, data: bytes) -> str:
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.graphics.imaging import BitmapDecoder
            from winrt.windows.media.ocr import OcrEngine
            from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream
        except ImportError:
            raise ImageError(
                "Für das Lesen von Bildern fehlen die winrt-Pakete: im Ordner core `uv sync`."
            ) from None
        engine = None
        for tag in OCR_LANGUAGES:
            language = Language(tag)
            if OcrEngine.is_language_supported(language):
                engine = OcrEngine.try_create_from_language(language)
                if engine is not None:
                    break
        if engine is None:
            raise ImageError(
                "Windows hat keine Texterkennung für Deutsch oder Englisch (Einstellungen > Zeit "
                "und Sprache > Sprache > Optische Zeichenerkennung)."
            )
        try:
            stream = InMemoryRandomAccessStream()
            writer = DataWriter(stream)
            writer.write_bytes(data)
            await writer.store_async()
            await writer.flush_async()
            writer.detach_stream()
            stream.seek(0)
            decoder = await BitmapDecoder.create_async(stream)
            bitmap = await decoder.get_software_bitmap_async()
            result = await engine.recognize_async(bitmap)
        except OSError:
            raise ImageError("Das Bild ließ sich nicht lesen.") from None
        return "\n".join(line.text for line in result.lines)
