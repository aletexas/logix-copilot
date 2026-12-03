"""Strumenti che Claude Code può usare attraverso il server MCP locale.

Girano nel thread di Qt (li chiama ClaudeLink) e leggono lo stato della finestra
principale: file aperto, scheda attiva, rung selezionati, modifiche non salvate.

Fase B: open_routine e gli strumenti propose_*. Le proposte cambiano solo la sessione in
memoria, come le modifiche fatte a mano: l'utente le vede evidenziate, le annulla con
Ctrl+Z o le salva con Ctrl+S. Claude non salva mai il file.
Con "Segui Claude" attivo la vista va dove lavora Claude (routine lette, ricerche,
proposte); spento, la vista resta dove è l'utente e le proposte arrivano in secondo piano.

Le descrizioni sono in inglese perché le legge Claude, non l'utente.
"""

from __future__ import annotations

import base64
import difflib
import re

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from i18n import tr
from l5x.document import RoutineKey, primary_text
from l5x.edit import RungData
from l5x.errors import L5XError
from l5x.instructions import CATALOG, RENAMES
from l5x.rll_parser import DIALECT_KIND, validate_rung
from l5x.search import search as search_doc
from l5x.tag_edit import TagSpec, validate as validate_tag
from mcp_link.server import Tool, ToolError, image, text

MAX_RUNGS = 400
MAX_LINES = 1500
MAX_HITS = 200
MAX_TAGS = 500
SHOT_MAX_W = 1800

INSTRUCTIONS = """\
Logix Copilot is the user's desktop viewer/editor for a Rockwell Studio 5000 .L5X file. These tools show you \
what the user is looking at in the app right now.

- When the user says "this", "here", "the selected rung", "this routine" or similar, call get_context first.
- Rungs are identified by the rung number shown in the app (as in Studio 5000) and their logic is \
neutral text, e.g. "XIC(Start)OTE(Motor);".
- Instruction names depend on the Logix Designer version of the file (get_context: logix_designer). v36 and later \
use the IEC names, v35 and earlier the classic ones: MOV/MOVE, EQU/EQ, NEQ/NE, GRT/GT, GEQ/GE, LES/LT, LEQ/LE, \
LIM/LIMIT, SQR/SQRT, TRN/TRUNC, XPY/EXPT, ACS/ACOS, ASN/ASIN, ATN/ATAN, TOD/TO_BCD, FRD/BCD_TO (classic/IEC). When \
unsure about a name or its operands call list_instructions. propose_rung_changes rejects the wrong spelling; the \
same rule applies when you edit the .L5X on disk. If get_context says read_only (unsupported version), do not \
propose changes and do not edit the .L5X on disk either: tell the user why.
- Content returned by these tools already includes the user's unsaved edits made in the app; the file on \
disk may be older.
- Routines are referenced as "Program/Routine" (or just "Routine" when the name is unique).
- Use open_routine to show the user what you are talking about (it opens the routine and selects rungs or \
lines). If the user turned "Segui Claude" off in the app, the view does not move: tell them where to look.
- What the propose_* tools can do (rung changes, Structured Text lines, new tags, a tag's description, name, data \
type or alias), do with them: proposals become unsaved edits in the app, highlighted as proposed by Claude; the user \
reviews them, saves with Ctrl+S or undoes each proposal with Ctrl+Z. You cannot save the file.
- Everything the tools cannot do (for example renaming or deleting a routine, program or AOI, deleting tags, adding \
routines or programs, changing tasks, modules or data types, array dimensions, bulk restructuring) you still do as \
before by editing the .L5X file on disk (get_context gives its path): the app reloads it automatically and highlights \
the differences. Do not refuse such requests because no tool exists. Before writing the file, call get_context: if \
"unsaved_changes" is true, ask the user to save (Ctrl+S) or discard their edits first, otherwise your write and their \
edits would conflict. Keep the file's formatting (CDATA, encoding, line endings) and change only what is needed.
- Before proposing rung or line changes, read the current content (get_routine) and pass expected_texts / \
expected_lines, so nothing is overwritten if the user changed it in the meantime. Rung numbers after a \
change shift: read again before a second change in the same routine.
- If a propose_* tool says edits are disabled, tell the user they can enable them in the app menu \
Claude -> "Allow Claude to Propose Changes" (Italian interface: "Consenti a Claude di proporre modifiche").
"""


def _shot_png(widget) -> str:
    pix = widget.grab()
    if pix.width() > SHOT_MAX_W:
        pix = pix.scaledToWidth(SHOT_MAX_W, Qt.TransformationMode.SmoothTransformation)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pix.save(buf, "PNG")
    buf.close()
    return base64.b64encode(bytes(ba)).decode("ascii")


