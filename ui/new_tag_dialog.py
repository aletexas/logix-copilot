"""Finestra di creazione di un tag nuovo (scritto nel file L5X al salvataggio)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QSpinBox, QVBoxLayout)

from i18n import tr, trc
from l5x.document import Document
from l5x.tag_edit import COMMON_TYPES, TagSpec, validate

from .theme import THEME


class NewTagDialog(QDialog):
    def __init__(self, parent, doc: Document, name: str = "", default_scope: tuple[str, str] = ("Controller", ""),
                 pending: list[TagSpec] = ()):
        super().__init__(parent)
        self.setWindowTitle(tr("Nuovo tag"))
        self.setMinimumWidth(480)
        self.doc = doc
        self.pending = list(pending)
        lay = QVBoxLayout(self)
        info = QLabel(tr("Il tag viene scritto nel file L5X al prossimo salvataggio (Ctrl+S)."))
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.name = QLineEdit(name, self)
        self.type = QComboBox(self)
        self.type.setEditable(True)
        types = COMMON_TYPES + sorted({d.name for d in doc.datatypes} | {a.name for a in doc.aois}, key=str.lower)
        self.type.addItems(types)
        self.type.setCurrentText("BOOL")
        comp = QCompleter(types, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.type.setCompleter(comp)
        self.dims = QSpinBox(self)
        self.dims.setRange(0, 100000)
        self.dims.setSpecialValueText(tr("nessuna (tag singolo)"))
        self.dims.setToolTip(tr("Numero di elementi per creare un array (0 = tag singolo)"))
        self.scope = QComboBox(self)
        self._scopes = [("Controller", "")] + [("Program", p.name) for p in doc.programs]
        for kind, owner in self._scopes:
            self.scope.addItem("Controller" if kind == "Controller" else tr("Programma {name}", name=owner))
        if default_scope in self._scopes:
            self.scope.setCurrentIndex(self._scopes.index(default_scope))
        self.desc = QLineEdit(self)
        self.desc.setPlaceholderText(tr("facoltativa"))
        form.addRow(tr("Nome"), self.name)
        form.addRow(tr("Tipo di dato"), self.type)
        form.addRow(tr("Dimensione array"), self.dims)
        form.addRow(tr("Ambito (scope)"), self.scope)
        form.addRow(tr("Descrizione"), self.desc)
        lay.addLayout(form)
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {THEME.css('err_text')};")
        lay.addWidget(self.error)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                        self)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Crea tag"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(trc("button", "Annulla"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        for sig in (self.name.textChanged, self.type.currentTextChanged, self.scope.currentIndexChanged):
            sig.connect(self._check)
        self._check()
        (self.type if name else self.name).setFocus()

    def spec(self) -> TagSpec:
        kind, owner = self._scopes[self.scope.currentIndex()]
        return TagSpec(self.name.text().strip(), self.type.currentText().strip(), kind, owner,
                       self.desc.text().strip(), self.dims.value())

    def _check(self, *_) -> None:
        err = validate(self.doc, self.spec(), self.pending)
        self.error.setText(err or "")
        self.error.setVisible(bool(err))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(err is None)
