"""Traduzione dell'interfaccia: catalogo inglese completo e coerente, menu della lingua."""

from __future__ import annotations

import ast
import string
from pathlib import Path

import pytest

import i18n
from i18n import N_, english_catalog, set_language, tr

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("ui", "l5x", "sync", "mcp_link")
SOURCE_FILES = ("main.py", "version.py", "appinfo.py")


def source_files() -> list[Path]:
    out = [ROOT / f for f in SOURCE_FILES]
    for d in SOURCE_DIRS:
        out += sorted((ROOT / d).rglob("*.py"))
    return out


def tr_calls(path: Path):
    """(riga, nome funzione, nodo del primo argomento, nomi degli argomenti con nome) di ogni tr()/N_()."""
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("tr", "trc", "N_"):
            kw = {k.arg for k in node.keywords if k.arg}
            if node.func.id == "trc":
                if len(node.args) >= 2:
                    ctx, text = node.args[0], node.args[1]
                    if (isinstance(ctx, ast.Constant) and isinstance(text, ast.Constant)
                            and isinstance(text.value, str)):
                        yield node.lineno, "trc", ast.Constant(f"{ctx.value}{text.value}"), kw
                    else:
                        yield node.lineno, "trc", text, kw
            elif node.args:
                yield node.lineno, node.func.id, node.args[0], kw


def fields(text: str) -> set[str] | None:
    """Segnaposto `{nome}` del testo; None se il testo non è un formato valido (graffe letterali)."""
    try:
        return {f for _, f, _, _ in string.Formatter().parse(text) if f is not None}
    except ValueError:
        return None


def collect():
    keys: dict[str, list[str]] = {}
    problems: list[str] = []
    for p in source_files():
        rel = p.relative_to(ROOT).as_posix()
        for line, fn, arg, kw in tr_calls(p):
            where = f"{rel}:{line}"
            if isinstance(arg, ast.JoinedStr):
                problems.append(f"{where}: f-string dentro {fn}() (usare tr('... {{x}}', x=...))")
            elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                keys.setdefault(arg.value, []).append(where)
                if kw:
                    f = fields(arg.value)
                    if f is not None and f != kw:
                        problems.append(f"{where}: argomenti {sorted(kw)} diversi dai segnaposto {sorted(f)}")
    return keys, problems


def test_no_fstrings_and_matching_arguments():
    _, problems = collect()
    assert not problems, "\n".join(problems)


def test_every_text_has_english_translation():
    keys, _ = collect()
    cat = english_catalog()
    missing = [f"{w[0]}: {k!r}" for k, w in sorted(keys.items(), key=lambda kv: kv[1][0]) if k not in cat]
    assert not missing, f"{len(missing)} testi senza traduzione:\n" + "\n".join(missing)


def test_translations_keep_placeholders():
    bad = []
    for k, v in english_catalog().items():
        if not v.strip():
            bad.append(f"vuota: {k!r}")
        elif fields(k) != fields(v):
            bad.append(f"segnaposto diversi: {k!r} -> {v!r}")
    assert not bad, "\n".join(bad)


def test_no_unused_or_conflicting_translations():
    keys, _ = collect()
    unused = [k for k in english_catalog() if k not in keys]
    assert not unused, "Traduzioni non usate:\n" + "\n".join(map(repr, unused))
    seen: dict[str, tuple[str, str]] = {}
    clash = []
    for name in i18n._EN_MODULES:
        mod = __import__(f"i18n.{name}", fromlist=["EN"])
        for k, v in mod.EN.items():
            if k in seen and seen[k][1] != v:
                clash.append(f"{k!r}: {seen[k][0]}={seen[k][1]!r}, {name}={v!r}")
            seen[k] = (name, v)
    assert not clash, "Traduzioni diverse per lo stesso testo:\n" + "\n".join(clash)


def test_tr_switches_language_and_fills_placeholders():
    try:
        set_language("en")
        assert tr("Lingua / Language") == "Language / Lingua"
        assert tr("testo sconosciuto {x}", x=1) == "testo sconosciuto 1"
        assert tr("{a} graffe {b}") == "{a} graffe {b}"  # senza argomenti nessuna sostituzione
        assert N_("Salva") == "Salva"
        assert i18n.trc("zz", "Annulla") == "Annulla"  # contesto non in catalogo: testo invariato
        set_language("it")
        assert tr("Lingua / Language") == "Lingua / Language"
        assert set_language("xx") == "it"
    finally:
        set_language("it")


def test_saved_language_defaults_to_system(monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(i18n, "system_language", lambda: "en")
    assert i18n.saved_language(s) == "en"
    s.setValue("language", "it")
    assert i18n.saved_language(s) == "it"
    s.setValue("language", "zz")
    assert i18n.saved_language(s) == "en"


@pytest.fixture
def window(qapp_settings):
    from ui.main_window import MainWindow
    w = MainWindow(qapp_settings)
    yield w
    w.close()


@pytest.fixture
def qapp_settings(tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def test_language_menu_saves_choice_and_restarts(window):
    calls = []
    window.confirm_restart = lambda: True
    window.restarter = lambda prog, args: calls.append((prog, args))
    assert set(window.lang_actions) == {"it", "en"}
    assert window.lang_actions["it"].isChecked()
    window.lang_actions["en"].trigger()
    assert window.settings.value("language") == "en"
    assert window.lang_actions["en"].isChecked() and not window.lang_actions["it"].isChecked()
    assert len(calls) == 1 and calls[0][1][0].endswith("main.py")


def test_language_menu_without_restart(window):
    window.confirm_restart = lambda: False
    window.restarter = lambda prog, args: pytest.fail("non doveva riavviare")
    window.lang_actions["en"].trigger()
    assert window.settings.value("language") == "en"
    window.lang_actions["it"].trigger()  # di nuovo la lingua in uso: nessuna domanda
    assert window.settings.value("language") == "it"


def test_main_window_builds_in_english(qapp_settings, tmp_l5x):
    from ui.main_window import MainWindow
    try:
        set_language("en")
        w = MainWindow(qapp_settings)
        titles = [a.text() for a in w.menuBar().actions()]
        assert "&Edit" in titles or "Edit" in [t.replace("&", "") for t in titles]
        w.open_path(tmp_l5x("program_export.L5X"))
        w.close()
    finally:
        set_language("it")
