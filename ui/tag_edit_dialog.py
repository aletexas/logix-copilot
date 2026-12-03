"""Finestra di modifica di un tag: nome, descrizione, tipo di dato, alias, costante, accesso esterno.

Le modifiche restano in memoria fino al salvataggio (Ctrl+S); rinominando un tag
si aggiornano anche i rung, le righe ST e gli alias che lo usano.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QVBoxLayout)

from i18n import tr, trc
from l5x.document import primary_text
from l5x.errors import L5XError
from l5x.tag_change import EXTERNAL_ACCESS, TagChange, find_tag_x
from l5x.tag_edit import COMMON_TYPES

from .theme import THEME


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class TagEditDialog(QDialog):
    def __init__(self, parent, session, scope: tuple[str, str], name: str):
        """name: nome attuale del tag (con le eventuali rinomine non ancora salvate)."""
        super().__init__(parent)
        self.setWindowTitle(tr("Modifica tag {name}", name=name))
        self.setMinimumWidth(520)
        self.session = session
        self.scope = tuple(scope)
        self.cur_name = name
        doc = session.doc
        ov = session.overlay()
        tag, change, spec = ov.in_scope(self.scope, name)
        self.tag, self.spec = tag, spec
        ch = change or TagChange(self.scope[0], self.scope[1], tag.name if tag else name)
        is_alias = tag is not None and tag.tag_type == "Alias"
        x = find_tag_x(doc, ch) if tag is not None else None

        # valori attuali (file + modifiche in sospeso)
        if spec is not None:
            cur_desc, cur_type, cur_alias = spec.description, spec.data_type, None
            dims = str(spec.dimensions) if spec.dimensions else ""
        else:
            cur_desc = ch.description if ch.description is not None else primary_text(tag.description, doc.language)
            cur_type = ch.data_type or tag.data_type
            cur_alias = ch.alias_for if ch.alias_for is not None else (tag.alias_for or "")
            dims = tag.dimensions or ""
        self._initial = {"name": name, "description": cur_desc.strip(), "data_type": cur_type,
                         "alias_for": cur_alias}

        lay = QVBoxLayout(self)
        scope_label = "Controller" if self.scope[0] == "Controller" else tr("Programma {name}", name=self.scope[1])
        kind = "Alias" if is_alias else (tag.tag_type if tag is not None else "Base")
        head = QLabel(f"<b>{_esc(name)}</b> &nbsp;·&nbsp; {_esc(kind)} &nbsp;·&nbsp; {_esc(scope_label)}"
                      + (" &nbsp;·&nbsp; <i>" + tr("nuovo, da salvare") + "</i>" if spec is not None else ""))
        head.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(head)
        form = QFormLayout()
        self.name = QLineEdit(name, self)
        form.addRow(tr("Nome"), self.name)
        self.desc = QPlainTextEdit(self)
        self.desc.setPlainText(cur_desc)
        self.desc.setTabChangesFocus(True)
        self.desc.setFixedHeight(self.fontMetrics().lineSpacing() * 4 + 12)
        self.desc.setPlaceholderText(tr("Commento del tag (facoltativo)"))
        form.addRow(tr("Descrizione"), self.desc)
        self.type = QComboBox(self)
        self.type.setEditable(True)
        types = COMMON_TYPES + sorted({d.name for d in doc.datatypes} | {a.name for a in doc.aois}, key=str.lower)
        if cur_type and cur_type not in types:
            types = [cur_type] + types
        self.type.addItems(types)
        self.type.setCurrentText(cur_type or "")
        comp = QCompleter(types, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.type.setCompleter(comp)
        self.alias = QLineEdit(cur_alias or "", self)
        self.alias.setVisible(is_alias)
        if is_alias:
            self.alias.setPlaceholderText(tr("es. Local:1:I.Data.0"))
            form.addRow(tr("Alias di"), self.alias)
            self.type.setEnabled(False)
            self.type.setToolTip(tr("Il tipo di un alias è quello dell'indirizzo a cui punta"))
        form.addRow(tr("Tipo di dato"), self.type)
        if dims:
            form.addRow(tr("Dimensioni"), QLabel(dims))
        self.constant = QCheckBox(tr("Il valore non può essere cambiato dalla logica"), self)
        self.access = QComboBox(self)
        self.access.addItems(EXTERNAL_ACCESS)
        self._has_const = x is not None and x.attr("Constant") is not None and not is_alias
        self._has_access = x is not None and x.attr("ExternalAccess") is not None
        self.constant.setVisible(self._has_const)  # i campi non messi nel modulo restano nascosti
        self.access.setVisible(self._has_access)
        if self._has_const:
            self.constant.setChecked(ch.constant if ch.constant is not None else tag.constant)
            form.addRow(tr("Costante"), self.constant)
        if self._has_access:
            cur_acc = ch.external_access or tag.external_access or "Read/Write"
            if self.access.findText(cur_acc) < 0:
                self.access.addItem(cur_acc)
            self.access.setCurrentText(cur_acc)
            form.addRow(tr("Accesso esterno"), self.access)
        self._initial["constant"] = self.constant.isChecked()
        self._initial["external_access"] = self.access.currentText()
        lay.addLayout(form)

        self.refs = QLabel(self)  # cosa cambia rinominando
        self.refs.setWordWrap(True)
        self.refs.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.refs)
        self.warn = QLabel(self)
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet(f"color: {THEME.css('warn_text')};")
        lay.addWidget(self.warn)
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {THEME.css('err_text')};")
        lay.addWidget(self.error)
        info = QLabel(tr("Le modifiche vengono scritte nel file L5X al prossimo salvataggio (Ctrl+S)."))
        info.setWordWrap(True)
        info.setStyleSheet(f"color: {THEME.css('num_text')};")
        lay.addWidget(info)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                        self)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Applica"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(trc("button", "Annulla"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._check)
        for sig in (self.name.textChanged, self.type.currentTextChanged, self.alias.textChanged,
                    self.desc.textChanged, self.constant.toggled, self.access.currentTextChanged):
            sig.connect(lambda *_: self._timer.start())
        self._check()
        self.name.setFocus()
        self.name.selectAll()

    # ------------------------------------------------------------ valori
    def changes(self) -> dict:
        """Solo i campi cambiati, come argomenti di Session.edit_tag."""
        out = {}
        name = self.name.text().strip()
        if name != self._initial["name"]:
            out["new_name"] = name
        desc = self.desc.toPlainText().strip()
        if desc != self._initial["description"]:
            out["description"] = desc
        if self.type.isEnabled():
            dt = self.type.currentText().strip()
            if dt != (self._initial["data_type"] or ""):
                out["data_type"] = dt
        if self._initial["alias_for"] is not None and self.alias.text().strip() != self._initial["alias_for"]:
            out["alias_for"] = self.alias.text().strip()
        if self._has_const and self.constant.isChecked() != self._initial["constant"]:
            out["constant"] = self.constant.isChecked()
        if self._has_access and self.access.currentText() != self._initial["external_access"]:
            out["external_access"] = self.access.currentText()
        return out

    def _check(self) -> None:
        ch = self.changes()
        ok_btn = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        err, plan = None, None
        try:
            plan = self.session.edit_tag(self.scope, self.cur_name, dry_run=True, **ch) if ch else None
        except L5XError as e:
            err = str(e)
        self.error.setText(err or "")
        self.error.setVisible(bool(err))
        ok_btn.setEnabled(bool(ch) and err is None)
        # riferimenti da aggiornare
        if plan is not None:
            n_r = len(plan.routines)
            if plan.count:
                where = ", ".join(k.label() for k in plan.routines[:4]) + (" …" if n_r > 4 else "")
                what = tr("rung/righe") if plan.count != 1 else tr("rung/riga")
                routines = trc("plurale", "routine") if n_r != 1 else trc("singolare", "routine")
                txt = tr("Rinominando, vengono aggiornati <b>{count}</b> {what} in {n_r} {routines}: {where}",
                         count=plan.count, what=what, n_r=n_r, routines=routines, where=_esc(where))
            else:
                txt = tr("Nessun rung o riga ST usa questo tag: cambia solo il nome.")
            if plan.alias_changes:
                txt += "<br>" + tr("Alias aggiornati: {names}", names=_esc(", ".join(c.name for c in plan.alias_changes)))
            self.refs.setText(txt)
            self.refs.show()
        else:
            self.refs.hide()
        warns = []
        if plan is not None and plan.protected:
            warns.append(tr("Routine protette (non leggibili): {names}. Se usano il tag, vanno aggiornate in Studio 5000.",
                            names=", ".join(k.label() for k in plan.protected)))
        if "data_type" in ch and self.tag is not None:
            warns.append(tr("Cambiando il tipo, il valore iniziale del tag viene azzerato."))
        self.warn.setText("\n".join(warns))
        self.warn.setVisible(bool(warns))
