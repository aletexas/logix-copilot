"""Editor degli operandi di un'istruzione: un campo per parametro, completamento dei nomi dei tag."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout

from i18n import tr, trc
from l5x.instructions import lookup


class OperandDialog(QDialog):
    def __init__(self, parent, mnemonic: str, labels: list[str], values: list[str], tag_names: list[str],
                 describe: Callable[[str], str | None], value_of: Callable[[str], str | None] | None = None, is_aoi: bool = False):
        super().__init__(parent)
        d = None if is_aoi else lookup(mnemonic)
        title = f"{mnemonic}" + (f" — {d.title}" if d is not None and d.title else "")
        self.setWindowTitle(tr("Operandi {title}", title=title))
        self.setMinimumWidth(520)
        self.describe = describe
        self.value_of = value_of or (lambda op: None)
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{mnemonic}</b>" + (f" &nbsp; <span style='color:#777'>{d.title}</span>"
                                               if d is not None and d.title else ""))
        lay.addWidget(head)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        comp = QCompleter(sorted(set(tag_names), key=str.lower), self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.edits: list[QLineEdit] = []
        self.hints: list[QLabel] = []
        for lab, val in zip(labels, values):
            ed = QLineEdit(val, self)
            ed.setCompleter(comp)
            ed.setPlaceholderText("?")
            hint = QLabel(self)
            hint.setStyleSheet("color: #4a6b4a; font-style: italic;")
            ed.textChanged.connect(lambda _t, ed=ed, hint=hint: self._hint(ed, hint))
            self._hint(ed, hint)
            form.addRow(lab or tr("Operando"), ed)
            form.addRow("", hint)
            self.edits.append(ed)
            self.hints.append(hint)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Applica"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(trc("button", "Annulla"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        if self.edits:
            first = next((e for e in self.edits if e.text().strip() in ("", "?")), self.edits[0])
            first.setFocus()
            first.selectAll()

    def _hint(self, ed: QLineEdit, hint: QLabel) -> None:
        t = ed.text().strip()
        parts = []
        if t and t != "?" and (t[0].isalpha() or t[0] == "_"):
            d = self.describe(t)
            v = self.value_of(t)
            if d:
                parts.append(d.replace("\n", " "))
            if v is not None:
                parts.append(tr("valore nel file: {v}", v=v))
        hint.setText(" · ".join(parts))
        hint.setVisible(bool(parts))

    def operands(self) -> list[str]:
        return [e.text().strip() or "?" for e in self.edits]
