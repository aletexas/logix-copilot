"""Finestra principale di Logix Copilot: apertura, refresh, differenze, modifica e salvataggio."""

from __future__ import annotations

import html
import json
import os
import sys
from datetime import datetime

from PySide6.QtCore import QByteArray, QProcess, QProcessEnvironment, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QFont, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
                               QStackedWidget, QStyle, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from l5x.document import Document, RoutineKey
from l5x.edit import current_rungs
from l5x.errors import SaveBlockedError, SaveError
from l5x.fileio import FileStamp
from l5x.instructions import dialect_for
from l5x.search import base_tag
from l5x.tag_edit import name_error
from sync.diff import RoutineDiff, diff_documents
from sync.merge import Conflict
from sync.session import SaveStatus, Session
from appinfo import APP_NAME, OLD_APP_NAME, ORG_NAME
from i18n import LANGUAGES, install_qt_translator, language, tr, trc
from version import version_label

from .claude_link import DEFAULT_PORT, ClaudeLink
from .compare_dialog import CompareDialog, ConflictDialog, as_items
from .ladder_layout import LadderContext
from .file_watcher import FileWatcher
from .icons import app_icon, icon, routine_icon_name, toolbar_icon, with_dot
from .loader import DocumentLoader
from .routine_tab import RoutineTab
from .info_tabs import DataTypeTab, TagsTab
from .new_tag_dialog import NewTagDialog
from .tag_edit_dialog import TagEditDialog
from .palette import InstructionPalette
from .search_panel import SearchPanel
from .theme import THEME, UI_FONT, apply_palette
from .tour import TOUR_VERSION, TourDialog
from .tree import ProjectTree
from .welcome import WelcomePage
from .xml_dialog import XmlDialog, routine_xml

MAX_RECENT = 10


def app_settings(org: str = ORG_NAME, name: str = APP_NAME, old_name: str = OLD_APP_NAME) -> QSettings:
    """Impostazioni dell'app; se sono vuote si copiano quelle del nome precedente (file recenti, tema...)."""
    s = QSettings(org, name)
    if not s.allKeys():
        old = QSettings(org, old_name)
        for k in old.allKeys():
            s.setValue(k, old.value(k))
        if old.allKeys():
            s.setValue("migrated_from", old_name)
        s.sync()
    return s


