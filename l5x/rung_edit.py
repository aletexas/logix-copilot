"""Modifiche strutturali al testo di un rung, per la modifica grafica (senza Qt).

Gli elementi si indicano con un percorso nell'AST:
    serie       ()                      la serie principale del rung
                (i, j)                  il livello j del ramo che sta all'elemento i della serie ()
                (i, j, k, l)            ... e così via per i rami annidati
    elemento    serie + (indice,)       es. (2,) terzo elemento; (1, 0, 0) primo elemento del primo
                                        livello del ramo in posizione 1
Ogni funzione riceve il testo del rung e restituisce il testo nuovo: le parti non
toccate (spazi compresi) restano identiche, perché si riserializza l'AST originale.
"""

from __future__ import annotations

import copy

from i18n import tr

from .instructions import Dialect, is_renamed_name, lookup
from .rll_parser import Branch, Instruction, RungAST, Series, parse_rung, serialize

Path = tuple[int, ...]


class RungEditError(ValueError):
    pass


def _series(ast: RungAST, spath: Path) -> Series:
    s = ast.series
    if len(spath) % 2:
        raise RungEditError(tr("Percorso di serie non valido: {path}", path=spath))
    for k in range(0, len(spath), 2):
        i, j = spath[k], spath[k + 1]
        el = s.elements[i]
        if not isinstance(el, Branch):
            raise RungEditError(tr("L'elemento {path} non è un ramo", path=spath[:k + 1]))
        s = el.levels[j]
    return s


def get_element(text: str, epath: Path):
    ast = parse_rung(text)
    return _series(ast, epath[:-1]).elements[epath[-1]]


def level_text(text: str, level_path: Path) -> str:
    """Testo neutro degli elementi di un livello di ramo (percorso della serie del livello)."""
    s = _series(parse_rung(text), level_path)
    if not level_path or not s.elements:
        return ""
    els = copy.deepcopy(s.elements)
    els[0].ws_before = ""
    return "".join(serialize(e) for e in els).strip()


def remove_level_at(text: str, level_path: Path) -> str:
    """Elimina il livello indicato dal percorso della sua serie (es. (1, 2): terzo livello del ramo in 1)."""
    if len(level_path) < 2:
        raise RungEditError(tr("Il percorso non indica un livello di ramo"))
    return remove_level(text, tuple(level_path[:-1]), level_path[-1])


def parse_elements(fragment: str) -> list:
    """Elementi da un frammento di testo neutro (es. "XIC(a)" o "[XIC(a),XIC(b)]")."""
    frag = fragment.strip().rstrip(";")
    ast = parse_rung(frag + ";")
    els = ast.series.elements
    if not els:
        raise RungEditError(tr("Frammento vuoto"))
    for e in els:
        e.ws_before = ""
    return els


def template(mnemonic: str, aoi_params: list[str] | None = None, dialect: Dialect | None = None) -> str:
    """Testo di una nuova istruzione con gli operandi da compilare ("?").

    dialect: se indicato, un nome dell'altro dialetto diventa quello giusto (MOV -> MOVE in v38),
    tranne quando è una AOI del file (aoi_params non None).
    """
    mn = mnemonic.strip()
    if mn.upper() in ("RAMO", "BRANCH"):
        return "[,]"
    fix = dialect.wrong_spelling(mn) if dialect is not None else None
    if aoi_params is not None and (fix is not None or is_renamed_name(mn)):  # una AOI con quel nome e' la AOI
        return f"{mn}({','.join(['?'] * (len(aoi_params) + 1))})"
    if fix is not None:
        mn = fix
    d = lookup(mn)
    if d is not None:
        n = len(d.params)
        if mn.upper() == "JSR":
            return "JSR(?,0)"
        if d.variadic and n == 0:
            return f"{mn}(?)"
        return f"{mn}({','.join(['?'] * n)})"
    if aoi_params is not None:
        return f"{mn}({','.join(['?'] * (len(aoi_params) + 1))})"
    return f"{mn}(?)"


def insert(text: str, spath: Path, index: int, fragment: str) -> str:
    ast = parse_rung(text)
    s = _series(ast, spath)
    if not (0 <= index <= len(s.elements)):
        raise RungEditError(tr("Posizione di inserimento non valida"))
    s.elements[index:index] = parse_elements(fragment)
    return serialize(ast)


def remove(text: str, epath: Path) -> str:
    ast = parse_rung(text)
    s = _series(ast, epath[:-1])
    del s.elements[epath[-1]]
    if not s.elements:
        s.ws_tail = ""
    return serialize(ast)


def move(text: str, epath: Path, spath: Path, index: int) -> str:
    """Sposta un elemento nella stessa riga di testo (anche dentro/fuori dai rami)."""
    if spath[:len(epath)] == epath:
        raise RungEditError(tr("Non si può spostare un ramo dentro se stesso"))
    ast = parse_rung(text)
    src = _series(ast, epath[:-1])
    el = src.elements[epath[-1]]
    dst = _series(ast, spath)
    # i percorsi si valutano prima di togliere l'elemento: se la destinazione è nella stessa serie
    # dopo l'elemento, l'indice scala di uno
    del src.elements[epath[-1]]
    if dst is src and index > epath[-1]:
        index -= 1
    el.ws_before = ""
    dst.elements.insert(index, el)
    return serialize(ast)


