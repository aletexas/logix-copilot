"""Modifica di un tag esistente: nome, descrizione, tipo di dato, alias, costante, accesso esterno (senza Qt).

Nel file si cambiano solo i valori degli attributi interessati, la descrizione e,
se cambia il tipo, i dati iniziali del tag; il resto del file resta identico.

La rinomina aggiorna anche i riferimenti, come Studio 5000:
* tag del controller -> tutte le routine dei programmi che non hanno un tag di
  programma con lo stesso nome (che lo nasconderebbe); le AOI non vedono i tag
  del controller e non si toccano;
* tag di programma -> le routine di quel programma, più le forme "Program:P.Tag"
  ovunque;
* gli alias che puntano al tag rinominato.
Nei testi ST non si toccano commenti e stringhe.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields

from i18n import tr, trc

from .document import _OP_BASE, Document, RoutineKey, Tag, XNode, primary_text
from .edit import RungData, text_patches
from .errors import L5XError
from .rawxml import Patch, apply_patches, attr_items, line_indent, ws_start
from .tag_edit import ATOMIC, TagSpec, _cdata, _data_lines, _esc, _tags_container, _uses_localized, name_error

EXTERNAL_ACCESS = ["Read/Write", "Read Only", "None"]


@dataclass
class TagChange:
    scope_kind: str  # "Controller" | "Program"
    scope_owner: str
    name: str  # nome del tag così com'è nel file su disco
    new_name: str | None = None
    description: str | None = None  # None = invariata, "" = da togliere
    data_type: str | None = None
    alias_for: str | None = None
    constant: bool | None = None
    external_access: str | None = None

    @property
    def scope(self) -> tuple[str, str]:
        return (self.scope_kind, self.scope_owner if self.scope_kind == "Program" else "")

    @property
    def scope_label(self) -> str:
        return "Controller" if self.scope_kind != "Program" else tr("Programma {name}", name=self.scope_owner)

    @property
    def target_name(self) -> str:
        return self.new_name or self.name

    @property
    def empty(self) -> bool:
        return all(getattr(self, f.name) is None for f in fields(self)[3:])

    def merge(self, other: "TagChange") -> None:
        for f in fields(self)[3:]:
            v = getattr(other, f.name)
            if v is not None:
                setattr(self, f.name, v)

    def describe(self) -> str:
        parts = []
        if self.new_name:
            parts.append(tr("nome {old} → {new}", old=self.name, new=self.new_name))
        if self.description is not None:
            parts.append(trc("modifica tag", "descrizione"))
        if self.data_type:
            parts.append(tr("tipo {type}", type=self.data_type))
        if self.alias_for is not None:
            parts.append(tr("alias di {target}", target=self.alias_for))
        if self.constant is not None:
            parts.append(trc("modifica tag", "costante") if self.constant else trc("modifica tag", "non costante"))
        if self.external_access:
            parts.append(tr("accesso esterno {access}", access=self.external_access))
        return ", ".join(parts)


def scopes_of(key: RoutineKey | None) -> list[tuple[str, str]]:
    """Scope visibili da una routine, dal più vicino (come Document.find_tag)."""
    out = []
    if key is not None and key.kind in ("Program", "AOI"):
        out.append((key.kind, key.owner))
    out.append(("Controller", ""))
    return out


# ------------------------------------------------------------------ vista con le modifiche in sospeso

class TagOverlay:
    """Il documento su disco più i tag nuovi e le modifiche non ancora salvate."""

    def __init__(self, doc: Document, changes=(), adds=()):
        self.doc = doc
        self.changes = list(changes)
        self.adds = list(adds)
        self._by_target = {(c.scope, c.target_name.lower()): c for c in self.changes}
        self._by_disk = {(c.scope, c.name.lower()): c for c in self.changes}
        self._adds = {(a.scope, a.name.lower()): a for a in self.adds}

    @property
    def trivial(self) -> bool:
        return not self.changes and not self.adds

    def in_scope(self, scope: tuple[str, str], name: str):
        """(tag su disco, modifica, tag nuovo) col nome *attuale* in quello scope; (None, None, None) se manca."""
        n = name.lower()
        ch = self._by_target.get((scope, n))
        if ch is not None:
            return self.doc.tags_in_scope(scope).get(ch.name.lower()), ch, None
        t = self.doc.tags_in_scope(scope).get(n)
        if t is not None:
            ch = self._by_disk.get((scope, n))
            if ch is None or not ch.new_name or ch.new_name.lower() == n:
                return t, ch, None
        sp = self._adds.get((scope, n))
        if sp is not None:
            return None, None, sp
        return None, None, None

    def has_tag(self, scope: tuple[str, str], name: str) -> bool:
        t, _ch, sp = self.in_scope(scope, name)
        return t is not None or sp is not None

    def lookup(self, operand: str, key: RoutineKey | None = None):
        """(scope, tag su disco, modifica, tag nuovo, resto) per un operando; scope None se sconosciuto."""
        m = _OP_BASE.match(operand or "")
        if not m:
            return None, None, None, None, ""
        prog, base = m.group(1), m.group(2)
        rest = operand[m.end():]
        for s in ([("Program", prog)] if prog else scopes_of(key)):
            t, ch, sp = self.in_scope(s, base)
            if t is not None or sp is not None:
                return s, t, ch, sp, rest
        return None, None, None, None, rest

    def describe(self, operand: str, key: RoutineKey | None = None) -> str | None:
        if self.trivial:
            return self.doc.lookup_description(operand, key)
        _s, t, ch, sp, rest = self.lookup(operand, key)
        if sp is not None:
            return sp.description.strip() or None
        if t is None:
            return None
        desc = {"": ch.description} if ch is not None and ch.description is not None else None
        return self.doc.describe_tag(t, rest, desc)

    def alias(self, operand: str, key: RoutineKey | None = None) -> str | None:
        if self.trivial:
            return self.doc.alias_target(operand, key)
        _s, t, ch, _sp, rest = self.lookup(operand, key)
        if t is None or t.tag_type != "Alias":
            return None
        target = ch.alias_for if ch is not None and ch.alias_for is not None else t.alias_for
        return (target + rest.strip()) if target else None

    def value(self, operand: str, key: RoutineKey | None = None, _depth: int = 0) -> str | None:
        if self.trivial:
            return self.doc.value_of(operand, key)
        _s, t, ch, _sp, rest = self.lookup(operand, key)
        if t is None:
            return None
        if ch is not None and ch.data_type:
            return None  # i dati iniziali cambiano col tipo: si vedranno dopo il salvataggio
        if t.tag_type == "Alias":
            target = ch.alias_for if ch is not None and ch.alias_for is not None else t.alias_for
            return self.value(target + rest, key, _depth + 1) if target and _depth < 5 else None
        return self.doc.tag_value(t, rest)

    def names_in(self, scope: tuple[str, str]) -> list[str]:
        """Nomi attuali dei tag di uno scope (con rinomine e tag nuovi)."""
        out = []
        for t in self.doc.tags_in_scope(scope).values():
            ch = self._by_disk.get((scope, t.name.lower()))
            out.append(ch.target_name if ch is not None else t.name)
        out += [a.name for a in self.adds if a.scope == scope]
        return out

    def current_name(self, tag: Tag) -> str:
        ch = self._by_disk.get((tag.scope, tag.name.lower()))
        return ch.target_name if ch is not None else tag.name

    def change_of(self, tag: Tag) -> TagChange | None:
        return self._by_disk.get((tag.scope, tag.name.lower()))


# ------------------------------------------------------------------ riferimenti

def _pat(name: str) -> re.Pattern:
    return re.compile(r"(?<![\w.:])" + re.escape(name) + r"(?![\w:])", re.I)


def _prefixed(program: str, name: str) -> re.Pattern:
    return re.compile(r"(?<![\w.:])Program:" + re.escape(program) + r"\." + re.escape(name) + r"(?![\w:])", re.I)


def rename_in_text(text: str, old: str, new: str, plain: bool = True, program: str | None = None) -> str:
    """Rinomina nel testo neutro di un rung (o in un pezzo di codice ST)."""
    if plain:
        text = _pat(old).sub(lambda m: new, text)
    if program:
        text = _prefixed(program, old).sub(lambda m: f"Program:{program}.{new}", text)
    return text


def rename_in_st(lines: list[str], old: str, new: str, plain: bool = True, program: str | None = None) -> list[str]:
    """Come rename_in_text, saltando commenti (// (* *) /* */) e stringhe, anche su più righe."""
    out = []
    state = None  # None | "(*" | "/*": commento a blocchi aperto
    for line in lines:
        res: list[str] = []
        i, code, n = 0, 0, len(line)  # code: inizio del pezzo non ancora copiato
        while i < n:
            if state:
                close = "*)" if state == "(*" else "*/"
                j = line.find(close, i)
                if j < 0:
                    res.append(line[code:])
                    code = i = n
                    break
                res.append(line[code:j + 2])
                code = i = j + 2
                state = None
                continue
            two = line[i:i + 2]
            if two == "//":
                res.append(rename_in_text(line[code:i], old, new, plain, program))
                res.append(line[i:])
                code = i = n
                break
            if two in ("(*", "/*"):
                res.append(rename_in_text(line[code:i], old, new, plain, program))
                state, code, i = two, i, i + 2
                continue
            if line[i] in "'\"":
                res.append(rename_in_text(line[code:i], old, new, plain, program))
                j = line.find(line[i], i + 1)
                j = n - 1 if j < 0 else j
                res.append(line[i:j + 1])
                code = i = j + 1
                continue
            i += 1
        if code < n:
            tail = line[code:]
            res.append(tail if state else rename_in_text(tail, old, new, plain, program))
        out.append("".join(res))
    return out


@dataclass
class RenamePlan:
    rungs: dict = field(default_factory=dict)  # RoutineKey -> list[RungData]
    lines: dict = field(default_factory=dict)  # RoutineKey -> list[str]
    blocked: list = field(default_factory=list)  # (RoutineKey, motivo): riferimenti che non posso aggiornare
    protected: list = field(default_factory=list)  # routine protette (contenuto non leggibile)
    alias_changes: list = field(default_factory=list)  # TagChange per gli alias che puntano al tag
    count: int = 0  # rung/righe da aggiornare
    old: str = ""
    new: str = ""
    rules: dict = field(default_factory=dict)  # RoutineKey -> (plain, program): come rinominare in quella routine

    def apply_text(self, key: RoutineKey, text: str) -> str:
        """Rinomina in un testo di rung della routine (per aggiornare anche la cronologia annulla)."""
        rule = self.rules.get(key)
        return rename_in_text(text, self.old, self.new, *rule) if rule else text

    @property
    def routines(self) -> list:
        return list(self.rungs) + list(self.lines)


def rename_plan(doc: Document, scope: tuple[str, str], old: str, new: str, rungs_of, lines_of,
                overlay: TagOverlay | None = None) -> RenamePlan:
    """Cosa cambia rinominando il tag `old` (nome attuale) dello scope in `new`."""
    ov = overlay or TagOverlay(doc)
    plan = RenamePlan(old=old, new=new)
    kind, owner = scope
    for r in doc.routines:
        k = r.key
        if k.kind == "AOI":
            continue  # le AOI vedono solo parametri e tag locali
        if kind == "Controller":
            plain = not (k.kind == "Program" and ov.has_tag(("Program", k.owner), old))
            program = None
        else:
            plain, program = (k.kind == "Program" and k.owner == owner), owner
        if not plain and not program:
            continue
        plan.rules[k] = (plain, program)
        if r.protected:
            plan.protected.append(k)
            continue
        if r.rungs is not None:
            cur = rungs_of(k)
            new_rungs = [RungData(rename_in_text(g.text, old, new, plain, program), dict(g.comment)) for g in cur]
            n = sum(a.text != b.text for a, b in zip(cur, new_rungs))
            target = plan.rungs
        elif r.lines is not None:
            cur = lines_of(k)
            new_rungs = rename_in_st(cur, old, new, plain, program)
            n = sum(a != b for a, b in zip(cur, new_rungs))
            target = plan.lines
        else:  # FBD/SFC: non le so modificare, ma devo sapere se contengono il tag
            raw = doc.decode(r.x.raw())
            hit = (plain and _pat(old).search(raw)) or (program and _prefixed(program, old).search(raw))
            if hit:
                plan.blocked.append((k, tr("routine {type} non modificabile da qui", type=r.type)))
            continue
        if not n:
            continue
        if r.read_only_reason:
            plan.blocked.append((k, r.read_only_reason.lower()))
        else:
            target[k] = new_rungs
            plan.count += n
    # alias che puntano al tag rinominato
    for t in [t for group in [doc.controller_tags] + [p.tags for p in doc.programs] for t in group]:
        if t.tag_type != "Alias":
            continue
        ch = ov.change_of(t)
        target = ch.alias_for if ch is not None and ch.alias_for is not None else t.alias_for
        if not target:
            continue
        s2 = t.scope
        sees = (kind == "Controller" and (s2[0] == "Controller" or not ov.has_tag(s2, old))) or \
               (kind == "Program" and s2 == scope)
        m = _OP_BASE.match(target)
        new_target = None
        if m and not m.group(1) and sees and m.group(2).lower() == old.lower():
            new_target = new + target[m.end():]
        elif m and m.group(1) and kind == "Program" and m.group(1).lower() == owner.lower() \
                and m.group(2).lower() == old.lower():
            new_target = f"Program:{m.group(1)}.{new}" + target[m.end():]
        if new_target is not None and new_target != target:
            plan.alias_changes.append(TagChange(s2[0], s2[1], t.name, alias_for=new_target))
    return plan


def change_error(doc: Document, ch: TagChange, overlay: TagOverlay | None = None) -> str | None:
    """Controlla una modifica (ch.name = nome su disco) prima di accettarla."""
    ov = overlay or TagOverlay(doc)
    t = doc.tags_in_scope(ch.scope).get(ch.name.lower())
    if t is None:
        return tr("Tag {name} non trovato in {scope}", name=ch.name, scope=ch.scope_label)
    if ch.new_name is not None:
        err = name_error(ch.new_name)
        if err:
            return err
        cur = ov.current_name(t)
        if ch.new_name.lower() not in (cur.lower(), ch.name.lower()):
            if ov.has_tag(ch.scope, ch.new_name) or doc.tags_in_scope(ch.scope).get(ch.new_name.lower()):
                return tr("Esiste già un tag {name} in {scope}", name=ch.new_name, scope=ch.scope_label)
            if ch.scope_kind == "Controller":
                hit = [p.name for p in doc.programs if ov.has_tag(("Program", p.name), ch.new_name)]
                if hit:
                    return tr("Il programma {program} ha già un tag {name}: nelle sue routine il nome "
                              "indicherebbe quel tag, non questo", program=hit[0], name=ch.new_name)
            elif ov.has_tag(("Controller", ""), ch.new_name):
                return tr("Esiste un tag del controller {name}: nelle routine del programma il nome "
                          "indicherebbe questo tag invece di quello del controller", name=ch.new_name)
    if ch.data_type is not None:
        dt = ch.data_type.strip()
        if not dt:
            return tr("Indica il tipo di dato")
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_:]*$", dt):
            return tr("Tipo di dato non valido")
    if ch.alias_for is not None and not ch.alias_for.strip():
        return tr("Indica l'indirizzo dell'alias")
    if ch.external_access is not None and ch.external_access not in EXTERNAL_ACCESS:
        return tr("Accesso esterno non valido")
    return None


