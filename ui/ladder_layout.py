"""Impaginazione grafica di un rung ladder (senza Qt, testabile).

Dall'AST del rung si ottiene una lista piatta di primitive di disegno (Op) in
coordinate locali del rung. La misura dei testi è delegata a un oggetto Metrics
(in Qt: QFontMetricsF), così il layout si può verificare nei test con metriche finte.

Convenzioni (stile Studio 5000):
* serie: elementi da sinistra a destra collegati dal filo;
* ramo: livelli impilati, uniti da due linee verticali;
* contatti/bobine: simbolo sul filo, tag sopra, descrizione sopra il tag;
* istruzioni a blocco: riquadro con nome, titolo e righe "Parametro  valore";
* l'ultima istruzione di uscita del rung viene allineata alla barra destra
  (le sue primitive hanno group=1 e vengono traslate al momento del disegno).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Protocol

from i18n import tr
from l5x.instructions import InstrDef, lookup_unless_aoi
from l5x.rll_parser import Branch, Instruction, RLLParseError, RungAST, Series, parse_rung
from l5x.values import as_bool

GAP = 10  # filo tra elementi in serie
SYM_W = 24
SYM_H = 18
EL_PAD = 6
DESC_W = 130
DESC_LINES = 3
OP_MAX_W = 180
ALIAS_MAX_W = 220
BR_PAD = 10
LV_GAP = 6
EMPTY_W = 26
BOX_PAD = 6
BOX_LEAD = 8
ERR_W = 900

COMPARE = {"EQU", "EQ", "NEQ", "NE", "GRT", "GT", "GEQ", "GE", "LES", "LT", "LEQ", "LE", "LIM", "LIMIT",
           "MEQ", "CMP"}
COIL_LETTER = {"OTE": "", "OTL": "L", "OTU": "U"}

_TAGLIKE = re.compile(r"^\s*[A-Za-z_]")


class Metrics(Protocol):
    def width(self, text: str, role: str) -> float: ...

    def line_height(self, role: str) -> float: ...

    def elide(self, text: str, role: str, max_w: float) -> str: ...


class Op:
    """Primitiva di disegno. kind: line, contact, coil, tagbox, box, text."""

    __slots__ = ("kind", "x", "y", "w", "h", "text", "role", "flag", "group")

    def __init__(self, kind, x, y, w, h, text=None, role=None, flag=None, group=0):
        self.kind, self.x, self.y, self.w, self.h = kind, x, y, w, h
        self.text, self.role, self.flag, self.group = text, role, flag, group

    def moved(self, dx: float, dy: float, group: int | None = None) -> "Op":
        return Op(self.kind, self.x + dx, self.y + dy, self.w, self.h, self.text, self.role, self.flag,
                  self.group if group is None else group)

    def __repr__(self):  # pragma: no cover - debug
        return f"Op({self.kind},{self.x:.0f},{self.y:.0f},{self.w:.0f},{self.h:.0f},{self.text!r})"


@dataclass
class LNode:
    ops: list[Op]
    w: float
    h: float
    wire_y: float
    # per la modifica grafica:
    #   hits  (x, y, w, h, percorso_elemento, "ins"|"branch", gruppo)   zone cliccabili
    #   slots (x, y, percorso_serie, indice, gruppo)                    punti di inserimento sul filo
    hits: list = field(default_factory=list)
    slots: list = field(default_factory=list)


def _sh(hits, dx, dy, group=None):
    return [(x + dx, y + dy, w, h, p, k, g if group is None else group) for x, y, w, h, p, k, g in hits]


def _ss(slots, dx, dy, group=None):
    return [(x + dx, y + dy, sp, i, g if group is None else group) for x, y, sp, i, g in slots]


@dataclass
class LadderContext:
    describe: Callable[[str], str | None] = lambda op: None
    aoi_params: Callable[[str], list[str] | None] = lambda name: None
    show_desc: bool = True
    value: Callable[[str], str | None] = lambda op: None  # valore salvato nel file per un operando
    alias: Callable[[str], str | None] = lambda op: None  # indirizzo reale se l'operando è un alias


TIMER_LIKE = {"TON", "TOF", "RTO", "CTU", "CTD"}
_QMARK_MEMBER = {"Preset": "PRE", "Accum": "ACC"}


@dataclass
class RungLayout:
    ops: list[Op] = field(default_factory=list)
    w: float = 0.0
    h: float = 0.0
    wire_y: float = 0.0
    tail_x: float | None = None  # inizio della parte allineata a destra (nell'ultima riga)
    error: str | None = None
    rows: list = field(default_factory=list)  # list[Row]; vuota per i rung con errore
    hits: list = field(default_factory=list)
    slots: list = field(default_factory=list)


def wrap(text: str, role: str, max_w: float, m: Metrics) -> list[str]:
    """A capo per parole (rispetta gli a capo espliciti)."""
    out: list[str] = []
    for para in text.split("\n"):
        words = para.split(" ")
        cur = ""
        for w in words:
            cand = w if not cur else cur + " " + w
            if m.width(cand, role) <= max_w or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = w
        out.append(cur)
    # parole più lunghe della riga: si tagliano
    return [m.elide(l, role, max_w) if m.width(l, role) > max_w else l for l in out]


def _line(x, y, w, h=0.0) -> Op:
    return Op("line", x, y, w, h)


def _text(x, y, w, h, text, role, align="c") -> Op:
    return Op("text", x, y, w, h, text, role, align)


class _Layouter:
    def __init__(self, ctx: LadderContext, m: Metrics):
        self.ctx, self.m = ctx, m

    # ------------------------------------------------------------ descrizioni
    def value(self, operand: str) -> str | None:
        if not operand or not _TAGLIKE.match(operand):
            return None
        try:
            return self.ctx.value(operand.strip())
        except Exception:  # noqa: BLE001 - un valore illeggibile non deve rompere il disegno
            return None

    def alias_text(self, operand: str) -> str:
        """'<indirizzo>' per gli operandi alias (come in Studio 5000), altrimenti stringa vuota."""
        if not operand or not _TAGLIKE.match(operand):
            return ""
        try:
            a = self.ctx.alias(operand.strip())
        except Exception:  # noqa: BLE001
            a = None
        return self.m.elide(f"<{a}>", "alias", ALIAS_MAX_W) if a else ""

    def desc_lines(self, operand: str, max_lines: int = DESC_LINES) -> list[str]:
        if not self.ctx.show_desc or not operand or not _TAGLIKE.match(operand):
            return []
        d = self.ctx.describe(operand.strip())
        if not d:
            return []
        lines = wrap(d.strip(), "desc", DESC_W, self.m)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = self.m.elide(lines[-1] + " …", "desc", DESC_W)
        return lines

    # ------------------------------------------------------------ elementi
    def element(self, el, path: tuple = ()) -> LNode:
        if isinstance(el, Branch):
            return self.branch(el, path)
        d = lookup_unless_aoi(el.mnemonic, self.ctx.aoi_params)
        node = self.bit(el, d) if d is not None and d.kind in ("contact", "coil") else self.box(el, d)
        node.hits.append((0.0, 0.0, node.w, node.h, path, "ins", 0))
        return node

    def bit(self, ins: Instruction, d: InstrDef) -> LNode:
        m = self.m
        mn = ins.mnemonic.upper()
        args = ins.args
        operand = args[0] if args else ""
        if d.kind == "contact" and mn in ("XIC", "XIO"):
            kind, label, sym_w = "contact", "", SYM_W
        elif d.kind == "coil":
            label = COIL_LETTER.get(mn, mn)
            kind, sym_w = "coil", max(SYM_W, m.width(label, "label") + 16)
        else:
            label = mn
            kind, sym_w = "tagbox", max(SYM_W, m.width(label, "label") + 10)
        name = m.elide(operand or ("?" if args else ""), "op", OP_MAX_W)
        dl = self.desc_lines(operand)
        al = self.alias_text(operand)
        lh_d, lh_o, lh_a = m.line_height("desc"), m.line_height("op"), m.line_height("alias")
        tag_hits: list = []
        name_w, al_w = m.width(name, "op"), (m.width(al, "alias") if al else 0.0)
        cw = max([sym_w, name_w, al_w] + [m.width(l, "desc") for l in dl])
        w = cw + 2 * EL_PAD
        y_name = len(dl) * lh_d
        top = y_name + (lh_o if name else 0) + (lh_a if al else 0)
        wire_y = top + SYM_H / 2 + 2
        ops = [_text(EL_PAD, k * lh_d, cw, lh_d, l, "desc") for k, l in enumerate(dl)]
        if name:
            ops.append(_text(EL_PAD, y_name, cw, lh_o, name, "op"))
            if operand and _TAGLIKE.match(operand):
                hw = max(name_w, al_w)
                tag_hits = [(EL_PAD + (cw - hw) / 2, y_name, hw, lh_o + (lh_a if al else 0), operand.strip(), "tag", 0)]
            if al:
                ops.append(_text(EL_PAD, y_name + lh_o, cw, lh_a, al, "alias"))
        sx = (w - sym_w) / 2
        # stato dal file: contatto "vero" (XIC a 1, XIO a 0) o bobina eccitata -> pallino verde
        state = as_bool(self.value(operand)) if operand else None
        if state is None or kind == "tagbox":
            lit = None
        else:
            lit = "on" if (not state if mn == "XIO" else state) else "off"
        ops.append(Op(kind, sx, wire_y - SYM_H / 2, sym_w, SYM_H, label, lit, mn == "XIO"))
        ops.append(_line(0, wire_y, sx))
        ops.append(_line(sx + sym_w, wire_y, w - sx - sym_w))
        return LNode(ops, w, wire_y + SYM_H / 2 + 4, wire_y, tag_hits)

    def box(self, ins: Instruction, d: InstrDef | None) -> LNode:
        m = self.m
        mn = ins.mnemonic
        args = ins.args
        outs: tuple[str, ...] = ()
        aoi = None if d is not None else self.ctx.aoi_params(mn)
        if d is not None:
            labels = list(d.params)
            title, sub, outs = mn.upper(), d.title, d.outputs
            if len(args) > len(labels) and labels and d.variadic:
                labels += [labels[-1]] * (len(args) - len(labels))
        elif aoi is not None:
            labels, title, sub = [mn] + list(aoi), mn, "Add-On Instruction"
        else:
            labels, title, sub = [], mn, ""
        labels = (labels + [""] * len(args))[:len(args)]

        rows = []
        for lab, arg in zip(labels, args):
            val = m.elide(arg, "op", OP_MAX_W)
            dl = self.desc_lines(arg, 1)
            # valore dal file: per i "?" di timer/contatori si legge il membro del tag (PRE/ACC)
            if arg == "?" and mn.upper() in TIMER_LIKE and lab in _QMARK_MEMBER and args:
                v = self.value(f"{args[0]}.{_QMARK_MEMBER[lab]}")
            else:
                v = self.value(arg) if _TAGLIKE.match(arg or "") else None
            rows.append((lab, val, dl[0] if dl else "", m.elide(f"= {v}", "val", OP_MAX_W) if v is not None else "",
                         self.alias_text(arg)))
        lh_o, lh_d, lh_t = m.line_height("op"), m.line_height("desc"), m.line_height("mn")
        lh_v, lh_a = m.line_height("val"), m.line_height("alias")
        # ogni riga è alta quanto il suo contenuto: alias, valore e descrizione occupano spazio solo dove ci sono
        row_hs = [lh_o + (lh_a if r[4] else 0) + (lh_v if r[3] else 0) + (lh_d if r[2] else 0) + 2 for r in rows]
        # bit di uscita in più rispetto alle righe (es. MSG: EN, DN, ER su una sola riga)
        stub_hs = row_hs + [lh_o + 2] * max(0, len(outs) - len(rows))
        lab_w = max([m.width(r[0], "label") for r in rows] + [0])
        val_w = max([max(m.width(r[1], "op"), m.width(r[4], "alias") if r[4] else 0) for r in rows]
                    + [m.width(r[2], "desc") for r in rows]
                    + [m.width(r[3], "val") for r in rows] + [0])
        title_w = m.width(title, "mn") + (8 + m.width(sub, "title") if sub else 0)
        box_w = max(90.0, 2 * BOX_PAD + lab_w + (14 if lab_w else 0) + val_w, title_w + 2 * BOX_PAD)
        out_w = (max(m.width(f"({o})", "label") for o in outs) + 14) if outs else 0
        title_h = lh_t + 6
        box_h = title_h + sum(stub_hs) + BOX_PAD
        top = 4
        wire_y = top + title_h / 2
        bx = BOX_LEAD
        ops = [_line(0, wire_y, bx), Op("box", bx, top, box_w, box_h)]
        ops.append(_text(bx + BOX_PAD, top + 3, m.width(title, "mn") + 2, lh_t, title, "mn", "l"))
        if sub:
            sx = bx + BOX_PAD + m.width(title, "mn") + 8
            ops.append(_text(sx, top + 3, box_w - (sx - bx) - BOX_PAD, lh_t, m.elide(sub, "title", box_w - (sx - bx)
                                                                                      - BOX_PAD), "title", "l"))
        y = top + title_h
        tag_hits_box: list = []
        box_tag_hits: list = []
        for (lab, val, desc, vtext, al), rh in zip(rows, row_hs):
            if lab:
                ops.append(_text(bx + BOX_PAD, y, lab_w, lh_o, lab, "label", "l"))
            vx = bx + BOX_PAD + lab_w + (14 if lab_w else 0)
            vw = box_w - (vx - bx) - BOX_PAD
            al_w = m.width(al, "alias") if al else 0.0
            ops.append(_text(vx, y, vw, lh_o, val, "op", "r"))
            arg_raw = args[len(tag_hits_box)] if len(tag_hits_box) < len(args) else ""
            tag_hits_box.append(arg_raw)
            if arg_raw and _TAGLIKE.match(arg_raw):
                hw = max(m.width(val, "op"), al_w)
                box_tag_hits.append((vx + vw - hw, y, hw, lh_o + (lh_a if al else 0), arg_raw.strip(), "tag", 0))
            yy = y + lh_o
            if al:
                ops.append(_text(vx, yy, vw, lh_a, al, "alias", "r"))
                yy += lh_a
            if vtext:
                ops.append(_text(vx, yy, vw, lh_v, vtext, "val", "r"))
                yy += lh_v
            if desc:
                ops.append(_text(vx, yy, vw, lh_d, desc, "desc", "r"))
            y += rh
        rx = bx + box_w
        for k, o in enumerate(outs):
            oy = top + title_h + sum(stub_hs[:k]) + lh_o / 2 + 1
            on = as_bool(self.value(f"{args[0]}.{o}")) if args and _TAGLIKE.match(args[0] or "") else None
            ops.append(_line(rx, oy, 6))
            ops.append(_text(rx + 6, oy - lh_o / 2, out_w - 6, lh_o, f"({o})", "out_on" if on else "out", "l"))
        w = rx + max(out_w, BOX_LEAD)
        ops.append(_line(rx, wire_y, w - rx))
        return LNode(ops, w, top + box_h + 4, wire_y, box_tag_hits)

    def branch(self, br: Branch, path: tuple = ()) -> LNode:
        levels = [self.series(l, spath=path + (j,)) for j, l in enumerate(br.levels)]
        inner = max(l.w for l in levels)
        W = inner + 2 * BR_PAD
        ops: list[Op] = []
        hits: list = []
        slots: list = []
        y = 0.0
        wys = []
        for l in levels:
            wy = y + l.wire_y
            wys.append(wy)
            ops += [o.moved(BR_PAD, y) for o in l.ops]
            hits += _sh(l.hits, BR_PAD, y)
            slots += _ss(l.slots, BR_PAD, y)
            ops.append(_line(0, wy, BR_PAD))
            ops.append(_line(BR_PAD + l.w, wy, W - BR_PAD - l.w))
            y += l.h + LV_GAP
        ops.append(_line(0, wys[0], 0, wys[-1] - wys[0]))
        ops.append(_line(W, wys[0], 0, wys[-1] - wys[0]))
        H = y - LV_GAP
        # come in Studio 5000: a sinistra, all'altezza di ogni livello, l'inizio di quel livello
        # (percorso del livello: si seleziona e si elimina la sola riga); a destra la fine del ramo,
        # da cima a fondo (percorso del ramo: si trascina per allargare o restringere il ramo)
        span = wys[-1] - wys[0]
        for j, wy in enumerate(wys):
            hits.append((-5.0, wy - 9, 10.0, 18.0, path + (j,), "bstart", 0))
        hits.append((W - 5.0, wys[0] - 9, 10.0, span + 18, path, "bend", 0))
        # il ramo intero è cliccabile sulle sue linee verticali (le istruzioni dentro hanno la precedenza)
        hits.append((0.0, 0.0, W, H, path, "branch", 0))
        return LNode(ops, W, H, wys[0], hits, slots)

    def series(self, s: Series, top: bool = False, spath: tuple = ()) -> LNode:
        els = [self.element(e, spath + (k,)) for k, e in enumerate(s.elements)]
        if not els:
            return LNode([_line(0, 10, EMPTY_W)], EMPTY_W, 20, 10, [], [(EMPTY_W / 2, 10.0, spath, 0, 0)])
        wire_y = max(e.wire_y for e in els)
        ops: list[Op] = []
        hits: list = []
        slots: list = []
        x = 0.0
        h = 0.0
        last = len(els) - 1
        for k, e in enumerate(els):
            dy = wire_y - e.wire_y
            grp = 1 if (top and k == last) else 0
            slots.append((x - GAP / 2 if k else x + 1, wire_y, spath, k, 0))
            ops += [o.moved(x, dy, grp if top else None) for o in e.ops]
            hits += _sh(e.hits, x, dy)
            slots += _ss(e.slots, x, dy)
            x += e.w
            h = max(h, dy + e.h)
            if k != last:
                ops.append(_line(x, wire_y, GAP))
                x += GAP
        slots.append((x - 1, wire_y, spath, len(els), 0))
        return LNode(ops, x, h, wire_y, hits, slots)


def is_input(el, aoi_params=None) -> bool:
    """Le istruzioni d'ingresso (contatti, confronti) non vengono allineate a destra."""
    if isinstance(el, Branch):
        return any(not lvl.elements or is_input(lvl.elements[-1], aoi_params) for lvl in el.levels)
    d = lookup_unless_aoi(el.mnemonic, aoi_params)
    if d is None:
        return False
    return (d.kind == "contact") or el.mnemonic.upper() in COMPARE


