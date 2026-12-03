"""Ricerca globale nei rung e nelle righe ST, e riferimenti incrociati dei tag (senza Qt).

Due modalità:
* testo: cerca una stringa nel testo neutro dei rung, nei commenti e nelle righe ST;
* tag:   cerca gli usi di un tag come identificatore intero (Tag, Tag.Membro,
         Tag[3]...), senza confonderlo con membri omonimi di altri tag (X.Tag);
         per i rung indica anche le istruzioni che lo usano (XIC, OTE, MOV...).
I nomi dei tag in Logix non distinguono maiuscole e minuscole.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from .document import Document, RoutineKey, primary_text
from .edit import RungData, current_rungs
from .rll_parser import RLLParseError, parse_rung


@dataclass
class Hit:
    key: RoutineKey
    kind: str  # "rung" | "comment" | "line"
    index: int  # indice del rung (nella lista attuale) o della riga ST
    number: str  # numero mostrato (rung) o numero di riga
    text: str
    start: int = 0
    end: int = 0
    instructions: list[str] = field(default_factory=list)


_BASE = re.compile(r"\s*((?:Program:[A-Za-z_]\w*\.)?[A-Za-z_]\w*(?::\w+)*)")


def base_tag(operand: str) -> str:
    """Tag di base di un operando: "Timer[0].DN" -> "Timer", "Local:1:I.Data.0" -> "Local:1:I"."""
    m = _BASE.match(operand or "")
    return m.group(1) if m else (operand or "").strip()


def make_pattern(query: str, *, tags: bool = False, case: bool = False, whole: bool = False) -> re.Pattern | None:
    q = query.strip() if tags else query
    if not q:
        return None
    body = re.escape(q)
    if tags:
        return re.compile(r"(?<![\w.:])" + body + r"(?![\w:])", re.I)
    if whole:
        body = r"(?<!\w)" + body + r"(?!\w)"
    return re.compile(body, 0 if case else re.I)


def _instructions_using(text: str, pat: re.Pattern) -> list[str]:
    try:
        ast = parse_rung(text)
    except RLLParseError:
        return []
    out: list[str] = []
    for ins in ast.instructions():
        if ins.operands and any(pat.search(op) for op in ins.operands):
            if ins.mnemonic not in out:
                out.append(ins.mnemonic)
    return out


def search(doc: Document, query: str, *, tags: bool = False, case: bool = False, whole: bool = False,
           comments: bool = True, rungs_of: Callable[[RoutineKey], list[RungData]] | None = None,
           lines_of: Callable[[RoutineKey], list[str]] | None = None, limit: int = 5000) -> list[Hit]:
    """Cerca in tutte le routine RLL e ST del documento.

    rungs_of / lines_of permettono di cercare nel contenuto modificato e non ancora
    salvato (la sessione della GUI); se assenti si usa il contenuto del file.
    """
    pat = make_pattern(query, tags=tags, case=case, whole=whole)
    if pat is None:
        return []
    hits: list[Hit] = []
    lang = doc.language
    for r in doc.routines:
        if r.protected:
            continue
        if r.rungs is not None:
            rungs = rungs_of(r.key) if rungs_of else current_rungs(r)
            base = int(r.rungs[0].number) if r.rungs and r.rungs[0].number.isdigit() else 0
            for i, rd in enumerate(rungs):
                m = pat.search(rd.text)
                if m:
                    hits.append(Hit(r.key, "rung", i, str(base + i), rd.text, m.start(), m.end(),
                                    _instructions_using(rd.text, pat) if tags else []))
                elif comments and not tags:
                    c = primary_text(rd.comment, lang)
                    mc = pat.search(c) if c else None
                    if mc:
                        hits.append(Hit(r.key, "comment", i, str(base + i), c, mc.start(), mc.end()))
                if len(hits) >= limit:
                    return hits
        elif r.lines is not None:
            lines = lines_of(r.key) if lines_of else list(r.lines)
            for i, line in enumerate(lines):
                m = pat.search(line)
                if m:
                    hits.append(Hit(r.key, "line", i, str(i), line, m.start(), m.end(), ["ST"] if tags else []))
                    if len(hits) >= limit:
                        return hits
    return hits
