from __future__ import annotations

from conftest import load
from l5x.document import Document, RoutineKey
from l5x.edit import RungData, current_rungs, rll_patches, st_patches
from l5x.fileio import FileStamp
from l5x.rawxml import apply_patches
from sync.diff import ADDED, DELETED, MODIFIED, SAME, diff_documents, diff_sequence
from sync.watcher import IDLE, PENDING, READY, StableChangeDetector

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")


def test_diff_sequence_statuses():
    old = ["a", "b", "c", "d"]
    new = ["a", "B", "x", "c"]
    st = [(e.status, e.old_index, e.new_index) for e in diff_sequence(old, new, old, new)]
    assert st[0] == (SAME, 0, 0)
    assert (DELETED, 3, None) in st
    assert sum(s == ADDED for s, _, _ in st) + sum(s == MODIFIED for s, _, _ in st) == 2
    assert (SAME, 2, 3) in st


def test_diff_documents_rll_and_st():
    doc = load("controller_full.L5X")
    rungs = current_rungs(doc.routine(MAIN))
    rungs[1] = RungData("XIC(Start)OTE(Lampada);")
    rungs.insert(3, RungData("XIC(a)OTE(b);"))
    del rungs[6]
    new = apply_patches(doc.data, rll_patches(doc, doc.routine(MAIN), rungs))
    d2 = Document(new)
    lines = list(d2.routine(SEQ).lines)
    lines[4] = "\t\t\tPasso := 99;"
    new = apply_patches(d2.data, st_patches(d2, d2.routine(SEQ), lines))
    d3 = Document(new)
    diffs = diff_documents(doc, d3)
    assert set(diffs) == {MAIN, SEQ}
    m = diffs[MAIN]
    counts = {s: sum(e.status == s for e in m.entries) for s in (SAME, ADDED, MODIFIED, DELETED)}
    assert counts == {SAME: 6, ADDED: 1, MODIFIED: 1, DELETED: 1}
    deleted = next(e for e in m.entries if e.status == DELETED)
    assert m.old_rungs[deleted.old_index].text == doc.routine(MAIN).rungs[5].text
    s = diffs[SEQ]
    assert [e.status for e in s.entries].count(MODIFIED) == 1
    assert diff_documents(doc, Document(doc.data)) == {}


def test_diff_routine_added_and_removed():
    doc = load("controller_full.L5X")
    d2 = Document(doc.data.replace(b'<Routine Name="Main" Type="RLL">', b'<Routine Name="Main2" Type="RLL">'))
    diffs = diff_documents(doc, d2)
    assert diffs[RoutineKey("Program", "Ausiliari", "Main")].status == "deleted"
    added = diffs[RoutineKey("Program", "Ausiliari", "Main2")]
    assert added.status == "added" and all(e.status == ADDED for e in added.entries)


def test_stable_change_detector():
    a, b, c = FileStamp(1, 10), FileStamp(2, 10), FileStamp(3, 12)
    d = StableChangeDetector(debounce=0.4)
    d.mark_loaded(a)
    assert d.observe(a, 0.0) == IDLE
    assert d.observe(b, 1.0) == PENDING
    assert d.observe(b, 1.2) == PENDING
    assert d.observe(c, 1.3) == PENDING  # ancora in scrittura: si riparte
    assert d.observe(c, 1.6) == PENDING
    assert d.observe(c, 1.71) == READY
    d.retry(2.0, delay=1.0)  # lettura fallita
    assert d.observe(c, 2.5) == PENDING
    assert d.observe(c, 3.01) == READY
    d.mark_loaded(c)
    assert d.observe(c, 4.0) == IDLE
    # file momentaneamente assente durante una sostituzione atomica
    assert d.observe(None, 5.0) == PENDING
    assert d.observe(None, 9.0) == PENDING
    assert d.observe(FileStamp(4, 12), 9.1) == PENDING
    assert d.observe(FileStamp(4, 12), 9.6) == READY
