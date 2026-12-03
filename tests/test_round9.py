"""Modifica dei tag: nome (con i riferimenti), descrizione, tipo, alias, costante, accesso esterno."""

from __future__ import annotations

import pytest

from conftest import FIXTURES, changed_lines, load
from l5x.document import Document, RoutineKey
from l5x.errors import L5XError
from l5x.fileio import read_bytes
from l5x.rawxml import apply_patches
from l5x.tag_change import TagChange, rename_in_st, rename_in_text, tag_change_patches
from l5x.tag_edit import TagSpec
from sync.session import SaveStatus, Session

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")
AUX = RoutineKey("Program", "Ausiliari", "Main")
CTRL = ("Controller", "")

ALIAS = (b'<Tag Name="Motor_Al" TagType="Alias" AliasFor="Motor" Radix="Decimal" '
         b'ExternalAccess="Read/Write"/>\r\n</Tags>\r\n<Programs>')


def _with_alias(tmp_path) -> str:
    data = (FIXTURES / "controller_full.L5X").read_bytes()
    assert data.count(b"</Tags>\r\n<Programs>") == 1
    data = data.replace(b"</Tags>\r\n<Programs>", ALIAS)
    data = data.replace(b"<![CDATA[XIC(Motor)OTE(Lampada);]]>", b"<![CDATA[XIC(Motor_Al.0)OTE(Lampada);]]>")
    p = tmp_path / "alias.L5X"
    p.write_bytes(data)
    return str(p)


def _session(path: str) -> Session:
    s = Session(path, backup=False)
    s.load()
    return s


# ------------------------------------------------------------------ testo dei riferimenti

def test_rename_in_rung_text():
    t = "XIC(Motor)XIO(Motor.DN)OTE(Motor_2)MOV(Motor[1],X.Motor)OTE(Program:P.Motor)OTE(motor);"
    assert rename_in_text(t, "Motor", "Mot") == \
        "XIC(Mot)XIO(Mot.DN)OTE(Motor_2)MOV(Mot[1],X.Motor)OTE(Program:P.Motor)OTE(Mot);"
    # tag di programma: anche la forma "Program:P.Tag", solo quella se plain=False
    assert rename_in_text(t, "Motor", "Mot", plain=False, program="P") == \
        "XIC(Motor)XIO(Motor.DN)OTE(Motor_2)MOV(Motor[1],X.Motor)OTE(Program:P.Mot)OTE(motor);"


def test_rename_in_st_skips_comments_and_strings():
    lines = ["Passo := Passo + 1; // Passo successivo",
             "(* Passo iniziale",
             "   ancora Passo *) IF Passo > 3 THEN",
             "Msg := 'Passo'; /* Passo */ X := Passo;"]
    assert rename_in_st(lines, "Passo", "Step") == [
        "Step := Step + 1; // Passo successivo",
        "(* Passo iniziale",
        "   ancora Passo *) IF Step > 3 THEN",
        "Msg := 'Passo'; /* Passo */ X := Step;"]


# ------------------------------------------------------------------ patch sul file

def test_patches_rename_and_description_are_surgical():
    doc = load("controller_full.L5X")
    new = apply_patches(doc.data, tag_change_patches(doc, TagChange("Controller", "", "Motor", new_name="Motore",
                                                                    description="Contattore")))
    removed, added = changed_lines(doc.data, new)
    assert removed == [b'<Tag Name="Motor" TagType="Base" DataType="BOOL" Radix="Decimal" Constant="false" '
                       b'ExternalAccess="Read/Write">\r', b"<![CDATA[Contattore motore principale]]>\r"]
    assert added == [b'<Tag Name="Motore" TagType="Base" DataType="BOOL" Radix="Decimal" Constant="false" '
                     b'ExternalAccess="Read/Write">\r', b"<![CDATA[Contattore]]>\r"]
    d2 = Document(new)
    assert d2.find_tag("Motore").description == {"": "Contattore"}


