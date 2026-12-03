"""Barra cerca/sostituisci per l'editor ST."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QWidget


from i18n import tr


class FindBar(QWidget):
    def __init__(self, editor: QPlainTextEdit, parent=None):
        super().__init__(parent)
        self.editor = editor
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 3, 6, 3)
        self.find_edit = QLineEdit(self)
        self.find_edit.setPlaceholderText(tr("Cerca"))
        self.repl_edit = QLineEdit(self)
        self.repl_edit.setPlaceholderText(tr("Sostituisci con"))
        self.case = QCheckBox(tr("Maiusc/minusc"), self)
        self.words = QCheckBox(tr("Parola intera"), self)
        self.info = QLabel(self)
        self.info.setStyleSheet("color:#777;")
        b_prev = QPushButton("◀", self)
        b_next = QPushButton("▶", self)
        b_prev.setToolTip(tr("Precedente (Maiusc+F3)"))
        b_next.setToolTip(tr("Successivo (F3)"))
        self.b_repl = QPushButton(tr("Sostituisci"), self)
        self.b_all = QPushButton(tr("Sostituisci tutto"), self)
        b_close = QPushButton("✕", self)
        b_close.setFlat(True)
        for w in (QLabel(tr("Cerca:")), self.find_edit, b_prev, b_next, self.case, self.words, self.repl_edit,
                  self.b_repl, self.b_all, self.info):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addWidget(b_close)
        b_next.clicked.connect(lambda: self.find(True))
        b_prev.clicked.connect(lambda: self.find(False))
        self.find_edit.returnPressed.connect(lambda: self.find(True))
        self.repl_edit.returnPressed.connect(self.replace_one)
        self.b_repl.clicked.connect(self.replace_one)
        self.b_all.clicked.connect(self.replace_all)
        b_close.clicked.connect(self.close_bar)
        QShortcut(QKeySequence("F3"), editor, activated=lambda: self.find(True),
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Shift+F3"), editor, activated=lambda: self.find(False),
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Escape"), self, activated=self.close_bar,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.hide()

    def _flags(self, forward: bool = True) -> QTextDocument.FindFlag:
        f = QTextDocument.FindFlag(0)
        if not forward:
            f |= QTextDocument.FindFlag.FindBackward
        if self.case.isChecked():
            f |= QTextDocument.FindFlag.FindCaseSensitively
        if self.words.isChecked():
            f |= QTextDocument.FindFlag.FindWholeWords
        return f

    def open_bar(self, replace: bool = False) -> None:
        self.show()
        sel = self.editor.textCursor().selectedText()
        if sel and " " not in sel:
            self.find_edit.setText(sel)
        ro = self.editor.isReadOnly()
        for w in (self.repl_edit, self.b_repl, self.b_all):
            w.setEnabled(not ro)
        (self.repl_edit if replace and not ro else self.find_edit).setFocus()
        self.find_edit.selectAll()

    def close_bar(self) -> None:
        self.hide()
        self.editor.setFocus()

    def find(self, forward: bool = True) -> bool:
        text = self.find_edit.text()
        if not text:
            return False
        ok = self.editor.find(text, self._flags(forward))
        if not ok:  # ricomincia dall'inizio / dalla fine
            c = self.editor.textCursor()
            c.movePosition(QTextCursor.MoveOperation.Start if forward else QTextCursor.MoveOperation.End)
            self.editor.setTextCursor(c)
            ok = self.editor.find(text, self._flags(forward))
        self.info.setText("" if ok else tr("Nessun risultato"))
        return ok

    def _matches_selection(self) -> bool:
        sel = self.editor.textCursor().selectedText()
        t = self.find_edit.text()
        return bool(t) and (sel == t if self.case.isChecked() else sel.lower() == t.lower())

    def replace_one(self) -> None:
        if self.editor.isReadOnly():
            return
        if self._matches_selection():
            self.editor.textCursor().insertText(self.repl_edit.text())
        self.find(True)

    def replace_all(self) -> int:
        if self.editor.isReadOnly() or not self.find_edit.text():
            return 0
        doc = self.editor.document()
        cur = QTextCursor(doc)
        cur.beginEditBlock()  # un solo passo di annulla
        n = 0
        find = QTextCursor(doc)
        while True:
            find = doc.find(self.find_edit.text(), find, self._flags(True))
            if find.isNull():
                break
            find.insertText(self.repl_edit.text())
            n += 1
        cur.endEditBlock()
        self.info.setText(tr("{n} sostituzioni", n=n))
        return n
