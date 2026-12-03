"""Nomi delle istruzioni secondo la versione di Logix Designer, nell'interfaccia: palette, inserimento,
editor del rung, versione visibile, sola lettura per le versioni non supportate, avviso di incoerenza."""

from __future__ import annotations

import pytest

from conftest import FIXTURES, write_external

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QDialogButtonBox, QMessageBox  # noqa: E402

from l5x.document import RoutineKey  # noqa: E402
from l5x.edit import RungData  # noqa: E402
from l5x.instructions import dialect_for  # noqa: E402
from test_editing import win  # noqa: E402,F401
from test_gui import qapp, until, wait  # noqa: E402,F401
from ui.palette import GROUPS, InstructionPalette  # noqa: E402
from ui.rung_editor import RungEditDialog  # noqa: E402

AUX = RoutineKey("Program", "Ausiliari", "Main")
MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")
V33 = dialect_for(33)
V38 = dialect_for(38)


def _open(w, path):
    w.open_path(path)
    assert until(lambda: w.session is not None and w.session.doc is not None and not w.loader.busy)


def _versioned(tmp_path, revision: str | None, name: str = "controller_full.L5X") -> str:
    """Copia di un fixture con SoftwareRevision riscritto (None = attributo tolto)."""
    text = (FIXTURES / name).read_bytes().decode("utf-8")
    import re
    old = re.search(r'SoftwareRevision="[^"]*"', text).group(0)
    text = text.replace(old, f'SoftwareRevision="{revision}"' if revision is not None else "", 1)
    p = tmp_path / f"v_{revision}_{name}"
    p.write_bytes(text.encode("utf-8"))
    return str(p)


def _names(w) -> list[str]:
    return [b.mnemonic for b in w.palette.buttons]


# ------------------------------------------------------------------ palette

def test_palette_without_file_uses_iec_names(win):
    assert {"MOVE", "EQ", "GT", "LIMIT"} <= set(_names(win))
    assert "MOV" not in _names(win) and "Ramo" in _names(win)
    assert not win.lbl_version.isVisible()


def test_palette_follows_file_dialect(win, tmp_l5x, tmp_path):
    _open(win, tmp_l5x("controller_full.L5X"))  # 33.01
    assert [n for n in _names(win) if n in {"MOV", "EQU", "NEQ", "GRT", "GEQ", "LES", "LEQ", "LIM"}] == \
        ["EQU", "NEQ", "GRT", "GEQ", "LES", "LEQ", "LIM", "MOV"]
    assert not {"MOVE", "EQ", "NE", "GT", "GE", "LT", "LE", "LIMIT"} & set(_names(win))
    assert "Ramo" in _names(win) and len(_names(win)) == sum(len(g) for _n, g in GROUPS)
    # il testo e il clic dei pulsanti seguono il nome mostrato; il tooltip anche
    b = next(b for b in win.palette.buttons if b.mnemonic == "MOV")
    assert b.text() == "MOV" and b.toolTip().startswith("MOV")
    _open(win, _versioned(tmp_path, "38.00"))  # altro file, altro dialetto
    assert "MOVE" in _names(win) and "MOV" not in _names(win) and "GRT" not in _names(win)


def test_more_dialog_lists_dialect_names_and_aois(win, tmp_l5x, monkeypatch):
    _open(win, tmp_l5x("controller_full.L5X"))
    seen = {}

    def fake(parent, title, label, items, *a, **k):
        seen["items"] = items
        return "", False

    monkeypatch.setattr(QtWidgets.QInputDialog, "getItem", staticmethod(fake))
    win.palette._more()
    items = seen["items"]
    assert "MOV" in items and "MOVE" not in items and "Valvola" in items
    assert items[:len(V33.mnemonics())] == V33.mnemonics()


