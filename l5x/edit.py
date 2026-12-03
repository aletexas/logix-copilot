"""Generazione delle patch chirurgiche per le routine RLL e ST.

Il chiamante descrive il contenuto *desiderato* della routine (lista di rung o di
righe); qui si calcola la differenza minima rispetto al contenuto attuale del
documento e la si traduce in patch sui byte:

* testo/commento di un rung cambiato  -> si sostituisce solo il corpo della CDATA;
* commento aggiunto/rimosso           -> si inserisce/rimuove solo l'elemento <Comment>;
* rung o righe aggiunti/eliminati     -> si inseriscono/rimuovono solo quei blocchi,
                                         copiando la formattazione degli elementi vicini;
* numerazione                         -> si cambia solo il valore dell'attributo Number.

Il diff si calcola sul contenuto, non su identificativi: per questo le stesse
funzioni servono anche per il merge su un file modificato da altri.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable

from i18n import tr

from .document import Document, LocText, Routine, Rung, XNode, loc_key, norm_nl
from .errors import ReadOnlyError
from .rawxml import Patch, apply_patches, attr_items, attr_value_span, line_indent, ws_before, ws_start


@dataclass
class RungData:
    """Contenuto desiderato di un rung."""

    text: str
    comment: LocText = field(default_factory=dict)

    @property
    def key(self) -> tuple:
        return (norm_nl(self.text), loc_key(self.comment))

    @classmethod
    def from_rung(cls, r: Rung) -> "RungData":
        return cls(r.text, dict(r.comment))


# ------------------------------------------------------------------ primitive

def _cdata_body(doc: Document, text: str) -> bytes:
    # "]]>" non può stare in una CDATA: si chiude e si riapre la sezione.
    return doc.encode_text(text).replace(b"]]>", b"]]]]><![CDATA[>")


def cdata_bytes(doc: Document, text: str) -> bytes:
    return b"<![CDATA[" + _cdata_body(doc, text) + b"]]>"


def _esc_attr(v: str) -> str:
    return v.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


def _esc_text(doc: Document, v: str) -> bytes:
    v = v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return doc.encode_text(v)


def _start_tag(doc: Document, tag: str, attrs: list[tuple[str, str]] = ()) -> bytes:
    s = "<" + tag + "".join(f' {k}="{_esc_attr(v)}"' for k, v in attrs) + ">"
    return s.encode(doc.encoding)


def text_patches(doc: Document, x: XNode, new_text: str) -> list[Patch]:
    """Sostituisce il testo di un elemento foglia (Text, Comment, Line, LocalizedComment)."""
    n, data = x.node, doc.data
    if n.cdata:
        first, last = n.cdata[0], n.cdata[-1]
        last_end = last[2] + 3
        if not data[n.open_end:first[0]].strip() and not data[last_end:n.close_start].strip():
            if len(n.cdata) == 1:
                return [Patch(first[1], first[2], _cdata_body(doc, new_text))]
            return [Patch(first[0], last_end, cdata_bytes(doc, new_text))]
    if n.self_closing:
        st = data[n.start:n.open_end][:-2].rstrip() + b">"
        return [Patch(n.start, n.end, st + cdata_bytes(doc, new_text) + b"</" + x.tag.encode() + b">")]
    return [Patch(n.open_end, n.close_start, _esc_text(doc, new_text))]


def _number_patch(doc: Document, x: XNode, number: str) -> list[Patch]:
    sp = attr_value_span(doc.data, x.node, "Number")
    if sp is None or doc.data[sp[0]:sp[1]] == number.encode():
        return []
    return [Patch(sp[0], sp[1], number.encode())]


def _raw_with_number(doc: Document, x: XNode, number: str) -> bytes:
    n = x.node
    raw = doc.data[n.start:n.end]
    rel = [Patch(p.start - n.start, p.end - n.start, p.data) for p in _number_patch(doc, x, number)]
    return apply_patches(raw, rel)


def _delete(doc: Document, x: XNode) -> Patch:
    """Rimuove l'elemento e gli spazi che lo precedono (la sua riga)."""
    return Patch(ws_start(doc.data, x.node.start), x.node.end, b"")


# ------------------------------------------------------------------ formattazione

