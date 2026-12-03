"""Estremi del ramo trascinabili, rilascio tra rung, copia/incolla di un elemento, creazione di tag."""

from __future__ import annotations

import os
import shutil

import pytest

from conftest import FIXTURES, load, write_external
from l5x import rung_edit as re_
from l5x.document import Document, RoutineKey
from l5x.fileio import read_bytes
from l5x.tag_edit import TagSpec, name_error, tag_patches, validate
from l5x.rawxml import apply_patches
from sync.session import SaveStatus, Session

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
AUX = RoutineKey("Program", "Ausiliari", "Main")


# ------------------------------------------------------------------ estremi del ramo

def test_move_branch_end_and_start():
    t = "XIC(a)[XIC(b),XIC(c)]XIC(d)XIC(e)OTE(f);"
    # la fine del ramo si sposta dopo XIC(e): d ed e entrano nel primo livello
    assert re_.move_branch_leg(t, (1,), "end", (), 4) == "XIC(a)[XIC(b)XIC(d)XIC(e),XIC(c)]OTE(f);"
    # e torna indietro: dentro il primo livello, dopo XIC(b)
    t2 = "XIC(a)[XIC(b)XIC(d)XIC(e),XIC(c)]OTE(f);"
    assert re_.move_branch_leg(t2, (1,), "end", (1, 0), 1) == "XIC(a)[XIC(b),XIC(c)]XIC(d)XIC(e)OTE(f);"
    # l'inizio del ramo si sposta prima di XIC(a)
    assert re_.move_branch_leg(t, (1,), "start", (), 0) == "[XIC(a)XIC(b),XIC(c)]XIC(d)XIC(e)OTE(f);"
    assert re_.move_branch_leg(t2, (1,), "start", (1, 0), 1) == "XIC(a)XIC(b)[XIC(d)XIC(e),XIC(c)]OTE(f);"
    # nessuno spostamento effettivo e destinazioni non valide
    assert re_.move_branch_leg(t, (1,), "end", (), 2) == t
    with pytest.raises(re_.RungEditError):
        re_.move_branch_leg(t, (1,), "end", (1, 1), 0)


def test_branch_leg_hits_in_layout():
    from test_ladder_layout import M
    from ui.ladder_layout import LadderContext, layout_rung
    lay = layout_rung("XIC(a)[XIC(b),XIC(c)]OTE(d);", LadderContext(), M)
    kinds = {(h[4], h[5]) for h in lay.hits}
    # inizio per livello (percorso del livello), fine unica per tutto il ramo
    assert ((1, 0), "bstart") in kinds and ((1, 1), "bstart") in kinds and ((1,), "bend") in kinds
    assert ((1,), "bstart") not in kinds
    end = next(h for h in lay.hits if h[5] == "bend")
    starts = sorted((h for h in lay.hits if h[5] == "bstart"), key=lambda h: h[1])
    # la fine copre il ramo da cima a fondo, l'inizio solo la riga del proprio livello
    assert end[1] <= starts[0][1] and end[1] + end[3] >= starts[-1][1] + starts[-1][3]
    assert starts[0][1] + starts[0][3] < starts[1][1]


# ------------------------------------------------------------------ tag nuovi (senza GUI)

def test_tag_name_rules():
    assert name_error("Motore_1") is None
    for bad in ("", "1Motore", "Mot ore", "Mot__ore", "Motore_", "x" * 41, "Pompa.Cmd"):
        assert name_error(bad), bad
    doc = load("controller_full.L5X")
    assert "Esiste già" in validate(doc, TagSpec("start", "BOOL"))  # i nomi non distinguono maiuscole
    assert validate(doc, TagSpec("Passo", "DINT")) is None  # nel controller non c'è (è del programma)
    assert "Esiste già" in validate(doc, TagSpec("Passo", "DINT", "Program", "MainProgram"))
    assert "inesistente" in validate(doc, TagSpec("X", "BOOL", "Program", "Nessuno"))


