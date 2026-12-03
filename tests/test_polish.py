"""Correzioni della critique: testi, legenda, due livelli di evidenziazione, spazio, conflitti."""

from __future__ import annotations

import pytest

from conftest import write_external
from l5x.document import RoutineKey
from l5x.edit import RungData
from l5x.fileio import read_bytes

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402

from test_gui import qapp, until, wait  # noqa: E402,F401

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")


@pytest.fixture
def win(qapp, tmp_path):
    from ui.main_window import MainWindow
    w = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    w.confirm_discard = lambda: "discard"
    w.resize(1366, 768)
    w.show()
    yield w
    w.close()
    w.deleteLater()
    wait(20)


def _open(w, path):
    w.open_path(path)
    assert until(lambda: w.session is not None and w.session.doc is not None and not w.loader.busy)


def test_labels_are_unambiguous(win):
    assert win.a_next.text() == "Differenza successiva" and win.a_prev.text() == "Differenza precedente"
    # i comandi sui rung non sono più nella barra: stanno nel menu del tasto destro e nel menu Rung
    texts = [a.text() for a in win.toolbar.actions() if not a.isSeparator()]
    assert texts == ["&Apri…", "&Salva", "&Ricarica", "Differenza precedente", "Differenza successiva",
                     "Accetta modifiche", "Segui Claude"]
    assert win.a_next.icon().isNull() is False
    # l'aggiornamento automatico non è più nella barra: resta nel menu File, lo stato è nel suggerimento
    assert not any(isinstance(w, QtWidgets.QCheckBox) for w in win.toolbar.findChildren(QtWidgets.QWidget))
    assert "attivo" in win.a_refresh.toolTip()
    win.a_auto.trigger()
    assert not win.a_auto.isChecked() and win.settings.value("auto_refresh", type=bool) is False
    assert "disattivato" in win.a_refresh.toolTip()


def test_toolbar_icons_have_both_themes_and_disabled_state():
    from PySide6.QtGui import QIcon
    from ui.icons import PALETTE_ICONS, TOOLBAR_ICONS, toolbar_icon
    for name in TOOLBAR_ICONS + PALETTE_ICONS:
        for dark in (False, True):
            ic = toolbar_icon(name, dark)
            normal = ic.pixmap(20, 20).toImage()
            off = ic.pixmap(20, 20, QIcon.Mode.Disabled).toImage()
            assert not normal.isNull() and normal.size().width() == 20
            # la versione attiva è a colori, quella disattivata grigia
            coloured = [normal.pixelColor(x, y) for x in range(20) for y in range(20)
                        if normal.pixelColor(x, y).alpha() > 200]
            assert any(c.hsvSaturation() > 120 for c in coloured), name
            assert all(off.pixelColor(x, y).hsvSaturation() < 10 for x in range(20) for y in range(20)
                       if off.pixelColor(x, y).alpha() > 0), name


def test_welcome_and_collapsed_bottom_panel(win, tmp_l5x):
    assert win.center.currentWidget() is win.welcome and win.welcome.open_btn.isVisible()
    assert win.vsplit.sizes()[1] == 0  # pannello in basso chiuso: lo spazio va alla ladder
    _open(win, tmp_l5x("controller_full.L5X"))
    assert win.center.currentWidget() is win.welcome and not win.welcome.open_btn.isVisible()
    assert "routine" in win.welcome.subtitle.text()
    win.open_routine(MAIN)
    assert win.center.currentWidget() is win.tabs
    win.log("prova")
    assert "Messaggi (" in win.msg_btn.text() and win.flash_text == "prova"
    win.toggle_bottom()
    assert win.vsplit.sizes()[1] > 0 and win.msg_btn.text() == "Nascondi pannello"


