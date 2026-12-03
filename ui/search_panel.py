"""Pannello di ricerca globale (testo o riferimenti di un tag) con risultati cliccabili."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from l5x.search import Hit, search
from i18n import N_, tr
from l5x.tag_edit import name_error

KIND = {"rung": N_("Rung"), "comment": N_("Commento"), "line": N_("Riga")}


class SearchPanel(QWidget):
    hitActivated = Signal(object)  # Hit

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self.hits: list[Hit] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        row = QHBoxLayout()
        self.query = QLineEdit(self)
        self.query.setPlaceholderText(tr("Testo o nome del tag da cercare in tutti i rung e le righe ST"))
        self.query.setClearButtonEnabled(True)
        self.mode = QComboBox(self)
        self.mode.addItems([tr("Testo"), tr("Riferimenti tag")])
        self.case = QCheckBox(tr("Maiusc/minusc"), self)
        self.whole = QCheckBox(tr("Parola intera"), self)
        self.comments = QCheckBox(tr("Anche nei commenti"), self)
        self.comments.setChecked(True)
        self.go = QPushButton(tr("Cerca"), self)
        self.auto = QCheckBox(tr("Ricerca automatica"), self)
        self.auto.setToolTip(tr("Con la spunta, un clic sul nome di un tag nella ladder lo cerca qui\n"
                             "e mostra subito tutti i suoi riferimenti"))
        settings = getattr(host, "settings", None)
        if settings is not None:
            self.auto.setChecked(settings.value("auto_search", False, type=bool))
            self.auto.toggled.connect(lambda on: settings.setValue("auto_search", bool(on)))
        self.count = QLabel(self)
        self.count.setStyleSheet("color: #888;")
        self.create_btn = QPushButton(self)
        self.create_btn.setToolTip(tr("Il tag cercato non esiste: crealo scegliendo tipo, ambito e descrizione"))
        self.create_btn.clicked.connect(lambda: self.host.create_tag_dialog(self.query.text().strip()))
        self.create_btn.hide()
        for w in (QLabel(tr("Cerca:")), self.query, self.mode, self.case, self.whole, self.comments, self.go,
                  self.auto, self.count, self.create_btn):
            row.addWidget(w)
        row.setStretch(1, 1)
        lay.addLayout(row)
        self.results = QTreeWidget(self)
        self.results.setRootIsDecorated(False)
        self.results.setUniformRowHeights(True)
        self.results.setAlternatingRowColors(True)
        self.results.setHeaderLabels([tr("Routine"), tr("Dove"), tr("Istruzioni"), tr("Testo")])
        self.results.setColumnWidth(0, 260)
        self.results.setColumnWidth(1, 90)
        self.results.setColumnWidth(2, 110)
        lay.addWidget(self.results, 1)
        self.go.clicked.connect(self.run_search)
        self.query.returnPressed.connect(self.run_search)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.results.itemActivated.connect(self._activate)
        self.results.itemDoubleClicked.connect(self._activate)
        self._mode_changed()

    def _mode_changed(self, *_):
        tags = self.mode.currentIndex() == 1
        for w in (self.case, self.whole, self.comments):
            w.setEnabled(not tags)

    def focus_query(self, text: str | None = None, tags: bool | None = None) -> None:
        if text is not None:
            self.query.setText(text)
        if tags is not None:
            self.mode.setCurrentIndex(1 if tags else 0)
        self.query.setFocus()
        self.query.selectAll()

    def run_search(self, *_):
        s = self.host.session
        self.results.clear()
        self.hits = []
        self.create_btn.hide()
        if s is None or s.doc is None or not self.query.text().strip():
            self.count.setText("")
            return
        for t in self.host.tabs_list():
            t.flush()
        tags = self.mode.currentIndex() == 1
        self.hits = search(s.doc, self.query.text(), tags=tags, case=self.case.isChecked(),
                           whole=self.whole.isChecked(), comments=self.comments.isChecked(),
                           rungs_of=s.rungs_of, lines_of=s.lines_of)
        items = []
        for h in self.hits:
            where = f"{tr(KIND[h.kind])} {h.number}"
            text = h.text.replace("\n", " ¶ ")
            it = QTreeWidgetItem([h.key.label(), where, ", ".join(h.instructions), text])
            it.setToolTip(3, h.text)
            items.append(it)
        self.results.addTopLevelItems(items)
        n = len(self.hits)
        routines = len({h.key for h in self.hits})
        self.count.setText(tr("{n} risultati in {routines} routine", n=n, routines=routines) if n else tr("Nessun risultato"))
        self._offer_create()

    def _offer_create(self) -> None:
        """Se il testo cercato è un nome valido e nessun tag ha quel nome, propone di crearlo."""
        s = self.host.session
        q = self.query.text().strip()
        if s is None or s.doc is None or name_error(q) is not None:
            return
        key = self.host.current_routine_key()
        if s.overlay().lookup(q, key)[0] is not None or s.pending_tag(q) is not None:
            return
        self.create_btn.setText(tr("Crea il tag «{q}»…", q=q))
        self.create_btn.show()

    def _activate(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        i = self.results.indexOfTopLevelItem(item)
        if 0 <= i < len(self.hits):
            self.hitActivated.emit(self.hits[i])
