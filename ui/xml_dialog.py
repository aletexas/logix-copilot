"""Vista XML grezza di una routine, in sola lettura, con evidenziazione."""

from __future__ import annotations

import re

from PySide6.QtGui import QFont, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from i18n import tr

from .theme import MONO_FONT, THEME

LIMIT = 5_000_000


class XmlHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.apply_theme()

    def apply_theme(self) -> None:
        t = THEME

        def f(c, bold=False):
            x = QTextCharFormat()
            x.setForeground(c)
            if bold:
                x.setFontWeight(QFont.Weight.Bold)
            return x

        self.rules = [
            (re.compile(r"</?[\w:.-]+|/?>"), f(t.st_keyword, True)),
            (re.compile(r"\s[\w:.-]+(?==)"), f(t.st_operator)),
            (re.compile(r"\"[^\"]*\"|'[^']*'"), f(t.st_string)),
            (re.compile(r"<!\[CDATA\[|\]\]>"), f(t.st_comment, True)),
        ]
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        for rx, fmt in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)


class XmlDialog(QDialog):
    def __init__(self, parent, title: str, xml: str, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1100, 750)
        lay = QVBoxLayout(self)
        if note:
            lab = QLabel(note)
            lab.setWordWrap(True)
            lay.addWidget(lab)
        self.view = QPlainTextEdit(self)
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont(MONO_FONT)
        font.setPointSizeF(9.5)
        self.view.setFont(font)
        if len(xml) > LIMIT:
            xml = xml[:LIMIT] + tr("\n\n… (troncato)")
        self.view.setPlainText(xml)
        self.hl = XmlHighlighter(self.view.document())
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        b = QPushButton(tr("Chiudi"), self)
        b.clicked.connect(self.accept)
        row.addWidget(b)
        lay.addLayout(row)


def routine_xml(doc, routine) -> str:
    """XML della routine così com'è nel file (fine riga normalizzati per la visualizzazione)."""
    raw = doc.data[routine.x.node.start:routine.x.node.end]
    return raw.decode(doc.encoding, "replace").replace("\r\n", "\n")