class _Banner(QFrame):
    """Avviso non bloccante: file cambiato su disco mentre ci sono modifiche locali."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("banner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.b_diff = QPushButton(tr("Mostra differenze"), self)
        self.b_keep = QPushButton(tr("Mantieni le mie"), self)
        self.b_reload = QPushButton(tr("Scarta le mie e ricarica"), self)
        self.b_keep.setObjectName("bannerPrimary")
        self.b_reload.setObjectName("bannerDanger")
        self.b_keep.setDefault(True)
        self.b_reload.setToolTip(tr("Scarta le modifiche non salvate e carica la versione su disco"))
        self.b_keep.setToolTip(tr("Carica le modifiche esterne alle altre routine e conserva le tue modifiche;\n"
                                  "se una routine è cambiata in entrambi i posti, al salvataggio ti verrà chiesto"))
        lay.addWidget(self.label, 1)
        # azione sicura e consigliata in evidenza, quella distruttiva in fondo e riconoscibile
        for b in (self.b_diff, self.b_keep, self.b_reload):
            lay.addWidget(b)
        self.apply_theme()
        self.hide()

    def apply_theme(self) -> None:
        danger = THEME.css("deleted_mark")
        self.setStyleSheet(f"QFrame#banner {{ background: {THEME.css('banner_bg')}; "
                           f"border-bottom: 1px solid {THEME.css('banner_border')}; }} QLabel {{ border: none; }}"
                           f"QPushButton#bannerPrimary {{ font-weight: bold; }}"
                           f"QPushButton#bannerDanger {{ color: {danger}; }}")


class _Notice(QFrame):
    """Avviso persistente con lo stile del banner (sola lettura, nomi delle istruzioni); non ha scelte da fare."""

    def __init__(self, parent, closable: bool):
        super().__init__(parent)
        self.setObjectName("banner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        lay.addWidget(self.label, 1)
        self.close_btn = QPushButton(tr("Nascondi"), self)
        self.close_btn.setVisible(closable)
        self.close_btn.clicked.connect(self.hide)
        lay.addWidget(self.close_btn)
        self.apply_theme()
        self.hide()

    def apply_theme(self) -> None:
        self.setStyleSheet(f"QFrame#banner {{ background: {THEME.css('banner_bg')}; "
                           f"border-bottom: 1px solid {THEME.css('banner_border')}; }} QLabel {{ border: none; }}")


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1400, 900)
        self.settings = settings or app_settings()
        self.session: Session | None = None
        self.diffs: dict[RoutineKey, RoutineDiff] = {}
        self.pending: tuple[Document, FileStamp | None] | None = None  # versione su disco in attesa (banner)
        self.uses_localized = False
        self._dialect_shown: frozenset[str] | None = None  # nomi sbagliati dell'ultimo avviso già mostrato
        self._ro_shown: str | None = None  # ultimo motivo di sola lettura già scritto nel log
        self.conflict_resolver = None  # per i test: callable(Conflict) -> "mine" | "disk" | None
        self.confirm_discard = None  # per i test: callable() -> "save" | "discard" | "cancel"
        self.confirm_restart = None  # per i test: callable() -> bool (riavviare dopo il cambio di lingua?)
        self.restarter = None  # per i test: callable(program, args) al posto dell'avvio del processo
        self.error_reporter = None  # per i test: callable(str) al posto del messaggio di errore
        self.confirm_close_terminal = None  # per i test: callable() -> bool (chiudere con Claude attivo?)
        self.terminal = None  # scheda "Terminale" (creata alla prima apertura: carica QtWebEngine)
        self._first_load = False
        self._state = "none"

        self.loader = DocumentLoader(self)
        self.loader.loaded.connect(self._on_loaded)
        self.loader.failed.connect(self._on_failed)
        self.watcher = FileWatcher(self)
        self.watcher.changed.connect(self._on_file_changed)

        central = QWidget(self)
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.banner = _Banner(central)
        self.banner.b_reload.clicked.connect(self.banner_reload)
        self.banner.b_keep.clicked.connect(self.banner_keep)
        self.banner.b_diff.clicked.connect(self.banner_diff)
        self.ro_notice = _Notice(central, closable=False)  # file di sola lettura (versione non supportata)
        self.dialect_notice = _Notice(central, closable=True)  # nomi delle istruzioni != versione dichiarata
        self.tabs = QTabWidget(central)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(lambda _i: self.update_actions())
        bar = self.tabs.tabBar()
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar.customContextMenuRequested.connect(self._tab_menu)
        bar.setExpanding(False)
        self.welcome = WelcomePage(central)
        self.welcome.openRequested.connect(self.open_dialog)
        self.welcome.pathRequested.connect(self.open_path)
        self.welcome.routineRequested.connect(self.open_routine)
        self.welcome.tourRequested.connect(self.show_tour)
        self.center = QStackedWidget(central)  # benvenuto quando non c'è nessuna scheda, altrimenti le schede
        self.center.addWidget(self.welcome)
        self.center.addWidget(self.tabs)
        cl.addWidget(self.banner)
        cl.addWidget(self.ro_notice)
        cl.addWidget(self.dialect_notice)
        cl.addWidget(self.center, 1)

        self.tree = ProjectTree(self)
        self.tree.routineActivated.connect(self.open_routine)
        self.tree.routineSelected.connect(self._show_if_open)
        self.tree.tagsRequested.connect(self.open_tags)
        self.tree.dataTypeRequested.connect(self.open_datatype)
        self.tree.moduleRequested.connect(self.show_module_xml)
        dock = QDockWidget(tr("Progetto"), self)
        dock.setObjectName("dock_tree")
        dock.setWidget(self.tree)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        self.resizeDocks([dock], [330], Qt.Orientation.Horizontal)

        self.bottom = QTabWidget(self)
        self.messages = QPlainTextEdit(self)
        self.messages.setReadOnly(True)
        self.messages.setMaximumBlockCount(2000)
        self.bottom.addTab(self.messages, tr("Messaggi"))
        self.search_panel = SearchPanel(self, self)
        self.search_panel.hitActivated.connect(self.goto_hit)
        self.bottom.addTab(self.search_panel, tr("Ricerca / riferimenti incrociati"))
        # il terminale vero (QtWebEngine + PowerShell) si crea solo quando si apre la scheda
        self.term_placeholder = QLabel(tr("Apertura del terminale…"), self)
        self.term_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bottom.addTab(self.term_placeholder, tr("Terminale"))
        self.bottom.currentChanged.connect(self._bottom_tab_changed)
        self.tree.xmlRequested.connect(self.show_xml)
        self.tree.tagRefsRequested.connect(self.find_references)
        # schede in alto, pannello messaggi/ricerca in basso: il bordo tra i due si trascina
        self.vsplit = QSplitter(Qt.Orientation.Vertical, self)
        self.vsplit.addWidget(central)
        self.vsplit.addWidget(self.bottom)
        self.vsplit.setChildrenCollapsible(True)
        self.vsplit.setCollapsible(0, False)
        self.vsplit.setStretchFactor(0, 1)
        self.vsplit.setStretchFactor(1, 0)
        self.vsplit.setHandleWidth(7)
        # chiuso all'avvio: lo spazio va alla ladder; si apre da solo per ricerche ed errori
        self.vsplit.setSizes([870, 0])
        self.vsplit.splitterMoved.connect(lambda *_: self._update_msg_button())
        self.setCentralWidget(self.vsplit)

        self.lbl_file = QLabel(tr("Nessun file aperto"))
        self.lbl_version = QLabel("")  # versione di Logix Designer del file aperto
        self.lbl_version.setStyleSheet("padding: 0 6px;")
        self.lbl_version.hide()
        self.lbl_mtime = QLabel("")
        self.lbl_state = QLabel("")
        self.lbl_claude = QLabel("")
        self.lbl_claude.hide()
        self._claude_timer = QTimer(self)
        self._claude_timer.setSingleShot(True)
        self._claude_timer.timeout.connect(self._update_claude_label)
        self._unread = 0
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._end_flash)
        self.msg_btn = QToolButton(self)
        self.msg_btn.setAutoRaise(True)
        self.msg_btn.setToolTip(tr("Mostra o nascondi il pannello messaggi e ricerca"))
        self.msg_btn.clicked.connect(self.toggle_bottom)
        self.bottom.currentChanged.connect(lambda _i: self._update_msg_button())
        sb = self.statusBar()
        sb.addPermanentWidget(self.msg_btn)
        sb.addWidget(self.lbl_file, 1)
        sb.addPermanentWidget(self.lbl_claude)
        sb.addPermanentWidget(self.lbl_version)
        sb.addPermanentWidget(self.lbl_mtime)
        sb.addPermanentWidget(self.lbl_state)

        # Il terminale (QtWebEngine) disegna con Direct3D: se la finestra nasce "normale", alla prima
        # apertura del terminale Qt distrugge e ricrea la finestra nativa (si vede un lampo, come se l'app
        # si chiudesse e riaprisse). Un widget RHI nascosto la fa nascere già pronta per Direct3D.
        self._rhi_keeper = None
        try:
            from PySide6.QtWidgets import QRhiWidget
            self._rhi_keeper = QRhiWidget(self)
            self._rhi_keeper.setFixedSize(1, 1)
            self._rhi_keeper.hide()
        except ImportError:  # Qt senza QRhiWidget: resta il lampo alla prima apertura, nient'altro
            pass

        self._build_actions()
        # il tema si applica sempre, anche quello chiaro: non deve dipendere dal tema di Windows
        self.set_dark(self.a_dark.isChecked())
        self.setAcceptDrops(True)
        geo = self.settings.value("geometry")
        if isinstance(geo, QByteArray):
            self.restoreGeometry(geo)
        st = self.settings.value("windowState")
        if isinstance(st, QByteArray):
            self.restoreState(st)
        sp = self.settings.value("bottomSplit")
        if isinstance(sp, QByteArray):
            self.vsplit.restoreState(sp)
        self._update_msg_button()
        self._update_center()
        self.update_actions()
        if self.settings.value("claude_link", False, type=bool):
            self.set_claude(True, remember=False)

    # ------------------------------------------------------------ azioni e menu
    def _act(self, text: str, slot, shortcut=None, std_icon=None, checkable=False, tip=None) -> QAction:
        a = QAction(text, self)
        if shortcut is not None:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        if std_icon is not None:
            a.setIcon(self.style().standardIcon(std_icon))
        a.setCheckable(checkable)
        if tip:
            a.setToolTip(tip)
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _tab_call(self, name: str, *args):
        def run(*_):
            tab = self.current_tab()
            if tab is not None:
                getattr(tab, name)(*args)
        return run

    def _build_actions(self) -> None:
        SP = QStyle.StandardPixmap
        self.a_open = self._act(tr("&Apri…"), self.open_dialog, QKeySequence.StandardKey.Open)
        self.a_save = self._act(tr("&Salva"), self.save, QKeySequence.StandardKey.Save, None,
                                tip=tr("Salva le modifiche nel file L5X (Ctrl+S)"))
        self.a_refresh = self._act(tr("&Ricarica"), self.refresh, "F5", None,
                                   tip=tr("Rilegge il file dal disco (F5)"))
        self.a_auto = self._act(tr("Aggiornamento &automatico"), self._toggle_auto, None, None, True,
                                tr("Ricarica da solo quando il file cambia su disco"))
        self.a_auto.setChecked(self.settings.value("auto_refresh", True, type=bool))
        self.a_backup = self._act(tr("Backup prima del primo salvataggio"), self._toggle_backup, None, None, True,
                                  tr("Copia il file in .logix_copilot_backup prima del primo salvataggio della sessione"))
        self.a_backup.setChecked(self.settings.value("backup", True, type=bool))
        self.a_undo = self._act(tr("Annulla"), self.undo, QKeySequence.StandardKey.Undo)
        self.a_redo = self._act(tr("Ripeti"), self.redo, ["Ctrl+Y", "Ctrl+Shift+Z"])
        self.a_next = self._act(tr("Differenza successiva"), lambda: self.goto_change(True), "F8",
                                tip=tr("Vai al prossimo rung o riga cambiati (F8)"))
        self.a_prev = self._act(tr("Differenza precedente"), lambda: self.goto_change(False), "Shift+F8",
                                tip=tr("Vai al rung o riga cambiati precedenti (Maiusc+F8)"))
        self.a_clear = self._act(tr("Accetta modifiche"), self.clear_highlights, None, None, False,
                                 tr("Dà l'ok alle modifiche arrivate dal disco: toglie i colori delle differenze "
                                    "e torna alla vista normale.\nLe tue modifiche non salvate restano evidenziate "
                                    "finché non salvi."))
        self.a_zoom_in = self._act(tr("Zoom avanti"), lambda: self._zoom(1.15), QKeySequence.StandardKey.ZoomIn)
        self.a_zoom_out = self._act(tr("Zoom indietro"), lambda: self._zoom(1 / 1.15), QKeySequence.StandardKey.ZoomOut)
        self.a_zoom_reset = self._act(tr("Zoom 100%"), lambda: self._zoom(None), "Ctrl+0")
        self.a_copy = self._act(tr("Copia (Ctrl+C)"), self._copy_rungs, None, None,
                                tip=tr("Copia l'elemento selezionato; se è selezionato solo il rung, "
                                       "copia il testo neutro dei rung selezionati (Ctrl+C)"))
        self.a_find = self._act(tr("Cerca…"), lambda: self._find(False), QKeySequence.StandardKey.Find)
        self.a_replace = self._act(tr("Sostituisci…"), lambda: self._find(True), "Ctrl+H")
        self.a_search = self._act(tr("Cerca in tutto il progetto…"), self.open_search, "Ctrl+Shift+F",
                                  tip=tr("Cerca un testo o i riferimenti di un tag in tutti i rung e le righe ST"))
        self.a_tags = self._act(tr("Elenco dei tag"), self.show_tags, "Ctrl+T")
        self.a_xml = self._act(tr("XML della routine…"), lambda: self.show_xml(None), "Ctrl+U",
                               tip=tr("Mostra l'XML grezzo della routine corrente (sola lettura)"))
        self.a_values = self._act(tr("Valori dal file"), self.set_values, None, None, True,
                                  tr("Mostra nella ladder i valori dei tag salvati nel file L5X (pallino verde sui "
                                     "contatti veri e sulle bobine eccitate, valori degli operandi nei box). "
                                     "Sono i valori al momento dell'esportazione, non letti dal PLC."))
        self.a_values.setChecked(self.settings.value("show_values", True, type=bool))
        self.a_wrap = self._act(tr("Rung lunghi a capo"), self.set_wrap, None, None, True,
                                tr("Se un rung non sta nella larghezza della finestra continua sulla riga sotto"))
        self.a_wrap.setChecked(self.settings.value("wrap_rungs", True, type=bool))
        self.a_dark = self._act(tr("Tema scuro"), self.set_dark, None, None, True)
        self.a_dark.setChecked(self.settings.value("dark", False, type=bool))
        self.a_quit = self._act(tr("&Esci"), self.close, QKeySequence.StandardKey.Quit)
        self.a_about = self._act(tr("&Informazioni"), self._about)
        self.a_tour = self._act(tr("&Tour guidato…"), lambda: self.show_tour(), None, None, False,
                                tr("La finestra, i pulsanti, i colori, come lavora Claude e le scorciatoie"))
        # lingua dell'interfaccia: i nomi restano nella propria lingua, il cambio vale dal riavvio
        self.lang_group = QActionGroup(self)
        self.lang_group.setExclusive(True)
        self.lang_actions: dict[str, QAction] = {}
        for code, name in LANGUAGES.items():
            a = QAction(name, self)
            a.setCheckable(True)
            a.setChecked(code == language())
            a.triggered.connect(lambda _=False, c=code: self.set_language(c))
            self.lang_group.addAction(a)
            self.lang_actions[code] = a
        port = self.settings.value("claude_port", DEFAULT_PORT, type=int)
        self.claude = ClaudeLink(self, port)
        self.claude.activity.connect(self._claude_activity)
        self.a_claude = self._act(tr("Collega Claude Code"), self.set_claude, None, None, True,
                                  tr("Avvia un piccolo server locale (solo su questo PC) che permette a Claude Code "
                                     "di vedere\nil file aperto, la routine e i rung selezionati"))
        self.a_claude_cmd = self._act(tr("Copia comando di collegamento"), self._copy_claude_cmd, None, None, False,
                                      tr("Copia il comando 'claude mcp add …' da eseguire una volta nel terminale"))
        self.a_claude_json = self._act(tr("Crea .mcp.json nella cartella del file"), self._write_mcp_json, None, None,
                                       False, tr("Claude Code avviato in quella cartella si collega da solo "
                                                 "(serve anche nell'app desktop di Claude)"))
        self.a_claude_desktop = self._act(tr("Configurazione per l'app Claude desktop…"), self._claude_desktop_config,
                                          None, None, False,
                                          tr("Copia la voce da aggiungere alla configurazione dell'app Claude desktop "
                                             "(chat): serve quando Claude non raggiunge il server locale"))
        self.a_claude_help = self._act(tr("Come funziona…"), self._claude_help)
        self.a_claude_edits = self._act(tr("Consenti a Claude di proporre modifiche"), self._toggle_claude_edits, None,
                                        None, True, tr("Claude può proporre rung, righe ST e tag: arrivano come "
                                                       "modifiche non salvate (Ctrl+Z annulla, Ctrl+S salva)"))
        self.a_claude_edits.setChecked(self.settings.value("claude_edits", True, type=bool))
        self.a_follow = self._act(tr("Segui Claude"), self._toggle_follow, None, None, True,
                                  tr("Attivo: la vista va dove lavora Claude (routine che legge, ricerche, rung che "
                                     "ti mostra o che modifica).\nSpento: resti dove sei e lavori su altro; le "
                                     "proposte di Claude arrivano in secondo piano (F8 per vederle)."))
        self.a_follow.setChecked(self.settings.value("claude_follow", True, type=bool))
        self.a_terminal = self._act(tr("Terminale"), self.show_terminal, "Ctrl+Alt+T", None, False,
                                    tr("Apre la scheda Terminale nel pannello in basso (Ctrl+Alt+T). Scrivendo "
                                       "claude parte Claude Code già collegato all'app."))
        self.a_send = self._act(tr("Invia selezione a Claude"), self.send_selection_to_claude, "Ctrl+Alt+C", None,
                                False, tr("Scrive nel terminale di Claude il riferimento a ciò che hai selezionato "
                                          "(rung, righe ST, tag), senza premere Invio (Ctrl+Alt+C)"))
        # operazioni sui rung (le scorciatoie sono sulla vista ladder: qui solo menu e barra)
        self.r_edit = self._act(tr("Modifica rung… (Invio)"), self._tab_call("edit_rung", None))
        self.r_comment = self._act(tr("Modifica commento rung… (Ctrl+M)"), self._tab_call("edit_comment"))
        self.r_above = self._act(tr("Nuovo rung sopra… (Maiusc+Ins)"), self._tab_call("insert_rung", True))
        self.r_below = self._act(tr("Nuovo rung sotto… (Ins)"), self._tab_call("insert_rung", False))
        self.r_dup = self._act(tr("Duplica (Ctrl+D)"), self._tab_call("duplicate_selected"))
        self.r_del = self._act(tr("Elimina (Canc)"), self._tab_call("delete_selected"))
        self.r_up = self._act(tr("Sposta su (Alt+Su)"), self._tab_call("move_selected", -1))
        self.r_down = self._act(tr("Sposta giù (Alt+Giù)"), self._tab_call("move_selected", 1))
        self.r_paste = self._act(tr("Incolla (Ctrl+V)"), self._tab_call("paste_rungs"))
        self.r_operands = self._act(tr("Modifica operandi… (F2)"), self._tab_call("edit_selected_element"))
        self.r_parallel = self._act(tr("Metti in parallelo (Ctrl+B)"), self._tab_call("wrap_selected"))
        self.r_level = self._act(tr("Aggiungi livello al ramo"), self._tab_call("add_level_selected"))
        self.rung_actions = [self.r_edit, self.r_comment, self.r_above, self.r_below, self.r_dup, self.r_del,
                             self.r_up, self.r_down, self.r_paste, self.r_operands, self.r_parallel, self.r_level]

        mb = self.menuBar()
        m = mb.addMenu(tr("&File"))
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu(tr("File &recenti"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addAction(self.a_save)
        m.addSeparator()
        m.addAction(self.a_refresh)
        m.addAction(self.a_auto)
        m.addAction(self.a_backup)
        m.addSeparator()
        m.addAction(self.a_quit)
        m = mb.addMenu(tr("&Modifica"))
        for a in (self.a_undo, self.a_redo):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_copy)
        m.addAction(self.a_find)
        m.addAction(self.a_replace)
        m.addAction(self.a_search)
        m = mb.addMenu(tr("R&ung"))
        for k, a in enumerate(self.rung_actions):
            if k in (2, 6, 8, 9):
                m.addSeparator()
            m.addAction(a)
        m = mb.addMenu(tr("&Visualizza"))
        for a in (self.a_next, self.a_prev, self.a_clear):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_zoom_reset):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_tags, self.a_xml, self.a_terminal, self.a_values, self.a_wrap, self.a_dark):
            m.addAction(a)
        m.addSeparator()
        self.lang_menu = m.addMenu(tr("Lingua / Language"))
        for a in self.lang_actions.values():
            self.lang_menu.addAction(a)
        m = mb.addMenu(tr("&Claude"))
        m.addAction(self.a_claude)
        m.addAction(self.a_follow)
        m.addAction(self.a_claude_edits)
        m.addSeparator()
        m.addAction(self.a_send)
        m.addSeparator()
        m.addAction(self.a_claude_cmd)
        m.addAction(self.a_claude_json)
        m.addAction(self.a_claude_desktop)
        m.addSeparator()
        m.addAction(self.a_claude_help)
        m = mb.addMenu(tr("&?"))
        m.addAction(self.a_tour)
        m.addSeparator()
        m.addAction(self.a_about)

        tb = QToolBar(tr("Principale"), self)
        tb.setObjectName("toolbar_main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.setIconSize(QSize(20, 20))
        for a in (self.a_open, self.a_save, self.a_refresh):
            tb.addAction(a)
        # l'aggiornamento automatico si attiva dal menu File; lo stato è nel suggerimento di Ricarica
        self.a_auto.toggled.connect(self._update_refresh_tip)
        self._update_refresh_tip()
        tb.addSeparator()
        for a in (self.a_prev, self.a_next, self.a_clear):
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.a_follow)
        # i comandi sui rung stanno nel menu del tasto destro e nel menu Rung (con le stesse icone)
        self.toolbar = tb
        self.addToolBar(tb)
        self._apply_toolbar_icons()
        # seconda riga: palette delle istruzioni (trascina sul filo o clic = inserisci dopo la selezione)
        self.addToolBarBreak()
        self.palette = InstructionPalette(
            self, aoi_names=lambda: [a.name for a in self.session.doc.aois]
            if self.session is not None and self.session.doc is not None else [])
        self.palette.instructionClicked.connect(self._palette_insert)
        self.palette.apply_icons(THEME.dark)
        self.addToolBar(self.palette)

    def _palette_insert(self, mnemonic: str) -> None:
        tab = self.current_tab()
        if tab is not None and tab.kind == "RLL":
            tab.insert_instruction(mnemonic)
            tab.ladder.setFocus()

    def _apply_toolbar_icons(self) -> None:
        self._style_tabs()
        dark = THEME.dark
        for a, ic in ((self.a_open, "open"), (self.a_save, "save"), (self.a_refresh, "reload"),
                      (self.a_prev, "diff_prev"), (self.a_next, "diff_next"), (self.a_clear, "accept"),
                      (self.a_follow, "follow"), (self.a_terminal, "terminal")):
            a.setIcon(toolbar_icon(ic, dark))
        for a, ic in ((self.r_above, "rung_above"), (self.r_below, "rung_below"), (self.r_edit, "rung_edit"),
                      (self.r_del, "rung_delete"), (self.r_up, "move_up"), (self.r_down, "move_down")):
            a.setIcon(toolbar_icon(ic, dark))  # menu Rung
        if isinstance(getattr(self, "palette", None), InstructionPalette):  # prima esiste solo QWidget.palette()
            self.palette.apply_icons(THEME.dark)

    def _update_refresh_tip(self, *_) -> None:
        self.a_refresh.setToolTip(
            tr("Rilegge il file dal disco (F5)\nAggiornamento automatico attivo (menu File)")
            if self.a_auto.isChecked()
            else tr("Rilegge il file dal disco (F5)\nAggiornamento automatico disattivato (menu File)"))

    def update_actions(self) -> None:
        self._update_center()
        has = self.session is not None and self.session.doc is not None
        self.a_refresh.setEnabled(self.session is not None)
        ro = has and self.session.read_only_reason is not None
        self.a_save.setEnabled(has and self.session.has_changes and not ro)
        tab = self.current_tab()
        self.a_undo.setEnabled(tab is not None and not ro and tab.can_undo())
        self.a_redo.setEnabled(tab is not None and not ro and tab.can_redo())
        for a in (self.a_next, self.a_prev):
            a.setEnabled(has and (bool(self.diffs) or (self.session is not None and self.session.has_changes)))
        self.a_clear.setEnabled(bool(self.diffs))
        self.a_search.setEnabled(has)
        self.a_claude_json.setEnabled(self.session is not None)
        self.a_follow.setEnabled(self.claude.running)
        self.a_xml.setEnabled(tab is not None and tab.routine is not None)
        rll = tab is not None and tab.kind == "RLL"
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_zoom_reset, self.a_copy):
            a.setEnabled(rll)
        mapping = {}
        if rll:
            mapping = {self.r_edit: tab.a_edit, self.r_comment: tab.a_comment, self.r_above: tab.a_add_above,
                       self.r_below: tab.a_add_below, self.r_dup: tab.a_dup, self.r_del: tab.a_del,
                       self.r_up: tab.a_up, self.r_down: tab.a_down, self.r_paste: tab.a_paste,
                       self.r_operands: tab.a_operands, self.r_parallel: tab.a_parallel, self.r_level: tab.a_level}
        for a in self.rung_actions:
            a.setEnabled(bool(mapping) and mapping[a].isEnabled())
        if hasattr(self, "palette"):
            self.palette.set_enabled(rll and tab.editable)

    # ------------------------------------------------------------ apertura
    def open_dialog(self) -> None:
        start = self.settings.value("last_dir", "") or ""
        path, _ = QFileDialog.getOpenFileName(self, tr("Apri file L5X"), start,
                                                tr("File L5X (*.L5X *.l5x);;Tutti i file (*)"))
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> None:
        path = os.path.abspath(path)
        if self.session is not None and os.path.normcase(self.session.path) == os.path.normcase(path):
            self.refresh()
            return
        if not os.path.isfile(path):
            QMessageBox.warning(self, APP_NAME, tr("File non trovato:\n{path}", path=path))
            return
        if not self._maybe_save():
            return
        self.watcher.stop()
        self.loader.cancel()
        while self.tabs.count():
            self._close_tab(0)
        self.tree.reset()
        self.search_panel.results.clear()
        self.search_panel.hits = []
        self.diffs = {}
        self.pending = None
        self.banner.hide()
        self._reset_version_ui()
        self.session = Session(path, backup=self.a_backup.isChecked())
        self._first_load = True
        self.settings.setValue("last_dir", os.path.dirname(path))
        self._set_state("loading")
        self.lbl_file.setText(path)
        self.log(tr("Apertura di {path}", path=path))
        self.loader.load(path)

    def refresh(self) -> None:
        if self.session is None:
            return
        self._set_state("loading")
        self.loader.load(self.session.path)

    def _on_loaded(self, doc: Document, st: FileStamp | None) -> None:
        s = self.session
        if s is None or os.path.normcase(doc.path or "") != os.path.normcase(s.path):
            return
        if self._first_load:
            self._first_load = False
            s.accept(doc, st, keep_edits=False)
            self.diffs = {}
            self._add_recent(s.path)
            self.log(tr("Caricato: {counts}", counts=", ".join(doc_counts(doc, short=True))))
            self.watcher.watch(s.path, st)
            self._after_doc_change()
            return
        if s.doc is not None and doc.sha256 == s.doc.sha256:
            s.stamp = st
            self.watcher.mark_loaded(st)
            if self.pending is not None:  # il file è tornato com'era: niente da decidere
                self.pending = None
                self.banner.hide()
            self._set_state("sync")
            self._update_status()
            return
        self.watcher.mark_loaded(st)
        if s.has_changes:
            self.pending = (doc, st)
            self._show_banner()
            self._set_state("external")
            return
        self._adopt(doc, st, keep_edits=False)

    def _adopt(self, doc: Document, st: FileStamp | None, keep_edits: bool) -> None:
        s = self.session
        old = s.doc
        s.accept(doc, st, keep_edits=keep_edits)
        self.diffs = diff_documents(old, doc) if old is not None else {}
        self.pending = None
        self.banner.hide()
        self._log_changes()
        self._after_doc_change()

    def _after_doc_change(self) -> None:
        s = self.session
        doc = s.doc
        self.uses_localized = any(k for _r, g in doc.iter_rungs() for k in g.comment)
        if self.search_panel.hits:
            self.search_panel.run_search()  # i risultati restano coerenti con il file attuale
        self.tree.populate(doc, set(self.diffs))
        self.tree.set_edited(set(s.edits))
        for i in range(self.tabs.count()):
            self.tabs.widget(i).refresh_view()
            self._decorate_tab(i)
        self._update_version_ui()
        self._set_state("sync")
        self._update_status()
        self.update_actions()

    # ------------------------------------------------------------ versione di Logix Designer
    def _reset_version_ui(self) -> None:
        """Nessun file (o file nuovo in apertura): niente versione, niente avvisi, palette coi nomi IEC."""
        self._dialect_shown = None
        self._ro_shown = None
        self.lbl_version.hide()
        self.ro_notice.hide()
        self.dialect_notice.hide()
        self.palette.set_dialect(dialect_for(None))

    def _update_version_ui(self) -> None:
        """Etichetta della versione, palette, sola lettura e avviso sui nomi: va rifatto a ogni (ri)caricamento."""
        s = self.session
        if s is None or s.doc is None:
            self._reset_version_ui()
            return
        doc = s.doc
        self.palette.set_dialect(doc.dialect)
        rev = (doc.software_revision or "").strip().lstrip("vV")
        names = tr("nomi IEC") if doc.dialect.uses_iec else tr("nomi classici")
        reason = s.read_only_reason
        if reason:
            self.lbl_version.setText(tr("Logix Designer v{rev} — sola lettura", rev=rev)
                                     if rev and doc.software_major is not None
                                     else tr("Versione non riconosciuta — sola lettura") if rev
                                     else tr("Versione non indicata — sola lettura"))
            self.lbl_version.setStyleSheet("padding: 0 6px; color: #e07b00; font-weight: bold;")
            self.lbl_version.setToolTip(tr("Sola lettura: {reason}", reason=reason))
        else:
            self.lbl_version.setText(tr("Logix Designer v{rev} — {names}", rev=rev, names=names))
            self.lbl_version.setStyleSheet("padding: 0 6px;")
            self.lbl_version.setToolTip(tr("Versione di Logix Designer che ha esportato il file: decide come si "
                                           "scrivono alcune istruzioni (MOV/MOVE, EQU/EQ...)"))
        self.lbl_version.show()
        # sola lettura: avviso fisso finché il file è aperto, nel log solo quando il motivo cambia
        if reason:
            self.ro_notice.label.setText(tr("<b>Sola lettura:</b> {reason}. Il file si può consultare ma non "
                                            "modificare né salvare.", reason=html.escape(reason)))
            self.ro_notice.show()
            if reason != self._ro_shown:
                self.log(tr("Sola lettura: {reason}", reason=reason), "warn")
        else:
            self.ro_notice.hide()
        self._ro_shown = reason
        # nomi delle istruzioni che contraddicono la versione dichiarata: si segnala al primo caricamento
        # e poi solo se cambia l'insieme dei nomi (non i conteggi, non a ogni aggiornamento automatico)
        warn = doc.dialect_warning()
        wrong = frozenset(doc.dialect_mismatches())
        if warn is None:
            self.dialect_notice.hide()
        elif wrong != self._dialect_shown:
            self.dialect_notice.label.setText(tr("<b>Attenzione:</b> {warn}. Nell'editor del testo del rung "
                                                 "(Modifica rung…) le istruzioni con il nome sbagliato sono sottolineate.",
                                                 warn=html.escape(warn)))
            self.dialect_notice.show()
            self.log(warn, "warn")
        self._dialect_shown = wrong if warn is not None else None

    def _on_failed(self, msg: str) -> None:
        if self._first_load:
            self._first_load = False
            path = self.session.path if self.session else ""
            self.session = None
            self._set_state("none")
            self.lbl_file.setText(tr("Nessun file aperto"))
            self.log(tr("Impossibile aprire {path}: {msg}", path=path, msg=msg))
            QMessageBox.critical(self, APP_NAME, tr("Impossibile aprire il file:\n{path}\n\n{msg}", path=path, msg=msg))
            self.update_actions()
            return
        self.log(tr("Lettura non riuscita ({msg}). Vista precedente mantenuta, nuovo tentativo tra poco.", msg=msg), "warn")
        self._set_state("error", msg)
        self.watcher.load_failed()

    def _on_file_changed(self) -> None:
        if self.session is None:
            return
        if self.a_auto.isChecked() or self.session.has_changes:
            # con modifiche locali si legge comunque, ma non si adotta: decide l'utente (banner)
            self.refresh()
        else:
            self._set_state("external")
            self.log(tr("Il file è stato modificato su disco. Premi F5 per ricaricare."))

    def _toggle_auto(self, on: bool) -> None:
        self.settings.setValue("auto_refresh", on)
        if on and self._state == "external" and self.pending is None:
            self.refresh()

    def _toggle_backup(self, on: bool) -> None:
        self.settings.setValue("backup", on)
        if self.session is not None:
            self.session.backup = on

    def _log_changes(self) -> None:
        if not self.diffs:
            self.log(tr("File ricaricato: nessuna differenza nella logica."))
            return
        parts = []
        for k, d in self.diffs.items():
            n = d.changed_count
            if d.status == "added":
                parts.append(tr("{label} (aggiunta)", label=k.label()))
            elif d.status == "deleted":
                parts.append(tr("{label} (eliminata)", label=k.label()))
            elif n == 1:
                parts.append(tr("{label} ({n} modifica)", label=k.label(), n=n))
            elif n:
                parts.append(tr("{label} ({n} modifiche)", label=k.label(), n=n))
            else:
                parts.append(k.label())
        self.log(tr("File ricaricato. Routine cambiate: {routines}", routines=", ".join(parts)))

    # ------------------------------------------------------------ banner modifiche esterne
    def _conflicting_keys(self, doc: Document) -> list[RoutineKey]:
        out = []
        for k, e in self.session.edits.items():
            r = doc.routine(k)
            if r is None or r.sha256 != e.base_hash:
                out.append(k)
        return out

    def _show_banner(self) -> None:
        doc, _st = self.pending
        both = self._conflicting_keys(doc)
        msg = tr("<b>Il file è stato modificato su disco</b> mentre hai modifiche non salvate.")
        problem = doc.version_problem
        if problem:  # le modifiche locali non si potrebbero più salvare: si può solo scartarle
            msg += tr(" Il file su disco ora è di una versione non supportata: {problem}. "
                      "Le tue modifiche non si possono più salvare.", problem=html.escape(problem))
        self.banner.b_keep.setEnabled(not problem)
        if both:
            msg += tr(" Anche routine che hai modificato sono cambiate: {routines}.",
                      routines=", ".join(k.label() for k in both))
        self.banner.label.setText(msg)
        self.banner.show()
        self.log(tr("File modificato su disco con modifiche locali non salvate: scegli nel banner come procedere."))

    def banner_reload(self) -> None:
        if self.pending is None:
            return
        doc, st = self.pending
        self.session.discard()
        for i in range(self.tabs.count()):
            self.tabs.widget(i).discard_history()
        self.log(tr("Modifiche locali scartate, ricaricata la versione su disco."))
        self._adopt(doc, st, keep_edits=False)

    def banner_keep(self) -> None:
        if self.pending is None:
            return
        doc, st = self.pending
        if doc.version_problem:
            return  # il pulsante è disattivato: le modifiche non si potrebbero più salvare
        both = self._conflicting_keys(doc)
        self._adopt(doc, st, keep_edits=True)
        if both:
            self.log(tr("Mantenute le tue modifiche. Routine cambiate anche su disco (al salvataggio sceglierai): "
                        "{routines}", routines=", ".join(k.label() for k in both)))
        else:
            self.log(tr("Caricate le modifiche esterne; le tue modifiche sono state mantenute."))

    def _compare_items(self, edit, r, lang):
        """(mia, disco, tipo) come elenchi (testo, commento) per il confronto."""
        if edit.rungs is not None:
            mine = as_items(rungs=edit.rungs, lang=lang)
            disk = as_items(rungs=current_rungs(r), lang=lang) if r is not None and r.rungs is not None else None
            return mine, disk, "RLL"
        mine = as_items(lines=edit.lines or [])
        disk = as_items(lines=r.lines) if r is not None and r.lines is not None else None
        return mine, disk, "ST"

    def ladder_ctx(self, doc: Document, key: RoutineKey) -> LadderContext:
        return LadderContext(describe=lambda op: doc.lookup_description(op, key), aoi_params=doc.aoi_call_params)

    def compare_pages(self, doc: Document) -> list[tuple]:
        pages = []
        for k, e in self.session.edits.items():
            r = doc.routine(k)
            mine, disk, kind = self._compare_items(e, r, doc.language)
            if disk is not None and r.sha256 == e.base_hash:
                continue  # non cambiata su disco
            pages.append((k.label(), mine, disk, kind, k))
        return pages

    def banner_diff(self) -> None:
        if self.pending is None:
            return
        doc, _ = self.pending
        others = [k.label() for k in diff_documents(self.session.doc, doc) if k not in self.session.edits]
        CompareDialog(self, tr("Differenze tra le tue modifiche e il file su disco"), self.compare_pages(doc),
                      others, ctx_for=lambda k: self.ladder_ctx(doc, k)).exec()

    # ------------------------------------------------------------ salvataggio
    def _resolve(self, c: Conflict) -> str | None:
        if self.conflict_resolver is not None:
            return self.conflict_resolver(c)
        doc = self.session.doc
        lang = doc.language if doc else None
        mine, disk, kind = self._compare_items(c.edit, c.disk_routine, lang)
        r = c.disk_routine
        base = int(r.rungs[0].number) if r is not None and r.rungs and r.rungs[0].number.isdigit() else 0
        dlg = ConflictDialog(self, c.key.label(), c.message, mine, disk, kind, self.ladder_ctx(doc, c.key),
                             c.resolvable, base)
        dlg.exec()
        return dlg.choice

    def save(self) -> bool:
        s = self.session
        if s is None or s.doc is None:
            return False
        for i in range(self.tabs.count()):
            self.tabs.widget(i).flush()
        if not s.has_changes:
            self.log(tr("Nessuna modifica da salvare: il file non è stato scritto."))
            self.update_actions()
            return True
        prev = s.doc
        resolutions: dict = {}
        while True:
            try:
                res = s.save(resolutions)
            except SaveError as e:
                self.log(tr("Salvataggio NON riuscito: {error}. Le modifiche restano in memoria.", error=e))
                if self.error_reporter is not None:
                    self.error_reporter(str(e))
                else:
                    tail = (tr("Le modifiche non sono andate perse, ma questo file non si può salvare: scartale "
                               "e ricarica, oppure copiale altrove.") if isinstance(e, SaveBlockedError)
                            else tr("Le modifiche non sono andate perse: riprova."))
                    QMessageBox.critical(self, APP_NAME, tr("Salvataggio non riuscito.\n\n{error}\n\n{tail}",
                                                            error=e, tail=tail))
                return False
            if res.status is not SaveStatus.CONFLICTS:
                break
            for c in res.conflicts:
                if c.key in resolutions:
                    continue
                choice = self._resolve(c)
                if choice is None:
                    self.log(tr("Salvataggio annullato."))
                    return False
                resolutions[c.key] = choice
        done = set(res.applied)
        for k in res.dropped:
            i = self.find_tab(k)
            if i >= 0:
                self.tabs.widget(i).discard_history()
        ext = {k: d for k, d in diff_documents(prev, s.doc).items() if k not in done}
        self.diffs = {**{k: d for k, d in self.diffs.items() if k not in done}, **ext}
        self.pending = None
        self.banner.hide()
        self.watcher.mark_loaded(s.stamp)
        if res.status is SaveStatus.SAVED:
            msg = tr("Salvato: {routines}",
                     routines=", ".join(k.label() for k in res.applied) or tr("nessuna routine"))
            if res.dropped:
                msg += tr("; mantenuta la versione su disco per {routines}",
                          routines=", ".join(k.label() for k in res.dropped))
            if ext:
                msg += tr("; integrate le modifiche esterne a {routines}", routines=", ".join(k.label() for k in ext))
            if res.tags_added:
                msg += tr("; tag creati: {tags}", tags=", ".join(t.name for t in res.tags_added))
            if res.tags_skipped:
                msg += tr("; già presenti su disco (non ricreati): {tags}",
                          tags=", ".join(t.name for t in res.tags_skipped))
            if res.tags_changed:
                msg += tr("; tag modificati: {tags}", tags=", ".join(c.target_name for c in res.tags_changed))
            if res.tags_missing:
                msg += tr("; tag non più presenti su disco (modifica non applicata): {tags}",
                          tags=", ".join(c.name for c in res.tags_missing))
            if res.backup_path:
                msg += tr(". Backup: {path}", path=res.backup_path)
            self.log(msg)
        else:
            self.log(tr("Nessuna differenza rispetto al file su disco: il file non è stato scritto."))
        self._after_doc_change()
        return True

    def _maybe_save(self) -> bool:
        """Chiede cosa fare delle modifiche non salvate. False = annulla l'operazione."""
        if self.session is None:
            return True
        for i in range(self.tabs.count()):
            self.tabs.widget(i).flush()
        if not self.session.has_changes:
            return True
        if self.confirm_discard is not None:
            ans = self.confirm_discard()
        else:
            r = QMessageBox.question(self, APP_NAME, tr("Ci sono modifiche non salvate. Salvarle nel file?"),
                                     QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                     | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
            ans = {QMessageBox.StandardButton.Save: "save",
                   QMessageBox.StandardButton.Discard: "discard"}.get(r, "cancel")
        if ans == "save":
            return self.save() and not self.session.has_changes
        return ans == "discard"

    # ------------------------------------------------------------ modifiche locali
    def on_local_edit(self, key: RoutineKey) -> None:
        i = self.find_tab(key)
        if i >= 0:
            self._decorate_tab(i)
        self.tree.set_edited(set(self.session.edits))
        self._set_state(self._state if self._state in ("external", "error") else "sync")
        self._update_status()
        self.update_actions()

    def undo(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.undo()
        self.update_actions()

    def redo(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.redo()
        self.update_actions()

    # ------------------------------------------------------------ schede
    def current_tab(self) -> RoutineTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, RoutineTab) else None

    def find_tab(self, key: RoutineKey) -> int:
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).key == key:
                return i
        return -1

    def _show_if_open(self, key: RoutineKey) -> None:
        """Clic singolo nell'albero: se la routine è già aperta si passa alla sua scheda."""
        i = self.find_tab(key)
        if i >= 0:
            self.tabs.setCurrentIndex(i)

    def open_routine(self, key: RoutineKey, activate: bool = True) -> RoutineTab | None:
        """Apre (o ritrova) la scheda della routine; activate=False la lascia dietro a quella attuale."""
        if self.session is None or self.session.doc is None:
            return None
        i = self.find_tab(key)
        if i < 0:
            tab = RoutineTab(key, self, self)
            tab.ladder.wrap = self.a_wrap.isChecked()
            tab.refresh_view()
            tab.st.document().undoAvailable.connect(lambda _a: self.update_actions())
            tab.st.document().redoAvailable.connect(lambda _a: self.update_actions())
            i = self.tabs.addTab(tab, tab.title)
        self._decorate_tab(i)
        if activate:
            self.tabs.setCurrentIndex(i)
            self.tree.select_routine(key)
        self.update_actions()
        return self.tabs.widget(i)

    def _decorate_tab(self, i: int) -> None:
        tab = self.tabs.widget(i)
        if not isinstance(tab, RoutineTab):
            self.tabs.setTabIcon(i, icon(tab.icon_name))
            self.tabs.setTabText(i, tab.title)
            return
        r = self.session.doc.routine(tab.key) if self.session and self.session.doc else None
        name = routine_icon_name(r.type, r.protected) if r else "unknown"
        self.tabs.setTabIcon(i, with_dot(name) if tab.key in self.diffs else icon(name))
        self.tabs.setTabText(i, tab.title + (" *" if tab.dirty else ""))
        self.tabs.setTabToolTip(i, tab.key.label())

    def _close_tab(self, i: int) -> None:
        w = self.tabs.widget(i)
        if w is not None:
            w.flush()
        self.tabs.removeTab(i)
        if w is not None:
            w.deleteLater()
        self.update_actions()

    def close_tabs(self, keep: int | None = None) -> None:
        """Chiude tutte le schede, oppure tutte tranne quella con indice `keep`."""
        kept = self.tabs.widget(keep) if keep is not None else None
        for i in range(self.tabs.count() - 1, -1, -1):
            if self.tabs.widget(i) is not kept:
                self._close_tab(i)
        if kept is not None:
            self.tabs.setCurrentWidget(kept)

    def _tab_menu(self, pos) -> None:
        bar = self.tabs.tabBar()
        i = bar.tabAt(pos)
        if i < 0:
            return
        menu = QMenu(self)
        menu.addAction(tr("Chiudi"), lambda: self._close_tab(i))
        a_others = menu.addAction(tr("Chiudi tutte le altre"), lambda: self.close_tabs(keep=i))
        a_others.setEnabled(self.tabs.count() > 1)
        menu.addAction(tr("Chiudi tutte le schede"), lambda: self.close_tabs())
        menu.exec(bar.mapToGlobal(pos))

    def _style_tabs(self) -> None:
        """La scheda attiva si distingue a colpo d'occhio: barra colorata in alto, fondo pieno, grassetto."""
        t = THEME
        self.tabs.tabBar().setStyleSheet(
            f"QTabBar::tab {{ background: {t.css('tab_bg')}; color: {t.css('tab_text')};"
            f" border: 1px solid {t.css('tab_border')}; border-bottom: none;"
            f" padding: 5px 10px 5px 10px; margin-right: 2px; margin-top: 3px;"
            f" border-top-left-radius: 4px; border-top-right-radius: 4px; }}"
            f"QTabBar::tab:hover:!selected {{ background: {t.css('tab_hover')}; }}"
            f"QTabBar::tab:selected {{ background: {t.css('tab_active_bg')}; color: {t.css('tab_active_text')};"
            f" font-weight: bold; border-top: 3px solid {t.css('selection_border')}; margin-top: 0px;"
            f" padding-top: 6px; }}")

    # ------------------------------------------------------------ navigazione modifiche
    def goto_change(self, forward: bool = True) -> None:
        """F8 / Maiusc+F8: scorre le modifiche della routine aperta; finite quelle passa alla routine
        modificata successiva (nell'ordine dell'albero) e, dopo l'ultima, riparte dalla prima del progetto."""
        tab = self.current_tab()
        if tab is not None and tab.goto_change(forward):
            return
        edited = set(self.session.edits) if self.session else set()
        everything = self.tree.routine_order()
        order = [k for k in everything
                 if (k in self.diffs and self.diffs[k].status != "deleted") or k in edited]
        if not order:
            self.log(tr("Nessuna modifica da mostrare."))
            return
        pos = {k: i for i, k in enumerate(everything)}
        cur = tab.key if tab is not None else None
        wrapped = False
        if cur in pos:
            ahead = [k for k in order if (pos[k] > pos[cur] if forward else pos[k] < pos[cur])]
            wrapped = not ahead
            pool = ahead or order
        else:
            pool = order
        nxt = pool[0] if forward else pool[-1]
        t = self.open_routine(nxt)
        if t is not None:
            t.goto_change(forward, from_edge=True)
        if wrapped:
            self.flash(tr("Ultima differenza del progetto superata: si riparte dalla prima.") if forward
                       else tr("Prima differenza del progetto superata: si riparte dall'ultima."))

    def clear_highlights(self) -> None:
        self.diffs = {}
        if self.session and self.session.doc:
            self.tree.populate(self.session.doc, set())
            self.tree.set_edited(set(self.session.edits))
            for i in range(self.tabs.count()):
                self.tabs.widget(i).refresh_view()
                self._decorate_tab(i)
        self.update_actions()

    # ------------------------------------------------------------ ricerca, tag, XML, tema
    def tabs_list(self) -> list[RoutineTab]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def open_search(self, text: str | None = None, tags: bool | None = None) -> None:
        self.bottom_dock_show(self.search_panel)
        self.search_panel.focus_query(text if isinstance(text, str) else None, tags)

    def find_references(self, tag: str) -> None:
        self.open_search(tag, tags=True)
        self.search_panel.run_search()

    def current_routine_key(self) -> RoutineKey | None:
        tab = self.current_tab()
        return tab.key if tab is not None else None

    def create_tag_dialog(self, name: str = "") -> bool:
        """Crea un tag nuovo; l'ambito proposto è il programma della routine aperta."""
        s = self.session
        if s is None or s.doc is None:
            return False
        if s.read_only_reason:
            self.flash(tr("Sola lettura: {reason}", reason=s.read_only_reason))
            return False
        key = self.current_routine_key()
        default = ("Program", key.owner) if key is not None and key.kind == "Program" else ("Controller", "")
        dlg = NewTagDialog(self, s.doc, name, default, s.tag_adds)
        if dlg.exec() != NewTagDialog.DialogCode.Accepted:
            return False
        return self.add_tag(dlg.spec())

    def add_tag(self, spec) -> bool:
        try:
            self.session.add_tag(spec)
        except Exception as e:  # noqa: BLE001 - nome già usato, tipo non valido...
            self.log(tr("Tag non creato: {error}", error=e), "warn")
            return False
        self.log(tr("Tag {name} ({data_type}, {scope}) pronto: verrà scritto nel file "
                    "al prossimo salvataggio (Ctrl+S).", name=spec.name, data_type=spec.data_type,
                    scope=spec.scope_label))
        for t in self.tabs_list():
            if getattr(t, "kind", None) == "tags":
                t.refresh_view()
        if self.search_panel.query.text().strip():
            self.search_panel.run_search()
        self._set_state(self._state if self._state in ("external", "error") else "sync")
        self._update_status()
        self.update_actions()
        return True

    def remove_pending_tag(self, scope, name: str) -> bool:
        """Toglie un tag nuovo non ancora salvato (anche se lo ha proposto Claude)."""
        if self.session is None or not self.session.remove_pending_tag(tuple(scope), name):
            return False
        self.log(tr("Tag nuovo {name} eliminato (non era ancora nel file).", name=name))
        for t in self.tabs_list():
            t.refresh_view()
        if self.search_panel.query.text().strip():
            self.search_panel.run_search()
        self._set_state(self._state if self._state in ("external", "error") else "sync")
        self._update_status()
        self.update_actions()
        return True

    def _resolve_tag(self, operand: str, key=None, scope=None):
        """(scope, tag su disco, tag nuovo) col nome attuale; scope None se il tag non c'è."""
        ov = self.session.overlay()
        if scope is not None:
            t, _ch, sp = ov.in_scope(tuple(scope), operand)
            return (tuple(scope) if (t is not None or sp is not None) else None), t, sp, ov
        found, t, _ch, sp, _rest = ov.lookup(operand, key)
        return found, t, sp, ov

    def tag_menu_actions(self, operand: str, key, parent, allow_create: bool = True, scope=None) -> list:
        """Voci del tasto destro su un tag: "Modifica tag…" per prima, poi "Cerca riferimenti"."""
        s = self.session
        if s is None or s.doc is None:
            return []
        found, t, sp, ov = self._resolve_tag(operand, key, scope)
        acts = []
        if found is not None:
            cur = sp.name if sp is not None else ov.current_name(t)
            if sp is not None:
                d = QAction(tr("Elimina tag nuovo «{name}» (non salvato)", name=cur), parent)
                d.triggered.connect(lambda _=False, sc=found, n=cur: self.remove_pending_tag(sc, n))
                acts.append(d)
            if found[0] in ("Controller", "Program") and (t is None or t.kind == "Tag") \
                    and not s.read_only_reason:
                a = QAction(tr("Modifica tag «{name}»…", name=cur), parent)
                a.triggered.connect(lambda _=False, sc=found, n=cur: self.edit_tag_dialog(n, scope=sc))
                acts.append(a)
            b = QAction(tr("Cerca riferimenti di {name}", name=cur), parent)
            b.triggered.connect(lambda _=False, n=cur: self.find_references(n))
            acts.append(b)
            c = QAction(tr("Invia «{name}» a Claude", name=cur), parent)
            label = "Controller" if found[0] == "Controller" else f"{found[0]} {found[1]}"
            c.triggered.connect(lambda _=False, n=cur, lb=label: self.send_to_claude(
                f"[Logix Copilot] tag {n} ({lb}):"))
            acts.append(c)
        elif allow_create and name_error(base_tag(operand)) is None and not s.read_only_reason:
            name = base_tag(operand)
            a = QAction(tr("Crea tag «{name}»…", name=name), parent)
            a.triggered.connect(lambda _=False, n=name: self.create_tag_dialog(n))
            acts.append(a)
        return acts

    def edit_tag_dialog(self, operand: str, key=None, scope=None) -> bool:
        """Apre la finestra di modifica del tag (nome, descrizione, tipo...)."""
        s = self.session
        if s is None or s.doc is None:
            return False
        if s.read_only_reason:
            self.flash(tr("Sola lettura: {reason}", reason=s.read_only_reason))
            return False
        for i in range(self.tabs.count()):
            self.tabs.widget(i).flush()
        found, t, sp, ov = self._resolve_tag(operand, key if key is not None else self.current_routine_key(), scope)
        if found is None or found[0] not in ("Controller", "Program") or (t is not None and t.kind != "Tag"):
            self.flash(tr("Il tag {name} non si può modificare da qui", name=base_tag(operand)))
            return False
        cur = sp.name if sp is not None else ov.current_name(t)
        dlg = TagEditDialog(self, s, found, cur)
        if dlg.exec() != TagEditDialog.DialogCode.Accepted:
            return False
        return self.apply_tag_edit(found, cur, dlg.changes())

    def apply_tag_edit(self, scope, name: str, changes: dict) -> bool:
        """Applica alla sessione la modifica di un tag (name = nome attuale) e aggiorna le viste."""
        s = self.session
        if s is None or s.doc is None or not changes:
            return False
        for i in range(self.tabs.count()):
            self.tabs.widget(i).flush()
        try:
            plan = s.edit_tag(tuple(scope), name, **changes)
        except Exception as e:  # noqa: BLE001 - nome già usato, riferimenti non aggiornabili...
            self.log(tr("Tag {name} non modificato: {error}", name=name, error=e), "warn")
            if self.error_reporter is not None:
                self.error_reporter(str(e))
            else:
                QMessageBox.warning(self, APP_NAME, tr("Il tag {name} non è stato modificato.\n\n{error}", name=name, error=e))
            return False
        new = changes.get("new_name") or name
        if plan is not None:
            for t in self.tabs_list():
                if isinstance(t, RoutineTab) and t.key in plan.rules:
                    t.rename_in_history(plan)
        for i in range(self.tabs.count()):
            self.tabs.widget(i).refresh_view()
            self._decorate_tab(i)
        self.tree.set_edited(set(s.edits))
        sp = self.search_panel
        if plan is not None and sp.query.text().strip().lower() == name.lower():
            sp.query.setText(new)
        if sp.query.text().strip():
            sp.run_search()
        labels = {"new_name": tr("nome {name} → {new}", name=name, new=new), "description": tr("descrizione"),
                  "data_type": tr("tipo {type}", type=changes.get("data_type")),
                  "alias_for": tr("alias di {alias}", alias=changes.get("alias_for")),
                  "constant": tr("costante") if changes.get("constant") else tr("non costante"),
                  "external_access": tr("accesso esterno {access}", access=changes.get("external_access"))}
        msg = tr("Tag {name} modificato ({changes})", name=new,
                 changes=", ".join(labels[k] for k in changes if k in labels))
        if plan is not None and plan.count:
            msg += tr(": aggiornati {count} rung/righe in {routines} routine", count=plan.count,
                      routines=len(plan.routines))
        if plan is not None and plan.alias_changes:
            msg += tr("; alias aggiornati: {names}", names=", ".join(c.name for c in plan.alias_changes))
        if plan is not None and plan.protected:
            self.log(tr("Routine protette non aggiornate (contenuto non leggibile): {routines}",
                        routines=", ".join(k.label() for k in plan.protected)), "warn")
        self.log(msg + tr(". Verrà scritto nel file al prossimo salvataggio (Ctrl+S)."))
        self._set_state(self._state if self._state in ("external", "error") else "sync")
        self._update_status()
        self.update_actions()
        return True

    def on_tag_clicked(self, operand: str) -> None:
        """Clic sul nome di un tag nella ladder: con "Ricerca automatica" ne cerca i riferimenti.

        Il focus resta sulla ladder, così si può continuare a lavorare con la tastiera.
        """
        sp = self.search_panel
        if not sp.auto.isChecked():
            return
        tag = base_tag(operand)
        sp.query.setText(tag)
        sp.mode.setCurrentIndex(1)
        sp.run_search()
        self.bottom_dock_show(sp)

    def show_tags(self) -> None:
        self.open_tags("Tutti")

    def _open_page(self, key, factory):
        if self.session is None or self.session.doc is None:
            return None
        i = self.find_tab(key)
        if i < 0:
            page = factory()
            page.refresh_view()
            i = self.tabs.addTab(page, page.title)
        self._decorate_tab(i)
        self.tabs.setCurrentIndex(i)
        self.update_actions()
        return self.tabs.widget(i)

    def open_tags(self, scope: str = "Tutti") -> TagsTab | None:
        page = self._open_page(TagsTab.key, lambda: TagsTab(self, self))
        if page is not None:
            page.set_scope(scope if isinstance(scope, str) else "Tutti")
            page.tag_view.filter.setFocus()
        return page

    def open_datatype(self, name: str) -> DataTypeTab | None:
        return self._open_page(("datatype", name), lambda: DataTypeTab(self, name, self))

    def show_module_xml(self, name: str) -> None:
        if self.session is None or self.session.doc is None:
            return
        doc = self.session.doc
        m = next((m for m in doc.modules if m.name == name), None)
        if m is None:
            return
        raw = doc.data[m.x.node.start:m.x.node.end].decode(doc.encoding, "replace").replace("\r\n", "\n")
        XmlDialog(self, tr("Modulo {name} — {catalog}", name=m.name, catalog=m.catalog), raw).exec()

    def bottom_dock_show(self, w: QWidget) -> None:
        self.bottom.setCurrentWidget(w)
        sizes = self.vsplit.sizes()
        if len(sizes) == 2 and sizes[1] < 80:
            total = sum(sizes)
            self.vsplit.setSizes([max(200, total - 240), 240])
        self._update_msg_button()

    def goto_hit(self, hit) -> None:
        tab = self.open_routine(hit.key)
        if tab is None:
            return
        if hit.kind in ("rung", "comment") and tab.kind == "RLL":
            tab.ladder.select_rungs([hit.index], scroll=False)
            sel = sorted(tab.ladder.selected)
            if sel:
                tab.ladder.ensure_visible(sel[0], top=True)
            tab.ladder.setFocus()
        elif hit.kind == "line" and tab.kind == "ST":
            from PySide6.QtGui import QTextCursor
            block = tab.st.document().findBlockByNumber(hit.index)
            if block.isValid():
                c = QTextCursor(block)
                c.setPosition(block.position() + hit.start)
                c.setPosition(block.position() + hit.end, QTextCursor.MoveMode.KeepAnchor)
                tab.st.setTextCursor(c)
                tab.st.centerCursor()
                tab.st.setFocus()

    def show_xml(self, key: RoutineKey | None = None) -> None:
        if self.session is None or self.session.doc is None:
            return
        if key is None or isinstance(key, bool):
            tab = self.current_tab()
            if tab is None:
                return
            key = tab.key
        r = self.session.doc.routine(key)
        if r is None:
            return
        note = (tr("Versione su disco: le modifiche non salvate non compaiono qui.")
                if key in self.session.edits else "")
        XmlDialog(self, tr("XML — {label}", label=key.label()), routine_xml(self.session.doc, r), note).exec()

    @property
    def show_values(self) -> bool:
        return self.a_values.isChecked() if hasattr(self, "a_values") else True

    def set_values(self, on: bool) -> None:
        self.settings.setValue("show_values", bool(on))
        for t in self.tabs_list():
            if isinstance(t, RoutineTab):
                t.refresh_view()

    def set_wrap(self, on: bool) -> None:
        self.settings.setValue("wrap_rungs", bool(on))
        for t in self.tabs_list():
            if isinstance(t, RoutineTab):
                t.ladder.set_wrap(bool(on))

    def set_dark(self, on: bool) -> None:
        on = bool(on)
        self.settings.setValue("dark", on)
        THEME.set_dark(on)
        app = QApplication.instance()
        if app is not None:
            apply_palette(app, on)
        self.banner.apply_theme()
        self.ro_notice.apply_theme()
        self.dialect_notice.apply_theme()
        self._apply_toolbar_icons()
        for t in self.tabs_list():
            t.apply_theme()
        self.update()

    # ------------------------------------------------------------ varie
    def _zoom(self, factor: float | None) -> None:
        tab = self.current_tab()
        if tab is None or tab.kind != "RLL":
            return
        lv = tab.ladder
        lv.set_zoom(1.0 if factor is None else lv.zoom * factor)

    def _copy_rungs(self) -> None:
        tab = self.current_tab()
        if tab is not None and tab.kind == "RLL":
            tab.ladder.copy_selected()

    def _find(self, replace: bool) -> None:
        w = self.tabs.currentWidget()
        if w is not None and w.open_find(replace):
            return
        self.tree.filter.setFocus()
        self.tree.filter.selectAll()

    def log(self, msg: str, level: str = "info") -> None:
        """Storico nel pannello Messaggi + avviso breve nella barra di stato (il pannello può restare chiuso)."""
        self.messages.appendPlainText(f"[{datetime.now():%H:%M:%S}] {msg}")
        self.flash(msg, 9000 if level != "info" else 5000)
        if not self._bottom_open() or self.bottom.currentWidget() is not self.messages:
            self._unread += 1
        self._update_msg_button()

    def flash(self, msg: str, ms: int = 5000) -> None:
        """Avviso temporaneo al posto del percorso del file (stessa etichetta: niente sovrapposizioni)."""
        self.lbl_file.setText(msg)
        self.lbl_file.setProperty("flash", True)
        self._flash_timer.start(ms)

    def _end_flash(self) -> None:
        self.lbl_file.setProperty("flash", False)
        self.lbl_file.setText(self.session.path if self.session else tr("Nessun file aperto"))

    @property
    def flash_text(self) -> str:
        return self.lbl_file.text() if self.lbl_file.property("flash") else ""

    def _bottom_open(self) -> bool:
        s = self.vsplit.sizes()
        return len(s) == 2 and s[1] > 30

    def _update_msg_button(self) -> None:
        if self._bottom_open() and self.bottom.currentWidget() is self.messages:
            self._unread = 0
        n = f" ({self._unread})" if self._unread else ""
        self.msg_btn.setText(tr("Nascondi pannello") if self._bottom_open() else tr("Messaggi") + n)

    def toggle_bottom(self) -> None:
        if self._bottom_open():
            total = sum(self.vsplit.sizes())
            self.vsplit.setSizes([total, 0])
        else:
            self.bottom_dock_show(self.messages)
        self._update_msg_button()

    def _update_center(self) -> None:
        if self.tabs.count():
            self.center.setCurrentWidget(self.tabs)
            return
        s = self.session
        if s is None or s.doc is None:
            self.welcome.show_start(self._recent())
        else:
            doc = s.doc
            summary = " · ".join(doc_counts(doc))
            changed = [(k, k.label()) for k in self.tree.routine_order() if k in self.diffs]
            self.welcome.show_file(os.path.basename(s.path), summary, changed)
        self.center.setCurrentWidget(self.welcome)

    def _set_state(self, state: str, detail: str = "") -> None:
        self._state = state
        dirty = self.session is not None and self.session.has_changes
        text, color = {
            "none": ("", "#666"),
            "loading": (tr("● Lettura in corso…"), "#1565c0"),
            "sync": (tr("● Modifiche non salvate") if dirty else tr("● Sincronizzato"),
                     "#3d6fd9" if dirty else "#2e7d32"),
            "external": (tr("● Modificato esternamente (vedi avviso)") if dirty
                         else tr("● Modificato esternamente (F5 per ricaricare)"), "#e07b00"),
            "error": (tr("● Errore di lettura: nuovo tentativo…"), "#c00000"),
        }[state]
        self.lbl_state.setText(text)
        self.lbl_state.setStyleSheet(f"color: {color}; font-weight: bold; padding: 0 6px;")
        self.lbl_state.setToolTip(detail)

    def _update_status(self) -> None:
        s = self.session
        if s is None:
            return
        if not self._flash_timer.isActive():
            self.lbl_file.setText(s.path)
        name = os.path.basename(s.path)
        self.setWindowTitle(f"{'* ' if s.has_changes else ''}{name} — {APP_NAME}")
        try:
            mt = datetime.fromtimestamp(os.stat(s.path).st_mtime)
            self.lbl_mtime.setText(tr("Ultima modifica su disco: {when}", when=mt.strftime("%d/%m/%Y %H:%M:%S")))
        except OSError:
            self.lbl_mtime.setText("")

    def _recent(self) -> list[str]:
        v = self.settings.value("recent_files", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if isinstance(p, str)]

    def _add_recent(self, path: str) -> None:
        lst = [p for p in self._recent() if os.path.normcase(p) != os.path.normcase(path)]
        self.settings.setValue("recent_files", [path] + lst[:MAX_RECENT - 1])

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        lst = self._recent()
        if not lst:
            a = self.recent_menu.addAction(tr("(nessuno)"))
            a.setEnabled(False)
            return
        for k, p in enumerate(lst):
            a = self.recent_menu.addAction(f"&{k + 1}  {p}")
            a.triggered.connect(lambda _=False, p=p: self.open_path(p))

    def _about(self) -> None:
        QMessageBox.about(self, APP_NAME,
                          tr("<b>{app}</b><br>Versione {version}"
                             "<br><br>Visualizzatore ed editor della logica dei file L5X di Studio 5000."
                             "<br><br>Il file non viene mai bloccato, non viene scritto se non ci sono modifiche e al "
                             "salvataggio cambiano solo le routine modificate.", app=APP_NAME, version=version_label()))

    # ------------------------------------------------------------ tour guidato
    def show_tour(self, start: int = 0) -> TourDialog:
        """Apre il tour (modale, senza bloccare: i test possono guidarlo) e lo segna come visto."""
        dlg = TourDialog(self, start)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.open()
        # segnato subito: se l'app viene chiusa con il tour aperto non ricompare al prossimo avvio
        self.settings.setValue("tour_version", TOUR_VERSION)
        return dlg

    def maybe_show_tour(self) -> bool:
        """Al primo avvio (o quando il tour è cambiato molto) lo apre da solo."""
        if self.settings.value("tour_version", 0, type=int) >= TOUR_VERSION:
            return False
        self.show_tour()
        return True

    # ------------------------------------------------------------ Claude Code
    def set_claude(self, on: bool, remember: bool = True) -> bool:
        """Avvia o ferma il server locale per Claude Code. False se non è partito."""
        on = bool(on)
        if remember:
            self.settings.setValue("claude_link", on)
        ok = True
        if on and not self.claude.running:
            try:
                self.claude.start()
                self.log(tr("Collegamento con Claude Code attivo: {url}", url=self.claude.url))
            except OSError as e:
                ok = False
                self.log(tr("Collegamento con Claude Code non avviato: porta {port} occupata "
                            "(forse un'altra finestra di Logix Copilot è già collegata). {error}",
                            port=self.claude.port, error=e), "warn")
        elif not on and self.claude.running:
            self.claude.stop()
            self.log(tr("Collegamento con Claude Code disattivato."))
        self.a_claude.blockSignals(True)
        self.a_claude.setChecked(self.claude.running)
        self.a_claude.blockSignals(False)
        self._update_claude_label()
        self.update_actions()
        return ok

    @property
    def claude_follow(self) -> bool:
        return self.a_follow.isChecked()

    @property
    def claude_edits_allowed(self) -> bool:
        return self.a_claude_edits.isChecked()

    def _toggle_follow(self, on: bool) -> None:
        self.settings.setValue("claude_follow", bool(on))
        self.flash(tr("Segui Claude attivo: la vista va dove lavora Claude") if on
                   else tr("Segui Claude spento: la vista resta dove sei"))

    def _toggle_claude_edits(self, on: bool) -> None:
        self.settings.setValue("claude_edits", bool(on))
        self.log(tr("Claude può proporre modifiche.") if on
                 else tr("Claude non può più proporre modifiche (solo lettura)."))

    def _update_claude_label(self, current: str = "") -> None:
        lbl = self.lbl_claude
        if not self.claude.running:
            lbl.hide()
            return
        tip = tr("Claude Code può collegarsi a {url}", url=self.claude.url)
        if self.claude.last_call:
            name, when = self.claude.last_call
            tip += tr("\nUltima richiesta: {name} alle {when}", name=name, when=when.strftime("%H:%M:%S"))
        lbl.setText(f"● Claude: {current}" if current else "● Claude")
        lbl.setToolTip(tip)
        lbl.setStyleSheet(f"color: {'#c05a00' if current else '#7a5af5'}; font-weight: bold; padding: 0 6px;")
        lbl.show()

    def _claude_activity(self, name: str, ok: bool) -> None:
        self._update_claude_label(name if ok else tr("{name} (errore)", name=name))
        self._claude_timer.start(2500)

    def _copy_claude_cmd(self) -> None:
        QApplication.clipboard().setText(self.claude.add_command())
        self.flash(tr("Comando copiato: incollalo una volta nel terminale dove usi Claude Code"))

    def _write_mcp_json(self) -> None:
        if self.session is None:
            return
        try:
            path = self.claude.write_mcp_json(os.path.dirname(self.session.path))
        except (OSError, ValueError) as e:
            self.log(tr(".mcp.json non creato: {error}", error=e), "warn")
            return
        self.log(tr("Creato {path}: Claude Code avviato in quella cartella userà Logix Copilot "
                    "(alla prima apertura chiede conferma).", path=path))

    def _claude_desktop_config(self) -> None:
        cfg = json.dumps(self.claude.desktop_config(), indent=2, ensure_ascii=False)
        QApplication.clipboard().setText(cfg)
        self.log(tr("Configurazione per l'app Claude desktop copiata negli appunti."))
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(tr("<b>Configurazione copiata negli appunti</b>"))
        box.setInformativeText(tr(
            "Nell'app Claude desktop: <i>Impostazioni → Sviluppatore → Modifica configurazione</i>.<br>"
            "Se il file è vuoto incolla tutto; se c'è già <code>\"mcpServers\"</code> aggiungi solo la voce "
            "<code>\"logix-copilot\"</code>. Salva e <b>riavvia completamente</b> Claude (anche dall'icona "
            "vicino all'orologio).<br><br>"
            "Claude avvia questo programma come «ponte» verso la finestra aperta: tieni Logix Copilot aperto "
            "con <i>Collega Claude Code</i> attivo. Se sposti l'EXE, ripeti questa operazione."))
        box.setDetailedText(cfg)
        box.exec()

    def _claude_help(self) -> None:
        QMessageBox.information(
            self, APP_NAME,
            tr("<b>Claude Code e Logix Copilot</b><br><br>"
               "Con <i>Claude → Collega Claude Code</i> attivo, Claude Code può vedere cosa stai guardando: "
               "il file aperto, la routine attiva, i rung o le righe selezionati, i tag e le modifiche non salvate, "
               "e può fare uno screenshot della vista.<br><br>"
               "Il server ascolta solo su questo PC "
               "(<code>{url}</code>).<br><br>"
               "<b>Per collegare Claude Code</b> (una volta sola):<br>"
               "• nel terminale: <i>Claude → Copia comando di collegamento</i> e incollalo, oppure<br>"
               "• <i>Claude → Crea .mcp.json nella cartella del file</i> e apri Claude Code in quella cartella.<br><br>"
               "Poi chiedi per esempio: <i>«spiegami il rung selezionato»</i>.", url=self.claude.url))

    # ------------------------------------------------------------ terminale Claude (fase A2)
    def claude_workdir(self) -> str:
        """Cartella in cui parte Claude: quella del file aperto (così può leggere anche il file)."""
        if self.session is not None:
            return os.path.dirname(self.session.path)
        return os.path.expanduser("~")

    def ensure_claude_link(self) -> str:
        """Il Claude del pannello ha bisogno del server locale: lo accende se è spento."""
        if not self.claude.running:
            self.set_claude(True)
        return self.claude.url

    def _make_terminal(self):
        """Sostituisce il segnaposto della scheda Terminale con il terminale vero."""
        from .terminal_panel import TerminalPanel  # carica QtWebEngine solo adesso
        i = self.bottom.indexOf(self.term_placeholder)
        self.terminal = TerminalPanel(self, self)
        self.terminal.passthrough = [self.a_terminal.shortcut()]
        self.bottom.blockSignals(True)
        self.bottom.removeTab(i)
        self.bottom.insertTab(i, self.terminal, tr("Terminale"))
        self.bottom.setCurrentIndex(i)
        self.bottom.blockSignals(False)
        self.term_placeholder.deleteLater()
        self.term_placeholder = None
        self._update_msg_button()
        return self.terminal

    def _bottom_tab_changed(self, _i: int) -> None:
        if self.term_placeholder is not None and self.bottom.currentWidget() is self.term_placeholder:
            panel = self._make_terminal()
            self.bottom_dock_show(panel)  # un terminale nascosto non si aggiorna: il pannello va aperto
            panel.focus_terminal()

    def show_terminal(self, *_):
        panel = self.terminal or self._make_terminal()
        self.bottom_dock_show(panel)
        panel.focus_terminal()
        return panel

    def send_to_claude(self, text: str) -> None:
        self.show_terminal().send_text(text)

    def claude_reference(self) -> str | None:
        """Riferimento breve a ciò che è selezionato, da scrivere nella riga di comando di Claude."""
        tab = self.tabs.currentWidget() if self.tabs.count() else None
        if tab is None or self.session is None or self.session.doc is None:
            return None
        kind = getattr(tab, "kind", None)
        if kind == "tags":
            tv = tab.tag_view
            sel = [tv.tag_of_row(r) for r in sorted({i.row() for i in tv.table.selectedIndexes()})]
            names = [f"{n} ({sc[1] or sc[0]})" for sc, n in (x for x in sel if x)]
            return f"[Logix Copilot] tag {', '.join(names)}:" if names else None
        if kind == "datatype":
            return f"[Logix Copilot] tipo di dato {tab.name}:"
        if not isinstance(tab, RoutineTab):
            return None
        label = tab.key.label()
        if tab.kind == "RLL":
            sel = tab.ladder.selected_rung_indexes()
            r = tab.routine
            base = int(r.rungs[0].number) if r is not None and r.rungs and r.rungs[0].number.isdigit() else 0
            if not sel:
                return f"[Logix Copilot] routine {label}:"
            where = f"{label}, rung {_ranges([base + i for i in sel])}"
            el = tab.ladder.selected_element_text()
            if el and len(sel) == 1:
                return f"[Logix Copilot] {where}, istruzione {el}:"
            return f"[Logix Copilot] {where}:"
        if tab.kind == "ST":
            c = tab.st.textCursor()
            d = tab.st.document()
            if c.hasSelection():
                a = d.findBlock(c.selectionStart()).blockNumber()
                b = d.findBlock(c.selectionEnd()).blockNumber()
                return f"[Logix Copilot] {label}, {'riga ' + str(a) if a == b else f'righe {a}–{b}'}:"
            return f"[Logix Copilot] {label}, riga {c.blockNumber()}:"
        return f"[Logix Copilot] routine {label}:"

    def send_selection_to_claude(self) -> None:
        ref = self.claude_reference()
        if ref is None:
            self.flash(tr("Niente da inviare: seleziona dei rung, delle righe ST o un tag"))
            return
        self.send_to_claude(ref)

    # ------------------------------------------------------------ drag & drop, chiusura
    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".l5x") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if p.lower().endswith(".l5x"):
                self.open_path(p)
                break

    def set_language(self, code: str) -> None:
        """Salva la lingua scelta nel menu; vale dal prossimo avvio (si può riavviare subito)."""
        for c, a in self.lang_actions.items():
            a.setChecked(c == code)
        self.settings.setValue("language", code)
        if code == language():  # lingua già in uso: niente da riavviare
            return
        if self.confirm_restart is not None:
            ok = self.confirm_restart()
        else:
            ok = QMessageBox.question(
                self, APP_NAME,
                tr("La nuova lingua sarà usata al prossimo avvio di {app}.\nRiavviare ora?", app=APP_NAME),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes
        if ok:
            self.restart()

    def restart(self) -> bool:
        """Chiude la finestra (chiedendo di salvare) e riapre l'app sullo stesso file."""
        path = self.session.path if self.session else None
        if not self.close():
            return False
        program, args = restart_command(path)
        if self.restarter is not None:
            self.restarter(program, args)
            return True
        p = QProcess()
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYINSTALLER_RESET_ENVIRONMENT", "1")  # l'EXE nuovo si scompatta per conto suo
        p.setProcessEnvironment(env)
        p.setProgram(program)
        p.setArguments(args)
        p.startDetached()
        return True

    def closeEvent(self, e):
        if not self._maybe_save():
            e.ignore()
            return
        running = self.terminal.running_programs() if self.terminal is not None else []
        if running:
            if self.confirm_close_terminal is not None:
                ok = self.confirm_close_terminal()
            else:
                ok = QMessageBox.question(
                    self, APP_NAME, tr("Nel terminale è ancora in esecuzione: {programs}.\nChiudere comunque?",
                                       programs=", ".join(sorted(set(running))))) == QMessageBox.StandardButton.Yes
            if not ok:
                e.ignore()
                return
        if self.terminal is not None:
            self.terminal.shutdown()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        self.settings.setValue("bottomSplit", self.vsplit.saveState())
        self.watcher.stop()
        self.loader.cancel()
        self.loader.wait(3000)
        self.claude.stop()
        super().closeEvent(e)


def _ranges(nums: list[int]) -> str:
    """[3, 4, 5, 8] -> "3–5, 8"."""
    out, start, prev = [], None, None
    for n in sorted(set(nums)):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(str(start) if start == prev else f"{start}–{prev}")
            start = prev = n
    if start is not None:
        out.append(str(start) if start == prev else f"{start}–{prev}")
    return ", ".join(out)


def doc_counts(doc: Document, short: bool = False) -> list[str]:
    """["3 programmi", "1 AOI", ...] con singolare e plurale giusti nella lingua corrente."""
    p, a, r, t = len(doc.programs), len(doc.aois), len(doc.routines), len(doc.tasks)
    n = sum(len(x.rungs or []) for x in doc.routines)
    out = [trc("uno", "{n} programma", n=p) if p == 1 else trc("molti", "{n} programmi", n=p)]
    if short:
        out.append(trc("uno", "{n} AOI", n=a) if a == 1 else trc("molti", "{n} AOI", n=a))
    else:
        out.append(trc("uno", "{n} Add-On Instruction", n=a) if a == 1
                   else trc("molti", "{n} Add-On Instructions", n=a))
    out.append(trc("uno", "{n} routine", n=r) if r == 1 else trc("molti", "{n} routine", n=r))
    out.append(trc("uno", "{n} rung", n=n) if n == 1 else trc("molti", "{n} rung", n=n))
    if not short:
        out.append(trc("uno", "{n} task", n=t) if t == 1 else trc("molti", "{n} task", n=t))
    return out


def restart_command(path: str | None) -> tuple[str, list[str]]:
    """Programma e argomenti per riavviare l'app (EXE o sorgente) aprendo `path`."""
    args = [path] if path else []
    if getattr(sys, "frozen", False):  # EXE di PyInstaller
        return sys.executable, args
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return sys.executable, [main] + args


def apply_app_font(app: QApplication) -> None:
    f = QFont(UI_FONT)
    f.setPointSizeF(9)
    app.setFont(f)


def run(argv: list[str]) -> int:
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)  # per il terminale (QtWebEngine)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setWindowIcon(app_icon())
    install_qt_translator(app)
    apply_app_font(app)
    w = MainWindow()
    w.show()
    files = [a for a in argv[1:] if not a.startswith("-")]
    if files:
        w.open_path(files[0])
    QTimer.singleShot(0, w.maybe_show_tour)  # dopo la prima visualizzazione: il tour si apre sopra la finestra
    return app.exec()
