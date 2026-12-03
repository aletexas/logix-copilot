"""Scheda "Terminale": PowerShell dentro l'app, `claude` collegato a Logix Copilot, "Invia a Claude"."""

from __future__ import annotations

import base64
import json
import os
import subprocess

import pytest

pytest.importorskip("winpty")
pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6 import QtCore, QtGui  # noqa: E402

from test_editing import win as window  # noqa: E402,F401 - finestra che scarta le modifiche alla chiusura
from test_gui import MAIN, SEQ, _open, qapp, until, wait  # noqa: E402,F401

import ui.terminal_panel as tp  # noqa: E402
from ui.main_window import _ranges  # noqa: E402


# ------------------------------------------------------------------ logica pura
def test_ranges():
    assert _ranges([3, 4, 5, 8, 10, 11]) == "3–5, 8, 10–11"
    assert _ranges([2]) == "2" and _ranges([]) == ""


def test_find_claude(tmp_path):
    assert tp.find_claude({"PATH": str(tmp_path), "USERPROFILE": str(tmp_path), "APPDATA": str(tmp_path)}) is None
    local = tmp_path / ".local" / "bin" / "claude.exe"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"")
    assert tp.find_claude({"PATH": "", "USERPROFILE": str(tmp_path), "APPDATA": str(tmp_path)}) == str(local)


def test_shell_command_defines_connected_claude(tmp_path):
    cfg = tp.write_mcp_config("http://127.0.0.1:1234/mcp", str(tmp_path))
    data = json.loads(open(cfg, encoding="utf-8").read())
    assert data == {"mcpServers": {"logix-copilot": {"type": "http", "url": "http://127.0.0.1:1234/mcp"}}}
    argv = tp.shell_argv(cfg)
    assert argv[0].lower().endswith("powershell.exe") and "-NoExit" in argv and argv[-2] == "-EncodedCommand"
    script = base64.b64decode(argv[-1]).decode("utf-16-le")
    assert "function global:claude" in script and f"--mcp-config '{cfg}'" in script
    assert "mcp__logix-copilot__get_context" in script and "propose" not in script
    assert tp.INSTALL_CMD in script  # se claude manca, il comando spiega come installarlo


