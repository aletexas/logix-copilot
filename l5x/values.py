"""Valori dei tag salvati nel file L5X (dati "Decorated" dell'export), senza connessione al PLC.

Sono una fotografia: i valori che i tag avevano quando il progetto è stato
esportato. Servono a mostrare nella ladder lo stato dei bit (contatti e bobine)
e i valori degli operandi nei box (preset e accumulo dei timer, ecc.).

Forme gestite nel formato Decorated:
    <DataValue Value="..."/>                               tag atomico
    <Structure> DataValueMember / StructureMember / ArrayMember </Structure>
    <Array> <Element Index="[i]" Value="..."/> oppure con <Structure> dentro </Array>
Operandi: Tag, Tag.Membro, Tag[3], Tag[1,2], Tag.5 (bit di un intero),
Program:Prog.Tag, alias (risolti verso il tag di base).
"""

from __future__ import annotations

import re

_STEP = re.compile(r"\s*(?:\.\s*([A-Za-z_]\w*)|\.\s*(\d+)|\[([^\[\]]+)\])")


def parse_int(s: str | None) -> int | None:
    """Intero nel formato di Logix: 123, -4, 16#00ff, 2#1010_0000, 8#17."""
    if s is None:
        return None
    t = s.strip().replace("_", "")
    sign = -1 if t.startswith("-") else 1
    t = t.lstrip("+-")
    try:
        if "#" in t:
            base, digits = t.split("#", 1)
            return sign * int(digits, int(base))
        return sign * int(t)
    except ValueError:
        return None


def _local(el) -> str:
    t = el.tag
    return t[t.rfind("}") + 1:] if isinstance(t, str) else ""


def _text_value(el) -> str | None:
    v = el.get("Value")
    if v is not None:
        return v
    t = (el.text or "").strip()
    return t or None


def _members(el) -> dict:
    out: dict = {}
    for ch in el:
        tag = _local(ch)
        name = (ch.get("Name") or "").lower()
        if tag == "DataValueMember":
            out[name] = _text_value(ch)
        elif tag == "StructureMember":
            out[name] = _members(ch)
        elif tag == "ArrayMember":
            out[name] = _elements(ch)
    return out


def _norm_index(idx: str) -> str:
    return "[" + ",".join(p.strip() for p in idx.strip().strip("[]").split(",")) + "]"


def _elements(el) -> dict:
    out: dict = {}
    for e in el:
        if _local(e) != "Element":
            continue
        key = _norm_index(e.get("Index", ""))
        inner = next((c for c in e if _local(c) in ("Structure", "StructureMember")), None)
        out[key] = _members(inner) if inner is not None else _text_value(e)
    return out


def decorated_tree(data_el):
    """Valore di un elemento <Data Format="Decorated"> (o DefaultData): stringa, dict o None."""
    if data_el is None:
        return None
    for ch in data_el:
        tag = _local(ch)
        if tag == "DataValue":
            return _text_value(ch)
        if tag == "Structure":
            return _members(ch)
        if tag == "Array":
            return _elements(ch)
    return None


def walk(value, rest: str) -> str | None:
    """Segue `.Membro`, `[i]`, `.bit` a partire da un valore già decodificato."""
    pos = 0
    rest = rest.strip()
    while pos < len(rest):
        m = _STEP.match(rest, pos)
        if not m:
            return None
        member, bit, index = m.groups()
        pos = m.end()
        if member is not None:
            if not isinstance(value, dict):
                return None
            value = value.get(member.lower())
        elif bit is not None:
            if isinstance(value, dict):
                # un membro che è un numero (raro) oppure un bit di un intero
                if bit in value:
                    value = value[bit]
                    continue
                return None
            n = parse_int(value)
            if n is None:
                return None
            value = str((n >> int(bit)) & 1)
        else:
            parts = [p.strip() for p in index.split(",")]
            if not all(re.fullmatch(r"-?\d+", p) for p in parts):
                return None  # indice calcolato (es. Tab[i]): non risolvibile staticamente
            if not isinstance(value, dict):
                return None
            value = value.get("[" + ",".join(str(int(p)) for p in parts) + "]")
        if value is None:
            return None
    return value if isinstance(value, str) else None


def as_bool(v: str | None) -> bool | None:
    if v is None:
        return None
    n = parse_int(v)
    if n is not None:
        return n != 0
    try:
        return float(v) != 0.0
    except ValueError:
        return None