@dataclass
class _Fmt:
    sep_container: bytes  # prima di <RLLContent>/<STContent> se va creato
    sep_item: bytes  # prima di ogni <Rung>/<Line>
    sep_close: bytes  # prima di </RLLContent>
    sep_child: bytes  # prima di <Comment>/<Text> dentro al rung
    sep_item_close: bytes  # prima di </Rung>
    cd_open: bytes  # tra <Text> e <![CDATA[
    cd_close: bytes  # tra ]]> e </Text>
    close_aligned: bool  # </Text> allineato al proprio tag di apertura
    sep_loc: bytes  # prima di <LocalizedComment>
    attrs: list[str]
    use: str | None = None

    def cc(self, sep: bytes) -> bytes:
        return sep if (self.close_aligned and b"\n" in sep) else self.cd_close


def _default_fmt(doc: Document, routine: Routine) -> _Fmt:
    data, st = doc.data, doc.style
    nl, u = st.newline, st.unit
    if routine.content is not None:
        cind = line_indent(data, routine.content.node.start)
    else:
        rind = line_indent(data, routine.x.node.start)
        cind = rind + u if rind is not None else None
    cind = cind or b""
    item = cind + u
    return _Fmt(sep_container=nl + cind, sep_item=nl + item, sep_close=nl + cind, sep_child=nl + item + u,
                sep_item_close=nl + item, cd_open=nl + st.cdata_indent, cd_close=nl + item + u,
                close_aligned=True, sep_loc=nl + item + u + u, attrs=["Number", "Type"])


def _is_ws(b: bytes) -> bool:
    return not b.strip()


def _leaf_template(doc: Document, f: _Fmt, x: XNode) -> None:
    """Copia la spaziatura interna (CDATA) da un elemento foglia esistente."""
    n, data = x.node, doc.data
    if not n.cdata:
        return
    co = data[n.open_end:n.cdata[0][0]]
    cc = data[n.cdata[-1][2] + 3:n.close_start]
    if _is_ws(co) and _is_ws(cc):
        f.cd_open, f.cd_close = co, cc
        f.close_aligned = cc == ws_before(data, n.start)


def _rung_fmt(doc: Document, routine: Routine) -> _Fmt:
    f = _default_fmt(doc, routine)
    data = doc.data
    rungs = routine.rungs or []
    if not rungs:
        return f
    r0 = rungs[0].x
    f.sep_item = ws_before(data, (rungs[1].x if len(rungs) > 1 else r0).node.start)
    f.sep_close = ws_before(data, routine.content.node.close_start)
    if not r0.node.self_closing:
        f.sep_item_close = ws_before(data, r0.node.close_start)
    f.attrs = [k for k, _ in attr_items(data, r0.node)]
    f.use = r0.attr("Use")
    for r in rungs:
        tx = r.x.child("Text")
        if tx is not None and tx.node.cdata:
            f.sep_child = ws_before(data, tx.node.start)
            _leaf_template(doc, f, tx)
            break
    for r in rungs:
        cx = r.x.child("Comment")
        locs = cx.all("LocalizedComment") if cx is not None else []
        if locs:
            f.sep_loc = ws_before(data, locs[0].node.start)
            break
    else:
        if f.sep_child.startswith(f.sep_item) and len(f.sep_child) > len(f.sep_item):
            f.sep_loc = f.sep_child + f.sep_child[len(f.sep_item):]
        else:
            f.sep_loc = f.sep_child
    return f


def _line_fmt(doc: Document, routine: Routine) -> _Fmt:
    f = _default_fmt(doc, routine)
    xs = routine.line_xs or []
    if xs:
        data = doc.data
        f.sep_item = ws_before(data, (xs[1] if len(xs) > 1 else xs[0]).node.start)
        f.sep_close = ws_before(data, routine.content.node.close_start)
        f.attrs = [k for k, _ in attr_items(data, xs[0].node)]
        for lx in xs:
            if lx.node.cdata:
                _leaf_template(doc, f, lx)
                break
    else:
        f.attrs = ["Number"]
    return f


def _gen_leaf(doc: Document, tag: str, text: str, sep: bytes, f: _Fmt, attrs=()) -> bytes:
    return (_start_tag(doc, tag, list(attrs)) + f.cd_open + cdata_bytes(doc, text) + f.cc(sep)
            + b"</" + tag.encode() + b">")


