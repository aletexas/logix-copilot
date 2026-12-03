"""Nomi delle istruzioni secondo la versione di Logix Designer (v36: 16 istruzioni con i nomi IEC)."""

from __future__ import annotations

import pytest

from conftest import FIXTURES, REAL_FILES, file_id, load
from l5x import rung_edit
from l5x.document import Document, RoutineKey
from l5x.edit import RungData
from l5x.errors import ReadOnlyError, SaveError
from l5x.instructions import (CATALOG, IEC_FROM_MAJOR, LEGACY_NAMES, MAX_SUPPORTED_MAJOR, MIN_SUPPORTED_MAJOR,
                              RENAMES, Dialect, dialect_for, lookup, parse_major)
from l5x.rll_parser import DIALECT_KIND, Diagnostic, validate_rung
from l5x.tag_edit import TagSpec
from sync.session import Session

PAIRS = [("MOV", "MOVE"), ("EQU", "EQ"), ("NEQ", "NE"), ("GRT", "GT"), ("GEQ", "GE"), ("LES", "LT"),
         ("LEQ", "LE"), ("LIM", "LIMIT"), ("SQR", "SQRT"), ("TRN", "TRUNC"), ("XPY", "EXPT"), ("ACS", "ACOS"),
         ("ASN", "ASIN"), ("ATN", "ATAN"), ("TOD", "TO_BCD"), ("FRD", "BCD_TO")]

V38 = dialect_for(38)
V33 = dialect_for(33)


# ------------------------------------------------------------------ catalogo e costanti

def test_renames_are_the_16_pairs():
    assert RENAMES == dict(PAIRS)
    assert LEGACY_NAMES == {new: old for old, new in PAIRS}
    assert (IEC_FROM_MAJOR, MIN_SUPPORTED_MAJOR, MAX_SUPPORTED_MAJOR) == (36, 20, 38)


@pytest.mark.parametrize("old,new", PAIRS)
def test_catalog_has_both_spellings_identical(old, new):
    a, b = CATALOG[old], CATALOG[new]
    assert (a.mnemonic, b.mnemonic) == (old, new)
    assert (a.kind, a.params, a.outputs, a.variadic, a.title) == (b.kind, b.params, b.outputs, b.variadic, b.title)
    assert lookup(old.lower()) is a and lookup(new.lower()) is b


@pytest.mark.parametrize("old,new", PAIRS)
def test_spelling_both_directions(old, new):
    for mn in (old, new, old.lower(), new.lower()):
        assert V38.spelling(mn) == new
        assert V33.spelling(mn) == old
    assert V38.wrong_spelling(old) == new and V38.wrong_spelling(new) is None
    assert V33.wrong_spelling(new) == old and V33.wrong_spelling(old) is None
    assert V38.wrong_spelling(old.lower()) == new


def test_other_names_unchanged():
    assert V38.spelling("ton") == "TON" and V33.spelling("XIC") == "XIC"
    assert V38.spelling("MyAoi") == "MYAOI"
    assert V38.wrong_spelling("TON") is None and V33.wrong_spelling("Valvola") is None


@pytest.mark.parametrize("text,major", [
    ("38.00", 38), ("33.01", 33), ("35", 35), (" 36.00 ", 36), ("v33.00", 33), ("V38.00", 38), ("20.04.00", 20),
    ("", None), ("   ", None), (None, None), ("abc", None), ("38abc", None), ("3 8", None), (".38", None),
])
def test_parse_major(text, major):
    assert parse_major(text) == major


@pytest.mark.parametrize("major,iec,supported", [
    (19, False, False), (20, False, True), (33, False, True), (35, False, True), (36, True, True),
    (38, True, True), (39, True, False), (None, True, False),
])
def test_dialect_for(major, iec, supported):
    d = dialect_for(major)
    assert isinstance(d, Dialect) and d.major == major
    assert d.uses_iec is iec and d.supported is supported
    assert ("IEC" in d.label) is iec and ("classici" in d.label) is (not iec)
    if major is not None:
        assert d.label.startswith(f"v{major} ")
    assert dialect_for(major) == d  # immutabile e confrontabile


def test_labels():
    assert V38.label == "v38 (nomi IEC)"
    assert V33.label == "v33 (nomi classici)"
    assert dialect_for(None).label == "versione sconosciuta (nomi IEC)"


