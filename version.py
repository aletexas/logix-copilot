"""Versione di Logix Copilot.

Prima di distribuire una nuova build ai colleghi aumentare VERSION:
- terzo numero (1.0.1) per correzioni,
- secondo numero (1.1.0) per funzioni nuove,
- primo numero (2.0.0) per cambiamenti grossi.

Data della build e commit vengono scritti da build.bat in _build_info.py (non versionato),
che finisce dentro l'EXE; avviando da sorgente quel file non c'è.
"""

from __future__ import annotations

from i18n import tr

VERSION = "2.3.0"


def build_info() -> tuple[str, str] | None:
    """(data della build, commit) se l'app è stata creata con build.bat, altrimenti None."""
    try:
        from _build_info import BUILD_DATE, COMMIT  # type: ignore[import-not-found]
    except ImportError:
        return None
    return BUILD_DATE, COMMIT


def version_label() -> str:
    """Testo da mostrare all'utente, es. "1.0.0 (build 07/11/2026, e53bb0c)"."""
    info = build_info()
    if info is None:
        return tr("{version} (da sorgente)", version=VERSION)
    date, commit = info
    return f"{VERSION} (build {date}, {commit})" if commit else f"{VERSION} (build {date})"
