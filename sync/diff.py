"""Differenze tra due versioni dello stesso L5X, per evidenziare le modifiche dopo un refresh.

Lo stato di ogni rung/riga è uno di: same, added, modified, deleted. Gli elementi
eliminati restano nella lista (con il contenuto vecchio) nella posizione in cui
si trovavano, così la vista può mostrarli barrati fino al refresh successivo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from l5x.document import Document, Routine, RoutineKey
from l5x.edit import RungData, align_block, current_rungs, diff_opcodes

SAME, ADDED, MODIFIED, DELETED = "same", "added", "modified", "deleted"


@dataclass
class Entry:
    status: str
    new_index: int | None  # indice nella versione nuova (None se eliminato)
    old_index: int | None  # indice nella versione vecchia (None se aggiunto)


@dataclass
class RoutineDiff:
    key: RoutineKey
    status: str  # added | deleted | modified
    entries: list[Entry] = field(default_factory=list)
    old_rungs: list[RungData] = field(default_factory=list)
    old_lines: list[str] = field(default_factory=list)

    @property
    def changed_count(self) -> int:
        return sum(e.status != SAME for e in self.entries)


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def diff_sequence(old_keys: list, new_keys: list, old_text: list[str], new_text: list[str]) -> list[Entry]:
    """Allinea due sequenze e restituisce le voci nell'ordine di visualizzazione."""
    out: list[Entry] = []
    for tag, i1, i2, j1, j2 in diff_opcodes(old_keys, new_keys):
        if tag == "equal":
            out += [Entry(SAME, j1 + k, i1 + k) for k in range(i2 - i1)]
        elif tag == "delete":
            out += [Entry(DELETED, None, i) for i in range(i1, i2)]
        elif tag == "insert":
            out += [Entry(ADDED, j, None) for j in range(j1, j2)]
        else:
            pairs = align_block(i1, i2, j1, j2, lambda i, j: _ratio(old_text[i], new_text[j]))
            i, j = i1, j1
            for pi, pj in pairs:
                out += [Entry(DELETED, None, x) for x in range(i, pi)]
                out += [Entry(ADDED, y, None) for y in range(j, pj)]
                out.append(Entry(MODIFIED, pj, pi))
                i, j = pi + 1, pj + 1
            out += [Entry(DELETED, None, x) for x in range(i, i2)]
            out += [Entry(ADDED, y, None) for y in range(j, j2)]
    return out


def same_entries(n: int) -> list[Entry]:
    return [Entry(SAME, k, k) for k in range(n)]


def diff_routine(old: Routine | None, new: Routine | None, key: RoutineKey) -> RoutineDiff | None:
    if old is not None and new is not None and old.sha256 == new.sha256:
        return None
    if new is None:
        return RoutineDiff(key, DELETED)
    old_rungs = current_rungs(old) if old is not None and old.rungs is not None else []
    old_lines = list(old.lines or []) if old is not None and old.lines is not None else []
    status = ADDED if old is None else MODIFIED
    d = RoutineDiff(key, status, old_rungs=old_rungs, old_lines=old_lines)
    if new.rungs is not None:
        new_rungs = current_rungs(new)
        d.entries = diff_sequence([r.key for r in old_rungs], [r.key for r in new_rungs],
                                  [r.text for r in old_rungs], [r.text for r in new_rungs])
    elif new.lines is not None:
        d.entries = diff_sequence(old_lines, list(new.lines), old_lines, list(new.lines))
    # Se cambiano solo attributi o numerazione la routine resta segnalata, senza righe evidenziate.
    return d


def diff_documents(old: Document, new: Document) -> dict[RoutineKey, RoutineDiff]:
    """Routine aggiunte, eliminate o modificate tra due versioni del documento."""
    out: dict[RoutineKey, RoutineDiff] = {}
    keys = list(dict.fromkeys([r.key for r in new.routines] + [r.key for r in old.routines]))
    for k in keys:
        d = diff_routine(old.routine(k), new.routine(k), k)
        if d is not None:
            out[k] = d
    return out