def test_palette_updates_on_reload_when_version_changes(win, tmp_path):
    path = _versioned(tmp_path, "33.01")
    _open(win, path)
    assert "MOV" in _names(win)
    data = open(path, "rb").read().replace(b'SoftwareRevision="33.01"', b'SoftwareRevision="38.00"')
    write_external(path, data)
    assert until(lambda: "MOVE" in _names(win))
    assert "MOV" not in _names(win)
    assert "v38.00" in win.lbl_version.text() and "nomi IEC" in win.lbl_version.text()


# ------------------------------------------------------------------ inserimento

def test_insertion_uses_file_spelling(win, tmp_path, tmp_l5x):
    _open(win, _versioned(tmp_path, "38.00"))
    tab = win.open_routine(AUX)
    tab._ask_operands = lambda mn, ops: ["a", "b"]
    tab.ladder.select_element(0, (0,))
    win._palette_insert("MOVE")
    assert "MOVE(a,b)" in tab.current_rungs()[0].text
    # anche un nome della grafia sbagliata (es. rilascio di un nome vecchio) diventa quello giusto
    tab.handle_drop(0, (), 0, {"new": "GRT"})
    assert "GT(" in tab.current_rungs()[0].text and "GRT" not in tab.current_rungs()[0].text

    _open(win, tmp_l5x("controller_full.L5X"))  # v33: nomi classici
    tab = win.open_routine(AUX)
    tab._ask_operands = lambda mn, ops: ["a", "b"]
    tab.ladder.select_element(0, (0,))
    win._palette_insert("MOV")
    assert "MOV(a,b)" in tab.current_rungs()[0].text
    tab.handle_drop(0, (), 0, {"new": "GT"})
    assert "GRT(" in tab.current_rungs()[0].text


# ------------------------------------------------------------------ editor del rung

def test_rung_editor_warns_but_does_not_block(win, tmp_path):
    _open(win, _versioned(tmp_path, "38.00"))
    doc = win.session.doc
    tab = win.open_routine(AUX)
    dlg = RungEditDialog(tab, "t", "0", "XIC(a)MOV(1,b);", tab._ctx(), doc.aoi_call_params, dialect=doc.dialect)
    assert "MOV non esiste in Logix Designer v38: usa MOVE" in dlg.diag.text()
    assert not dlg._errors and dlg.text.extraSelections()  # sottolineato, ma nessun errore
    dlg._accept()
    assert dlg.result() == RungEditDialog.DialogCode.Accepted  # nessuna domanda di conferma
    ok = RungEditDialog(tab, "t", "0", "XIC(a)MOVE(1,b);", tab._ctx(), doc.aoi_call_params, dialect=doc.dialect)
    assert "Testo valido" in ok.diag.text()
    # senza dialetto (compatibilità) nessun avviso
    old = RungEditDialog(tab, "t", "0", "XIC(a)MOV(1,b);", tab._ctx(), doc.aoi_call_params)
    assert "non esiste" not in old.diag.text()


def test_rung_dialog_from_tab_gets_dialect(win, tmp_l5x, monkeypatch):
    _open(win, tmp_l5x("controller_full.L5X"))  # v33
    tab = win.open_routine(AUX)
    seen = []
    orig = RungEditDialog.exec

    def fake_exec(self):
        seen.append(self.diag.text())
        return RungEditDialog.DialogCode.Rejected

    monkeypatch.setattr(RungEditDialog, "exec", fake_exec)
    tab._dialog("t", "0", RungData("XIC(a)MOVE(1,b);"))
    assert "MOVE non esiste in Logix Designer v33: usa MOV" in seen[0]
    monkeypatch.setattr(RungEditDialog, "exec", orig)


# ------------------------------------------------------------------ versione visibile

def test_version_label(win, tmp_l5x):
    _open(win, tmp_l5x("controller_full.L5X"))
    assert win.lbl_version.isVisible()
    assert win.lbl_version.text() == "Logix Designer v33.01 — nomi classici"
    assert not win.ro_notice.isVisible()


# ------------------------------------------------------------------ sola lettura

@pytest.mark.parametrize("rev,part", [("39.00", "Versione 39 di Logix Designer non ancora supportata (massimo 38)"),
                                      ("19.01", "troppo vecchia"), (None, "manca SoftwareRevision")])
