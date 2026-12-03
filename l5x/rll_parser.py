"""Lexer, parser e serializzatore del testo neutro dei rung ladder (RLL).

Grammatica (gli spazi sono ammessi tra tutti gli elementi e vengono conservati):

    rung        := series ';'
    series      := element*
    element     := instruction | branch
    branch      := '[' series (',' series)* ']'
    instruction := MNEMONICO ( '(' operandi ')' )?

Le ambiguità di '[' e ',' si risolvono con il contesto: a livello di rung '[' apre
un ramo e ',' separa i livelli del ramo; dentro le parentesi di un'istruzione
il lexer passa in "modalità operando", conta la profondità di () e [] e salta le
stringhe, quindi `Tag[i,j]` e `CPT(Out,ABS(A-B)*2)` restano un operando unico.

Ogni nodo conserva gli spazi che lo precedono: serialize(parse(t)) == t sempre.
Gli operandi sono conservati come testo grezzo e non vengono mai riscritti.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterator, Union

from i18n import tr

from .instructions import Dialect, InstrDef, lookup

_WS = " \t\r\n"


class RLLParseError(Exception):
    def __init__(self, message: str, pos: int):
        super().__init__(tr("{message} (carattere {pos})", message=message, pos=pos + 1))
        self.message = message
        self.pos = pos


@dataclass
class Instruction:
    mnemonic: str
    operands: list[str] | None  # None = istruzione senza parentesi
    start: int = 0
    end: int = 0
    ws_before: str = ""
    ws_after_name: str = ""

    @property
    def args(self) -> list[str]:
        return [o.strip() for o in (self.operands or [])]


@dataclass
class Series:
    elements: list["Element"] = field(default_factory=list)
    ws_tail: str = ""  # spazi prima di ',' ']' o ';'


@dataclass
class Branch:
    levels: list[Series]
    start: int = 0
    end: int = 0
    ws_before: str = ""


Element = Union[Instruction, Branch]


@dataclass
class RungAST:
    series: Series
    trailing: str = ""  # testo dopo ';' (solo spazi)

    def serialize(self) -> str:
        return serialize(self)

    def instructions(self) -> Iterator[Instruction]:
        return iter_instructions(self.series)


def iter_instructions(node: Series | Branch | RungAST) -> Iterator[Instruction]:
    if isinstance(node, RungAST):
        node = node.series
    if isinstance(node, Branch):
        for lvl in node.levels:
            yield from iter_instructions(lvl)
        return
    for el in node.elements:
        if isinstance(el, Instruction):
            yield el
        else:
            yield from iter_instructions(el)


def serialize(node) -> str:
    if isinstance(node, RungAST):
        return serialize(node.series) + ";" + node.trailing
    if isinstance(node, Series):
        return "".join(serialize(e) for e in node.elements) + node.ws_tail
    if isinstance(node, Branch):
        return node.ws_before + "[" + ",".join(serialize(l) for l in node.levels) + "]"
    if isinstance(node, Instruction):
        s = node.ws_before + node.mnemonic + node.ws_after_name
        if node.operands is not None:
            s += "(" + ",".join(node.operands) + ")"
        return s
    raise TypeError(type(node))


class _Parser:
    def __init__(self, text: str):
        self.t = text
        self.n = len(text)
        self.i = 0

    def peek(self) -> str:
        return self.t[self.i] if self.i < self.n else ""

    def ws(self) -> str:
        s = self.i
        while self.i < self.n and self.t[self.i] in _WS:
            self.i += 1
        return self.t[s:self.i]

    def parse(self) -> RungAST:
        series = self.series()
        c = self.peek()
        if c == ";":
            self.i += 1
            trailing = self.t[self.i:]
            if trailing.strip():
                raise RLLParseError(tr("Testo dopo il ';' di fine rung"), self.i + (len(trailing) - len(trailing.lstrip())))
            return RungAST(series, trailing)
        if c == "":
            raise RLLParseError(tr("Manca il ';' di fine rung"), self.i)
        if c == ",":
            raise RLLParseError(tr("',' fuori da un ramo"), self.i)
        if c == "]":
            raise RLLParseError(tr("']' senza '[' corrispondente"), self.i)
        raise RLLParseError(tr("Carattere inatteso {char}", char=repr(c)), self.i)

    def series(self) -> Series:
        elements: list[Element] = []
        while True:
            ws = self.ws()
            c = self.peek()
            if c == "[":
                elements.append(self.branch(ws))
            elif c.isalpha() or c == "_":
                elements.append(self.instruction(ws))
            elif c in (",", "]", ";", ""):
                return Series(elements, ws)
            else:
                raise RLLParseError(tr("Carattere inatteso {char}", char=repr(c)), self.i)

    def branch(self, ws: str) -> Branch:
        start = self.i
        self.i += 1
        levels = []
        while True:
            levels.append(self.series())
            c = self.peek()
            if c == ",":
                self.i += 1
                continue
            if c == "]":
                self.i += 1
                return Branch(levels, start, self.i, ws)
            raise RLLParseError(tr("Ramo non chiuso: manca ']'"), start)

    def instruction(self, ws: str) -> Instruction:
        start = self.i
        while self.i < self.n and (self.t[self.i].isalnum() or self.t[self.i] == "_"):
            self.i += 1
        name = self.t[start:self.i]
        mark = self.i
        ws2 = self.ws()
        if self.peek() == "(":
            ops = self.operands()
            return Instruction(name, ops, start, self.i, ws, ws2)
        self.i = mark  # gli spazi appartengono all'elemento successivo
        return Instruction(name, None, start, self.i, ws, "")

    def operands(self) -> list[str]:
        open_pos = self.i
        self.i += 1
        ops: list[str] = []
        cur = self.i
        par = 0
        brk = 0
        t = self.t
        while self.i < self.n:
            c = t[self.i]
            if c in "'\"":
                end = t.find(c, self.i + 1)
                if end < 0:
                    raise RLLParseError(tr("Stringa non chiusa"), self.i)
                self.i = end + 1
                continue
            if c == "(":
                par += 1
            elif c == ")":
                if par == 0:
                    if brk:
                        raise RLLParseError(tr("Manca ']' nell'operando"), self.i)
                    ops.append(t[cur:self.i])
                    self.i += 1
                    return [] if ops == [""] else ops
                par -= 1
            elif c == "[":
                brk += 1
            elif c == "]":
                if brk == 0:
                    raise RLLParseError(tr("']' inatteso dentro un operando"), self.i)
                brk -= 1
            elif c == "," and par == 0 and brk == 0:
                ops.append(t[cur:self.i])
                cur = self.i + 1
            elif c == ";" and par == 0 and brk == 0:
                break
            self.i += 1
        raise RLLParseError(tr("Parentesi ')' mancante"), open_pos)


def parse_rung(text: str) -> RungAST:
    """Analizza il testo neutro di un rung. Solleva RLLParseError se non valido."""
    return _Parser(text).parse()


# --------------------------------------------------------------------- validazione

DIALECT_KIND = "dialetto"  # Diagnostic.kind di un nome dell'altra versione di Logix Designer (es. MOV in v38)


@dataclass
class Diagnostic:
    level: str  # "errore" | "avviso"
    message: str
    pos: int = 0
    kind: str = ""  # "" = generico; DIALECT_KIND = nome dell'altro dialetto
    suggestion: str | None = None  # nome giusto da usare (solo per DIALECT_KIND)


def validate_rung(text: str, aoi_params: Callable[[str], list[str] | None] | None = None,
                  dialect: Dialect | None = None) -> list[Diagnostic]:
    """Controlla il testo di un rung. Gli errori bloccano, gli avvisi no.

    aoi_params(nome) restituisce i parametri obbligatori di una AOI presente nel
    file (escluso il tag di istanza) oppure None se la AOI non esiste.
    dialect: se indicato, un nome dell'altro dialetto (es. MOV in un file v38) che non
    sia una AOI del file dà un avviso con kind=DIALECT_KIND e suggestion = nome giusto.
    """
    try:
        ast = parse_rung(text)
    except RLLParseError as e:
        return [Diagnostic("errore", e.message, e.pos)]
    out: list[Diagnostic] = []
    for ins in ast.instructions():
        aoi: list[str] | None = None
        fix = dialect.wrong_spelling(ins.mnemonic) if dialect is not None else None
        if fix is not None:
            aoi = aoi_params(ins.mnemonic) if aoi_params else None
            if aoi is None:
                out.append(Diagnostic("avviso", tr("{mnemonic} non esiste in {product}: usa {fix}",
                                                 mnemonic=ins.mnemonic, product=dialect.product, fix=fix),
                                      ins.start, DIALECT_KIND, fix))
        # una AOI che si chiama come un'istruzione dell'altro dialetto è la AOI, non l'istruzione
        d: InstrDef | None = lookup(ins.mnemonic) if aoi is None else None
        n = len(ins.operands) if ins.operands is not None else None
        if ins.operands is None:
            out.append(Diagnostic("avviso", tr("{mnemonic}: mancano le parentesi degli operandi", mnemonic=ins.mnemonic), ins.start))
            continue
        if d is not None:
            if not d.variadic and n != len(d.params):
                out.append(Diagnostic("avviso", tr("{mnemonic} richiede {expected} operandi, trovati {found}",
                                                 mnemonic=ins.mnemonic, expected=len(d.params), found=n),
                                      ins.start))
            continue
        params = aoi if aoi is not None else (aoi_params(ins.mnemonic) if aoi_params else None)
        if params is not None:
            if n != len(params) + 1:
                out.append(Diagnostic("avviso", tr("AOI {mnemonic} richiede {expected} operandi, trovati {found}",
                                                 mnemonic=ins.mnemonic, expected=len(params) + 1, found=n),
                                      ins.start))
            continue
        out.append(Diagnostic("avviso", tr("Istruzione sconosciuta: {mnemonic}", mnemonic=ins.mnemonic), ins.start))
    return out
