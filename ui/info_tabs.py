"""Schede di sola consultazione: elenco dei tag e membri di un tipo di dato."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from i18n import tr, trc
from l5x.document import primary_text

from .tag_view import TagView
from .theme import THEME


class _InfoTab(QWidget):
    """Interfaccia comune con RoutineTab per le operazioni della finestra principale."""

    kind = "info"
    dirty = False
    routine = None
    icon_name = "folder"

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host

    def flush(self) -> None:
        pass

    def discard_history(self) -> None:
        pass

    def apply_theme(self) -> None:
        pass

    def can_undo(self) -> bool:
        return False

    def can_redo(self) -> bool:
        return False

    def undo(self) -> None:
        pass

    def redo(self) -> None:
        pass

    def goto_change(self, forward: bool = True) -> bool:
        return False

    def has_changes(self) -> bool:
        return False

    def open_find(self, replace: bool = False) -> bool:
        return False


class TagsTab(_InfoTab):
    """Elenco completo dei tag (controller, programmi, parametri e tag locali delle AOI)."""

    kind = "tags"
    key = ("tags",)
    title = trc("scheda", "Tag")
    icon_name = "tags"

    def __init__(self, host, parent=None):
        super().__init__(host, parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tag_view = TagView(self)
        self.tag_view.tagActivated.connect(host.find_references)
        fn = getattr(host, "tag_menu_actions", None)
        if fn is not None:
            self.tag_view.tag_menu = lambda scope, name, menu: fn(name, None, menu, False, scope)
        self.new_btn = QPushButton(tr("Nuovo tag…"), self)
        self.new_btn.setToolTip(tr("Crea un tag nuovo (scritto nel file al salvataggio)"))
        self.new_btn.clicked.connect(lambda: host.create_tag_dialog(""))
        self.tag_view.layout().itemAt(0).layout().addWidget(self.new_btn)
        lay.addWidget(self.tag_view)

    def refresh_view(self) -> None:
        s = self.host.session
        ro = getattr(s, "read_only_reason", None)
        self.new_btn.setEnabled(not ro)
        self.new_btn.setToolTip(tr("Sola lettura: {reason}", reason=ro) if ro else
                                tr("Crea un tag nuovo (scritto nel file al salvataggio)"))
        if s and s.doc:
            self.tag_view.populate(s.doc, getattr(s, "tag_adds", []),
                                   s.overlay() if hasattr(s, "overlay") else None)

    def set_scope(self, scope: str) -> None:
        i = self.tag_view.scope.findData(scope)
        if i >= 0:
            self.tag_view.scope.setCurrentIndex(i)
        else:
            self.tag_view.scope.setCurrentIndex(0)

    def open_find(self, replace: bool = False) -> bool:
        self.tag_view.filter.setFocus()
        self.tag_view.filter.selectAll()
        return True


class DataTypeTab(_InfoTab):
    kind = "datatype"
    icon_name = "datatype"

    def __init__(self, host, name: str, parent=None):
        super().__init__(host, parent)
        self.name = name
        self.key = ("datatype", name)
        self.title = name
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = QLabel(self)
        self.header.setTextFormat(Qt.TextFormat.RichText)
        self.header.setWordWrap(True)
        self.header.setContentsMargins(8, 4, 8, 4)
        self.table = QTableWidget(0, 4, self)
        self.table.setHorizontalHeaderLabels([tr("Nome"), tr("Tipo di dato"), tr("Dimensione"), tr("Descrizione")])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(20)
        for c, w in enumerate((220, 160, 90, 520)):
            self.table.setColumnWidth(c, w)
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.header)
        lay.addWidget(self.table, 1)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.header.setStyleSheet(f"QLabel {{ background: {THEME.css('header_bg')}; "
                                  f"border-bottom: 1px solid {THEME.css('header_border')}; }}")

    def refresh_view(self) -> None:
        doc = self.host.session.doc if self.host.session else None
        dt = doc.datatype(self.name) if doc else None
        if dt is None:
            self.header.setText(f"<b>{self.name}</b> &nbsp; <span style='color:#c00000'>"
                                + tr("Tipo di dato non più presente nel file") + "</span>")
            self.table.setRowCount(0)
            return
        lang = doc.language
        desc = primary_text(dt.description, lang)
        fam = tr("Stringa") if dt.family == "StringFamily" else tr("Definito dall'utente")
        self.header.setText(tr("Tipo di dato <b>{name}</b>", name=dt.name) + f" &nbsp; <span style='color:#888'>{fam}</span>"
                            + (f" &nbsp;·&nbsp; <i>{desc}</i>" if desc else ""))
        members = [m for m in dt.members if not m.hidden]
        self.table.setRowCount(len(members))
        for r, m in enumerate(members):
            dims = m.dimension if m.dimension not in ("0", "", None) else ""
            for c, v in enumerate((m.name, m.data_type, dims, primary_text(m.description, lang).replace("\n", " "))):
                self.table.setItem(r, c, QTableWidgetItem(v))