def test_patches_add_and_remove_description():
    doc = load("controller_full.L5X")
    new = apply_patches(doc.data, tag_change_patches(doc, TagChange("Controller", "", "Lampada",
                                                                    description="Spia")))
    removed, added = changed_lines(doc.data, new)
    assert removed == [] and added == [b"<Description>\r", b"<![CDATA[Spia]]>\r", b"</Description>\r"]
    assert Document(new).find_tag("Lampada").description == {"": "Spia"}
    new = apply_patches(doc.data, tag_change_patches(doc, TagChange("Controller", "", "Start", description="")))
    removed, added = changed_lines(doc.data, new)
    assert added == [] and removed == [b"<Description>\r", b"<![CDATA[Pulsante di marcia]]>\r", b"</Description>\r"]
    assert Document(new).find_tag("Start").description == {}


def test_patches_localized_description_and_type_change():
    doc = load("localized_comments.L5X")
    new = apply_patches(doc.data, tag_change_patches(doc, TagChange("Controller", "", "PB_Start",
                                                                    description="Marcia linea")))
    d2 = Document(new)
    desc = d2.find_tag("PB_Start").description
    assert desc["it-IT"] == "Marcia linea" and desc["en-US"] == doc.find_tag("PB_Start").description["en-US"]
    assert len(changed_lines(doc.data, new)[1]) == 1


def test_patches_type_change_rewrites_initial_data():
    doc = load("controller_full.L5X")
    ch = TagChange("Controller", "", "Setpoint", data_type="TIMER", constant=True, external_access="Read Only")
    new = apply_patches(doc.data, tag_change_patches(doc, ch))
    d2 = Document(new)
    t = d2.find_tag("Setpoint")
    assert (t.data_type, t.radix, t.constant, t.external_access) == ("TIMER", None, True, "Read Only")
    assert d2.value_of("Setpoint.PRE") == "0"
    ch = TagChange("Controller", "", "Lampada", data_type="real")
    d3 = Document(apply_patches(doc.data, tag_change_patches(doc, ch)))
    t = d3.find_tag("Lampada")
    assert (t.data_type, t.radix, d3.value_of("Lampada")) == ("REAL", "Float", "0.0")
    assert b"\r\n" in d3.data and b"\n" not in d3.data.replace(b"\r\n", b"")


def test_patches_on_self_closing_alias(tmp_path):
    doc = Document(read_bytes(_with_alias(tmp_path)))
    ch = TagChange("Controller", "", "Motor_Al", alias_for="Lampada", description="Alias di prova")
    new = apply_patches(doc.data, tag_change_patches(doc, ch))
    t = Document(new).find_tag("Motor_Al")
    assert t.alias_for == "Lampada" and t.description == {"": "Alias di prova"}
    assert b'AliasFor="Lampada" Radix="Decimal" ExternalAccess="Read/Write">\r\n<Description>' in new


# ------------------------------------------------------------------ sessione

