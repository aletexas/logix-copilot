from __future__ import annotations

import pytest

from conftest import ALL_FILES, file_id, load
from l5x.document import Document, RoutineKey, primary_text
from l5x.errors import L5XError, L5XParseError


@pytest.mark.parametrize("path", ALL_FILES, ids=file_id)
def test_every_file_loads(path):
    doc = Document(path.read_bytes(), str(path))
    assert doc.routines, "nessuna routine trovata"


def test_controller_full_structure():
    doc = load("controller_full.L5X")
    assert doc.target_type == "Controller"
    assert doc.controller_name == "Impianto_Demo"
    assert [p.name for p in doc.programs] == ["MainProgram", "Ausiliari"]
    assert [a.name for a in doc.aois] == ["Valvola"]
    assert {t.name for t in doc.controller_tags} >= {"Start", "Stop", "Motor", "T_Ritardo", "Pompa1"}
    assert doc.datatypes[0].name == "UDT_Pompa"
    assert doc.newline == b"\r\n" and not doc.has_bom

    main = doc.routine(RoutineKey("Program", "MainProgram", "MainRoutine"))
    assert main.type == "RLL" and len(main.rungs) == 8
    assert main.rungs[0].comment == {"": "Marcia motore principale\ncon autoritenuta"}
    assert main.rungs[0].text == "[XIC(Start) ,XIC(Motor) ]XIO(Stop)OTE(Motor);"
    assert main.read_only_reason is None

    seq = doc.routine(RoutineKey("Program", "MainProgram", "Sequenza"))
    assert seq.type == "ST" and seq.lines[6] == "" and seq.lines[2] == "\t0: (* Attesa avvio *)"

    aoi_logic = doc.routine(RoutineKey("AOI", "Valvola", "Logic"))
    assert len(aoi_logic.rungs) == 3


def test_readonly_routines():
    doc = load("controller_full.L5X")
    r = lambda p, n: doc.routine(RoutineKey("Program", p, n))
    assert "FBD" in r("MainProgram", "Regolazione").read_only_reason
    assert "SFC" in r("MainProgram", "Fasi").read_only_reason
    seg = r("MainProgram", "Segreta")
    assert seg.protected and seg.read_only_reason == "Routine protetta"
    pend = r("Ausiliari", "InModifica")
    assert pend.pending_edits and "sospeso" in pend.read_only_reason
    assert [g.type for g in pend.rungs] == ["N", "R", "I"]
    vuota = r("Ausiliari", "Vuota")
    assert vuota.rungs == [] and vuota.read_only_reason is None


def test_descriptions_and_member_comments():
    doc = load("controller_full.L5X")
    key = RoutineKey("Program", "MainProgram", "MainRoutine")
    assert doc.lookup_description("Start", key) == "Pulsante di marcia"
    assert doc.lookup_description("T_Ritardo.DN", key) == "Ritardo scaduto"
    assert doc.lookup_description("T_Ritardo.EN", key) == "Ritardo accensione lampada"
    assert doc.lookup_description("Pompa1.Speed", key) == "Velocità in rpm"  # descrizione del membro UDT
    assert doc.lookup_description("V01.Uscita", key) == "Uscita elettrovalvola"  # parametro AOI
    assert doc.lookup_description("Passo", key) == "Passo della sequenza"  # tag di programma
    assert doc.lookup_description("DataOra[0]", key) == "Anno"
    assert doc.lookup_description("Inesistente", key) is None
    lvl = next(t for t in doc.controller_tags if t.name == "Livello")
    assert primary_text(lvl.description) == "Livello serbatoio [%]"
    assert lvl.initial_value == "0.0"
    assert doc.controller_description == {"": "Controller dimostrativo per L5X Copilot & test"}


def test_aoi_call_params_and_protected_aoi():
    doc = load("controller_full.L5X")
    assert doc.aoi_call_params("valvola") == ["Cmd_Apri", "FC_Aperta"]
    doc2 = load("aoi_export.L5X")
    prot = doc2.aoi("Protetta")
    assert prot.protected and [p.name for p in prot.call_params()] == ["Ingresso"]
    rampa = doc2.aoi("Rampa")
    assert rampa.use == "Target" and not rampa.protected
    assert [r.name for r in rampa.routines] == ["Logic", "Prescan", "EnableInFalse"]
    assert doc2.style.unit == b"  "


def test_partial_exports_and_context():
    prog = load("program_export.L5X")
    assert prog.has_bom and prog.target_type == "Program" and prog.contains_context
    main = prog.routine(RoutineKey("Program", "Nastro", "Main"))
    assert main.use == "Target" and main.read_only_reason is None
    assert prog.programs[0].use == "Target"
    assert prog.controller_tags[0].use == "Context"

    rc = load("routine_context.L5X")
    allarmi = rc.routine(RoutineKey("Program", "MainProgram", "Allarmi"))
    assert allarmi.use == "Target" and allarmi.description == {"": "Gestione allarmi"}
    assert rc.lookup_description("Allarmi_Parola[0].1", allarmi.key) == "A002: Livello minimo"
    alias = next(t for t in rc.controller_tags if t.name == "Reset")
    assert alias.tag_type == "Alias" and alias.alias_for == "Local:1:I.Data.3"

    rungs = load("rungs_complex.L5X")
    r = rungs.routine(RoutineKey("Program", "MainProgram", "Complessa"))
    assert r.use == "Context" and not r.is_context  # i rung sono Use="Target"
    assert r.rungs[0].number == "10" and r.rungs[0].use == "Target"


def test_localized_comments():
    doc = load("localized_comments.L5X")
    assert doc.language == "it-IT"
    r = doc.routine(RoutineKey("Program", "Principale", "Main"))
    assert r.rungs[0].comment == {"it-IT": "Avvio motore", "en-US": "Motor start"}
    assert r.rungs[1].comment == {"it-IT": "Uscita temporizzata\nseconda riga del commento"}
    assert r.rungs[2].comment == {}
    assert doc.lookup_description("PB_Start", r.key) == "Pulsante avvio"
    assert doc.lookup_description("Timer_1.DN", r.key) == "Tempo scaduto"
    assert r.description == {"it-IT": "Routine principale"}


def test_st_fixture_cdata_split_and_lf():
    doc = load("st_routine.L5X")
    assert doc.newline == b"\n" and doc.style.unit == b"    "
    r = doc.routine(RoutineKey("Program", "MainProgram", "Calcolo"))
    assert len(r.lines) == 16
    assert r.lines[7] == "\tMsg := 'fine ]]>';"  # CDATA spezzata in due sezioni
    assert r.lines[3] == "" and r.lines[15] == ""


@pytest.mark.parametrize("cut", [0.1, 0.5, 0.9, 0.999])
def test_truncated_file_raises_parse_error(cut):
    data = load("controller_full.L5X").data
    with pytest.raises(L5XParseError):
        Document(data[: int(len(data) * cut)])


@pytest.mark.parametrize("data", [b"", b"   \r\n", b"\x00\x01garbage", b"<a><b></a>", b"<?xml version='1.0'?><root/>"])
def test_bad_files_raise_l5x_error(data):
    with pytest.raises(L5XError):
        Document(data)
