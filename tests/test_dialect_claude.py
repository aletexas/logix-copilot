"""Versione di Logix Designer e nomi delle istruzioni: cosa sa Claude e cosa rifiuta il server MCP."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from mcp_link.server import ToolError

from test_claude_link import INIT, _free_port, _lines, _texts, tool  # noqa: F401
from test_editing import win as window  # noqa: F401 - finestra che scarta le modifiche alla chiusura
from test_gui import MAIN, _open, qapp  # noqa: F401 - fixture condivise

PAIRS = {"MOV": "MOVE", "EQU": "EQ", "NEQ": "NE", "GRT": "GT", "GEQ": "GE", "LES": "LT", "LEQ": "LE",
         "LIM": "LIMIT", "SQR": "SQRT", "TRN": "TRUNC", "XPY": "EXPT", "ACS": "ACOS", "ASN": "ASIN",
         "ATN": "ATAN", "TOD": "TO_BCD", "FRD": "BCD_TO"}


def _with_revision(tmp_l5x, revision: str, replace: dict | None = None) -> str:
    """Copia di controller_full.L5X (v33.01) con un'altra SoftwareRevision (e, se serve, nomi sostituiti)."""
    path = tmp_l5x("controller_full.L5X")
    data = open(path, "rb").read()
    assert b'SoftwareRevision="33.01"' in data
    data = data.replace(b'SoftwareRevision="33.01"', f'SoftwareRevision="{revision}"'.encode())
    for a, b in (replace or {}).items():
        data = data.replace(a.encode(), b.encode())
    open(path, "wb").write(data)
    return path


def _propose(window, text: str, start: int = 8, **extra):
    return tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": start, "delete_count": 0,
                                                 "new_rungs": [{"text": text}], "summary": "t", **extra})


# ------------------------------------------------------------------ get_context
def test_context_v33_classic_names(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    ctx = tool(window, "get_context")
    lg = ctx["logix_designer"]
    assert lg["software_revision"] == "33.01" and lg["major"] == 33
    assert "classic" in lg["instruction_names"] and "use MOV, EQU, NEQ" in lg["instruction_names"]
    assert "never MOVE, EQ, NE" in lg["instruction_names"]
    assert "read_only" not in ctx and "name_mismatches" not in lg
    assert ctx["file"] and ctx["unsaved_changes"] is False  # chiavi esistenti invariate


def test_context_v38_iec_names_and_mismatch(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))  # il file contiene GRT e MOV: nomi classici in un file v38
    ctx = tool(window, "get_context")
    lg = ctx["logix_designer"]
    assert lg["software_revision"] == "38.00" and lg["major"] == 38
    assert "IEC" in lg["instruction_names"] and "use MOVE, EQ, NE" in lg["instruction_names"]
    assert lg["name_mismatches"]["found_in_file"] == {"GRT": 1, "MOV": 1}
    assert "read_only" not in ctx


@pytest.mark.parametrize("rev", ["39.00", "19.01", ""])
def test_context_unsupported_version_is_read_only(window, tmp_l5x, rev):
    _open(window, _with_revision(tmp_l5x, rev))
    ctx = tool(window, "get_context")
    assert ctx["read_only"] is True and ctx["read_only_reason"]
    assert ctx["logix_designer"]["software_revision"] == (rev or None)


# ------------------------------------------------------------------ list_instructions
def _names(res):
    return [i["name"] for i in res["instructions"]]


def test_list_instructions_per_dialect(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    res = tool(window, "list_instructions")
    names = set(_names(res))
    assert "MOV" in names and "MOVE" not in names and "XIC" in names and "TON" in names
    assert res["count"] == len(res["instructions"]) > 100 and "v33" in res["logix_designer"]
    assert res["do_not_use_instead_use"] == {v: k for k, v in PAIRS.items()}
    ton = next(i for i in res["instructions"] if i["name"] == "TON")
    assert ton == {"name": "TON", "kind": "box", "operands": ["Timer", "Preset", "Accum"],
                   "title": "Timer On Delay"}
    assert next(i for i in res["instructions"] if i["name"] == "XIC")["kind"] == "contact"
    assert next(i for i in res["instructions"] if i["name"] == "JSR").get("variadic") is True
    assert [a["name"] for a in res["aois"]] == ["Valvola"] and res["aois"][0]["operands"][0] == "instance tag"


def test_list_instructions_v38(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))
    res = tool(window, "list_instructions")
    names = set(_names(res))
    assert set(PAIRS.values()) <= names and not set(PAIRS) & names
    assert res["do_not_use_instead_use"] == PAIRS and "v38" in res["logix_designer"]
    move = next(i for i in res["instructions"] if i["name"] == "MOVE")
    assert move["operands"] == ["Source", "Dest"] and move["kind"] == "box"


