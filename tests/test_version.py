"""Versione dell'app: etichetta mostrata all'utente e file di versione per PyInstaller."""

from __future__ import annotations

import re
import sys
import types

import version
from tools import make_version_info


def test_version_is_three_numbers():
    assert re.fullmatch(r"\d+\.\d+\.\d+", version.VERSION)


def test_label_from_source(monkeypatch):
    monkeypatch.setitem(sys.modules, "_build_info", None)  # import fallisce come senza build
    assert version.version_label() == f"{version.VERSION} (da sorgente)"


def test_label_from_build(monkeypatch):
    fake = types.SimpleNamespace(BUILD_DATE="07/11/2026 10:00", COMMIT="abc1234")
    monkeypatch.setitem(sys.modules, "_build_info", fake)
    assert version.version_label() == f"{version.VERSION} (build 07/11/2026 10:00, abc1234)"


def test_pyinstaller_version_file_is_valid(tmp_path):
    from PyInstaller.utils.win32.versioninfo import load_version_info_from_text_file

    p = tmp_path / "version_info.txt"
    p.write_text(make_version_info.pyinstaller_version_file("1.2.3", "abc1234"), encoding="utf-8")
    info = load_version_info_from_text_file(str(p))
    assert info.ffi.fileVersionMS == (1 << 16) | 2 and info.ffi.fileVersionLS == 3 << 16
    text = str(info)
    assert "'1.2.3'" in text and "1.2.3 (abc1234)" in text


def test_welcome_page_shows_version():
    from PySide6.QtWidgets import QApplication

    from ui.welcome import WelcomePage

    _app = QApplication.instance() or QApplication([])
    w = WelcomePage()
    assert version.VERSION in w.version.text()
