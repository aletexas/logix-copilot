"""Modello in sola lettura di un file L5X, con indice dei byte per le modifiche chirurgiche.

Il documento viene letto da bytes già in memoria: questa classe non apre mai file.
lxml valida il file e decodifica gli attributi; il contenuto delle sezioni CDATA
viene letto direttamente dai byte originali (lxml le fonde con gli spazi attorno).
"""

from __future__ import annotations

import codecs
import hashlib
import re
from dataclasses import dataclass, field
from itertools import chain
from typing import Iterator, NamedTuple

from lxml import etree

from i18n import tr

from .errors import L5XError, L5XParseError, XmlIndexError
from .instructions import MAX_SUPPORTED_MAJOR, MIN_SUPPORTED_MAJOR, Dialect, dialect_for, parse_major
from .rawxml import Node, build_index, line_indent
from .rll_parser import RLLParseError, parse_rung
from .values import decorated_tree, walk

LocText = dict  # {lingua: testo}; chiave "" = testo non localizzato

_DECL_ENC = re.compile(rb"""^\s*<\?xml[^>]*?encoding\s*=\s*["']([^"']+)["']""")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _local(tag: str) -> str:
    return tag[tag.rfind("}") + 1:] if tag.startswith("{") else tag.rsplit(":", 1)[-1]


def make_parser() -> etree.XMLParser:
    # Un parser per chiamata: gli oggetti XMLParser non sono thread-safe.
    return etree.XMLParser(strip_cdata=False, remove_blank_text=False, resolve_entities=False,
                           huge_tree=True, no_network=True, load_dtd=False)


def primary_text(t: LocText | None, lang: str | None = None) -> str:
    if not t:
        return ""
    if lang and lang in t:
        return t[lang]
    if "" in t:
        return t[""]
    return next(iter(t.values()))