def test_session_rename_updates_references_and_saves(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = _session(path)
    plan = s.edit_tag(CTRL, "Motor", new_name="Motore", description="Contattore")
    assert plan.count == 2 and set(plan.routines) == {MAIN, AUX}
    assert s.rungs_of(MAIN)[0].text.startswith("[XIC(Start) ,XIC(Motore) ]XIO(Stop)OTE(Motore);")
    ov = s.overlay()
    assert ov.describe("Motore", AUX) == "Contattore" and ov.describe("Motor", AUX) is None
    assert ov.value("Motore", MAIN) == "0"
    assert "Motore" in ov.names_in(CTRL) and "Motor" not in ov.names_in(CTRL)
    assert s.has_changes
    res = s.save()
    assert res.status is SaveStatus.SAVED and [c.target_name for c in res.tags_changed] == ["Motore"]
    d = Document(read_bytes(path))
    assert d.find_tag("Motore") and d.find_tag("Motor") is None
    assert "Motore" in d.routine(AUX).rungs[0].text
    assert not s.tag_changes and not s.has_changes


def test_session_rename_back_and_dry_run(tmp_l5x):
    s = _session(tmp_l5x("controller_full.L5X"))
    plan = s.edit_tag(CTRL, "Motor", new_name="Motore", dry_run=True)
    assert plan.count == 2 and not s.has_changes
    s.edit_tag(CTRL, "Motor", new_name="Motore")
    s.edit_tag(CTRL, "Motore", new_name="Motor")  # di nuovo il nome del file: niente da salvare
    assert s.tag_changes == [] and not s.edits and not s.has_changes
    # stessa cosa per la descrizione
    s.edit_tag(CTRL, "Start", description="X")
    s.edit_tag(CTRL, "Start", description="Pulsante di marcia")
    assert not s.has_changes


def test_session_rename_errors(tmp_l5x):
    s = _session(tmp_l5x("controller_full.L5X"))
    with pytest.raises(L5XError, match="InModifica"):  # routine con modifiche online: non aggiornabile
        s.edit_tag(CTRL, "Start", new_name="Avvio")
    with pytest.raises(L5XError, match="Regolazione"):  # FBD che usa il tag
        s.edit_tag(CTRL, "Livello", new_name="Liv")
    with pytest.raises(L5XError, match="Esiste già"):
        s.edit_tag(CTRL, "Motor", new_name="lampada")
    with pytest.raises(L5XError, match="MainProgram ha già un tag Passo"):
        s.edit_tag(CTRL, "Stop", new_name="Passo")
    with pytest.raises(L5XError, match="due _"):
        s.edit_tag(CTRL, "Motor", new_name="Mot__ore")
    assert not s.has_changes
    # i parametri delle AOI non si modificano da qui
    s2 = _session(tmp_l5x("aoi_export.L5X"))
    aoi = s2.doc.aois[0]
    with pytest.raises(L5XError):
        s2.edit_tag(("AOI", aoi.name), aoi.parameters[0].name, description="x")


def test_program_tag_rename_touches_only_its_program(tmp_l5x):
    s = _session(tmp_l5x("controller_full.L5X"))
    plan = s.edit_tag(("Program", "MainProgram"), "Passo", new_name="Step")
    assert plan.routines == [SEQ]
    lines = s.lines_of(SEQ)
    assert lines[1] == "CASE Step OF" and lines[4].strip() == "Step := 10;"
    assert "ADD(Passo,1,Passo)" in s.rungs_of(AUX)[1].text  # altro programma: non è lo stesso tag
    assert RoutineKey("Program", "MainProgram", "Segreta") in plan.protected


def test_rename_updates_aliases(tmp_path):
    s = _session(_with_alias(tmp_path))
    plan = s.edit_tag(CTRL, "Motor", new_name="Motore")
    assert [(c.name, c.alias_for) for c in plan.alias_changes] == [("Motor_Al", "Motore")]
    assert s.overlay().alias("Motor_Al.0", AUX) == "Motore.0"
    assert "XIC(Motor_Al.0)" in s.rungs_of(AUX)[0].text  # l'alias non cambia nome
    res = s.save()
    assert res.status is SaveStatus.SAVED
    d = Document(read_bytes(s.path))
    assert d.find_tag("Motor_Al").alias_for == "Motore"


def test_edit_pending_new_tag(tmp_l5x):
    s = _session(tmp_l5x("controller_full.L5X"))
    s.add_tag(TagSpec("Nuovo", "BOOL", description="a"))
    s.set_rungs(AUX, [*s.rungs_of(AUX)[:1], type(s.rungs_of(AUX)[0])("XIC(Nuovo)OTE(Lampada);", {})])
    plan = s.edit_tag(CTRL, "Nuovo", new_name="Nuovo2", description="b", data_type="DINT")
    assert plan.count == 1 and s.tag_adds[0].name == "Nuovo2" and s.tag_adds[0].data_type == "DINT"
    assert s.overlay().describe("Nuovo2", AUX) == "b"
    with pytest.raises(L5XError, match="Esiste già"):
        s.edit_tag(CTRL, "Nuovo2", new_name="Motor")
    # un tag nuovo non può prendere il nome di uno rinominato in sospeso
    s.edit_tag(CTRL, "Motor", new_name="Motore")
    with pytest.raises(L5XError, match="Esiste già"):
        s.add_tag(TagSpec("Motore", "BOOL"))


def test_change_lost_if_tag_removed_on_disk(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = _session(path)
    s.edit_tag(CTRL, "Lampada", description="Spia")
    data = read_bytes(path)
    i = data.index(b'<Tag Name="Lampada"')
    j = data.index(b"</Tag>", i) + len(b"</Tag>\r\n")
    with open(path, "wb") as f:
        f.write(data[:i] + data[j:])
    res = s.save()
    assert [c.name for c in res.tags_missing] == ["Lampada"]
    assert res.status is SaveStatus.NOTHING


# ------------------------------------------------------------------ GUI

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402

from test_gui import qapp, until, wait  # noqa: E402,F401


@pytest.fixture
def win(qapp, tmp_path):
    from ui.main_window import MainWindow
    w = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    w.confirm_discard = lambda: "discard"
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()
    w.deleteLater()
    wait(20)


def _open(w, path):
    w.open_path(path)
    assert until(lambda: w.session is not None and w.session.doc is not None and not w.loader.busy)


def test_tag_context_menu_first_entry(win, tmp_l5x):
    from PySide6.QtWidgets import QMenu
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    menu = QMenu()
    acts = tab.ladder.tag_menu("T_Ritardo.DN", menu)
    assert [a.text() for a in acts] == ["Modifica tag «T_Ritardo»…", "Cerca riferimenti di T_Ritardo",
                                       "Invia «T_Ritardo» a Claude"]
    acts = tab.ladder.tag_menu("Inesistente", menu)
    assert [a.text() for a in acts] == ["Crea tag «Inesistente»…"]
    assert tab._tag_menu("IF", menu, False) == []  # nel testo ST le parole sconosciute non propongono nulla
    # nella lista dei tag: modifica solo per i tag di controller e programmi
    page = win.open_tags()
    assert [a.text() for a in page.tag_view.tag_menu(("Program", "MainProgram"), "Passo", menu)][0] == \
        "Modifica tag «Passo»…"


def test_edit_tag_from_window_updates_views_history_and_saves(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(AUX)
    # una modifica qualsiasi nella cronologia, prima della rinomina
    rungs = tab.current_rungs()
    assert tab.apply_rungs([rungs[0], type(rungs[0])("XIC(Motor)OTE(Lampada);", {})], "prova")
    assert win.apply_tag_edit(CTRL, "Motor", {"new_name": "Motore", "description": "Contattore"})
    assert [g.text for g in tab.current_rungs()] == ["XIC(Motore)OTE(Lampada);", "XIC(Motore)OTE(Lampada);"]
    assert tab._ctx().describe("Motore") == "Contattore"
    win.undo()  # annulla la modifica di prova: il nome resta quello nuovo
    assert tab.current_rungs()[1].text.startswith("XIC(Pompa1.Running)")
    assert tab.current_rungs()[0].text == "XIC(Motore)OTE(Lampada);"
    page = win.open_tags()
    names = [page.tag_view.table.item(r, 0).text() for r in range(page.tag_view.table.rowCount())]
    assert "Motore" in names and "Motor" not in names
    assert win.windowTitle().startswith("*")
    assert win.save()
    d = Document(read_bytes(path))
    assert d.find_tag("Motore").description == {"": "Contattore"}
    assert d.routine(AUX).rungs[0].text == "XIC(Motore)OTE(Lampada);"


def test_edit_dialog_validation(win, tmp_l5x):
    from ui.tag_edit_dialog import TagEditDialog
    _open(win, tmp_l5x("controller_full.L5X"))
    dlg = TagEditDialog(win, win.session, CTRL, "Motor")
    ok = dlg.buttons.button(dlg.buttons.StandardButton.Ok)
    assert not ok.isEnabled() and dlg.changes() == {}
    dlg.name.setText("Lampada")
    dlg._check()
    assert not ok.isEnabled() and "Esiste già" in dlg.error.text()
    dlg.name.setText("Motore")
    dlg.desc.setPlainText("Nuova descrizione")
    dlg._check()
    assert ok.isEnabled() and "2" in dlg.refs.text()
    assert dlg.changes() == {"new_name": "Motore", "description": "Nuova descrizione"}
    dlg.type.setCurrentText("DINT")
    dlg._check()
    assert "azzerato" in dlg.warn.text()
    dlg.reject()
    dlg = TagEditDialog(win, win.session, CTRL, "Start")
    dlg.name.setText("Avvio")
    dlg._check()
    assert not ok.isEnabled() or not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    assert "InModifica" in dlg.error.text()
    dlg.reject()