def take(text: str, epath: Path) -> tuple[str, str]:
    """Toglie un elemento e lo restituisce come frammento: (testo nuovo, frammento)."""
    ast = parse_rung(text)
    s = _series(ast, epath[:-1])
    el = copy.deepcopy(s.elements[epath[-1]])
    el.ws_before = ""
    del s.elements[epath[-1]]
    return serialize(ast), serialize(el)


def wrap_in_branch(text: str, epath: Path) -> str:
    """Mette l'elemento in un ramo con un secondo livello vuoto (per aggiungere un parallelo)."""
    ast = parse_rung(text)
    s = _series(ast, epath[:-1])
    el = s.elements[epath[-1]]
    ws = el.ws_before
    el.ws_before = ""
    s.elements[epath[-1]] = Branch([Series([el]), Series([])], ws_before=ws)
    return serialize(ast)


def add_level(text: str, branch_path: Path) -> str:
    ast = parse_rung(text)
    br = _series(ast, branch_path[:-1]).elements[branch_path[-1]]
    if not isinstance(br, Branch):
        raise RungEditError(tr("L'elemento non è un ramo"))
    br.levels.append(Series([]))
    return serialize(ast)


def remove_level(text: str, branch_path: Path, level: int) -> str:
    """Toglie un livello; se resta un solo livello il ramo si scioglie nella serie che lo contiene."""
    ast = parse_rung(text)
    s = _series(ast, branch_path[:-1])
    br = s.elements[branch_path[-1]]
    if not isinstance(br, Branch):
        raise RungEditError(tr("L'elemento non è un ramo"))
    del br.levels[level]
    if len(br.levels) == 1:
        inner = br.levels[0].elements
        for e in inner[:1]:
            e.ws_before = br.ws_before
        s.elements[branch_path[-1]:branch_path[-1] + 1] = inner
    return serialize(ast)


def move_branch_leg(text: str, branch_path: Path, leg: str, spath: Path, index: int) -> str:
    """Sposta l'inizio ("start") o la fine ("end") di un ramo, come in Studio 5000.

    La destinazione è un punto sul filo della serie che contiene il ramo (allarga il ramo:
    gli elementi scavalcati entrano nel primo livello) oppure un punto dentro il primo
    livello del ramo (lo restringe: gli elementi oltre quel punto escono dal ramo).
    """
    ast = parse_rung(text)
    parent = tuple(branch_path[:-1])
    s = _series(ast, parent)
    b = branch_path[-1]
    br = s.elements[b]
    if not isinstance(br, Branch):
        raise RungEditError(tr("L'elemento non è un ramo"))
    top = br.levels[0]
    spath = tuple(spath)
    inside = tuple(branch_path) + (0,)
    if leg == "end":
        if spath == parent and index > b + 1:
            moved = s.elements[b + 1:index]
            del s.elements[b + 1:index]
            top.elements.extend(moved)
        elif spath == inside and index < len(top.elements):
            moved = top.elements[index:]
            del top.elements[index:]
            s.elements[b + 1:b + 1] = moved
        elif spath in (parent, inside):
            return text  # nessuno spostamento effettivo
        else:
            raise RungEditError(tr("La fine del ramo si sposta solo lungo la linea che contiene il ramo"))
    elif leg == "start":
        if spath == parent and index < b:
            moved = s.elements[index:b]
            del s.elements[index:b]
            top.elements[0:0] = moved
        elif spath == inside and index > 0:
            moved = top.elements[:index]
            del top.elements[:index]
            pos = s.elements.index(br)
            s.elements[pos:pos] = moved
        elif spath in (parent, inside):
            return text
        else:
            raise RungEditError(tr("L'inizio del ramo si sposta solo lungo la linea che contiene il ramo"))
    else:
        raise RungEditError(tr("Estremo del ramo sconosciuto: {leg}", leg=leg))
    if not top.elements:
        top.ws_tail = ""
    return serialize(ast)


def set_operands(text: str, epath: Path, operands: list[str]) -> str:
    ast = parse_rung(text)
    el = _series(ast, epath[:-1]).elements[epath[-1]]
    if not isinstance(el, Instruction):
        raise RungEditError(tr("L'elemento non è un'istruzione"))
    el.operands = [o.strip() for o in operands]
    return serialize(ast)


def operand_labels(mnemonic: str, n: int, aoi_params: list[str] | None = None) -> list[str]:
    """Etichette dei campi dell'editor degli operandi."""
    d = None if (aoi_params is not None and is_renamed_name(mnemonic)) else lookup(mnemonic)
    if d is not None:
        labels = list(d.params)
        if n > len(labels):
            extra = labels[-1] if (labels and d.variadic) else tr("Operando")
            labels += [f"{extra} {k + 1}" for k in range(n - len(labels))]
        return labels[:n] if n else labels
    if aoi_params is not None:
        return ([mnemonic] + list(aoi_params) + [tr("Operando")] * n)[:max(n, len(aoi_params) + 1)]
    return [tr("Operando {n}", n=k + 1) for k in range(n)]
