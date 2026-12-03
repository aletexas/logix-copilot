"""Creazione di tag nuovi (controller o programma) con inserimento chirurgico nel file L5X.

Il tag viene aggiunto in fondo al contenitore <Tags> giusto, con la stessa
formattazione dei tag vicini; il resto del file non cambia.

Per i tipi atomici, TIMER e COUNTER si scrivono anche i dati iniziali (formati
L5K e Decorated, come negli export di Studio 5000). Per array, UDT, AOI e
stringhe i dati si omettono: all'importazione Studio 5000 li inizializza a zero.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from i18n import tr

from .document import Document, XNode
from .errors import L5XError
from .rawxml import Patch, line_indent, ws_before

ATOMIC = {"BOOL", "SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT", "REAL", "LREAL"}
COMMON_TYPES = ["BOOL", "SINT", "INT", "DINT", "LINT", "REAL", "LREAL", "TIMER", "COUNTER", "STRING", "CONTROL"]

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")


@dataclass
class TagSpec:
    name: str
    data_type: str
    scope_kind: str = "Controller"  # "Controller" | "Program"
    scope_owner: str = ""  # nome del programma
    description: str = ""
    dimensions: int = 0  # 0 = scalare
    by_claude: bool = False  # proposto da Claude (solo per l'evidenziazione nell'app)

    @property
    def scope(self) -> tuple[str, str]:
        return (self.scope_kind, self.scope_owner if self.scope_kind == "Program" else "")

    @property
    def scope_label(self) -> str:
        return "Controller" if self.scope_kind != "Program" else tr("Programma {name}", name=self.scope_owner)


def name_error(name: str) -> str | None:
    """Regole dei nomi Logix: lettera o _ iniziale, solo lettere, cifre e _, al massimo 40 caratteri."""
    if not name:
        return tr("Il nome è vuoto")
    if not _NAME.match(name):
        return tr("Il nome può contenere solo lettere, cifre e _, deve iniziare con una lettera o _ e avere al massimo 40 caratteri")
    if "__" in name:
        return tr("Il nome non può contenere due _ consecutivi")
    if name.endswith("_"):
        return tr("Il nome non può finire con _")
    return None


def validate(doc: Document, spec: TagSpec, pending: list[TagSpec] = ()) -> str | None:
    err = name_error(spec.name)
    if err:
        return err
    if not spec.data_type.strip():
        return tr("Indica il tipo di dato")
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_:]*$", spec.data_type.strip()):
        return tr("Tipo di dato non valido")
    if spec.scope_kind == "Program" and not any(p.name == spec.scope_owner for p in doc.programs):
        return tr("Programma inesistente: {name}", name=spec.scope_owner)
    if doc.tags_in_scope(spec.scope).get(spec.name.lower()) is not None:
        return tr("Esiste già un tag {name} in {scope}", name=spec.name, scope=spec.scope_label)
    for p in pending:
        if p.scope == spec.scope and p.name.lower() == spec.name.lower():
            return tr("Il tag {name} è già in attesa di essere salvato", name=spec.name)
    return None


# ------------------------------------------------------------------ XML del tag

def _cdata(text: str) -> str:
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def _esc(v: str) -> str:
    return v.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


def _data_lines(dt: str) -> list[str]:
    """Dati iniziali (righe) per i tipi noti; lista vuota se si lasciano a Studio 5000."""
    u = dt.upper()
    if u in ATOMIC:
        real = u in ("REAL", "LREAL")
        l5k = "0.00000000e+000" if real else "0"
        radix, value = ("Float", "0.0") if real else ("Decimal", "0")
        return ['<Data Format="L5K">', _cdata(l5k), "</Data>",
                '<Data Format="Decorated">',
                f'<DataValue DataType="{u}" Radix="{radix}" Value="{value}"/>', "</Data>"]
    members = {"TIMER": [("PRE", "DINT"), ("ACC", "DINT"), ("EN", "BOOL"), ("TT", "BOOL"), ("DN", "BOOL")],
               "COUNTER": [("PRE", "DINT"), ("ACC", "DINT"), ("CU", "BOOL"), ("CD", "BOOL"), ("DN", "BOOL"),
                           ("OV", "BOOL"), ("UN", "BOOL")]}.get(u)
    if members is None:
        return []
    out = ['<Data Format="L5K">', _cdata("[0,0,0]"), "</Data>", '<Data Format="Decorated">',
           f'<Structure DataType="{u}">']
    for name, mdt in members:
        radix = ' Radix="Decimal"' if mdt == "DINT" else ""
        out.append(f'<DataValueMember Name="{name}" DataType="{mdt}"{radix} Value="0"/>')
    out += ["</Structure>", "</Data>"]
    return out


def _uses_localized(doc: Document) -> bool:
    tags = list(doc.controller_tags) + [t for p in doc.programs for t in p.tags]
    return bool(doc.language) and any(k for t in tags for k in t.description)


def tag_xml(doc: Document, spec: TagSpec, indent: str, unit: str) -> str:
    """XML del tag con righe separate da "\\n" (il chiamante usa il fine riga del file)."""
    dt = spec.data_type.strip()
    atomic = dt.upper() in ATOMIC
    attrs = [("Name", spec.name), ("TagType", "Base"), ("DataType", dt.upper() if atomic else dt)]
    if spec.dimensions:
        attrs.append(("Dimensions", str(spec.dimensions)))
    if atomic:
        attrs.append(("Radix", "Float" if dt.upper() in ("REAL", "LREAL") else "Decimal"))
    attrs += [("Constant", "false"), ("ExternalAccess", "Read/Write")]
    c1 = indent + unit
    c2 = c1 + unit
    cd = doc.style.cdata_indent.decode("ascii", "replace")
    lines = [indent + "<Tag " + " ".join(f'{k}="{_esc(v)}"' for k, v in attrs) + ">"]
    desc = spec.description.strip()
    if desc:
        if _uses_localized(doc):
            lines += [c1 + "<Description>", c2 + f'<LocalizedDescription Lang="{_esc(doc.language)}">',
                      cd + _cdata(desc), c2 + "</LocalizedDescription>", c1 + "</Description>"]
        else:
            lines += [c1 + "<Description>", cd + _cdata(desc), c1 + "</Description>"]
    if not spec.dimensions:
        for ln in _data_lines(dt):
            if ln.startswith("<![CDATA["):
                lines.append(cd + ln)
            elif ln.startswith(("<Data ", "</Data>")):
                lines.append(c1 + ln)
            elif ln.startswith(("<DataValueMember",)):
                lines.append(c2 + unit + ln)
            else:
                lines.append(c2 + ln)
    if len(lines) == 1:  # niente descrizione né dati: elemento vuoto
        return lines[0][:-1] + "/>"
    lines.append(indent + "</Tag>")
    return "\n".join(lines)


def _tags_container(doc: Document, spec: TagSpec) -> XNode:
    def find(x: XNode, tag: str):
        return next((c for c in x.children() if c.tag == tag), None)

    ctrl = find(doc.root, "Controller")
    if ctrl is None:
        raise L5XError(tr("Nel file non c'è il Controller"))
    if spec.scope_kind == "Program":
        progs = find(ctrl, "Programs")
        prog = next((p for p in (progs.children() if progs is not None else [])
                     if p.tag == "Program" and p.attr("Name") == spec.scope_owner), None)
        if prog is None:
            raise L5XError(tr("Programma inesistente: {name}", name=spec.scope_owner))
        tags = find(prog, "Tags")
    else:
        tags = find(ctrl, "Tags")
    if tags is None:
        raise L5XError(tr("Nel file manca l'elenco dei tag di {scope}: non posso aggiungerne", scope=spec.scope_label))
    return tags


def tag_patches(doc: Document, spec: TagSpec) -> list[Patch]:
    """Patch che aggiungono il tag in fondo al suo contenitore <Tags>."""
    data = doc.data
    nl = doc.newline
    unit = doc.style.unit.decode("ascii", "replace")
    tags = _tags_container(doc, spec)
    existing = [c for c in tags.children() if c.tag == "Tag"]
    cind = (line_indent(data, tags.node.start) or b"").decode("ascii", "replace")
    if existing:
        sep = ws_before(data, existing[-1].node.start)
        ind = (line_indent(data, existing[-1].node.start) or b"").decode("ascii", "replace")
        anchor = existing[-1].node.end
    else:
        ind = cind + unit
        sep = nl + ind.encode("ascii")
        anchor = tags.node.open_end
    xml = tag_xml(doc, spec, ind, unit)
    body = xml[len(ind):]  # il separatore porta già l'indentazione della prima riga
    payload = sep + body.replace("\n", nl.decode("ascii")).encode(doc.encoding)
    if tags.node.self_closing:
        st = data[tags.node.start:tags.node.open_end][:-2].rstrip() + b">"
        close = nl + cind.encode("ascii") + b"</Tags>"
        return [Patch(tags.node.start, tags.node.end, st + payload + close)]
    return [Patch(anchor, anchor, payload)]
