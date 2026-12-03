"""Fase 3: modifica dalla GUI, salvataggio, merge, conflitti, banner, annulla/ripeti."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from conftest import changed_lines, write_external

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402

from l5x.document import Document, RoutineKey  # noqa: E402
from l5x.edit import RungData  # noqa: E402
from l5x.fileio import read_bytes  # noqa: E402
from sync.undo import UndoStack  # noqa: E402
from test_gui import qapp, until, wait  # noqa: E402,F401

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
AUX = RoutineKey("Program", "Ausiliari", "Main")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")
LOC = RoutineKey("Program", "Principale", "Main")


@pytest.fixture
def win(qapp, tmp_path):
    from ui.main_window import MainWindow
    w = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    w.confirm_discard = lambda: "discard"
    w.errors = []
    w.error_reporter = w.errors.append
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()
    w.deleteLater()
    wait(20)


def _open(w, path):
    w.open_path(path)
    assert until(lambda: w.session is not None and w.session.doc is not None and not w.loader.busy)


def _disk(path) -> Document:
    return Document(read_bytes(path))


def test_undo_stack():
    u = UndoStack()
    assert u.undo() is None
    u.push("a", 1, 2)
    u.push("b", 2, 3)
    assert u.undo_label == "b" and u.undo() == 2 and u.undo() == 1 and u.undo() is None
    assert u.redo() == 2 and u.redo_label == "b"
    u.push("c", 2, 9)
    assert not u.can_redo


def test_edit_rung_and_save_is_surgical(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    orig = read_bytes(path)
    _open(win, path)
    tab = win.open_routine(MAIN)
    cur = tab.current_rungs()
    cur[1] = RungData("XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,2500,0)];")
    assert tab.apply_rungs(cur, "Modifica rung", [1])
    assert [it.status for it in tab.ladder.items].count("l_modified") == 1
    assert win.tabs.tabText(win.tabs.currentIndex()).endswith(" *")
    assert win.tree.item_for(MAIN).text(0) == "MainRoutine *"
    assert "Modifiche non salvate" in win.lbl_state.text()
    assert read_bytes(path) == orig  # niente scritto finché non si salva
    assert win.save()
    new = read_bytes(path)
    removed, added = changed_lines(orig, new)
    assert len(removed) == 1 and len(added) == 1 and b"2500" in added[0]
    assert not win.session.has_changes
    assert all(it.status == "same" for it in tab.ladder.items)
    assert not win.tabs.tabText(win.tabs.currentIndex()).endswith(" *")
    # il salvataggio non deve far scattare un "modificato esternamente"
    wait(1500)
    assert win._state == "sync" and win.pending is None


def test_rung_operations_and_undo_redo(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(MAIN)
    orig = [r.key for r in tab.current_rungs()]
    tab.ladder.select_rungs([2])
    tab.insert_rung(above=True, rung=RungData("XIC(a)OTE(b);"))
    assert tab.current_rungs()[2].text == "XIC(a)OTE(b);" and tab.ladder.selected_rung_indexes() == [2]
    tab.move_selected(1)
    assert tab.current_rungs()[3].text == "XIC(a)OTE(b);"
    tab.duplicate_selected()
    assert [r.text for r in tab.current_rungs()[3:5]] == ["XIC(a)OTE(b);"] * 2
    tab.ladder.select_rungs([3, 4])
    tab.delete_selected()
    assert [r.key for r in tab.current_rungs()] == orig
    assert not win.session.has_changes  # tornati all'originale: nessuna modifica pendente
    # annulla tutto a ritroso e ripeti
    win.undo()
    assert len(tab.current_rungs()) == len(orig) + 2
    win.undo(); win.undo()
    assert tab.current_rungs()[2].text == "XIC(a)OTE(b);"
    win.undo()
    assert [r.key for r in tab.current_rungs()] == orig
    win.redo()
    assert tab.current_rungs()[2].text == "XIC(a)OTE(b);"
    assert win.session.has_changes and win.a_save.isEnabled()


def test_paste_rungs_from_clipboard(win, tmp_l5x, qapp):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(AUX)
    qapp.clipboard().setText("XIC(x1)OTE(y1);\r\n\r\nXIC(x2)OTE(y2);\n")
    tab.ladder.select_rungs([0])
    tab.paste_rungs()
    assert [r.text for r in tab.current_rungs()][:3] == ["XIC(Motor)OTE(Lampada);", "XIC(x1)OTE(y1);",
                                                         "XIC(x2)OTE(y2);"]
    assert win.save()
    d = _disk(path)
    assert [g.number for g in d.routine(AUX).rungs] == ["0", "1", "2", "3"]


def test_localized_comment_edit(win, tmp_l5x):
    path = tmp_l5x("localized_comments.L5X")
    _open(win, path)
    assert win.uses_localized
    tab = win.open_routine(LOC)
    cur = tab.current_rungs()
    cur[0] = RungData(cur[0].text, tab.make_comment(cur[0].comment, "Avvio motore pompa"))
    cur[2] = RungData(cur[2].text, tab.make_comment(cur[2].comment, "Reset"))
    tab.apply_rungs(cur, "Commenti")
    assert win.save()
    r = _disk(path).routine(LOC)
    assert r.rungs[0].comment == {"it-IT": "Avvio motore pompa", "en-US": "Motor start"}
    assert r.rungs[2].comment == {"it-IT": "Reset"}
    assert read_bytes(path)[:3] == b"\xef\xbb\xbf"


def test_st_edit_find_replace_and_save(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(SEQ)
    assert not tab.st.isReadOnly()
    tab.find_bar.find_edit.setText("Passo")
    tab.find_bar.repl_edit.setText("Fase")
    assert tab.find_bar.replace_all() == 2
    tab.flush()
    assert win.session.has_changes
    assert "l_modified" in tab.st.statuses
    tab.st.undo()  # la sostituzione è un unico passo
    tab.flush()
    assert not win.session.has_changes
    tab.st.redo()
    tab.st.appendPlainText("// fine")
    tab.flush()
    assert win.save()
    r = _disk(path).routine(SEQ)
    assert r.lines[1] == "CASE Fase OF" and r.lines[-1] == "// fine" and len(r.lines) == 11


def test_readonly_routines_cannot_be_edited(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(RoutineKey("Program", "Ausiliari", "InModifica"))
    assert tab.kind == "RLL" and not tab.editable
    assert not tab.apply_rungs([], "x")
    tab.ladder.select_rungs([0])
    tab.delete_selected()
    assert not win.session.has_changes and not win.r_del.isEnabled()


def test_external_change_with_local_edits_shows_banner_and_merges(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(AUX)
    cur = tab.current_rungs()
    cur[0] = RungData("XIC(Motor)XIO(Stop)OTE(Lampada);")
    tab.apply_rungs(cur, "Modifica")
    write_external(path, read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)"))
    assert until(lambda: win.pending is not None), "banner non mostrato"
    assert win.banner.isVisible() and "modifiche non salvate" in win.banner.label.text()
    assert win.session.doc.routine(MAIN).rungs[2].text.startswith("GRT(")  # non ancora adottato
    assert win.compare_pages(win.pending[0]) == []  # la mia routine non è cambiata su disco
    win.banner_keep()
    assert not win.banner.isVisible()
    assert win.session.doc.routine(MAIN).rungs[2].text.startswith("GEQ(")
    assert win.session.has_changes and MAIN in win.diffs
    assert tab.current_rungs()[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"
    assert win.save()
    d = _disk(path)
    assert d.routine(MAIN).rungs[2].text.startswith("GEQ(")
    assert d.routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"


def test_banner_reload_discards(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(AUX)
    cur = tab.current_rungs()
    cur[0] = RungData("XIC(Motor)XIO(Stop)OTE(Lampada);")
    tab.apply_rungs(cur, "Modifica")
    data = read_bytes(path).replace(b"XIC(Motor)OTE(Lampada);", b"XIC(Motor)OTL(Lampada);")
    write_external(path, data)
    assert until(lambda: win.pending is not None)
    assert [p[0] for p in win.compare_pages(win.pending[0])] == [AUX.label()]
    win.banner_reload()
    assert not win.session.has_changes and not tab.can_undo()
    assert tab.current_rungs()[0].text == "XIC(Motor)OTL(Lampada);"
    assert read_bytes(path) == data


@pytest.mark.parametrize("choice", ["mine", "disk", None])
def test_conflict_on_same_routine(win, tmp_l5x, choice):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(MAIN)
    cur = tab.current_rungs()
    cur[1] = RungData("XIC(Start)OTE(Lampada);")
    tab.apply_rungs(cur, "Modifica")
    other = win.open_routine(AUX)
    oc = other.current_rungs()
    oc[0] = RungData("XIC(Motor)XIO(Stop)OTE(Lampada);")
    other.apply_rungs(oc, "Modifica")
    write_external(path, read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)"))
    assert until(lambda: win.pending is not None)
    win.banner_keep()
    asked = []
    win.conflict_resolver = lambda c: asked.append(c.key) or choice
    before = read_bytes(path)
    ok = win.save()
    assert asked == [MAIN]
    d = _disk(path)
    if choice is None:
        assert not ok and read_bytes(path) == before and win.session.has_changes
        return
    assert ok and not win.session.has_changes
    assert d.routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"
    if choice == "mine":
        assert d.routine(MAIN).rungs[1].text == "XIC(Start)OTE(Lampada);"
        assert d.routine(MAIN).rungs[2].text.startswith("GRT(")  # la mia versione completa
    else:
        assert d.routine(MAIN).rungs[2].text.startswith("GEQ(")
        assert d.routine(MAIN).rungs[1].text.startswith("XIC(Start)XIO(Stop)")


@pytest.mark.skipif(sys.platform != "win32", reason="blocco dei file specifico di Windows")
def test_save_failure_keeps_edits(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    win.session.write_timeout = 0.3
    tab = win.open_routine(AUX)
    cur = tab.current_rungs()
    cur[0] = RungData("XIC(Motor)XIO(Stop)OTE(Lampada);")
    tab.apply_rungs(cur, "Modifica")
    holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent("""
        import sys, time
        f = open(sys.argv[1], "rb"); print("open", flush=True); time.sleep(5)
    """), path], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "open"
        assert not win.save()
        assert win.errors and "occupato" in win.errors[0]
        assert win.session.has_changes
    finally:
        holder.kill()
        holder.wait(10)
    assert win.save()
    assert _disk(path).routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"
    assert not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".l5xc-tmp")]


def test_close_with_unsaved_changes_can_be_cancelled(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(AUX)
    cur = tab.current_rungs()
    cur.append(RungData("NOP();"))
    tab.apply_rungs(cur, "Aggiungi")
    win.confirm_discard = lambda: "cancel"
    assert not win._maybe_save()
    win.confirm_discard = lambda: "save"
    assert win._maybe_save()
    assert _disk(path).routine(AUX).rungs[-1].text == "NOP();"
    win.confirm_discard = lambda: "discard"


def test_rung_edit_dialog_validation_and_preview(qapp):
    from ui.ladder_layout import LadderContext
    from ui.rung_editor import RungEditDialog
    d = RungEditDialog(None, "Prova", "3", "XIC(a)OTE(b);", LadderContext(), lambda n: None, comment="commento")
    assert "valido" in d.diag.text()
    assert d.preview.items[0].text == "XIC(a)OTE(b);" and d.preview.items[0].comment == "commento"
    assert not hasattr(d, "comment")  # nell'editor del rung c'è solo il testo neutro
    d.text.setPlainText("XIC(a)[OTE(b);")
    d._update()
    assert "Errore" in d.diag.text() and d.preview.items[0].layout.error
    d.text.setPlainText("XIC(a)\nFOO(b);")
    d._update()
    assert "Avviso" in d.diag.text() and "Errore" not in d.diag.text()
    assert d.rung_text() == "XIC(a) FOO(b);"
    d.deleteLater()
