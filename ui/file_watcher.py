"""Sorveglianza del file su disco: QFileSystemWatcher + polling di sicurezza + debounce.

Molti programmi salvano sostituendo il file (scrittura su temporaneo + rename):
su Windows QFileSystemWatcher in quel caso perde il percorso. Per questo:
* si sorveglia anche la cartella, e dopo ogni evento il file viene ri-registrato;
* un polling ogni secondo (mtime + dimensione) copre gli eventi persi;
* il segnale `changed` parte solo quando il file è stabile da ~400 ms.
Nessun handle resta aperto sul file: si legge solo lo stato con os.stat.
"""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from l5x.fileio import FileStamp, stamp
from sync.watcher import PENDING, READY, StableChangeDetector


class FileWatcher(QObject):
    changed = Signal()  # il file è cambiato ed è stabile: va riletto

    def __init__(self, parent=None, debounce: float = 0.4, poll_ms: int = 1000):
        super().__init__(parent)
        self.path: str | None = None
        self.det = StableChangeDetector(debounce)
        self._fired = False
        self._fsw = QFileSystemWatcher(self)
        self._fsw.fileChanged.connect(self._poke)
        self._fsw.directoryChanged.connect(self._poke)
        self._poll = QTimer(self)
        self._poll.setInterval(poll_ms)
        self._poll.timeout.connect(self._check)
        self._fast = QTimer(self)
        self._fast.setSingleShot(True)
        self._fast.setInterval(100)
        self._fast.timeout.connect(self._check)

    def watch(self, path: str, loaded: FileStamp | None) -> None:
        self.stop()
        self.path = os.path.abspath(path)
        self.det.mark_loaded(loaded)
        self._fired = False
        self._ensure_watched()
        self._poll.start()

    def stop(self) -> None:
        self._poll.stop()
        self._fast.stop()
        paths = self._fsw.files() + self._fsw.directories()
        if paths:
            self._fsw.removePaths(paths)
        self.path = None

    def mark_loaded(self, st: FileStamp | None) -> None:
        self.det.mark_loaded(st)
        self._fired = False

    def load_failed(self, retry_after: float = 1.0) -> None:
        self.det.retry(time.monotonic(), retry_after)
        self._fired = False
        self._fast.start()

    def _ensure_watched(self) -> None:
        if not self.path:
            return
        d = os.path.dirname(self.path)
        if d and d not in self._fsw.directories() and os.path.isdir(d):
            self._fsw.addPath(d)
        if self.path not in self._fsw.files() and os.path.exists(self.path):
            self._fsw.addPath(self.path)

    def _poke(self, *_):
        self._ensure_watched()
        self._fast.start()

    def _check(self) -> None:
        if not self.path:
            return
        self._ensure_watched()
        r = self.det.observe(stamp(self.path), time.monotonic())
        if r == READY:
            if not self._fired:
                self._fired = True
                self.changed.emit()
        elif r == PENDING:
            self._fast.start()
