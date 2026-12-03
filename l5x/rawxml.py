"""Indice a livello di byte di un documento XML e applicazione di patch chirurgiche.

lxml serve per validare e leggere il documento, ma la sua serializzazione non è
byte-per-byte fedele. Per questo il salvataggio non riserializza mai l'albero: si
individuano gli intervalli di byte degli elementi nel file originale e si
sostituiscono solo quelli. Tutto il resto del file resta identico per costruzione.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import XmlIndexError

WS = b" \t\r\n"

# Un solo regex per tutti i costrutti che iniziano con '<'. Il testo tra un token e
# l'altro non contiene mai '<' in un XML ben formato (lxml lo ha già validato).
_TOKEN = re.compile(
    rb"<(?:"
    rb"!\[CDATA\[(?P<cdata>.*?)\]\]>"
    rb"|!--.*?-->"
    rb"|\?.*?\?>"
    rb"|![^>]*>"
    rb"|/(?P<end>[^\s>]+)\s*>"
    rb"|(?P<start>[^\s/>!?]+)(?:\s+[^\s=/>]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*(?P<empty>/)?>"
    rb")",
    re.S,
)

_ATTR = re.compile(rb"""\s([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


class Node:
    """Elemento XML con le sue posizioni (offset in byte) nel file.

    start        offset del '<' del tag di apertura
    open_end     offset subito dopo il '>' del tag di apertura
    close_start  offset del '</' del tag di chiusura (== open_end se auto-chiuso)
    end          offset subito dopo il '>' del tag di chiusura
    cdata        sezioni CDATA figlie dirette: (inizio_token, inizio_corpo, fine_corpo)
    """

    __slots__ = ("tag", "start", "open_end", "close_start", "end", "children", "cdata")

    def __init__(self, tag: str, start: int, open_end: int):
        self.tag = tag
        self.start = start
        self.open_end = open_end
        self.close_start = open_end
        self.end = open_end
        self.children: list[Node] = []
        self.cdata: list[tuple[int, int, int]] = []

    @property
    def self_closing(self) -> bool:
        return self.end == self.open_end

    def __repr__(self) -> str:  # pragma: no cover - debug
        return f"<Node {self.tag} {self.start}:{self.end}>"


def build_index(data: bytes) -> Node:
    """Costruisce l'albero dei Node a partire dai byte del documento."""
    stack: list[Node] = []
    root: Node | None = None
    for m in _TOKEN.finditer(data):
        if m.start("cdata") >= 0:
            if stack:
                stack[-1].cdata.append((m.start(), m.start("cdata"), m.end("cdata")))
            continue
        if m.start("start") >= 0:
            node = Node(m.group("start").decode("utf-8"), m.start(), m.end())
            if stack:
                stack[-1].children.append(node)
            elif root is None:
                root = node
            else:
                raise XmlIndexError("Il documento contiene più di un elemento radice")
            if m.start("empty") < 0:
                stack.append(node)
            continue
        if m.start("end") >= 0:
            name = m.group("end").decode("utf-8")
            if not stack or stack[-1].tag != name:
                raise XmlIndexError(f"Tag di chiusura inatteso </{name}> all'offset {m.start()}")
            node = stack.pop()
            node.close_start = m.start()
            node.end = m.end()
    if root is None or stack:
        raise XmlIndexError("Documento incompleto")
    return root


def ws_start(data: bytes, pos: int) -> int:
    """Offset del primo carattere di spaziatura che precede immediatamente `pos`."""
    i = pos
    while i > 0 and data[i - 1] in WS:
        i -= 1
    return i


def ws_before(data: bytes, pos: int) -> bytes:
    return data[ws_start(data, pos):pos]


def line_indent(data: bytes, pos: int) -> bytes | None:
    """Indentazione della riga che contiene `pos`, se prima di `pos` ci sono solo spazi."""
    ls = data.rfind(b"\n", 0, pos) + 1
    seg = data[ls:pos]
    return seg if not seg.strip() else None


def attr_items(data: bytes, node: Node) -> list[tuple[str, tuple[int, int]]]:
    """Attributi del tag di apertura, in ordine, con l'intervallo del valore."""
    out = []
    for m in _ATTR.finditer(data, node.start, node.open_end):
        g = 2 if m.start(2) >= 0 else 3
        out.append((m.group(1).decode("utf-8"), (m.start(g), m.end(g))))
    return out


def attr_value_span(data: bytes, node: Node, name: str) -> tuple[int, int] | None:
    for key, span in attr_items(data, node):
        if key == name:
            return span
    return None


@dataclass(frozen=True)
class Patch:
    """Sostituisce data[start:end] con `data` (start == end: inserimento)."""

    start: int
    end: int
    data: bytes


def apply_patches(data: bytes, patches: list[Patch]) -> bytes:
    """Applica patch non sovrapposte. Gli inserimenti nello stesso punto mantengono l'ordine."""
    if not patches:
        return data
    ordered = sorted(enumerate(patches), key=lambda ip: (ip[1].start, ip[1].end, ip[0]))
    out: list[bytes] = []
    cur = 0
    for _, p in ordered:
        if p.start < cur or p.end < p.start:
            raise ValueError(f"Patch sovrapposte all'offset {p.start}")
        out.append(data[cur:p.start])
        out.append(p.data)
        cur = p.end
    out.append(data[cur:])
    return b"".join(out)
