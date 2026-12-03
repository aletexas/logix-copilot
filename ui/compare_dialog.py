"""Confronto tra la mia versione di una routine e quella su disco (conflitti e "Mostra differenze").

Mostra solo i rung (o le righe ST) diversi: a sinistra l'elenco delle differenze,
a destra le due versioni una sopra l'altra, con la parte cambiata evidenziata
nel testo e, per il ladder, l'anteprima grafica.
"""

from __future__ import annotations

import html
import re
from difflib import SequenceMatcher

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSplitter,
                               QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from i18n import tr
from l5x.document import primary_text
from l5x.edit import RungData
from sync.diff import ADDED, DELETED, MODIFIED, diff_sequence

from .ladder_layout import LadderContext
from .ladder_view import LadderView, RungItem
from .theme import MONO_FONT, THEME, UI_FONT

MINE = "mine"
DISK = "disk"

_TOKENS = re.compile(r"\w+|\s+|[^\w\s]")


def rungs_as_lines(rungs: list[RungData], lang=None) -> list[str]:
    """Rappresentazione testuale compatta dei rung (usata nei log e nei test)."""
    out = []
    for i, r in enumerate(rungs):
        c = primary_text(r.comment, lang)
        head = f"// {c}".replace("\n", " ¶ ") + "  " if c else ""
        out.append(f"{i:>4}  {head}{r.text}")
    return out


def as_items(rungs: list[RungData] | None = None, lines: list[str] | None = None, lang=None):
    """Elementi da confrontare: (testo, commento)."""
    if rungs is not None:
        return [(r.text, primary_text(r.comment, lang)) for r in rungs]
    return [(l, "") for l in (lines or [])]


def _marked(a: str, b: str) -> tuple[str, str]:
    """HTML di a e b con evidenziate le parti diverse (a = disco, b = mia)."""
    ta, tb = _TOKENS.findall(a), _TOKENS.findall(b)
    sm = SequenceMatcher(None, ta, tb, autojunk=False)
    style_a = f"background:{THEME.deleted.name()}; font-weight:bold;"
    style_b = f"background:{THEME.l_modified.name()}; font-weight:bold;"
    oa, ob = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        sa, sb = html.escape("".join(ta[i1:i2])), html.escape("".join(tb[j1:j2]))
        if tag == "equal":
            oa.append(sa)
            ob.append(sb)
        else:
            if sa:
                oa.append(f"<span style='{style_a}'>{sa}</span>")
            if sb:
                ob.append(f"<span style='{style_b}'>{sb}</span>")
    return "".join(oa), "".join(ob)


