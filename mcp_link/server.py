"""Server MCP minimo su HTTP locale ("Streamable HTTP", solo risposte JSON).

Claude Code si collega con:
    claude mcp add --transport http logix-copilot http://127.0.0.1:<porta>/mcp

Il server non sa nulla di Qt né del file L5X: riceve un elenco di strumenti e una
funzione `call(tool, args)` che li esegue (la GUI la usa per passare al thread di Qt).
Ascolta solo su 127.0.0.1 e rifiuta richieste con Host/Origin diversi da localhost
(protezione dal DNS rebinding: una pagina web non può parlare con il server).
"""

from __future__ import annotations

import json
import socket
import threading
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import urlsplit

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
MAX_BODY = 8 * 1024 * 1024
PATH = "/mcp"


class ToolError(Exception):
    """Errore da mostrare a Claude come risultato dello strumento (isError: true)."""


@dataclass
class Tool:
    name: str
    description: str
    handler: Callable[[dict], Any]  # restituisce str, dict/list (JSON) o un elenco di "content"
    properties: dict = field(default_factory=dict)
    required: list[str] = field(default_factory=list)
    read_only: bool = True
    title: str = ""

    def schema(self) -> dict:
        return {"type": "object", "properties": self.properties, "required": list(self.required),
                "additionalProperties": False}

    def describe(self) -> dict:
        d = {"name": self.name, "description": self.description, "inputSchema": self.schema(),
             "annotations": {"readOnlyHint": self.read_only, "destructiveHint": False, "openWorldHint": False}}
        if self.title:
            d["title"] = self.title
            d["annotations"]["title"] = self.title
        return d


def text(s: str) -> dict:
    return {"type": "text", "text": s}


def image(b64: str, mime: str = "image/png") -> dict:
    return {"type": "image", "data": b64, "mimeType": mime}


def as_content(result: Any) -> list[dict]:
    """Converte il valore restituito da uno strumento nel formato "content" di MCP."""
    if isinstance(result, list) and result and all(isinstance(c, dict) and "type" in c for c in result):
        return result
    if isinstance(result, dict) and result.get("type") in ("text", "image"):
        return [result]
    if isinstance(result, str):
        return [text(result)]
    return [text(json.dumps(result, ensure_ascii=False, indent=1))]


def _direct_call(tool: Tool, args: dict):
    return tool.handler(args)


