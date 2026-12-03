"""Editor Structured Text: numeri di riga, evidenziazione della sintassi, righe cambiate.

In Fase 2 è in sola lettura; la modifica arriverà con la Fase 3.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPainter, QPolygonF, QSyntaxHighlighter, QTextCharFormat,
                           QTextCursor, QTextFormat)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from i18n import tr

from .theme import MONO_FONT, THEME, Theme

KEYWORDS = (
    "IF THEN ELSIF ELSE END_IF CASE OF END_CASE FOR TO BY DO END_FOR WHILE END_WHILE REPEAT UNTIL "
    "END_REPEAT EXIT RETURN CONTINUE AND OR XOR NOT MOD TRUE FALSE"
).split()
_OPERAND = re.compile(r"(?:Program:[A-Za-z_]\w*\.)?[A-Za-z_]\w*(?:\[[^\]]*\]|\.\w+|:\w+)*")


def _fmt(color: QColor, bold=False, italic=False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(color)
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    f.setFontItalic(italic)
    return f


class STHighlighter(QSyntaxHighlighter):
    # stati dei blocchi per i commenti su più righe
    NONE, PAREN_COMMENT, C_COMMENT = 0, 1, 2

    def __init__(self, doc, theme: Theme = THEME):
        super().__init__(doc)
        self.theme = theme
        self._build()

    def apply_theme(self) -> None:
        self._build()
        self.rehighlight()

    def _build(self) -> None:
        theme = self.theme
        self.f_kw = _fmt(theme.st_keyword, bold=True)
        self.f_op = _fmt(theme.st_operator, bold=True)
        self.f_comment = _fmt(theme.st_comment, italic=True)
        self.f_string = _fmt(theme.st_string)
        self.f_number = _fmt(theme.st_number)
        self.rules = [
            (re.compile(r"\b(?:" + "|".join(KEYWORDS) + r")\b", re.I), self.f_kw),
            (re.compile(r":="), self.f_op),
            (re.compile(r"\b(?:\d+#[0-9A-Fa-f_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b"), self.f_number),
            (re.compile(r"\bT#[\w.]+", re.I), self.f_number),
        ]

    def highlightBlock(self, text: str) -> None:
        for rx, f in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)
        state = self.previousBlockState()
        i = 0
        n = len(text)
        if state in (self.PAREN_COMMENT, self.C_COMMENT):
            close = "*)" if state == self.PAREN_COMMENT else "*/"
            end = text.find(close)
            if end < 0:
                self.setFormat(0, n, self.f_comment)
                self.setCurrentBlockState(state)
                return
            self.setFormat(0, end + 2, self.f_comment)
            i = end + 2
        self.setCurrentBlockState(self.NONE)
        while i < n:
            c = text[i]
            two = text[i:i + 2]
            if two == "//":
                self.setFormat(i, n - i, self.f_comment)
                return
            if two in ("(*", "/*"):
                close = "*)" if two == "(*" else "*/"
                end = text.find(close, i + 2)
                if end < 0:
                    self.setFormat(i, n - i, self.f_comment)
                    self.setCurrentBlockState(self.PAREN_COMMENT if two == "(*" else self.C_COMMENT)
                    return
                self.setFormat(i, end + 2 - i, self.f_comment)
                i = end + 2
                continue
            if c in "'\"":
                end = text.find(c, i + 1)
                end = n - 1 if end < 0 else end
                self.setFormat(i, end + 1 - i, self.f_string)
                i = end + 1
                continue
            i += 1


class _Gutter(QWidget):
    def __init__(self, editor: "STEditor"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, e):
        self.editor.paint_gutter(self, e)


class STEditor(QPlainTextEdit):
    def __init__(self, parent=None, theme: Theme = THEME):
        super().__init__(parent)
        self.theme = theme
        font = QFont(MONO_FONT)
        font.setPointSizeF(10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(QFontMetricsF(font).horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.highlighter = STHighlighter(self.document(), theme)
        self.gutter = _Gutter(self)
        self.statuses: list[str] = []  # riempimento della riga
        self.ext_statuses: list[str] = []  # barra nel margine: modifica su disco
        self.deleted_before: dict[int, list[str]] = {}
        self.blockCountChanged.connect(self._update_margins)
        self.updateRequest.connect(self._on_update_request)
        self._update_margins()
        self.setReadOnly(True)
        self.tag_menu = None  # callable(operando, menu) -> azioni sul tag sotto il puntatore (in cima al menu)
        self.extra_actions: list = []  # azioni aggiunte in fondo al menu (es. "Invia a Claude")

    def operand_at(self, pos) -> str | None:
        """Operando (es. "Pompa1.Cmd") sotto la posizione indicata, fuori da commenti e stringhe."""
        cur = self.cursorForPosition(pos)
        text, col = cur.block().text(), cur.positionInBlock()
        for m in _OPERAND.finditer(text):
            if m.start() <= col <= m.end():
                before = text[:m.start()]
                if "//" in before or before.count("'") % 2 or before.count('"') % 2:
                    return None
                word = m.group(0)
                return None if word.upper() in KEYWORDS else word
        return None

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu(e.pos())
        acts = []
        if self.tag_menu is not None:
            op = self.operand_at(e.pos())
            if op:
                acts = self.tag_menu(op, menu) or []
        if acts:
            first = menu.actions()[0] if menu.actions() else None
            for a in acts:
                menu.insertAction(first, a)
            menu.insertSeparator(first)
            menu.setDefaultAction(acts[0])
        if self.extra_actions:
            menu.addSeparator()
            for a in self.extra_actions:
                menu.addAction(a)
        menu.exec(e.globalPos())
        menu.deleteLater()

    # ------------------------------------------------------------ contenuto
    def set_content(self, lines: list[str], statuses: list[str] | None = None,
                    deleted_before: dict[int, list[str]] | None = None, keep_scroll: bool = True) -> None:
        v = self.verticalScrollBar().value()
        h = self.horizontalScrollBar().value()
        text = "\n".join(lines)
        if text != self.toPlainText():
            self.setPlainText(text)
        self.statuses = list(statuses or [])
        self.ext_statuses = []
        self.deleted_before = dict(deleted_before or {})
        self._apply_highlights()
        if keep_scroll:
            self.verticalScrollBar().setValue(v)
            self.horizontalScrollBar().setValue(h)
        self.gutter.update()

    def apply_theme(self) -> None:
        self.highlighter.apply_theme()
        self._apply_highlights()
        self.gutter.update()

    def lines(self) -> list[str]:
        return self.toPlainText().split("\n")

    def _apply_highlights(self) -> None:
        sels = []
        doc = self.document()
        for i, st in enumerate(self.statuses):
            col = self.theme.status_fill(st)
            if col is None or i >= doc.blockCount():
                continue
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(col)
            sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            sel.cursor = QTextCursor(doc.findBlockByNumber(i))
            sels.append(sel)
        self.setExtraSelections(sels)

    def changed_lines(self) -> list[int]:
        idx = {i for i, s in enumerate(self.statuses) if s != "same"} | set(self.deleted_before)
        return sorted(idx)

    def goto_change(self, forward: bool = True, from_edge: bool = False) -> bool:
        """Come LadderView.goto_change: False quando in quella direzione non ci sono altre modifiche."""
        changed = self.changed_lines()
        if not changed:
            return False
        if from_edge:
            cur = -1 if forward else max(self.document().blockCount(), changed[-1] + 1)
        else:
            cur = self.textCursor().blockNumber()
        if forward:
            nxt = next((i for i in changed if i > cur), None)
        else:
            nxt = next((i for i in reversed(changed) if i < cur), None)
        if nxt is None:
            return False
        block = self.document().findBlockByNumber(min(nxt, self.document().blockCount() - 1))
        self.setTextCursor(QTextCursor(block))
        self.centerCursor()
        return True

    # ------------------------------------------------------------ margine numeri di riga
    def gutter_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return int(self.fontMetrics().horizontalAdvance("9") * digits + 22)

    def _update_margins(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _on_update_request(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, w: QWidget, e) -> None:
        t = self.theme
        p = QPainter(w)
        p.fillRect(e.rect(), t.gutter_fill)
        p.setFont(self.font())
        block = self.firstVisibleBlock()
        num = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        fh = self.fontMetrics().height()
        gw = w.width()
        while block.isValid() and top <= e.rect().bottom():
            bottom = top + self.blockBoundingRect(block).height()
            if block.isVisible() and bottom >= e.rect().top():
                st = self.statuses[num] if num < len(self.statuses) else "same"
                ext = self.ext_statuses[num] if num < len(self.ext_statuses) else "same"
                mark = t.status_mark(ext if ext != "same" else st)
                if mark is not None:
                    p.fillRect(QRectF(gw - 5, top, 4, bottom - top), mark)
                if num in self.deleted_before:
                    p.setBrush(t.deleted_mark)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawPolygon(QPolygonF([QPointF(0, top - 5), QPointF(8, top), QPointF(0, top + 5)]))
                    p.fillRect(QRectF(0, top - 1, gw, 2), t.deleted_mark)
                p.setPen(t.gutter_text)
                p.drawText(QRectF(0, top, gw - 9, fh), Qt.AlignmentFlag.AlignRight, str(num))
            block = block.next()
            top = bottom
            num += 1
        # righe eliminate dopo l'ultima riga
        if self.blockCount() in self.deleted_before:
            last = self.document().lastBlock()
            y = self.blockBoundingGeometry(last).translated(self.contentOffset()).bottom()
            p.fillRect(QRectF(0, y - 1, gw, 2), t.deleted_mark)
        p.end()

    def event(self, e):
        if e.type() == e.Type.ToolTip:
            cur = self.cursorForPosition(e.pos())
            n = cur.blockNumber()
            # tooltip sulle righe eliminate subito sopra la riga indicata
            old = self.deleted_before.get(n)
            if old:
                from PySide6.QtWidgets import QToolTip
                QToolTip.showText(e.globalPos(), tr("Righe eliminate:\n") + "\n".join(old), self)
                return True
        return super().event(e)