def _gen_comment(doc: Document, comment: LocText, sep: bytes, f: _Fmt) -> bytes:
    if list(comment) == [""]:
        return _gen_leaf(doc, "Comment", comment[""], sep, f)
    parts = [b"<Comment>"]
    for lang, txt in comment.items():
        if lang == "":
            continue
        parts += [f.sep_loc, _gen_leaf(doc, "LocalizedComment", txt, f.sep_loc, f, [("Lang", lang)])]
    parts += [sep if b"\n" in sep else b"", b"</Comment>"]
    return b"".join(parts)


def _gen_rung(doc: Document, number: int, rd: RungData, f: _Fmt) -> bytes:
    attrs = []
    names = list(f.attrs)
    for req in ("Number", "Type"):
        if req not in names:
            names.append(req)
    for a in names:
        if a == "Number":
            attrs.append((a, str(number)))
        elif a == "Type":
            attrs.append((a, "N"))
        elif a == "Use" and f.use:
            attrs.append((a, f.use))
    out = [_start_tag(doc, "Rung", attrs)]
    if rd.comment:
        out += [f.sep_child, _gen_comment(doc, rd.comment, f.sep_child, f)]
    out += [f.sep_child, _gen_leaf(doc, "Text", rd.text, f.sep_child, f), f.sep_item_close, b"</Rung>"]
    return b"".join(out)


def _gen_line(doc: Document, number: int, text: str, f: _Fmt) -> bytes:
    attrs = [("Number", str(number))]
    return _gen_leaf(doc, "Line", text, f.sep_item, f, attrs)


# ------------------------------------------------------------------ allineamento

def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def align_block(i1, i2, j1, j2, sim) -> list[tuple[int, int]]:
    """Accoppia elementi di un blocco "replace" (allineamento monotono a massima somiglianza)."""
    n, m = i2 - i1, j2 - j1
    if n == m or n * m > 40000:
        return [(i1 + k, j1 + k) for k in range(min(n, m))]
    # programmazione dinamica: best[a][b] = somiglianza massima con i primi a/b elementi
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for a in range(1, n + 1):
        for b in range(1, m + 1):
            best[a][b] = max(best[a - 1][b], best[a][b - 1], best[a - 1][b - 1] + sim(i1 + a - 1, j1 + b - 1))
    pairs = []
    a, b = n, m
    while a > 0 and b > 0:
        if best[a][b] == best[a - 1][b]:
            a -= 1
        elif best[a][b] == best[a][b - 1]:
            b -= 1
        else:
            pairs.append((i1 + a - 1, j1 + b - 1))
            a -= 1
            b -= 1
    return pairs[::-1]


def _myers(a: list, b: list) -> list[str]:
    """Script di modifica minimo (Myers O(ND)): lista di "eq" / "del" / "ins" in avanti."""
    n, m = len(a), len(b)
    v = {1: 0}
    trace = []
    for d in range(n + m + 1):
        trace.append(dict(v))
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v.get(k - 1, -1) < v.get(k + 1, -1)):
                x = v.get(k + 1, 0)
            else:
                x = v.get(k - 1, 0) + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[k] = x
            if x >= n and y >= m:
                return _myers_back(trace, n, m)
    return []  # pragma: no cover


def _myers_back(trace, n: int, m: int) -> list[str]:
    moves: list[str] = []
    x, y = n, m
    for d in range(len(trace) - 1, -1, -1):
        v = trace[d]
        k = x - y
        if k == -d or (k != d and v.get(k - 1, -1) < v.get(k + 1, -1)):
            pk = k + 1
        else:
            pk = k - 1
        px = v.get(pk, 0)
        py = px - pk
        while x > px and y > py:
            moves.append("eq")
            x -= 1
            y -= 1
        if d > 0:
            moves.append("ins" if x == px else "del")
        x, y = px, py
    return moves[::-1]


