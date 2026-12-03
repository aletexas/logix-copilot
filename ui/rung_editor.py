"""Dialog di modifica di un rung (solo testo neutro, con anteprima grafica live e validazione)
e dialog separato per il commento del rung."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QMessageBox, QPlainTextEdit, QSplitter, QTextEdit,
                               QVBoxLayout, QWidget)

from i18n import tr, trc
from l5x.rll_parser import validate_rung

from .ladder_layout import LadderContext
from .ladder_view import LadderView, RungItem
from .theme import MONO_FONT, THEME, UI_FONT


class RungEditDialog(QDialog):
    def __init__(self, parent, title: str, number: str, text: str, ctx: LadderContext,
                 aoi_params: Callable[[str], list[str] | None], comment: str = "", dialect=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1100, 640)
        self.ctx = ctx
        self.aoi_params = aoi_params
        self.dialect = dialect  # nomi delle istruzioni della versione del file: un nome sbagliato è solo un avviso
        self.number = number
        self._comment = comment  # solo per l'anteprima: il commento si modifica con RungCommentDialog

        lay = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Vertical, self)
        top = QWidget(split)
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(QLabel(tr("Testo neutro (es. XIC(Start)XIO(Stop)OTE(Motor);):")))
        self.text = QPlainTextEdit(top)
        mf = QFont(MONO_FONT)
        mf.setPointSizeF(10.5)
        self.text.setFont(mf)
        self.text.setPlainText(text)
        self.text.setTabChangesFocus(True)
        tl.addWidget(self.text, 1)
        self.diag = QLabel(top)
        self.diag.setWordWrap(True)
        self.diag.setTextFormat(Qt.TextFormat.RichText)
        tl.addWidget(self.diag)
        self.preview = LadderView(split)
        self.preview.setMinimumHeight(180)
        split.addWidget(top)
        split.addWidget(self.preview)
        split.setSizes([200, 440])
        lay.addWidget(split, 1)
        hint = QLabel(tr("Ctrl+Invio per confermare · Esc per annullare"))
        hint.setStyleSheet("color: #777;")
        lay.addWidget(hint)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                        self)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Applica"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(trc("button", "Annulla"))
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(seq), self, activated=self._accept)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._update)
        self.text.textChanged.connect(self._timer.start)
        self._errors: list = []
        self._update()
        self.text.setFocus()
        self.text.moveCursor(self.text.textCursor().MoveOperation.End)

    def rung_text(self) -> str:
        # il testo neutro è su una riga: gli a capo digitati diventano spazi
        return self.text.toPlainText().replace("\r", "").replace("\n", " ").strip()

    def _update(self) -> None:
        t = self.rung_text()
        diags = validate_rung(t, self.aoi_params, self.dialect)
        self._errors = [d for d in diags if d.level == "errore"]
        if not diags:
            self.diag.setText("<span style='color:#2e7d32'>" + tr("✓ Testo valido") + "</span>")
        else:
            rows = []
            for d in diags:
                col = "#c00000" if d.level == "errore" else "#c77700"
                lvl = tr("Errore") if d.level == "errore" else tr("Avviso")
                rows.append(f"<span style='color:{col}'>● {lvl}: {_esc(d.message)}"
                            + tr(" (carattere {pos})", pos=d.pos + 1) + "</span>")
            self.diag.setText("<br>".join(rows))
        self._mark_errors(diags)
        self.preview.set_items([RungItem(self.number, "N", t, self._comment, rung_index=0)], self.ctx,
                               keep_state=False)

    def _mark_errors(self, diags) -> None:
        """Sottolinea nel testo il punto segnalato (errori in rosso, avvisi in arancione)."""
        raw = self.text.toPlainText()
        # rung_text() toglie gli spazi iniziali: riporta la posizione sul testo dell'editor
        offset = len(raw) - len(raw.lstrip())
        sels = []
        for d in diags:
            pos = min(max(0, d.pos + offset), max(0, len(raw) - 1))
            cur = QTextCursor(self.text.document())
            cur.setPosition(pos)
            cur.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
            if d.level != "errore":  # per gli avvisi si sottolinea l'intero mnemonico
                cur.movePosition(QTextCursor.MoveOperation.EndOfWord, QTextCursor.MoveMode.KeepAnchor)
            sel = QTextEdit.ExtraSelection()
            sel.cursor = cur
            sel.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            sel.format.setUnderlineColor(QColor(THEME.err_text if d.level == "errore" else THEME.pending_mark))
            if d.level == "errore":
                sel.format.setBackground(THEME.err_fill)
            sels.append(sel)
        self.text.setExtraSelections(sels)

    def _accept(self) -> None:
        self._update()
        if self._errors:
            r = QMessageBox.warning(self, tr("Errori di sintassi"),
                                    tr("Il rung contiene errori di sintassi e Studio 5000 potrebbe non importarlo.\n"
                                       "Applicare comunque?"),
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return
        self.accept()


class RungCommentDialog(QDialog):
    """Commento del rung, su più righe; vuoto = commento eliminato."""

    def __init__(self, parent, title: str, number: str, comment: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 300)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Commento del rung {number}:", number=number)))
        self.comment = QPlainTextEdit(self)
        f = QFont(UI_FONT)
        f.setPointSizeF(10)
        self.comment.setFont(f)
        self.comment.setPlainText(comment)
        self.comment.setTabChangesFocus(True)
        lay.addWidget(self.comment, 1)
        hint = QLabel(tr("Invio va a capo · Ctrl+Invio per confermare · Esc per annullare · "
                         "lascia vuoto per eliminare il commento"))
        hint.setStyleSheet("color: #777;")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                        self)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Applica"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(trc("button", "Annulla"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(seq), self, activated=self.accept)
        self.comment.setFocus()
        self.comment.moveCursor(QTextCursor.MoveOperation.End)

    def comment_text(self) -> str:
        return self.comment.toPlainText().rstrip()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
