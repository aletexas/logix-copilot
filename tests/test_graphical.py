"""Modifica grafica dei rung (operazioni sull'AST, zone cliccabili, palette, trascinamento) e valori dal file."""

from __future__ import annotations

import pytest

from conftest import load
from l5x import rung_edit as re_
from l5x.document import RoutineKey
from l5x.edit import RungData
from l5x.fileio import read_bytes
from l5x.values import as_bool, parse_int, walk

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
AUX = RoutineKey("Program", "Ausiliari", "Main")


# ------------------------------------------------------------------ operazioni sul testo del rung

def test_insert_remove_move():
    t = "XIC(a)XIO(b)OTE(c);"
    assert re_.insert(t, (), 1, "XIC(n)") == "XIC(a)XIC(n)XIO(b)OTE(c);"
    assert re_.insert(t, (), 3, "TON(T1,?,?)") == "XIC(a)XIO(b)OTE(c)TON(T1,?,?);"
    assert re_.remove(t, (1,)) == "XIC(a)OTE(c);"
    assert re_.move(t, (0,), (), 2) == "XIO(b)XIC(a)OTE(c);"
    assert re_.move(t, (2,), (), 0) == "OTE(c)XIC(a)XIO(b);"
    assert re_.remove("XIC(a);", (0,)) == ";"


def test_branch_operations_preserve_untouched_spacing():
    t = "[XIC(AUT) ,XIC(MAN) XIC(clock) ]OTE(LMP);"
    # inserimento nel secondo livello del ramo (percorso di serie (0, 1))
    assert re_.insert(t, (0, 1), 2, "XIO(x)") == "[XIC(AUT) ,XIC(MAN) XIC(clock)XIO(x) ]OTE(LMP);"
    assert re_.wrap_in_branch("XIC(a)OTE(c);", (0,)) == "[XIC(a),]OTE(c);"
    assert re_.add_level("[XIC(a),XIC(b)]OTE(c);", (0,)) == "[XIC(a),XIC(b),]OTE(c);"
    assert re_.remove_level("[XIC(a),XIC(b)]OTE(c);", (0,), 1) == "XIC(a)OTE(c);"
    # spostare un elemento dentro un ramo e fuori
    assert re_.move("XIC(a)[XIC(b),XIC(c)]OTE(d);", (0,), (1, 1), 0) == "[XIC(b),XIC(a)XIC(c)]OTE(d);"
    assert re_.move("[XIC(b),XIC(c)]OTE(d);", (0, 1, 0), (), 0) == "XIC(c)[XIC(b),]OTE(d);"
    with pytest.raises(re_.RungEditError):
        re_.move("[XIC(b),XIC(c)]OTE(d);", (0,), (0, 0), 0)  # un ramo dentro se stesso


def test_take_set_operands_templates():
    rest, frag = re_.take("XIC(a)[XIC(b),XIC(c)]OTE(d);", (1,))
    assert rest == "XIC(a)OTE(d);" and frag == "[XIC(b),XIC(c)]"
    assert re_.set_operands("TON(T1,?,?);", (0,), ["T2", "1000", "0"]) == "TON(T2,1000,0);"
    assert re_.template("TON") == "TON(?,?,?)"
    assert re_.template("Ramo") == "[,]"
    assert re_.template("JSR") == "JSR(?,0)"
    assert re_.template("Valvola", ["Cmd_Apri", "FC_Aperta"]) == "Valvola(?,?,?)"
    assert re_.operand_labels("TON", 3) == ["Timer", "Preset", "Accum"]
    assert re_.operand_labels("Valvola", 3, ["Cmd_Apri", "FC_Aperta"]) == ["Valvola", "Cmd_Apri", "FC_Aperta"]


# ------------------------------------------------------------------ valori dal file

def test_value_parsing_and_lookup():
    assert parse_int("16#00ff") == 255 and parse_int("2#1010_0000") == 160 and parse_int("-12") == -12
    assert parse_int("1.5") is None and as_bool("1") and not as_bool("0") and as_bool("0.5")
    tree = {"pre": "3000", "arr": {"[0]": "5", "[1]": {"x": "1"}}, "w": "6"}
    assert walk(tree, ".PRE") == "3000" and walk(tree, ".Arr[1].X") == "1" and walk(tree, ".W.1") == "1"
    assert walk(tree, ".Arr[i]") is None and walk(tree, ".Arr") is None
    doc = load("controller_full.L5X")
    assert doc.value_of("T_Ritardo.PRE", MAIN) == "5000"
    assert doc.value_of("Livello", MAIN) == "0.0"
    assert doc.value_of("Passo", MAIN) == "0"
    assert doc.value_of("Passo.0", MAIN) == "0"
    assert doc.value_of("Inesistente", MAIN) is None and doc.value_of("5000", MAIN) is None
    assert "Nov" in doc.export_date


