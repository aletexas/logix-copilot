"""Prepara le informazioni di versione per la build dell'EXE.

    python tools\\make_version_info.py <file_versione_pyinstaller>

Scrive:
- _build_info.py nella radice del progetto (data della build e commit, letti da version.py
  e incorporati nell'EXE);
- il file di versione per PyInstaller (--version-file), così la versione compare anche in
  Proprietà → Dettagli dell'EXE.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from version import VERSION  # noqa: E402

BUILD_INFO = os.path.join(ROOT, "_build_info.py")


def git_commit() -> str:
    """Hash breve del commit corrente, con "+modifiche" se ci sono file versionati non committati."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True,
                              timeout=10).stdout.strip()
    try:
        commit = git("rev-parse", "--short", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.SubprocessError):
        return ""
    return f"{commit}+modifiche" if dirty else commit


def version_tuple(v: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in v.split(".")]
    return tuple((parts + [0, 0, 0, 0])[:4])  # type: ignore[return-value]


def pyinstaller_version_file(version: str, commit: str) -> str:
    t = version_tuple(version)
    product = f"{version} ({commit})" if commit else version
    strings = {
        "FileDescription": "Logix Copilot",
        "FileVersion": version,
        "InternalName": "Logix_Copilot",
        "OriginalFilename": "Logix_Copilot.exe",
        "ProductName": "Logix Copilot",
        "ProductVersion": product,
    }
    table = ",\n          ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    return f"""# Generato da tools/make_version_info.py: non modificare a mano.
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={t},
    prodvers={t},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('041004B0', [
          {table}
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [0x0410, 1200])])
  ]
)
"""


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    commit = git_commit()
    date = datetime.now().strftime("%d/%m/%Y %H:%M")
    with open(BUILD_INFO, "w", encoding="utf-8") as f:
        f.write("# Generato da tools/make_version_info.py durante la build: non versionato.\n")
        f.write(f"BUILD_DATE = {date!r}\nCOMMIT = {commit!r}\n")
    out = argv[1]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(pyinstaller_version_file(VERSION, commit))
    print(f"Versione {VERSION}, build {date}, commit {commit or '(sconosciuto)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
