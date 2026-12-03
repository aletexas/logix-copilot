"""Scheda "Terminale": un terminale vero (PowerShell) dentro Logix Copilot.

- Il processo gira in una pseudo-console di Windows (ConPTY, pacchetto pywinpty).
- Lo schermo lo disegna xterm.js (lo stesso terminale di VS Code) in una QWebEngineView;
  Python e la pagina si parlano con QWebChannel.
- È un terminale normale: non avvia niente da solo. Se l'utente scrive `claude`, una funzione
  PowerShell definita all'avvio lancia Claude Code già collegato a Logix Copilot
  (`--mcp-config` verso il server locale, strumenti di sola lettura già permessi).
- Quando la shell termina (es. `exit`), il primo tasto premuto ne apre una nuova.

Questo modulo importa QtWebEngine: la finestra principale lo carica solo quando la scheda
viene aperta la prima volta (all'avvio dell'app non serve).
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import shutil
import sys
import tempfile
import threading
from ctypes import wintypes

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMenu, QVBoxLayout, QWidget

from i18n import tr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL_CMD = "irm https://claude.ai/install.ps1 | iex"
SERVER = "logix-copilot"
# strumenti che Claude usa senza chiedere ogni volta (solo lettura e navigazione)
AUTO_ALLOWED = ("get_context", "list_routines", "get_routine", "search", "get_tag", "list_tags", "screenshot",
                "open_routine", "list_instructions")
QUIET_MS = 1200  # silenzio dopo l'avvio prima di scrivere il testo in attesa
SEND_TIMEOUT_MS = 30000


def asset_path(*parts: str) -> str:
    """Percorso di un file in assets/, sia da sorgente sia dentro l'EXE di PyInstaller."""
    base = getattr(sys, "_MEIPASS", ROOT)
    return os.path.join(base, "assets", *parts)


def find_claude(env: dict | None = None) -> str | None:
    """Percorso del comando `claude` (installer ufficiale o npm), oppure None."""
    env = env if env is not None else os.environ
    p = shutil.which("claude", path=env.get("PATH"))
    if p:
        return p
    home = env.get("USERPROFILE") or os.path.expanduser("~")
    for c in (os.path.join(home, ".local", "bin", "claude.exe"),
              os.path.join(env.get("APPDATA", ""), "npm", "claude.cmd")):
        if c and os.path.isfile(c):
            return c
    return None


def write_mcp_config(url: str, folder: str | None = None) -> str:
    """File JSON per `claude --mcp-config` (rigenerato a ogni avvio della shell: la porta può cambiare)."""
    path = os.path.join(folder or tempfile.gettempdir(), "logix_copilot_mcp.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {SERVER: {"type": "http", "url": url}}}, f, indent=2)
    return path


def allowed_tools() -> str:
    return ",".join(f"mcp__{SERVER}__{n}" for n in AUTO_ALLOWED)


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def shell_init_script(mcp_config: str) -> str:
    """Script PowerShell eseguito all'avvio: definisce `claude` (collegato all'app) e un suggerimento."""
    banner = tr("Terminale di Logix Copilot. Scrivi claude per avviare Claude Code collegato all'app.")
    return (
        "function global:claude {\n"
        "  $c = Get-Command claude -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1\n"
        "  $exe = if ($c) { $c.Source } else { $null }\n"
        "  if (-not $exe) {\n"
        "    foreach ($p in @(\"$env:USERPROFILE\\.local\\bin\\claude.exe\", \"$env:APPDATA\\npm\\claude.cmd\")) {\n"
        "      if (Test-Path $p) { $exe = $p; break }\n"
        "    }\n"
        "  }\n"
        "  if (-not $exe) {\n"
        f"    Write-Host {_ps_quote(tr('Claude Code non è installato. Per installarlo (una volta sola):'))} "
        "-ForegroundColor Yellow\n"
        f"    Write-Host '    {INSTALL_CMD}'\n"
        "    return\n"
        "  }\n"
        f"  & $exe --mcp-config {_ps_quote(mcp_config)} --allowedTools {_ps_quote(allowed_tools())} @args\n"
        "}\n"
        f"Write-Host {_ps_quote(banner)} "
        "-ForegroundColor DarkGray\n"
    )


def shell_argv(mcp_config: str) -> list[str]:
    ps = shutil.which("powershell.exe") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                                                        "WindowsPowerShell", "v1.0", "powershell.exe")
    enc = base64.b64encode(shell_init_script(mcp_config).encode("utf-16-le")).decode("ascii")
    return [ps, "-NoLogo", "-NoExit", "-EncodedCommand", enc]


