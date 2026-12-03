"""Modifiche chirurgiche: il diff del file deve contenere solo ciò che è cambiato."""

from __future__ import annotations

import pytest

from conftest import ALL_FILES, REAL_FILES, changed_lines, file_id, load
from l5x.document import Document, RoutineKey
from l5x.edit import RungData, current_rungs, diff_opcodes, rll_patches, st_patches
from l5x.errors import ReadOnlyError
from l5x.rawxml import Patch, apply_patches

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")


def _apply_rll(doc, key, rungs):
    new = apply_patches(doc.data, rll_patches(doc, doc.routine(key), rungs))
    return new, Document(new)


def _assert_newlines(doc, new):
    if doc.newline == b"\r\n":
        assert new.count(b"\n") == new.count(b"\r\n"), "LF isolati introdotti"
    else:
        assert b"\r" not in new


@pytest.mark.parametrize("path", ALL_FILES, ids=file_id)
def test_no_changes_no_patches(path):
    doc = Document(path.read_bytes())
    for r in doc.routines:
        if r.read_only_reason:
            continue
        if r.type == "RLL":
            assert rll_patches(doc, r, current_rungs(r)) == []
        else:
            assert st_patches(doc, r, list(r.lines)) == []


def test_modify_rung_text_changes_one_line():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs[1] = RungData("XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,3000,0)];")
    new, d2 = _apply_rll(doc, MAIN, rungs)
    removed, added = changed_lines(doc.data, new)
    assert removed == [b"<![CDATA[XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,5000,0)];]]>\r"]
    assert added == [b"<![CDATA[XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,3000,0)];]]>\r"]
    assert len(new) == len(doc.data)
    assert d2.routine(MAIN).rungs[1].text.endswith("3000,0)];")


def test_modify_comment_multiline():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs[2] = RungData(rungs[2].text, {"": "Controllo livello\nserbatoio principale"})
    new, d2 = _apply_rll(doc, MAIN, rungs)
    removed, added = changed_lines(doc.data, new)
    assert removed == [b"<![CDATA[Controllo livello]]>\r"]
    assert added == [b"<![CDATA[Controllo livello\r", b"serbatoio principale]]>\r"]
    assert d2.routine(MAIN).rungs[2].comment == {"": "Controllo livello\nserbatoio principale"}
    _assert_newlines(doc, new)


def test_add_and_remove_comment():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs[1] = RungData(rungs[1].text, {"": "Nuovo commento"})
    new, d2 = _apply_rll(doc, MAIN, rungs)
    removed, added = changed_lines(doc.data, new)
    assert removed == []
    assert added == [b"<Comment>\r", b"<![CDATA[Nuovo commento]]>\r", b"</Comment>\r"]
    assert d2.routine(MAIN).rungs[1].comment == {"": "Nuovo commento"}

    rungs = current_rungs(doc.routine(MAIN))
    rungs[0] = RungData(rungs[0].text, {})
    new, d2 = _apply_rll(doc, MAIN, rungs)
    removed, added = changed_lines(doc.data, new)
    assert added == []
    assert sorted(removed) == sorted([b"<Comment>\r", b"<![CDATA[Marcia motore principale\r",
                                      b"con autoritenuta]]>\r", b"</Comment>\r"])
    assert d2.routine(MAIN).rungs[0].comment == {}


def test_insert_rung_at_top_renumbers_only():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs.insert(0, RungData("XIC(Start)OTE(Lampada);", {"": "Primo"}))
    patches = rll_patches(doc, doc.routine(MAIN), rungs)
    # un solo inserimento + 8 rinumerazioni (solo il valore dell'attributo Number)
    inserts = [p for p in patches if p.start == p.end]
    renum = [p for p in patches if p.start != p.end]
    assert len(inserts) == 1 and len(renum) == 8
    assert all(p.data.isdigit() and doc.data[p.start:p.end].isdigit() for p in renum)
    new, d2 = _apply_rll(doc, MAIN, rungs)
    removed, added = changed_lines(doc.data, new)
    assert all(l.startswith(b'<Rung Number="') for l in removed)
    r2 = d2.routine(MAIN)
    assert [g.number for g in r2.rungs] == [str(i) for i in range(9)]
    assert r2.rungs[0].text == "XIC(Start)OTE(Lampada);" and r2.rungs[0].comment == {"": "Primo"}
    assert [g.key for g in r2.rungs[1:]] == [g.key for g in doc.routine(MAIN).rungs]
    _assert_newlines(doc, new)