class RoutineDiffView(QWidget):
    """Elenco delle differenze + dettaglio della differenza selezionata."""

    def __init__(self, mine: list[tuple[str, str]], disk: list[tuple[str, str]], kind: str = "RLL",
                 ctx: LadderContext | None = None, base_number: int = 0, parent=None):
        super().__init__(parent)
        self.mine, self.disk, self.kind = mine, disk, kind
        self.ctx = ctx or LadderContext()
        self.base = base_number
        self.entries = [e for e in diff_sequence([(t, c) for t, c in disk], [(t, c) for t, c in mine],
                                                 [t for t, _ in disk], [t for t, _ in mine]) if e.status != "same"]
        rll = kind == "RLL"
        n_mod = sum(e.status == MODIFIED for e in self.entries)
        n_add = sum(e.status == ADDED for e in self.entries)
        n_del = sum(e.status == DELETED for e in self.entries)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.summary = QLabel(self)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        if self.entries:
            bits = []
            if n_mod:
                bits.append(tr("{n} modificato", n=n_mod) if n_mod == 1 else tr("{n} modificati", n=n_mod))
            if n_add:
                bits.append(tr("{n} solo nella tua versione", n=n_add))
            if n_del:
                bits.append(tr("{n} solo su disco", n=n_del))
            ne = len(self.entries)
            if rll:
                head = tr("{n} rung diverso", n=ne) if ne == 1 else tr("{n} rung diversi", n=ne)
            else:
                head = tr("{n} righe diverso", n=ne) if ne == 1 else tr("{n} righe diversi", n=ne)
            self.summary.setText(f"<b>{head}</b>: {', '.join(bits)}")
        else:
            self.summary.setText(tr("Nessuna differenza nel contenuto (cambiano solo numerazione o attributi)."))
        lay.addWidget(self.summary)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.list = QListWidget(split)
        self.list.setMinimumWidth(200)
        for e in self.entries:
            if e.status == DELETED:
                n = self.base + e.old_index
                label = tr("Rung {n} · solo su disco", n=n) if rll else tr("Riga {n} · solo su disco", n=n)
            elif e.status == ADDED:
                n = self.base + e.new_index
                label = (tr("Rung {n} · solo nella tua versione", n=n) if rll
                         else tr("Riga {n} · solo nella tua versione", n=n))
            else:
                n = self.base + e.new_index
                label = tr("Rung {n} · modificato", n=n) if rll else tr("Riga {n} · modificato", n=n)
            QListWidgetItem(label, self.list)
        right = QWidget(split)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.mine_title = QLabel(tr("<b>La tua versione (non salvata)</b>"), right)
        self.mine_text = self._browser(right)
        self.disk_title = QLabel(tr("<b>Versione attuale su disco</b>"), right)
        self.disk_text = self._browser(right)
        rl.addWidget(self.mine_title)
        rl.addWidget(self.mine_text)
        self.mine_view = self.disk_view = None
        if kind == "RLL":
            self.mine_view = LadderView(right)
            self.mine_view.setMinimumHeight(140)
            rl.addWidget(self.mine_view, 1)
        rl.addWidget(self.disk_title)
        rl.addWidget(self.disk_text)
        if kind == "RLL":
            self.disk_view = LadderView(right)
            self.disk_view.setMinimumHeight(140)
            rl.addWidget(self.disk_view, 1)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 900])
        lay.addWidget(split, 1)
        self.list.currentRowChanged.connect(self.show_entry)
        if self.entries:
            self.list.setCurrentRow(0)
        else:
            self.list.setEnabled(False)

    @staticmethod
    def _browser(parent) -> QTextBrowser:
        b = QTextBrowser(parent)
        f = QFont(MONO_FONT)
        f.setPointSizeF(10)
        b.setFont(f)
        b.setLineWrapMode(QTextBrowser.LineWrapMode.WidgetWidth)  # a capo: la parte cambiata resta visibile
        b.setMaximumHeight(110)
        return b

    def show_entry(self, row: int) -> None:
        if not (0 <= row < len(self.entries)):
            return
        e = self.entries[row]
        mine = self.mine[e.new_index] if e.new_index is not None else None
        disk = self.disk[e.old_index] if e.old_index is not None else None
        absent = "<span style='color:#888'><i>" + tr("— non presente —") + "</i></span>"
        if mine and disk:
            hd, hm = _marked(disk[0], mine[0])
            cd, cm = _marked(disk[1], mine[1]) if disk[1] != mine[1] else (html.escape(disk[1]), html.escape(mine[1]))
        else:
            hd = html.escape(disk[0]) if disk else absent
            hm = html.escape(mine[0]) if mine else absent
            cd = html.escape(disk[1]) if disk else ""
            cm = html.escape(mine[1]) if mine else ""

        def doc(comment: str, text: str) -> str:
            ui = html.escape(UI_FONT)
            c = (f"<div style='font-family:{ui}; color:{THEME.css('comment_text')};'><i>{comment}</i></div>"
                 if comment else "")
            return c + f"<div>{text}</div>"

        self.mine_text.setHtml(doc(cm, hm))
        self.disk_text.setHtml(doc(cd, hd))
        if self.mine_view is not None:
            num_m = str(self.base + e.new_index) if mine else ""
            num_d = str(self.base + e.old_index) if disk else ""
            self.mine_view.empty_message = tr("Rung non presente nella tua versione")
            self.disk_view.empty_message = tr("Rung non presente su disco")
            self.mine_view.set_items([RungItem(num_m, "N", mine[0], mine[1], rung_index=0)] if mine else [],
                                     self.ctx, keep_state=False)
            self.disk_view.set_items([RungItem(num_d, "N", disk[0], disk[1], rung_index=0)] if disk else [],
                                     self.ctx, keep_state=False)