def test_values_drive_contacts_and_boxes():
    from test_ladder_layout import M
    from ui.ladder_layout import LadderContext, layout_rung
    vals = {"A": "1", "B": "1", "C": "0", "T1.PRE": "2500", "T1.ACC": "120", "T1.DN": "1", "T1.EN": "0"}
    ctx = LadderContext(value=lambda op: vals.get(op))
    lay = layout_rung("XIC(A)XIO(B)XIC(C)XIC(Z)OTE(A);", ctx, M)
    syms = [o for o in lay.ops if o.kind in ("contact", "coil")]
    # XIC a 1 vero, XIO a 1 falso, XIC a 0 falso, senza valore nessuno stato, bobina a 1 eccitata
    assert [o.role for o in syms] == ["on", "off", "off", "label", "on"] or \
        [o.role for o in syms] == ["on", "off", "off", None, "on"]
    box = layout_rung("TON(T1,?,?);", ctx, M)
    texts = [o.text for o in box.ops if o.kind == "text"]
    assert "= 2500" in texts and "= 120" in texts
    outs = {o.text: o.role for o in box.ops if o.kind == "text" and o.text in ("(EN)", "(DN)")}
    assert outs == {"(EN)": "out", "(DN)": "out_on"}


def test_layout_hits_and_slots():
    from test_ladder_layout import M
    from ui.ladder_layout import LadderContext, layout_rung
    lay = layout_rung("XIC(a)[XIC(b),XIO(c)]OTE(d);", LadderContext(), M)
    paths = {(h[4], h[5]) for h in lay.hits}
    assert {((0,), "ins"), ((1,), "branch"), ((1, 0, 0), "ins"), ((1, 1, 0), "ins"), ((2,), "ins")} <= paths
    slots = {(s[2], s[3]) for s in lay.slots}
    assert {((), 0), ((), 1), ((), 2), ((), 3), ((1, 0), 0), ((1, 0), 1), ((1, 1), 1)} <= slots
    empty = layout_rung(";", LadderContext(), M)
    assert [(s[2], s[3]) for s in empty.slots] == [((), 0)]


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


