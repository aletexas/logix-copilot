"""Round-trip su disco, file non bloccato, merge, conflitti, scrittura sicura, backup."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time

import pytest

from conftest import ALL_FILES, file_id, load, write_external
from l5x.document import Document, RoutineKey
from l5x.edit import RungData, current_rungs
from l5x.errors import L5XParseError, SaveError
from l5x.fileio import BACKUP_DIR, _open_shared, make_backup, read_bytes, safe_write
from sync.session import SaveStatus, Session

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")
AUX = RoutineKey("Program", "Ausiliari", "Main")
SEQ = RoutineKey("Program", "MainProgram", "Sequenza")


def _run(code: str, *args, timeout=30) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code), *args],
                          capture_output=True, text=True, timeout=timeout)


def _hold_open(path: str, seconds: float) -> subprocess.Popen:
    """Un altro processo apre il file *senza* condivisione in cancellazione e lo tiene aperto."""
    p = subprocess.Popen([sys.executable, "-c", textwrap.dedent("""
        import sys, time
        f = open(sys.argv[1], "rb")
        print("open", flush=True)
        time.sleep(float(sys.argv[2]))
        f.close()
    """), path, str(seconds)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "open"
    return p


# ------------------------------------------------------------------ round-trip

@pytest.mark.parametrize("path", ALL_FILES, ids=file_id)
def test_roundtrip_identical_and_no_write(tmp_path, path):
    dst = tmp_path / path.name
    dst.write_bytes(path.read_bytes())
    os.utime(dst, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
    s = Session(str(dst))
    doc = s.load()
    assert doc.data == path.read_bytes()
    # nessuna modifica -> nessuna scrittura
    assert s.save().status is SaveStatus.NOTHING
    # modifica annullata -> ancora nessuna scrittura
    r = next((r for r in doc.routines if r.type == "RLL" and r.read_only_reason is None and r.rungs), None)
    if r is not None:
        rungs = current_rungs(r)
        rungs[0] = RungData("XIC(Cambio)OTE(Prova);")
        s.set_rungs(r.key, rungs)
        assert s.has_changes
        s.set_rungs(r.key, current_rungs(r))
        assert not s.has_changes
        assert s.save().status is SaveStatus.NOTHING
    assert dst.stat().st_mtime_ns == 1_600_000_000_000_000_000
    assert dst.read_bytes() == path.read_bytes()
    assert not (tmp_path / BACKUP_DIR).exists()


# ------------------------------------------------------------------ file non bloccato

def test_file_not_locked_while_loaded(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    res = _run("""
        import os, sys
        p = sys.argv[1]
        with open(p, "r+b") as f:
            d = f.read(); f.seek(0); f.write(d.replace(b"Lampada", b"Lampadx")); f.truncate()
        os.rename(p, p + ".ren")
        os.rename(p + ".ren", p)
        os.replace(p, p + ".x"); os.replace(p + ".x", p)
        print("ok")
    """, path)
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "ok"
    assert s.disk_changed()
    assert b"Lampadx" in s.load().data
    assert not [n for n in os.listdir(os.path.dirname(path)) if n != os.path.basename(path)], "file estranei creati"


def test_shared_read_handle_allows_rename(tmp_l5x):
    """Anche durante la lettura (handle aperto) un altro processo può rinominare il file."""
    path = tmp_l5x("controller_full.L5X")
    with _open_shared(path) as f:
        f.read(10)
        res = _run("import os,sys; p=sys.argv[1]; os.rename(p, p+'.r'); os.rename(p+'.r', p); print('ok')", path)
        assert res.returncode == 0, res.stderr


# ------------------------------------------------------------------ merge

def _mod_aux(s: Session) -> None:
    rungs = s.rungs_of(AUX)
    rungs[0] = RungData("XIC(Motor)XIO(Stop)OTE(Lampada);")
    s.set_rungs(AUX, rungs)


def _external_edit_main(path: str, old=b"GRT(Livello,Setpoint)", new=b"GEQ(Livello,Setpoint)") -> None:
    data = read_bytes(path)
    assert old in data
    write_external(path, data.replace(old, new))


def test_merge_external_A_local_B(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    _mod_aux(s)
    _external_edit_main(path)
    res = s.save()
    assert res.status is SaveStatus.SAVED
    d = Document(read_bytes(path))
    assert d.routine(MAIN).rungs[2].text.startswith("GEQ(")
    assert d.routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"
    assert not s.has_changes and s.doc.sha256 == d.sha256
    assert res.backup_path and os.path.exists(res.backup_path)
    assert read_bytes(res.backup_path) != d.data  # il backup è la versione prima del salvataggio
    assert not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".l5xc-tmp")]


def test_conflict_same_routine(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    rungs = s.rungs_of(MAIN)
    rungs[1] = RungData("XIC(Start)OTE(Lampada);")
    s.set_rungs(MAIN, rungs)
    _mod_aux(s)
    _external_edit_main(path)
    disk_before = read_bytes(path)

    res = s.save()
    assert res.status is SaveStatus.CONFLICTS
    assert [c.key for c in res.conflicts] == [MAIN] and res.conflicts[0].resolvable
    assert read_bytes(path) == disk_before  # niente scritto

    # "Usa quella su disco": la mia modifica a MAIN si perde, quella ad AUX no
    res = s.save({MAIN: "disk"})
    assert res.status is SaveStatus.SAVED
    d = Document(read_bytes(path))
    assert d.routine(MAIN).rungs[2].text.startswith("GEQ(")
    assert d.routine(MAIN).rungs[1].text.startswith("XIC(Start)XIO(Stop)")
    assert d.routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"


def test_conflict_keep_mine(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    rungs = s.rungs_of(MAIN)
    rungs[1] = RungData("XIC(Start)OTE(Lampada);")
    s.set_rungs(MAIN, rungs)
    _external_edit_main(path)
    assert s.save().status is SaveStatus.CONFLICTS
    res = s.save({MAIN: "mine"})
    assert res.status is SaveStatus.SAVED
    d = Document(read_bytes(path))
    assert [g.text for g in d.routine(MAIN).rungs] == [g.text for g in rungs]


def test_conflict_routine_deleted_on_disk(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    _mod_aux(s)
    data = read_bytes(path)
    write_external(path, data.replace(b'<Routine Name="Main" Type="RLL">', b'<Routine Name="Main2" Type="RLL">'))
    res = s.save()
    assert res.status is SaveStatus.CONFLICTS and res.conflicts[0].reason == "missing"
    assert not res.conflicts[0].resolvable


def test_st_merge_and_save(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    lines = s.lines_of(SEQ)
    lines.insert(1, "// riga aggiunta")
    s.set_lines(SEQ, lines)
    _external_edit_main(path)
    assert s.save().status is SaveStatus.SAVED
    d = Document(read_bytes(path))
    assert d.routine(SEQ).lines == lines
    assert d.routine(MAIN).rungs[2].text.startswith("GEQ(")


def test_external_change_after_save_keeps_edits_on_reload(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    _mod_aux(s)
    _external_edit_main(path)
    assert s.disk_changed()
    s.reload(keep_edits=True)  # "Mantieni le mie"
    assert s.has_changes
    assert s.save().status is SaveStatus.SAVED
    d = Document(read_bytes(path))
    assert d.routine(AUX).rungs[0].text == "XIC(Motor)XIO(Stop)OTE(Lampada);"


# ------------------------------------------------------------------ file troncato / malformato

def test_truncated_file_on_disk_keeps_previous_doc(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    doc = s.load()
    data = read_bytes(path)
    write_external(path, data[: len(data) // 2])
    with pytest.raises(L5XParseError):
        s.reload(keep_edits=True)
    assert s.doc is doc  # la vista corrente resta valida
    _mod_aux(s)
    with pytest.raises(SaveError):
        s.save()  # il file su disco non è leggibile: non si sovrascrive
    assert read_bytes(path) == data[: len(data) // 2]
    assert s.has_changes  # le modifiche in memoria non vanno perse
    write_external(path, data)
    assert s.save().status is SaveStatus.SAVED


# ------------------------------------------------------------------ scrittura sicura

def test_safe_write_retries_while_file_busy(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    new = read_bytes(path).replace(b"Lampada", b"Lampadx")
    holder = _hold_open(path, 1.0)
    t0 = time.monotonic()
    try:
        safe_write(path, new, timeout=10)
    finally:
        holder.wait(10)
    assert read_bytes(path) == new
    if sys.platform == "win32":
        assert time.monotonic() - t0 >= 0.5  # ha davvero atteso il rilascio


@pytest.mark.skipif(sys.platform != "win32", reason="blocco dei file specifico di Windows")
def test_safe_write_gives_up_and_keeps_original(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    orig = read_bytes(path)
    holder = _hold_open(path, 4.0)
    try:
        with pytest.raises(SaveError):
            safe_write(path, orig + b"<!-- x -->", timeout=0.5)
    finally:
        holder.kill()
        holder.wait(10)
    assert read_bytes(path) == orig
    assert not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".l5xc-tmp")]


def test_safe_write_verify_failure_aborts(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    orig = read_bytes(path)
    with pytest.raises(SaveError):
        safe_write(path, orig[:100], verify=lambda b: Document(b))
    assert read_bytes(path) == orig


@pytest.mark.skipif(sys.platform != "win32", reason="ReplaceFileW solo su Windows")
def test_safe_write_preserves_creation_time(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    created = os.stat(path).st_birthtime
    time.sleep(0.05)
    safe_write(path, read_bytes(path) + b"\r\n")
    assert os.stat(path).st_birthtime == created


def test_backup_rotation(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    made = [make_backup(path, keep=3) for _ in range(5)]
    bdir = os.path.join(os.path.dirname(path), BACKUP_DIR)
    left = sorted(os.listdir(bdir))
    assert len(left) == 3
    assert [os.path.basename(m) for m in made[-3:]] == left
    assert read_bytes(os.path.join(bdir, left[0])) == read_bytes(path)


def test_backup_only_on_first_save(tmp_l5x):
    path = tmp_l5x("controller_full.L5X")
    s = Session(path)
    s.load()
    _mod_aux(s)
    assert s.save().backup_path
    rungs = s.rungs_of(AUX)
    rungs[1] = RungData("XIC(a)OTE(b);")
    s.set_rungs(AUX, rungs)
    res = s.save()
    assert res.status is SaveStatus.SAVED and res.backup_path is None
    assert len(os.listdir(os.path.join(os.path.dirname(path), BACKUP_DIR))) == 1