def test_local_edit_keeps_external_marker_and_legend(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(MAIN)
    write_external(path, read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)"))
    assert until(lambda: MAIN in win.diffs)
    assert "modificato su disco" in tab.legend.text()
    cur = tab.current_rungs()
    cur[0] = RungData("XIC(Start)OTE(Motor);", cur[0].comment)
    tab.apply_rungs(cur, "x")
    by_idx = {it.rung_index: it for it in tab.ladder.items}
    assert by_idx[0].status == "l_modified" and by_idx[0].ext_status == "same"
    assert by_idx[2].status == "modified" and by_idx[2].ext_status == "modified"  # la modifica su disco resta visibile
    legend = tab.legend.text()
    assert "modificato da te" in legend and "modificato su disco" in legend and "aggiunto su disco" not in legend


def test_box_rows_only_reserve_description_space_where_needed():
    from test_ladder_layout import M
    from ui.ladder_layout import LadderContext, layout_rung
    with_desc = layout_rung("MOV(Src,Dst);", LadderContext(describe=lambda op: "desc" if op == "Src" else None), M)
    none = layout_rung("MOV(Src,Dst);", LadderContext(), M)
    both = layout_rung("MOV(Src,Dst);", LadderContext(describe=lambda op: "desc"), M)
    assert none.h < with_desc.h < both.h


def test_conflict_view_lists_only_differences(qapp):
    from ui.compare_dialog import ConflictDialog, as_items
    disk = as_items(rungs=[RungData("XIC(a)OTE(b);"), RungData("XIC(c)OTE(d);", {"": "nota"}),
                           RungData("NOP();")])
    mine = as_items(rungs=[RungData("XIC(a)OTE(b);"), RungData("XIC(c)OTL(d);", {"": "nota"}),
                           RungData("XIC(z)OTE(y);")])
    dlg = ConflictDialog(None, "P/R", "La routine è stata modificata anche su disco", mine, disk, "RLL")
    v = dlg.view
    assert [v.list.item(i).text() for i in range(v.list.count())] == ["Rung 1 · modificato", "Rung 2 · modificato"]
    assert "2 rung diversi" in v.summary.text()
    html = v.mine_text.toHtml()
    assert "OTL" in html and "font-weight" in html  # la parte cambiata è evidenziata
    assert v.mine_view.items[0].text == "XIC(c)OTL(d);" and v.disk_view.items[0].text == "XIC(c)OTE(d);"
    v.list.setCurrentRow(1)
    assert v.mine_view.items[0].text == "XIC(z)OTE(y);"
    dlg.deleteLater()


def test_rung_editor_underlines_error(qapp):
    from ui.ladder_layout import LadderContext
    from ui.rung_editor import RungEditDialog
    d = RungEditDialog(None, "x", "0", "XIC(a)[OTE(b);", LadderContext(), lambda n: None)
    sels = d.text.extraSelections()
    assert sels and sels[0].cursor.selectionStart() == 6  # il '[' non chiuso
    d.deleteLater()


def test_accept_button_returns_to_normal_view(win, tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    _open(win, path)
    tab = win.open_routine(MAIN)
    assert win.a_clear in win.toolbar.actions() and win.a_clear.text() == "Accetta modifiche"
    assert not win.a_clear.icon().isNull() and not win.a_clear.isEnabled()
    write_external(path, read_bytes(path).replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)"))
    assert until(lambda: MAIN in win.diffs)
    assert win.a_clear.isEnabled() and any(it.status != "same" for it in tab.ladder.items)
    cur = tab.current_rungs()
    cur[0] = RungData("XIC(Start)OTE(Motor);", cur[0].comment)
    tab.apply_rungs(cur, "x")
    win.a_clear.trigger()
    # ok alle modifiche su disco: vista normale; le tue modifiche non salvate restano evidenziate
    assert win.diffs == {} and not win.a_clear.isEnabled()
    assert {it.status for it in tab.ladder.items} == {"same", "l_modified"}
    assert all(it.ext_status == "same" for it in tab.ladder.items)
    assert "su disco" not in tab.legend.text() and "modificato da te" in tab.legend.text()


def test_rung_commands_in_context_menu_with_icons(win, tmp_l5x):
    from PySide6.QtCore import QPointF
    _open(win, tmp_l5x("controller_full.L5X"))
    tab = win.open_routine(MAIN)
    lv = tab.ladder
    i = next(k for k, it in enumerate(lv.items) if it.rung_index == 1)
    lv.ensure_visible(i, top=True)
    lv.select_index(i, scroll=False)
    it = lv.items[i]
    menu = lv.context_menu(QPointF(lv.rail_right() * lv.zoom - lv.horizontalScrollBar().value() - 6,
                                   (it.body_y + it.layout.wire_y) * lv.zoom - lv.verticalScrollBar().value()))
    by_text = {a.text(): a for a in menu.actions()}
    names = ("Nuovo rung sopra…", "Nuovo rung sotto…", "Modifica rung…", "Elimina rung", "Sposta su", "Sposta giù")
    for name in names:
        assert not by_text[name].icon().isNull(), name
    menu.deleteLater()
    for a in (win.r_above, win.r_below, win.r_edit, win.r_del, win.r_up, win.r_down):
        assert not a.icon().isNull()  # menu Rung
    # le icone seguono il tema
    light = tab.a_add_above.icon().cacheKey()
    win.set_dark(True)
    assert tab.a_add_above.icon().cacheKey() != light
    win.set_dark(False)


def test_app_icon_drawn_at_every_ico_size(qapp):
    from ui.icons import APP_ICON_SIZES, app_icon
    ic = app_icon()
    assert sorted(s.width() for s in ic.availableSizes()) == sorted(APP_ICON_SIZES)
    for size in (16, 24, 256):  # al centro la bobina: pallino arancio a 16/24 px, stella chiara nei formati grandi
        c = ic.pixmap(size, size).toImage().pixelColor(size // 2, size // 2)
        assert c.alpha() == 255 and c.red() > 200 and c.blue() < (240 if size == 256 else 120), (size, c.name())
    assert ic.pixmap(256, 256).toImage().pixelColor(0, 0).alpha() == 0  # angoli trasparenti