def test_child_env_not_nested(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    assert "CLAUDECODE" not in tp.child_env()


def test_child_processes():
    p = subprocess.Popen(["ping", "-n", "6", "127.0.0.1"], stdout=subprocess.DEVNULL)
    try:
        assert "PING.EXE" in [n.upper() for n in tp.child_processes(os.getpid())]
    finally:
        p.kill()


def test_pty_session(qapp):
    s = tp.PtySession()
    out, done = [], []
    s.output.connect(out.append)
    s.exited.connect(done.append)
    s.start(["cmd.exe", "/c", "echo pty-funziona"], cols=80, rows=24)
    assert until(lambda: done, 15)
    assert "pty-funziona" in "".join(out) and done == [0]


# ------------------------------------------------------------------ scheda Terminale
def _screen(panel) -> str:
    """Testo visibile nel terminale (letto da xterm.js)."""
    res = {}
    panel.view.page().runJavaScript(
        "(() => { const b = window.term.buffer.active; let s = [];"
        " for (let i = 0; i < b.length; i++) { const l = b.getLine(i); if (l) s.push(l.translateToString(true)); }"
        " return s.join('\\n'); })()", 0, lambda r: res.setdefault("t", r))
    until(lambda: "t" in res, 5)
    return res.get("t") or ""


def _prompt(panel) -> bool:
    return "PS " in _screen(panel)


def _fake_claude(tmp_path, monkeypatch) -> None:
    """Un finto `claude` nel PATH: stampa gli argomenti, poi legge una riga e la ripete."""
    d = tmp_path / "fakebin"
    d.mkdir()
    (d / "claude.cmd").write_text("@echo off\r\necho ARGS %*\r\nset /p LINE=\r\necho GOT[%LINE%]\r\n",
                                  encoding="ascii")
    monkeypatch.setenv("PATH", str(d) + os.pathsep + os.environ.get("PATH", ""))


def test_terminal_tab_is_a_plain_shell(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    window.claude.port = 0  # porta libera: l'app vera può essere aperta sulla 47615
    labels = [window.bottom.tabText(i) for i in range(window.bottom.count())]
    assert labels == ["Messaggi", "Ricerca / riferimenti incrociati", "Terminale"]
    assert window.terminal is None  # niente QtWebEngine né shell finché non si apre la scheda
    window.bottom.setCurrentWidget(window.term_placeholder)  # clic sulla scheda
    panel = window.terminal
    assert panel is not None and window.bottom.currentWidget() is panel and window.bottom.tabText(2) == "Terminale"
    assert until(lambda: panel.session.alive, 30)
    assert until(lambda: _prompt(panel), 30)
    screen = _screen(panel)
    assert "Scrivi claude per avviare Claude Code" in screen and "ARGS" not in screen  # Claude non parte da solo
    assert window.claude.running  # il server locale serve al `claude` del terminale
    panel.bridge.input("echo ('l5x' + '-ok')\r")
    assert until(lambda: "l5x-ok" in _screen(panel).replace("'l5x' + '-ok'", ""), 20)
    assert panel.running_programs() == []  # al prompt non gira niente: chiudere non chiede nulla
    # dopo "exit" un tasto qualsiasi apre una shell nuova
    panel.bridge.input("exit\r")
    assert until(lambda: panel.ended, 20) and until(lambda: "premi un tasto" in _screen(panel), 10)
    panel.bridge.input("x")
    assert until(lambda: panel.session.alive and not panel.ended, 30) and until(lambda: _prompt(panel), 30)
    # nessun pulsante Avvia/Riavvia/Ferma, nessun pulsante nella barra
    from PySide6.QtWidgets import QPushButton
    assert panel.findChildren(QPushButton) == []
    assert window.a_terminal not in window.toolbar.actions()


def test_claude_typed_in_terminal_is_connected_and_send(window, tmp_l5x, tmp_path, monkeypatch):
    _fake_claude(tmp_path, monkeypatch)
    window.confirm_close_terminal = lambda: True
    _open(window, tmp_l5x("controller_full.L5X"))
    window.claude.port = 0
    panel = window.show_terminal()
    assert window.bottom.currentWidget() is panel
    assert until(lambda: _prompt(panel), 40)
    panel.bridge.input("claude\r")
    assert until(lambda: "ARGS" in _screen(panel), 20)
    screen = _screen(panel)
    assert "--mcp-config" in screen and "--allowedTools" in screen and "mcp__logix-copilot__" in screen
    cfg = json.loads(open(os.path.join(os.environ.get("TEMP", "."), "logix_copilot_mcp.json"), encoding="utf-8").read())
    assert cfg["mcpServers"]["logix-copilot"]["url"] == window.claude.url
    assert until(lambda: panel.running_programs(), 10)  # il finto claude gira dentro la shell
    tab = window.open_routine(MAIN)
    tab.ladder.select_rungs([1, 2])
    window.send_selection_to_claude()
    assert until(lambda: not panel.pending_text, 15)  # scritto senza Invio
    panel.bridge.input("\r")
    assert until(lambda: "GOT[[Logix Copilot] MainProgram/MainRoutine, rung 1–2: ]" in _screen(panel), 15)


def test_close_asks_only_when_something_runs(window, tmp_l5x, tmp_path, monkeypatch):
    _fake_claude(tmp_path, monkeypatch)
    _open(window, tmp_l5x("controller_full.L5X"))
    window.claude.port = 0
    panel = window.show_terminal()
    assert until(lambda: _prompt(panel), 40)
    panel.bridge.input("claude\r")
    assert until(lambda: panel.running_programs(), 20)
    asked = []
    window.confirm_close_terminal = lambda: asked.append(1) or False
    window.close()
    assert asked and window.isVisible() and panel.session.alive  # l'utente ha scelto di non chiudere
    window.confirm_close_terminal = lambda: True
    proc = panel.session.proc
    window.close()
    assert not window.isVisible() and not proc.isalive()


def test_terminal_keys_go_to_terminal(window):
    window.claude.port = 0
    panel = window.show_terminal()
    target = panel.view.focusProxy() or panel.view
    for key, mods, expect in ((QtCore.Qt.Key.Key_Z, QtCore.Qt.KeyboardModifier.ControlModifier, True),
                              (QtCore.Qt.Key.Key_F8, QtCore.Qt.KeyboardModifier.NoModifier, True),
                              (QtCore.Qt.Key.Key_S, QtCore.Qt.KeyboardModifier.ControlModifier, True),
                              (QtCore.Qt.Key.Key_T, QtCore.Qt.KeyboardModifier.ControlModifier
                               | QtCore.Qt.KeyboardModifier.AltModifier, False)):
        ev = QtGui.QKeyEvent(QtCore.QEvent.Type.ShortcutOverride, key, mods)
        ev.ignore()
        panel.eventFilter(target, ev)
        assert ev.isAccepted() is expect, key
    # fuori dal terminale le scorciatoie restano dell'app
    ev = QtGui.QKeyEvent(QtCore.QEvent.Type.ShortcutOverride, QtCore.Qt.Key.Key_Z,
                         QtCore.Qt.KeyboardModifier.ControlModifier)
    ev.ignore()
    panel.eventFilter(window.tree, ev)
    assert not ev.isAccepted()


def test_references_for_selection(window, tmp_l5x):
    from PySide6.QtGui import QTextCursor
    _open(window, tmp_l5x("controller_full.L5X"))
    assert window.claude_reference() is None
    tab = window.open_routine(MAIN)
    assert window.claude_reference() == "[Logix Copilot] routine MainProgram/MainRoutine:"
    tab.ladder.select_rungs([0, 1, 2, 5])
    assert window.claude_reference() == "[Logix Copilot] MainProgram/MainRoutine, rung 0–2, 5:"
    tab.ladder.select_element(1, (0,), "ins")
    assert window.claude_reference() == "[Logix Copilot] MainProgram/MainRoutine, rung 1, istruzione XIC(Start):"
    st = window.open_routine(SEQ)
    c = st.st.textCursor()
    c.setPosition(st.st.document().findBlockByNumber(2).position())
    c.setPosition(st.st.document().findBlockByNumber(4).position() + 2, QTextCursor.MoveMode.KeepAnchor)
    st.st.setTextCursor(c)
    assert window.claude_reference() == "[Logix Copilot] MainProgram/Sequenza, righe 2–4:"
    page = window.open_tags()
    page.tag_view.table.clearSelection()
    assert window.claude_reference() is None
    assert tab.a_send in tab.ladder.menu_actions and st.st.extra_actions[0].text() == "Invia a Claude"
    names = [a.text() for a in window.tag_menu_actions("Motor", MAIN, window)]
    assert "Invia «Motor» a Claude" in names


def test_nothing_selected_is_reported(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    window.send_selection_to_claude()
    assert "Niente da inviare" in window.flash_text and window.terminal is None  # il terminale non si apre


def test_settings_migrate_from_old_name(qapp):
    from ui.main_window import app_settings
    org = "LogixCopilotTest"
    old = QtCore.QSettings(org, "Vecchio")
    old.clear()
    old.setValue("dark", True)
    old.setValue("recent_files", ["C:/a.L5X"])
    old.sync()
    new = QtCore.QSettings(org, "Nuovo")
    new.clear()
    new.sync()
    try:
        s = app_settings(org, "Nuovo", "Vecchio")
        assert s.value("dark", type=bool) is True and s.value("migrated_from") == "Vecchio"
        s.setValue("dark", False)
        s.sync()
        assert app_settings(org, "Nuovo", "Vecchio").value("dark", type=bool) is False  # una volta sola
    finally:
        for name in ("Vecchio", "Nuovo"):
            q = QtCore.QSettings(org, name)
            q.clear()
            q.sync()


def test_window_born_ready_for_terminal(window):
    """Senza questo, alla prima apertura del terminale Qt ricrea la finestra (lampo visibile)."""
    from PySide6.QtWidgets import QRhiWidget
    keepers = window.findChildren(QRhiWidget)
    assert keepers and keepers[0] is window._rhi_keeper and not keepers[0].isVisible()
