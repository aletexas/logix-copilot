"""Traduzione dell'interfaccia.

I testi nel codice sono in italiano (lingua di partenza) e passano da `tr()`:

    tr("Salva")                              -> "Save" con la lingua inglese
    tr("Rung {n} di {tot}", n=3, tot=10)     -> "Rung 3 of 10"

I segnaposto `{nome}` vengono sostituiti solo se si passano argomenti, quindi un testo senza
argomenti può contenere graffe letterali. I testi definiti a livello di modulo e tradotti più
tardi (es. in un dizionario) si segnano con `N_()`, che non traduce: serve solo a farli trovare
al test che controlla il catalogo (tests/test_i18n.py). Se lo stesso testo italiano va
tradotto in modi diversi si usa `trc("contesto", "testo")` (chiave "contestotesto").

Le traduzioni inglesi sono nei moduli `i18n/en_*.py` (dizionario `EN`: italiano -> inglese).
La lingua si sceglie all'avvio (impostazione "language"); cambiarla richiede il riavvio.
"""

from __future__ import annotations

import importlib

DEFAULT_LANGUAGE = "it"
LANGUAGES = {"it": "Italiano", "en": "English"}
# moduli con il catalogo inglese, uno per area dell'app
_EN_MODULES = ("en_main", "en_ladder", "en_claude", "en_tags", "en_model", "en_tour")

_lang = DEFAULT_LANGUAGE
_catalog: dict[str, str] = {}


def english_catalog() -> dict[str, str]:
    """Tutte le traduzioni inglesi (italiano -> inglese)."""
    out: dict[str, str] = {}
    for name in _EN_MODULES:
        try:
            mod = importlib.import_module(f"{__name__}.{name}")
        except ModuleNotFoundError:
            continue
        out.update(getattr(mod, "EN", {}))
    return out


def set_language(code: str) -> str:
    """Imposta la lingua dell'interfaccia ("it" o "en"); un codice sconosciuto vale italiano."""
    global _lang, _catalog
    _lang = code if code in LANGUAGES else DEFAULT_LANGUAGE
    _catalog = english_catalog() if _lang == "en" else {}
    return _lang


def language() -> str:
    return _lang


def tr(text: str, **kwargs) -> str:
    """Il testo nella lingua corrente; con argomenti riempie i segnaposto `{nome}`."""
    out = _catalog.get(text, text) if _catalog else text
    return out.format(**kwargs) if kwargs else out


def trc(context: str, text: str, **kwargs) -> str:
    """Come tr() per un testo che in inglese cambia secondo il contesto (es. "Annulla": Undo/Cancel).

    Nel catalogo la chiave è "contestotesto"; in italiano resta il testo.
    """
    out = _catalog.get(f"{context}{text}", text) if _catalog else text
    return out.format(**kwargs) if kwargs else out


def N_(text: str) -> str:
    """Segna un testo da tradurre più tardi con `tr()`; restituisce il testo invariato."""
    return text


def system_language() -> str:
    """Lingua del sistema se è tra quelle disponibili, altrimenti inglese."""
    try:
        from PySide6.QtCore import QLocale
        code = QLocale.system().name().split("_")[0]
    except Exception:  # pragma: no cover
        return DEFAULT_LANGUAGE
    return code if code in LANGUAGES else "en"


def saved_language(settings=None) -> str:
    """Lingua salvata nelle impostazioni; al primo avvio quella del sistema."""
    if settings is None:
        from PySide6.QtCore import QSettings

        from appinfo import APP_NAME, ORG_NAME
        settings = QSettings(ORG_NAME, APP_NAME)
    code = settings.value("language", "") or ""
    return code if code in LANGUAGES else system_language()


def load_saved_language() -> str:
    """Da chiamare all'avvio prima di importare la GUI (i testi a livello di modulo usano già tr())."""
    return set_language(saved_language())


def install_qt_translator(app) -> None:
    """Traduzioni di Qt per i testi standard (pulsanti Sì/No, menu contestuali...)."""
    try:
        from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
        t = QTranslator(app)
        path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if t.load(QLocale(_lang), "qtbase", "_", path):
            app.installTranslator(t)
            app._qt_translator = t  # resta vivo quanto l'app
    except Exception:  # pragma: no cover
        pass
