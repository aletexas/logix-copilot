"""Lettura e analisi del file in un thread separato, per non bloccare l'interfaccia."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from l5x.document import Document
from l5x.fileio import read_bytes, stamp


class _Signals(QObject):
    done = Signal(object, object, int)  # Document, FileStamp, token
    failed = Signal(str, int)


class _Task(QRunnable):
    def __init__(self, path: str, token: int, sig: _Signals):
        super().__init__()
        self.path, self.token, self.sig = path, token, sig

    def run(self) -> None:
        try:
            # lo stato si legge *prima* dei dati: se il file cambia durante la lettura,
            # il watcher vedrà uno stato diverso e lo rileggerà di nuovo.
            st = stamp(self.path)
            doc = Document(read_bytes(self.path), self.path)
            self.sig.done.emit(doc, st, self.token)
        except Exception as e:  # noqa: BLE001 - qualsiasi errore va mostrato, mai un crash
            self.sig.failed.emit(str(e) or e.__class__.__name__, self.token)


class DocumentLoader(QObject):
    loaded = Signal(object, object)  # Document, FileStamp
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sig = _Signals()
        self._sig.done.connect(self._on_done)
        self._sig.failed.connect(self._on_failed)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._token = 0
        self._busy = False
        self._again: str | None = None
        self.path: str | None = None

    @property
    def busy(self) -> bool:
        return self._busy

    def load(self, path: str) -> None:
        self.path = path
        if self._busy:
            self._again = path  # un caricamento alla volta: si ripete appena finito
            return
        self._busy = True
        self._token += 1
        self._pool.start(_Task(path, self._token, self._sig))

    def cancel(self) -> None:
        self._token += 1
        self._again = None

    def _finish(self) -> bool:
        self._busy = False
        if self._again:
            p, self._again = self._again, None
            self.load(p)
            return False
        return True

    def _on_done(self, doc, st, token: int) -> None:
        current = token == self._token
        if self._finish() and current:
            self.loaded.emit(doc, st)

    def _on_failed(self, msg: str, token: int) -> None:
        current = token == self._token
        if self._finish() and current:
            self.failed.emit(msg)

    def wait(self, ms: int = 10000) -> bool:
        return self._pool.waitForDone(ms)
