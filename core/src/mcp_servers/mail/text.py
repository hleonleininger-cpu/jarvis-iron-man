"""Mailtext lesbar machen: nur Text, nie Bilder, Links oder Skripte (M6.4).

Alles, was aus einer Mail kommt, ist Fremdinhalt. HTML wird zu reinem Text; Bilder und
Anhänge werden nicht geladen oder geöffnet, Links nur als Linktext gezeigt (nie die Adresse).
"""

import re
from html.parser import HTMLParser

_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "tr", "li", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
     "blockquote", "pre", "section", "article", "header", "footer"}
)  # fmt: skip
# Ohne "head": `</head>` darf fehlen, und sein sichtbarer Text steht nur in <title>.
_SKIPPED = frozenset({"script", "style", "title", "noscript", "template"})
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f‪-‮⁦-⁩]")
_SPACES = re.compile(r"[ \t\xa0]+")
_BLANK_LINES = re.compile(r"\n{3,}")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs  # Adressen (href, src) werden nie übernommen
        if tag in _SKIPPED:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED:
            self._skip = max(self._skip - 1, 0)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def clean(text: str) -> str:
    """Steuer- und Richtungszeichen entfernen, Leerraum glätten."""
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return clean("".join(parser.parts))


def one_line(value: str, limit: int) -> str:
    """Kopfzeilen (Absender, Betreff) als eine kurze Zeile ohne Steuerzeichen."""
    return clean(" ".join(value.split()))[:limit]
