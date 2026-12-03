"""Area centrale quando non c'è nessuna scheda aperta: cosa fare adesso."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from i18n import tr
from version import version_label

from .theme import UI_FONT


class WelcomePage(QWidget):
    openRequested = Signal()
    pathRequested = Signal(str)
    routineRequested = Signal(object)
    tourRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(48, 40, 48, 40)
        outer.addStretch(1)
        box = QWidget(self)
        # larghezza fissa: così il testo che va a capo riceve l'altezza giusta (prima veniva compresso)
        box.setFixedWidth(600)
        lay = QVBoxLayout(box)
        lay.setSpacing(10)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        self.title = QLabel(box)
        f = QFont(UI_FONT)
        f.setPointSizeF(15)
        f.setBold(True)
        self.title.setFont(f)
        self.title.setWordWrap(True)
        self.subtitle = QLabel(box)
        self.subtitle.setWordWrap(True)
        self.subtitle.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding)
        sf = QFont(UI_FONT)
        sf.setPointSizeF(10)
        self.subtitle.setFont(sf)
        self.open_btn = QPushButton(tr("Apri un file L5X…"), box)
        self.open_btn.setMinimumHeight(30)
        self.open_btn.clicked.connect(self.openRequested.emit)
        # link discreto al tour guidato (al primo avvio si apre da solo; qui per chi l'ha saltato)
        self.tour_btn = QPushButton(tr("Prima volta qui? Fai il tour guidato"), box)
        self.tour_btn.setFlat(True)
        self.tour_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tour_btn.setStyleSheet("QPushButton { color: palette(link); border: none; padding: 0; text-align: left; }"
                                    "QPushButton:hover { text-decoration: underline; }")
        self.tour_btn.clicked.connect(self.tourRequested.emit)
        self.list_title = QLabel(box)
        lf = QFont(UI_FONT)
        lf.setBold(True)
        self.list_title.setFont(lf)
        self.items = QListWidget(box)
        self.items.setMaximumHeight(240)
        self.items.itemActivated.connect(self._activate)
        self.items.itemClicked.connect(self._activate)
        for w in (self.title, self.subtitle, self.open_btn, self.tour_btn, self.list_title, self.items):
            lay.addWidget(w)
        lay.setAlignment(self.open_btn, Qt.AlignmentFlag.AlignLeft)
        lay.setAlignment(self.tour_btn, Qt.AlignmentFlag.AlignLeft)
        row = QVBoxLayout()
        row.addWidget(box, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addLayout(row)
        outer.addStretch(2)
        # versione in basso a destra, in grigio (disabilitata = colore attenuato del tema)
        self.version = QLabel(f"Logix Copilot {version_label()}", self)
        self.version.setEnabled(False)
        outer.addWidget(self.version, 0, Qt.AlignmentFlag.AlignRight)

    def show_start(self, recent: list[str]) -> None:
        """Nessun file aperto."""
        self.title.setText(tr("Nessun file aperto"))
        self.subtitle.setText(tr("Apri un file .L5X esportato da Studio 5000 (Ctrl+O) oppure trascinalo in questa "
                                 "finestra. Il file non viene mai bloccato: puoi continuare a modificarlo con altri "
                                 "programmi mentre è aperto qui."))
        self.open_btn.show()
        self.tour_btn.show()
        self.items.clear()
        for p in recent:
            it = QListWidgetItem(os.path.basename(p))
            it.setToolTip(p)
            it.setData(Qt.ItemDataRole.UserRole, ("path", p))
            self.items.addItem(it)
        self.list_title.setText(tr("File recenti"))
        self.list_title.setVisible(bool(recent))
        self.items.setVisible(bool(recent))

    def show_file(self, name: str, summary: str, changed: list) -> None:
        """File aperto ma nessuna scheda: guida al primo passo e scorciatoie alle routine cambiate."""
        self.title.setText(name)
        self.subtitle.setText(summary + tr("\n\nApri una routine con un doppio clic nell'albero a sinistra. "
                                           "F8 porta al prossimo rung cambiato; Ctrl+Maiusc+F cerca in tutto il progetto."))
        self.open_btn.hide()
        self.tour_btn.hide()
        self.items.clear()
        for key, label in changed:
            it = QListWidgetItem(label)
            it.setData(Qt.ItemDataRole.UserRole, ("routine", key))
            self.items.addItem(it)
        self.list_title.setText(tr("Routine cambiate nell'ultimo aggiornamento"))
        self.list_title.setVisible(bool(changed))
        self.items.setVisible(bool(changed))

    def _activate(self, item: QListWidgetItem) -> None:
        kind, val = item.data(Qt.ItemDataRole.UserRole)
        if kind == "path":
            self.pathRequested.emit(val)
        else:
            self.routineRequested.emit(val)