def test_tag_patches_are_surgical_and_match_style():
    for fx in ("controller_full.L5X", "program_export.L5X", "localized_comments.L5X"):
        doc = load(fx)
        scope = ("Program", doc.programs[0].name) if fx == "program_export.L5X" else ("Controller", "")
        spec = TagSpec("Nuovo_Tag", "TIMER", scope[0], scope[1], "Descrizione di prova")
        new = apply_patches(doc.data, tag_patches(doc, spec))
        d2 = Document(new)
        t = d2.tags_in_scope(spec.scope)["nuovo_tag"]
        assert t.data_type == "TIMER" and "Descrizione di prova" in t.description.values()
        assert d2.value_of("Nuovo_Tag.PRE", RoutineKey("Program", scope[1], "x") if scope[1] else None) == "0"
        assert new[:3] == doc.data[:3] and new.count(b"\n") == new.count(b"\r\n")
        assert new.startswith(doc.data[:doc.data.find(b"<Tags")])  # tutto prima dei tag è identico
        if fx == "localized_comments.L5X":
            assert b'<LocalizedDescription Lang="it-IT">' in new[len(doc.data) - 200:] or \
                t.description == {"it-IT": "Descrizione di prova"}


def test_session_saves_new_tags_and_skips_existing(tmp_path):
    p = tmp_path / "c.L5X"
    shutil.copy(FIXTURES / "controller_full.L5X", p)
    s = Session(str(p), backup=False)
    s.load()
    s.add_tag(TagSpec("Bit_Nuovo", "BOOL"))
    s.add_tag(TagSpec("Contatore", "COUNTER", "Program", "Ausiliari"))
    with pytest.raises(Exception):
        s.add_tag(TagSpec("bit_nuovo", "BOOL"))  # già in attesa
    assert s.has_changes and s.pending_tag("BIT_NUOVO")
    # nel frattempo qualcuno crea "Contatore" su disco: non va duplicato
    data = read_bytes(str(p)).replace(b'<Program Name="Ausiliari" TestEdits="false" MainRoutineName="Main" '
                                      b'Disabled="false" UseAsFolder="false">\r\n<Tags>\r\n',
                                      b'<Program Name="Ausiliari" TestEdits="false" MainRoutineName="Main" '
                                      b'Disabled="false" UseAsFolder="false">\r\n<Tags>\r\n'
                                      b'<Tag Name="Contatore" TagType="Base" DataType="DINT"/>\r\n')
    write_external(str(p), data)
    res = s.save()
    assert res.status is SaveStatus.SAVED
    assert [t.name for t in res.tags_added] == ["Bit_Nuovo"] and [t.name for t in res.tags_skipped] == ["Contatore"]
    d = Document(read_bytes(str(p)))
    assert d.tags_in_scope(("Controller", ""))["bit_nuovo"].data_type == "BOOL"
    assert d.tags_in_scope(("Program", "Ausiliari"))["contatore"].data_type == "DINT"
    assert not s.has_changes


# ------------------------------------------------------------------ GUI

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPointF, QSettings  # noqa: E402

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


def test_no_hover_tooltip_with_rung_text():
    from ui.ladder_view import LadderView
    assert "viewportEvent" not in LadderView.__dict__


