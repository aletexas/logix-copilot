"""Accesso al file su disco: lettura senza blocchi, scrittura sicura, backup.

Regole:
* il file viene letto tutto in memoria e l'handle chiuso subito; su Windows lo si
  apre con FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, quindi anche
  durante la lettura (pochi millisecondi) gli altri processi possono scrivere,
  rinominare o sostituire il file;
* nessun lock file e nessun handle tenuto aperto tra un'operazione e l'altra;
* la scrittura passa da un file temporaneo nella stessa cartella, verificato e poi
  sostituito all'originale (ReplaceFileW su Windows conserva ACL, attributi e
  data di creazione; altrimenti os.replace), con nuovi tentativi se il file è
  momentaneamente occupato.
"""

from __future__ import annotations

import os
import re
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from i18n import tr

from .errors import ExternalChangeError, L5XError, SaveError

_IS_WIN = sys.platform == "win32"

if _IS_WIN:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CreateFileW = _k32.CreateFileW
    _CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                             wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _CreateFileW.restype = wintypes.HANDLE
    _CloseHandle = _k32.CloseHandle
    _CloseHandle.argtypes = [wintypes.HANDLE]
    _ReplaceFileW = _k32.ReplaceFileW
    _ReplaceFileW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                              wintypes.LPVOID, wintypes.LPVOID]
    _ReplaceFileW.restype = wintypes.BOOL
    _INVALID_HANDLE = ctypes.c_void_p(-1).value

_GENERIC_READ = 0x80000000
_SHARE_ALL = 0x1 | 0x2 | 0x4
_OPEN_EXISTING = 3
_FLAGS = 0x80 | 0x08000000  # FILE_ATTRIBUTE_NORMAL | FILE_FLAG_SEQUENTIAL_SCAN
_REPLACEFILE_IGNORE_MERGE_ERRORS = 0x2
_REPLACEFILE_IGNORE_ACL_ERRORS = 0x4

# Errori Win32 per cui ha senso riprovare (file occupato da un altro processo).
_RETRY_WINERR = {5, 32, 33, 1175, 1176}
# ReplaceFileW non supportato dal file system (alcune share di rete): si usa os.replace.
_FALLBACK_WINERR = {1, 50, 87}

BACKUP_DIR = ".logix_copilot_backup"


@dataclass(frozen=True)
class FileStamp:
    mtime_ns: int
    size: int


def stamp(path: str) -> FileStamp | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return FileStamp(st.st_mtime_ns, st.st_size)


def _open_shared(path: str):
    if not _IS_WIN:
        return open(path, "rb")
    h = _CreateFileW(os.path.abspath(path), _GENERIC_READ, _SHARE_ALL, None, _OPEN_EXISTING, _FLAGS, None)
    if h is None or h == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
    except OSError:
        _CloseHandle(h)
        raise
    return os.fdopen(fd, "rb")


def read_bytes(path: str, timeout: float = 2.0) -> bytes:
    """Legge tutto il file e chiude subito l'handle. Riprova se il file è occupato."""
    deadline = time.monotonic() + timeout
    delay = 0.02
    while True:
        try:
            with _open_shared(path) as f:
                return f.read()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.25)


def _replace_once(tmp: str, path: str) -> None:
    if not _IS_WIN or not os.path.exists(path):
        os.replace(tmp, path)
        return
    if _ReplaceFileW(path, tmp, None, _REPLACEFILE_IGNORE_MERGE_ERRORS | _REPLACEFILE_IGNORE_ACL_ERRORS,
                     None, None):
        return
    err = ctypes.get_last_error()
    if err == 1176 and not os.path.exists(path):
        # ERROR_UNABLE_TO_MOVE_REPLACEMENT: l'originale è già stato rimosso.
        os.replace(tmp, path)
        return
    if err in _FALLBACK_WINERR:
        os.replace(tmp, path)
        return
    raise ctypes.WinError(err)


def _replace_with_retry(tmp: str, path: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    delay = 0.05
    while True:
        try:
            _replace_once(tmp, path)
            return
        except OSError as e:
            busy = isinstance(e, PermissionError) or getattr(e, "winerror", None) in _RETRY_WINERR
            if not busy:
                raise
            if time.monotonic() >= deadline:
                raise SaveError(tr("Il file è occupato da un altro processo: {path}", path=path)) from e
            time.sleep(delay)
            delay = min(delay * 2, 0.5)


def temp_path_for(path: str) -> str:
    d, b = os.path.split(os.path.abspath(path))
    return os.path.join(d, f".{b}.{uuid.uuid4().hex[:8]}.l5xc-tmp")


def safe_write(path: str, data: bytes, *, verify: Callable[[bytes], object] | None = None,
               precondition: Callable[[], None] | None = None, timeout: float = 5.0) -> None:
    """Scrive `data` al posto di `path` in modo atomico.

    verify(bytes) viene chiamata sul contenuto riletto dal file temporaneo e deve
    sollevare un'eccezione se non è valido. precondition() viene chiamata subito
    prima della sostituzione (es. per controllare che il file non sia cambiato).
    """
    path = os.path.abspath(path)
    tmp = temp_path_for(path)
    try:
        with open(tmp, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        written = read_bytes(tmp)
        if written != data:
            raise SaveError(tr("Verifica fallita: il file temporaneo non corrisponde ai dati"))
        if verify is not None:
            verify(written)
        if precondition is not None:
            precondition()
        _replace_with_retry(tmp, path, timeout)
    except (SaveError, ExternalChangeError):
        raise
    except L5XError as e:
        raise SaveError(tr("Il file generato non è valido, salvataggio annullato: {err}", err=e)) from e
    except OSError as e:
        raise SaveError(tr("Impossibile scrivere {path}: {err}", path=path, err=e)) from e
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def make_backup(path: str, keep: int = 10, data: bytes | None = None) -> str:
    """Copia il file in .logix_copilot_backup/<nome>_<data_ora><ext>, tenendo le ultime `keep` copie."""
    path = os.path.abspath(path)
    d, b = os.path.split(path)
    stem, ext = os.path.splitext(b)
    bdir = os.path.join(d, BACKUP_DIR)
    os.makedirs(bdir, exist_ok=True)
    if data is None:
        data = read_bytes(path)
    now = datetime.now()
    stamp_s = now.strftime("%Y%m%d_%H%M%S_") + f"{now.microsecond // 1000:03d}"
    target = os.path.join(bdir, f"{stem}_{stamp_s}{ext}")
    k = 1
    while os.path.exists(target):
        target = os.path.join(bdir, f"{stem}_{stamp_s}_{k}{ext}")
        k += 1
    with open(target, "xb") as f:
        f.write(data)
    pat = re.compile(re.escape(stem) + r"_\d{8}_\d{6}_\d{3}(?:_\d+)?" + re.escape(ext) + "$", re.I)

    def age(n: str):
        try:
            return (os.stat(os.path.join(bdir, n)).st_mtime_ns, n)
        except OSError:
            return (0, n)

    ours = sorted((n for n in os.listdir(bdir) if pat.match(n)), key=age)
    for old in ours[:-keep] if keep > 0 else []:
        try:
            os.remove(os.path.join(bdir, old))
        except OSError:
            pass
    return target