def test_unsupported_version_is_read_only(win, tmp_path, rev, part):
    path = _versioned(tmp_path, rev)
    before = open(path, "rb").read()
    _open(win, path)
    s = win.session
    assert s.read_only_reason and part in s.read_only_reason
    # visibile e persistente: etichetta, banner, log
    assert "sola lettura" in win.lbl_version.text() and win.lbl_version.isVisible()
    assert win.ro_notice.isVisible() and part in win.ro_notice.label.text()
    assert part in win.messages.toPlainText()
    # il file si apre e si legge
    tab = win.open_routine(MAIN)
    assert tab.kind == "RLL" and tab.ladder.items
    assert "Sola lettura" in tab.header.text()
    # ...ma nessun punto di modifica è attivo
    assert not tab.editable and not tab.ladder.edit_enabled
    assert not any(b.isEnabled() for b in win.palette.buttons) and not win.palette.more_button.isEnabled()
    for a in (tab.a_edit, tab.a_comment, tab.a_add_above, tab.a_add_below, tab.a_dup, tab.a_del, tab.a_paste):
        assert not a.isEnabled()
    cur = tab.current_rungs()
    cur[0] = RungData("XIC(a)OTE(b);")
    assert not tab.apply_rungs(cur, "x", [0])
    tab.ladder.select_element(0, (0,))
    win._palette_insert("XIC")
    tab.handle_drop(0, (), 0, {"new": "XIC"})
    tab.handle_drop(0, (), 0, {"rung": 1, "path": [0]})
    assert not s.has_changes and not win.a_save.isEnabled()
    win.undo()
    win.redo()
    assert not win.a_undo.isEnabled() and not win.a_redo.isEnabled()
    # ST
    st = win.open_routine(SEQ) if win.session.doc.routine(SEQ) and win.session.doc.routine(SEQ).type == "ST" else None
    if st is not None:
        assert st.st.isReadOnly()
    # tag
    assert win.create_tag_dialog("Nuovo") is False
    assert not s.tag_adds
    tags = win.open_tags()
    assert not tags.new_btn.isEnabled()
    assert win.edit_tag_dialog("Start") is False
    assert not any("Modifica tag" in a.text() or "Crea tag" in a.text()
                   for a in win.tag_menu_actions("Start", MAIN, win.tabs))
    assert not win.save() or not s.has_changes
    assert open(path, "rb").read() == before


def test_read_only_error_never_surfaces_as_traceback(win, tmp_path):
    """add_tag / edit_tag su un file di sola lettura: messaggio nel log, nessuna eccezione."""
    from l5x.tag_edit import TagSpec
    _open(win, _versioned(tmp_path, "39.00"))
    n_before = win.messages.toPlainText().lower().count("sola lettura")
    assert win.add_tag(TagSpec("Nuovo", "DINT")) is False
    log = win.messages.toPlainText().lower()
    assert "tag non creato: file in sola lettura" in log and log.count("sola lettura") > n_before
    assert win.apply_tag_edit(("Controller", ""), "Start", {"description": "x"}) is False
    assert win.errors  # segnalato come messaggio
    tab = win.open_routine(MAIN)
    tab._set_rungs(tab.current_rungs(), None)  # non solleva
    assert "Modifica non applicata" in win.messages.toPlainText()


def test_read_only_state_follows_reload(win, tmp_path):
    path = _versioned(tmp_path, "38.00")
    _open(win, path)
    tab = win.open_routine(MAIN)
    assert tab.editable and not win.ro_notice.isVisible()
    data = open(path, "rb").read().replace(b'SoftwareRevision="38.00"', b'SoftwareRevision="40.00"')
    write_external(path, data)
    assert until(lambda: win.ro_notice.isVisible())
    assert not tab.editable and not win.palette.buttons[0].isEnabled() and "sola lettura" in win.lbl_version.text()
    assert win.messages.toPlainText().count("non ancora supportata") == 1
    write_external(path, data.replace(b'SoftwareRevision="40.00"', b'SoftwareRevision="38.00"'))
    assert until(lambda: not win.ro_notice.isVisible())
    assert tab.editable and "nomi IEC" in win.lbl_version.text()