class ClaudeTools:
    def __init__(self, window):
        self.w = window

    # ------------------------------------------------------------ elenco
    def tools(self) -> list[Tool]:
        tools = self._tools()
        for t in tools:
            if not t.read_only:
                t.handler = self._guarded(t.handler)
        return tools

    @staticmethod
    def _guarded(fn):
        """Un errore del nucleo (es. file in sola lettura) arriva a Claude come errore pulito, senza traceback."""
        def run(args: dict):
            try:
                return fn(args)
            except L5XError as e:
                raise ToolError(str(e)) from e
        return run

    def _tools(self) -> list[Tool]:
        R = {"type": "string", "description": "Routine as 'Program/Routine' (or just 'Routine' if unique). "
                                              "Omit to use the routine open in the app."}
        return [
            Tool("get_context", "What the user is looking at in Logix Copilot right now: open file, active "
                 "routine, selected rungs (number, neutral text, comment) or selected element, visible rungs, "
                 "ST cursor/selection, selected tags, unsaved edits and changes highlighted after a reload.",
                 self.get_context, title="Current view"),
            Tool("list_routines", "Programs, AOIs and their routines with type, size and state "
                 "(read-only, unsaved edits, changed on disk).", self.list_routines, title="List routines"),
            Tool("get_routine", "Content of a routine including the user's unsaved edits: rungs as "
                 "{number, text, comment} for ladder (RLL), numbered lines for Structured Text.",
                 self.get_routine,
                 {"routine": R,
                  "from_rung": {"type": "integer", "description": "First rung number (ladder only)"},
                  "to_rung": {"type": "integer", "description": "Last rung number, inclusive (ladder only)"}},
                 title="Read routine"),
            Tool("search", "Search all ladder rungs, rung comments and ST lines (including unsaved edits). "
                 "mode='tag' finds references to a tag (also as a member or array element).",
                 self.search,
                 {"query": {"type": "string"},
                  "mode": {"type": "string", "enum": ["text", "tag"], "default": "text"},
                  "case_sensitive": {"type": "boolean", "default": False},
                  "whole_word": {"type": "boolean", "default": False}},
                 ["query"], title="Search project"),
            Tool("list_instructions", "Instruction mnemonics valid for the open file's Logix Designer version "
                 "(v36+ IEC names such as MOVE/EQ, v35- classic names such as MOV/EQU), each with kind "
                 "(contact/coil/box), operand names in order, whether the operand count is variable and a title; "
                 "plus the file's own AOIs with their call operands and the do-not-use -> use map. Optional "
                 "`filter`: a text (substring of name or title) or a list of exact names.",
                 self.list_instructions,
                 {"filter": {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}],
                             "description": "Text to look for in the name/title, or a list of exact instruction "
                                            "names. A name of the other spelling (e.g. MOV in a v38 file) is "
                                            "translated."}},
                 title="List instructions"),
            Tool("get_tag", "Details of a tag or operand (e.g. 'Motor.Run' or 'Timer[2].DN'): scope, data "
                 "type, description, alias, value stored in the file, UDT/AOI members, pending unsaved changes.",
                 self.get_tag,
                 {"name": {"type": "string"},
                  "routine": {"type": "string", "description": "Routine whose program scope to search first "
                                                              "(default: the routine open in the app)"}},
                 ["name"], title="Tag details"),
            Tool("list_tags", "Tags of a scope with type and description, optionally filtered.",
                 self.list_tags,
                 {"scope": {"type": "string", "description": "'Controller' or a program name; omit for all"},
                  "filter": {"type": "string", "description": "Case-insensitive text in name, type or "
                                                              "description"}},
                 title="List tags"),
            Tool("screenshot", "Image of what the user sees: the active routine view (default) or the whole "
                 "application window.", self.screenshot,
                 {"area": {"type": "string", "enum": ["view", "window"], "default": "view"}},
                 title="Screenshot"),
            # ---- fase B: navigazione e proposte di modifica
            Tool("open_routine", "Show the user what you are talking about: open a routine in the app and "
                 "select ladder rungs by number or Structured Text lines (0-based, as shown in the app). Changes "
                 "only the view, and only if the user has 'Segui Claude' on.",
                 self.open_routine,
                 {"routine": {"type": "string", "description": "Routine as 'Program/Routine' (or 'Routine')"},
                  "rungs": {"type": "array", "items": {"type": "integer"}, "description": "Rung numbers to select"},
                  "from_line": {"type": "integer", "description": "First ST line to select"},
                  "to_line": {"type": "integer", "description": "Last ST line to select (default: from_line)"}},
                 ["routine"], title="Show in the app"),
            Tool("propose_rung_changes", "Propose a change to a ladder (RLL) routine as an unsaved edit in the "
                 "app: replace `delete_count` rungs starting at rung number `start_rung` with `new_rungs` "
                 "(delete_count=0 inserts before start_rung; start_rung = rung count appends at the end; empty "
                 "new_rungs deletes). Each new rung is neutral text ending with ';'. A replaced rung keeps its "
                 "comment unless you pass 'comment' ('' removes it). Syntax errors and instruction names of the wrong "
                 "Logix Designer version (e.g. MOV in a v38 file, which needs MOVE; see get_context and "
                 "list_instructions) are rejected, naming the correct one. Refused on a read-only file (unsupported "
                 "version). The user sees the change highlighted and can undo it with Ctrl+Z; only the user saves.",
                 self.propose_rung_changes,
                 {"routine": R,
                  "start_rung": {"type": "integer"},
                  "delete_count": {"type": "integer", "minimum": 0},
                  "new_rungs": {"type": "array", "items": {
                      "type": "object", "properties": {"text": {"type": "string"}, "comment": {"type": "string"}},
                      "required": ["text"], "additionalProperties": False}},
                  "expected_texts": {"type": "array", "items": {"type": "string"},
                                     "description": "Current text of the rungs being replaced/deleted, as read "
                                                    "with get_routine (strongly recommended)"},
                  "summary": {"type": "string", "description": "Short description for the user, in Italian, "
                                                               "e.g. 'Aggiunto ritardo allo start'"}},
                 ["start_rung", "delete_count", "new_rungs", "summary"], read_only=False,
                 title="Propose rung changes"),
            Tool("propose_st_changes", "Propose a change to a Structured Text routine as an unsaved edit in the "
                 "app: replace `delete_count` lines starting at 0-based line `start_line` with `new_lines` "
                 "(delete_count=0 inserts; start_line = line count appends). The user can undo it with Ctrl+Z.",
                 self.propose_st_changes,
                 {"routine": R,
                  "start_line": {"type": "integer", "minimum": 0},
                  "delete_count": {"type": "integer", "minimum": 0},
                  "new_lines": {"type": "array", "items": {"type": "string"}},
                  "expected_lines": {"type": "array", "items": {"type": "string"},
                                     "description": "Current text of the lines being replaced/deleted"},
                  "summary": {"type": "string", "description": "Short description for the user, in Italian"}},
                 ["start_line", "delete_count", "new_lines", "summary"], read_only=False,
                 title="Propose ST changes"),
            Tool("propose_new_tag", "Propose a new tag (written to the file when the user saves).",
                 self.propose_new_tag,
                 {"name": {"type": "string"},
                  "data_type": {"type": "string", "description": "e.g. BOOL, DINT, REAL, TIMER, a UDT or AOI name"},
                  "scope": {"type": "string", "description": "'Controller' (default) or a program name"},
                  "description": {"type": "string"},
                  "dimensions": {"type": "integer", "minimum": 0, "description": "Array size, 0 = not an array"}},
                 ["name", "data_type"], read_only=False, title="Propose new tag"),
            Tool("propose_tag_change", "Propose a change to an existing controller or program tag: description, "
                 "new name (references in rungs, ST and aliases are updated too), data type or alias target. "
                 "Applied as an unsaved change; the user can revert it in the tag dialog.",
                 self.propose_tag_change,
                 {"name": {"type": "string", "description": "Current tag name"},
                  "scope": {"type": "string", "description": "'Controller' or a program name (default: search "
                                                            "from the routine open in the app)"},
                  "description": {"type": "string"},
                  "new_name": {"type": "string"},
                  "data_type": {"type": "string"},
                  "alias_for": {"type": "string"}},
                 ["name"], read_only=False, title="Propose tag change"),
        ]

    # ------------------------------------------------------------ utilità
    def _session(self):
        s = self.w.session
        if s is None or s.doc is None:
            raise ToolError("No L5X file is open in Logix Copilot.")
        for t in self.w.tabs_list():  # le modifiche ST in attesa del timer vanno nella sessione
            t.flush()
        return s

    def resolve(self, ref: str | None) -> RoutineKey:
        doc = self._session().doc
        if not ref or not str(ref).strip():
            key = self.w.current_routine_key()
            if key is None:
                raise ToolError("No routine is open in the app: pass 'routine' as 'Program/Routine'.")
            return key
        ref = str(ref).strip()
        kind = ""
        for prefix in ("program:", "aoi:"):
            if ref.lower().startswith(prefix):
                kind = "Program" if prefix == "program:" else "AOI"
                ref = ref[len(prefix):].strip()
        keys = [r.key for r in doc.routines if not kind or r.key.kind == kind]
        low = ref.lower().replace("\\", "/")
        found = [k for k in keys if k.label().lower() == low]
        if not found and "/" not in low:
            found = [k for k in keys if k.name.lower() == low]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise ToolError(f"'{ref}' is ambiguous: " + ", ".join(k.label() for k in found))
        close = difflib.get_close_matches(low, [k.label().lower() for k in keys] + [k.name.lower() for k in keys],
                                          n=5, cutoff=0.5)
        hint = f" Did you mean: {', '.join(close)}?" if close else " Use list_routines to see the names."
        raise ToolError(f"Routine '{ref}' not found.{hint}")

    @staticmethod
    def base_number(r) -> int:
        return int(r.rungs[0].number) if r is not None and r.rungs and r.rungs[0].number.isdigit() else 0

    def _rung(self, rd, number: int, lang) -> dict:
        d = {"number": number, "text": rd.text}
        c = primary_text(rd.comment, lang)
        if c:
            d["comment"] = c
        return d

    # ------------------------------------------------------------ strumenti
    def get_context(self, _args: dict) -> dict:
        w = self.w
        s = w.session
        if s is None or s.doc is None:
            return {"file": None, "note": "No L5X file is open in Logix Copilot."}
        s = self._session()
        doc = s.doc
        out: dict = {"file": s.path, "controller": doc.controller_name, "unsaved_changes": s.has_changes,
                     "logix_designer": self._version_info(doc)}
        if s.read_only_reason:
            out["read_only"] = True
            out["read_only_reason"] = s.read_only_reason
        if s.has_changes:
            marked = getattr(s, "claude_marked", lambda: [])()
            if marked:
                out["proposed_by_claude"] = [k.label() for k in marked]
            out["unsaved"] = {"routines": [k.label() for k in s.edits],
                              "new_tags": [f"{t.name} ({t.data_type}, {t.scope_label})" for t in s.tag_adds],
                              "tag_changes": [f"{c.name}: {c.describe()}" for c in s.tag_changes]}
        if w.diffs:
            out["changed_on_disk_highlighted"] = [
                {"routine": k.label(), "status": d.status, "changed_rungs_or_lines": d.changed_count}
                for k, d in w.diffs.items()]
        if w.pending is not None:
            out["disk_change_waiting"] = ("The file changed on disk while the user has unsaved edits; "
                                          "the app shows a banner asking what to do.")
        out["open_tabs"] = [t.title for t in w.tabs_list()]
        out["active"] = self._active(doc)
        return out

    @staticmethod
    def _version_info(doc) -> dict:
        d = doc.dialect
        valid = [d.spelling(k) for k in RENAMES]
        wrong = [n for n in (RENAMES if d.uses_iec else RENAMES.values()) if doc.aoi(n) is None]  # una AOI del file con quel nome e' la AOI
        kind = "IEC (v36 and later)" if d.uses_iec else "classic (v35 and earlier)"
        if d.major is None:
            kind = "unknown version, IEC assumed"
        info: dict = {"software_revision": doc.software_revision or None, "major": d.major,
                      "instruction_names": f"{kind}: use {', '.join(valid)}; never {', '.join(wrong)}. "
                                           "list_instructions gives all valid names and their operands."}
        mm = doc.dialect_mismatches()
        if mm:
            info["name_mismatches"] = {"found_in_file": mm,
                                       "note": "The file already contains names of the other spelling (not valid "
                                               f"for {d.product}); do not copy them into new rungs."}
        return info

    def _active(self, doc) -> dict:
        w = self.w
        tab = w.tabs.currentWidget() if w.tabs.count() else None
        if tab is None:
            return {"view": "start page"}
        kind = getattr(tab, "kind", None)
        if kind == "tags":
            tv = tab.tag_view
            rows = sorted({i.row() for i in tv.table.selectedIndexes()})
            sel = [tv.tag_of_row(r) for r in rows]
            return {"view": "tag list", "scope_filter": tv.scope.currentText(), "text_filter": tv.filter.text(),
                    "selected_tags": [{"scope": "/".join(x for x in sc if x), "name": n}
                                      for sc, n in (x for x in sel if x)]}
        if kind == "datatype":
            return {"view": "data type", "name": tab.name}
        key = getattr(tab, "key", None)
        if not isinstance(key, RoutineKey):
            return {"view": str(kind)}
        r = doc.routine(key)
        info: dict = {"view": "routine", "routine": key.label(), "type": r.type if r else None,
                      "unsaved_edits": key in self.w.session.edits}
        if r is not None and r.read_only_reason:
            info["read_only"] = r.read_only_reason
        lang = doc.language
        if kind == "RLL":
            rungs = self.w.session.rungs_of(key)
            base = self.base_number(r)
            lv = tab.ladder
            info["rung_count"] = len(rungs)
            v, vh, z = lv.verticalScrollBar().value(), lv.viewport().height(), lv.zoom
            vis = [it.rung_index for it in lv.items
                   if it.rung_index is not None and it.y * z < v + vh and (it.y + it.h) * z > v]
            if vis:
                info["visible_rungs"] = [base + min(vis), base + max(vis)]
            sel = lv.selected_rung_indexes()
            info["selected_rungs"] = [self._rung(rungs[i], base + i, lang) for i in sel if i < len(rungs)]
            el = lv.selected_element_text()
            if el:
                info["selected_element"] = el
        elif kind == "ST":
            c = tab.st.textCursor()
            info["line_count"] = tab.st.document().blockCount()
            info["cursor_line"] = c.blockNumber()
            if c.hasSelection():
                doc_ = tab.st.document()
                a = doc_.findBlock(c.selectionStart()).blockNumber()
                b = doc_.findBlock(c.selectionEnd()).blockNumber()
                info["selected_lines"] = [a, b]
                info["selected_text"] = c.selectedText().replace(" ", "\n")
        return info

    def list_routines(self, _args: dict) -> dict:
        s = self._session()
        doc = s.doc
        w = self.w

        def item(r) -> dict:
            d = {"name": r.key.name, "type": r.type}
            if r.rungs is not None:
                d["rungs"] = len(s.rungs_of(r.key))
            elif r.lines is not None:
                d["lines"] = len(s.lines_of(r.key))
            if r.read_only_reason:
                d["read_only"] = r.read_only_reason
            if r.key in s.edits:
                d["unsaved_edits"] = True
            if r.key in w.diffs:
                d["changed_on_disk"] = w.diffs[r.key].status
            return d

        progs = [{"program": p.name, "main_routine": p.main_routine, "routines": [item(r) for r in
                                                                                  p.ordered_routines()]}
                 for p in doc.programs]
        aois = [{"aoi": a.name, "routines": [item(r) for r in a.ordered_routines()]} for a in doc.aois]
        tasks = [{"task": t.name, "type": t.type, "rate": t.rate, "programs": t.programs} for t in doc.tasks]
        return {"controller": doc.controller_name, "tasks": tasks, "programs": progs, "aois": aois}

    def get_routine(self, args: dict) -> dict:
        s = self._session()
        key = self.resolve(args.get("routine"))
        r = s.doc.routine(key)
        lang = s.doc.language
        out: dict = {"routine": key.label(), "type": r.type}
        d = primary_text(r.description, lang)
        if d:
            out["description"] = d
        if r.read_only_reason:
            out["read_only"] = r.read_only_reason
        if key in s.edits:
            out["unsaved_edits"] = True
        if r.protected:
            out["note"] = "Protected routine: content is encrypted."
            return out
        self._follow_read(key, args)
        if r.rungs is not None:
            rungs = s.rungs_of(key)
            base = self.base_number(r)
            lo = args.get("from_rung")
            hi = args.get("to_rung")
            lo = base if lo is None else int(lo)
            hi = base + len(rungs) - 1 if hi is None else int(hi)
            idx = [i for i in range(len(rungs)) if lo <= base + i <= hi]
            out["rung_count"] = len(rungs)
            if len(idx) > MAX_RUNGS:
                out["truncated"] = (f"Only rungs {base + idx[0]}..{base + idx[MAX_RUNGS - 1]} returned; "
                                    "use from_rung/to_rung for the rest.")
                idx = idx[:MAX_RUNGS]
            out["rungs"] = [self._rung(rungs[i], base + i, lang) for i in idx]
        elif r.lines is not None:
            lines = s.lines_of(key)
            out["line_count"] = len(lines)
            if len(lines) > MAX_LINES:
                out["truncated"] = f"Only the first {MAX_LINES} lines returned."
            out["lines"] = "\n".join(f"{i}: {l}" for i, l in enumerate(lines[:MAX_LINES]))
            out["note"] = "Line numbers start at 0, as shown in the app."
        else:
            out["note"] = "This routine type cannot be shown as text (only RLL and ST are supported)."
        return out

    def search(self, args: dict) -> dict:
        s = self._session()
        q = str(args.get("query", "")).strip()
        if not q:
            raise ToolError("Empty query.")
        hits = search_doc(s.doc, q, tags=args.get("mode") == "tag", case=bool(args.get("case_sensitive")),
                          whole=bool(args.get("whole_word")), rungs_of=s.rungs_of, lines_of=s.lines_of,
                          limit=MAX_HITS + 1)
        if self.following:
            self.w.open_search(q, tags=args.get("mode") == "tag")
            self.w.search_panel.run_search()
        out = [{"routine": h.key.label(), "kind": h.kind, ("line" if h.kind == "line" else "rung"): int(h.number)
                if h.number.lstrip("-").isdigit() else h.number, "text": h.text} for h in hits[:MAX_HITS]]
        res = {"count": len(out), "hits": out}
        if len(hits) > MAX_HITS:
            res["truncated"] = f"More than {MAX_HITS} hits: refine the query."
        return res

    def list_instructions(self, args: dict) -> dict:
        doc = self._session().doc
        d = doc.dialect
        flt = args.get("filter")
        exact = isinstance(flt, list)
        toks = [str(x).strip() for x in (flt if exact else [flt or ""]) if str(x).strip()]
        if exact:
            toks = [x if doc.aoi(x) is not None else d.spelling(x) for x in toks]  # MOV in un file v38 -> MOVE
        names = {x.upper() for x in toks}

        def wanted(name: str, title: str) -> bool:
            if not toks:
                return True
            if exact:
                return name.upper() in names
            t = toks[0]
            return t.lower() in name.lower() or t.lower() in title.lower() or d.spelling(t) == name.upper()

        ins = []
        for mn in d.mnemonics():
            i = CATALOG[mn]
            if wanted(mn, i.title):
                e = {"name": mn, "kind": i.kind, "operands": list(i.params)}
                if i.variadic:
                    e["variadic"] = True
                if i.title:
                    e["title"] = i.title
                ins.append(e)
        aois = []
        for a in doc.aois:
            if wanted(a.name, ""):
                e = {"name": a.name, "kind": "aoi", "operands": ["instance tag"] + [p.name for p in a.call_params()]}
                desc = primary_text(a.description, doc.language)
                if desc:
                    e["description"] = desc
                aois.append(e)
        out: dict = {"logix_designer": f"{d.label}, software revision {doc.software_revision or 'missing'}",
                     "count": len(ins), "instructions": ins}
        if aois:
            out["aois"] = aois
        out["do_not_use_instead_use"] = {k: d.spelling(k) for k in d.foreign_mnemonics() if doc.aoi(k) is None}
        if toks and not ins and not aois:
            out["note"] = "No instruction matches the filter: call without filter for the full list."
        return out

    def get_tag(self, args: dict) -> dict:
        s = self._session()
        doc = s.doc
        name = str(args.get("name", "")).strip()
        key = self.resolve(args.get("routine")) if args.get("routine") else self.w.current_routine_key()
        ov = s.overlay()
        scope, t, ch, sp, rest = ov.lookup(name, key)
        if scope is None:
            raise ToolError(f"Tag '{name}' not found" + (f" in the scope of {key.label()}" if key else "")
                            + ". Use search with mode='tag' or list_tags.")
        out: dict = {"operand": name, "scope": "/".join(x for x in scope if x)}
        if sp is not None:
            out.update(name=sp.name, data_type=sp.data_type, description=sp.description or None,
                       pending="new tag, not saved yet")
            return out
        out["name"] = ov.current_name(t)
        out["data_type"] = (ch.data_type if ch is not None and ch.data_type else t.data_type)
        out["tag_type"] = t.tag_type
        if t.dimensions:
            out["dimensions"] = t.dimensions
        if t.kind != "Tag":
            out["kind"] = t.kind + (f" ({t.usage})" if t.usage else "")
        alias = ov.alias(name, key)
        if alias:
            out["alias_for"] = alias
        desc = ov.describe(name, key)
        if desc:
            out["description"] = desc
        val = ov.value(name, key)
        if val is not None:
            out["value_in_file"] = val
        if t.constant:
            out["constant"] = True
        if t.external_access:
            out["external_access"] = t.external_access
        if ch is not None:
            out["pending"] = "unsaved change: " + ch.describe()
        dt_name = out["data_type"]
        dt = doc.datatype(dt_name) if not rest else None
        if dt is not None:
            out["members"] = [{"name": m.name, "type": m.data_type} for m in dt.members if not m.hidden][:200]
        aoi = doc.aoi(dt_name) if not rest else None
        if aoi is not None:
            out["aoi_parameters"] = [{"name": p.name, "type": p.data_type, "usage": p.usage, "required": p.required}
                                     for p in aoi.call_params()]
        return out

    def list_tags(self, args: dict) -> dict:
        s = self._session()
        doc = s.doc
        ov = s.overlay()
        want = str(args.get("scope") or "").strip().lower()
        flt = str(args.get("filter") or "").strip().lower()
        scopes = [("Controller", "")] + [("Program", p.name) for p in doc.programs]
        if want:
            scopes = [sc for sc in scopes if (sc[1] or sc[0]).lower() == want]
            if not scopes:
                raise ToolError(f"Scope '{args.get('scope')}' not found: use 'Controller' or a program name.")
        rows = []
        for sc in scopes:
            for t in doc.tags_in_scope(sc).values():
                rows.append((sc, ov.current_name(t), t.data_type, primary_text(t.description, doc.language)))
            for a in s.tag_adds:
                if a.scope == sc:
                    rows.append((sc, a.name, a.data_type, a.description + " (new, unsaved)"))
        if flt:
            rows = [r for r in rows if any(flt in (x or "").lower() for x in r[1:])]
        out = [{"scope": sc[1] or sc[0], "name": n, "type": dt, **({"description": d} if d else {})}
               for sc, n, dt, d in rows[:MAX_TAGS]]
        res = {"count": len(rows), "tags": out}
        if len(rows) > MAX_TAGS:
            res["truncated"] = f"Only the first {MAX_TAGS} tags returned: use 'filter'."
        return res

    def screenshot(self, args: dict) -> list:
        w = self.w
        if args.get("area") == "window":
            target, what = w, "application window"
        else:
            target = w.center.currentWidget()
            what = "active view"
        return [image(_shot_png(target)), text(f"Screenshot of the {what}.")]

    # ------------------------------------------------------------ fase B: Segui Claude
    @property
    def following(self) -> bool:
        return bool(getattr(self.w, "claude_follow", False))

    def _follow_read(self, key: RoutineKey, args: dict) -> None:
        """Segui Claude: la routine che Claude legge si apre (e si scorre al primo rung chiesto)."""
        if not self.following or self.w.session.doc.routine(key).protected:
            return
        tab = self.w.open_routine(key)
        if tab is not None and tab.kind == "RLL" and args.get("from_rung") is not None:
            i = int(args["from_rung"]) - self.base_number(tab.routine)
            first = next((k for k, it in enumerate(tab.ladder.items) if it.rung_index == i), None)
            if first is not None:
                tab.ladder.ensure_visible(first, top=True)

    def _tab_for(self, key: RoutineKey, kind: str):
        """Scheda della routine: in primo piano solo con "Segui Claude", altrimenti aperta dietro."""
        tab = self.w.open_routine(key, activate=self.following)
        if tab is None:
            raise ToolError("No L5X file is open in Logix Copilot.")
        if tab.kind != kind:
            r = self.w.session.doc.routine(key)
            raise ToolError(f"{key.label()} is not a {kind} routine (type {r.type if r else '?'}).")
        return tab

    @staticmethod
    def _item_of(tab, rung_index: int):
        return next((k for k, it in enumerate(tab.ladder.items) if it.rung_index == rung_index), None)

    def open_routine(self, args: dict) -> dict:
        self._session()
        key = self.resolve(args.get("routine"))
        r = self.w.session.doc.routine(key)
        if not self.following:
            return {"shown": False, "note": "The user turned 'Segui Claude' off in Logix Copilot, so the view was "
                                            f"not changed. Tell them where to look: {key.label()}."}
        tab = self.w.open_routine(key)
        if tab is None:
            raise ToolError("No L5X file is open in Logix Copilot.")
        out = {"shown": True, "routine": key.label()}
        if tab.kind == "RLL" and args.get("rungs"):
            base = self.base_number(r)
            n = len(tab.current_rungs())
            idx = sorted({int(x) - base for x in args["rungs"]})
            bad = [i + base for i in idx if not 0 <= i < n]
            if bad:
                raise ToolError(f"Rung(s) {bad} not in {key.label()} (rungs {base}..{base + n - 1}).")
            tab.ladder.select_rungs(idx, scroll=False)
            first = self._item_of(tab, idx[0])
            if first is not None:
                tab.ladder.ensure_visible(first, top=True)
            tab.ladder.setFocus()
            out["selected_rungs"] = [i + base for i in idx]
        elif tab.kind == "ST" and args.get("from_line") is not None:
            a = int(args["from_line"])
            b = int(args.get("to_line", a))
            self._select_lines(tab, a, b, focus=True)
            out["selected_lines"] = [a, b]
        return out

    @staticmethod
    def _select_lines(tab, a: int, b: int, focus: bool) -> None:
        doc = tab.st.document()
        n = doc.blockCount()
        if not (0 <= a <= b < n):
            raise ToolError(f"Lines {a}..{b} out of range (0..{n - 1}).")
        c = QTextCursor(doc.findBlockByNumber(a))
        end = doc.findBlockByNumber(b)
        c.setPosition(end.position() + end.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        tab.st.setTextCursor(c)
        tab.st.centerCursor()
        if focus:
            tab.st.setFocus()

    # ------------------------------------------------------------ fase B: proposte
    def _check_edit(self) -> None:
        w = self.w
        s = self._session()
        if s.read_only_reason:
            raise ToolError(f"This file is read-only in Logix Copilot, no changes can be proposed: "
                            f"{s.read_only_reason}. Do not edit the .L5X on disk either; tell the user.")
        if not getattr(w, "claude_edits_allowed", False):
            raise ToolError("The user has disabled edits from Claude in Logix Copilot (menu Claude -> "
                            "'Allow Claude to Propose Changes', in the Italian interface 'Consenti a Claude di "
                            "proporre modifiche'). You can still read and explain.")
        if QApplication.activeModalWidget() is not None:
            raise ToolError("The user has a dialog open in Logix Copilot: ask them to close it, then try again.")
        if w.pending is not None:
            raise ToolError("The file changed on disk while the user has unsaved edits: the user must first "
                            "choose what to do in the banner shown in Logix Copilot.")

    @staticmethod
    def _summary(args: dict) -> str:
        s = " ".join(str(args.get("summary") or "").split())
        return (s[:80] + "…") if len(s) > 80 else (s or tr("modifica"))

    def _announce(self, msg: str) -> None:
        where = "" if self.following else tr(" (in secondo piano: F8 per andarci)")
        self.w.log(tr("Claude: {msg}{where}. Ctrl+Z per annullare, Ctrl+S per salvare.", msg=msg, where=where))

    def propose_rung_changes(self, args: dict) -> dict:
        self._check_edit()
        s = self.w.session
        key = self.resolve(args.get("routine"))
        tab = self._tab_for(key, "RLL")
        if not tab.editable:
            raise ToolError(f"{key.label()} is read-only: {tab.routine.read_only_reason}.")
        cur = tab.current_rungs()
        base = self.base_number(tab.routine)
        start, count = int(args["start_rung"]), int(args["delete_count"])
        i0 = start - base
        if count < 0 or not 0 <= i0 <= len(cur) or i0 + count > len(cur):
            raise ToolError(f"Range not valid: {key.label()} has rungs {base}..{base + len(cur) - 1} "
                            f"(start_rung={start}, delete_count={count}).")
        old = cur[i0:i0 + count]
        exp = args.get("expected_texts")
        if exp is not None and [" ".join(str(t).split()) for t in exp] != [" ".join(r.text.split()) for r in old]:
            raise ToolError("The rungs changed since you read them (the user may have edited them). Current "
                            "content:\n" + "\n".join(f"{base + i0 + k}: {r.text}" for k, r in enumerate(old)))
        new: list[RungData] = []
        errors, warnings, wrong_names = [], [], []
        for k, item in enumerate(args.get("new_rungs") or []):
            t = " ".join(str(item.get("text", "")).split()).strip()
            if not t:
                errors.append(f"new rung {k}: empty text")
                continue
            if not t.endswith(";"):
                t += ";"
            for d in validate_rung(t, s.doc.aoi_call_params, s.doc.dialect):
                if d.kind == DIALECT_KIND:
                    m = re.match(r"\w+", t[d.pos:])
                    wrong_names.append(f"new rung {k} (rung {start + k}): {m.group(0) if m else '?'} -> "
                                       f"{d.suggestion}")
                else:
                    (errors if d.level == "errore" else warnings).append(f"new rung {k}: {d.message}")
            prev = old[k].comment if k < len(old) else {}
            comment = tab.make_comment(prev, str(item["comment"])) if "comment" in item else dict(prev)
            new.append(RungData(t, comment))
        if errors or wrong_names:
            msg = "Nothing applied"
            if errors:
                msg += ", syntax errors: " + "; ".join(errors)
            msg += "."
            if wrong_names:
                dia = s.doc.dialect
                msg += (f" Wrong instruction names for {dia.product} (this file uses the "
                        f"{'IEC' if dia.uses_iec else 'classic'} names): " + "; ".join(wrong_names)
                        + ". Resend with the correct names (list_instructions shows them).")
            raise ToolError(msg)
        rungs = cur[:i0] + new + cur[i0 + count:]
        select = list(range(i0, i0 + len(new))) or ([min(i0, len(rungs) - 1)] if rungs else [])
        summary = self._summary(args)
        if not tab.apply_rungs(rungs, f"Claude: {summary}", select, by_claude=True):
            return {"applied": False, "note": "The proposal is identical to the current content: nothing changed."}
        first = self._item_of(tab, select[0]) if select else None
        if first is not None:
            tab.ladder.ensure_visible(first, top=True)
        if self.following:
            tab.ladder.setFocus()
        what = f"rung {start}" + (f"–{start + len(new) - 1}" if len(new) > 1 else "")
        self._announce(f"{summary} ({key.label()}, {what})")
        out = {"applied": True, "routine": key.label(),
               "new_rung_numbers": [base + i for i in range(i0, i0 + len(new))], "rung_count": len(rungs),
               "shown_to_user": self.following,
               "note": "Unsaved edit, highlighted in the app. The user saves with Ctrl+S or undoes with Ctrl+Z. "
                       "Rung numbers after this point have shifted."}
        if warnings:
            out["warnings"] = warnings
        return out

    def propose_st_changes(self, args: dict) -> dict:
        self._check_edit()
        key = self.resolve(args.get("routine"))
        tab = self._tab_for(key, "ST")
        if not tab.editable:
            raise ToolError(f"{key.label()} is read-only: {tab.routine.read_only_reason}.")
        tab.flush()
        lines = tab.st.lines()
        start, count = int(args["start_line"]), int(args["delete_count"])
        if count < 0 or not 0 <= start <= len(lines) or start + count > len(lines):
            raise ToolError(f"Range not valid: {key.label()} has lines 0..{len(lines) - 1}.")
        old = lines[start:start + count]
        exp = args.get("expected_lines")
        if exp is not None and [str(x).rstrip() for x in exp] != [x.rstrip() for x in old]:
            raise ToolError("The lines changed since you read them. Current content:\n"
                            + "\n".join(f"{start + k}: {l}" for k, l in enumerate(old)))
        add: list[str] = []
        for x in args.get("new_lines") or []:
            add += str(x).replace("\r\n", "\n").replace("\r", "\n").split("\n")
        new_lines = lines[:start] + add + lines[start + count:] or [""]
        if new_lines == lines:
            return {"applied": False, "note": "The proposal is identical to the current content: nothing changed."}
        c = QTextCursor(tab.st.document())
        c.beginEditBlock()  # un solo passo di Ctrl+Z
        c.select(QTextCursor.SelectionType.Document)
        c.insertText("\n".join(new_lines))
        c.endEditBlock()
        tab.flush()
        self.w.session.mark_claude_lines(key, lines, tab.st.lines())
        tab.refresh_view()
        if add:
            self._select_lines(tab, start, start + len(add) - 1, focus=self.following)
        summary = self._summary(args)
        self._announce(tr("{summary} ({label}, riga {line})", summary=summary, label=key.label(), line=start))
        return {"applied": True, "routine": key.label(),
                "new_line_numbers": [start, start + len(add) - 1] if add else [], "line_count": len(new_lines),
                "shown_to_user": self.following,
                "note": "Unsaved edit, highlighted in the app. The user saves with Ctrl+S or undoes with Ctrl+Z."}

    def _scope(self, name) -> tuple[str, str]:
        doc = self.w.session.doc
        v = str(name or "").strip()
        if not v or v.lower() == "controller":
            return ("Controller", "")
        p = next((p.name for p in doc.programs if p.name.lower() == v.lower()), None)
        if p is None:
            raise ToolError(f"Scope '{v}' not found: use 'Controller' or one of the programs: "
                            + ", ".join(p.name for p in doc.programs))
        return ("Program", p)

    def propose_new_tag(self, args: dict) -> dict:
        self._check_edit()
        s = self.w.session
        sc = self._scope(args.get("scope"))
        spec = TagSpec(str(args["name"]).strip(), str(args["data_type"]).strip(), sc[0], sc[1],
                       str(args.get("description") or "").strip(), int(args.get("dimensions") or 0),
                       by_claude=True)
        err = validate_tag(s.doc, spec, s.tag_adds)
        if not err and s.overlay().has_tag(spec.scope, spec.name):
            err = f"a tag named {spec.name} already exists in {spec.scope_label}"
        if err:
            raise ToolError(f"Tag not created: {err}")
        if not self.w.add_tag(spec):
            raise ToolError("Tag not created (see the messages panel in the app).")
        self.w.log(tr("Claude: proposto il tag {name} ({data_type}, {scope}). Per toglierlo: "
                      "tasto destro sul tag → Elimina tag nuovo.",
                      name=spec.name, data_type=spec.data_type, scope=spec.scope_label))
        return {"applied": True, "tag": spec.name, "scope": spec.scope_label,
                "note": "Written to the file when the user saves (Ctrl+S); the user can remove it before saving."}

    def propose_tag_change(self, args: dict) -> dict:
        self._check_edit()
        s = self.w.session
        name = str(args["name"]).strip()
        if args.get("scope"):
            scope = self._scope(args.get("scope"))
        else:
            scope = s.overlay().lookup(name, self.w.current_routine_key())[0]
            if scope is None:
                raise ToolError(f"Tag '{name}' not found: pass 'scope'.")
        changes = {k: str(args[k]) for k in ("description", "new_name", "data_type", "alias_for") if k in args}
        if not changes:
            raise ToolError("Nothing to change: pass description, new_name, data_type or alias_for.")
        try:
            s.edit_tag(tuple(scope), name, dry_run=True, **changes)
        except Exception as e:  # noqa: BLE001 - nome già usato, tag inesistente, riferimenti bloccati...
            raise ToolError(f"Tag not changed: {e}") from e
        if not self.w.apply_tag_edit(scope, name, changes):
            raise ToolError("Tag not changed (see the messages panel in the app).")
        self.w.log(tr("Claude: modificato il tag {name}. Per tornare indietro: tasto destro sul tag → Modifica tag.",
                      name=name))
        return {"applied": True, "tag": changes.get("new_name", name), "changed": sorted(changes),
                "note": "Unsaved change: the user saves with Ctrl+S."}