def test_list_instructions_filter(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))
    assert _names(tool(window, "list_instructions", {"filter": ["ton", "XIC"]})) == ["TON", "XIC"]
    assert _names(tool(window, "list_instructions", {"filter": ["MOV"]})) == ["MOVE"]  # nome classico tradotto
    res = tool(window, "list_instructions", {"filter": "timer"})
    assert {"TON", "TOF", "RTO"} <= set(_names(res)) and "XIC" not in _names(res)
    res = tool(window, "list_instructions", {"filter": "valvola"})
    assert res["instructions"] == [] and [a["name"] for a in res["aois"]] == ["Valvola"]
    res = tool(window, "list_instructions", {"filter": "zzzz"})
    assert res["count"] == 0 and "note" in res


# ------------------------------------------------------------------ propose_rung_changes e dialetto
def test_wrong_spelling_rejected_on_v38(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))
    orig = _texts(window, MAIN)
    with pytest.raises(ToolError) as e:
        _propose(window, "XIC(Start)MOV(0,Pompa1.Speed);")
    msg = str(e.value)
    assert "Nothing applied" in msg and "MOV -> MOVE" in msg and "new rung 0 (rung 8)" in msg
    assert "Logix Designer v38" in msg
    with pytest.raises(ToolError, match="LES -> LT"):
        _propose(window, "LES(Livello,Setpoint)OTE(Lampada);")
    assert _texts(window, MAIN) == orig and not window.session.has_changes


def test_wrong_spelling_reports_every_rung_and_syntax_errors_together(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))
    with pytest.raises(ToolError) as e:
        tool(window, "propose_rung_changes", {"routine": "MainRoutine", "start_rung": 8, "delete_count": 0,
                                              "new_rungs": [{"text": "MOV(0,A);"}, {"text": "XIC(Start OTE(B);"},
                                                            {"text": "EQU(A,B)OTE(C);"}], "summary": "t"})
    msg = str(e.value)
    assert "MOV -> MOVE" in msg and "EQU -> EQ" in msg and "syntax errors" in msg and "rung 10" in msg
    assert not window.session.has_changes


def test_iec_names_accepted_on_v38(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))
    res = _propose(window, "XIC(Start)MOVE(0,Pompa1.Speed);")
    assert res["applied"] and "warnings" not in res
    assert _texts(window, MAIN)[8] == "XIC(Start)MOVE(0,Pompa1.Speed);"


def test_classic_names_accepted_and_iec_rejected_on_v33(window, tmp_l5x):
    _open(window, tmp_l5x("controller_full.L5X"))
    res = _propose(window, "XIC(Start)MOV(0,Pompa1.Speed);")
    assert res["applied"] and "warnings" not in res
    with pytest.raises(ToolError, match="MOVE -> MOV") as e:
        _propose(window, "XIC(Start)MOVE(0,Pompa1.Speed);", start=9)
    assert "Logix Designer v33" in str(e.value)
    assert _texts(window, MAIN)[-1] == "XIC(Start)MOV(0,Pompa1.Speed);" and len(_texts(window, MAIN)) == 9


def test_other_warnings_still_applied(window, tmp_l5x):
    _open(window, _with_revision(tmp_l5x, "38.00"))
    res = _propose(window, "PIPPO(a);")
    assert res["applied"] and "sconosciuta" in res["warnings"][0]


def test_aoi_named_like_renamed_instruction_is_not_rejected(window, tmp_l5x):
    # l'AOI Valvola diventa LIMIT: in un file v38 e' la AOI (e LIMIT e' anche il nome giusto), in v33 e' la AOI e non LIM
    _open(window, _with_revision(tmp_l5x, "33.01", {"Valvola": "LIMIT"}))
    res = _propose(window, "LIMIT(V01,Pompa1.Cmd,FC_V01);")
    assert res["applied"] and "warnings" not in res  # in v33 LIMIT sarebbe il nome sbagliato, ma e' una AOI
    names = [a["name"] for a in tool(window, "list_instructions")["aois"]]
    assert names == ["LIMIT"]


