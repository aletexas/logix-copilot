"""Alias accanto al tag, icone, pagina iniziale, menu delle schede, scheda attiva, ricerca automatica."""

from __future__ import annotations

import pytest

from conftest import load
from l5x.document import RoutineKey
from l5x.search import base_tag

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPoint, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from test_gui import qapp, until, wait  # noqa: E402,F401

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
ALLARMI = RoutineKey("Program", "MainProgram", "Allarmi")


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


def test_alias_target_and_rendering():
    from test_ladder_layout import M
    from ui.ladder_layout import LadderContext, layout_rung
    doc = load("routine_context.L5X")
    assert doc.alias_target("Reset", ALLARMI) == "Local:1:I.Data.3"
    assert doc.alias_target("Allarme_Generale", ALLARMI) is None
    ctx = LadderContext(alias=lambda op: doc.alias_target(op, ALLARMI),
                        describe=lambda op: doc.lookup_description(op, ALLARMI))
    lay = layout_rung("XIC(Reset)MOV(Reset,Dest);", ctx, M)
    texts = [(o.text, o.role) for o in lay.ops if o.kind == "text"]
    assert ("Reset", "op") in texts and ("<Local:1:I.Data.3>", "alias") in texts
    assert sum(1 for t, r in texts if r == "alias") == 2  # contatto e operando del box
    # dall'alto: commento del tag, nome del tag, indirizzo dell'alias, poi il simbolo
    desc = next(o for o in lay.ops if o.kind == "text" and o.role == "desc")
    name = next(o for o in lay.ops if o.kind == "text" and o.text == "Reset")
    al = next(o for o in lay.ops if o.kind == "text" and o.role == "alias")
    sym = next(o for o in lay.ops if o.kind == "contact")
    assert desc.y < name.y < al.y < sym.y


def test_base_tag():
    assert base_tag("Timer[0].DN") == "Timer"
    assert base_tag("Pompa1.Speed") == "Pompa1"
    assert base_tag("Local:1:I.Data.0") == "Local:1:I"
    assert base_tag("Program:Main.Passo") == "Program:Main.Passo"


def test_toolbar_icons_welcome_and_tab_style(win, tmp_l5x):
    for a in (win.a_open, win.a_save, win.a_refresh, win.a_prev, win.a_next):
        assert not a.icon().isNull()
    _open(win, tmp_l5x("controller_full.L5X"))
    sub = win.welcome.subtitle
    wait(50)
    # il testo della pagina iniziale ha l'altezza che gli serve (non è più compresso)
    assert sub.height() >= sub.heightForWidth(sub.width()) - 1
    win.open_routine(MAIN)
    css = win.tabs.tabBar().styleSheet()
    assert "QTabBar::tab:selected" in css and "border-top: 3px solid" in css
    win.set_dark(True)
    assert win.tabs.tabBar().styleSheet() != css  # i colori seguono il tema
    win.set_dark(False)


def test_tab_context_menu_actions(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    for name in ("MainRoutine", "Sequenza", "Regolazione"):
        win.open_routine(RoutineKey("Program", "MainProgram", name))
    win.open_tags()
    assert win.tabs.count() == 4
    win.close_tabs(keep=1)
    assert win.tabs.count() == 1 and win.tabs.currentWidget().key.name == "Sequenza"
    win.open_routine(MAIN)
    win.close_tabs()
    assert win.tabs.count() == 0 and win.center.currentWidget() is win.welcome


def _click_tag(view, operand):
    from ui.ladder_view import LEAD, LEFT
    for it in view.items:
        for x, y, w, h, op, kind, g in it.layout.hits:
            if kind == "tag" and op == operand:
                lx = LEFT + LEAD + x + w / 2 + (view._delta(it) if g else 0)
                ly = it.body_y + y + h / 2
                px = QPoint(int(lx * view.zoom - view.horizontalScrollBar().value()),
                            int(ly * view.zoom - view.verticalScrollBar().value()))
                QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, px)
                return True
    return False


def test_click_on_tag_runs_auto_search(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    wait(50)
    sp = win.search_panel
    assert not sp.auto.isChecked()
    assert _click_tag(tab.ladder, "Start")
    assert sp.hits == []  # senza spunta non succede niente
    sp.auto.setChecked(True)
    assert win.settings.value("auto_search", type=bool)
    assert _click_tag(tab.ladder, "T_Ritardo.DN")
    assert sp.query.text() == "T_Ritardo" and sp.mode.currentIndex() == 1 and sp.hits
    assert win.bottom.currentWidget() is sp and win.vsplit.sizes()[1] > 0
    assert _click_tag(tab.ladder, "Livello")  # operando dentro un box (GRT)
    assert sp.query.text() == "Livello"


def test_tree_needs_double_click_to_open(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tree = win.tree
    item = tree.item_for(MAIN)
    tree._on_click(item)  # clic singolo: nessuna scheda nuova
    assert win.tabs.count() == 0
    tree.activate(item)  # doppio clic / Invio: apre
    assert win.tabs.count() == 1
    seq = RoutineKey("Program", "MainProgram", "Sequenza")
    tree.activate(tree.item_for(seq))
    assert win.tabs.currentWidget().key == seq
    tree._on_click(tree.item_for(MAIN))  # clic singolo su una routine già aperta: passa alla sua scheda
    assert win.tabs.currentWidget().key == MAIN and win.tabs.count() == 2