def norm_nl(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n")


def loc_key(t: LocText | None) -> tuple:
    return tuple(sorted((k, norm_nl(v)) for k, v in (t or {}).items()))


class RoutineKey(NamedTuple):
    kind: str  # "Program", "AOI" oppure "" (routine fuori da programmi/AOI)
    owner: str
    name: str

    def label(self) -> str:
        return f"{self.owner}/{self.name}" if self.owner else self.name


class XNode:
    """Coppia elemento lxml + Node con le posizioni in byte."""

    __slots__ = ("doc", "el", "node")

    def __init__(self, doc: "Document", el, node: Node):
        self.doc = doc
        self.el = el
        self.node = node

    @property
    def tag(self) -> str:
        return _local(self.el.tag)

    def attr(self, name: str, default=None):
        return self.el.get(name, default)

    def children(self) -> list["XNode"]:
        els = [c for c in self.el if isinstance(c.tag, str)]
        nodes = self.node.children
        if len(els) != len(nodes):
            raise XmlIndexError(f"Indice incoerente sotto <{self.tag}>")
        out = []
        for e, n in zip(els, nodes):
            if _local(e.tag) != _local(n.tag):
                raise XmlIndexError(f"Indice incoerente: <{e.tag}> / <{n.tag}>")
            out.append(XNode(self.doc, e, n))
        return out

    def child(self, tag: str) -> "XNode | None":
        for c in self.children():
            if c.tag == tag:
                return c
        return None

    def all(self, tag: str) -> list["XNode"]:
        return [c for c in self.children() if c.tag == tag]

    def text(self, strip: bool = True) -> str:
        """Testo dell'elemento: CDATA lette dai byte originali, altrimenti testo lxml."""
        n = self.node
        if n.cdata:
            data = self.doc.data
            return self.doc.decode(b"".join(data[s:e] for _, s, e in n.cdata))
        t = self.el.text or ""
        return t.strip() if strip else t

    def raw(self) -> bytes:
        return self.doc.data[self.node.start:self.node.end]


def loc_text(x: XNode | None, loc_tag: str) -> LocText:
    """Legge Description/Comment, sia in forma semplice sia localizzata."""
    if x is None:
        return {}
    locs = x.all(loc_tag)
    if locs:
        return {l.attr("Lang", ""): l.text() for l in locs}
    return {"": x.text()}


def effective_use(el) -> str | None:
    for a in chain([el], el.iterancestors()):
        u = a.get("Use")
        if u:
            return u
    return None


# ------------------------------------------------------------------ modello

@dataclass
class Rung:
    index: int
    number: str
    type: str
    text: str
    comment: LocText
    use: str | None
    x: XNode

    @property
    def key(self) -> tuple:
        return (norm_nl(self.text), loc_key(self.comment))

    @property
    def pending(self) -> bool:
        return self.type != "N"


@dataclass
class Routine:
    key: RoutineKey
    type: str
    use: str | None
    x: XNode
    protected: bool = False
    description: LocText = field(default_factory=dict)
    content: XNode | None = None  # RLLContent / STContent
    rungs: list[Rung] | None = None
    lines: list[str] | None = None
    line_xs: list[XNode] | None = None
    sha256: str = ""

    @property
    def name(self) -> str:
        return self.key.name

    @property
    def pending_edits(self) -> bool:
        return bool(self.rungs) and any(r.pending for r in self.rungs)

    @property
    def is_context(self) -> bool:
        if self.use != "Context":
            return False
        return not any(r.use == "Target" for r in (self.rungs or []))

    @property
    def read_only_reason(self) -> str | None:
        if self.protected:
            return tr("Routine protetta")
        if self.type not in ("RLL", "ST"):
            return tr("Routine {type} non supportata in questa versione", type=self.type or "?")
        if self.pending_edits:
            return tr("Contiene modifiche online in sospeso")
        if self.is_context:
            return tr("Elemento di contesto (non esportato come target)")
        return None


@dataclass
class Tag:
    name: str
    data_type: str
    scope: tuple[str, str]  # ("Controller", "") / ("Program", nome) / ("AOI", nome)
    tag_type: str = "Base"
    alias_for: str | None = None
    dimensions: str | None = None
    radix: str | None = None
    constant: bool = False
    external_access: str | None = None
    usage: str | None = None  # parametri AOI: Input / Output / InOut
    required: bool = False
    visible: bool = True
    kind: str = "Tag"  # Tag / Parameter / LocalTag
    description: LocText = field(default_factory=dict)
    member_comments: dict[str, LocText] = field(default_factory=dict)
    initial_value: str | None = None
    use: str | None = None
    data_el: object = field(default=None, repr=False, compare=False)  # <Data Format="Decorated"> (lxml)

    def member_comment(self, operand: str) -> str | None:
        want = operand.strip().lower()
        for k, v in self.member_comments.items():
            if k.lower() == want:
                return primary_text(v)
        return None


@dataclass
class Member:
    name: str
    data_type: str
    dimension: str = "0"
    hidden: bool = False
    description: LocText = field(default_factory=dict)


@dataclass
class DataType:
    name: str
    family: str | None
    class_: str | None
    description: LocText
    members: list[Member]
    use: str | None = None

    def member(self, name: str) -> Member | None:
        n = name.lower()
        return next((m for m in self.members if m.name.lower() == n), None)


@dataclass
class Program:
    name: str
    use: str | None
    main_routine: str | None
    description: LocText = field(default_factory=dict)
    tags: list[Tag] = field(default_factory=list)
    routines: list[Routine] = field(default_factory=list)
    class_: str | None = None  # Standard / Safety
    fault_routine: str | None = None

    def ordered_routines(self) -> list[Routine]:
        """Routine principale per prima, poi le altre in ordine alfabetico (come Studio 5000)."""
        main = [r for r in self.routines if r.name == self.main_routine]
        rest = sorted((r for r in self.routines if r.name != self.main_routine), key=lambda r: r.name.lower())
        return main + rest


@dataclass
class Task:
    name: str
    type: str  # CONTINUOUS / PERIODIC / EVENT
    rate: str | None
    priority: str | None
    watchdog: str | None
    programs: list[str]
    inhibited: bool = False
    class_: str | None = None
    description: LocText = field(default_factory=dict)
    use: str | None = None


@dataclass
class Port:
    id: str
    type: str
    address: str | None
    upstream: bool


@dataclass
class Module:
    name: str
    catalog: str
    vendor: str | None
    parent: str
    parent_port: str
    inhibited: bool
    ports: list[Port]
    description: LocText
    use: str | None
    x: XNode

    @property
    def upstream_port(self) -> Port | None:
        return next((p for p in self.ports if p.upstream), None)

    @property
    def address(self) -> str | None:
        up = self.upstream_port
        return up.address if up else None


@dataclass
class AOI:
    name: str
    use: str | None
    revision: str | None
    description: LocText = field(default_factory=dict)
    protected: bool = False
    parameters: list[Tag] = field(default_factory=list)
    local_tags: list[Tag] = field(default_factory=list)
    routines: list[Routine] = field(default_factory=list)

    def ordered_routines(self) -> list[Routine]:
        """Logic per prima, poi le altre in ordine alfabetico."""
        first = [r for r in self.routines if r.name == "Logic"]
        rest = sorted((r for r in self.routines if r.name != "Logic"), key=lambda r: r.name.lower())
        return first + rest

    def call_params(self) -> list[Tag]:
        """Parametri che compaiono negli operandi della chiamata ladder (dopo l'istanza)."""
        return [p for p in self.parameters
                if p.required and p.name not in ("EnableIn", "EnableOut")]


@dataclass
class Style:
    newline: bytes
    unit: bytes  # unità di indentazione ("" per i file piatti di Studio 5000)
    cdata_indent: bytes


@dataclass
class _Ctx:
    program: Program | None = None
    aoi: AOI | None = None


_SKIP = {"Trends", "DataLogs", "QuickWatchLists", "EthernetPorts", "CST",
         "WallClockTime", "TimeSynchronize", "RedundancyInfo", "Security", "SafetyInfo",
         "ParameterConnections", "Data", "DefaultData"}

_OP_BASE = re.compile(r"\s*(?:Program:([A-Za-z_]\w*)\.)?([A-Za-z_]\w*(?::\w+)*)")


class Document:
    """Documento L5X caricato da bytes. Solleva L5XParseError/L5XError se non valido."""

    def __init__(self, data: bytes, path: str | None = None):
        if not data or not data.strip():
            raise L5XParseError(tr("File vuoto"))
        self.data = data
        self.path = path
        self.sha256 = sha256(data)
        self.has_bom = data.startswith(codecs.BOM_UTF8)
        m = _DECL_ENC.match(data[3:] if self.has_bom else data)
        self.encoding = (m.group(1).decode("ascii", "replace") if m else "utf-8")
        try:
            codec = codecs.lookup(self.encoding)
        except LookupError as e:
            raise L5XError(tr("Codifica non supportata: {enc}", enc=self.encoding)) from e
        if codec.name.startswith(("utf-16", "utf-32")):
            raise L5XError(tr("Codifica non supportata: {enc}", enc=self.encoding))
        self.encoding = codec.name

        try:
            self.root_el = etree.fromstring(data, make_parser())
        except etree.XMLSyntaxError as e:
            line, col = (e.position if getattr(e, "position", None) else (None, None))
            raise L5XParseError(tr("XML non valido: {msg}", msg=e.msg), line, col) from e
        try:
            self.index = build_index(data)
        except XmlIndexError as e:
            raise L5XParseError(tr("Struttura XML non riconosciuta: {err}", err=e)) from e
        self.root = XNode(self, self.root_el, self.index)
        if self.root.tag != "RSLogix5000Content":
            raise L5XError(tr("Non è un file L5X (radice <{tag}>)", tag=self.root.tag))

        self.newline = b"\r\n" if b"\r\n" in data else b"\n"
        self.style = self._detect_style()
        a = self.root_el.attrib
        self.root_attrs = dict(a)
        self.target_type = a.get("TargetType", "")
        self.target_name = a.get("TargetName", "")
        self.contains_context = a.get("ContainsContext", "false").lower() == "true"
        self.software_revision = a.get("SoftwareRevision", "")
        self.software_major: int | None = parse_major(self.software_revision)
        self.dialect: Dialect = dialect_for(self.software_major)
        self._mismatches: dict[str, int] | None = None
        self.language = a.get("CurrentLanguage")

        self.controller_name: str | None = None
        self.controller_description: LocText = {}
        self.controller_attrs: dict[str, str] = {}
        self.programs: list[Program] = []
        self.tasks: list[Task] = []
        self.modules: list[Module] = []
        self.aois: list[AOI] = []
        self.controller_tags: list[Tag] = []
        self.datatypes: list[DataType] = []
        self.routines: list[Routine] = []
        self._routine_by_key: dict[RoutineKey, Routine] = {}
        self._tags_by_scope: dict[tuple[str, str], dict[str, Tag]] = {}
        try:
            for c in self.root.children():
                if c.tag == "Controller":
                    self.controller_name = c.attr("Name")
                    self.controller_attrs = dict(c.el.attrib)
                    self.controller_description = loc_text(c.child("Description"), "LocalizedDescription")
            self._walk(self.root, _Ctx())
        except XmlIndexError as e:
            raise L5XParseError(tr("Struttura XML non riconosciuta: {err}", err=e)) from e
        self._aoi_by_name = {a.name.lower(): a for a in self.aois}
        self._dt_by_name = {d.name.lower(): d for d in self.datatypes}

    # ------------------------------------------------------------ utilità testo
    def decode(self, b: bytes) -> str:
        return norm_nl(b.decode(self.encoding))

    def encode_text(self, s: str) -> bytes:
        """Testo per una sezione CDATA: fine riga del file, codifica del file."""
        s = norm_nl(s).replace("\n", self.newline.decode("ascii"))
        try:
            return s.encode(self.encoding)
        except UnicodeEncodeError as e:
            raise L5XError(tr("Carattere non rappresentabile nella codifica {enc}: {err}", enc=self.encoding, err=e)) from e

    def _detect_style(self) -> Style:
        data, root = self.data, self.index
        unit = b""
        ri = line_indent(data, root.start)
        if ri is not None and root.children:
            ci = line_indent(data, root.children[0].start)
            if ci is not None and ci.startswith(ri):
                unit = ci[len(ri):]
        cd = data.find(b"<![CDATA[")
        cdi = (line_indent(data, cd) or b"") if cd >= 0 else b""
        return Style(self.newline, unit, cdi)

    # ------------------------------------------------------------ costruzione modello
    def _scope(self, ctx: _Ctx) -> tuple[str, str]:
        if ctx.aoi:
            return ("AOI", ctx.aoi.name)
        if ctx.program:
            return ("Program", ctx.program.name)
        return ("Controller", "")

    def _walk(self, x: XNode, ctx: _Ctx) -> None:
        for c in x.children():
            t = c.tag
            if t in _SKIP:
                continue
            if t == "Modules":
                for m in c.all("Module"):
                    self._add_module(m)
            elif t == "Tasks":
                for k in c.all("Task"):
                    sp = k.child("ScheduledPrograms")
                    progs = [s.attr("Name", "") for s in sp.all("ScheduledProgram")] if sp is not None else []
                    self.tasks.append(Task(k.attr("Name", ""), k.attr("Type", ""), k.attr("Rate"),
                                           k.attr("Priority"), k.attr("Watchdog"), progs,
                                           k.attr("InhibitTask", "false").lower() == "true", k.attr("Class"),
                                           loc_text(k.child("Description"), "LocalizedDescription"),
                                           effective_use(k.el)))
            elif t == "Program":
                p = Program(c.attr("Name", ""), effective_use(c.el), c.attr("MainRoutineName"),
                            loc_text(c.child("Description"), "LocalizedDescription"), class_=c.attr("Class"),
                            fault_routine=c.attr("FaultRoutineName"))
                self.programs.append(p)
                self._walk(c, _Ctx(program=p))
            elif t == "AddOnInstructionDefinition":
                a = self._new_aoi(c, protected=False)
                self._walk(c, _Ctx(aoi=a))
            elif t == "EncodedData":
                et = c.attr("EncodedType", "")
                if et == "AddOnInstructionDefinition":
                    a = self._new_aoi(c, protected=True)
                    self._walk(c, _Ctx(aoi=a))  # i parametri restano in chiaro
                elif et == "Routine":
                    self._add_routine(c, ctx, protected=True)
            elif t == "Routine":
                self._add_routine(c, ctx)
            elif t == "Tag":
                self._add_tag(c, ctx, "Tag")
            elif t in ("Parameter", "LocalTag") and ctx.aoi is not None:
                self._add_tag(c, ctx, t)
            elif t == "DataType":
                self._add_datatype(c)
            elif t in ("Description", "Comments", "RevisionNote", "AdditionalHelpText"):
                continue
            else:
                self._walk(c, ctx)

    def _add_module(self, m: XNode) -> None:
        ports = []
        ps = m.child("Ports")
        for p in (ps.all("Port") if ps is not None else []):
            ports.append(Port(p.attr("Id", ""), p.attr("Type", ""), p.attr("Address"),
                              p.attr("Upstream", "false").lower() == "true"))
        self.modules.append(Module(
            m.attr("Name", ""), m.attr("CatalogNumber", ""), m.attr("Vendor"), m.attr("ParentModule", ""),
            m.attr("ParentModPortId", ""), m.attr("Inhibited", "false").lower() == "true", ports,
            loc_text(m.child("Description"), "LocalizedDescription"), effective_use(m.el), m))

    def _new_aoi(self, c: XNode, protected: bool) -> AOI:
        a = AOI(c.attr("Name", ""), effective_use(c.el), c.attr("Revision"),
                loc_text(c.child("Description"), "LocalizedDescription"), protected)
        self.aois.append(a)
        return a

    def _add_tag(self, c: XNode, ctx: _Ctx, kind: str) -> None:
        scope = self._scope(ctx)
        tag = Tag(
            name=c.attr("Name", ""), data_type=c.attr("DataType", ""), scope=scope,
            tag_type=c.attr("TagType", "Base"), alias_for=c.attr("AliasFor"),
            dimensions=c.attr("Dimensions"), radix=c.attr("Radix"),
            constant=c.attr("Constant", "false").lower() == "true",
            external_access=c.attr("ExternalAccess"), usage=c.attr("Usage"),
            required=c.attr("Required", "false").lower() == "true",
            visible=c.attr("Visible", "true").lower() == "true", kind=kind,
            use=effective_use(c.el),
        )
        for ch in c.children():
            if ch.tag == "Description":
                tag.description = loc_text(ch, "LocalizedDescription")
            elif ch.tag == "Comments":
                for cm in ch.all("Comment"):
                    tag.member_comments[cm.attr("Operand", "")] = loc_text(cm, "LocalizedComment")
            elif ch.tag in ("Data", "DefaultData"):
                # il formato Decorated è più leggibile e ha la precedenza su L5K
                fmt = ch.attr("Format")
                if fmt == "Decorated":
                    tag.data_el = ch.el
                    dv = ch.child("DataValue")
                    if dv is not None:
                        tag.initial_value = dv.attr("Value")
                elif fmt == "L5K" and tag.initial_value is None:
                    v = ch.text()
                    if v and len(v) <= 200:
                        tag.initial_value = v
        if ctx.aoi is not None:
            (ctx.aoi.parameters if kind == "Parameter" else ctx.aoi.local_tags).append(tag)
        elif ctx.program is not None:
            ctx.program.tags.append(tag)
        else:
            self.controller_tags.append(tag)
        self._tags_by_scope.setdefault(scope, {})[tag.name.lower()] = tag

    def _add_datatype(self, c: XNode) -> None:
        members = []
        ms = c.child("Members")
        for m in (ms.all("Member") if ms is not None else []):
            members.append(Member(m.attr("Name", ""), m.attr("DataType", ""), m.attr("Dimension", "0"),
                                  m.attr("Hidden", "false").lower() == "true",
                                  loc_text(m.child("Description"), "LocalizedDescription")))
        self.datatypes.append(DataType(c.attr("Name", ""), c.attr("Family"), c.attr("Class"),
                                       loc_text(c.child("Description"), "LocalizedDescription"),
                                       members, effective_use(c.el)))

    def _add_routine(self, c: XNode, ctx: _Ctx, protected: bool = False) -> None:
        if ctx.program is not None:
            key = RoutineKey("Program", ctx.program.name, c.attr("Name", ""))
        elif ctx.aoi is not None:
            key = RoutineKey("AOI", ctx.aoi.name, c.attr("Name", ""))
        else:
            key = RoutineKey("", "", c.attr("Name", ""))
        rtype = c.attr("Type", "")
        if not rtype and not protected:
            # Negli export di rung la routine di contesto può non avere l'attributo Type.
            kids = {k.tag for k in c.children()}
            rtype = next((t for t, tag in (("RLL", "RLLContent"), ("ST", "STContent"), ("FBD", "FBDContent"),
                                           ("SFC", "SFCContent")) if tag in kids), "")
        r = Routine(key=key, type=rtype, use=effective_use(c.el), x=c,
                    protected=protected, sha256=sha256(c.raw()))
        if not protected:
            r.description = loc_text(c.child("Description"), "LocalizedDescription")
            if c.child("EncodedData") is not None:
                r.protected = True
            elif r.type == "RLL":
                r.content = c.child("RLLContent")
                r.rungs = []
                for i, rx in enumerate(r.content.all("Rung") if r.content is not None else []):
                    tx = rx.child("Text")
                    r.rungs.append(Rung(
                        index=i, number=rx.attr("Number", ""), type=rx.attr("Type", "N"),
                        text=tx.text() if tx is not None else "",
                        comment=loc_text(rx.child("Comment"), "LocalizedComment"),
                        use=effective_use(rx.el), x=rx))
            elif r.type == "ST":
                r.content = c.child("STContent")
                r.line_xs = r.content.all("Line") if r.content is not None else []
                r.lines = [lx.text(strip=False) for lx in r.line_xs]
        self.routines.append(r)
        self._routine_by_key[key] = r
        if ctx.program is not None:
            ctx.program.routines.append(r)
        elif ctx.aoi is not None:
            ctx.aoi.routines.append(r)

    # ------------------------------------------------------------ interrogazioni
    def routine(self, key: RoutineKey) -> Routine | None:
        return self._routine_by_key.get(tuple(key) if not isinstance(key, RoutineKey) else key)

    def aoi(self, name: str) -> AOI | None:
        return self._aoi_by_name.get(name.lower())

    def datatype(self, name: str) -> DataType | None:
        return self._dt_by_name.get(name.lower())

    def aoi_call_params(self, name: str) -> list[str] | None:
        a = self.aoi(name)
        return [p.name for p in a.call_params()] if a else None

    def tags_in_scope(self, scope: tuple[str, str]) -> dict[str, Tag]:
        return self._tags_by_scope.get(scope, {})

    def find_tag(self, name: str, key: RoutineKey | None = None) -> Tag | None:
        scopes = []
        if key is not None and key.kind in ("Program", "AOI"):
            scopes.append((key.kind, key.owner))
        scopes.append(("Controller", ""))
        for s in scopes:
            t = self.tags_in_scope(s).get(name.lower())
            if t:
                return t
        return None

    def resolve_operand(self, operand: str, key: RoutineKey | None = None) -> tuple[Tag | None, str]:
        """Tag di base di un operando e resto (".PRE", "[3].5"...): (None, "") se non è un tag noto."""
        m = _OP_BASE.match(operand or "")
        if not m:
            return None, ""
        prog, base = m.group(1), m.group(2)
        tag = self.tags_in_scope(("Program", prog)).get(base.lower()) if prog else self.find_tag(base, key)
        return tag, operand[m.end():]

    def describe_tag(self, tag: Tag, rest: str = "", description: LocText | None = None) -> str | None:
        """Descrizione di tag+resto: commento del membro, descrizione UDT/AOI o del tag."""
        rest = rest.strip()
        if rest:
            mc = tag.member_comment(rest)
            if mc:
                return mc
            mm = re.match(r"\.([A-Za-z_]\w*)$", rest)
            if mm:
                dt = self.datatype(tag.data_type)
                if dt and (mem := dt.member(mm.group(1))) and mem.description:
                    return primary_text(mem.description, self.language)
                a = self.aoi(tag.data_type)
                if a:
                    p = next((p for p in a.parameters if p.name.lower() == mm.group(1).lower()), None)
                    if p and p.description:
                        return primary_text(p.description, self.language)
        desc = tag.description if description is None else description
        return primary_text(desc, self.language) or None

    def lookup_description(self, operand: str, key: RoutineKey | None = None) -> str | None:
        """Descrizione di un operando: commento del membro, descrizione UDT/AOI o del tag."""
        tag, rest = self.resolve_operand(operand, key)
        return self.describe_tag(tag, rest) if tag is not None else None

    def value_of(self, operand: str, key: RoutineKey | None = None, _depth: int = 0) -> str | None:
        """Valore salvato nel file per un operando (es. "T1.PRE", "Bits[3].5"), oppure None."""
        tag, rest = self.resolve_operand(operand, key)
        if tag is None:
            return None
        if tag.tag_type == "Alias" and tag.alias_for:
            return self.value_of(tag.alias_for + rest, key, _depth + 1) if _depth < 5 else None
        return self.tag_value(tag, rest)

    def tag_value(self, tag: Tag, rest: str = "") -> str | None:
        """Valore salvato nel file per tag+resto (senza seguire gli alias)."""
        cache = self.__dict__.setdefault("_values", {})
        tid = id(tag)
        if tid not in cache:
            cache[tid] = decorated_tree(tag.data_el)
        tree = cache[tid]
        if not rest.strip():
            return tree if isinstance(tree, str) else None
        return walk(tree, rest)

    def alias_target(self, operand: str, key: RoutineKey | None = None) -> str | None:
        """Indirizzo reale di un operando che usa un alias (es. "AZ3_T" -> "QE_Tank:17:O.Ch0Data")."""
        tag, rest = self.resolve_operand(operand, key)
        if tag is None or tag.tag_type != "Alias" or not tag.alias_for:
            return None
        return tag.alias_for + rest.strip()

    @property
    def export_date(self) -> str:
        return self.root_attrs.get("ExportDate", "")

    # ------------------------------------------------------------ versione di Logix Designer
    @property
    def version_supported(self) -> bool:
        return self.dialect.supported

    @property
    def version_problem(self) -> str | None:
        """Perché il file non si può modificare a causa della versione (None = versione supportata)."""
        m = self.software_major
        if m is None:
            if not self.software_revision.strip():
                return tr("Versione di Logix Designer non indicata nel file (manca SoftwareRevision)")
            return tr("Versione di Logix Designer non riconosciuta ({rev})", rev=self.software_revision.strip())
        if m > MAX_SUPPORTED_MAJOR:
            return tr("Versione {m} di Logix Designer non ancora supportata (massimo {max})",
                      m=m, max=MAX_SUPPORTED_MAJOR)
        if m < MIN_SUPPORTED_MAJOR:
            return tr("Versione {m} di Logix Designer troppo vecchia (minimo {min})", m=m, min=MIN_SUPPORTED_MAJOR)
        return None

    def dialect_mismatches(self) -> dict[str, int]:
        """Istruzioni dei rung RLL scritte con i nomi dell'altro dialetto rispetto alla versione dichiarata.

        {nome: quante volte}, in ordine alfabetico; es. {"MOV": 12} in un file v38. Le AOI del file
        non contano mai (una AOI può chiamarsi LIMIT o EQ). Vuoto se la versione non è indicata.
        Calcolato alla prima chiamata e poi tenuto (il documento non cambia).
        """
        if self._mismatches is None:
            self._mismatches = self._find_mismatches()
        return dict(self._mismatches)

    def _find_mismatches(self) -> dict[str, int]:
        if self.software_major is None:
            return {}
        foreign = [mn for mn in self.dialect.foreign_mnemonics() if self.aoi(mn) is None]
        if not foreign:
            return {}
        # filtro veloce sul testo, poi conferma col parser (gli operandi come CPT(x,SQR(y)) non contano)
        quick = re.compile(r"(?<![\w.:])(?:" + "|".join(foreign) + r")\s*\(", re.IGNORECASE)
        wanted = set(foreign)
        counts: dict[str, int] = {}
        for _r, g in self.iter_rungs():
            if not quick.search(g.text):
                continue
            try:
                ast = parse_rung(g.text)
            except RLLParseError:
                continue
            for ins in ast.instructions():
                mn = ins.mnemonic.upper()
                if mn in wanted:
                    counts[mn] = counts.get(mn, 0) + 1
        return dict(sorted(counts.items()))

    def dialect_warning(self) -> str | None:
        """Frase per l'utente se il contenuto contraddice la versione dichiarata, altrimenti None."""
        mm = self.dialect_mismatches()
        if not mm:
            return None
        found = ", ".join(f"{k} ({v})" for k, v in mm.items())
        if self.dialect.uses_iec:
            return tr("Il file dichiara Logix Designer v{major} ma contiene istruzioni con i nomi classici: {found}",
                      major=self.software_major, found=found)
        return tr("Il file dichiara Logix Designer v{major} ma contiene istruzioni con i nomi IEC: {found}",
                  major=self.software_major, found=found)

    def iter_rungs(self) -> Iterator[tuple[Routine, Rung]]:
        for r in self.routines:
            for g in r.rungs or []:
                yield r, g