def test_mnemonics_exclude_other_spelling():
    iec, legacy = V38.mnemonics(), V33.mnemonics()
    assert iec == sorted(iec) and legacy == sorted(legacy)
    for old, new in PAIRS:
        assert new in iec and old not in iec
        assert old in legacy and new not in legacy
    assert set(iec) | set(legacy) == set(CATALOG)
    assert len(iec) == len(legacy) == len(CATALOG) - 16
    assert "TON" in iec and "TON" in legacy
    iec.append("X")  # copia: non tocca la cache
    assert "X" not in V38.mnemonics()
    assert V38.foreign_mnemonics() == sorted(RENAMES) and V33.foreign_mnemonics() == sorted(LEGACY_NAMES)


# ------------------------------------------------------------------ validazione dei rung

RUNG = "XIC(a)[MOV(x,y),EQU(a,b)OTE(c)];"


def test_validate_without_dialect_unchanged():
    assert validate_rung(RUNG) == []
    assert validate_rung("MOVE(1,x);") == []
    assert validate_rung("Foo(1);") == [Diagnostic("avviso", "Istruzione sconosciuta: Foo", 0)]


def test_validate_with_dialect():
    diags = validate_rung(RUNG, None, V38)
    assert [(d.level, d.kind, d.suggestion, d.pos) for d in diags] == [
        ("avviso", DIALECT_KIND, "MOVE", 7), ("avviso", DIALECT_KIND, "EQ", 16)]
    assert diags[0].message == "MOV non esiste in Logix Designer v38: usa MOVE"
    assert validate_rung(RUNG, None, V33) == []
    d33 = validate_rung("MOVE(1,x)LIMIT(0,v,9)OTE(z);", None, V33)
    assert [(d.kind, d.suggestion) for d in d33] == [(DIALECT_KIND, "MOV"), (DIALECT_KIND, "LIM")]
    assert d33[0].message == "MOVE non esiste in Logix Designer v33: usa MOV"
    # gli altri avvisi restano generici e il numero di operandi si controlla comunque
    mixed = validate_rung("MOV(x);Foo", None, V38)
    assert [d.level for d in mixed] == ["errore"]
    mixed = validate_rung("mov(x)Foo(1);", None, V38)
    assert [(d.kind, d.suggestion) for d in mixed] == [(DIALECT_KIND, "MOVE"), ("", None), ("", None)]
    assert "richiede 2 operandi" in mixed[1].message and "sconosciuta" in mixed[2].message
    assert "dialetto" not in [d.kind for d in validate_rung("MOVE(1,x)SQRT(a,b);", None, V38)]


def test_validate_unknown_version_uses_iec():
    diags = validate_rung("MOV(1,x);", None, dialect_for(None))
    assert diags[0].suggestion == "MOVE" and "questa versione di Logix Designer" in diags[0].message


def test_validate_aoi_named_like_an_instruction():
    aois = {"LIMIT": ["In", "Out"], "EQ": []}
    params = aois.get
    # in un file v33 LIMIT ed EQ sono AOI del file: nessun avviso di dialetto, operandi contati sulla AOI
    assert validate_rung("LIMIT(inst,a,b)EQ(i2);", params, V33) == []
    diags = validate_rung("LIMIT(inst,a);", params, V33)
    assert [d.kind for d in diags] == [""] and "AOI LIMIT richiede 3 operandi" in diags[0].message
    assert [d.kind for d in validate_rung("LIMIT(inst,a);", params, V38)] == [""]  # istruzione: 3 operandi
    assert "EQ richiede 2 operandi" in validate_rung("EQ(i2);", params, V38)[0].message
    # senza dialetto resta come prima: il catalogo ha la precedenza
    assert validate_rung("LIMIT(0,v,9);", params) == []
    # in v38 sono istruzioni normali
    assert validate_rung("LIMIT(0,v,9);", params, V38) == []


# ------------------------------------------------------------------ template

def test_template_with_dialect():
    assert rung_edit.template("MOV") == "MOV(?,?)"  # come prima
    assert rung_edit.template("MOVE") == "MOVE(?,?)"
    assert rung_edit.template("MOV", dialect=V38) == "MOVE(?,?)"
    assert rung_edit.template("mov", dialect=V38) == "MOVE(?,?)"
    assert rung_edit.template("MOVE", dialect=V33) == "MOV(?,?)"
    assert rung_edit.template("LIMIT", dialect=V33) == "LIM(?,?,?)"
    assert rung_edit.template("FRD", dialect=V38) == "BCD_TO(?,?)"
    assert rung_edit.template("MOVE", dialect=V38) == "MOVE(?,?)"
    assert rung_edit.template("ton", dialect=V38) == "ton(?,?,?)"
    assert rung_edit.template("Ramo", dialect=V38) == "[,]"
    assert rung_edit.template("JSR", dialect=V33) == "JSR(?,0)"
    # una AOI del file con il nome dell'altro dialetto resta la AOI
    assert rung_edit.template("LIMIT", ["In"], dialect=V33) == "LIMIT(?,?)"


