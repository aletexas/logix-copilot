"""Modifiche casuali (seed fisso): il file risultante deve sempre riparsarsi con il contenuto atteso."""

from __future__ import annotations

import random

import pytest

from conftest import ALL_FILES, file_id
from l5x.document import Document
from l5x.edit import RungData, current_rungs, rll_patches, st_patches
from l5x.rawxml import apply_patches

TEXTS = ["XIC(a)OTE(b);", ";", "[XIC(x) ,XIO(y) ]OTL(z);", "CPT(R,ABS(A-B)*2);", "NOP();"]
COMMENTS = [{}, {"": "nota"}, {"": "riga1\nriga2 ]]> fine"}, {"it-IT": "italiano"}, {"it-IT": "a", "en-US": "b"}]


def _mutate_rungs(rng: random.Random, rungs: list[RungData]) -> list[RungData]:
    rungs = list(rungs)
    for _ in range(rng.randint(1, 4)):
        op = rng.choice(["ins", "del", "mod", "com", "move", "dup"])
        if op == "ins" or not rungs:
            rungs.insert(rng.randint(0, len(rungs)), RungData(rng.choice(TEXTS), dict(rng.choice(COMMENTS))))
        elif op == "del":
            rungs.pop(rng.randrange(len(rungs)))
        elif op == "mod":
            i = rng.randrange(len(rungs))
            rungs[i] = RungData(rng.choice(TEXTS), rungs[i].comment)
        elif op == "com":
            i = rng.randrange(len(rungs))
            rungs[i] = RungData(rungs[i].text, dict(rng.choice(COMMENTS)))
        elif op == "move":
            rungs.insert(rng.randint(0, len(rungs) - 1), rungs.pop(rng.randrange(len(rungs))))
        else:
            i = rng.randrange(len(rungs))
            rungs.insert(i, RungData(rungs[i].text, dict(rungs[i].comment)))
    return rungs


@pytest.mark.parametrize("path", ALL_FILES, ids=file_id)
def test_random_edits_roundtrip(path):
    rng = random.Random(1234)
    doc = Document(path.read_bytes())
    editable = [r for r in doc.routines if r.read_only_reason is None]
    for _ in range(40):
        r = rng.choice(editable)
        if r.type == "RLL":
            want = _mutate_rungs(rng, current_rungs(r))
            new = apply_patches(doc.data, rll_patches(doc, r, want))
            got = Document(new).routine(r.key)
            assert [g.key for g in got.rungs] == [w.key for w in want]
            base = int(r.rungs[0].number) if r.rungs and r.rungs[0].number.isdigit() else 0
            assert [g.number for g in got.rungs] == [str(base + i) for i in range(len(want))]
        else:
            lines = list(r.lines)
            for _ in range(rng.randint(1, 4)):
                k = rng.randint(0, len(lines))
                op = rng.choice(["ins", "del", "mod"])
                if op == "ins" or not lines:
                    lines.insert(k, rng.choice(["", "x := 1;", "// ]]> c", "\tIF a THEN"]))
                elif op == "del":
                    lines.pop(min(k, len(lines) - 1))
                else:
                    lines[min(k, len(lines) - 1)] += " (* m *)"
            new = apply_patches(doc.data, st_patches(doc, r, lines))
            got = Document(new).routine(r.key)
            assert got.lines == lines
            assert [x.attr("Number") for x in got.line_xs] == [str(i) for i in range(len(lines))]
        # il resto del documento è intatto: le altre routine hanno gli stessi byte
        d2 = Document(new)
        for other in doc.routines:
            if other.key != r.key:
                assert d2.routine(other.key).sha256 == other.sha256
        assert new[:3] == doc.data[:3]
