from __future__ import annotations

import pytest

from conftest import ALL_FILES, file_id
from l5x.document import Document
from l5x.rll_parser import (Branch, Instruction, RLLParseError, parse_rung, serialize, validate_rung)


def _all_rungs():
    for p in ALL_FILES:
        doc = Document(p.read_bytes())
        for r, g in doc.iter_rungs():
            yield pytest.param(g.text, id=f"{file_id(p)}:{r.key.label()}#{g.number}")


@pytest.mark.parametrize("text", list(_all_rungs()))
def test_roundtrip_all_fixture_rungs(text):
    assert serialize(parse_rung(text)) == text


EXTRA = [
    ";",
    "  ;  ",
    "XIC(Start)XIO(Stop)[OTE(Motor),TON(T_Ritardo,5000,0)];",
    "[XIC(AUT) ,XIC(MAN) XIC(clock05.Uscita) ]OTE(LMP_MARCIA);",
    "XIC(a) XIC(b)  OTE(c) ;",
    "[];",
    "[,];",
    "[[[XIC(a)]]];",
    "NOP( );",
    "MOV( 1 , Dest );",
    "EQU(Name,'a,b]')OTE(x);",
    'MOV("txt(",x);',
    "XIC(Tag[i,j].Member.5)OTE(Out[1,2,3]);",
    "CPT(Out,ABS(A-B)*2);",
    "CPT(R,Arr[Idx[1]+2,(3*4)]/SIN(X));",
    "GSV(WallClockTime,,LocalDateTime,DataOra[0]);",
    "TND;",
]


@pytest.mark.parametrize("text", EXTRA)
def test_roundtrip_extra(text):
    assert serialize(parse_rung(text)) == text


def test_ast_structure_nested_branches():
    ast = parse_rung("XIC(Auto)[XIC(S[3])[XIO(F.Bit[2]),XIC(O)],XIC(M[i,j].R)]CPT(Out,ABS(A-B)*2);")
    els = ast.series.elements
    assert [type(e).__name__ for e in els] == ["Instruction", "Branch", "Instruction"]
    br: Branch = els[1]
    assert len(br.levels) == 2
    inner = br.levels[0].elements[1]
    assert isinstance(inner, Branch) and len(inner.levels) == 2
    assert br.levels[1].elements[0].operands == ["M[i,j].R"]
    cpt: Instruction = els[2]
    assert cpt.mnemonic == "CPT" and cpt.operands == ["Out", "ABS(A-B)*2"]


def test_empty_levels_and_operands():
    ast = parse_rung("[,XIC(a),]OTE(b);")
    br = ast.series.elements[0]
    assert [len(l.elements) for l in br.levels] == [0, 1, 0]
    g = parse_rung("GSV(WallClockTime,,LocalDateTime,D[0]);").series.elements[0]
    assert g.operands == ["WallClockTime", "", "LocalDateTime", "D[0]"]
    assert parse_rung("NOP();").series.elements[0].operands == []
    assert parse_rung(";").series.elements == []


def test_spaces_are_preserved_in_ast():
    ast = parse_rung("[XIC(a) ,XIC(b) XIC(c) ]OTE(d);")
    lvl0, lvl1 = ast.series.elements[0].levels
    assert lvl0.ws_tail == " " and lvl1.elements[1].ws_before == " "
    assert [i.mnemonic for i in ast.instructions()] == ["XIC", "XIC", "XIC", "OTE"]


@pytest.mark.parametrize("text,msg", [
    ("XIC(a)OTE(b)", "Manca il ';'"),
    ("XIC(a)[OTE(b);", "Ramo non chiuso"),
    ("XIC(a)]OTE(b);", "']' senza"),
    ("XIC(a),OTE(b);", "',' fuori"),
    ("XIC(a;", "Parentesi ')' mancante"),
    ("MOV(a[1,b);", "Manca ']'"),
    ("MOV(a],b);", "']' inatteso"),
    ("XIC(a);OTE(b);", "Testo dopo"),
    ("EQU(a,'abc)OTE(b);", "Stringa non chiusa"),
    ("XIC(a)%;", "Carattere inatteso"),
    ("", "Manca il ';'"),
])
def test_parse_errors(text, msg):
    with pytest.raises(RLLParseError) as ei:
        parse_rung(text)
    assert msg in ei.value.message


def test_validate():
    assert validate_rung("XIC(a)OTE(b);") == []
    d = validate_rung("XIC(a)[OTE(b);")
    assert d[0].level == "errore"
    d = validate_rung("XIC(a)FOO(b);")
    assert d[0].level == "avviso" and "sconosciuta" in d[0].message
    d = validate_rung("TON(T1,100);")
    assert "richiede 3" in d[0].message
    params = {"valvola": ["Cmd_Apri", "FC_Aperta"]}
    look = lambda n: params.get(n.lower())
    assert validate_rung("Valvola(V01,a,b);", look) == []
    assert "richiede 3" in validate_rung("Valvola(V01,a);", look)[0].message
    assert validate_rung("JSR(Sub,0);") == []  # variadico
