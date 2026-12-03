"""Eccezioni del modello L5X (nessuna dipendenza da Qt)."""

from __future__ import annotations

from i18n import tr


class L5XError(Exception):
    """Errore generico relativo a un file L5X."""


class L5XParseError(L5XError):
    """Il file non è XML valido (troncato, malformato o in corso di scrittura)."""

    def __init__(self, message: str, line: int | None = None, column: int | None = None):
        self.message = message
        self.line = line
        self.column = column
        where = tr(" (riga {line}, colonna {column})", line=line, column=column) if line else ""
        super().__init__(f"{message}{where}")


class XmlIndexError(L5XError):
    """L'indice a livello di byte non è coerente con il documento."""


class ReadOnlyError(L5XError):
    """Si è tentato di modificare un elemento in sola lettura."""


class SaveError(L5XError):
    """Il salvataggio non è riuscito; le modifiche in memoria restano intatte."""


class SaveBlockedError(SaveError):
    """Il salvataggio non può riuscire finché il file su disco resta com'è (es. versione non supportata)."""


class ExternalChangeError(L5XError):
    """Il file su disco è cambiato durante il salvataggio."""
