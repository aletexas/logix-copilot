"""Palette delle istruzioni: si trascinano sul filo di un rung, oppure un clic inserisce dopo la selezione."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QSize, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QInputDialog, QToolBar, QToolButton

from l5x.instructions import CATALOG, Dialect, dialect_for

from i18n import N_, tr

from .icons import toolbar_icon
from .ladder_view import MIME_NEW

# istruzioni mostrate con il simbolo ladder invece della sigla
SYMBOLS = ("XIC", "XIO", "OTE", "OTL", "OTU", "Ramo")

# gruppi come nella barra delle istruzioni di Studio 5000 (le più usate); i nomi sono quelli IEC (v36 e successive):
# per i file più vecchi la palette li mostra con la grafia classica (MOVE -> MOV...)
GROUPS = [
    ("Bit", ["XIC", "XIO", "OTE", "OTL", "OTU", "ONS", "Ramo"]),
    ("Timer/Contatori", ["TON", "TOF", "RTO", "CTU", "CTD", "RES"]),
    ("Confronto", ["EQ", "NE", "GT", "GE", "LT", "LE", "LIMIT"]),
    ("Calcolo/Spostamento", ["MOVE", "COP", "ADD", "SUB", "MUL", "DIV", "CPT"]),
    ("Programma", ["JSR", "NOP"]),
]

TIPS = {"Ramo": N_("Ramo parallelo: trascinalo sul filo; per mettere in parallelo un'istruzione esistente "
                   "selezionala e usa 'Metti in parallelo'")}


def shown_name(mnemonic: str, dialect: Dialect) -> str:
    """Il nome da mostrare nel dialetto del file (Ramo e gli altri nomi non rinominati restano come sono)."""
    return dialect.wrong_spelling(mnemonic) or mnemonic


class PaletteButton(QToolButton):
    def __init__(self, mnemonic: str, parent=None):
        super().__init__(parent)
        self.base = mnemonic  # nome IEC di GROUPS; self.mnemonic è quello mostrato (dipende dal file)
        self.setAutoRaise(True)
        self._start = None
        self.set_dialect(dialect_for(None))

    def set_dialect(self, dialect: Dialect) -> None:
        self.mnemonic = mn = shown_name(self.base, dialect)
        self.setText(mn)
        d = CATALOG.get(mn)
        tip = tr(TIPS[mn]) if mn in TIPS else (f"{mn} — {d.title}" if d is not None and d.title else mn)
        self.setToolTip(tip + tr("\nTrascina sul rung, oppure clic per inserire dopo l'elemento selezionato"))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._start = e.position()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._start is not None and (e.buttons() & Qt.MouseButton.LeftButton) and \
                (e.position() - self._start).manhattanLength() >= QApplication.startDragDistance():
            self._start = None
            self.setDown(False)
            md = QMimeData()
            md.setData(MIME_NEW, self.mnemonic.encode())
            drag = QDrag(self)
            drag.setMimeData(md)
            drag.setPixmap(self.grab())
            drag.exec(Qt.DropAction.CopyAction)
            return
        super().mouseMoveEvent(e)


class InstructionPalette(QToolBar):
    instructionClicked = Signal(str)

    def __init__(self, parent=None, aoi_names=lambda: []):
        super().__init__(tr("Istruzioni"), parent)
        self.setObjectName("toolbar_instructions")
        self.setIconSize(QSize(20, 20))  # come la barra principale
        self.aoi_names = aoi_names
        self.dialect: Dialect = dialect_for(None)  # senza file: nomi IEC
        self.buttons: list[PaletteButton] = []
        for k, (_group, names) in enumerate(GROUPS):
            if k:
                self.addSeparator()
            for mn in names:
                b = PaletteButton(mn, self)
                b.clicked.connect(lambda _=False, b=b: self.instructionClicked.emit(b.mnemonic))
                self.addWidget(b)
                self.buttons.append(b)
        self.addSeparator()
        more = QToolButton(self)
        more.setText(tr("Altre…"))
        more.setToolTip(tr("Scegli un'altra istruzione o una Add-On Instruction del progetto"))
        more.setAutoRaise(True)
        more.clicked.connect(self._more)
        self.addWidget(more)
        self.more_button = more

    def set_dialect(self, dialect: Dialect) -> None:
        """Mostra i nomi della versione di Logix Designer del file aperto (chiamato a ogni apertura/ricarica)."""
        self.dialect = dialect
        for b in self.buttons:
            b.set_dialect(dialect)

    def apply_icons(self, dark: bool) -> None:
        """Simbolo ladder a colori al posto della sigla per le istruzioni di bit (versione del tema)."""
        for b in self.buttons:
            if b.mnemonic in SYMBOLS:
                b.setIcon(toolbar_icon(b.mnemonic, dark))
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

    def set_enabled(self, on: bool) -> None:
        for b in self.buttons:
            b.setEnabled(on)
        self.more_button.setEnabled(on)

    def _more(self) -> None:
        names = self.dialect.mnemonics() + sorted(self.aoi_names(), key=str.lower)
        mn, ok = QInputDialog.getItem(self, tr("Inserisci istruzione"), tr("Istruzione o AOI:"), names, 0, True)
        if ok and mn.strip():
            self.instructionClicked.emit(mn.strip())
