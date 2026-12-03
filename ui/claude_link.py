"""Collegamento con Claude Code: server MCP locale + passaggio delle chiamate al thread di Qt.

Il server HTTP gira in un thread suo; ogni chiamata a uno strumento viene messa in
coda al thread della GUI (dove si possono leggere i widget e la sessione) e il thread
del server aspetta il risultato.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal, Slot

from i18n import tr
from l5x.errors import L5XError
from mcp_link.server import McpServer, Tool, ToolError
from version import VERSION

from .claude_tools import INSTRUCTIONS, ClaudeTools

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PORT = 47615
SERVER_NAME = "logix-copilot"
CALL_TIMEOUT = 60.0


class _Job:
    def __init__(self, tool: Tool, args: dict):
        self.tool, self.args = tool, args
        self.result = None
        self.error: Exception | None = None
        self.done = threading.Event()


class ClaudeLink(QObject):
    _queued = Signal(object)
    activity = Signal(str, bool)  # nome dello strumento, riuscito

    def __init__(self, window, port: int = DEFAULT_PORT):
        super().__init__(window)
        self.window = window
        self.port = port
        self.tools = ClaudeTools(window)
        self.server: McpServer | None = None
        self.last_call: tuple[str, datetime] | None = None
        self._queued.connect(self._run, Qt.ConnectionType.QueuedConnection)

    # ------------------------------------------------------------ avvio / arresto
    @property
    def running(self) -> bool:
        return self.server is not None and self.server.running

    @property
    def url(self) -> str:
        port = self.server.port if self.running else self.port
        return f"http://127.0.0.1:{port}/mcp"

    def start(self) -> None:
        """Avvia il server. Solleva OSError se la porta è occupata."""
        if self.running:
            return
        srv = McpServer(self.tools.tools(), self._dispatch, name=SERVER_NAME, version=VERSION,
                        instructions=INSTRUCTIONS, port=self.port)
        srv.start()
        self.server = srv

    def stop(self) -> None:
        if self.server is not None:
            self.server.stop()
            self.server = None

    # ------------------------------------------------------------ chiamate
    def _dispatch(self, tool: Tool, args: dict):
        """Thread del server: passa la chiamata alla GUI e ne aspetta il risultato."""
        job = _Job(tool, args)
        self._queued.emit(job)
        if not job.done.wait(CALL_TIMEOUT):
            raise ToolError("Logix Copilot did not answer in time (is a dialog open in the app?). Try again.")
        if job.error is not None:
            raise job.error
        return job.result

    @Slot(object)
    def _run(self, job: _Job) -> None:
        ok = True
        try:
            job.result = job.tool.handler(job.args)
        except ToolError as e:
            job.error, ok = e, False
        except L5XError as e:
            job.error, ok = ToolError(str(e)), False
        except Exception as e:  # noqa: BLE001 - l'errore va a Claude, la GUI resta in piedi
            job.error, ok = ToolError(f"Internal error in {job.tool.name}: {type(e).__name__}: {e}"), False
        finally:
            job.done.set()
        self.last_call = (job.tool.name, datetime.now())
        self.activity.emit(job.tool.name, ok)

    # ------------------------------------------------------------ configurazione di Claude Code
    def add_command(self) -> str:
        return f"claude mcp add --transport http {SERVER_NAME} {self.url}"

    def stdio_command(self) -> tuple[str, list[str]]:
        """Comando che l'app Claude desktop avvia come server MCP stdio (ponte verso questa finestra)."""
        port = str(self.server.port if self.running else self.port)
        if getattr(sys, "frozen", False):  # EXE di PyInstaller
            return sys.executable, ["--mcp-stdio", "--port", port]
        return sys.executable, [os.path.join(ROOT, "main.py"), "--mcp-stdio", "--port", port]

    def desktop_config(self) -> dict:
        cmd, args = self.stdio_command()
        return {"mcpServers": {SERVER_NAME: {"command": cmd, "args": args}}}

    def mcp_json_entry(self) -> dict:
        return {"type": "http", "url": self.url}

    def write_mcp_json(self, folder: str) -> str:
        """Aggiunge (o aggiorna) il server in <folder>/.mcp.json; le altre voci restano com'erano."""
        path = os.path.join(folder, ".mcp.json")
        data: dict = {}
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError(tr(".mcp.json non contiene un oggetto JSON"))
        servers = data.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            raise ValueError(tr("'mcpServers' in .mcp.json non è un oggetto"))
        servers[SERVER_NAME] = self.mcp_json_entry()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
        return path