@dataclass
class Row:
    """Una riga di un rung andato a capo. x_off: spazio per la freccia di continuazione in ingresso."""

    y: float
    wire_y: float  # assoluto, nelle coordinate del rung
    x_off: float
    w: float  # fine del contenuto (x_off incluso)
    last: bool


@dataclass
class PreparedRung:
    """Elementi di primo livello già impaginati: andare a capo significa solo raggrupparli."""

    nodes: list[LNode]
    justify: bool
    error: RungLayout | None = None

    @property
    def natural_w(self) -> float:
        return sum(n.w for n in self.nodes) + GAP * max(0, len(self.nodes) - 1)


ARROW_W = 22
ROW_GAP = 12


def prepare_ast(ast: RungAST, ctx: LadderContext, m: Metrics) -> PreparedRung:
    lay = _Layouter(ctx, m)
    els = ast.series.elements
    return PreparedRung([lay.element(e, (k,)) for k, e in enumerate(els)], bool(els) and not is_input(els[-1], ctx.aoi_params))


def prepare_rung(text: str, ctx: LadderContext, m: Metrics) -> PreparedRung:
    try:
        ast = parse_rung(text)
    except RLLParseError as e:
        return PreparedRung([], False, layout_error(text, e.message, m))
    return prepare_ast(ast, ctx, m)


