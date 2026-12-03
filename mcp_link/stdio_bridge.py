"""Ponte stdio -> HTTP per l'app Claude desktop.

L'app Claude desktop (chat) avvia i server MCP locali come processi "stdio": scrive
richieste JSON-RPC su stdin, una per riga, e legge le risposte da stdout. Questo ponte
le inoltra al server HTTP di Logix Copilot (127.0.0.1:<porta>/mcp) e riscrive le risposte.

    Logix_Copilot.exe --mcp-stdio [--port 47615]
    python main.py --mcp-stdio [--port 47615]

Se Logix Copilot non è aperto (o il collegamento è spento) il ponte risponde da solo a
initialize e tools/list, così Claude vede comunque gli strumenti; le chiamate restituiscono
un errore che spiega cosa fare. Quando l'app viene aperta, le chiamate successive funzionano
senza riavviare Claude.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
from typing import BinaryIO, Callable

from .server import PATH, PROTOCOL_VERSIONS

DEFAULT_PORT = 47615
TIMEOUT = 120.0


class AppNotReachable(Exception):
    pass


def post(port: int, msg, timeout: float = TIMEOUT):
    """Inoltra un messaggio al server HTTP: risposta JSON oppure None (202, notifiche)."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("POST", PATH, json.dumps(msg, ensure_ascii=False).encode("utf-8"),
                  {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        r = c.getresponse()
        raw = r.read()
    except OSError as e:  # connessione rifiutata, timeout...
        raise AppNotReachable(str(e)) from e
    finally:
        c.close()
    if r.status == 202 or not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise AppNotReachable(f"risposta non valida (HTTP {r.status})") from e


class Bridge:
    def __init__(self, port: int = DEFAULT_PORT, *, tools: Callable[[], list[dict]] | None = None,
                 instructions: str = "", name: str = "logix-copilot", version: str = "0",
                 send: Callable[[int, object], object] = post):
        self.port = port
        self.tools = tools or (lambda: [])
        self.instructions, self.name, self.version = instructions, name, version
        self.send = send

    @property
    def offline_message(self) -> str:
        return (f"Logix Copilot is not reachable on port {self.port}. Ask the user to open Logix Copilot and "
                "turn on 'Claude -> Collega Claude Code', then call the tool again (no restart needed).")

    def handle(self, msg):
        """Un messaggio (o un batch) da Claude -> risposta da scrivere su stdout, oppure None."""
        try:
            return self.send(self.port, msg)
        except AppNotReachable:
            if isinstance(msg, list):
                out = [r for r in (self._offline(m) for m in msg) if r is not None]
                return out or None
            return self._offline(msg)

    def _offline(self, msg):
        if not isinstance(msg, dict) or "method" not in msg or "id" not in msg:
            return None  # notifiche: niente da rispondere
        mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            res = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": self.name, "version": self.version}}
            if self.instructions:
                res["instructions"] = self.instructions
            return {"jsonrpc": "2.0", "id": mid, "result": res}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": mid, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": mid, "result": {"tools": self.tools()}}
        if method == "tools/call":
            return {"jsonrpc": "2.0", "id": mid,
                    "result": {"content": [{"type": "text", "text": self.offline_message}], "isError": True}}
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": self.offline_message}}

    def run(self, inp: BinaryIO, out: BinaryIO) -> int:
        while True:
            line = inp.readline()
            if not line:
                return 0  # Claude ha chiuso stdin
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                res = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                res = self.handle(msg)
            if res is not None:
                out.write(json.dumps(res, ensure_ascii=False).encode("utf-8") + b"\n")
                out.flush()


def _std_streams() -> tuple[BinaryIO, BinaryIO]:
    """stdin/stdout binari, anche nell'EXE senza console (dove sys.stdin può essere None)."""
    inp = getattr(sys.stdin, "buffer", None)
    out = getattr(sys.stdout, "buffer", None)
    if (inp is None or out is None) and os.name == "nt":
        import ctypes
        import msvcrt
        k32 = ctypes.windll.kernel32
        k32.GetStdHandle.restype = ctypes.c_void_p
        invalid = {None, 0, ctypes.c_void_p(-1).value}
        if inp is None:
            h = k32.GetStdHandle(-10)
            if h not in invalid:
                inp = os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY), "rb")
        if out is None:
            h = k32.GetStdHandle(-11)
            if h not in invalid:
                out = os.fdopen(msvcrt.open_osfhandle(h, 0), "wb")
    if inp is None or out is None:
        raise SystemExit("stdin/stdout non disponibili: questo comando va avviato da Claude desktop")
    return inp, out


def main(argv: list[str]) -> int:
    port = DEFAULT_PORT
    if "--port" in argv:
        i = argv.index("--port")
        port = int(argv[i + 1])
    tools: Callable[[], list[dict]] = lambda: []  # noqa: E731
    instructions, version = "", "0"
    try:  # descrizioni degli strumenti per quando l'app non è aperta
        from ui.claude_tools import INSTRUCTIONS, ClaudeTools
        from version import VERSION
        instructions, version = INSTRUCTIONS, VERSION
        tools = lambda: [t.describe() for t in ClaudeTools(None).tools()]  # noqa: E731
    except Exception:  # noqa: BLE001 - il ponte funziona anche senza
        pass
    inp, out = _std_streams()
    return Bridge(port, tools=tools, instructions=instructions, version=version).run(inp, out)