class McpServer:
    def __init__(self, tools: list[Tool], call: Callable[[Tool, dict], Any] | None = None, *,
                 name: str = "logix-copilot", version: str = "0", instructions: str = "",
                 host: str = "127.0.0.1", port: int = 0):
        self.tools = {t.name: t for t in tools}
        self.call = call or _direct_call
        self.name, self.version, self.instructions = name, version, instructions
        self.host, self.requested_port = host, port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.on_request: Callable[[str], None] | None = None  # avviso a ogni chiamata (nome del metodo/strumento)

    # ------------------------------------------------------------ avvio / arresto
    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def port(self) -> int:
        return self._httpd.server_address[1] if self._httpd else self.requested_port

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}{PATH}"

    def start(self) -> None:
        """Avvia il server in un thread. Solleva OSError se la porta è occupata."""
        if self._httpd is not None:
            return
        server = self

        class Handler(_Handler):
            owner = server

        httpd = _ExclusiveServer((self.host, self.requested_port), Handler)
        httpd.daemon_threads = True
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2},
                                        name="mcp-server", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if self._thread is not None:
            self._thread.join(2)
            self._thread = None

    # ------------------------------------------------------------ JSON-RPC
    def handle(self, msg: Any) -> dict | None:
        """Una richiesta JSON-RPC -> risposta (None per notifiche e risposte del client)."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
        if "method" not in msg:
            return None  # risposta del client a una nostra richiesta: non ne facciamo
        mid = msg.get("id")
        method = msg["method"]
        is_request = "id" in msg
        params = msg.get("params") or {}
        if not is_request:
            return None  # notifications/initialized, notifications/cancelled...
        if self.on_request is not None:
            try:
                self.on_request(params.get("name", method) if method == "tools/call" else method)
            except Exception:  # noqa: BLE001 - solo un avviso
                pass
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                ver = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
                res = {"protocolVersion": ver, "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": self.name, "version": self.version}}
                if self.instructions:
                    res["instructions"] = self.instructions
                return _result(mid, res)
            if method == "ping":
                return _result(mid, {})
            if method == "tools/list":
                return _result(mid, {"tools": [t.describe() for t in self.tools.values()]})
            if method == "tools/call":
                tool = self.tools.get(params.get("name"))
                if tool is None:
                    return _error(mid, -32602, f"Unknown tool: {params.get('name')}")
                args = params.get("arguments") or {}
                if not isinstance(args, dict):
                    return _error(mid, -32602, "arguments must be an object")
                return _result(mid, self._call_tool(tool, args))
            return _error(mid, -32601, f"Method not found: {method}")
        except Exception as e:  # noqa: BLE001 - mai far cadere il server
            return _error(mid, -32603, f"Internal error: {e}")

    def _call_tool(self, tool: Tool, args: dict) -> dict:
        missing = [k for k in tool.required if k not in args]
        if missing:
            return {"content": [text(f"Missing required argument(s): {', '.join(missing)}")], "isError": True}
        try:
            return {"content": as_content(self.call(tool, args)), "isError": False}
        except ToolError as e:
            return {"content": [text(str(e))], "isError": True}
        except Exception as e:  # noqa: BLE001
            return {"content": [text(f"Internal error in {tool.name}: {type(e).__name__}: {e}")], "isError": True}


class _ExclusiveServer(ThreadingHTTPServer):
    """Niente SO_REUSEADDR: su Windows permetterebbe a due finestre di usare la stessa porta."""

    allow_reuse_address = False
    allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _result(mid, res) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def _error(mid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _host_only(value: str) -> str:
    v = value.strip().lower()
    if v.startswith("["):
        return v[: v.find("]") + 1] if "]" in v else v
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


class _Handler(BaseHTTPRequestHandler):
    owner: McpServer
    protocol_version = "HTTP/1.1"
    server_version = "LogixCopilotMCP"

    def log_message(self, *_args) -> None:  # nell'EXE senza console stderr non esiste
        pass

    def _send(self, code: int, body: bytes = b"", ctype: str = "application/json", headers: dict | None = None):
        self.send_response(code)
        if body:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _allowed(self) -> bool:
        host = _host_only(self.headers.get("Host", ""))
        if host not in LOCAL_HOSTS:
            return False
        origin = self.headers.get("Origin")
        if origin and origin != "null":
            o = urlsplit(origin).hostname or ""
            if o not in LOCAL_HOSTS and f"[{o}]" not in LOCAL_HOSTS:
                return False
        return True

    def _check(self) -> bool:
        if not self._allowed():
            self._send(403, b'{"error":"forbidden"}')
            return False
        if urlsplit(self.path).path.rstrip("/") not in (PATH, ""):
            self._send(404, b'{"error":"not found"}')
            return False
        return True

    def do_GET(self):  # niente stream SSE: solo risposte JSON alle POST
        if self._check():
            self._send(405, b"", headers={"Allow": "POST, DELETE"})

    def do_DELETE(self):
        if self._check():
            self._send(200)

    def do_POST(self):
        if not self._check():
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            self._send(413, json.dumps(_error(None, -32600, "Request too large")).encode())
            return
        raw = self.rfile.read(n)
        try:
            msg = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, json.dumps(_error(None, -32700, "Parse error")).encode())
            return
        headers = {}
        if isinstance(msg, list):
            out = [r for r in (self.owner.handle(m) for m in msg) if r is not None]
            if any(isinstance(m, dict) and m.get("method") == "initialize" for m in msg):
                headers["Mcp-Session-Id"] = uuid.uuid4().hex
        else:
            out = self.owner.handle(msg)
            if isinstance(msg, dict) and msg.get("method") == "initialize":
                headers["Mcp-Session-Id"] = uuid.uuid4().hex
        if out is None or out == []:
            self._send(202, headers=headers)
            return
        self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), headers=headers)