# ------------------------------------------------------------------ documento

def test_document_fields_v38():
    doc = load("program_export.L5X")
    assert doc.software_revision == "38.00" and doc.software_major == 38
    assert doc.dialect == V38 and doc.dialect.uses_iec
    assert doc.version_supported is True and doc.version_problem is None


def test_document_fields_v33():
    doc = load("controller_full.L5X")
    assert doc.software_revision == "33.01" and doc.software_major == 33
    assert doc.dialect == V33 and not doc.dialect.uses_iec
    assert doc.version_supported is True and doc.version_problem is None
    assert doc.dialect_mismatches() == {} and doc.dialect_warning() is None


def _l5x(revision: str | None, rungs: list[str], aoi: str | None = None) -> bytes:
    rev = f' SoftwareRevision="{revision}"' if revision is not None else ""
    aois = ""
    if aoi:
        aois = (f'<AddOnInstructionDefinitions><AddOnInstructionDefinition Name="{aoi}" Revision="1.0">'
                '<Parameters><Parameter Name="EnableIn" DataType="BOOL" Usage="Input" Required="false"/>'
                '</Parameters></AddOnInstructionDefinition></AddOnInstructionDefinitions>\n')
    body = "".join(f'<Rung Number="{i}" Type="N">\n<Text>\n<![CDATA[{t}]]>\n</Text>\n</Rung>\n'
                   for i, t in enumerate(rungs))
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<RSLogix5000Content SchemaRevision="1.0"{rev} TargetName="Prova" TargetType="Controller">\n'
            f'<Controller Name="Prova">\n{aois}<Programs>\n<Program Name="MainProgram">\n<Routines>\n'
            f'<Routine Name="MainRoutine" Type="RLL">\n<RLLContent>\n{body}</RLLContent>\n</Routine>\n'
            f'</Routines>\n</Program>\n</Programs>\n</Controller>\n</RSLogix5000Content>\n').encode()


def test_mismatches_in_v38_file():
    doc = Document(_l5x("38.00", ["XIC(a)MOV(1,x);", "[EQU(a,b),MOVE(1,y)]MOV(2,z);",
                                  "CPT(r,SQR(q))OTE(MOV_ok);", "Program:MOV(1);", "rotto(;"]))
    assert doc.dialect_mismatches() == {"EQU": 1, "MOV": 2}
    assert list(doc.dialect_mismatches()) == ["EQU", "MOV"]
    doc.dialect_mismatches()["X"] = 1  # copia
    assert "X" not in doc.dialect_mismatches()
    w = doc.dialect_warning()
    assert w == "Il file dichiara Logix Designer v38 ma contiene istruzioni con i nomi classici: EQU (1), MOV (2)"


def test_mismatches_in_v35_file():
    doc = Document(_l5x("35.00", ["MOVE(1,x)MOV(2,y);", "LIMIT(0,v,9)GT(a,b);"]))
    assert doc.dialect.label == "v35 (nomi classici)"
    assert doc.dialect_mismatches() == {"GT": 1, "LIMIT": 1, "MOVE": 1}
    assert "nomi IEC" in doc.dialect_warning()


def test_mismatches_ignore_aoi_of_the_file():
    doc = Document(_l5x("35.00", ["LIMIT(inst)MOVE(1,x);"], aoi="LIMIT"))
    assert doc.aoi("LIMIT") is not None
    assert doc.dialect_mismatches() == {"MOVE": 1}


def test_mismatches_none_when_version_missing():
    doc = Document(_l5x(None, ["MOV(1,x);"]))
    assert doc.dialect_mismatches() == {} and doc.dialect_warning() is None


