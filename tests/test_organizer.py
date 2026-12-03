"""Albero stile Organizer di Studio 5000, schede Tag/Tipo di dato, pannello inferiore, rung a capo."""

from __future__ import annotations

import pytest

from conftest import REAL_DIR, REAL_FILES, load
from l5x.document import Document, RoutineKey
from test_ladder_layout import M
from ui.ladder_layout import ARROW_W, LadderContext, assemble, partition, prepare_rung

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402

from test_gui import qapp, until, wait  # noqa: E402,F401
from ui.tree import ROLE_ID  # noqa: E402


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


def _children(item):
    return [item.child(i).text(0) for i in range(item.childCount())]


def test_tasks_and_modules_are_parsed():
    doc = load("controller_full.L5X")
    assert [(t.name, t.type, t.programs) for t in doc.tasks] == [("MainTask", "CONTINUOUS",
                                                                  ["MainProgram", "Ausiliari"])]
    assert [m.name for m in doc.modules] == ["Local"] and doc.modules[0].ports[0].type == "ICP"
    main = next(p for p in doc.programs if p.name == "MainProgram")
    assert [r.name for r in main.ordered_routines()] == ["MainRoutine", "Fasi", "Regolazione", "Segreta",
                                                          "Sequenza"]


def test_tree_layout_like_studio(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    t = win.tree.tree
    tops = [t.topLevelItem(i).text(0) for i in range(t.topLevelItemCount())]
    assert tops == ["Controller Impianto_Demo", "Task", "Add-On Instructions", "Tipi di dato", "Configurazione I/O"]
    ctrl = t.topLevelItem(0)
    assert _children(ctrl)[0] == "Tag del controller"
    assert ctrl.child(0).childCount() == 0  # niente elenco a cascata
    task = t.topLevelItem(1).child(0)
    assert task.text(0) == "MainTask" and _children(task) == ["MainProgram", "Ausiliari"]
    prog = task.child(0)
    assert _children(prog) == ["Parametri e tag locali", "MainRoutine", "Fasi", "Regolazione", "Segreta",
                               "Sequenza"]
    assert prog.child(1).font(0).bold()
    aoi = t.topLevelItem(2).child(0)
    assert _children(aoi) == ["Parametri e tag locali", "Logic"]
    udt = t.topLevelItem(3).child(0).child(0)
    assert udt.text(0) == "UDT_Pompa" and udt.childCount() == 0


def test_double_click_opens_tag_and_datatype_tabs(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tree = win.tree
    tree.activate(tree.find_item("ct"))
    page = win.tabs.currentWidget()
    assert page.kind == "tags" and page.tag_view.scope.currentText() == "Tutti"
    assert page.tag_view.table.rowCount() == len(page.tag_view.tags) > 15
    tree.activate(tree.find_item("pt:MainProgram"))
    assert win.tabs.currentWidget() is page and page.tag_view.scope.currentText() == "Programma MainProgram"
    shown = [page.tag_view.table.item(r, 0).text() for r in range(page.tag_view.table.rowCount())
             if not page.tag_view.table.isRowHidden(r)]
    assert shown == ["Passo"]
    tree.activate(tree.find_item("dt:UDT_Pompa"))
    dt = win.tabs.currentWidget()
    assert dt.kind == "datatype" and dt.table.rowCount() == 3
    assert [dt.table.item(r, 0).text() for r in range(3)] == ["Cmd", "Running", "Speed"]
    assert win.tabs.count() == 2
    # le schede di consultazione sopravvivono a refresh e salvataggi
    tab = win.open_routine(RoutineKey("Program", "Ausiliari", "Main"))
    from l5x.edit import RungData
    cur = tab.current_rungs()
    cur.append(RungData("NOP();"))
    tab.apply_rungs(cur, "x")
    assert win.save()
    assert win.tabs.count() == 3


def test_bottom_panel_is_resizable(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    sp = win.vsplit
    total = sum(sp.sizes())
    sp.setSizes([total - 400, 400])
    assert abs(sp.sizes()[1] - 400) <= 2
    sp.setSizes([total, 0])  # chiuso del tutto
    assert sp.sizes()[1] == 0
    win.find_references("Start")
    assert sp.sizes()[1] >= 200 and win.bottom.currentWidget() is win.search_panel


@pytest.mark.skipif(not REAL_FILES, reason="file reali non presenti")
def test_io_configuration_real_file(win, tmp_path):
    import shutil
    src = REAL_DIR / "Ricopritrice_Revamping.L5X"
    if not src.exists():
        pytest.skip("file non presente")
    dst = tmp_path / src.name
    shutil.copy(src, dst)
    _open(win, str(dst))
    t = win.tree.tree
    io = next(t.topLevelItem(i) for i in range(t.topLevelItemCount()) if t.topLevelItem(i).text(0)
              == "Configurazione I/O")
    assert _children(io) == ["5069 Backplane", "A1, Ethernet", "A2, Ethernet"]
    assert io.child(0).child(0).text(0) == "[0] 5069-L320ERS2 Ricopritrice_BiancoForno"
    assert "1756-L905TS Isola_Robot" in _children(io.child(1))
    a2 = _children(io.child(2))
    assert a2[:3] == ["ETHERNET-MODULE AZ1", "ETHERNET-MODULE AZ2", "ETHERNET-MODULE AZ3"]
    tasks = next(t.topLevelItem(i) for i in range(t.topLevelItemCount()) if t.topLevelItem(i).text(0) == "Task")
    assert _children(tasks)[:2] == ["MainTask", "SafetyTask (20 ms)"]


# ------------------------------------------------------------------ rung a capo

LONG = "XIC(a1)XIC(a2)XIC(a3)XIC(a4)XIC(a5)XIC(a6)XIC(a7)XIC(a8)XIC(a9)OTE(out);"


def test_long_rung_wraps_with_arrows():
    prep = prepare_rung(LONG, LadderContext(), M)
    one = assemble(prep, None)
    assert len(one.rows) == 1 and not [o for o in one.ops if o.kind == "arrow"]
    max_w = one.w / 3
    lay = assemble(prep, max_w)
    n = len(lay.rows)
    assert n >= 3 and sum(partition(prep, max_w)) == 10
    arrows = [o for o in lay.ops if o.kind == "arrow"]
    assert sorted(a.flag for a in arrows) == ["in"] * (n - 1) + ["out"] * (n - 1)
    assert lay.w <= max_w + 1
    assert all(r.x_off == (ARROW_W if i else 0) for i, r in enumerate(lay.rows))
    assert [r.last for r in lay.rows] == [False] * (n - 1) + [True]
    # solo la bobina finale (ultima riga) è allineata a destra
    tail = [o for o in lay.ops if o.group == 1]
    assert tail and all(o.y >= lay.rows[-1].y for o in tail)
    ys = [r.y for r in lay.rows]
    assert ys == sorted(ys) and len(set(ys)) == n


def test_wide_branch_stays_whole_on_its_own_row():
    text = "XIC(a)[XIC(b1)XIC(b2)XIC(b3)XIC(b4),XIC(c)]OTE(d);"
    prep = prepare_rung(text, LadderContext(), M)
    sizes = partition(prep, prep.nodes[1].w - 10)  # il ramo da solo non ci sta
    assert sizes == (1, 1, 1)


def test_view_wraps_on_resize(qapp):
    from ui.ladder_view import LadderView, RungItem
    v = LadderView()
    v.resize(2400, 400)
    v.show()
    wait(20)
    v.set_items([RungItem("0", "N", LONG, rung_index=0)], LadderContext())
    assert len(v.items[0].layout.rows) == 1
    v.resize(420, 400)
    wait(20)
    v._relayout()
    assert len(v.items[0].layout.rows) > 1
    v.grab()
    v.set_wrap(False)
    assert len(v.items[0].layout.rows) == 1 and v.horizontalScrollBar().maximum() > 0
