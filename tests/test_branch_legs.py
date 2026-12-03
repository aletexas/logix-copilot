"""Rami come in Studio 5000: inizio di un livello (Canc elimina solo quella riga) e fine del ramo
selezionata da cima a fondo (si trascina per spostarla)."""

from __future__ import annotations

import pytest

from conftest import FIXTURES  # noqa: F401
from l5x import rung_edit as re_
from l5x.document import RoutineKey
from l5x.edit import RungData

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
THREE = "XIC(a)[XIC(b),XIC(c)XIC(d),XIC(e)]OTE(f);"


# ------------------------------------------------------------------ senza GUI

def test_level_text_and_remove_level_at():
    assert re_.level_text(THREE, (1, 1)) == "XIC(c)XIC(d)"
    assert re_.level_text(THREE, (1, 0)) == "XIC(b)"
    # eliminare un livello toglie solo quella riga
    assert re_.remove_level_at(THREE, (1, 1)) == "XIC(a)[XIC(b),XIC(e)]OTE(f);"
    assert re_.remove_level_at(THREE, (1, 0)) == "XIC(a)[XIC(c)XIC(d),XIC(e)]OTE(f);"
    # con un solo livello rimasto il ramo si scioglie nella linea
    assert re_.remove_level_at("XIC(a)[XIC(b),XIC(c)]OTE(f);", (1, 1)) == "XIC(a)XIC(b)OTE(f);"
    # rami annidati: percorso del livello interno
    nested = "[XIC(a)[XIC(b),XIC(c),XIC(d)],XIC(e)]OTE(f);"
    assert re_.remove_level_at(nested, (0, 0, 1, 2)) == "[XIC(a)[XIC(b),XIC(c)],XIC(e)]OTE(f);"
    with pytest.raises(re_.RungEditError):
        re_.remove_level_at(THREE, (1,))


# ------------------------------------------------------------------ GUI

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPointF, Qt  # noqa: E402

from test_round8 import _open, win  # noqa: E402,F401
from test_gui import qapp, until, wait  # noqa: E402,F401


def _tab_with(win, tmp_l5x, text):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    cur = tab.current_rungs()
    cur[0] = RungData(text, cur[0].comment)
    assert tab.apply_rungs(cur, "prova", [0])
    tab.ladder.viewport().repaint()
    return tab


def _click_hit(lv, rung_index, kind, path):
    """Clic al centro della zona cliccabile indicata, come farebbe l'utente."""
    from PySide6.QtGui import QMouseEvent
    from ui.ladder_view import LEAD, LEFT
    it = next(i for i in lv.items if i.rung_index == rung_index)
    h = next(h for h in it.layout.hits if h[5] == kind and h[4] == path)
    d = lv._delta(it) if h[6] else 0.0
    x = (LEFT + LEAD + h[0] + d + h[2] / 2) * lv.zoom - lv.horizontalScrollBar().value()
    y = (it.body_y + h[1] + h[3] / 2) * lv.zoom - lv.verticalScrollBar().value()
    pos = QPointF(x, y)
    ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos, lv.viewport().mapToGlobal(pos.toPoint()),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    lv.mousePressEvent(ev)
    lv.mouseReleaseEvent(ev)


def test_click_level_start_and_delete_only_that_row(win, tmp_l5x):
    tab = _tab_with(win, tmp_l5x, THREE)
    lv = tab.ladder
    _click_hit(lv, 0, "bstart", (1, 1))
    assert lv.selected_element() == (0, (1, 1), "leg")
    assert tab.a_del.text() == "Elimina livello"
    lv.grab()  # la barra blu sull'inizio del livello si disegna
    tab.delete_selected()
    assert tab.current_rungs()[0].text == "XIC(a)[XIC(b),XIC(e)]OTE(f);"
    win.undo()
    assert tab.current_rungs()[0].text == THREE


def test_level_start_copy_and_insert(win, tmp_l5x):
    tab = _tab_with(win, tmp_l5x, THREE)
    lv = tab.ladder
    lv.select_element(0, (1, 1), "leg")
    assert lv.selected_element_text() == "XIC(c)XIC(d)"
    # un'istruzione dalla palette va all'inizio del livello selezionato
    assert tab._insertion_point() == (0, (1, 1), 0)
    # "Aggiungi livello" con un livello selezionato aggiunge un livello allo stesso ramo
    tab.add_level_selected()
    assert tab.current_rungs()[0].text == "XIC(a)[XIC(b),XIC(c)XIC(d),XIC(e),]OTE(f);"


def test_click_branch_end_selects_whole_height_and_slides(win, tmp_l5x):
    tab = _tab_with(win, tmp_l5x, "XIC(a)[XIC(b),XIC(c)]XIC(d)OTE(f);")
    lv = tab.ladder
    _click_hit(lv, 0, "bend", (1,))
    assert lv.elem_sel[2] == "bend"
    assert lv.selected_element() == (0, (1,), "branch")
    lv.grab()
    # trascinata dopo XIC(d): XIC(d) entra nel primo livello e la fine resta selezionata
    tab.handle_drop(0, [], 3, {"rung": 0, "path": [1], "leg": "end"})
    assert tab.current_rungs()[0].text == "XIC(a)[XIC(b)XIC(d),XIC(c)]OTE(f);"
    assert lv.elem_sel[2] == "bend" and lv.elem_sel[1] == (1,)
    # Canc con la fine selezionata elimina il ramo intero
    tab.delete_selected()
    assert tab.current_rungs()[0].text == "XIC(a)OTE(f);"


def test_drag_from_level_start_moves_branch_start(win, tmp_l5x):
    tab = _tab_with(win, tmp_l5x, "XIC(a)[XIC(b),XIC(c),XIC(e)]OTE(f);")
    lv = tab.ladder
    _click_hit(lv, 0, "bstart", (1, 2))
    # il trascinamento dell'inizio sposta l'inizio dell'intero ramo
    tab.handle_drop(0, [], 0, {"rung": 0, "path": [1], "leg": "start"})
    assert tab.current_rungs()[0].text == "[XIC(a)XIC(b),XIC(c),XIC(e)]OTE(f);"
    assert lv.selected_element() == (0, (0,), "branch")
