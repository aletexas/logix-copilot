"""Collegamento con Claude Code: protocollo del server MCP e strumenti che leggono la GUI."""

from __future__ import annotations

import base64
import http.client
import json
import threading

import pytest

from mcp_link.server import McpServer, Tool, ToolError

from test_editing import win as window  # noqa: F401 - finestra che scarta le modifiche alla chiusura
from test_gui import MAIN, SEQ, _open, qapp, until, wait  # noqa: F401 - fixture condivise


# ------------------------------------------------------------------ client HTTP minimo
def post(port: int, body, headers: dict | None = None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    h.update(headers or {})
    c.request("POST", "/mcp", data, h)
    r = c.getresponse()
    raw = r.read()
    c.close()
    return r.status, dict(r.getheaders()), (json.loads(raw) if raw else None)


def rpc(port: int, method: str, params: dict | None = None, mid: int = 1):
    status, headers, body = post(port, {"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
    assert status == 200, (status, body)
    return body


@pytest.fixture
def server():
    def echo(args):
        if args.get("fail"):
            raise ToolError("asked to fail")
        if args.get("crash"):
            raise RuntimeError("boom")
        return {"echo": args.get("msg")}

    srv = McpServer([Tool("echo", "Echo", echo, {"msg": {"type": "string"}, "fail": {"type": "boolean"},
                                                    "crash": {"type": "boolean"}}, ["msg"])],
                    name="test", version="1.2.3", instructions="hello")
    srv.start()
    yield srv
    srv.stop()


# ------------------------------------------------------------------ protocollo
def test_initialize_and_list(server):
    status, headers, body = post(server.port, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                               "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                                          "clientInfo": {"name": "t", "version": "0"}}})
    assert status == 200 and "Mcp-Session-Id" in headers
    res = body["result"]
    assert res["protocolVersion"] == "2025-03-26"
    assert res["serverInfo"] == {"name": "test", "version": "1.2.3"} and res["instructions"] == "hello"
    assert "tools" in res["capabilities"]
    # versione sconosciuta: si propone la più recente
    res = rpc(server.port, "initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert res["protocolVersion"] == "2025-06-18"
    status, _h, body = post(server.port, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert status == 202 and body is None
    tools = rpc(server.port, "tools/list")["result"]["tools"]
    assert tools[0]["name"] == "echo" and tools[0]["inputSchema"]["required"] == ["msg"]
    assert tools[0]["annotations"]["readOnlyHint"] is True
    assert rpc(server.port, "ping")["result"] == {}


def test_tool_calls_and_errors(server):
    res = rpc(server.port, "tools/call", {"name": "echo", "arguments": {"msg": "ciao è"}})["result"]
    assert res["isError"] is False and json.loads(res["content"][0]["text"]) == {"echo": "ciao è"}
    res = rpc(server.port, "tools/call", {"name": "echo", "arguments": {"msg": "x", "fail": True}})["result"]
    assert res["isError"] is True and res["content"][0]["text"] == "asked to fail"
    res = rpc(server.port, "tools/call", {"name": "echo", "arguments": {"msg": "x", "crash": True}})["result"]
    assert res["isError"] is True and "boom" in res["content"][0]["text"]
    res = rpc(server.port, "tools/call", {"name": "echo", "arguments": {}})["result"]
    assert res["isError"] is True and "msg" in res["content"][0]["text"]
    assert rpc(server.port, "tools/call", {"name": "nope"})["error"]["code"] == -32602
    assert rpc(server.port, "foo/bar")["error"]["code"] == -32601


def test_batch_parse_error_and_methods(server):
    status, _h, body = post(server.port, [{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                          {"jsonrpc": "2.0", "method": "notifications/initialized"},
                                          {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
    assert status == 200 and [r["id"] for r in body] == [1, 2]
    status, _h, body = post(server.port, b"{not json")
    assert status == 400 and body["error"]["code"] == -32700
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    c.request("GET", "/mcp")
    r = c.getresponse()
    r.read()
    assert r.status == 405
    c.request("POST", "/altro", b"{}", {"Content-Type": "application/json"})
    r = c.getresponse()
    r.read()
    assert r.status == 404
    c.close()


def test_rejects_foreign_host_and_origin(server):
    status, _h, _b = post(server.port, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"Origin": "https://evil.com"})
    assert status == 403
    status, _h, _b = post(server.port, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"Host": "evil.com:80"})
    assert status == 403
    status, _h, _b = post(server.port, {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                          {"Origin": "http://localhost:3000"})
    assert status == 200


def test_listens_only_on_loopback(server):
    assert server._httpd.server_address[0] == "127.0.0.1"


def test_port_in_use():
    a = McpServer([], port=0)
    a.start()
    try:
        b = McpServer([], port=a.port)
        with pytest.raises(OSError):
            b.start()
    finally:
        a.stop()


# ------------------------------------------------------------------ strumenti sulla GUI
def _link(window):
    window.claude.port = 0  # porta libera qualsiasi
    assert window.set_claude(True, remember=False)
    assert window.claude.running and window.lbl_claude.isVisible()
    return window.claude.server.port


def call_http(port: int, name: str, args: dict | None = None):
    """Chiamata da un altro thread (come Claude Code), con l'event loop di Qt che gira."""
    out = {}

    def run():
        out["r"] = rpc(port, "tools/call", {"name": name, "arguments": args or {}})["result"]

    t = threading.Thread(target=run)
    t.start()
    assert until(lambda: not t.is_alive(), 15)
    return out["r"]


def tool(window, name: str, args: dict | None = None):
    """Chiamata diretta nel thread della GUI (più veloce per i test di contenuto)."""
    t = next(t for t in window.claude.tools.tools() if t.name == name)
    return t.handler(args or {})


def test_link_menu_and_http_bridge(window, tmp_l5x):
    port = _link(window)
    res = call_http(port, "get_context")
    assert res["isError"] is False
    assert json.loads(res["content"][0]["text"])["file"] is None
    _open(window, tmp_l5x("controller_full.L5X"))
    window.open_routine(MAIN).ladder.select_rungs([1])
    res = call_http(port, "get_context")
    ctx = json.loads(res["content"][0]["text"])
    assert ctx["active"]["routine"] == "MainProgram/MainRoutine"
    assert ctx["active"]["selected_rungs"][0]["number"] == 1
    assert window.claude.last_call[0] == "get_context"
    res = call_http(port, "get_routine", {"routine": "NonEsiste"})
    assert res["isError"] is True and "not found" in res["content"][0]["text"]
    window.set_claude(False, remember=False)
    assert not window.claude.running and not window.lbl_claude.isVisible()


def test_port_busy_is_reported(window):
    other = McpServer([], port=0)
    other.start()
    try:
        window.claude.port = other.port
        assert window.set_claude(True, remember=False) is False
        assert not window.a_claude.isChecked()
        assert "occupata" in window.messages.toPlainText()
    finally:
        other.stop()


def test_context_selection_and_unsaved(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    assert tool(window, "get_context")["active"] == {"view": "start page"}
    tab = window.open_routine(MAIN)
    tab.ladder.select_rungs([0, 2])
    ctx = tool(window, "get_context")
    act = ctx["active"]
    assert act["type"] == "RLL" and act["rung_count"] == 8
    assert [r["number"] for r in act["selected_rungs"]] == [0, 2]
    assert act["selected_rungs"][0]["comment"].startswith("Marcia motore")
    assert act["visible_rungs"][0] == 0
    assert ctx["unsaved_changes"] is False and ctx["open_tabs"] == ["MainProgram/MainRoutine"]
    # elemento selezionato
    tab.ladder.select_element(1, (0,), "ins")
    assert tool(window, "get_context")["active"]["selected_element"] == "XIC(Start)"
    # modifica non salvata: compare nel contesto e nel contenuto della routine
    cur = tab.current_rungs()
    cur[7] = type(cur[7])("XIC(Start)OTE(Lampada);")
    tab.apply_rungs(cur, "test")
    ctx = tool(window, "get_context")
    assert ctx["unsaved_changes"] and ctx["unsaved"]["routines"] == ["MainProgram/MainRoutine"]
    r = tool(window, "get_routine", {})
    assert r["unsaved_edits"] and r["rungs"][7]["text"] == "XIC(Start)OTE(Lampada);"


def test_context_st_and_tags(window, tmp_l5x):
    from PySide6.QtGui import QTextCursor
    _open(window, tmp_l5x("controller_full.L5X"))
    tab = window.open_routine(SEQ)
    c = tab.st.textCursor()
    c.setPosition(tab.st.document().findBlockByNumber(1).position())
    c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
    tab.st.setTextCursor(c)
    act = tool(window, "get_context")["active"]
    assert act["type"] == "ST" and act["cursor_line"] == 1
    assert act["selected_lines"] == [1, 1] and act["selected_text"] == "CASE Passo OF"
    page = window.open_tags()
    page.tag_view.table.selectRow(0)
    act = tool(window, "get_context")["active"]
    assert act["view"] == "tag list" and len(act["selected_tags"]) == 1


def test_routines_and_content(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    window.a_follow.setChecked(False)  # con Segui Claude le routine lette si aprirebbero
    lst = tool(window, "list_routines")
    main = next(p for p in lst["programs"] if p["program"] == "MainProgram")
    names = {r["name"]: r for r in main["routines"]}
    assert names["MainRoutine"]["rungs"] == 8 and names["Sequenza"]["lines"] == 10
    assert "read_only" in names["Segreta"] and lst["aois"][0]["aoi"] == "Valvola"
    r = tool(window, "get_routine", {"routine": "MainProgram/MainRoutine", "from_rung": 2, "to_rung": 3})
    assert [x["number"] for x in r["rungs"]] == [2, 3] and r["rungs"][1]["text"].startswith("Valvola(")
    # nome breve se unico, prefisso AOI:, errori chiari
    assert tool(window, "get_routine", {"routine": "Sequenza"})["lines"].startswith("0: // Sequenza")
    assert tool(window, "get_routine", {"routine": "AOI:Valvola/Logic"})["routine"] == "Valvola/Logic"
    with pytest.raises(ToolError, match="not found"):
        tool(window, "get_routine", {"routine": "MainRutine"})
    with pytest.raises(ToolError, match="No routine is open"):
        tool(window, "get_routine", {})
    assert "encrypted" in tool(window, "get_routine", {"routine": "Segreta"})["note"]


def test_search_and_tags(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    res = tool(window, "search", {"query": "T_Ritardo", "mode": "tag"})
    assert {(h["routine"], h["rung"]) for h in res["hits"]} >= {("MainProgram/MainRoutine", 1),
                                                                 ("MainProgram/MainRoutine", 6)}
    res = tool(window, "search", {"query": "Passo"})
    assert any(h["kind"] == "line" for h in res["hits"])
    t = tool(window, "get_tag", {"name": "Pompa1.Speed"})
    assert t["name"] == "Pompa1" and t["scope"] == "Controller"
    t = tool(window, "get_tag", {"name": "Pompa1"})
    assert t["data_type"] == "UDT_Pompa" and any(m["name"] == "Speed" for m in t["members"])
    t = tool(window, "get_tag", {"name": "V01"})
    assert "aoi_parameters" in t
    t = tool(window, "get_tag", {"name": "Passo", "routine": "Sequenza"})
    assert t["scope"] == "Program/MainProgram"
    with pytest.raises(ToolError):
        tool(window, "get_tag", {"name": "Inesistente"})
    tags = tool(window, "list_tags", {"scope": "Controller", "filter": "bool"})
    assert tags["count"] >= 4 and all(t["type"] == "BOOL" for t in tags["tags"])
    assert tool(window, "list_tags", {"scope": "MainProgram"})["tags"][0]["name"] == "Passo"
    with pytest.raises(ToolError):
        tool(window, "list_tags", {"scope": "Boh"})


def test_screenshot(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    window.open_routine(MAIN)
    for area in ("view", "window"):
        img, note = tool(window, "screenshot", {"area": area})
        data = base64.b64decode(img["data"])
        assert img["mimeType"] == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 1000


def test_mcp_json_merge(window, tmp_path):
    p = tmp_path / ".mcp.json"
    p.write_text(json.dumps({"mcpServers": {"altro": {"command": "x"}}, "extra": 1}), encoding="utf-8")
    window.claude.write_mcp_json(str(tmp_path))
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["extra"] == 1 and data["mcpServers"]["altro"] == {"command": "x"}
    assert data["mcpServers"]["logix-copilot"]["type"] == "http"
    assert window.claude.add_command().startswith("claude mcp add --transport http logix-copilot http://127.0.0.1:")


# ------------------------------------------------------------------ ponte stdio per l'app Claude desktop
import io  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

from mcp_link.stdio_bridge import Bridge  # noqa: E402


def _lines(*msgs) -> io.BytesIO:
    return io.BytesIO(b"".join(json.dumps(m).encode() + b"\n" for m in msgs) + b"\n  \n")


def _free_port() -> int:
    s = McpServer([], port=0)
    s.start()
    p = s.port
    s.stop()
    return p


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
NOTE = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def test_bridge_forwards_to_app(server):
    out = io.BytesIO()
    inp = _lines(INIT, NOTE, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                              "params": {"name": "echo", "arguments": {"msg": "è"}}})
    assert Bridge(server.port).run(inp, out) == 0
    res = [json.loads(l) for l in out.getvalue().splitlines()]
    assert [r["id"] for r in res] == [1, 2]  # la notifica non ha risposta
    assert res[0]["result"]["serverInfo"]["name"] == "test"
    assert json.loads(res[1]["result"]["content"][0]["text"]) == {"echo": "è"}


def test_bridge_when_app_is_closed():
    tools = [{"name": "get_context", "description": "x", "inputSchema": {"type": "object"}}]
    b = Bridge(_free_port(), tools=lambda: tools, instructions="hi", version="9")
    out = io.BytesIO()
    b.run(_lines(INIT, NOTE, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                 {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_context"}},
                 {"jsonrpc": "2.0", "id": 4, "method": "ping"}), out)
    res = {r["id"]: r for r in (json.loads(l) for l in out.getvalue().splitlines())}
    assert res[1]["result"]["instructions"] == "hi" and res[1]["result"]["serverInfo"]["version"] == "9"
    assert res[2]["result"]["tools"] == tools
    assert res[3]["result"]["isError"] and "Collega Claude Code" in res[3]["result"]["content"][0]["text"]
    assert res[4]["result"] == {}
    out = io.BytesIO()
    b.run(io.BytesIO(b"{rotto\n"), out)
    assert json.loads(out.getvalue())["error"]["code"] == -32700


def test_bridge_process_end_to_end(window, tmp_l5x):
    """Come l'app Claude desktop: avvia `main.py --mcp-stdio` e parla su stdin/stdout."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _open(window, tmp_l5x("controller_full.L5X"))
    window.open_routine(MAIN).ladder.select_rungs([3])
    port = _link(window)
    cmd, args = window.claude.stdio_command()
    assert args[-3:] == ["--mcp-stdio", "--port", str(port)]
    cfg = window.claude.desktop_config()["mcpServers"]["logix-copilot"]
    assert cfg == {"command": cmd, "args": args}
    p = subprocess.Popen([cmd, *args], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    out = {}

    def talk():
        out["data"], out["err"] = p.communicate(_lines(
            INIT, NOTE, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_context"}}).getvalue(), 60)

    t = threading.Thread(target=talk)
    t.start()
    assert until(lambda: not t.is_alive(), 60)  # la GUI deve girare per rispondere
    assert p.returncode == 0, out.get("err")
    res = {r["id"]: r for r in (json.loads(l) for l in out["data"].splitlines())}
    assert "get_context" in [x["name"] for x in res[2]["result"]["tools"]]
    ctx = json.loads(res[3]["result"]["content"][0]["text"])
    assert ctx["active"]["selected_rungs"][0]["number"] == 3


def test_bridge_offline_tool_list_matches_app():
    """Ad app chiusa il ponte elenca gli stessi strumenti dell'app."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.run([sys.executable, os.path.join(root, "main.py"), "--mcp-stdio", "--port", str(_free_port())],
                       input=_lines(INIT, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).getvalue(),
                       capture_output=True, cwd=root, timeout=60)
    assert p.returncode == 0, p.stderr
    res = {r["id"]: r for r in (json.loads(l) for l in p.stdout.splitlines())}
    names = [t["name"] for t in res[2]["result"]["tools"]]
    assert names[:2] == ["get_context", "list_routines"] and "screenshot" in names
    assert "Logix Copilot" in res[1]["result"]["instructions"]


# ------------------------------------------------------------------ fase B: navigazione e proposte
from PySide6 import QtCore, QtWidgets  # noqa: E402


def _texts(window, key):
    return [r.text for r in window.session.rungs_of(key)]


def test_propose_rungs_replace_undo(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    before = window.session.rungs_of(MAIN)
    res = tool(window, "propose_rung_changes", {
        "routine": "MainProgram/MainRoutine", "start_rung": 1, "delete_count": 1,
        "new_rungs": [{"text": "XIC(Start) XIO(Stop) OTE(Lampada)"}],
        "expected_texts": [before[1].text], "summary": "Tolto il timer"})
    assert res["applied"] and res["new_rung_numbers"] == [1] and res["shown_to_user"]
    tab = window.current_tab()
    assert tab.key == MAIN and tab.ladder.selected_rung_indexes() == [1]
    after = window.session.rungs_of(MAIN)
    assert after[1].text == "XIC(Start) XIO(Stop) OTE(Lampada);" and after[1].comment == before[1].comment
    assert window.session.has_changes and tab.undo_stack.undo_label == "Claude: Tolto il timer"
    assert "Claude: Tolto il timer" in window.messages.toPlainText()
    tab.undo()
    assert window.session.rungs_of(MAIN) == before and not window.session.has_changes


def test_propose_rungs_insert_append_delete_comment(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    orig = _texts(window, MAIN)
    tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 0,
                                          "new_rungs": [{"text": "NOP();", "comment": "Nuovo in testa"}],
                                          "summary": "a"})
    assert _texts(window, MAIN) == ["NOP();"] + orig
    assert "Nuovo in testa" in window.session.rungs_of(MAIN)[0].comment.values()
    res = tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 9, "delete_count": 0,
                                                "new_rungs": [{"text": "XIC(Start)OTE(Motor);"}], "summary": "b"})
    assert res["new_rung_numbers"] == [9] and _texts(window, MAIN)[-1] == "XIC(Start)OTE(Motor);"
    tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 1,
                                          "new_rungs": [], "summary": "c"})
    assert _texts(window, MAIN) == orig + ["XIC(Start)OTE(Motor);"]
    # commento vuoto = commento eliminato
    tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 1,
                                          "new_rungs": [{"text": orig[0], "comment": ""}], "summary": "d"})
    assert not any(window.session.rungs_of(MAIN)[0].comment.values())
    tab = window.current_tab()
    for _ in range(4):
        tab.undo()
    assert _texts(window, MAIN) == orig


def test_propose_rungs_rejections(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    orig = _texts(window, MAIN)
    with pytest.raises(ToolError, match="syntax"):
        tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 1, "delete_count": 1,
                                              "new_rungs": [{"text": "XIC(Start OTE(Motor);"}], "summary": "x"})
    with pytest.raises(ToolError, match="changed since you read"):
        tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 1, "delete_count": 1,
                                              "new_rungs": [{"text": "NOP();"}], "expected_texts": ["NOP();"],
                                              "summary": "x"})
    with pytest.raises(ToolError, match="Range not valid"):
        tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 7, "delete_count": 3,
                                              "new_rungs": [], "summary": "x"})
    with pytest.raises(ToolError, match="read-only"):
        tool(window, "propose_rung_changes", {"routine": "Ausiliari/InModifica", "start_rung": 0,
                                              "delete_count": 0, "new_rungs": [{"text": "NOP();"}], "summary": "x"})
    with pytest.raises(ToolError, match="not a RLL"):
        tool(window, "propose_rung_changes", {"routine": "Sequenza", "start_rung": 0, "delete_count": 0,
                                              "new_rungs": [{"text": "NOP();"}], "summary": "x"})
    # istruzione sconosciuta: applicata con avviso
    res = tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 8, "delete_count": 0,
                                                "new_rungs": [{"text": "PIPPO(a);"}], "summary": "x"})
    assert res["applied"] and "sconosciuta" in res["warnings"][0]
    window.open_routine(MAIN).undo()
    # modifiche vietate dall'utente
    window.a_claude_edits.setChecked(False)
    assert not window.claude_edits_allowed
    with pytest.raises(ToolError, match="disabled"):
        tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 0,
                                              "new_rungs": [{"text": "NOP();"}], "summary": "x"})
    window.a_claude_edits.setChecked(True)
    # finestra di dialogo aperta
    box = QtWidgets.QMessageBox(window)
    box.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
    box.show()
    try:
        with pytest.raises(ToolError, match="dialog"):
            tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 0,
                                                  "new_rungs": [{"text": "NOP();"}], "summary": "x"})
    finally:
        box.close()
    assert _texts(window, MAIN) == orig and not window.session.has_changes


