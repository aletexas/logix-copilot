# Logix Copilot

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-lightgrey)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)

A viewer/editor for the ladder (RLL) and Structured Text logic stored in Studio 5000 / Logix
Designer **L5X export files**, designed to work side by side with an AI agent (Claude Code) that
reads and edits the same file on disk.

> [!IMPORTANT]
> **Unofficial, independent project.** Logix Copilot is **not** affiliated with, endorsed by,
> sponsored by or otherwise connected to **Rockwell Automation, Inc.**, **Microsoft Corporation**
> (including GitHub and its *Copilot* products) or **Anthropic, PBC**. See the
> [Disclaimer](#disclaimer).

> [!WARNING]
> Logix Copilot edits PLC program files. It does not compile, verify or download logic. Always
> review every change in Studio 5000 / Logix Designer and test it before it reaches a real
> controller: wrong logic on a running machine can damage equipment or hurt people.

> **Language:** the user interface is available in English and Italian. On first start it follows
> the Windows language (Italian on an Italian system, English otherwise); change it from
> *View → Language / Lingua* (the app offers to restart, reopening the same file).

> Status: **version 2.3.0**. Ladder and ST viewing and editing (text and graphical), surgical
> save, live diff of changes made on disk, global search and tag cross-references, tag creation
> and editing, Claude Code integration (MCP) and an embedded terminal, guided tour, dark theme.
> Not yet supported: FBD/SFC editing, deleting tags (see [Known limitations](#known-limitations)).

## Requirements

- **Windows 10 or 11** (64-bit). The app uses Windows-only APIs (`ReplaceFileW`, ConPTY via
  `pywinpty`, PowerShell); it does not run on macOS or Linux.
- **Python 3.12** to run from source or build the EXE (not needed to run a built EXE).
- **L5X files** exported from Studio 5000 / Logix Designer (whole controller, program, routine,
  rung or AOI exports; v20–v38). Studio 5000 itself is **not** required to open or edit them, but
  you need it to import the result back into a project.
- **Optional:** [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) and a Claude
  account, for the AI features. Everything else works without it.

## Running from source

```bat
git clone https://github.com/aletexas/logix-copilot.git
cd logix-copilot
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py [path\to\file.L5X]
.venv\Scripts\python -m pytest
```

## Building the EXE

```bat
build.bat
```

Runs the tests, generates the icon (`tools\make_icon.py`) and builds `dist\Logix_Copilot.exe`
with PyInstaller (single file, no console). The EXE accepts the path of an `.L5X` file as an
argument, so it can be associated with the extension (*Open with → Choose another app*).
The first start takes a few seconds because the EXE unpacks itself into a temporary folder.

### Version

The version number lives in `version.py` (`VERSION`): bump it before distributing a new build
(1.0.**1** fixes, 1.**1**.0 new features, **2**.0.0 major changes).
`build.bat` adds the build date and commit (`tools\make_version_info.py`, temporary file
`_build_info.py`; `+modifiche` is appended if there were uncommitted changes). The version is
shown in *? → Informazioni* (About), at the bottom of the start page and in the EXE's
*Properties → Details*. When running from source it reads "(da sorgente)".

## Usage

- **Guided tour**: on first start a short tour (7 steps) opens over the window: the layout, the toolbar
  buttons, the change colours, how to connect Claude and how it handles requests, the keyboard shortcuts.
  It opens only once (setting `tour_version`); *? → Tour guidato* (getting started tour) or the link on the
  start page opens it again. Arrow keys or Enter move between steps.
- **Open**: Ctrl+O, drag an `.L5X` onto the window, *File → File recenti* (recent files) or a
  command-line argument.
- **Reload**: F5. With *File → Aggiornamento automatico* (auto refresh) enabled the file is
  re-read automatically when it changes on disk (also when it is replaced by an atomic save).
- **Differences after a refresh**: added rungs in green, changed rungs in yellow, deleted rungs
  in red and struck through (they stay visible until the next refresh with changes); ST lines
  are coloured the same way, deleted lines are marked in red in the margin.
  Changed routines get an orange dot in the tree and on their tab; the tab header shows a legend
  of the colours in use.
  F8 / Shift+F8 (next / previous difference) step through all differences in the project: after
  the last one in the open routine they move on to the next changed routine (tree order) and
  after the last one they wrap around. The **Accetta modifiche** (accept changes) button (green
  check mark in the toolbar, also in the *Visualizza* menu) acknowledges the changes that came
  from disk and restores the normal view; your own unsaved edits stay highlighted until you save.
- **Ladder view**: Ctrl+wheel or Ctrl+= / Ctrl+- to zoom, Ctrl+0 for 100%; click to select a
  rung (Shift/Ctrl for several rungs), Ctrl+C copies the neutral text.
- **Ladder editing** (right-click on a rung, *Rung* menu or shortcuts; rung commands are not in
  the top toolbar, in the menu they have their own icons): double-click a rung or press Enter to
  open the neutral-text editor with a graphical preview and validation (syntax errors ask for
  confirmation, unknown instructions only give a warning). The comment is edited separately:
  double-click the comment box, or right-click the rung number → *Modifica commento rung*
  (edit rung comment; also for rungs without a comment) or Ctrl+M; leaving it empty removes it.
  Ins / Shift+Ins new rung below/above, Ctrl+D duplicate, Del delete, Alt+Up/Down move,
  Ctrl+C / Ctrl+V: with an element selected, copy and paste the element (pasted right after the
  selected element or at the end of the selected rung); with only the rung selected, copy the
  rung's neutral text and paste whole rungs (one per line). Ctrl+Z / Ctrl+Y.
  Unsaved edits are shown in lilac/light blue (deleted: struck through in purple), with `*` on
  the tab and in the tree; the coloured bar to the left of the rung shows changes on disk
  instead, so both stay visible at the same time. The selected rung has its number column
  coloured blue (paler when the view does not have focus). Errors in the rung text are
  underlined at the exact position.
- **Graphical editing** (editable routines):
  - *instruction palette* (second toolbar row: XIC, XIO, OTE, OTL, OTU, ONS, Branch,
    timers/counters, comparisons, math, JSR, NOP, *Altre…* (more) for all instructions and AOIs):
    drag an instruction onto the rung wire (a blue bar shows where it will be inserted) or click
    to insert it right after the selected element; the operand editor opens, with tag-name
    completion, description and value from the file. Dropping it below the last rung creates a
    new rung;
  - click an instruction to select it (orange outline), drag it to move it within the same rung,
    to another rung or into/out of a branch: the insertion point is always the closest one in
    the rung under the pointer, and near the top/bottom edge the view scrolls;
  - branch ends, as in Studio 5000 (on vertical lines the cursor becomes ↔): clicking the left
    line at the height of a level selects the start of that level (short blue bar) and Del
    removes only that branch leg (when a single leg is left the branch dissolves into the wire);
    clicking the right line selects the end of the branch from top to bottom (long blue bar):
    drag it to another point on the same wire to widen the branch over the elements it passes,
    or inside the first level to narrow it; Del with the end selected deletes the whole branch.
    The start can be dragged the same way;
  - double-click or F2: edit operands; Del: delete the selected element (with no element
    selected it deletes the rung); Ctrl+B: put in parallel (creates a branch around the
    element); *Aggiungi livello al ramo* (add branch level) from the context menu or the *Rung*
    menu.
  Everything goes through undo/redo and through the surgical save like the other edits.
- **Values from the file** (*Visualizza → Valori dal file*, on by default): tag values saved in
  the export ("Decorated" data) are shown in the ladder: a green dot inside true contacts (XIC
  at 1, XIO at 0) and energised coils, the value below box operands (for the `?` of
  TON/TOF/RTO/CTU/CTD the tag's PRE and ACC are shown), EN/DN status bits in green when they are
  1. These are the values **at export time** (date in the legend), not read from the PLC; tags,
  members, constant indexes, integer bits and aliases are resolved; expressions, computed
  indexes, module tags and AOI internal parameters have no value.
- **ST editing**: type directly in the editor; Ctrl+F find, Ctrl+H replace, F3 next.
- **Save (Ctrl+S)**: re-reads the file on disk and replaces only the modified routines.
  If one of them has also changed on disk a comparison appears: list of the differing rungs
  only, changed part highlighted in the text and a graphical preview of both versions, with
  *Mantieni la mia* (keep mine) / *Usa quella su disco* (use the one on disk) / *Annulla
  salvataggio* (cancel save). If the file is busy the save is retried for a few seconds; if it
  still fails the edits stay in memory. The save confirmation appears in the status bar.
- **File changed on disk while there are unsaved edits**: no automatic reload; a banner offers
  *Mostra differenze* (show differences), *Mantieni le mie* (keep mine: loads the external
  changes into the other routines and keeps yours) and *Scarta le mie e ricarica* (discard mine
  and reload).
- **Tree** (organised like the Studio 5000 Controller Organizer): *Controller* with controller
  tags at the top and the fault/power-up handlers; *Task* with programs in execution order (in
  each program the main routine first, then the others alphabetically) and unscheduled
  programs; *Add-On Instructions*; data types; I/O configuration (backplane, Ethernet ports
  A1/A2 and connected modules). Double-click on controller tags or on *Parametri e tag locali*
  (parameters and local tags): tab with the tag list; double-click on a data type: tab with its
  members; double-click on a module: the module's XML.
  Double-click (or Enter) on a routine to open it in a tab; a single click selects it and, if it
  is already open, switches to its tab.
  Ctrl+F filters by name (in an ST routine Ctrl+F searches the text).
  Right-click on a routine: *Mostra XML* (show XML).
- **Long rungs**: if a rung does not fit the window width it wraps; an arrow at the end of a row
  and one at the start of the next row show that it is the same rung
  (*Visualizza → Rung lunghi a capo* turns it off). A single branch or box wider than the window
  is not split.
- **Bottom panel** (messages, search/cross-references): closed at start-up to leave room for the
  ladder; it opens by itself with a search, or with the *Messaggi* button in the status bar
  (which shows how many unread messages there are). Drag its top edge to resize it; the size is
  remembered.
- **Tabs**: right-click a tab for *Chiudi* (close), *Chiudi tutte le altre* (close all others),
  *Chiudi tutte le schede* (close all tabs); the active tab has a coloured bar at the top and a
  bold title.
- **Aliases**: in the ladder, below the name of an alias tag its address is shown in a different
  colour; from top to bottom: tag comment, tag name, alias address (e.g. `EV3_T` and below it
  `<QE_Tank:13:O.2>`).
- **New tags**: if you search for a name that does not exist in the *Ricerca* (search) panel,
  *Crea il tag «name»…* appears (or *Nuovo tag…* in the tag tab): choose data type, array size,
  scope (controller or program; the open routine's program is suggested) and description. The
  tag is immediately available in operand completion and is written to the file on save
  (Ctrl+S), at the end of the right tag list and with the same formatting as the others; if
  someone has created it on disk in the meantime it is not duplicated. For atomic types, TIMER
  and COUNTER the initial values are written too; arrays, UDTs, AOIs and strings are initialised
  by Studio 5000 on import.
- **Editing tags**: right-click on a tag name (in the ladder, in ST text or in the tag list) →
  the first item is *Modifica tag «name»…* (edit tag). Name, description, data type, alias
  address, *Costante* (constant) and *Accesso esterno* (external access) can be changed.
  Renaming a tag also updates the rungs, the ST lines (not comments or strings) and the aliases
  that use it, as Studio 5000 does: for a controller tag every routine of the programs that do
  not have a tag with the same name, for a program tag only that program (plus the
  `Program:Name.Tag` forms). The dialog tells how many rungs/lines change; if a reference is in
  a routine that cannot be edited (FBD/SFC, pending online edits) the rename is not done. The
  new name and description are visible in the ladder right away; they are written to the file on
  save (Ctrl+S), changing only the tag's attributes and description (and, if the type changes,
  the initial values, which are reset). Undo/Redo in the routines already use the new name; to
  go back, rename the tag again. On the name of a tag that does not exist the item is *Crea
  tag…* (create tag).
- **Automatic search** (checkbox in the *Ricerca* panel): clicking a tag name in the ladder
  immediately searches for its references (the base tag is searched: `Timer[0].DN` → `Timer`).
- **Global search** (Ctrl+Shift+F, *Ricerca* panel): *Testo* (text) searches the neutral text,
  comments and ST lines; *Riferimenti tag* (tag references) finds the uses of a tag as an
  identifier (`Tag`, `Tag.Member`, `Tag[3]`, not same-named members of other tags) and shows the
  instructions that use it. Double-clicking a result opens the routine at that rung or line. The
  search includes unsaved edits.
- **Tag list** (Ctrl+T or double-click on controller tags): name, type, scope, description,
  initial value, alias; filter by text and scope; double-clicking a tag searches its references.
- **Raw XML** (Ctrl+U): the current routine's XML exactly as it is in the file, read-only.
- **Dark theme**: *Visualizza → Tema scuro* (the choice is remembered). FBD/SFC routines show
  the raw XML, protected routines only a notice.

### Logix Designer version and instruction names

The Logix Designer version that wrote the file is read from the L5X `SoftwareRevision`
attribute (it is also present in partial exports) and shown in the status bar, e.g.
`Logix Designer v38.00 — nomi IEC`. Starting with v36 Rockwell renamed 16 instructions:

| up to v35 | from v36 | | up to v35 | from v36 |
|---|---|---|---|---|
| MOV | MOVE | | LIM | LIMIT |
| EQU | EQ | | SQR | SQRT |
| NEQ | NE | | TRN | TRUNC |
| GRT | GT | | XPY | EXPT |
| GEQ | GE | | ACS | ACOS |
| LES | LT | | ASN | ASIN |
| LEQ | LE | | ATN | ATAN |
| TOD | TO_BCD | | FRD | BCD_TO |

- The ladder always shows the name written in the file; existing names are never changed.
- The palette and insertion use the names of the open file's version (*Altre…* lists only the
  ones valid for that version).
- In the rung text editor a name from the other version is underlined with the correct name
  ("MOV does not exist in Logix Designer v38: use MOVE"): it is a warning, it does not block.
- An AOI in the file named like a renamed instruction (e.g. `LIMIT` in a v33 project) is not
  flagged.
- If the file declares a version but contains names from the other one (file written by hand or
  by other tools) a notice appears below the toolbar, once.
- **Unsupported versions** (before v20, after v38, or missing version): the file opens
  **read-only**, with the reason in a banner and in the status bar; it can be browsed but not
  edited or saved. The supported versions are defined in `l5x/instructions.py`
  (`MIN_SUPPORTED_MAJOR`, `MAX_SUPPORTED_MAJOR`).

### Claude Code sees what you are looking at

With *Claude → Collega Claude Code* (connect Claude Code) the app starts a small local MCP
server (`http://127.0.0.1:47615/mcp`, on this PC only; the choice is remembered). Claude Code
connected to that server can read, without you having to describe it:

- the open file, the active routine, the selected rungs (number, neutral text, comment), the
  selected element, the visible rungs, line and selection in the ST editor, the tags selected
  in the list;
- routine contents, project search, tag details (type, description, alias, value in the file,
  UDT/AOI members), including unsaved edits;
- a screenshot of the active view or of the whole window.

Claude can also **show you** what it is talking about (it opens the routine and selects the
rungs or lines) and **propose edits**: ladder rungs, ST lines, new tags, a tag's
description/name/type/alias. Proposals become unsaved edits, highlighted like your own: you
review them, save them with Ctrl+S or undo them with Ctrl+Z (one Ctrl+Z per proposal). Claude
never saves the file. Before changing rungs Claude passes the text it read: if you have edited
them in the meantime the proposal is rejected. No proposals arrive while a dialog is open or
while the "file changed on disk" banner is shown. A proposed new tag is removed with a
right-click on the tag → *Elimina tag nuovo* (delete new tag); a change to a tag is reverted from
*Modifica tag*. *Claude → Consenti a Claude di proporre modifiche* (allow Claude to propose
edits, on by default) enables or disables them.
Claude knows the file's Logix Designer version (`get_context`) and with `list_instructions` it
reads the instructions valid for that version with their operands: a proposal using the other
version's name (e.g. `MOV` in a v38 file) is rejected with the correct name. On a file that is
read-only because of an unsupported version, proposals are rejected.

- **Segui Claude** (follow Claude; eye button in the toolbar, also in the *Claude* menu; active
  only while the connection is on): when on, the view goes where Claude is working: the routine
  it reads, the search it runs (in the *Ricerca* panel), the rungs it shows you or edits. When
  off, you stay where you are and work on something else: proposals arrive in the routine's tab
  in the background, with a message in the status bar; F8 takes you there. The choice is
  remembered.

To connect Claude Code (once): *Claude → Copia comando di collegamento* (copy connection command)
and paste it into the terminal
(`claude mcp add --transport http logix-copilot http://127.0.0.1:47615/mcp`),
or *Claude → Crea .mcp.json nella cartella del file* (create `.mcp.json` in the file's folder)
and open Claude Code in that folder (for Claude Code sessions running on this PC). Then ask, for
example, *"explain the selected rung"*.

**Claude desktop app (chat)**: its sessions cannot reach the PC's `127.0.0.1` and only use
"stdio" MCP servers started by the app. *Claude → Configurazione per l'app Claude desktop…*
copies the entry to paste into Claude's *Settings → Developer → Edit config* (then restart
Claude). Claude starts `Logix_Copilot.exe --mcp-stdio --port 47615`, which opens no window and
acts as a bridge to the running Logix Copilot; if the app is closed the tools reply that it must
be opened (no need to restart Claude). Node.js is not required. If the EXE is moved, the entry
must be created again.
In the status bar **● Claude** shows that the connection is active and displays the last
request. The port is changed with the `claude_port` settings key; if it is busy (for example by
another Logix Copilot window) the message says so.

### Terminal

The **Terminale** tab in the bottom panel, next to search / cross-references (also
*Visualizza → Terminale* or Ctrl+Alt+T), is a real terminal (PowerShell, rendered with xterm.js
as in VS Code) opened in the file's folder. It does not start anything by itself: typing
`claude` starts **Claude Code already connected** to Logix Copilot (the read tools and
`open_routine` are pre-approved; for edit proposals Claude asks for confirmation). After `exit`
any key opens a new shell. The terminal is created only the first time you open the tab, so it
does not slow down start-up. While the terminal has focus, keys (Ctrl+Z, Ctrl+S, F5, F8…) go to
the terminal, not to the app; Ctrl+C copies if there is selected text, otherwise interrupts;
Ctrl+V and right-click paste.

**Invia a Claude** (send to Claude; Ctrl+Alt+C, *Claude → Invia selezione a Claude*, right-click
on rungs, ST lines or tags): writes a reference to your selection on the terminal's command
line, e.g. `[Logix Copilot] MainProgram/MainRoutine, rung 3–5:`, **without pressing Enter**: you
complete the question yourself (with Claude already running in the terminal).

If Claude Code is not installed, `claude` shows the official install command (Node.js is not
required): `irm https://claude.ai/install.ps1 | iex`. The first time, Claude asks you to sign in
with your own account. Closing the app while a program (e.g. Claude) is running in the terminal
asks for confirmation. The EXE includes Qt's web engine for the terminal, so it is larger
(about 190 MB).

### Name

Since version 2.0.0 the app is called **Logix Copilot** (formerly *L5X Copilot*): the EXE is
`Logix_Copilot.exe`, the server for Claude is called `logix-copilot`, backups go to
`.logix_copilot_backup\`. On first start the settings saved under the old name (recent files,
theme, Claude options) are copied over. The Claude desktop app configuration and `.mcp.json`
files created earlier must be recreated from the *Claude* menu.

## Tests

The tests use the files in `tests\fixtures`. If a `File_Esempio_L5X` folder exists in the
project root (real project files, not versioned), its `.L5X` files are tested as well.

### Translations

Texts in the code are written in Italian (the source language) and wrapped in `tr()`
(`from i18n import tr`): `tr("Rung {n} di {tot}", n=3, tot=10)`. The English text goes in the
matching `i18n/en_*.py` catalogue, keyed by the exact Italian text. `tests/test_i18n.py` fails if
a text has no translation, if placeholders differ or if an f-string ends up inside `tr()`. The
language is read at startup (setting `language`), before the GUI modules are imported.

## Structure

| Module | Contents |
|---|---|
| `l5x/rawxml.py` | byte-offset index of every element and patch application |
| `l5x/document.py` | read-only model: programs, routines, rungs, ST lines, tags, AOIs, UDTs |
| `l5x/rll_parser.py` | lexer/parser/serializer for ladder neutral text, validation |
| `l5x/instructions.py` | instruction catalogue (graphical form, parameter names) |
| `l5x/edit.py` | minimal patch computation for RLL and ST routines |
| `l5x/st.py` | editor text ↔ ST lines conversion |
| `l5x/fileio.py` | lock-free reading, safe writing with retry, backups |
| `sync/merge.py` | routine-level merge and conflict detection |
| `sync/session.py` | work session (load, edit, save) without Qt |
| `sync/diff.py` | differences between two versions of the file (added, changed, deleted rungs/lines) |
| `sync/watcher.py` | change-detection debounce (pure logic) |
| `ui/ladder_layout.py` | rung layout into drawing primitives (testable without Qt) |
| `ui/ladder_view.py` | virtualised ladder view with zoom and selection |
| `ui/st_editor.py` | ST editor with line numbers and syntax highlighting |
| `ui/file_watcher.py` | QFileSystemWatcher + polling every second |
| `ui/main_window.py` | main window, tabs, state, refresh, save |
| `ui/routine_tab.py` | routine tab: ladder/ST view and editing |
| `ui/rung_editor.py` | neutral-text editor with preview and validation |
| `ui/compare_dialog.py` | side-by-side comparison and conflict dialog |
| `ui/tour.py` | guided tour shown on first start (*? → Tour guidato*) |
| `l5x/search.py` | global search and tag cross-references |
| `l5x/tag_edit.py`, `l5x/tag_change.py` | tag creation and editing (including reference renaming) |
| `ui/new_tag_dialog.py`, `ui/tag_edit_dialog.py` | tag creation and editing dialogs |
| `ui/search_panel.py`, `ui/tag_view.py`, `ui/xml_dialog.py` | search, tag list, raw XML |
| `mcp_link/server.py` | minimal MCP server over local HTTP (JSON-RPC, no external dependencies) |
| `mcp_link/stdio_bridge.py` | stdio → HTTP bridge for the Claude desktop app (`--mcp-stdio`) |
| `ui/claude_link.py`, `ui/claude_tools.py` | Claude Code connection and tools that read the view |
| `ui/terminal_panel.py`, `assets/terminal/` | Terminal tab (ConPTY + xterm.js); `claude` connected to the app |
| `i18n/` | interface translation: `tr()` and the English catalogue (`en_*.py`) |

## How the file rules are enforced

- **No locking**: the file is read entirely into memory with full sharing (including
  delete/rename) and the handle is closed immediately. No lock files.
- **Fidelity**: the file is never re-serialised. Only the changed byte ranges are replaced
  (a CDATA body, a `Number` value, `<Rung>`/`<Line>` blocks added or removed with the formatting
  of their neighbours). BOM, CRLF, indentation, attribute order and `ExportDate` stay intact.
- **No edits, no writes.**
- **Other people's work**: on save the file is re-read from disk and only the locally modified
  routines are applied; if one of them has also changed on disk a conflict is reported
  ("mine" / "disk" / cancel).
- **Safe writing**: temporary file in the same folder → verification → `ReplaceFileW`
  (preserves ACLs and creation date) with retries if the file is busy.
  Backup in `.logix_copilot_backup\` before the first save of the session.

## Known limitations

- It is not a PLC development environment: no compilation, download, PLC connection or full
  semantic check (validation checks syntax, known instructions and operand count; tag types
  are not checked).
- FBD and SFC routines: read-only, with raw XML view.
- Protected routines (`EncodedData`) and routines with pending online edits (rungs whose `Type`
  is not `N`): read-only.
- Graphical editing: inserting, moving and deleting instructions and branches; the values shown
  are those saved in the file, not read live from the PLC.
- Motion and safety instructions (MAS, MAH, DCS…): recognised but drawn as boxes without
  parameter labels.
- Tags: creation and editing of name, description, type, alias, constant and external access;
  tags cannot be deleted and array dimensions cannot be changed. AOI parameters and local tags,
  data types, modules and tasks: view only.
- Renaming updates rungs, ST lines and aliases; it does not update other references in the file
  (e.g. trends, program parameter connections, tags consumed by other controllers).
- Logix Designer versions: only the 16 instructions renamed in v36 are distinguished; whether an
  instruction exists in a given version is not checked (e.g. ATAN2 only from v35), and names in
  ST expressions or inside CPT are not verified.
- UTF-16/UTF-32 encoded files: not supported (Studio 5000 uses UTF-8).
- The single-file EXE takes a few seconds to start and some antivirus products may flag it
  (a typical PyInstaller false positive).

## Contributing

Issues and pull requests are welcome. Before opening a pull request:

- run `python -m pytest` (all tests must pass; the GUI tests run offscreen);
- write user-visible texts in Italian inside `tr()` and add the English translation (see
  [Translations](#translations));
- **never commit real PLC projects** or anything taken from a customer or employer: add only
  small synthetic fixtures under `tests/fixtures/` (the `.gitignore` blocks `.L5X`/`.ACD` files
  everywhere else).

Security problems: see [SECURITY.md](SECURITY.md), do not open a public issue.

## License

Logix Copilot is released under the [MIT License](LICENSE).

### Third-party software

The source code in this repository is MIT-licensed. It depends on, or bundles, the following
third-party components, each under its own license:

| Component | Use | License |
|---|---|---|
| [xterm.js](https://github.com/xtermjs/xterm.js) (+ `addon-fit`) | terminal rendering, bundled in `assets/terminal/` | MIT ([`LICENSE-xterm.txt`](assets/terminal/LICENSE-xterm.txt)) |
| [Qt for Python / PySide6](https://doc.qt.io/qtforpython/) (incl. Qt WebEngine) | user interface | LGPL-3.0 (or commercial) |
| [lxml](https://lxml.de/) | XML parsing | BSD-3-Clause |
| [pywinpty](https://github.com/andfoy/pywinpty) | Windows pseudo-console for the terminal | MIT |
| [PyInstaller](https://pyinstaller.org/) | builds the EXE (build-time only) | GPL-2.0 with bootloader exception |

PySide6, lxml and pywinpty are installed from PyPI and are not part of this repository. A built
`Logix_Copilot.exe` **does** contain them: if you redistribute the EXE you must also comply with
their licenses (in particular the LGPL-3.0 terms of Qt/PySide6).

## Disclaimer

Logix Copilot is an independent, unofficial open-source project. It is **not affiliated with,
endorsed by, sponsored by or supported by**:

- **Rockwell Automation, Inc.** Rockwell Automation, Allen-Bradley, Studio 5000, Studio 5000
  Logix Designer, RSLogix 5000, ControlLogix, CompactLogix and GuardLogix are trademarks of
  Rockwell Automation, Inc. "Logix" in this project's name refers only to the L5X file format it
  reads and does not imply any relationship with Rockwell Automation.
- **Microsoft Corporation.** Microsoft, Windows, PowerShell, GitHub, Microsoft Copilot and
  GitHub Copilot are trademarks of Microsoft Corporation. "Copilot" in this project's name is
  used in its generic sense of "assistant" and does not refer to, or imply any relationship
  with, Microsoft Copilot or GitHub Copilot. Logix Copilot does not use any Microsoft AI service.
- **Anthropic, PBC.** Claude and Claude Code are trademarks of Anthropic, PBC. Logix Copilot
  only offers an optional connection to Claude Code, which you install and sign in to with your
  own account under Anthropic's terms.

All other product and company names are trademarks of their respective owners and are used here
only to describe compatibility.

The software is provided "as is", without warranty of any kind (see [LICENSE](LICENSE)). You are
solely responsible for any logic you edit with it and for checking it before use on real
equipment.
