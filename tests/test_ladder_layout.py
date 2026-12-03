"""Layout ladder con metriche finte (nessuna dipendenza da Qt)."""

from __future__ import annotations

import time

import pytest

from conftest import ALL_FILES, file_id
from l5x.document import Document
from ui.ladder_layout import LadderContext, is_input, layout_rung, wrap
from l5x.rll_parser import parse_rung


class FakeMetrics:
    def width(self, text, role):
        return 7.0 * len(text)

    def line_height(self, role):
        return 14.0

    def elide(self, text, role, max_w):
        n = int(max_w // 7)
        return text if len(text) <= n else text[: max(0, n - 1)] + "…"


M = FakeMetrics()


def kinds(lay):
    return [o.kind for o in lay.ops]


def test_contacts_and_coil():
    lay = layout_rung("XIC(a)XIO(b)OTE(c);", LadderContext(), M)
    syms = [o for o in lay.ops if o.kind in ("contact", "coil")]
    assert [o.kind for o in syms] == ["contact", "contact", "coil"]
    assert [o.flag for o in syms[:2]] == [False, True]
    # l'uscita finale è allineata a destra (gruppo 1)
    assert lay.tail_x is not None and syms[2].group == 1 and syms[0].group == 0
    assert all(abs((o.y + o.h / 2) - lay.wire_y) < 0.01 for o in syms)


def test_branch_levels_stack_and_share_wire():
    lay = layout_rung("[XIC(a),XIC(b),XIC(c)]OTE(d);", LadderContext(), M)
    contacts = [o for o in lay.ops if o.kind == "contact"]
    ys = [o.y for o in contacts]
    assert ys == sorted(ys) and len(set(ys)) == 3
    verticals = [o for o in lay.ops if o.kind == "line" and o.w == 0 and o.h > 0]
    assert len(verticals) == 2


def test_box_rows_and_descriptions():
    ctx = LadderContext(describe=lambda op: {"T1": "Timer di prova"}.get(op))
    lay = layout_rung("TON(T1,5000,0);", ctx, M)
    texts = [o.text for o in lay.ops if o.kind == "text"]
    assert texts[:2] == ["TON", "Timer On Delay"]
    for t in ("Timer", "Preset", "Accum", "T1", "5000", "0", "Timer di prova", "(EN)", "(DN)"):
        assert t in texts
    assert "box" in kinds(lay)


def test_aoi_box_uses_parameter_names():
    ctx = LadderContext(aoi_params=lambda n: ["Cmd_Apri", "FC_Aperta"] if n.lower() == "valvola" else None)
    lay = layout_rung("Valvola(V01,Pompa.Cmd,FC_V01);", ctx, M)
    texts = [o.text for o in lay.ops if o.kind == "text"]
    assert "Add-On Instruction" in texts and "Cmd_Apri" in texts and "FC_Aperta" in texts
    unknown = layout_rung("Sconosciuta(a,b);", LadderContext(), M)
    assert "box" in kinds(unknown) and "a" in [o.text for o in unknown.ops if o.kind == "text"]


def test_parse_error_renders_raw_text():
    lay = layout_rung("XIC(a)[OTE(b);", LadderContext(), M)
    assert lay.error and lay.ops[0].role == "err"
    assert any(o.text == "XIC(a)[OTE(b);" for o in lay.ops)


def test_empty_rung_and_input_detection():
    lay = layout_rung(";", LadderContext(), M)
    assert lay.tail_x is None and lay.ops  # solo il filo
    ast = parse_rung("XIC(a)[XIC(b),XIC(c)];")
    assert is_input(ast.series.elements[1])
    assert not is_input(parse_rung("[OTE(a),MOV(1,b)];").series.elements[0])
    assert is_input(parse_rung("EQ(a,b);").series.elements[0])


def test_wrap():
    assert wrap("uno due tre quattro", "desc", 7 * 8, M) == ["uno due", "tre", "quattro"]
    assert wrap("a\nb", "desc", 100, M) == ["a", "b"]


@pytest.mark.parametrize("path", ALL_FILES, ids=file_id)
def test_layout_all_fixture_rungs(path):
    doc = Document(path.read_bytes())
    t0 = time.perf_counter()
    n = 0
    for r, g in doc.iter_rungs():
        ctx = LadderContext(describe=lambda op, k=r.key: doc.lookup_description(op, k), aoi_params=doc.aoi_call_params)
        lay = layout_rung(g.text, ctx, M)
        assert lay.error is None
        assert lay.w > 0 and lay.h > 0
        n += 1
    assert (time.perf_counter() - t0) < max(2.0, n * 0.01)


def test_aoi_named_like_a_renamed_instruction_is_drawn_as_aoi():
    from l5x.instructions import CATALOG
    aois = {"atan": ["Ingresso"], "limit": ["Alto", "Basso"]}
    ctx = LadderContext(aoi_params=lambda n: aois.get(n.lower()))
    lay = layout_rung("ATAN(Inst,a)LIMIT(L1,b,c);", ctx, M)
    texts = [o.text for o in lay.ops if o.kind == "text"]
    assert texts.count("Add-On Instruction") == 2
    assert {"Ingresso", "Alto", "Basso"} <= set(texts)
    assert not set(CATALOG["ATAN"].params) & set(texts) - {"Ingresso"}
    # senza AOI: resta l'istruzione del catalogo
    plain = [o.text for o in layout_rung("ATAN(a,b);", LadderContext(), M).ops if o.kind == "text"]
    assert "Add-On Instruction" not in plain and CATALOG["ATAN"].params[0] in plain
    # una AOI "EQ" non e' un confronto: e' l'ultimo elemento e va allineato a destra
    assert not is_input(parse_rung("EQ(i,a,b);").series.elements[0], lambda n: ["x", "y"])
    assert is_input(parse_rung("EQ(a,b);").series.elements[0])
