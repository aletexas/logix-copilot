"""Scheda di una routine: vista/modifica ladder, vista/modifica ST oppure informazioni/XML grezzo.

La scheda non tiene una copia propria dei dati: legge il documento e le modifiche
locali dalla sessione dell'host (la finestra principale) e scrive lì le modifiche.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QFont, QGuiApplication, QKeySequence
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget

from i18n import N_, tr
from l5x.document import Routine, RoutineKey, primary_text
from l5x.edit import RungData
from l5x.errors import ReadOnlyError
from l5x.rll_parser import Instruction, RLLParseError, parse_rung
from l5x.tag_change import TagOverlay
from l5x import rung_edit
from l5x.instructions import is_renamed_name
from sync.diff import ADDED, DELETED, MODIFIED, SAME, RoutineDiff, diff_sequence
from sync.undo import UndoStack

from .find_bar import FindBar
from .icons import toolbar_icon
from .ladder_layout import LadderContext
from .ladder_view import LadderView, RungItem
from .operand_dialog import OperandDialog
from .rung_editor import RungCommentDialog, RungEditDialog
from .st_editor import STEditor
from .theme import MONO_FONT, THEME

RAW_LIMIT = 2_000_000
KIND_LABEL = {"Program": N_("Programma"), "AOI": "AOI", "": ""}
LOCAL = {ADDED: "l_added", MODIFIED: "l_modified", DELETED: "l_deleted"}
LEGEND = {"added": N_("aggiunto su disco"), "modified": N_("modificato su disco"), "deleted": N_("eliminato su disco"),
          "l_added": N_("aggiunto da te"), "l_modified": N_("modificato da te"), "l_deleted": N_("eliminato da te"),
          "c_added": N_("aggiunto da Claude"), "c_modified": N_("modificato da Claude"),
          "c_deleted": N_("eliminato da Claude")}
CLAUDE = {"l_added": "c_added", "l_modified": "c_modified", "l_deleted": "c_deleted"}


class RoutineTab(QWidget):
    def __init__(self, key: RoutineKey, host, parent=None):
        super().__init__(parent)
        self.key = key
        self.host = host
        self.kind: str | None = None  # "RLL" | "ST" | "info"
        self.undo_stack = UndoStack()
        self._loading = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header_box = QFrame(self)
        self.header_box.setObjectName("routineHeader")
        hl = QHBoxLayout(self.header_box)
        hl.setContentsMargins(8, 4, 8, 4)
        hl.setSpacing(16)
        self.header = QLabel(self.header_box)
        self.header.setTextFormat(Qt.TextFormat.RichText)
        self.legend = QLabel(self.header_box)  # legenda dei colori, solo per gli stati presenti
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(self.header, 1)
        hl.addWidget(self.legend, 0)
        self._style_header()
        self.stack = QStackedWidget(self)
        lay.addWidget(self.header_box)
        lay.addWidget(self.stack, 1)

        self.ladder = LadderView(self)
        self.ladder.rungActivated.connect(self.edit_rung)
        self.ladder.commentActivated.connect(self.edit_comment)
        self.ladder.elementActivated.connect(self.edit_element)
        self.ladder.dropRequested.connect(self.handle_drop)
        self.ladder.tagClicked.connect(lambda op: getattr(self.host, "on_tag_clicked", lambda _o: None)(op))
        self.ladder.selectionChanged.connect(self._update_actions)
        self.ladder.tag_menu = lambda op, menu: self._tag_menu(op, menu, True)

        st_box = QWidget(self)
        sl = QVBoxLayout(st_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self.st = STEditor(st_box)
        self.find_bar = FindBar(self.st, st_box)
        sl.addWidget(self.st, 1)
        sl.addWidget(self.find_bar)
        self.st_box = st_box
        self.st.textChanged.connect(self._on_st_changed)
        self.st.tag_menu = lambda op, menu: self._tag_menu(op, menu, False)
        self._st_timer = QTimer(self)
        self._st_timer.setSingleShot(True)
        self._st_timer.setInterval(300)
        self._st_timer.timeout.connect(self._commit_st)

        self.info = QPlainTextEdit(self)
        self.info.setReadOnly(True)
        self.info.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        f = QFont(MONO_FONT)
        f.setPointSizeF(9)
        self.info.setFont(f)
        for w in (self.ladder, st_box, self.info):
            self.stack.addWidget(w)
        self._build_actions()

    def _style_header(self) -> None:
        self.header_box.setStyleSheet(f"QFrame#routineHeader {{ background: {THEME.css('header_bg')}; "
                                      f"border-bottom: 1px solid {THEME.css('header_border')}; }}"
                                      "QLabel { background: transparent; }")

    def _update_legend(self, statuses: set[str], values: bool = False) -> None:
        """Legenda dei colori: compare solo per gli stati visibili nella routine."""
        parts = []
        for st in ("added", "modified", "deleted", "l_added", "l_modified", "l_deleted", "c_added", "c_modified",
                   "c_deleted"):
            if st not in statuses:
                continue
            fill, mark = THEME.status_fill(st).name(), THEME.status_mark(st).name()
            sw = (f"<span style='background:{fill}; border-left:3px solid {mark};'>&nbsp;&nbsp;&nbsp;&nbsp;</span>")
            parts.append(f"{sw}&nbsp;{tr(LEGEND[st])}")
        if values:
            dot = f"<span style='color:{THEME.css('energized')}; font-size:12pt;'>&#9679;</span>"
            date = _esc(self.doc.export_date) if self.doc is not None else ""
            parts.append(f"{dot}&nbsp;" + tr("valori del file")
                         + (tr(" (export {date})", date=date) if date else ""))
        self.legend.setText("&nbsp;&nbsp;&nbsp;".join(parts))
        self.legend.setVisible(bool(parts))

    def apply_theme(self) -> None:
        self._style_header()
        self._apply_icons()
        self.st.apply_theme()
        self.ladder.viewport().update()
        if self.session is not None and self.doc is not None:
            self.refresh_view()  # la legenda usa i colori del tema

    # ------------------------------------------------------------ dati
    @property
    def session(self):
        return self.host.session

    @property
    def doc(self):
        return self.session.doc

    @property
    def routine(self) -> Routine | None:
        return self.doc.routine(self.key) if self.session and self.doc else None

    @property
    def editable(self) -> bool:
        r = self.routine
        return (r is not None and r.read_only_reason is None and r.type in ("RLL", "ST")
                and self.session.read_only_reason is None)

    @property
    def title(self) -> str:
        return f"{self.key.owner}/{self.key.name}" if self.key.owner else self.key.name

    @property
    def dirty(self) -> bool:
        return self.session is not None and self.key in self.session.edits

    def current_rungs(self) -> list[RungData]:
        return self.session.rungs_of(self.key)

    def _base_number(self) -> int:
        r = self.routine
        if r and r.rungs and r.rungs[0].number.isdigit():
            return int(r.rungs[0].number)
        return 0

    def _overlay(self):
        """Tag del file più quelli nuovi o modificati non ancora salvati."""
        s = self.session
        if hasattr(s, "overlay"):
            return s.overlay()
        return TagOverlay(self.doc)

    def _ctx(self) -> LadderContext:
        doc, key = self.doc, self.key
        ov = self._overlay()
        cache: dict[str, str | None] = {}

        def describe(op: str):
            if op not in cache:
                cache[op] = ov.describe(op, key)
            return cache[op]

        vcache: dict[str, str | None] = {}

        def value(op: str):
            if op not in vcache:
                vcache[op] = ov.value(op, key)
            return vcache[op]

        acache: dict[str, str | None] = {}

        def alias(op: str):
            if op not in acache:
                acache[op] = ov.alias(op, key)
            return acache[op]

        show_values = getattr(self.host, "show_values", True)
        return LadderContext(describe=describe, aoi_params=doc.aoi_call_params,
                             value=value if show_values else (lambda op: None), alias=alias)

    # ------------------------------------------------------------ azioni ladder
    def _mk(self, text: str, slot, shortcut=None) -> QAction:
        a = QAction(text, self.ladder)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        a.triggered.connect(slot)
        self.ladder.addAction(a)
        return a

    def _build_actions(self) -> None:
        self.a_edit = self._mk(tr("Modifica rung…"), lambda: self.edit_rung(None), "Return")
        self.a_comment = self._mk(tr("Modifica commento rung…"), lambda: self.edit_comment(None), "Ctrl+M")
        self.a_add_below = self._mk(tr("Nuovo rung sotto…"), lambda: self.insert_rung(above=False), "Insert")
        self.a_add_above = self._mk(tr("Nuovo rung sopra…"), lambda: self.insert_rung(above=True), "Shift+Insert")
        self.a_dup = self._mk(tr("Duplica"), self.duplicate_selected, "Ctrl+D")
        self.a_del = self._mk(tr("Elimina"), self.delete_selected, "Delete")
        self.a_up = self._mk(tr("Sposta su"), lambda: self.move_selected(-1), "Alt+Up")
        self.a_down = self._mk(tr("Sposta giù"), lambda: self.move_selected(1), "Alt+Down")
        self.a_paste = self._mk(tr("Incolla"), self.paste_rungs, "Ctrl+V")
        self.a_operands = self._mk(tr("Modifica operandi…"), self.edit_selected_element, "F2")
        self.a_parallel = self._mk(tr("Metti in parallelo (ramo)"), self.wrap_selected, "Ctrl+B")
        self.a_level = self._mk(tr("Aggiungi livello al ramo"), self.add_level_selected)
        self.a_send = self._mk(tr("Invia a Claude"), self._send_to_claude)
        self.a_send.setToolTip(tr("Scrive nel terminale di Claude il riferimento ai rung selezionati (Ctrl+Alt+C)"))
        a = QAction(tr("Invia a Claude"), self.st)
        a.triggered.connect(self._send_to_claude)
        self.st.extra_actions = [a]
        self.ladder.menu_actions = [self.a_operands, self.a_parallel, self.a_level, None,
                                    self.a_edit, self.a_comment, None, self.a_add_above, self.a_add_below,
                                    self.a_dup, self.a_del, None, self.a_up, self.a_down, None, self.a_paste,
                                    None, self.a_send]
        self.ladder.comment_action = self.a_comment
        self._apply_icons()
        # Invio sul tastierino numerico come Invio
        self.a_edit.setShortcuts([QKeySequence("Return"), QKeySequence("Enter")])

    def _send_to_claude(self) -> None:
        fn = getattr(self.host, "send_selection_to_claude", None)
        if fn is not None:
            fn()

    def _apply_icons(self) -> None:
        """Icone del menu del tasto destro (le stesse della vecchia barra dei rung), secondo il tema."""
        for a, ic in ((self.a_add_above, "rung_above"), (self.a_add_below, "rung_below"), (self.a_edit, "rung_edit"),
                      (self.a_del, "rung_delete"), (self.a_up, "move_up"), (self.a_down, "move_down")):
            a.setIcon(toolbar_icon(ic, THEME.dark))

    def _update_actions(self) -> None:
        ed = self.editable and self.kind == "RLL"
        sel = self.ladder.selected_rung_indexes() if self.kind == "RLL" else []
        n = len(self.current_rungs()) if ed else 0
        self.a_edit.setEnabled(ed and len(sel) == 1)
        self.a_comment.setEnabled(ed and len(sel) == 1)
        self.a_add_above.setEnabled(ed)
        self.a_add_below.setEnabled(ed)
        self.a_dup.setEnabled(ed and bool(sel))
        self.a_del.setEnabled(ed and bool(sel))
        self.a_up.setEnabled(ed and bool(sel) and min(sel) > 0)
        self.a_down.setEnabled(ed and bool(sel) and max(sel) < n - 1)
        self.a_paste.setEnabled(ed)
        el = self.ladder.selected_element() if ed else None
        self.a_operands.setEnabled(el is not None and el[2] == "ins")
        self.a_parallel.setEnabled(el is not None and el[2] != "leg")
        self.a_level.setEnabled(el is not None and (el[2] in ("branch", "leg") or len(el[1]) >= 3))
        self.a_del.setText(tr("Elimina rung") if el is None else tr("Elimina livello") if el[2] == "leg"
                           else tr("Elimina elemento"))
        self.host.update_actions()

    # ------------------------------------------------------------ visualizzazione
    def _set_header(self, r: Routine | None, diff: RoutineDiff | None) -> None:
        k = self.key
        doc = self.doc
        where = f"{tr(KIND_LABEL.get(k.kind, k.kind))} <b>{_esc(k.owner)}</b> › " if k.owner else ""
        if r is None:
            extra = tr(" — le tue modifiche non salvate non possono essere applicate") if self.dirty else ""
            self.header.setText(f"{where}<b>{_esc(k.name)}</b> &nbsp; <span style='color:#c00000'>"
                                + tr("La routine non è più presente nel file") + f"{extra}</span>")
            return
        parts = [f"{where}<b>{_esc(k.name)}</b> &nbsp; <span style='color:#666'>{r.type or '?'}</span>"]
        if r.use == "Context":
            parts.append("<span style='color:#8a8a8a'>" + tr("contesto") + "</span>")
        d = primary_text(r.description, doc.language)
        if d:
            parts.append(f"<span style='color:#4a6b4a'><i>{_esc(d)}</i></span>")
        ro = r.read_only_reason or self.session.read_only_reason  # della routine, o dell'intero file
        if ro:
            parts.append("<span style='color:#e07b00'>" + tr("Sola lettura: {reason}", reason=_esc(ro)) + "</span>")
        if self.dirty:
            by_claude = self.session is not None and self.key in getattr(self.session, "claude_marked", lambda: [])()
            parts.append("<span style='color:#3d6fd9'>" + tr("✎ modifiche non salvate")
                         + (tr(" (anche proposte da Claude)") if by_claude else "")
                         + tr(" (Ctrl+S per salvare)") + "</span>")
        elif diff is not None and diff.changed_count:
            parts.append("<span style='color:#d9a400'>● "
                         + tr("{n} modifiche su disco dall'ultimo aggiornamento", n=diff.changed_count) + "</span>")
        self.header.setText(" &nbsp;·&nbsp; ".join(parts))

    def refresh_view(self) -> None:
        r = self.routine
        diff = self.host.diffs.get(self.key)
        self._set_header(r, diff)
        if r is None:
            self._show_info(tr("La routine non è più presente nel file."))
        elif r.type == "RLL" and r.rungs is not None and not r.protected:
            self._show_rll(r, diff)
        elif r.type == "ST" and r.lines is not None and not r.protected:
            self._show_st(r, diff)
        else:
            reason = r.read_only_reason or tr("Contenuto non visualizzabile")
            if r.protected:
                self._show_info(tr("{reason}.\n\nIl contenuto è criptato e non viene mai modificato.", reason=reason))
            else:
                raw = self.doc.data[r.x.node.start:r.x.node.end]
                txt = raw[:RAW_LIMIT].decode(self.doc.encoding, "replace")
                if len(raw) > RAW_LIMIT:
                    txt += tr("\n\n… (troncato)")
                self._show_info(tr("{reason}. Vista XML grezza in sola lettura:\n\n{txt}", reason=reason, txt=txt))
        self._update_actions()

    # compatibilità con la Fase 2
    def update_content(self, _doc=None, _diff=None) -> None:
        self.refresh_view()

    def _show_info(self, text: str) -> None:
        self._update_legend(set())
        self.kind = "info"
        self.info.setPlainText(text)
        self.stack.setCurrentWidget(self.info)

    def _show_rll(self, r: Routine, diff: RoutineDiff | None) -> None:
        lang = self.doc.language
        ctx_flag = r.is_context
        items: list[RungItem] = []
        edit = self.session.edits.get(self.key)
        # stato rispetto al refresh precedente (modifiche su disco), per indice del rung su disco
        ext = {e.new_index: e.status for e in (diff.entries if diff is not None else [])
               if e.new_index is not None and e.status != SAME}
        if edit is not None and edit.rungs is not None:
            base = r.rungs
            want = edit.rungs
            bn = self._base_number()
            c_added, c_removed = self._claude_marks()
            for e in diff_sequence([g.key for g in base], [w.key for w in want], [g.text for g in base],
                                   [w.text for w in want]):
                if e.status == DELETED:
                    g = base[e.old_index]
                    st = "c_deleted" if g.key in c_removed else "l_deleted"
                    items.append(RungItem("—", "N", g.text, primary_text(g.comment, lang), st, None,
                                          ext_status=ext.get(e.old_index, SAME)))
                else:
                    w = want[e.new_index]
                    rtype = base[e.old_index].type if e.old_index is not None else "N"
                    ext_st = ext.get(e.old_index, SAME) if e.old_index is not None else SAME
                    local_st = LOCAL.get(e.status, SAME)
                    if local_st != SAME and w.key in c_added:
                        local_st = CLAUDE[local_st]
                    # dove non hai cambiato nulla resta visibile, anche nel riempimento, la modifica su disco
                    items.append(RungItem(str(bn + e.new_index), rtype, w.text, primary_text(w.comment, lang),
                                          local_st if local_st != SAME else ext_st, e.new_index, ctx_flag,
                                          ext_status=ext_st))
        elif diff is not None and diff.entries:
            for e in diff.entries:
                if e.status == DELETED:
                    old = diff.old_rungs[e.old_index]
                    items.append(RungItem("—", "N", old.text, primary_text(old.comment, lang), DELETED, None,
                                          ext_status=DELETED))
                else:
                    g = r.rungs[e.new_index]
                    items.append(RungItem(g.number, g.type, g.text, primary_text(g.comment, lang), e.status, g.index,
                                          ctx_flag, ext_status=e.status))
        else:
            items = [RungItem(g.number, g.type, g.text, primary_text(g.comment, lang), "same", g.index, ctx_flag)
                     for g in r.rungs]
        self.ladder.empty_message = (tr("Routine vuota — premi Ins per aggiungere un rung") if self.editable
                                     else tr("Routine vuota"))
        self.ladder.edit_enabled = self.editable
        self.ladder.set_items(items, self._ctx(), keep_state=self.kind == "RLL")
        self._update_legend({it.status for it in items} | {it.ext_status for it in items},
                            values=getattr(self.host, "show_values", True) and bool(items))
        self.kind = "RLL"
        self.stack.setCurrentWidget(self.ladder)

    def _st_statuses(self, base: list[str], lines: list[str], local: bool, diff: RoutineDiff | None):
        """Riempimento (modifiche locali o, senza di esse, esterne), barra nel margine (esterne), eliminate."""
        statuses = ["same"] * len(lines)
        ext_statuses = ["same"] * len(lines)
        deleted: dict[int, list[str]] = {}
        ext = {e.new_index: e.status for e in (diff.entries if diff is not None else [])
               if e.new_index is not None and e.status != SAME}
        if local:
            entries = diff_sequence(base, lines, base, lines)
            old = base
        elif diff is not None and diff.entries:
            entries = diff.entries
            old = diff.old_lines
        else:
            return statuses, deleted, ext_statuses
        pending: list[str] = []
        for e in entries:
            if e.status == DELETED:
                pending.append(old[e.old_index])
                continue
            if pending:
                deleted[e.new_index] = pending
                pending = []
            statuses[e.new_index] = (LOCAL.get(e.status, "same") if local else e.status)
            if local and statuses[e.new_index] != "same" and lines[e.new_index] in self._claude_marks()[0]:
                statuses[e.new_index] = CLAUDE[statuses[e.new_index]]
            if local:
                ext_statuses[e.new_index] = ext.get(e.old_index, SAME) if e.old_index is not None else SAME
                if statuses[e.new_index] == SAME:
                    statuses[e.new_index] = ext_statuses[e.new_index]
            else:
                ext_statuses[e.new_index] = e.status
        if pending:
            deleted[len(lines)] = pending
        return statuses, deleted, ext_statuses

    def _show_st(self, r: Routine, diff: RoutineDiff | None) -> None:
        edit = self.session.edits.get(self.key)
        local = edit is not None and edit.lines is not None
        lines = list(edit.lines) if local else list(r.lines)
        statuses, deleted, ext_statuses = self._st_statuses(list(r.lines), lines, local, diff)
        self._loading = True
        try:
            self.st.set_content(lines, statuses, deleted, keep_scroll=self.kind == "ST")
            self.st.ext_statuses = ext_statuses
            self.st.gutter.update()
        finally:
            self._loading = False
        self._update_legend(set(statuses) | set(ext_statuses)
                            | ({"l_deleted" if local else "deleted"} if deleted else set()))
        self.st.setReadOnly(not self.editable)
        self.kind = "ST"
        self.stack.setCurrentWidget(self.st_box)

    # ------------------------------------------------------------ modifica ST
    def _on_st_changed(self) -> None:
        if not self._loading and self.editable and self.kind == "ST":
            self._st_timer.start()

    def _commit_st(self) -> None:
        if not self.editable or self.kind != "ST":
            return
        lines = self.st.lines()
        prev = self.session.lines_of(self.key)
        mark = getattr(self.session, "mark_claude_lines", None)
        if mark is not None:
            mark(self.key, prev, lines, False)
        try:
            self.session.set_lines(self.key, lines)
        except ReadOnlyError as e:  # il file è diventato di sola lettura (versione cambiata su disco)
            self._report(e)
            return
        r = self.routine
        local = self.key in self.session.edits
        statuses, deleted, ext_statuses = self._st_statuses(list(r.lines), lines, local,
                                                            self.host.diffs.get(self.key))
        self.st.statuses = statuses
        self.st.ext_statuses = ext_statuses
        self.st.deleted_before = deleted
        self._update_legend(set(statuses) | set(ext_statuses)
                            | ({"l_deleted" if local else "deleted"} if deleted else set()))
        self.st._apply_highlights()
        self.st.gutter.update()
        self._set_header(r, self.host.diffs.get(self.key))
        self.host.on_local_edit(self.key)

    def flush(self) -> None:
        """Porta nella sessione le modifiche ST ancora in attesa del timer."""
        if self._st_timer.isActive():
            self._st_timer.stop()
            self._commit_st()

    # ------------------------------------------------------------ modifica ladder
    def apply_rungs(self, new: list[RungData], label: str, select: list[int] | None = None,
                    by_claude: bool = False) -> bool:
        """Modifica dei rung (dell'utente, o proposta da Claude con by_claude=True)."""
        if not self.editable or self.kind != "RLL":
            return False
        before = self.current_rungs()
        if [x.key for x in before] == [x.key for x in new]:
            return False
        mark = getattr(self.session, "mark_claude_rungs", None)
        if mark is not None:
            mark(self.key, before, list(new), by_claude)
        self.undo_stack.push(label, before, list(new))
        self._set_rungs(list(new), select)
        return True

    def _set_rungs(self, rungs: list[RungData], select: list[int] | None) -> None:
        try:
            self.session.set_rungs(self.key, rungs)
        except ReadOnlyError as e:
            self._report(e)
            return
        self.refresh_view()
        if select is not None:
            self.ladder.select_rungs(select)
        self.host.on_local_edit(self.key)

    def _claude_marks(self) -> tuple[set, set]:
        fn = getattr(self.session, "claude_marks", None)
        return fn(self.key) if fn is not None else (set(), set())

    def _sel(self) -> list[int]:
        return self.ladder.selected_rung_indexes()

    def make_comment(self, old: dict, text: str) -> dict:
        lang = self.doc.language
        if old:
            key = "" if "" in old else (lang if lang in old else next(iter(old)))
        else:
            key = lang if (lang and self.host.uses_localized) else ""
        new = dict(old)
        if text.strip():
            new[key] = text
        else:
            new.pop(key, None)
        return new

    def _dialog(self, title: str, number: str, rd: RungData) -> RungData | None:
        """Editor del testo neutro; il commento resta com'è (si modifica con edit_comment)."""
        dlg = RungEditDialog(self, title, number, rd.text, self._ctx(), self.doc.aoi_call_params,
                             comment=primary_text(rd.comment, self.doc.language), dialect=self.doc.dialect)
        if dlg.exec() != RungEditDialog.DialogCode.Accepted:
            return None
        return RungData(dlg.rung_text(), dict(rd.comment))

    def edit_rung(self, index: int | None = None) -> None:
        if not self.editable or self.kind != "RLL":
            return
        if index is None or isinstance(index, bool):
            sel = self._sel()
            if len(sel) != 1:
                return
            index = sel[0]
        cur = self.current_rungs()
        if not (0 <= index < len(cur)):
            return
        new_rd = self._dialog(tr("Modifica rung {n} — {title}", n=self._base_number() + index, title=self.title),
                              str(self._base_number() + index), cur[index])
        if new_rd is not None:
            cur[index] = new_rd
            self.apply_rungs(cur, tr("Modifica rung"), [index])

    def _comment_dialog(self, number: str, comment: str) -> str | None:
        dlg = RungCommentDialog(self, tr("Commento del rung {number} — {title}", number=number, title=self.title),
                                   number, comment)
        if dlg.exec() != RungCommentDialog.DialogCode.Accepted:
            return None
        return dlg.comment_text()

    def edit_comment(self, index: int | None = None) -> None:
        """Doppio clic sul commento, Ctrl+M o tasto destro sul numero: solo il commento del rung."""
        if not self.editable or self.kind != "RLL":
            return
        if index is None or isinstance(index, bool):
            sel = self._sel()
            if len(sel) != 1:
                return
            index = sel[0]
        cur = self.current_rungs()
        if not (0 <= index < len(cur)):
            return
        rd = cur[index]
        text = self._comment_dialog(str(self._base_number() + index), primary_text(rd.comment, self.doc.language))
        if text is not None:
            cur[index] = RungData(rd.text, self.make_comment(rd.comment, text))
            self.apply_rungs(cur, tr("Modifica commento"), [index])

    def insert_rung(self, above: bool = False, rung: RungData | None = None) -> None:
        if not self.editable or self.kind != "RLL":
            return
        cur = self.current_rungs()
        sel = self._sel()
        if sel:
            pos = min(sel) if above else max(sel) + 1
        else:
            pos = 0 if above else len(cur)
        if rung is None:
            rung = self._dialog(tr("Nuovo rung — {title}", title=self.title), str(self._base_number() + pos), RungData(";"))
            if rung is None:
                return
        cur.insert(pos, rung)
        self.apply_rungs(cur, tr("Nuovo rung"), [pos])

    def delete_selected(self) -> None:
        if self.editable and self.ladder.selected_element() is not None:
            self.delete_selected_element()
            return
        sel = self._sel()
        if not self.editable or not sel:
            return
        cur = self.current_rungs()
        new = [r for i, r in enumerate(cur) if i not in set(sel)]
        nxt = min(min(sel), len(new) - 1)
        self.apply_rungs(new, tr("Elimina rung") if len(sel) == 1 else tr("Elimina {n} rung", n=len(sel)),
                         [nxt] if nxt >= 0 else [])

    def duplicate_selected(self) -> None:
        sel = self._sel()
        if not self.editable or not sel:
            return
        cur = self.current_rungs()
        copies = [RungData(cur[i].text, dict(cur[i].comment)) for i in sel]
        pos = max(sel) + 1
        new = cur[:pos] + copies + cur[pos:]
        self.apply_rungs(new, tr("Duplica rung"), list(range(pos, pos + len(copies))))

    def move_selected(self, delta: int) -> None:
        sel = self._sel()
        if not self.editable or not sel:
            return
        cur = self.current_rungs()
        if (delta < 0 and min(sel) == 0) or (delta > 0 and max(sel) == len(cur) - 1):
            return
        order = sel if delta < 0 else list(reversed(sel))
        for i in order:
            j = i + delta
            cur[i], cur[j] = cur[j], cur[i]
        self.apply_rungs(cur, tr("Sposta rung"), [i + delta for i in sel])

    def paste_rungs(self) -> None:
        """Ctrl+V: rung interi (righe che finiscono con ';') oppure elementi (es. "XIC(a)" o un ramo).

        Gli elementi vanno dopo l'elemento selezionato, in fondo al rung selezionato o in un rung nuovo.
        """
        if not self.editable or self.kind != "RLL":
            return
        text = QGuiApplication.clipboard().text()
        lines = [l.strip() for l in text.replace("\r", "").split("\n") if l.strip()]
        if not lines:
            return
        if not all(l.endswith(";") for l in lines):
            self.paste_elements(" ".join(lines))
            return
        rungs = [RungData(l) for l in lines]
        cur = self.current_rungs()
        sel = self._sel()
        pos = max(sel) + 1 if sel else len(cur)
        new = cur[:pos] + rungs + cur[pos:]
        if self.apply_rungs(new, tr("Incolla rung"), list(range(pos, pos + len(rungs)))):
            self._warn_other_spelling(lines)

    def paste_elements(self, fragment: str) -> bool:
        target = self._insertion_point()
        if target is None:
            return False
        ri, spath, index = target
        cur = self.current_rungs()
        try:
            n = len(rung_edit.parse_elements(fragment))
            if ri is None:
                cur.append(RungData(fragment.strip().rstrip(";") + ";"))
                ri, path = len(cur) - 1, (0,)
            else:
                self._set_rung_text(cur, ri, rung_edit.insert(cur[ri].text, tuple(spath), index, fragment))
                path = tuple(spath) + (index + n - 1,)
        except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
            self._report(e)
            return False
        if self.apply_rungs(cur, tr("Incolla elemento"), [ri]):
            self._warn_other_spelling([fragment])
            el = rung_edit.get_element(cur[ri].text, path)
            self.ladder.select_element(ri, path, "ins" if isinstance(el, Instruction) else "branch")
            return True
        return False

    # ------------------------------------------------------------ modifica grafica
    def _tag_names(self) -> list[str]:
        k = self.key
        ov = self._overlay()
        names = ov.names_in(("Controller", ""))
        if k.kind in ("Program", "AOI"):
            names += ov.names_in((k.kind, k.owner))
        return names

    def _tag_menu(self, operand: str, menu, allow_create: bool) -> list:
        fn = getattr(self.host, "tag_menu_actions", None)
        return fn(operand, self.key, menu, allow_create) if fn is not None else []

    def rename_in_history(self, plan) -> None:
        """Dopo la rinomina di un tag: anche annulla/ripeti usano il nome nuovo."""
        key = self.key
        self.undo_stack.map(lambda rungs: [RungData(plan.apply_text(key, g.text), dict(g.comment))
                                           for g in rungs] if rungs is not None else rungs)

    def _ask_operands(self, mnemonic: str, operands: list[str]) -> list[str] | None:
        doc, key = self.doc, self.key
        aoi = doc.aoi_call_params(mnemonic)
        labels = rung_edit.operand_labels(mnemonic, len(operands), aoi)
        show_values = getattr(self.host, "show_values", True)
        ov = self._overlay()
        dlg = OperandDialog(self, mnemonic, labels, operands, self._tag_names(),
                            describe=lambda op: ov.describe(op, key),
                            value_of=(lambda op: ov.value(op, key)) if show_values else None,
                            is_aoi=aoi is not None and is_renamed_name(mnemonic))
        if dlg.exec() != OperandDialog.DialogCode.Accepted:
            return None
        return dlg.operands()

    def _warn_other_spelling(self, texts: list[str]) -> None:
        """Un solo avviso nel log se il testo incollato ha nomi dell'altra versione (non AOI del file); non cambia nulla."""
        doc = self.doc
        found: dict[str, str] = {}
        for t in texts:
            try:
                ins = parse_rung(t.strip().rstrip(";") + ";").instructions()
            except RLLParseError:
                continue
            for i in ins:
                fix = doc.dialect.wrong_spelling(i.mnemonic)
                if fix is not None and doc.aoi(i.mnemonic) is None:
                    found.setdefault(i.mnemonic.upper(), fix)
        log = getattr(self.host, "log", None)
        if found and log is not None:
            log(tr("Incollate istruzioni con il nome di un'altra versione: ")
                + ", ".join(f"{a} → {b}" for a, b in found.items()), "warn")

    def _report(self, e: Exception) -> None:
        log = getattr(self.host, "log", None)
        if log is not None:
            log(tr("Modifica non applicata: {error}", error=e), "warn")

    def _set_rung_text(self, cur: list[RungData], index: int, text: str) -> None:
        cur[index] = RungData(text, dict(cur[index].comment))

    def edit_selected_element(self) -> None:
        el = self.ladder.selected_element()
        if el is not None and el[2] == "ins":
            self.edit_element(el[0], list(el[1]))

    def edit_element(self, rung_index: int, path) -> None:
        """Doppio clic su un'istruzione: editor dei suoi operandi."""
        if not self.editable or self.kind != "RLL":
            return
        path = tuple(path)
        cur = self.current_rungs()
        try:
            el = rung_edit.get_element(cur[rung_index].text, path)
        except (RLLParseError, IndexError, rung_edit.RungEditError):
            return
        if not isinstance(el, Instruction) or not el.operands:
            return  # NOP(), AFI(): niente da modificare
        ops = self._ask_operands(el.mnemonic, el.args)
        if ops is None:
            return
        self._set_rung_text(cur, rung_index, rung_edit.set_operands(cur[rung_index].text, path, ops))
        if self.apply_rungs(cur, tr("Modifica operandi"), [rung_index]):
            self.ladder.select_element(rung_index, path)

    def _insertion_point(self):
        """Dove inserire con un clic sulla palette: dopo l'elemento selezionato, o in fondo al rung."""
        el = self.ladder.selected_element()
        if el is not None:
            ri, path, kind = el
            if kind == "leg":  # livello del ramo selezionato: all'inizio di quel livello
                return ri, tuple(path), 0
            return ri, tuple(path[:-1]), path[-1] + 1
        sel = self._sel()
        if sel:
            ri = max(sel)
            try:
                n = len(parse_rung(self.current_rungs()[ri].text).series.elements)
            except RLLParseError:
                return None
            return ri, (), n
        return None, (), 0

    def insert_instruction(self, mnemonic: str, target=None) -> bool:
        """Inserisce un'istruzione nuova (dalla palette) e ne chiede subito gli operandi."""
        if not self.editable or self.kind != "RLL":
            return False
        if target is None:
            target = self._insertion_point()
            if target is None:
                return False
        ri, spath, index = target
        frag = rung_edit.template(mnemonic, self.doc.aoi_call_params(mnemonic), self.doc.dialect)
        cur = self.current_rungs()
        try:
            if ri is None:  # nessun rung selezionato o rilascio sotto l'ultimo: rung nuovo in fondo
                cur.append(RungData(frag + ";"))
                ri, path = len(cur) - 1, (0,)
                text = cur[ri].text
            else:
                text = rung_edit.insert(cur[ri].text, tuple(spath), index, frag)
                path = tuple(spath) + (index,)
            el = rung_edit.get_element(text, path)
            if isinstance(el, Instruction) and el.operands:
                ops = self._ask_operands(el.mnemonic, el.args)
                if ops is None:
                    return False  # annullato: non si inserisce niente
                text = rung_edit.set_operands(text, path, ops)
        except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
            self._report(e)
            return False
        self._set_rung_text(cur, ri, text)
        if self.apply_rungs(cur, tr("Inserisci {name}", name=frag.split('(')[0] if '(' in frag else mnemonic), [ri]):
            self.ladder.select_element(ri, path, "branch" if mnemonic.upper() in ("RAMO", "BRANCH") else "ins")
            return True
        return False

    def handle_drop(self, target, spath, index: int, payload: dict) -> None:
        """Rilascio sul filo: istruzione nuova dalla palette oppure spostamento di un elemento."""
        if "new" in payload:
            self.insert_instruction(payload["new"], (target, tuple(spath), index))
            return
        if not self.editable:
            return
        src, path = payload["rung"], tuple(payload["path"])
        cur = self.current_rungs()
        if payload.get("leg"):
            # inizio/fine di un ramo trascinati in un altro punto della stessa linea
            if target != src:
                return
            try:
                new = rung_edit.move_branch_leg(cur[src].text, path, payload["leg"], tuple(spath), index)
            except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
                self._report(e)
                return
            self._set_rung_text(cur, src, new)
            if self.apply_rungs(cur, tr("Sposta estremo del ramo"), [src]):
                end = payload["leg"] == "end"
                if not end:  # spostando l'inizio il ramo cambia posizione nella sua serie
                    b = path[-1]
                    if tuple(spath) == path[:-1] and index < b:
                        b = index
                    elif tuple(spath) == path + (0,):
                        b += index
                    path = path[:-1] + (b,)
                try:
                    el = rung_edit.get_element(new, path)
                    if el.__class__.__name__ == "Branch":
                        # la fine resta selezionata (da cima a fondo) per altri spostamenti
                        self.ladder.select_element(src, path, "bend" if end else "branch")
                except (RLLParseError, IndexError, rung_edit.RungEditError):
                    pass
            return
        try:
            if target == src:
                self._set_rung_text(cur, src, rung_edit.move(cur[src].text, path, tuple(spath), index))
                dst = src
            else:
                rest, frag = rung_edit.take(cur[src].text, path)
                self._set_rung_text(cur, src, rest)
                if target is None:
                    cur.append(RungData(frag + ";"))
                    dst = len(cur) - 1
                else:
                    self._set_rung_text(cur, target, rung_edit.insert(cur[target].text, tuple(spath), index, frag))
                    dst = target
        except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
            self._report(e)
            return
        self.apply_rungs(cur, tr("Sposta elemento"), [dst])

    def delete_selected_element(self) -> None:
        el = self.ladder.selected_element()
        if el is None or not self.editable:
            return
        ri, path, kind = el
        cur = self.current_rungs()
        try:
            if kind == "leg":  # inizio di un livello selezionato: si elimina solo quella riga del ramo
                self._set_rung_text(cur, ri, rung_edit.remove_level_at(cur[ri].text, tuple(path)))
            else:
                self._set_rung_text(cur, ri, rung_edit.remove(cur[ri].text, tuple(path)))
        except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
            self._report(e)
            return
        self.apply_rungs(cur, tr("Elimina livello del ramo") if kind == "leg" else tr("Elimina elemento"), [ri])

    def wrap_selected(self) -> None:
        el = self.ladder.selected_element()
        if el is None or not self.editable:
            return
        ri, path, _kind = el
        cur = self.current_rungs()
        try:
            self._set_rung_text(cur, ri, rung_edit.wrap_in_branch(cur[ri].text, tuple(path)))
        except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
            self._report(e)
            return
        if self.apply_rungs(cur, tr("Metti in parallelo"), [ri]):
            self.ladder.select_element(ri, path, "branch")

    def add_level_selected(self) -> None:
        el = self.ladder.selected_element()
        if el is None or not self.editable:
            return
        ri, path, kind = el
        bpath = tuple(path) if kind == "branch" else tuple(path[:-1]) if kind == "leg" else tuple(path[:-2])
        if not bpath:
            return
        cur = self.current_rungs()
        try:
            self._set_rung_text(cur, ri, rung_edit.add_level(cur[ri].text, bpath))
        except (RLLParseError, rung_edit.RungEditError, IndexError) as e:
            self._report(e)
            return
        if self.apply_rungs(cur, tr("Aggiungi livello"), [ri]):
            self.ladder.select_element(ri, bpath, "branch")

    # ------------------------------------------------------------ annulla / ripeti
    def can_undo(self) -> bool:
        if self.session.read_only_reason:
            return False
        if self.kind == "ST":
            return self.st.document().isUndoAvailable()
        return self.undo_stack.can_undo

    def can_redo(self) -> bool:
        if self.session.read_only_reason:
            return False
        if self.kind == "ST":
            return self.st.document().isRedoAvailable()
        return self.undo_stack.can_redo

    def undo(self) -> None:
        if self.session.read_only_reason:
            return
        if self.kind == "ST":
            self.st.undo()
            return
        st = self.undo_stack.undo()
        if st is not None:
            self._set_rungs(st, None)

    def redo(self) -> None:
        if self.session.read_only_reason:
            return
        if self.kind == "ST":
            self.st.redo()
            return
        st = self.undo_stack.redo()
        if st is not None:
            self._set_rungs(st, None)

    def discard_history(self) -> None:
        self.undo_stack.clear()

    # ------------------------------------------------------------ varie
    def goto_change(self, forward: bool = True, from_edge: bool = False) -> bool:
        if self.kind == "RLL":
            return self.ladder.goto_change(forward, from_edge)
        if self.kind == "ST":
            return self.st.goto_change(forward, from_edge)
        return False

    def has_changes(self) -> bool:
        if self.kind == "RLL":
            return any(it.status != "same" for it in self.ladder.items)
        if self.kind == "ST":
            return bool(self.st.changed_lines())
        return False

    def open_find(self, replace: bool = False) -> bool:
        if self.kind == "ST":
            self.find_bar.open_bar(replace)
            return True
        return False

    def focus_content(self) -> None:
        self.stack.currentWidget().setFocus()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", " ")