# ------------------------------------------------------------------ sola lettura
@pytest.mark.parametrize("name,args", [
    ("propose_rung_changes", {"routine": "MainRoutine", "start_rung": 0, "delete_count": 0,
                              "new_rungs": [{"text": "NOP();"}], "summary": "x"}),
    ("propose_st_changes", {"routine": "Sequenza", "start_line": 0, "delete_count": 0, "new_lines": ["// x"],
                            "summary": "x"}),
    ("propose_new_tag", {"name": "Nuovo", "data_type": "BOOL"}),
    ("propose_tag_change", {"name": "Lampada", "description": "x"}),
])
def test_read_only_file_refuses_every_proposal(window, tmp_l5x, name, args):
    _open(window, _with_revision(tmp_l5x, "39.00"))
    reason = window.session.read_only_reason
    assert reason and "39" in reason
    with pytest.raises(ToolError) as e:
        tool(window, name, args)
    assert reason in str(e.value) and "read-only" in str(e.value) and "on disk" in str(e.value)
    assert not window.session.has_changes


def test_core_read_only_error_becomes_clean_tool_error(window, tmp_l5x, monkeypatch):
    """Un ReadOnlyError sollevato dal nucleo dentro un tool arriva a Claude come errore pulito (lo copre _guarded)."""
    from l5x.errors import ReadOnlyError
    _open(window, tmp_l5x("controller_full.L5X"))
    tab = window.open_routine(MAIN)

    def boom(*a, **k):
        raise ReadOnlyError("File in sola lettura: prova")

    monkeypatch.setattr(tab, "apply_rungs", boom)
    with pytest.raises(ToolError) as e:
        _propose(window, "NOP();")
    assert str(e.value) == "File in sola lettura: prova"  # senza _guarded sarebbe "Internal error ..."


def test_aoi_named_like_renamed_instruction_is_not_forbidden_to_claude(window, tmp_l5x):
    # v33 con una AOI che si chiama LIMIT: LIMIT non e' un nome da evitare e il filtro esatto trova la AOI
    _open(window, _with_revision(tmp_l5x, "33.01", {"Valvola": "LIMIT"}))
    lg = tool(window, "get_context")["logix_designer"]
    assert "never MOVE" in lg["instruction_names"] and "LIMIT" not in lg["instruction_names"].split("never")[1]
    assert "LIM" in lg["instruction_names"]
    res = tool(window, "list_instructions")
    assert "LIMIT" not in res["do_not_use_instead_use"] and res["do_not_use_instead_use"]["MOVE"] == "MOV"
    assert len(res["do_not_use_instead_use"]) == 15
    res = tool(window, "list_instructions", {"filter": ["LIMIT"]})
    assert res["instructions"] == [] and [a["name"] for a in res["aois"]] == ["LIMIT"]
    assert _names(tool(window, "list_instructions", {"filter": ["MOVE"]})) == ["MOV"]  # gli altri sono tradotti


# ------------------------------------------------------------------ testi e ponte stdio
def test_instructions_explain_versions():
    from ui.claude_tools import INSTRUCTIONS
    for needle in ("get_context", "list_instructions", "MOV/MOVE", "FRD/BCD_TO", "rejects the wrong spelling",
                   "read_only", "on disk"):
        assert needle in INSTRUCTIONS
    assert "editing the .L5X file on disk" in INSTRUCTIONS


def test_stdio_bridge_offline_lists_list_instructions():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.run([sys.executable, os.path.join(root, "main.py"), "--mcp-stdio", "--port", str(_free_port())],
                       input=_lines(INIT, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).getvalue(),
                       capture_output=True, cwd=root, timeout=60)
    assert p.returncode == 0, p.stderr
    res = {r["id"]: r for r in (json.loads(l) for l in p.stdout.splitlines())}
    tools = {t["name"]: t for t in res[2]["result"]["tools"]}
    assert "list_instructions" in tools and tools["list_instructions"]["annotations"]["readOnlyHint"] is True
    assert "filter" in tools["list_instructions"]["inputSchema"]["properties"]
    assert "list_instructions" in res[1]["result"]["instructions"]


def test_terminal_auto_allows_list_instructions():
    from ui.terminal_panel import AUTO_ALLOWED
    assert "list_instructions" in AUTO_ALLOWED