@pytest.mark.parametrize("revision,problem", [
    ("39.00", "Versione 39 di Logix Designer non ancora supportata (massimo 38)"),
    ("19.11", "Versione 19 di Logix Designer troppo vecchia (minimo 20)"),
    (None, "Versione di Logix Designer non indicata nel file (manca SoftwareRevision)"),
    ("", "Versione di Logix Designer non indicata nel file (manca SoftwareRevision)"),
    ("boh", "Versione di Logix Designer non riconosciuta (boh)"),
])
def test_unsupported_version_opens_read_only(revision, problem):
    doc = Document(_l5x(revision, ["MOVE(1,x);"]))  # nessuna eccezione
    assert doc.version_supported is False
    assert doc.version_problem == problem
    assert doc.routine(RoutineKey("Program", "MainProgram", "MainRoutine")).rungs[0].text == "MOVE(1,x);"


@pytest.mark.parametrize("p", REAL_FILES, ids=file_id)
def test_real_files_consistent(p):
    doc = Document(p.read_bytes(), str(p))
    assert doc.version_supported and doc.version_problem is None
    assert doc.dialect_mismatches() == {}


# ------------------------------------------------------------------ sessione

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")


def test_session_read_only(tmp_path):
    f = tmp_path / "v39.L5X"
    f.write_bytes(_l5x("39.00", ["MOVE(1,x);"]))
    s = Session(str(f), backup=False)
    assert s.read_only_reason is None  # nessun documento caricato
    s.load()
    assert s.read_only_reason == "Versione 39 di Logix Designer non ancora supportata (massimo 38)"
    with pytest.raises(ReadOnlyError, match="sola lettura"):
        s.set_rungs(MAIN, [RungData("XIC(a)OTE(b);", {})])
    with pytest.raises(ReadOnlyError):
        s.add_tag(TagSpec("Nuovo", "BOOL"))
    with pytest.raises(ReadOnlyError):
        s.edit_tag(("Controller", ""), "x", description="d", dry_run=True)
    assert not s.has_changes


def test_session_set_lines_read_only(tmp_path):
    f = tmp_path / "st39.L5X"
    f.write_bytes((FIXTURES / "st_routine.L5X").read_bytes().replace(b'SoftwareRevision="38.00"',
                                                                         b'SoftwareRevision="39.00"'))
    s = Session(str(f), backup=False)
    s.load()
    key = RoutineKey("Program", "MainProgram", "Calcolo")
    assert s.doc.routine(key).type == "ST" and s.read_only_reason
    with pytest.raises(ReadOnlyError, match="sola lettura"):
        s.set_lines(key, ["x := 1;"])
    assert not s.has_changes


def test_session_writable_then_disk_becomes_unsupported(tmp_path):
    f = tmp_path / "v38.L5X"
    f.write_bytes(_l5x("38.00", ["MOVE(1,x);"]))
    s = Session(str(f), backup=False)
    s.load()
    assert s.read_only_reason is None
    s.set_rungs(MAIN, [RungData("MOVE(2,x);", {})])
    f.write_bytes(_l5x("39.00", ["MOVE(1,x);"]))  # riscritto da una versione più nuova
    before = f.read_bytes()
    with pytest.raises(SaveError, match="sola lettura"):
        s.save()
    assert f.read_bytes() == before and s.has_changes


# ------------------------------------------------------------------ AOI con il nome di un'istruzione rinominata
def test_operand_labels_and_template_prefer_the_file_aoi():
    # senza AOI: il catalogo (ATAN ha 2 operandi, LIMIT 3)
    assert rung_edit.template("ATAN", None, V38) == "ATAN(?,?)"
    assert rung_edit.operand_labels("ATAN", 2) == list(CATALOG["ATAN"].params)
    # con una AOI omonima (un solo parametro): vince la AOI, in ogni dialetto
    for dia in (None, V38, V33):
        assert rung_edit.template("ATAN", ["a"], dia) == "ATAN(?,?)"
        assert rung_edit.template("LIMIT", ["a"], dia) == "LIMIT(?,?)"
        assert rung_edit.template("LIM", ["a", "b"], dia) == "LIM(?,?,?)"
    assert rung_edit.operand_labels("LIMIT", 2, ["Alto"]) == ["LIMIT", "Alto"]
    assert rung_edit.operand_labels("ATN", 3, ["x", "y"]) == ["ATN", "x", "y"]
    # gli altri nomi del catalogo non cambiano precedenza
    assert rung_edit.template("TON", ["a"], V38) == "TON(?,?,?)"
    assert rung_edit.operand_labels("TON", 3, ["a"]) == list(CATALOG["TON"].params)