def diff_opcodes(a: list, b: list) -> list[tuple[str, int, int, int, int]]:
    """Come SequenceMatcher.get_opcodes(), ma con un numero minimo di modifiche."""
    p = 0
    while p < len(a) and p < len(b) and a[p] == b[p]:
        p += 1
    s = 0
    while s < len(a) - p and s < len(b) - p and a[-1 - s] == b[-1 - s]:
        s += 1
    ops: list[tuple[str, int, int, int, int]] = []
    if p:
        ops.append(("equal", 0, p, 0, p))
    i = j = p
    run: str | None = None
    ci, cj = i, j

    def close():
        if run == "eq":
            ops.append(("equal", ci, i, cj, j))
        elif run == "chg":
            tag = "replace" if (i > ci and j > cj) else ("delete" if i > ci else "insert")
            ops.append((tag, ci, i, cj, j))

    for mv in _myers(a[p:len(a) - s], b[p:len(b) - s]):
        kind = "eq" if mv == "eq" else "chg"
        if kind != run:
            close()
            run, ci, cj = kind, i, j
        if mv in ("eq", "del"):
            i += 1
        if mv in ("eq", "ins"):
            j += 1
    close()
    if s:
        ops.append(("equal", len(a) - s, len(a), len(b) - s, len(b)))
    return ops


def _list_plan(old_keys: list, new_keys: list, sim: Callable[[int, int], float]):
    """Per ogni nuovo indice: ("keep"|"mod", i_vecchio) oppure ("new", None); più gli eliminati."""
    plan: list = [("new", None)] * len(new_keys)
    deleted: list[int] = []
    for tag, i1, i2, j1, j2 in diff_opcodes(old_keys, new_keys):
        if tag == "equal":
            for k in range(i2 - i1):
                plan[j1 + k] = ("keep", i1 + k)
        elif tag == "replace":
            pairs = align_block(i1, i2, j1, j2, sim)
            used = {i for i, _ in pairs}
            for i, j in pairs:
                plan[j] = ("mod", i)
            deleted += [i for i in range(i1, i2) if i not in used]
        elif tag == "delete":
            deleted += range(i1, i2)
    return plan, deleted


def _list_patches(doc: Document, container: XNode, old_xs: list[XNode], plan, deleted, f: _Fmt,
                  gen_new: Callable[[int], bytes], mod: Callable[[int, int], list[Patch]],
                  number_for: Callable[[int], str]) -> list[Patch]:
    patches = [_delete(doc, old_xs[i]) for i in deleted]
    anchor = container.node.open_end
    pending: list[bytes] = []

    def flush():
        if pending:
            patches.append(Patch(anchor, anchor, b"".join(pending)))
            pending.clear()

    for j, (kind, i) in enumerate(plan):
        if kind == "new":
            pending.append(f.sep_item + gen_new(j))
            continue
        flush()
        x = old_xs[i]
        patches += _number_patch(doc, x, number_for(j))
        if kind == "mod":
            patches += mod(i, j)
        anchor = x.node.end
    flush()
    return patches


def _container_patches(doc: Document, routine: Routine, tag: str, items: list[bytes], f: _Fmt) -> list[Patch]:
    """Crea o espande RLLContent/STContent quando manca o è auto-chiuso."""
    if not items:
        return []
    body = b"".join(f.sep_item + it for it in items) + f.sep_close + b"</" + tag.encode() + b">"
    c = routine.content
    if c is None:
        rx = routine.x
        if rx.node.self_closing:
            raise ReadOnlyError(tr("Struttura della routine {name} non supportata", name=routine.name))
        pos = rx.node.open_end
        return [Patch(pos, pos, f.sep_container + b"<" + tag.encode() + b">" + body)]
    st = doc.data[c.node.start:c.node.open_end][:-2].rstrip() + b">"
    return [Patch(c.node.start, c.node.end, st + body)]


def _check_editable(routine: Routine, expected: str) -> None:
    reason = routine.read_only_reason
    if reason:
        raise ReadOnlyError(f"{routine.key.label()}: {reason}")
    if routine.type != expected:
        raise ReadOnlyError(tr("{label}: la routine è di tipo {type}, non {expected}",
                               label=routine.key.label(), type=routine.type, expected=expected))


# ------------------------------------------------------------------ commenti