# ------------------------------------------------------------------ avviso di incoerenza

def test_mismatch_notice_shown_once(win, tmp_l5x):
    _open(win, tmp_l5x("aoi_export.L5X"))  # dichiara 38.00 ma usa nomi classici
    warn = win.session.doc.dialect_warning()
    assert warn and "EQU (1)" in warn
    assert win.dialect_notice.isVisible() and "EQU (1)" in win.dialect_notice.label.text()
    assert win.messages.toPlainText().count(warn) == 1
    assert not win.ro_notice.isVisible()
    # un aggiornamento senza novità non lo ripropone
    win.dialect_notice.hide()
    win._update_version_ui()
    win._update_version_ui()
    assert not win.dialect_notice.isVisible() and win.messages.toPlainText().count(warn) == 1


def test_mismatch_notice_again_only_if_text_changes(win, tmp_path):
    path = _versioned(tmp_path, "33.01")  # coerente: nomi classici e v33 (ma contiene anche GRT/MOV: ok)
    # un file v33 con un nome IEC
    data = open(path, "rb").read().replace(b"GRT(Livello,Setpoint)", b"GT(Livello,Setpoint)")
    write_external(path, data)
    _open(win, path)
    warn = win.session.doc.dialect_warning()
    assert warn and "GT (1)" in warn and win.dialect_notice.isVisible()
    # il file cambia ma l'avviso resta identico: niente nuova voce
    win.dialect_notice.hide()
    write_external(path, data.replace(b"Setpoint)MOV(0,Pompa1.Speed)", b"Setpoint)MOV(1,Pompa1.Speed)"))
    wait(1500)
    assert win.messages.toPlainText().count(warn) == 1 and not win.dialect_notice.isVisible()
    # il testo cambia: si ripropone
    write_external(path, data.replace(b"GT(Livello,Setpoint)", b"GT(Livello,Setpoint)GE(a,b)"))
    assert until(lambda: win.dialect_notice.isVisible())
    assert "GE (1)" in win.dialect_notice.label.text()


def test_mismatch_notice_not_repeated_when_only_counts_change(win, tmp_path):
    path = _versioned(tmp_path, "33.01")
    data = open(path, "rb").read().replace(b"GRT(Livello,Setpoint)", b"GT(Livello,Setpoint)GT(a,b)")
    write_external(path, data)
    _open(win, path)
    warn = win.session.doc.dialect_warning()
    assert warn and "GT (2)" in warn and win.dialect_notice.isVisible()
    assert "Modifica rung" in win.dialect_notice.label.text()
    win.dialect_notice.hide()  # l'utente l'ha nascosto
    write_external(path, data.replace(b"GT(Livello,Setpoint)GT(a,b)", b"GT(Livello,Setpoint)GRT(a,b)"))  # GT: 2 -> 1
    assert until(lambda: win.session.doc.dialect_warning() is not None
                 and "GT (1)" in win.session.doc.dialect_warning())
    assert not win.dialect_notice.isVisible()
    assert win.messages.toPlainText().count("GT (") == 1  # una sola voce nel log


def test_version_label_unparseable_revision(win, tmp_path):
    _open(win, _versioned(tmp_path, "boh"))
    assert win.lbl_version.text() == "Versione non riconosciuta — sola lettura"
    _open(win, _versioned(tmp_path, None))
    assert win.lbl_version.text() == "Versione non indicata — sola lettura"


def test_no_notice_for_clean_file(win, tmp_path):
    path = _versioned(tmp_path, "38.00", "st_routine.L5X")
    _open(win, path)
    assert win.session.doc.dialect_warning() is None
    assert not win.dialect_notice.isVisible() and not win.ro_notice.isVisible()