class ConflictDialog(QDialog):
    """La routine è cambiata sia qui sia su disco: l'utente sceglie quale versione tenere."""

    def __init__(self, parent, routine_label: str, message: str, mine: list[tuple[str, str]],
                 disk: list[tuple[str, str]] | None, kind: str = "RLL", ctx: LadderContext | None = None,
                 resolvable: bool = True, base_number: int = 0):
        super().__init__(parent)
        self.setWindowTitle(tr("Conflitto: {label}", label=routine_label))
        self.resize(1200, 760)
        self.choice: str | None = None
        lay = QVBoxLayout(self)
        info = QLabel(tr("<b>{label}</b>: {message}.<br>"
                         "Scegli quale versione salvare. Le altre routine vengono salvate comunque, "
                         "senza perdere le modifiche fatte su disco.",
                         label=html.escape(routine_label), message=html.escape(message)))
        info.setWordWrap(True)
        lay.addWidget(info)
        self.view = None
        if disk is not None:
            self.view = RoutineDiffView(mine, disk, kind, ctx, base_number, self)
            lay.addWidget(self.view, 1)
        else:
            lab = QLabel(tr("La routine non è più disponibile su disco: la tua modifica non può essere applicata."))
            lab.setStyleSheet(f"color:{THEME.css('err_text')};")
            lay.addWidget(lab)
            lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        b_cancel = QPushButton(tr("Annulla salvataggio"), self)
        b_cancel.clicked.connect(self.reject)
        row.addWidget(b_cancel)
        b_disk = QPushButton(tr("Usa quella su disco") if resolvable else tr("Scarta la mia modifica"), self)
        b_disk.clicked.connect(lambda: self._done(DISK))
        row.addWidget(b_disk)
        if resolvable:
            b_mine = QPushButton(tr("Mantieni la mia"), self)
            b_mine.clicked.connect(lambda: self._done(MINE))
            row.addWidget(b_mine)
        b_cancel.setDefault(True)
        lay.addLayout(row)

    def _done(self, choice: str) -> None:
        self.choice = choice
        self.accept()


class CompareDialog(QDialog):
    """Per ogni routine che ho modificato e che è cambiata anche su disco: confronto delle due versioni."""

    def __init__(self, parent, title: str, pages: list[tuple], others: list[str] | None = None, ctx_for=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1200, 760)
        lay = QVBoxLayout(self)
        if others:
            lab = QLabel(tr("Cambiate su disco ma non modificate da te (verranno caricate così come sono): {names}",
                            names=", ".join(others)))
            lab.setWordWrap(True)
            lay.addWidget(lab)
        tabs = QTabWidget(self)
        for label, mine, disk, kind, *rest in pages:
            key = rest[0] if rest else None
            if disk is None:
                w = QLabel(tr("Routine non più presente su disco."))
                w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                w = RoutineDiffView(mine, disk, kind, ctx_for(key) if ctx_for and key else None, 0, tabs)
            tabs.addTab(w, label)
        if not pages:
            tabs.addTab(QLabel(tr("Nessuna delle routine che hai modificato è cambiata su disco.")), tr("Info"))
        lay.addWidget(tabs, 1)
        b = QPushButton(tr("Chiudi"), self)
        b.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(b)
        lay.addLayout(row)
