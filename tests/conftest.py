from __future__ import annotations

import difflib
import os
import shutil
from pathlib import Path

import pytest

# I test della GUI girano senza finestre visibili.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

try:  # il pannello del terminale usa QtWebEngine: l'attributo va messo prima di creare QApplication
    from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
except ImportError:  # pragma: no cover
    pass

from l5x.document import Document  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
# File reali di Studio 5000 (non versionati): se presenti, i test li usano in più.
REAL_DIR = ROOT / "File_Esempio_L5X"

FIXTURE_FILES = sorted(FIXTURES.glob("*.L5X"))
REAL_FILES = sorted(REAL_DIR.glob("*.L5X")) if REAL_DIR.is_dir() else []
ALL_FILES = FIXTURE_FILES + REAL_FILES


def file_id(p: Path) -> str:
    return ("real:" if p.parent == REAL_DIR else "") + p.stem


def load(name: str) -> Document:
    p = FIXTURES / name
    return Document(p.read_bytes(), str(p))


@pytest.fixture
def tmp_l5x(tmp_path):
    """Copia un fixture in una cartella temporanea e ne restituisce il percorso."""

    def make(name: str) -> str:
        dst = tmp_path / name
        shutil.copyfile(FIXTURES / name, dst)
        return str(dst)

    return make


def changed_lines(a: bytes, b: bytes) -> tuple[list[bytes], list[bytes]]:
    """Righe rimosse e aggiunte tra due versioni del file (diff riga per riga)."""
    la, lb = a.split(b"\n"), b.split(b"\n")
    removed, added = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += la[i1:i2]
        if tag in ("replace", "insert"):
            added += lb[j1:j2]
    return removed, added


def write_external(path: str, data: bytes) -> None:
    """Simula un altro processo (es. Claude Code) che riscrive il file."""
    with open(path, "wb") as f:
        f.write(data)
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