def test_follow_off_keeps_user_view(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    window.open_routine(SEQ)
    window.a_follow.setChecked(False)
    assert not window.claude_follow
    res = tool(window, "open_routine", {"routine": "MainRoutine", "rungs": [2]})
    assert res["shown"] is False and window.current_tab().key == SEQ
    tool(window, "get_routine", {"routine": "MainRoutine"})
    tool(window, "search", {"query": "Motor"})
    assert window.current_tab().key == SEQ and window.find_tab(MAIN) < 0
    res = tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 7, "delete_count": 1,
                                                "new_rungs": [{"text": "XIC(Start)OTE(Lampada);"}], "summary": "z"})
    assert res["applied"] and not res["shown_to_user"]
    assert window.current_tab().key == SEQ  # la vista non si è mossa
    i = window.find_tab(MAIN)
    assert i >= 0 and window.tabs.widget(i).dirty and "secondo piano" in window.messages.toPlainText()
    # F8 porta alla proposta
    window.goto_change(True)
    assert window.current_tab().key == MAIN


def test_follow_on_shows_where_claude_works(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    assert window.claude_follow  # attivo di default
    tool(window, "get_routine", {"routine": "Sequenza"})
    assert window.current_tab().key == SEQ
    res = tool(window, "open_routine", {"routine": "MainProgram/MainRoutine", "rungs": [5, 3]})
    assert res["selected_rungs"] == [3, 5] and window.current_tab().ladder.selected_rung_indexes() == [3, 5]
    with pytest.raises(ToolError, match="not in"):
        tool(window, "open_routine", {"routine": "MainRoutine", "rungs": [99]})
    res = tool(window, "open_routine", {"routine": "Sequenza", "from_line": 1, "to_line": 2})
    c = window.current_tab().st.textCursor()
    assert res["selected_lines"] == [1, 2] and c.selectedText().startswith("CASE Passo OF")
    tool(window, "search", {"query": "T_Ritardo", "mode": "tag"})
    assert window.search_panel.query.text() == "T_Ritardo" and window.search_panel.hits
    assert window.bottom.currentWidget() is window.search_panel


def test_propose_st_changes_and_undo(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    orig = window.session.lines_of(SEQ)
    res = tool(window, "propose_st_changes", {"routine": "Sequenza", "start_line": 0, "delete_count": 1,
                                              "new_lines": ["// Sequenza principale (rivista)", "// seconda riga"],
                                              "expected_lines": [orig[0]], "summary": "Commento"})
    assert res["applied"] and res["new_line_numbers"] == [0, 1]
    now = window.session.lines_of(SEQ)
    assert now[:2] == ["// Sequenza principale (rivista)", "// seconda riga"] and now[2:] == orig[1:]
    tab = window.current_tab()
    assert tab.key == SEQ and tab.st.textCursor().selectedText().startswith("// Sequenza principale (rivista)")
    with pytest.raises(ToolError, match="changed since"):
        tool(window, "propose_st_changes", {"routine": "Sequenza", "start_line": 0, "delete_count": 1,
                                            "new_lines": [], "expected_lines": [orig[0]], "summary": "x"})
    tab.undo()  # un solo Ctrl+Z annulla tutta la proposta
    tab.flush()
    assert window.session.lines_of(SEQ) == orig and not window.session.has_changes


def test_propose_tags(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    res = tool(window, "propose_new_tag", {"name": "Allarme_Livello", "data_type": "BOOL", "scope": "MainProgram",
                                           "description": "Livello troppo alto"})
    assert res["applied"] and window.session.tag_adds[0].scope == ("Program", "MainProgram")
    with pytest.raises(ToolError, match="Esiste"):
        tool(window, "propose_new_tag", {"name": "Start", "data_type": "BOOL"})
    with pytest.raises(ToolError, match="not found"):
        tool(window, "propose_new_tag", {"name": "X1", "data_type": "BOOL", "scope": "Boh"})
    # il tag nuovo si toglie dal tasto destro
    names = [a.text() for a in window.tag_menu_actions("Allarme_Livello", SEQ, window)]
    assert any(n.startswith("Elimina tag nuovo") for n in names)
    assert window.remove_pending_tag(("Program", "MainProgram"), "Allarme_Livello")
    assert not window.session.tag_adds and not window.session.has_changes
    res = tool(window, "propose_tag_change", {"name": "Lampada", "description": "Spia di marcia"})
    assert res["applied"] and tool(window, "get_tag", {"name": "Lampada"})["description"] == "Spia di marcia"
    with pytest.raises(ToolError, match="Tag not changed"):
        tool(window, "propose_tag_change", {"name": "Lampada", "scope": "Controller", "new_name": "Start"})
    with pytest.raises(ToolError, match="Nothing to change"):
        tool(window, "propose_tag_change", {"name": "Lampada"})


def test_follow_button_and_http_proposal(window, tmp_l5x):
    assert window.a_follow in window.toolbar.actions() and window.a_follow.isCheckable()
    assert not window.a_follow.isEnabled()  # senza collegamento non serve
    assert not window.a_follow.icon().isNull()
    _open(window, tmp_l5x("controller_full.L5X"))
    port = _link(window)
    assert window.a_follow.isEnabled()
    window.a_follow.trigger()
    assert window.settings.value("claude_follow", type=bool) is False
    window.a_follow.trigger()
    res = call_http(port, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 7, "delete_count": 1,
                                                   "new_rungs": [{"text": "XIC(Start)OTE(Lampada);"}],
                                                   "summary": "via HTTP"})
    assert res["isError"] is False and window.current_tab().dirty
    names = [t["name"] for t in rpc(port, "tools/list")["result"]["tools"]]
    assert {"open_routine", "propose_rung_changes", "propose_st_changes", "propose_new_tag",
            "propose_tag_change"} <= set(names)
    window.set_claude(False, remember=False)
    assert not window.a_follow.isEnabled()


# ------------------------------------------------------------------ proposte di Claude evidenziate a parte
def _statuses(tab):
    return [it.status for it in tab.ladder.items]


def test_claude_proposals_are_marked_as_claude(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    orig = _texts(window, MAIN)
    tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 1, "delete_count": 1,
                                          "new_rungs": [{"text": "XIC(Start)OTE(Lampada);"}], "summary": "a"})
    tab = window.open_routine(MAIN)
    st = _statuses(tab)
    assert st[1] == "c_modified" and all(s == "same" for k, s in enumerate(st) if k != 1)
    assert "modificato da Claude" in tab.legend.text() and "da te" not in tab.legend.text()
    assert "anche proposte da Claude" in tab.header.text()
    assert tool(window, "get_context")["proposed_by_claude"] == ["MainProgram/MainRoutine"]
    # una modifica dell'utente a un altro rung resta "da te"
    cur = tab.current_rungs()
    cur[7] = type(cur[7])("XIC(Stop)OTE(Lampada);")
    tab.apply_rungs(cur, "mia")
    st = _statuses(tab)
    assert st[1] == "c_modified" and st[7] == "l_modified"
    assert "modificato da te" in tab.legend.text() and "modificato da Claude" in tab.legend.text()
    # se l'utente rimette mano al rung proposto da Claude, diventa suo
    cur = tab.current_rungs()
    cur[1] = type(cur[1])("XIC(Start)XIO(Stop)OTE(Lampada);", dict(cur[1].comment))
    tab.apply_rungs(cur, "mia 2")
    assert _statuses(tab)[1] == "l_modified"
    # annulla: si torna alla proposta di Claude; annulla ancora: sparisce; ripeti: torna di Claude
    tab.undo()
    assert _statuses(tab)[1] == "c_modified"
    tab.undo()
    tab.undo()
    assert _texts(window, MAIN) == orig and set(_statuses(tab)) == {"same"}
    tab.redo()
    assert _statuses(tab)[1] == "c_modified"


def test_claude_insert_delete_marked(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 7, "delete_count": 1,
                                          "new_rungs": [], "summary": "via"})
    tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 0,
                                          "new_rungs": [{"text": "NOP();"}], "summary": "nuovo"})
    st = _statuses(window.open_routine(MAIN))
    assert st[0] == "c_added" and st[-1] == "c_deleted" and "l_added" not in st and "l_deleted" not in st
    # salvando, i segni delle proposte spariscono con le modifiche
    assert window.save()
    assert not window.session.claude_added and not window.session.claude_removed
    assert set(_statuses(window.open_routine(MAIN))) == {"same"}