def test_delete_rung():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    del rungs[7]
    new, d2 = _apply_rll(doc, MAIN, rungs)
    removed, added = changed_lines(doc.data, new)
    assert added == []
    assert sorted(removed) == sorted([b'<Rung Number="7" Type="N">\r', b"<Text>\r", b"<![CDATA[NOP();]]>\r",
                                      b"</Text>\r", b"</Rung>\r"])
    assert len(d2.routine(MAIN).rungs) == 7


def test_move_rung_reuses_bytes():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs.append(rungs.pop(0))  # sposta il primo rung (con commento) in fondo
    new, d2 = _apply_rll(doc, MAIN, rungs)
    r2 = d2.routine(MAIN)
    assert [g.key for g in r2.rungs] == [g.key for g in rungs]
    assert [g.number for g in r2.rungs] == [str(i) for i in range(8)]
    _assert_newlines(doc, new)


def test_duplicate_and_swap():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs.insert(3, RungData(rungs[2].text, dict(rungs[2].comment)))
    rungs[0], rungs[1] = rungs[1], rungs[0]
    new, d2 = _apply_rll(doc, MAIN, rungs)
    assert [g.key for g in d2.routine(MAIN).rungs] == [g.key for g in rungs]


def test_cdata_terminator_in_text():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs[3] = RungData(rungs[3].text, {"": "attenzione ]]> qui"})
    new, d2 = _apply_rll(doc, MAIN, rungs)
    assert d2.routine(MAIN).rungs[3].comment == {"": "attenzione ]]> qui"}


def test_empty_routine_insert_and_clear():
    doc = load("controller_full.L5X")
    key = RoutineKey("Program", "Ausiliari", "Vuota")
    new, d2 = _apply_rll(doc, key, [RungData("XIC(a)OTE(b);"), RungData(";")])
    assert [g.text for g in d2.routine(key).rungs] == ["XIC(a)OTE(b);", ";"]
    removed, added = changed_lines(doc.data, new)
    assert removed == []
    _assert_newlines(doc, new)
    # e poi svuotarla di nuovo riporta il file originale
    back = apply_patches(new, rll_patches(d2, d2.routine(key), []))
    assert back == doc.data


def test_self_closing_content_is_expanded():
    data = load("controller_full.L5X").data.replace(
        b"<RLLContent>\r\n</RLLContent>", b"<RLLContent/>")
    doc = Document(data)
    key = RoutineKey("Program", "Ausiliari", "Vuota")
    new, d2 = _apply_rll(doc, key, [RungData("XIC(a)OTE(b);")])
    assert [g.text for g in d2.routine(key).rungs] == ["XIC(a)OTE(b);"]


def test_readonly_routines_refuse_patches():
    doc = load("controller_full.L5X")
    for name in ("InModifica", ):
        with pytest.raises(ReadOnlyError):
            rll_patches(doc, doc.routine(RoutineKey("Program", "Ausiliari", name)), [])
    with pytest.raises(ReadOnlyError):
        st_patches(doc, doc.routine(RoutineKey("Program", "MainProgram", "Regolazione")), [])
    with pytest.raises(ReadOnlyError):
        rll_patches(doc, doc.routine(RoutineKey("Program", "MainProgram", "Sequenza")), [])


def test_indented_aoi_insert_matches_neighbours():
    doc = load("aoi_export.L5X")
    key = RoutineKey("AOI", "Rampa", "Logic")
    rungs = current_rungs(doc.routine(key))
    rungs.insert(1, RungData("XIC(x)OTE(y);", {"": "Commento"}))
    new, d2 = _apply_rll(doc, key, rungs)
    expected = b"\r\n".join([
        b"              </Rung>",
        b'              <Rung Number="1" Type="N">',
        b"                <Comment>",
        b"<![CDATA[Commento]]>",
        b"                </Comment>",
        b"                <Text>",
        b"<![CDATA[XIC(x)OTE(y);]]>",
        b"                </Text>",
        b"              </Rung>",
        b'              <Rung Number="2" Type="N">',
    ])
    assert expected in new
    removed, added = changed_lines(doc.data, new)
    assert all(l.lstrip().startswith(b'<Rung Number="') for l in removed)


def test_rung_export_keeps_use_and_base_number():
    doc = load("rungs_complex.L5X")
    key = RoutineKey("Program", "MainProgram", "Complessa")
    rungs = current_rungs(doc.routine(key))
    rungs.insert(0, RungData("XIC(a)OTE(b);"))
    new, d2 = _apply_rll(doc, key, rungs)
    r2 = d2.routine(key)
    assert r2.rungs[0].number == "10" and r2.rungs[0].use == "Target"
    assert b'<Rung Use="Target" Number="10" Type="N">' in new


