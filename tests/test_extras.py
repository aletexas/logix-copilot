"""Fase 4: ricerca globale, riferimenti dei tag, elenco tag, XML grezzo, tema scuro."""

from __future__ import annotations

import pytest

from conftest import REAL_FILES, file_id, load
from l5x.document import Document, RoutineKey
from l5x.edit import RungData
from l5x.search import make_pattern, search

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402

from test_gui import qapp, until, wait  # noqa: E402,F401

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
AUX = RoutineKey("Program", "Ausiliari", "Main")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")


def test_tag_references_are_whole_identifiers():
    doc = load("controller_full.L5X")
    hits = search(doc, "Start", tags=True)
    where = {(h.key.name, h.kind, h.index) for h in hits}
    assert ("MainRoutine", "rung", 0) in where and ("MainRoutine", "rung", 1) in where
    assert ("Sequenza", "line", 3) in where
    r0 = next(h for h in hits if h.key == MAIN and h.index == 0)
    assert r0.instructions == ["XIC"]
    # "Pompa1" trova Pompa1.Speed / Pompa1.Cmd, ma non un membro omonimo di un altro tag
    p = search(doc, "pompa1", tags=True)
    assert {h.key.name for h in p} == {"MainRoutine", "Sequenza", "Main"}
    assert next(h for h in p if h.key == MAIN and h.index == 2).instructions == ["MOV"]
    pat = make_pattern("Cmd", tags=True)
    assert not pat.search("Pompa1.Cmd") and pat.search("Cmd[2]") and pat.search("XIC(Cmd)")


def test_text_search_options_and_comments():
    doc = load("controller_full.L5X")
    assert any(h.kind == "comment" and h.key == MAIN for h in search(doc, "autoritenuta"))
    assert not search(doc, "autoritenuta", comments=False)
    assert search(doc, "xic(start)") and not search(doc, "xic(start)", case=True)
    assert len(search(doc, "Passo", whole=True)) == len(search(doc, "Passo"))
    assert not search(doc, "Pass", whole=True)
    assert search(doc, "") == []


def test_search_sees_unsaved_edits():
    doc = load("controller_full.L5X")
    edited = {AUX: [RungData("XIC(Unico_Tag_Nuovo)OTE(x);")]}
    hits = search(doc, "Unico_Tag_Nuovo", tags=True,
                  rungs_of=lambda k: edited.get(k) or [RungData.from_rung(g) for g in doc.routine(k).rungs])
    assert [(h.key, h.index, h.instructions) for h in hits] == [(AUX, 0, ["XIC"])]


@pytest.mark.skipif(not REAL_FILES, reason="file reali non presenti")
@pytest.mark.parametrize("path", REAL_FILES, ids=file_id)
def test_search_real_files_fast(path):
    import time
    doc = Document(path.read_bytes())
    tag = doc.controller_tags[0].name
    t0 = time.perf_counter()
    hits = search(doc, tag, tags=True)
    assert time.perf_counter() - t0 < 2.0
    assert all(h.text for h in hits)


@pytest.fixture
def win(qapp, tmp_path):
    from ui.main_window import MainWindow
    w = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    w.confirm_discard = lambda: "discard"
    w.resize(1400, 900)
    w.show()
    yield w
    w.set_dark(False)
    w.close()
    w.deleteLater()
    wait(20)


def _open(w, path):
    w.open_path(path)
    assert until(lambda: w.session is not None and w.session.doc is not None and not w.loader.busy)


def test_search_panel_and_navigation(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    win.find_references("Lampada")
    sp = win.search_panel
    assert sp.mode.currentIndex() == 1 and sp.results.topLevelItemCount() == len(sp.hits) > 0
    assert "risultati" in sp.count.text()
    rung_hit = next(i for i, h in enumerate(sp.hits) if h.key == AUX and h.index == 0)
    sp._activate(sp.results.topLevelItem(rung_hit))
    tab = win.current_tab()
    assert tab.key == AUX and tab.ladder.selected_rung_indexes() == [0]
    sp.focus_query("Passo := 10", tags=False)
    sp.run_search()
    line_hit = next(i for i, h in enumerate(sp.hits) if h.kind == "line")
    sp._activate(sp.results.topLevelItem(line_hit))
    tab = win.current_tab()
    assert tab.key == SEQ and tab.st.textCursor().selectedText() == "Passo := 10"


def test_tag_view_filter_and_refs(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    tv = win.open_tags().tag_view
    total = tv.table.rowCount()
    assert total == len(tv.tags) >= 15
    tv.filter.setText("pompa")
    visible = [tv.table.item(r, 0).text() for r in range(total) if not tv.table.isRowHidden(r)]
    assert "Pompa1" in visible and "Start" not in visible
    tv.filter.setText("")
    tv.scope.setCurrentText("AOI Valvola")
    visible = [tv.table.item(r, 0).text() for r in range(total) if not tv.table.isRowHidden(r)]
    assert set(visible) == {"EnableIn", "EnableOut", "Cmd_Apri", "FC_Aperta", "Uscita", "Allarme", "T_Timeout"}
    row = next(r for r in range(total) if tv.table.item(r, 0).text() == "Cmd_Apri")
    tv._activate(row, 0)
    assert win.search_panel.query.text() == "Cmd_Apri" and win.search_panel.hits


def test_xml_view_and_dark_theme(win, tmp_l5x, monkeypatch):
    from ui import xml_dialog
    from ui.theme import THEME
    _open(win, tmp_l5x("controller_full.L5X"))
    r = win.session.doc.routine(MAIN)
    xml = xml_dialog.routine_xml(win.session.doc, r)
    assert xml.startswith('<Routine Name="MainRoutine" Type="RLL">') and xml.endswith("</Routine>")
    assert "<![CDATA[[XIC(Start) ,XIC(Motor) ]XIO(Stop)OTE(Motor);]]>" in xml
    shown = []
    monkeypatch.setattr(xml_dialog.XmlDialog, "exec", lambda self: shown.append(self.view.toPlainText()))
    win.open_routine(MAIN)
    win.show_xml(None)
    assert shown and shown[0] == xml
    light_bg = THEME.background.name()
    tab = win.open_routine(SEQ)
    win.set_dark(True)
    assert THEME.dark and THEME.background.name() != light_bg
    tab.st.grab()
    win.open_routine(MAIN).ladder.grab()
    assert win.settings.value("dark", type=bool)
    win.set_dark(False)
    assert THEME.background.name() == light_bg