def partition(prep: PreparedRung, max_w: float | None) -> tuple[int, ...]:
    """Quanti elementi di primo livello in ogni riga (a capo greedy; un elemento troppo largo sta da solo)."""
    n = len(prep.nodes)
    if not n or max_w is None or prep.natural_w <= max_w:
        return (n,)
    sizes: list[int] = []
    cur, cur_w = 0, 0.0
    for k, node in enumerate(prep.nodes):
        # tutte le righe tranne la prima hanno la freccia in ingresso, tutte tranne l'ultima quella in uscita
        room = max_w - ARROW_W * (2 if sizes else 1)
        add = node.w + (GAP if cur else 0)
        if cur and cur_w + add > room:
            sizes.append(cur)
            cur, cur_w = 1, node.w
        else:
            cur += 1
            cur_w += add
    sizes.append(cur)
    return tuple(sizes)


def assemble(prep: PreparedRung, max_w: float | None = None) -> RungLayout:
    if prep.error is not None:
        return prep.error
    nodes = prep.nodes
    if not nodes:
        lay = RungLayout([_line(0, 10, EMPTY_W)], EMPTY_W, 20, 10, None)
        lay.rows = [Row(0, 10, 0, EMPTY_W, True)]
        lay.slots = [(EMPTY_W / 2, 10.0, (), 0, 0)]
        return lay
    sizes = partition(prep, max_w)
    ops: list[Op] = []
    hits: list = []
    slots: list = []
    rows: list[Row] = []
    y = 0.0
    start = 0
    total_w = 0.0
    tail_x = None
    for r, size in enumerate(sizes):
        last = r == len(sizes) - 1
        part = nodes[start:start + size]
        start += size
        x_off = ARROW_W if r > 0 else 0.0
        wire_y = max(e.wire_y for e in part)
        x = x_off
        h = 0.0
        for k, e in enumerate(part):
            dy = wire_y - e.wire_y
            tail = last and prep.justify and k == len(part) - 1
            if tail:
                tail_x = x
            g = 1 if tail else 0
            idx = start - size + k  # indice nella serie principale del rung
            slots.append((x - GAP / 2 if k else x + 1, y + wire_y, (), idx, g))
            ops += [o.moved(x, y + dy, g) for o in e.ops]
            hits += _sh(e.hits, x, y + dy, g)
            slots += _ss(e.slots, x, y + dy, g)
            x += e.w
            h = max(h, dy + e.h)
            if k != len(part) - 1:
                ops.append(_line(x, y + wire_y, GAP))
                x += GAP
        slots.append((x - 1, y + wire_y, (), start, 1 if (last and prep.justify) else 0))
        if r > 0:
            ops.append(Op("arrow", 0, y + wire_y - 6, ARROW_W - 4, 12, None, None, "in"))
        end = x
        if not last:
            ops.append(_line(x, y + wire_y, 6))
            ops.append(Op("arrow", x + 6, y + wire_y - 6, ARROW_W - 6, 12, None, None, "out"))
            end = x + ARROW_W
        rows.append(Row(y, y + wire_y, x_off, x, last))
        total_w = max(total_w, end)
        y += h + (ROW_GAP if not last else 0)
    lay = RungLayout(ops, total_w, y, rows[0].wire_y, tail_x)
    lay.rows = rows
    lay.hits = hits
    lay.slots = slots
    return lay


def layout_ast(ast: RungAST, ctx: LadderContext, m: Metrics, max_w: float | None = None) -> RungLayout:
    return assemble(prepare_ast(ast, ctx, m), max_w)


def layout_error(text: str, message: str, m: Metrics) -> RungLayout:
    lh = m.line_height("op")
    ops = [_text(0, 0, ERR_W, lh, tr("Errore di sintassi: {message}", message=message), "err", "l")]
    y = lh + 2
    for line in wrap(text, "op", ERR_W, m):
        ops.append(_text(0, y, ERR_W, lh, line, "err", "l"))
        y += lh
    return RungLayout(ops, ERR_W, y + 4, lh / 2, None, message)


def layout_rung(text: str, ctx: LadderContext, m: Metrics, max_w: float | None = None) -> RungLayout:
    return assemble(prepare_rung(text, ctx, m), max_w)