def test_localized_comment_edit_one_language():
    doc = load("localized_comments.L5X")
    key = RoutineKey("Program", "Principale", "Main")
    rungs = current_rungs(doc.routine(key))
    rungs[0] = RungData(rungs[0].text, {"it-IT": "Avvio motore principale", "en-US": "Motor start"})
    new, d2 = _apply_rll(doc, key, rungs)
    removed, added = changed_lines(doc.data, new)
    assert removed == [b"<![CDATA[Avvio motore]]>\r"] and added == [b"<![CDATA[Avvio motore principale]]>\r"]
    assert new[:3] == b"\xef\xbb\xbf"
    # aggiunta di una lingua e commento localizzato su un rung che non lo aveva
    rungs = current_rungs(doc.routine(key))
    rungs[1] = RungData(rungs[1].text, {"it-IT": rungs[1].comment["it-IT"], "en-US": "Timed output"})
    rungs[2] = RungData(rungs[2].text, {"it-IT": "Reset timer"})
    new, d2 = _apply_rll(doc, key, rungs)
    r2 = d2.routine(key)
    assert r2.rungs[1].comment == rungs[1].comment and r2.rungs[2].comment == {"it-IT": "Reset timer"}
    removed, added = changed_lines(doc.data, new)
    assert removed == []
    _assert_newlines(doc, new)


def test_st_edit_one_line():
    doc = load("controller_full.L5X")
    key = RoutineKey("Program", "MainProgram", "Sequenza")
    lines = list(doc.routine(key).lines)
    lines[4] = "\t\t\tPasso := 20;"
    new = apply_patches(doc.data, st_patches(doc, doc.routine(key), lines))
    removed, added = changed_lines(doc.data, new)
    assert removed == [b"<![CDATA[\t\t\tPasso := 10;]]>\r"] and added == [b"<![CDATA[\t\t\tPasso := 20;]]>\r"]


def test_st_insert_delete_lines_lf_indented():
    doc = load("st_routine.L5X")
    key = RoutineKey("Program", "MainProgram", "Calcolo")
    lines = list(doc.routine(key).lines)
    lines.insert(4, "")
    lines.insert(5, "Contatore := Contatore + 1; (* nuovo *)")
    del lines[-1]
    new = apply_patches(doc.data, st_patches(doc, doc.routine(key), lines))
    d2 = Document(new)
    assert d2.routine(key).lines == lines
    assert [lx.attr("Number") for lx in d2.routine(key).line_xs] == [str(i) for i in range(len(lines))]
    _assert_newlines(doc, new)
    assert b'                            <Line Number="5">\n<![CDATA[Contatore' in new
    assert d2.routine(key).lines[9] == "\tMsg := 'fine ]]>';"  # CDATA spezzata intatta


def test_st_rejects_newlines_in_line():
    doc = load("st_routine.L5X")
    with pytest.raises(ValueError):
        st_patches(doc, doc.routine(RoutineKey("Program", "MainProgram", "Calcolo")), ["a\nb"])


def test_diff_opcodes_minimal():
    a = list("abcdef")
    b = list("abXcdeYf")
    ops = [o for o in diff_opcodes(a, b) if o[0] != "equal"]
    assert ops == [("insert", 2, 2, 2, 3), ("insert", 5, 5, 6, 7)]
    a = ["x", "", "", "y"]
    b = ["x", "", "", "", "y"]
    assert sum(o[0] != "equal" for o in diff_opcodes(a, b)) == 1


def test_apply_patches_overlap_detected():
    with pytest.raises(ValueError):
        apply_patches(b"0123456789", [Patch(1, 5, b"a"), Patch(3, 6, b"b")])
    assert apply_patches(b"0123", [Patch(2, 2, b"x"), Patch(2, 3, b"")]) == b"01x3"


@pytest.mark.skipif(not REAL_FILES, reason="file reali non presenti")
@pytest.mark.parametrize("path", REAL_FILES, ids=file_id)
def test_real_file_rung_edit_is_local(path):
    doc = Document(path.read_bytes())
    r = next(r for r in doc.routines if r.rungs and r.read_only_reason is None and len(r.rungs) > 3)
    rungs = current_rungs(r)
    rungs[2] = RungData(rungs[2].text.replace(";", "NOP();", 1) if rungs[2].text.endswith(";") else ";",
                        rungs[2].comment)
    new, d2 = _apply_rll(doc, r.key, rungs)
    removed, added = changed_lines(doc.data, new)
    assert len(removed) == 1 and len(added) == 1
    assert new[:3] == doc.data[:3]
    _assert_newlines(doc, new)