def test_claude_st_lines_marked(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    tool(window, "propose_st_changes", {"routine": "Sequenza", "start_line": 0, "delete_count": 1,
                                        "new_lines": ["// rivista da Claude"], "summary": "x"})
    tab = window.open_routine(SEQ)
    assert tab.st.statuses[0] == "c_modified" and "modificato da Claude" in tab.legend.text()
    # l'utente modifica la riga: diventa sua
    c = tab.st.textCursor()
    c.setPosition(tab.st.document().findBlockByNumber(0).position())
    c.movePosition(c.MoveOperation.EndOfBlock)
    tab.st.setTextCursor(c)
    tab.st.insertPlainText(" e da me")
    tab.flush()
    assert tab.st.statuses[0] == "l_modified"


def test_claude_new_tag_marked_in_tag_list(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    tool(window, "propose_new_tag", {"name": "Da_Claude", "data_type": "BOOL"})
    window.add_tag(__import__("l5x.tag_edit", fromlist=["TagSpec"]).TagSpec("Da_Me", "BOOL"))
    page = window.open_tags()
    t = page.tag_view.table
    kinds = {t.item(r, 0).text(): t.item(r, 3).text() for r in range(t.rowCount())}
    assert kinds["Da_Claude"] == "Base (proposto da Claude)" and kinds["Da_Me"] == "Base (da salvare)"


def test_instructions_allow_editing_file_on_disk():
    from ui.claude_tools import INSTRUCTIONS
    assert "editing the .L5X file on disk" in INSTRUCTIONS and "Do not refuse" in INSTRUCTIONS
    assert "unsaved_changes" in INSTRUCTIONS