def normalize(doc: Document, ch: TagChange) -> TagChange:
    """Toglie dalla modifica i campi uguali al file su disco (così una modifica annullata sparisce)."""
    t = doc.tags_in_scope(ch.scope).get(ch.name.lower())
    if t is None:
        return ch
    if ch.new_name == t.name:
        ch.new_name = None
    if ch.description is not None and ch.description.strip() == primary_text(t.description, doc.language).strip():
        ch.description = None
    if ch.data_type is not None and ch.data_type.strip().lower() == (t.data_type or "").lower():
        ch.data_type = None
    if ch.alias_for is not None and ch.alias_for.strip() == (t.alias_for or ""):
        ch.alias_for = None
    if ch.constant is not None and ch.constant == t.constant:
        ch.constant = None
    if ch.external_access is not None and ch.external_access == (t.external_access or ""):
        ch.external_access = None
    return ch


# ------------------------------------------------------------------ patch sul file

def find_tag_x(doc: Document, ch: TagChange) -> XNode | None:
    tags = _tags_container(doc, ch)
    return next((c for c in tags.children() if c.tag == "Tag" and (c.attr("Name") or "").lower() == ch.name.lower()),
                None)


def tag_change_patches(doc: Document, ch: TagChange) -> list[Patch]:
    """Patch che applicano la modifica al tag nel file; solleva L5XError se il tag non c'è."""
    x = find_tag_x(doc, ch)
    if x is None:
        raise L5XError(tr("Tag {name} non trovato in {scope}", name=ch.name, scope=ch.scope_label))
    data, enc = doc.data, doc.encoding
    nl = doc.newline.decode("ascii")
    attrs = dict(attr_items(data, x.node))
    attr_p: list[Patch] = []

    def set_attr(name: str, value: str) -> None:
        span = attrs.get(name)
        v = _esc(value).encode(enc)
        if span is not None and data[span[0]:span[1]] != v:
            attr_p.append(Patch(span[0], span[1], v))

    is_alias = x.attr("TagType") == "Alias"
    if ch.new_name and ch.new_name != x.attr("Name"):
        set_attr("Name", ch.new_name)
    if ch.alias_for is not None and is_alias:
        set_attr("AliasFor", ch.alias_for.strip())
    if ch.constant is not None and "Constant" in attrs:
        set_attr("Constant", "true" if ch.constant else "false")
    if ch.external_access is not None and "ExternalAccess" in attrs:
        set_attr("ExternalAccess", ch.external_access)

    tag_ind = (line_indent(data, x.node.start) or b"").decode("ascii", "replace")
    unit = doc.style.unit.decode("ascii", "replace")
    kids = [] if x.node.self_closing else x.children()
    c1 = ((line_indent(data, kids[0].node.start) or b"").decode("ascii", "replace") if kids
          else tag_ind + unit)
    c2 = c1 + unit
    cd = doc.style.cdata_indent.decode("ascii", "replace")
    body_p: list[Patch] = []
    desc_lines: list[str] = []  # nuova <Description>: va come primo figlio
    data_lines: list[str] = []  # nuovi <Data>: vanno in fondo

    new_type = (ch.data_type or "").strip()
    if new_type and not is_alias and new_type.lower() != (x.attr("DataType") or "").lower():
        atomic = new_type.upper() in ATOMIC
        set_attr("DataType", new_type.upper() if atomic else new_type)
        rspan = attrs.get("Radix")
        if atomic:
            radix = "Float" if new_type.upper() in ("REAL", "LREAL") else "Decimal"
            if rspan is not None:
                set_attr("Radix", radix)
            else:
                after = attrs.get("Dimensions") or attrs["DataType"]
                attr_p.append(Patch(after[1] + 1, after[1] + 1, f' Radix="{radix}"'.encode(enc)))
        elif rspan is not None:  # strutture: niente Radix
            i = data.rfind(b"Radix", x.node.start, rspan[0])
            attr_p.append(Patch(ws_start(data, i), rspan[1] + 1, b""))
        # i dati iniziali del vecchio tipo non valgono più: si riscrivono (o si lasciano a Studio 5000)
        for c in kids:
            if c.tag in ("Data", "DefaultData"):
                body_p.append(Patch(ws_start(data, c.node.start), c.node.end, b""))
        if "Dimensions" not in attrs:
            for ln in _data_lines(new_type):
                if ln.startswith("<![CDATA["):
                    data_lines.append(cd + ln)
                elif ln.startswith(("<Data ", "</Data>")):
                    data_lines.append(c1 + ln)
                elif ln.startswith("<DataValueMember"):
                    data_lines.append(c2 + unit + ln)
                else:
                    data_lines.append(c2 + ln)

    if ch.description is not None:
        desc = ch.description.strip()
        dx = next((c for c in kids if c.tag == "Description"), None)
        if dx is not None and not desc:
            body_p.append(Patch(ws_start(data, dx.node.start), dx.node.end, b""))
        elif dx is not None:
            locs = dx.all("LocalizedDescription")
            target = next((l for l in locs if l.attr("Lang") == doc.language), locs[0] if locs else dx)
            body_p += text_patches(doc, target, desc)
        elif desc:
            if _uses_localized(doc):
                desc_lines += [c1 + "<Description>", c2 + f'<LocalizedDescription Lang="{_esc(doc.language)}">',
                               cd + _cdata(desc), c2 + "</LocalizedDescription>", c1 + "</Description>"]
            else:
                desc_lines += [c1 + "<Description>", cd + _cdata(desc), c1 + "</Description>"]

    if x.node.self_closing and (desc_lines or data_lines):
        # <Tag .../> diventa un elemento con figli: si riscrive solo questo elemento
        raw = data[x.node.start:x.node.end]
        rel = [Patch(p.start - x.node.start, p.end - x.node.start, p.data) for p in attr_p]
        start = apply_patches(raw, rel)[:-2].rstrip() + b">"
        body = "".join(nl + ln for ln in desc_lines + data_lines) + nl + tag_ind + "</Tag>"
        return [Patch(x.node.start, x.node.end, start + body.encode(enc))]

    patches = attr_p + body_p
    if desc_lines:
        patches.append(Patch(x.node.open_end, x.node.open_end, "".join(nl + ln for ln in desc_lines).encode(enc)))
    if data_lines:
        others = [c for c in kids if c.tag not in ("Data", "DefaultData")]
        anchor = others[-1].node.end if others else x.node.open_end
        patches.append(Patch(anchor, anchor, "".join(nl + ln for ln in data_lines).encode(enc)))
    return patches


# ------------------------------------------------------------------ tag nuovi non ancora salvati

def spec_error(spec: TagSpec, new_name: str, overlay: TagOverlay) -> str | None:
    """Rinomina di un tag nuovo (non ancora nel file)."""
    err = name_error(new_name)
    if err:
        return err
    if new_name.lower() != spec.name.lower() and overlay.has_tag(spec.scope, new_name):
        return tr("Esiste già un tag {name} in {scope}", name=new_name, scope=spec.scope_label)
    return None