def test_palette_insert_with_operands_and_save(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(AUX)
    assert win.palette.buttons[0].isEnabled()
    tab._ask_operands = lambda mn, ops: ["Stop"] if mn == "XIO" else None
    tab.ladder.select_element(0, (0,))  # XIC(Motor) del primo rung
    win._palette_insert("XIO")
    assert tab.current_rungs()[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"
    assert tab.ladder.selected_element() == (0, (1,), "ins")
    # annullare l'editor degli operandi non inserisce niente
    tab._ask_operands = lambda mn, ops: None
    win._palette_insert("TON")
    assert tab.current_rungs()[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"
    win.undo()
    assert tab.current_rungs()[0].text == "XIC(Motor)OTE(Lampada);"
    win.redo()
    assert win.save()
    from l5x.document import Document
    assert Document(read_bytes(path)).routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"


def test_drop_move_parallel_and_delete_element(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(AUX)
    # sposta l'ONS del rung 1 in fondo al rung 0
    tab.handle_drop(0, [], 2, {"rung": 1, "path": [1]})
    assert tab.current_rungs()[0].text == "XIC(Motor)OTE(Lampada)ONS(Ons_Msg);"
    assert tab.current_rungs()[1].text == "XIC(Pompa1.Running)ADD(Passo,1,Passo);"
    # stesso rung: riporta l'ONS prima della bobina
    tab.handle_drop(0, [], 1, {"rung": 0, "path": [2]})
    assert tab.current_rungs()[0].text == "XIC(Motor)ONS(Ons_Msg)OTE(Lampada);"
    # nuova istruzione rilasciata sotto l'ultimo rung: rung nuovo
    tab._ask_operands = lambda mn, ops: ["Start"]
    tab.handle_drop(None, [], 0, {"new": "XIC"})
    assert tab.current_rungs()[-1].text == "XIC(Start);"
    # metti in parallelo e aggiungi un livello
    tab.ladder.select_element(0, (0,))
    tab.wrap_selected()
    assert tab.current_rungs()[0].text == "[XIC(Motor),]ONS(Ons_Msg)OTE(Lampada);"
    tab.handle_drop(0, [0, 1], 0, {"new": "XIC"})
    assert tab.current_rungs()[0].text == "[XIC(Motor),XIC(Start)]ONS(Ons_Msg)OTE(Lampada);"
    tab.ladder.select_element(0, (1,))
    tab.delete_selected()  # con un elemento selezionato Canc elimina l'elemento, non il rung
    assert tab.current_rungs()[0].text == "[XIC(Motor),XIC(Start)]OTE(Lampada);"
    assert len(tab.current_rungs()) == 3


def test_double_click_edits_operands(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    tab._ask_operands = lambda mn, ops: ["T_Ritardo", "8000", "0"] if mn == "TON" else None
    tab.edit_element(1, [2, 1, 0])  # TON nel secondo livello del ramo
    assert tab.current_rungs()[1].text == "XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,8000,0)];"


def test_readonly_routine_refuses_graphical_edits(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(RoutineKey("Program", "Ausiliari", "InModifica"))
    assert not tab.ladder.edit_enabled and not win.palette.buttons[0].isEnabled()
    tab.handle_drop(0, [], 0, {"new": "XIC"})
    tab.handle_drop(0, [], 0, {"rung": 1, "path": [0]})
    assert not win.session.has_changes


def test_view_values_toggle(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    box_texts = [o.text for it in tab.ladder.items for o in it.layout.ops if o.kind == "text"]
    assert "= 80.0" in box_texts  # Setpoint nel GRT
    assert "valori del file" in tab.legend.text()
    win.a_values.setChecked(False)
    win.set_values(False)
    box_texts = [o.text for it in tab.ladder.items for o in it.layout.ops if o.kind == "text"]
    assert "= 80.0" not in box_texts and "valori del file" not in tab.legend.text()
    win.a_values.setChecked(True)
    win.set_values(True)


def test_mouse_double_click_on_instruction_opens_operand_editor(win, tmp_l5x):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from ui.ladder_view import LEAD, LEFT
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    asked = []
    tab._ask_operands = lambda mn, ops: asked.append(mn) or ["T_Ritardo", "8000", "0"]
    lv = tab.ladder
    i = next(k for k, it in enumerate(lv.items) if it.rung_index == 1)
    it = lv.items[i]
    lv.ensure_visible(i, top=True)
    wait(20)
    x, y, w, h, _path, _kind, g = next(hh for hh in it.layout.hits if hh[4] == (2, 1, 0) and hh[5] == "ins")
    px = (LEFT + LEAD + x + (lv._delta(it) if g else 0.0) + w / 2) * lv.zoom - lv.horizontalScrollBar().value()
    py = (it.body_y + y + h / 2) * lv.zoom - lv.verticalScrollBar().value()
    QTest.mouseDClick(lv.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      QPoint(int(px), int(py)))
    assert asked == ["TON"]
    assert tab.current_rungs()[1].text == "XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,8000,0)];"


def _vp(lv, i, x_scene, y_scene):
    """Punto della viewport per coordinate di scena (prima del rung `i` reso visibile)."""
    from PySide6.QtCore import QPoint
    return QPoint(int(x_scene * lv.zoom - lv.horizontalScrollBar().value()),
                  int(y_scene * lv.zoom - lv.verticalScrollBar().value()))


def test_double_click_rung_text_only_and_comment_separately(win, tmp_l5x, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog
    from ui import rung_editor
    from ui.ladder_view import LEFT
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    lv = tab.ladder
    comments, dialogs = [], []
    tab._comment_dialog = lambda number, comment: comments.append((number, comment)) or "Avvio pompa\nriga 2"

    def fake_exec(dlg):
        dialogs.append(dlg)
        assert not hasattr(dlg, "comment")  # solo il testo neutro, niente campo commento
        dlg.text.setPlainText("[XIC(Start) ,XIC(Motor) ]XIO(Stop)XIO(Emerg)OTE(Motor);")
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(rung_editor.RungEditDialog, "exec", fake_exec)

    i = next(k for k, it in enumerate(lv.items) if it.rung_index == 0)
    it = lv.items[i]
    assert it.comment_lines
    lv.ensure_visible(i, top=True)
    wait(20)
    # doppio clic sul riquadro del commento: solo il commento
    QTest.mouseDClick(lv.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      _vp(lv, i, LEFT + 60, it.y + 6 + it.comment_h / 2))
    assert comments == [("0", "Marcia motore principale\ncon autoritenuta")] and not dialogs
    rd = tab.current_rungs()[0]
    assert rd.text == "[XIC(Start) ,XIC(Motor) ]XIO(Stop)OTE(Motor);" and rd.comment == {"": "Avvio pompa\nriga 2"}
    assert tab.undo_stack.undo_label == "Modifica commento"
    # doppio clic sul rung (fuori da istruzioni e commento): solo il testo, il commento resta
    i = next(k for k, it in enumerate(lv.items) if it.rung_index == 0)
    it = lv.items[i]
    QTest.mouseDClick(lv.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      _vp(lv, i, lv.rail_right() - 6, it.body_y + it.layout.wire_y))
    assert len(dialogs) == 1 and len(comments) == 1
    rd = tab.current_rungs()[0]
    assert rd.text.endswith("XIO(Emerg)OTE(Motor);") and rd.comment == {"": "Avvio pompa\nriga 2"}
    # svuotare il commento lo elimina
    tab._comment_dialog = lambda number, comment: ""
    tab.edit_comment(0)
    assert tab.current_rungs()[0].comment == {}


def test_right_click_on_rung_number_offers_comment_edit(win, tmp_l5x):
    from PySide6.QtCore import QPointF
    from ui.ladder_view import LEFT
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    lv = tab.ladder
    assert tab.a_comment.text() == "Modifica commento rung…"
    assert win.r_comment.text() == "Modifica commento rung… (Ctrl+M)"
    i = next(k for k, it in enumerate(lv.items) if it.rung_index == 1)  # rung senza commento
    it = lv.items[i]
    assert not it.comment_lines
    lv.ensure_visible(i, top=True)
    lv.select_index(i, scroll=False)
    wait(20)

    def menu_at(p):
        m = lv.context_menu(QPointF(p))
        texts = [x.text() for x in m.actions() if not x.isSeparator()]
        default = m.defaultAction().text() if m.defaultAction() else None
        m.deleteLater()
        return texts, default
    texts, default = menu_at(_vp(lv, i, LEFT / 2, it.body_y + it.layout.wire_y))
    assert texts[0] == "Modifica commento rung…" and default == "Modifica commento rung…"
    assert texts.count("Modifica commento rung…") == 1 and "Modifica rung…" in texts
    # sul corpo del rung il menu resta quello solito
    texts, default = menu_at(_vp(lv, i, lv.rail_right() - 6, it.body_y + it.layout.wire_y))
    assert texts[0] != "Modifica commento rung…" and default is None
    # la voce aggiunge il commento al rung selezionato
    tab._comment_dialog = lambda number, comment: "Uscita temporizzata" if (number, comment) == ("1", "") else None
    tab.a_comment.trigger()
    assert tab.current_rungs()[1].comment == {"": "Uscita temporizzata"}
    assert tab.current_rungs()[1].text == "XIC(Start)XIO(Stop)[OTE(Lampada),TON(T_Ritardo,5000,0)];"


def test_bit_instructions_show_ladder_symbols(win):
    from PySide6.QtCore import Qt
    from ui.palette import SYMBOLS
    by = {b.mnemonic: b for b in win.palette.buttons}
    for mn in SYMBOLS:
        assert not by[mn].icon().isNull()
        assert by[mn].toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert by["TON"].icon().isNull()


def test_lit_latch_coil_keeps_letter_readable(qapp):
    """OTL/OTU a 1: la lettera resta leggibile sopra il pallino verde (colore a contrasto)."""
    from ui.ladder_layout import LadderContext
    from ui.ladder_view import LEAD, LEFT, LadderView, RungItem
    from ui.theme import THEME
    for dark in (False, True):
        THEME.set_dark(dark)
        try:
            v = LadderView()
            v.resize(500, 120)
            v.set_items([RungItem("0", "N", "OTL(C)OTU(D);", "", rung_index=0)],
                        LadderContext(value=lambda op: "1"), keep_state=False)
            v.set_zoom(2.0)
            v.show()
            wait(20)
            img = v.viewport().grab().toImage()
            it = v.items[0]
            coils = [o for o in it.layout.ops if o.kind == "coil"]
            assert [(o.text, o.role) for o in coils] == [("L", "on"), ("U", "on")]
            for o in coils:
                cx = (LEFT + LEAD + o.x + (v._delta(it) if o.group else 0.0) + o.w / 2) * v.zoom
                cy = (it.body_y + o.y + o.h / 2) * v.zoom
                px = [img.pixelColor(int(cx + dx), int(cy + dy)) for dx in range(-5, 6) for dy in range(-7, 8)]
                letter = THEME.energized_text
                near = [c for c in px if abs(c.red() - letter.red()) + abs(c.green() - letter.green())
                        + abs(c.blue() - letter.blue()) < 60]
                green = [c for c in px if abs(c.green() - THEME.energized.green()) < 30 and c.green() > c.red() + 40]
                assert len(near) > 8 and len(green) > 20, (dark, o.text, len(near), len(green))
            v.deleteLater()
        finally:
            THEME.set_dark(False)