# ------------------------------------------------------------------ disco passa a una versione non supportata
def _edit_then_disk_goes_v39(win, tmp_path):
    from l5x.edit import RungData as RD
    path = _versioned(tmp_path, "33.01")
    _open(win, path)
    tab = win.open_routine(MAIN)
    cur = tab.current_rungs()
    cur[0] = RD("XIC(Motor)XIO(Stop)OTE(Lampada);")
    assert tab.apply_rungs(cur, "Modifica")
    data = open(path, "rb").read().replace(b'SoftwareRevision="33.01"', b'SoftwareRevision="39.00"')
    write_external(path, data)
    assert until(lambda: win.pending is not None), "banner non mostrato"
    return path, data


def test_banner_unsupported_disk_version_cannot_keep_edits(win, tmp_path):
    path, _data = _edit_then_disk_goes_v39(win, tmp_path)
    assert win.banner.isVisible()
    assert "versione non supportata" in win.banner.label.text() and "39" in win.banner.label.text()
    assert not win.banner.b_keep.isEnabled() and win.banner.b_reload.isEnabled()
    win.banner_keep()  # anche se chiamato lo stesso: niente adozione
    assert win.pending is not None and not win.session.read_only_reason and win.session.has_changes
    # il salvataggio fallisce con un messaggio che non invita a riprovare
    shown = []
    win.error_reporter = shown.append
    assert win.save() is False
    assert shown and "sola lettura" in shown[0]
    # scartare e ricaricare funziona: file di sola lettura senza modifiche
    win.banner_reload()
    assert win.session.read_only_reason and not win.session.has_changes and not win.banner.isVisible()


def test_banner_keep_enabled_again_for_a_supported_disk_version(win, tmp_path):
    path, data = _edit_then_disk_goes_v39(win, tmp_path)
    write_external(path, data.replace(b'SoftwareRevision="39.00"', b'SoftwareRevision="33.01"')
                   .replace(b"GRT(Livello,Setpoint)", b"GEQ(Livello,Setpoint)"))
    assert until(lambda: win.pending is not None and not win.pending[0].version_problem)
    assert win.banner.b_keep.isEnabled() and "versione non supportata" not in win.banner.label.text()


def test_save_error_dialog_does_not_say_retry_for_read_only(win, tmp_path, monkeypatch):
    path, _data = _edit_then_disk_goes_v39(win, tmp_path)
    seen = []
    win.error_reporter = None  # il dialogo vero
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text, *a: seen.append(text))
    assert win.save() is False
    assert seen and "riprova" not in seen[0] and "sola lettura" in seen[0]


def test_paste_warns_once_about_other_spelling(win, tmp_path):
    from PySide6.QtGui import QGuiApplication
    _open(win, _versioned(tmp_path, "38.00"))
    tab = win.open_routine(AUX)
    n0 = win.messages.toPlainText().count("altra versione")
    QGuiApplication.clipboard().setText("XIC(a)MOV(1,b);\nEQU(a,b)OTE(c);\nXIC(x)MOVE(1,y);")
    tab.ladder.select_rungs([0])
    tab.paste_rungs()
    log = win.messages.toPlainText()
    assert log.count("altra versione") == n0 + 1 and "MOV → MOVE, EQU → EQ" in log
    assert "MOV(1,b)" in tab.current_rungs()[1].text  # il testo incollato non viene riscritto
    # un nome giusto non da' avvisi
    QGuiApplication.clipboard().setText("XIC(q)MOVE(1,y);")
    tab.paste_rungs()
    assert win.messages.toPlainText().count("altra versione") == n0 + 1


def test_insert_undo_label_uses_inserted_spelling(win, tmp_path):
    _open(win, _versioned(tmp_path, "38.00"))
    tab = win.open_routine(AUX)
    tab._ask_operands = lambda mn, ops: ["a", "b"]
    tab.handle_drop(0, (), 0, {"new": "GRT"})
    assert tab.undo_stack.undo_label == "Inserisci GT"
