"""Rilevamento delle modifiche al file con debounce (logica pura, senza Qt).

Il chiamante osserva periodicamente lo stato del file (mtime + dimensione) e
passa il risultato a `observe`. Un cambiamento diventa READY solo quando lo
stato resta identico per `debounce` secondi: così non si legge un file mentre
un altro processo lo sta ancora scrivendo. Se poi la lettura fallisce comunque
(file parziale), `retry` rimanda il tentativo successivo.

La parte Qt (QFileSystemWatcher + timer) è in ui/file_watcher.py.
"""

from __future__ import annotations

from l5x.fileio import FileStamp

IDLE = "idle"  # il file corrisponde all'ultima versione caricata
PENDING = "pending"  # il file è cambiato ma non è ancora stabile
READY = "ready"  # il file è cambiato ed è stabile: va riletto

_MISSING = object()


class StableChangeDetector:
    def __init__(self, debounce: float = 0.4):
        self.debounce = debounce
        self.loaded: FileStamp | None = None
        self._pending = None
        self._since = 0.0

    def mark_loaded(self, stamp: FileStamp | None) -> None:
        self.loaded = stamp
        self._pending = None

    @property
    def pending(self) -> bool:
        return self._pending is not None

    def observe(self, stamp: FileStamp | None, now: float) -> str:
        if stamp is not None and stamp == self.loaded:
            self._pending = None
            return IDLE
        key = _MISSING if stamp is None else stamp
        if key != self._pending:
            self._pending = key
            self._since = now
            return PENDING
        if key is _MISSING:
            return PENDING  # file momentaneamente assente (sostituzione atomica in corso)
        return READY if now - self._since >= self.debounce else PENDING

    def retry(self, now: float, delay: float = 1.0) -> None:
        """Dopo una lettura fallita: il prossimo READY arriva tra `delay` secondi."""
        self._since = now + max(0.0, delay - self.debounce)
