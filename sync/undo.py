"""Pila annulla/ripeti a istantanee (senza Qt).

Ogni operazione salva lo stato prima e dopo: per le routine ladder lo stato è la
lista dei rung desiderati, abbastanza piccola da copiare per intero.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class _Step:
    label: str
    before: Any
    after: Any


class UndoStack:
    def __init__(self, limit: int = 300):
        self.limit = limit
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []

    def push(self, label: str, before, after) -> None:
        self._undo.append(_Step(label, before, after))
        if len(self._undo) > self.limit:
            del self._undo[0]
        self._redo.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_label(self) -> str:
        return self._undo[-1].label if self._undo else ""

    @property
    def redo_label(self) -> str:
        return self._redo[-1].label if self._redo else ""

    def undo(self):
        """Restituisce lo stato da ripristinare, oppure None."""
        if not self._undo:
            return None
        s = self._undo.pop()
        self._redo.append(s)
        return s.before

    def redo(self):
        if not self._redo:
            return None
        s = self._redo.pop()
        self._undo.append(s)
        return s.after

    def map(self, fn) -> None:
        """Trasforma tutti gli stati salvati (es. dopo la rinomina di un tag usato nella routine)."""
        for st in self._undo + self._redo:
            st.before = fn(st.before)
            st.after = fn(st.after)

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
