"""Lettura e scrittura di STContent (Structured Text).

Il contenuto di una routine ST è una lista di righe: una <Line Number="n"> per
riga, Number progressivo da 0, testo in CDATA, righe vuote incluse.
"""

from __future__ import annotations

from .document import Document, Routine, norm_nl
from .edit import st_patches
from .rawxml import Patch


def text_to_lines(text: str) -> list[str]:
    """Testo dell'editor -> righe (ogni "\\n" separa una Line; una riga finale vuota è una Line)."""
    return norm_nl(text).split("\n")


def lines_to_text(lines: list[str]) -> str:
    return "\n".join(lines)


def st_text(routine: Routine) -> str:
    return lines_to_text(routine.lines or [])


def st_text_patches(doc: Document, routine: Routine, text: str) -> list[Patch]:
    return st_patches(doc, routine, text_to_lines(text))
