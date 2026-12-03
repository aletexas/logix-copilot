"""Test della GUI in modalità offscreen: apertura, refresh, differenze, robustezza."""

from __future__ import annotations

import os
import time

import pytest

from conftest import load, write_external

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QEventLoop, QSettings, QTimer  # noqa: E402

from l5x.document import RoutineKey  # noqa: E402
from l5x.edit import RungData, current_rungs, rll_patches  # noqa: E402
from l5x.fileio import read_bytes  # noqa: E402
from l5x.rawxml import apply_patches  # noqa: E402

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")


@pytest.fixture(scope="session")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from ui.main_window import apply_app_font
    apply_app_font(app)
    return app


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(cond, timeout=8.0) -> bool:
    t = time.monotonic()
    while not cond():
        if time.monotonic() - t > timeout:
            return False
        wait(30)
    return True


@pytest.fixture
def window(qapp, tmp_path):
    from ui.main_window import MainWindow
    w = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()
    w.deleteLater()
    wait(20)


def _open(w, path):
    w.open_path(path)
    assert until(lambda: w.session is not None and w.session.doc is not None and not w.loader.busy)


def test_open_and_show_routines(window, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    before = read_bytes(path)
    st = os.stat(path).st_mtime_ns
    _open(window, path)
    tab = window.open_routine(MAIN)
    assert tab.kind == "RLL" and len(tab.ladder.items) == 8
    assert tab.ladder.items[0].comment.startswith("Marcia motore")
    tab.ladder.grab()  # disegno completo senza eccezioni
    st_tab = window.open_routine(SEQ)
    assert st_tab.kind == "ST" and st_tab.st.lines()[1] == "CASE Passo OF"
    for name in ("Regolazione", "Fasi", "Segreta"):
        t = window.open_routine(RoutineKey("Program", "MainProgram", name))
        assert t.kind == "info"
    assert window.tabs.count() == 5
    assert read_bytes(path) == before and os.stat(path).st_mtime_ns == st  # mai scritto


def test_external_change_is_highlighted(window, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    tab = window.open_routine(MAIN)
    tab.ladder.verticalScrollBar().setValue(40)
    doc = window.session.doc
    rungs = current_rungs(doc.routine(MAIN))
    rungs[1] = RungData("XIC(Start)OTE(Lampada);")
    rungs.insert(0, RungData("XIC(Nuovo)OTE(Altro);"))
    del rungs[5]
    write_external(path, apply_patches(doc.data, rll_patches(doc, doc.routine(MAIN), rungs)))
    assert until(lambda: MAIN in window.diffs), "modifica esterna non rilevata"
    wait(50)
    statuses = [it.status for it in tab.ladder.items]
    assert statuses.count("added") == 1 and statuses.count("modified") == 1 and statuses.count("deleted") == 1
    deleted = next(it for it in tab.ladder.items if it.status == "deleted")
    assert deleted.rung_index is None
    assert window.tree.item_for(MAIN).toolTip(0).endswith("Modificata nell'ultimo aggiornamento")
    tab.ladder.grab()
    # navigazione tra le modifiche
    window.goto_change(True)
    first = min(tab.ladder.selected)
    window.goto_change(True)
    assert min(tab.ladder.selected) > first
    # un refresh senza cambiamenti non cancella le evidenziazioni
    window.refresh()
    assert until(lambda: not window.loader.busy)
    wait(50)
    assert MAIN in window.diffs
    window.clear_highlights()
    assert all(it.status == "same" for it in tab.ladder.items)


def test_diff_navigation_crosses_routines(window, tmp_l5x):
    """F8 / Maiusc+F8 scorrono le differenze di tutto il progetto: finite quelle di una routine
    si passa alla routine cambiata seguente e, dopo l'ultima, si riparte dalla prima."""
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    data = (read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)")
            .replace(b"NOP();", b"AFI();").replace(b"AND NOT Stop", b"AND NOT Stop AND Start"))
    write_external(path, data)
    assert until(lambda: MAIN in window.diffs and SEQ in window.diffs)
    wait(50)
    assert [k for k in window.tree.routine_order() if k in window.diffs] == [MAIN, SEQ]

    def where():
        tab = window.current_tab()
        if tab.kind == "RLL":
            return tab.key, min(tab.ladder.selected)
        return tab.key, tab.st.textCursor().blockNumber()

    # senza schede aperte si parte dalla prima differenza del progetto
    window.goto_change(True)
    assert where() == (MAIN, 2)
    window.goto_change(True)
    assert where() == (MAIN, 7)
    window.goto_change(True)  # finite le differenze della ladder si passa alla routine ST
    assert where() == (SEQ, 3)
    assert "si riparte" not in window.flash_text
    window.goto_change(True)  # dopo l'ultima si ricomincia
    assert where() == (MAIN, 2)
    assert "si riparte dalla prima" in window.flash_text
    # all'indietro: dalla prima differenza si torna all'ultima del progetto, poi alla routine prima
    window.goto_change(False)
    assert where() == (SEQ, 3)
    assert "si riparte dall'ultima" in window.flash_text
    window.goto_change(False)
    assert where() == (MAIN, 7)
    window.goto_change(False)
    assert where() == (MAIN, 2)
    assert window.tabs.count() == 2


def test_diff_navigation_single_routine_wraps(window, tmp_l5x):
    """Con una sola routine cambiata F8 ricomincia dalla sua prima differenza."""
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    write_external(path, read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)")
                   .replace(b"NOP();", b"AFI();"))
    assert until(lambda: MAIN in window.diffs)
    wait(50)
    tab = window.open_routine(MAIN)
    tab.ladder.select_index(7)
    window.goto_change(True)
    assert window.current_tab() is tab and min(tab.ladder.selected) == 2
    window.goto_change(False)
    assert min(tab.ladder.selected) == 7


