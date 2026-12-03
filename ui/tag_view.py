"""Visualizzatore dei tag in sola lettura: nome, tipo, scope, descrizione, valore iniziale."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu,
                               QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from i18n import N_, tr
from l5x.document import Document, Tag, primary_text

COLUMNS = [N_("Nome"), N_("Tipo di dato"), N_("Scope"), N_("Tipo"), N_("Descrizione"), N_("Valore iniziale"),
           N_("Alias di")]
ROLE_TAG = Qt.ItemDataRole.UserRole + 1  # colonna 0: (scope, nome)
ROLE_SCOPE = Qt.ItemDataRole.UserRole + 2  # colonna 2: etichetta di scope in italiano (chiave del filtro)


def _scope_label(t: Tag) -> str:
    kind, owner = t.scope
    return {"Controller": "Controller", "Program": f"Programma {owner}", "AOI": f"AOI {owner}"}[kind]


def scope_display(label: str) -> str:
    """Etichetta di scope ("Tutti", "Controller", "Programma X", "AOI X") nella lingua corrente."""
    if label == "Tutti":
        return tr("Tutti")
    if label.startswith("Programma "):
        return tr("Programma {name}", name=label[len("Programma "):])
    return label


class TagView(QWidget):
    tagActivated = Signal(str)  # nome del tag: cerca i riferimenti

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        row = QHBoxLayout()
        self.filter = QLineEdit(self)
        self.filter.setPlaceholderText(tr("Filtra per nome, tipo o descrizione"))
        self.filter.setClearButtonEnabled(True)
        self.scope = QComboBox(self)
        self.count = QLabel(self)
        self.count.setStyleSheet("color: #888;")
        row.addWidget(QLabel(tr("Filtro:")))
        row.addWidget(self.filter, 1)
        row.addWidget(QLabel(tr("Scope:")))
        row.addWidget(self.scope)
        row.addWidget(self.count)
        lay.addLayout(row)
        self.table = QTableWidget(0, len(COLUMNS), self)
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLUMNS])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(20)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        h.setStretchLastSection(False)
        for c, w in enumerate((220, 150, 170, 130, 380, 140, 160)):
            self.table.setColumnWidth(c, w)
        self.table.setToolTip(tr("Doppio clic: cerca i riferimenti del tag · Tasto destro: modifica il tag"))
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.tag_menu = None  # callable(scope, nome, menu) -> azioni sul tag della riga
        lay.addWidget(self.table, 1)
        self.filter.textChanged.connect(self._apply_filter)
        self.scope.currentIndexChanged.connect(self._apply_filter)
        self.table.cellDoubleClicked.connect(self._activate)
        self.tags: list[Tag] = []

    def populate(self, doc: Document, pending=(), overlay=None) -> None:
        cur_scope = self.scope.currentData() or ""
        lang = doc.language
        tags = list(doc.controller_tags)
        for p in doc.programs:
            tags += p.tags
        for a in doc.aois:
            tags += a.parameters + a.local_tags
        self.tags = tags
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(tags) + len(pending))
        for k, sp in enumerate(pending):  # tag nuovi non ancora scritti nel file
            r = len(tags) + k
            dt = sp.data_type + (f"[{sp.dimensions}]" if sp.dimensions else "")
            vals = [sp.name, dt, scope_display(sp.scope_label),
                    tr("Base (proposto da Claude)") if getattr(sp, "by_claude", False) else tr("Base (da salvare)"),
                    sp.description, "", ""]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 2:
                    it.setData(ROLE_SCOPE, sp.scope_label)
                f = it.font()
                f.setItalic(True)
                it.setFont(f)
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole + 1, (sp.scope, sp.name))
                if c == 3:
                    it.setToolTip(tr("Il tag verrà scritto nel file al prossimo salvataggio (Ctrl+S)"))
                self.table.setItem(r, c, it)
        for r, t in enumerate(tags):
            ch = overlay.change_of(t) if overlay is not None else None
            kind = {"Parameter": tr("Parametro {usage}", usage=t.usage or "").strip(),
                    "LocalTag": tr("Locale")}.get(t.kind, t.tag_type)
            dt = (ch.data_type if ch is not None and ch.data_type else t.data_type) + \
                (f"[{t.dimensions}]" if t.dimensions else "")
            desc = ch.description if ch is not None and ch.description is not None else \
                primary_text(t.description, lang)
            alias = ch.alias_for if ch is not None and ch.alias_for is not None else (t.alias_for or "")
            name = ch.target_name if ch is not None else t.name
            vals = [name, dt, scope_display(_scope_label(t)), kind + (tr(" (modificato)") if ch is not None else ""),
                    desc.replace("\n", " "), "" if ch is not None and ch.data_type else (t.initial_value or ""),
                    alias]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 2:
                    it.setData(ROLE_SCOPE, _scope_label(t))
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole, r)
                    it.setData(Qt.ItemDataRole.UserRole + 1, (t.scope, name))
                if c == 4 and v:
                    it.setToolTip(desc)
                if ch is not None:
                    f = it.font()
                    f.setItalic(True)
                    it.setFont(f)
                    if c == 3:
                        it.setToolTip(tr("Modifiche da salvare (Ctrl+S): {desc}", desc=ch.describe()))
                self.table.setItem(r, c, it)
        self.table.setSortingEnabled(True)
        if self.table.horizontalHeader().sortIndicatorSection() == 0 or not cur_scope:
            self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        scopes = ["Tutti"] + sorted({_scope_label(t) for t in tags}, key=lambda s: (s != "Controller", s))
        self.scope.blockSignals(True)
        self.scope.clear()
        for s in scopes:
            self.scope.addItem(scope_display(s), s)
        i = self.scope.findData(cur_scope)
        if i >= 0:
            self.scope.setCurrentIndex(i)
        self.scope.blockSignals(False)
        self._apply_filter()

    def clear(self) -> None:
        self.tags = []
        self.table.setRowCount(0)
        self.count.setText("")

    def _apply_filter(self, *_):
        text = self.filter.text().strip().lower()
        scope = self.scope.currentData() or ""
        shown = 0
        for r in range(self.table.rowCount()):
            cells = [self.table.item(r, c).text() if self.table.item(r, c) else "" for c in (0, 1, 2, 4)]
            sc_item = self.table.item(r, 2)
            row_scope = (sc_item.data(ROLE_SCOPE) if sc_item is not None else None) or cells[2]
            ok = (not text or any(text in c.lower() for c in cells)) and (scope in ("", "Tutti") or row_scope == scope)
            self.table.setRowHidden(r, not ok)
            shown += ok
        self.count.setText(tr("{shown} / {total} tag", shown=shown, total=self.table.rowCount()))

    def tag_of_row(self, row: int):
        """(scope, nome attuale) del tag nella riga, oppure None."""
        it = self.table.item(row, 0)
        v = it.data(Qt.ItemDataRole.UserRole + 1) if it is not None else None
        return (tuple(v[0]), v[1]) if v else None

    def _context_menu(self, pos: QPoint) -> None:
        row = self.table.rowAt(pos.y())
        info = self.tag_of_row(row) if row >= 0 else None
        if info is None or self.tag_menu is None:
            return
        self.table.selectRow(row)
        menu = QMenu(self)
        acts = self.tag_menu(info[0], info[1], menu) or []
        if not acts:
            return
        for a in acts:
            menu.addAction(a)
        menu.setDefaultAction(acts[0])
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _activate(self, row: int, _col: int) -> None:
        it = self.table.item(row, 0)
        if it is not None:
            self.tagActivated.emit(it.text())
