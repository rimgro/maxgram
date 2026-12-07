from __future__ import annotations

import html
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .enums import ElementType
from .types.message import Element

_TAG_TYPES: Dict[str, ElementType] = {
    "b": ElementType.STRONG,
    "strong": ElementType.STRONG,
    "i": ElementType.EMPHASIZED,
    "em": ElementType.EMPHASIZED,
    "u": ElementType.UNDERLINE,
    "ins": ElementType.UNDERLINE,
    "s": ElementType.STRIKETHROUGH,
    "strike": ElementType.STRIKETHROUGH,
    "del": ElementType.STRIKETHROUGH,
    "code": ElementType.MONOSPACED,
    "pre": ElementType.MONOSPACED,
    "blockquote": ElementType.QUOTE,
    "a": ElementType.LINK,
}

_ELEMENT_TAGS: Dict[ElementType, Tuple[str, str]] = {
    ElementType.STRONG: ("<b>", "</b>"),
    ElementType.EMPHASIZED: ("<i>", "</i>"),
    ElementType.UNDERLINE: ("<u>", "</u>"),
    ElementType.STRIKETHROUGH: ("<s>", "</s>"),
    ElementType.MONOSPACED: ("<code>", "</code>"),
    ElementType.CODE: ("<pre>", "</pre>"),
    ElementType.QUOTE: ("<blockquote>", "</blockquote>"),
    ElementType.HEADING: ("<b>", "</b>"),
}


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.length = 0
        self.elements: List[Element] = []
        self.stack: List[Tuple[str, int, Optional[str]]] = []

    def _append(self, text: str) -> None:
        self.parts.append(text)
        self.length += utf16_length(text)

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag == "br":
            self._append("\n")
        elif tag in _TAG_TYPES:
            self.stack.append((tag, self.length, dict(attrs).get("href")))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            name, start, url = self.stack[index]
            if name != tag:
                continue
            del self.stack[index]
            if self.length > start:
                self.elements.append(Element(type=_TAG_TYPES[tag], start=start, length=self.length - start, url=url))
            return

    def handle_data(self, data: str) -> None:
        self._append(data)


def parse_html(text: str) -> Tuple[str, List[Element]]:
    parser = _Parser()
    parser.feed(text)
    parser.close()
    return "".join(parser.parts), sorted(parser.elements, key=lambda element: (element.start, -element.length))


def to_html(text: str, elements: Iterable[Element]) -> str:
    data = text.encode("utf-16-le")
    events: List[Tuple[int, int, int, str]] = []
    for element in elements:
        if element.length <= 0:
            continue
        if element.type == ElementType.LINK and element.url:
            opening, closing = f'<a href="{html.escape(element.url, quote=True)}">', "</a>"
        elif element.type in _ELEMENT_TAGS:
            opening, closing = _ELEMENT_TAGS[element.type]
        else:
            continue
        events.append((element.start, 1, -element.end, opening))
        events.append((element.end, 0, -element.start, closing))

    events.sort()
    result: List[str] = []
    position = 0
    for offset, _, _, tag in events:
        offset = min(offset, len(data) // 2)
        if offset > position:
            result.append(html.escape(data[position * 2:offset * 2].decode("utf-16-le"), quote=False))
            position = offset
        result.append(tag)
    result.append(html.escape(data[position * 2:].decode("utf-16-le"), quote=False))
    return "".join(result)


def prepare_text(
    text: str,
    parse_mode: Optional[str],
    elements: Optional[Sequence[Element]],
) -> Tuple[str, List[Element]]:
    if elements is not None:
        return text, list(elements)
    if parse_mode is None:
        return text, []
    if parse_mode.lower() == "html":
        return parse_html(text)
    raise ValueError(f"unknown parse mode {parse_mode!r}, only 'html' is supported")