def test_atomic_replace_is_detected(window, tmp_l5x):
    """Molti tool salvano scrivendo un temporaneo e rinominandolo sopra l'originale."""
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    data = read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)")
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    assert until(lambda: MAIN in window.diffs)
    # e una seconda volta, per verificare che il watcher si sia ri-registrato
    data2 = data.replace(b"MOV(0,Pompa1.Speed)", b"MOV(1,Pompa1.Speed)")
    with open(tmp, "wb") as f:
        f.write(data2)
    os.replace(tmp, path)
    assert until(lambda: window.session.doc.sha256 == __import__("hashlib").sha256(data2).hexdigest())


def test_partial_file_keeps_view_and_recovers(window, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    tab = window.open_routine(MAIN)
    good = read_bytes(path)
    doc_before = window.session.doc
    write_external(path, good[: len(good) // 3])
    assert until(lambda: window._state == "error")
    assert window.session.doc is doc_before and len(tab.ladder.items) == 8
    write_external(path, good.replace(b"NOP();", b"NOP();NOP();"))
    assert until(lambda: window._state == "sync" and window.session.doc is not doc_before, timeout=10)
    assert MAIN in window.diffs


def test_auto_refresh_off_marks_external(window, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    window.a_auto.setChecked(False)
    window._toggle_auto(False)
    doc = window.session.doc
    write_external(path, read_bytes(path).replace(b"NOP();", b"AFI();"))
    assert until(lambda: window._state == "external")
    assert window.session.doc is doc
    window.refresh()
    assert until(lambda: MAIN in window.diffs)


def test_state_preserved_after_refresh(window, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    tab = window.open_routine(MAIN)
    tab.ladder.resize(600, 300)
    tab.ladder.set_zoom(1.5)
    tab.ladder.select_index(4)
    v = tab.ladder.verticalScrollBar().value()
    write_external(path, read_bytes(path).replace(b"AND NOT Stop", b"AND NOT Stop AND Start"))
    assert until(lambda: SEQ in window.diffs)
    assert window.tabs.currentWidget() is tab
    assert tab.ladder.zoom == 1.5 and tab.ladder.verticalScrollBar().value() == v
    assert tab.ladder.selected == {4}


def test_large_routine_is_responsive(qapp):
    from ui.ladder_layout import LadderContext
    from ui.ladder_view import LadderView, RungItem
    texts = ["XIC(a)[XIO(b),XIC(c[1,2])]TON(T1,1000,0);", "GRT(x,y)MOV(1,z);", "[XIC(p) ,XIC(q) ]OTE(r);"]
    items = [RungItem(str(i), "N", texts[i % 3], "commento" if i % 5 == 0 else "", rung_index=i) for i in range(1500)]
    v = LadderView()
    v.resize(1200, 800)
    t0 = time.perf_counter()
    v.set_items(items, LadderContext())
    t_layout = time.perf_counter() - t0
    t0 = time.perf_counter()
    v.verticalScrollBar().setValue(v.verticalScrollBar().maximum() // 2)
    v.grab()
    t_paint = time.perf_counter() - t0
    assert t_layout < 3.0, t_layout
    assert t_paint < 0.5, t_paint


def test_copy_rung_text(window, tmp_l5x, qapp):
    path = tmp_l5x("controller_full.L5X")
    _open(window, path)
    tab = window.open_routine(MAIN)
    tab.ladder.select_index(0)
    tab.ladder.selected.add(2)
    tab.ladder.copy_selected()
    assert qapp.clipboard().text() == "\n".join([load("controller_full.L5X").routine(MAIN).rungs[i].text
                                                 for i in (0, 2)])