def _comment_patches(doc: Document, rung: Rung, new: LocText, f: _Fmt) -> list[Patch]:
    old = rung.comment
    if loc_key(old) == loc_key(new):
        return []
    data = doc.data
    cx = rung.x.child("Comment")
    if not new:
        return [_delete(doc, cx)] if cx is not None else []
    if cx is None:
        kids = rung.x.children()
        sep = ws_before(data, kids[0].node.start) if kids else f.sep_child
        pos = rung.x.node.open_end
        return [Patch(pos, pos, sep + _gen_comment(doc, new, sep, f))]
    old_plain, new_plain = list(old) == [""], list(new) == [""]
    if old_plain and new_plain:
        return text_patches(doc, cx, new[""])
    if old and not old_plain and not new_plain and "" not in new:
        locs = {l.attr("Lang", ""): l for l in cx.all("LocalizedComment")}
        if set(locs) == set(old):
            patches: list[Patch] = []
            for lang, lx in locs.items():
                if lang not in new:
                    patches.append(_delete(doc, lx))
                elif norm_nl(new[lang]) != norm_nl(old[lang]):
                    patches += text_patches(doc, lx, new[lang])
            added = [l for l in new if l not in locs]
            if added:
                last = list(locs.values())[-1]
                sep = ws_before(data, last.node.start)
                ins = b"".join(sep + _gen_leaf(doc, "LocalizedComment", new[l], sep, f, [("Lang", l)])
                               for l in added)
                patches.append(Patch(last.node.end, last.node.end, ins))
            return patches
    sep = ws_before(data, cx.node.start)
    return [Patch(cx.node.start, cx.node.end, _gen_comment(doc, new, sep, f))]


# ------------------------------------------------------------------ API pubblica

def rll_patches(doc: Document, routine: Routine, new_rungs: list[RungData]) -> list[Patch]:
    """Patch che trasformano i rung della routine in `new_rungs`."""
    _check_editable(routine, "RLL")
    old = routine.rungs or []
    old_keys = [r.key for r in old]
    new_keys = [rd.key for rd in new_rungs]
    if old_keys == new_keys:
        return []
    f = _rung_fmt(doc, routine)
    base = int(old[0].number) if old and old[0].number.isdigit() else 0
    c = routine.content
    if c is None or c.node.self_closing:
        return _container_patches(doc, routine, "RLLContent",
                                  [_gen_rung(doc, base + j, rd, f) for j, rd in enumerate(new_rungs)], f)

    plan, deleted = _list_plan(old_keys, new_keys,
                               lambda i, j: _ratio(old[i].text, new_rungs[j].text))
    reuse: dict[tuple, list[int]] = {}
    for i in deleted:
        reuse.setdefault(old_keys[i], []).append(i)

    def gen_new(j: int) -> bytes:
        rd = new_rungs[j]
        lst = reuse.get(rd.key)
        if lst:  # rung spostato: si riusano i suoi byte originali
            return _raw_with_number(doc, old[lst.pop(0)].x, str(base + j))
        return _gen_rung(doc, base + j, rd, f)

    def mod(i: int, j: int) -> list[Patch]:
        o, rd = old[i], new_rungs[j]
        p: list[Patch] = []
        if norm_nl(o.text) != norm_nl(rd.text):
            tx = o.x.child("Text")
            if tx is not None:
                p += text_patches(doc, tx, rd.text)
            else:
                pos = ws_start(doc.data, o.x.node.close_start)
                p.append(Patch(pos, pos, f.sep_child + _gen_leaf(doc, "Text", rd.text, f.sep_child, f)))
        p += _comment_patches(doc, o, rd.comment, f)
        return p

    return _list_patches(doc, c, [r.x for r in old], plan, deleted, f, gen_new, mod, lambda j: str(base + j))


def st_patches(doc: Document, routine: Routine, new_lines: list[str]) -> list[Patch]:
    """Patch che trasformano le righe ST della routine in `new_lines` (Number da 0)."""
    _check_editable(routine, "ST")
    for ln in new_lines:
        if "\n" in ln or "\r" in ln:
            raise ValueError(tr("Una riga ST non può contenere caratteri di fine riga"))
    old = routine.lines or []
    xs = routine.line_xs or []
    if old == list(new_lines):
        return []
    f = _line_fmt(doc, routine)
    c = routine.content
    if c is None or c.node.self_closing:
        return _container_patches(doc, routine, "STContent",
                                  [_gen_line(doc, j, t, f) for j, t in enumerate(new_lines)], f)
    plan, deleted = _list_plan(old, list(new_lines), lambda i, j: _ratio(old[i], new_lines[j]))
    return _list_patches(doc, c, xs, plan, deleted, f,
                         gen_new=lambda j: _gen_line(doc, j, new_lines[j], f),
                         mod=lambda i, j: text_patches(doc, xs[i], new_lines[j]),
                         number_for=str)


def current_rungs(routine: Routine) -> list[RungData]:
    return [RungData.from_rung(r) for r in routine.rungs or []]