def test_drop_target_on_other_rung_far_from_wire(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    lv = tab.ladder
    wait(50)
    from ui.ladder_view import LEAD, LEFT
    # punto in basso dentro il box TON del rung 1 (lontano dal filo): il rilascio deve essere accettato
    it = next(i for i in lv.items if i.rung_index == 1)
    lv._drag_info = {"rung": 0, "path": [1]}
    x = (LEFT + LEAD + it.layout.w - 40) * lv.zoom - lv.horizontalScrollBar().value()
    y = (it.body_y + it.layout.h - 6) * lv.zoom - lv.verticalScrollBar().value()
    t = lv._drop_target(QPointF(x, y))
    assert t is not None and lv.items[t[0]].rung_index == 1
    # trascinando l'estremo di un ramo, un altro rung non è una destinazione valida
    lv._drag_info = {"rung": 0, "path": [0], "leg": "end"}
    assert lv._drop_target(QPointF(x, y)) is None
    lv._drag_info = None
    # spostamento effettivo fra due rung (stessa funzione usata dal rilascio)
    tab.handle_drop(1, [], 0, {"rung": 0, "path": [1]})  # XIO(Stop) del rung 0 in testa al rung 1
    rungs = tab.current_rungs()
    assert rungs[0].text == "[XIC(Start) ,XIC(Motor) ]OTE(Motor);"
    assert rungs[1].text.startswith("XIO(Stop)XIC(Start)")


def test_branch_leg_drop_and_selection_handles(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    # rung 0: [XIC(Start) ,XIC(Motor) ]XIO(Stop)OTE(Motor); -> la fine del ramo dopo XIO(Stop)
    tab.handle_drop(0, [], 2, {"rung": 0, "path": [0], "leg": "end"})
    assert tab.current_rungs()[0].text == "[XIC(Start)XIO(Stop) ,XIC(Motor) ]OTE(Motor);"
    assert tab.ladder.selected_element() == (0, (0,), "branch")
    tab.ladder.grab()  # le maniglie del ramo selezionato si disegnano
    win.undo()
    assert tab.current_rungs()[0].text == "[XIC(Start) ,XIC(Motor) ]XIO(Stop)OTE(Motor);"


def test_copy_paste_element(win, tmp_l5x, qapp):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(AUX)
    tab.ladder.select_element(1, (1,))  # ONS(Ons_Msg)
    tab.ladder.copy_selected()
    assert qapp.clipboard().text() == "ONS(Ons_Msg)"
    tab.ladder.select_element(0, (0,))  # XIC(Motor): incolla subito dopo
    tab.paste_rungs()
    assert tab.current_rungs()[0].text == "XIC(Motor)ONS(Ons_Msg)OTE(Lampada);"
    assert tab.ladder.selected_element() == (0, (1,), "ins")
    # con solo il rung selezionato si copia il rung intero e si incolla come rung
    tab.ladder.select_index(0)
    tab.ladder.copy_selected()
    assert qapp.clipboard().text() == "XIC(Motor)ONS(Ons_Msg)OTE(Lampada);"
    tab.paste_rungs()
    assert len(tab.current_rungs()) == 3 and tab.current_rungs()[1].text == "XIC(Motor)ONS(Ons_Msg)OTE(Lampada);"


def test_create_tag_from_search_and_save(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    win.open_routine(AUX)
    sp = win.search_panel
    sp.focus_query("Sensore_Nuovo", tags=True)
    sp.run_search()
    assert sp.create_btn.isVisibleTo(sp) and "Sensore_Nuovo" in sp.create_btn.text()
    sp.focus_query("Start", tags=True)
    sp.run_search()
    assert not sp.create_btn.isVisibleTo(sp)  # esiste già
    from ui.new_tag_dialog import NewTagDialog
    dlg = NewTagDialog(None, win.session.doc, "Sensore_Nuovo", ("Program", "Ausiliari"))
    assert dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()
    dlg.type.setCurrentText("DINT")
    dlg.desc.setText("Sensore aggiunto")
    spec = dlg.spec()
    assert spec.scope == ("Program", "Ausiliari") and spec.data_type == "DINT"
    dlg.name.setText("Start")
    dlg.scope.setCurrentIndex(0)
    assert not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled() and "Esiste già" in dlg.error.text()
    dlg.deleteLater()
    assert win.add_tag(spec)
    assert win.session.has_changes and win.windowTitle().startswith("*")
    page = win.open_tags()
    names = [page.tag_view.table.item(r, 0).text() for r in range(page.tag_view.table.rowCount())]
    assert "Sensore_Nuovo" in names
    assert "Sensore_Nuovo" in win.open_routine(AUX)._tag_names()  # completamento negli operandi
    assert win.save()
    d = Document(read_bytes(path))
    t = d.tags_in_scope(("Program", "Ausiliari"))["sensore_nuovo"]
    assert t.data_type == "DINT" and t.description == {"": "Sensore aggiunto"}
    assert not win.session.has_changes