def child_env() -> dict:
    env = dict(os.environ)
    # se Logix Copilot è stato avviato da una sessione di Claude Code, il Claude del terminale non è "annidato"
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        env.pop(k, None)
    env.setdefault("COLORTERM", "truecolor")
    return env


# ------------------------------------------------------------------ programmi in esecuzione nel terminale
class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def child_processes(pid: int) -> list[str]:
    """Nomi dei processi discendenti di `pid` (es. ["claude.exe"]): cosa sta girando nella shell."""
    if os.name != "nt" or not pid:
        return []
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    parents: dict[int, list[tuple[int, str]]] = {}
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            parents.setdefault(e.th32ParentProcessID, []).append((e.th32ProcessID, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    out, todo, seen = [], [pid], {pid}
    while todo:
        for cpid, name in parents.get(todo.pop(), []):
            if cpid not in seen and name.lower() != "conhost.exe":
                seen.add(cpid)
                out.append(name)
                todo.append(cpid)
    return out


# ------------------------------------------------------------------ processo nella pseudo-console
class PtySession(QObject):
    """Un processo in ConPTY; l'output arriva (nel thread di Qt) con il segnale `output`."""

    output = Signal(str)
    exited = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self._thread: threading.Thread | None = None

    @property
    def alive(self) -> bool:
        try:
            return self.proc is not None and self.proc.isalive()
        except Exception:  # noqa: BLE001
            return False

    @property
    def pid(self) -> int | None:
        return getattr(self.proc, "pid", None) if self.proc is not None else None

    def start(self, argv: list[str], cwd: str | None = None, env: dict | None = None,
              cols: int = 100, rows: int = 30) -> None:
        from winpty import PtyProcess  # import qui: i test della logica pura non lo richiedono
        self.stop()
        self.proc = PtyProcess.spawn(argv, cwd=cwd, env=env, dimensions=(max(rows, 2), max(cols, 10)))
        proc = self.proc
        self._thread = threading.Thread(target=self._read, args=(proc,), name="pty-reader", daemon=True)
        self._thread.start()

    def _read(self, proc) -> None:
        while True:
            try:
                data = proc.read(65536)
            except EOFError:
                break
            except Exception:  # noqa: BLE001 - processo chiuso a metà lettura
                break
            if data:
                self.output.emit(data)
        try:
            code = proc.exitstatus if proc.exitstatus is not None else 0
        except Exception:  # noqa: BLE001
            code = 0
        if proc is self.proc:
            self.exited.emit(int(code))

    def write(self, data: str) -> None:
        if self.alive:
            self.proc.write(data)

    def resize(self, cols: int, rows: int) -> None:
        if self.alive and cols > 0 and rows > 0:
            try:
                self.proc.setwinsize(rows, cols)
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                if proc.isalive():
                    proc.terminate(force=True)
            except Exception:  # noqa: BLE001
                pass


# ------------------------------------------------------------------ ponte con la pagina
class _Bridge(QObject):
    output = Signal(str)  # Python -> xterm.js

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    @Slot(str)
    def input(self, data: str) -> None:
        self.panel._on_input(data)

    @Slot(int, int)
    def resize(self, cols: int, rows: int) -> None:
        self.panel.term_size = (cols, rows)
        self.panel.session.resize(cols, rows)

    @Slot(int, int)
    def ready(self, cols: int, rows: int) -> None:
        self.panel.term_size = (cols, rows)
        self.panel._on_page_ready()

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)


# ------------------------------------------------------------------ pannello
class TerminalPanel(QWidget):
    """Terminale PowerShell. host = finestra principale (cartella del file, collegamento MCP)."""

    started = Signal()

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self.term_size = (100, 30)
        self.page_ready = False
        self.pending_text = ""
        self.ended = False  # la shell è terminata: il prossimo tasto ne apre una nuova
        self.session = PtySession(self)
        self.session.output.connect(self._on_output)
        self.session.exited.connect(self._on_exited)
        self._buf: list[str] = []
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(8)
        self._flush_timer.timeout.connect(self._flush)
        self._quiet = QTimer(self)  # testo in attesa: si scrive quando la shell ha finito di avviarsi
        self._quiet.setSingleShot(True)
        self._quiet.setInterval(QUIET_MS)
        self._quiet.timeout.connect(self._send_pending)
        self._give_up = QTimer(self)
        self._give_up.setSingleShot(True)
        self._give_up.setInterval(SEND_TIMEOUT_MS)
        self._give_up.timeout.connect(self._send_pending)
        self.passthrough: list[QKeySequence] = []  # scorciatoie dell'app che restano attive nel terminale

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        s = self.view.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanPaste, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.bridge = _Bridge(self)
        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)
        self.view.setUrl(QUrl.fromLocalFile(asset_path("terminal", "terminal.html")))
        lay.addWidget(self.view)
        QApplication.instance().installEventFilter(self)

    # ------------------------------------------------------------ tasti: nel terminale vanno al terminale
    def owns_focus(self, obj=None) -> bool:
        w = obj if isinstance(obj, QWidget) else QApplication.focusWidget()
        return w is not None and (w is self.view or self.view.isAncestorOf(w))

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.Type.ShortcutOverride and self.owns_focus(obj):
            seq = QKeySequence(ev.keyCombination())
            if not any(seq.matches(p) == QKeySequence.SequenceMatch.ExactMatch for p in self.passthrough):
                ev.accept()  # Ctrl+Z, Ctrl+S, F5, F8... vanno al terminale, non ai comandi dell'app
        return False

    # ------------------------------------------------------------ shell
    def start(self) -> None:
        """Apre PowerShell nella cartella del file (non avvia Claude: lo fa l'utente se vuole)."""
        if self.session.alive:
            return
        if not self.page_ready:
            return  # parte appena la pagina è pronta
        self.ended = False
        cfg = write_mcp_config(self.host.ensure_claude_link())
        cols, rows = self.term_size
        try:
            self.session.start(shell_argv(cfg), cwd=self.host.claude_workdir(), env=child_env(), cols=cols,
                               rows=rows)
        except Exception as e:  # noqa: BLE001 - PowerShell non avviabile
            self._write_screen("\r\n\x1b[31m" + tr("Impossibile avviare PowerShell: {e}", e=e) + "\x1b[0m\r\n")
            self.ended = True
            return
        if self.pending_text:
            self._give_up.start()
        self.started.emit()

    def running_programs(self) -> list[str]:
        """Programmi avviati dalla shell e ancora in esecuzione (es. claude.exe)."""
        return child_processes(self.session.pid) if self.session.alive else []

    def shutdown(self) -> None:
        """Alla chiusura dell'app."""
        QApplication.instance().removeEventFilter(self)
        self.session.stop()

    def _on_page_ready(self) -> None:
        self.page_ready = True
        self.start()

    def _on_input(self, data: str) -> None:
        if self.ended:  # dopo "exit": un tasto qualsiasi apre una shell nuova
            self._write_screen("\x1bc")
            self.start()
            return
        self.session.write(data)

    def _on_exited(self, _code: int) -> None:
        self.ended = True
        self._write_screen("\r\n\x1b[90m" + tr("[terminale chiuso — premi un tasto per aprirne uno nuovo]") + "\x1b[0m\r\n")

    # ------------------------------------------------------------ output verso lo schermo
    def _on_output(self, data: str) -> None:
        self._write_screen(data)
        if self.pending_text:
            self._quiet.start()  # si ricomincia a contare il silenzio

    def _write_screen(self, data: str) -> None:
        self._buf.append(data)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush(self) -> None:
        if self._buf:
            data = "".join(self._buf)
            self._buf.clear()
            self.bridge.output.emit(data)

    # ------------------------------------------------------------ "Invia a Claude"
    def send_text(self, text: str) -> None:
        """Scrive `text` nella riga di comando (di Claude, se è avviato), senza Invio."""
        text = " ".join(text.replace("\r", " ").replace("\n", " ").split()) + " "
        self.pending_text += text
        if not self.session.alive:
            if self.page_ready:
                self.start()
            return
        if not self._quiet.isActive() and not self._give_up.isActive():
            self._send_pending()

    def _send_pending(self) -> None:
        self._quiet.stop()
        self._give_up.stop()
        if self.pending_text and self.session.alive:
            self.session.write(self.pending_text)
            self.pending_text = ""
        self.focus_terminal()

    def focus_terminal(self) -> None:
        self.view.setFocus()
        self.view.page().runJavaScript("window.term && window.term.focus();")

    # ------------------------------------------------------------ menu del tasto destro
    def _context_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.addAction(tr("Copia"), lambda: self.view.page().runJavaScript(
            "window.term ? window.term.getSelection() : ''", 0,
            lambda t: QGuiApplication.clipboard().setText(t) if t else None))
        menu.addAction(tr("Incolla"), self.paste)
        menu.addSeparator()
        menu.addAction(tr("Pulisci lo schermo"), lambda: self.view.page().runJavaScript("window.term && window.term.clear();"))
        menu.exec(self.view.mapToGlobal(pos))
        menu.deleteLater()

    def paste(self) -> None:
        t = QGuiApplication.clipboard().text()
        if t:
            # term.paste rispetta la modalità "bracketed paste": le righe non vengono eseguite una a una
            self.view.page().runJavaScript(f"window.term && window.term.paste({json.dumps(t)});")
