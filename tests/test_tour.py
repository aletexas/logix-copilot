"""Tour guidato: si apre da solo una volta, si naviga, le scorciatoie descritte sono quelle vere."""

from __future__ import annotations

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from i18n import set_language  # noqa: E402
from l5x.document import RoutineKey  # noqa: E402

from test_gui import _open, qapp, wait  # noqa: E402,F401  (fixture qapp riusata)

MAIN = RoutineKey("Program", "MainProgram", "MainRoutine")


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


@pytest.fixture
def window(qapp, settings):  # noqa: F811
    from ui.main_window import MainWindow
    w = MainWindow(settings)
    w.show()
    yield w
    for d in w.findChildren(QtWidgets.QDialog):
        d.close()
    w.close()
    w.deleteLater()
    wait(20)


def _tour(w):
    from ui.tour import TourDialog
    return [d for d in w.findChildren(TourDialog) if d.isVisible()]


def test_first_start_opens_tour_once(window, settings):
    from ui.tour import TOUR_VERSION
    assert not _tour(window)  # la finestra da sola non apre niente (i test non devono bloccarsi)
    assert window.maybe_show_tour() is True
    dlgs = _tour(window)
    assert len(dlgs) == 1 and dlgs[0].isModal()
    assert settings.value("tour_version", 0, type=int) == TOUR_VERSION
    dlgs[0].reject()
    wait(20)
    assert window.maybe_show_tour() is False  # già visto
    assert not _tour(window)


def test_new_tour_version_shows_again(window, settings):
    settings.setValue("tour_version", 0)
    assert window.maybe_show_tour() is True


def test_menu_and_welcome_page_open_tour_even_if_seen(window, settings):
    settings.setValue("tour_version", 999)
    window.a_tour.trigger()
    assert len(_tour(window)) == 1
    _tour(window)[0].reject()
    wait(20)
    assert window.welcome.tour_btn.isVisibleTo(window.welcome)
    window.welcome.tour_btn.click()
    assert len(_tour(window)) == 1


def test_navigation(qapp):  # noqa: F811
    from ui.tour import TourDialog
    d = TourDialog()
    d.show()
    d.activateWindow()  # le frecce sono scorciatoie: valgono nella finestra attiva
    assert QTest.qWaitForWindowActive(d)
    n = len(d.pages)
    assert n == d.stack.count() == 7
    assert d.current == 0 and not d.b_back.isEnabled() and d.b_skip.isVisible()
    d.b_back.click()
    assert d.current == 0
    for i in range(1, n):
        d.b_next.click()
        assert d.current == i and d.title.text() == d.pages[i][0]
    assert d.b_next.text() == "Inizia" and not d.b_skip.isVisible() and d.isVisible()
    QTest.keyClick(d, Qt.Key.Key_Left)
    assert d.current == n - 2
    QTest.keyClick(d.b_next, Qt.Key.Key_Right)  # anche con il focus sul pulsante
    assert d.current == n - 1
    d.dots.clicked.emit(2)
    assert d.current == 2 and d.step.text() == f"Passo 3 di {n}"
    d.go(n - 1)
    d.b_next.click()
    assert d.result() == QtWidgets.QDialog.DialogCode.Accepted and not d.isVisible()


def test_skip_closes(qapp):  # noqa: F811
    from ui.tour import TourDialog
    d = TourDialog(start=3)
    d.show()
    assert d.current == 3
    d.b_skip.click()
    assert d.result() == QtWidgets.QDialog.DialogCode.Rejected and not d.isVisible()


def test_shortcuts_match_real_actions(window, tmp_l5x):
    """Le scorciatoie del tour sono quelle definite dalle azioni: se ne cambia una, il test lo dice."""
    from ui.tour import SHORTCUTS
    _open(window, tmp_l5x("controller_full.L5X"))
    tab = window.open_routine(MAIN)
    checked = 0
    for _title, rows in SHORTCUTS:
        for keys, _text, owners in rows:
            assert len(keys) == len(owners), keys
            for key, owner in zip(keys, owners):
                if owner is None:
                    continue
                obj, name = (tab, owner[4:]) if owner.startswith("tab.") else (window, owner)
                action = getattr(obj, name)
                assert QKeySequence(key) in action.shortcuts(), f"{key} non è la scorciatoia di {owner}"
                checked += 1
    assert checked >= 20


def test_key_labels():
    from ui.tour import key_label
    assert key_label("Shift+Insert") == "Maiusc+Ins"
    assert key_label("Alt+Up") == "Alt+Su"
    try:
        set_language("en")
        assert key_label("Shift+Insert") == "Shift+Ins"
        assert key_label("Delete") == "Del"
        assert key_label("Return") == "Enter"
    finally:
        set_language("it")


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("lang", ["it", "en"])
def test_every_page_renders(qapp, lang, dark):  # noqa: F811
    from ui.theme import THEME
    from ui.tour import TourDialog
    try:
        set_language(lang)
        THEME.set_dark(dark)
        d = TourDialog()
        d.show()
        for i in range(len(d.pages)):
            d.go(i)
            assert not d.grab().isNull()
        if lang == "en":
            assert d.pages[0][0] == "Welcome to Logix Copilot" and d.b_next.text() == "Get started"
        d.close()
    finally:
        set_language("it")
        THEME.set_dark(False)
