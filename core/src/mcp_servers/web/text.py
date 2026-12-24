"""Text aus Webseiten, PDFs und Word-Dateien (M5.2, M5.4), nur mit der Standardbibliothek und
`pypdf`. Menüs, Skripte, Formulare und Ähnliches fallen weg; übrig bleibt lesbarer Fließtext.
"""

import io
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "iframe",
     "template", "button", "select", "canvas"}
)  # fmt: skip
BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article",
     "blockquote", "pre", "table", "ul", "ol", "dd", "dt", "figcaption", "main"}
)  # fmt: skip
VOID_TAGS = frozenset({"br", "img", "hr", "meta", "link", "input", "source", "wbr", "area"})
MAX_PDF_PAGES = 200
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_META_CHARSET = re.compile(rb"""<meta[^>]+charset=["']?([A-Za-z0-9_-]+)""", re.IGNORECASE)


class TextError(Exception):
    """Datei lässt sich nicht als Text lesen (deutsche Meldung)."""


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.parts: list[str] = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in SKIP_TAGS and tag not in VOID_TAGS:
            self._skip += 1
        elif tag == "title" and not self._skip:  # nicht der Titel eines Symbols (svg)
            self._in_title = True
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title.append(data)
        elif not self._skip:
            self.parts.append(data)


def tidy(text: str) -> str:
    """Leerraum zusammenfassen, Absätze erhalten, sehr kurze Menüzeilen-Reste behalten."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def decode(body: bytes, charset: str | None) -> str:
    name = charset or ""
    if not name:
        found = _META_CHARSET.search(body[:4096])
        name = bytes(found.group(1) if found else b"utf-8").decode("ascii").lower()
    try:
        return body.decode(name, "replace")
    except (LookupError, ValueError):  # unbekannter oder unbrauchbarer Zeichensatz
        return body.decode("utf-8", "replace")


def html_text(body: bytes, charset: str | None = None) -> tuple[str, str]:
    """(Titel, Text) einer HTML-Seite."""
    parser = _Extractor()
    parser.feed(decode(body, charset))
    parser.close()
    return " ".join("".join(parser.title).split()), tidy("".join(parser.parts))


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise TextError("Das PDF ist verschlüsselt (Passwort). Das lese ich nicht.")
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_PDF_PAGES]]
    except TextError:
        raise
    except Exception:  # pypdf wirft bei kaputten Dateien alles Mögliche
        raise TextError("Das PDF ist beschädigt oder kein PDF.") from None
    text = tidy("\n\n".join(pages))
    if not text:
        raise TextError("Das PDF enthält keinen Text (vermutlich eingescannt). Das lese ich nicht.")
    return text


def docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 20_000_000:
                raise TextError("Das Word-Dokument ist zu groß.")
            xml = archive.read(info)
    except (zipfile.BadZipFile, KeyError, OSError):
        raise TextError("Das ist kein lesbares Word-Dokument (.docx).") from None
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise TextError("Das Word-Dokument enthält unerlaubte Bausteine.")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise TextError("Das Word-Dokument ist beschädigt.") from None
    paragraphs = [
        "".join(node.text or "" for node in para.iter(f"{WORD_NS}t"))
        for para in root.iter(f"{WORD_NS}p")
    ]
    return tidy("\n".join(paragraphs))


def best_passages(text: str, question: str, limit: int) -> str:
    """Die Absätze, die am meisten Wörter der Frage enthalten, in ursprünglicher Reihenfolge."""
    words = {w for w in re.findall(r"\w{3,}", question.casefold())}
    paragraphs = [p for p in text.split("\n") if len(p) > 40]
    if not paragraphs:
        return text[:limit]
    scored = sorted(
        range(len(paragraphs)),
        key=lambda i: -len(words & set(re.findall(r"\w{3,}", paragraphs[i].casefold()))),
    )
    chosen: list[int] = []
    size = 0
    for index in scored:
        if size + len(paragraphs[index]) > limit and chosen:
            break
        chosen.append(index)
        size += len(paragraphs[index]) + 1
    return "\n".join(paragraphs[i] for i in sorted(chosen))[:limit]
