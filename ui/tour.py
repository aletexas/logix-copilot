"""Tour guidato: la finestra, i pulsanti, i colori, Claude e le scorciatoie.

Si apre da solo al primo avvio (impostazione "tour_version") e sempre da ? → Tour guidato.
I colori, le icone e le etichette della legenda sono quelli veri dell'app (tema chiaro o scuro).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPalette, QPen, QShortcut
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from appinfo import APP_NAME
from i18n import N_, tr

from .icons import app_icon, toolbar_icon
from .routine_tab import LEGEND
from .theme import MONO_FONT, THEME, UI_FONT

TOUR_VERSION = 1  # da aumentare quando il tour cambia molto: lo rivede anche chi l'ha già visto

# Scorciatoie mostrate nell'ultima pagina: (tasti come li scrive QKeySequence, descrizione, azioni che le
# definiscono). "a_x" è un'azione della finestra, "tab.a_x" della scheda routine, None un tasto gestito
# altrove: i test verificano che i tasti scritti qui siano quelli veri.
SHORTCUTS = [
    (N_("File e navigazione"), [
        (("Ctrl+O",), N_("Apri un file L5X"), ("a_open",)),
        (("Ctrl+S",), N_("Salva (solo le routine modificate)"), ("a_save",)),
        (("F5",), N_("Rileggi il file dal disco"), ("a_refresh",)),
        (("F8", "Shift+F8"), N_("Differenza successiva / precedente"), ("a_next", "a_prev")),
        (("Ctrl+Shift+F",), N_("Cerca in tutto il progetto"), ("a_search",)),
        (("Ctrl+F", "Ctrl+H"), N_("Cerca / sostituisci nella routine ST (nell'albero: filtra)"),
         ("a_find", "a_replace")),
        (("Ctrl+T",), N_("Elenco dei tag"), ("a_tags",)),
        (("Ctrl+U",), N_("XML della routine"), ("a_xml",)),
        (("Ctrl+Z", "Ctrl+Y"), N_("Annulla / ripeti"), ("a_undo", "a_redo")),
    ]),
    (N_("Ladder"), [
        (("Return",), N_("Modifica il testo del rung"), ("tab.a_edit",)),
        (("F2",), N_("Modifica gli operandi dell'istruzione"), ("tab.a_operands",)),
        (("Ctrl+M",), N_("Modifica il commento del rung"), ("tab.a_comment",)),
        (("Insert", "Shift+Insert"), N_("Nuovo rung sotto / sopra"), ("tab.a_add_below", "tab.a_add_above")),
        (("Ctrl+D",), N_("Duplica"), ("tab.a_dup",)),
        (("Delete",), N_("Elimina l'elemento selezionato (o il rung)"), ("tab.a_del",)),
        (("Alt+Up", "Alt+Down"), N_("Sposta il rung su / giù"), ("tab.a_up", "tab.a_down")),
        (("Ctrl+B",), N_("Metti in parallelo (crea un ramo)"), ("tab.a_parallel",)),
        (("Ctrl+C", "Ctrl+V"), N_("Copia / incolla elementi o rung"), (None, "tab.a_paste")),
        (("Ctrl+Wheel", "Ctrl+0"), N_("Zoom / zoom al 100%"), (None, "a_zoom_reset")),
    ]),
    (N_("Claude"), [
        (("Ctrl+Alt+T",), N_("Apri il terminale"), ("a_terminal",)),
        (("Ctrl+Alt+C",), N_("Invia la selezione a Claude"), ("a_send",)),
    ]),
]

# nomi dei tasti come sono scritti sulla tastiera italiana (in inglese tornano quelli di Qt)
KEY_NAMES = {"Shift": N_("Maiusc"), "Delete": N_("Canc"), "Insert": "Ins", "Return": N_("Invio"),
             "Up": N_("Su"), "Down": N_("Giù"), "Wheel": N_("rotella")}


def key_label(seq: str) -> str:
    """"Shift+Insert" -> "Maiusc+Ins" (in italiano)."""
    return "+".join(tr(KEY_NAMES[k]) if k in KEY_NAMES else k for k in seq.split("+"))


def _accent() -> QColor:
    return THEME.selection_border


def _label(html: str, parent=None) -> QLabel:
    lbl = QLabel(html, parent)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setWordWrap(True)
    lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    return lbl


def _badge(n: int, parent=None) -> QLabel:
    """Numero nel cerchio, uguale a quelli disegnati nello schema della finestra."""
    b = QLabel(str(n), parent)
    b.setFixedSize(22, 22)
    b.setAlignment(Qt.AlignmentFlag.AlignCenter)
    b.setStyleSheet(f"background: {_accent().name()}; color: white; border-radius: 11px; font-weight: bold;")
    return b


def _keycap(text: str, parent=None) -> QLabel:
    k = QLabel(text, parent)
    k.setStyleSheet("border: 1px solid palette(mid); border-bottom-width: 2px; border-radius: 4px; "
                    "background: palette(button); padding: 1px 6px; font-weight: 600;")
    k.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # non si allunga se il testo va a capo
    return k


class _LayoutSketch(QWidget):
    """Schema della finestra principale con i numeri della legenda accanto."""


    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(300, 226)

    def rects(self) -> list[QRectF]:
        w = self.width()
        return [QRectF(6, 6, w - 12, 20),       # 1 barra principale
                QRectF(6, 29, w - 12, 16),      # 2 palette delle istruzioni
                QRectF(6, 48, 80, 122),         # 3 albero del progetto
                QRectF(90, 48, w - 96, 122),    # 4 schede
                QRectF(6, 173, w - 12, 30),     # 5 pannello in basso
                QRectF(6, 206, w - 12, 14)]     # 6 barra di stato

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        mid = pal.color(QPalette.ColorRole.Mid)
        base = pal.color(QPalette.ColorRole.Base)
        faint = pal.color(QPalette.ColorRole.PlaceholderText)
        p.setPen(QPen(mid, 1))
        p.setBrush(pal.color(QPalette.ColorRole.Window))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)
        r = self.rects()
        for k, rect in enumerate(r):
            p.setPen(QPen(mid, 1))
            p.setBrush(base if k in (2, 3, 4) else pal.color(QPalette.ColorRole.Window))
            p.drawRoundedRect(rect, 3, 3)
        # 1: le icone vere della barra
        x = r[0].left() + 4
        for name in ("open", "save", "reload", "diff_prev", "diff_next", "accept", "follow"):
            toolbar_icon(name, THEME.dark).paint(p, int(x), int(r[0].top() + 3), 14, 14)
            x += 19
        # 2: istruzioni della palette
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(faint)
        for k in range(9):
            p.drawRoundedRect(QRectF(r[1].left() + 5 + k * 17, r[1].top() + 4, 12, 8), 2, 2)
        # 3: albero rientrato
        p.setPen(QPen(faint, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        y = r[2].top() + 10
        for indent, length in ((0, 46), (8, 40), (16, 34), (16, 42), (8, 44), (16, 30), (16, 38), (0, 50)):
            p.drawLine(QPointF(r[2].left() + 6 + indent, y), QPointF(r[2].left() + 6 + indent + length, y))
            y += 13
        # 4: due schede e una ladder con un rung cambiato su disco e uno proposto da Claude
        t = r[3]
        p.setPen(QPen(mid, 1))
        p.setBrush(pal.color(QPalette.ColorRole.Window))
        p.drawRect(QRectF(t.left() + 4, t.top() + 4, 44, 11))
        p.setBrush(base)
        p.drawRect(QRectF(t.left() + 50, t.top() + 4, 44, 11))
        p.setPen(QPen(_accent(), 2))
        p.drawLine(QPointF(t.left() + 50, t.top() + 4), QPointF(t.left() + 94, t.top() + 4))
        left, right = t.left() + 12, t.right() - 24
        top = t.top() + 22
        rows = [(None, None), ("modified", "modified_mark"), ("c_added", "claude_mark"), (None, None)]
        for k, (fill, mark) in enumerate(rows):
            yy = top + 8 + k * 24
            if fill:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(THEME.status_fill(fill))
                p.drawRect(QRectF(left, yy - 10, right - left, 20))
                p.setBrush(getattr(THEME, mark))
                p.drawRect(QRectF(left - 4, yy - 10, 3, 20))
            p.setPen(QPen(THEME.wire, 1.2))
            p.drawLine(QPointF(left, yy), QPointF(right, yy))
            for cx in (left + 24, left + 62):  # contatti
                p.setBrush(base if not fill else THEME.status_fill(fill))
                p.drawRect(QRectF(cx, yy - 5, 8, 10))
            p.drawEllipse(QRectF(right - 22, yy - 5, 10, 10))  # bobina
        p.setPen(QPen(THEME.rail, 2))
        p.drawLine(QPointF(left, top - 2), QPointF(left, top + 82))
        p.drawLine(QPointF(right, top - 2), QPointF(right, top + 82))
        # 5: tre schede del pannello in basso
        b = r[4]
        p.setPen(QPen(mid, 1))
        for k in range(3):
            p.setBrush(base if k == 2 else pal.color(QPalette.ColorRole.Window))
            p.drawRect(QRectF(b.left() + 4 + k * 40, b.top() + 3, 38, 9))
        # 6: barra di stato con ● Claude
        s = r[5]
        p.setPen(QPen(faint, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(s.left() + 6, s.center().y()), QPointF(s.left() + 90, s.center().y()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#7a5af5"))
        p.drawEllipse(QPointF(s.right() - 60, s.center().y()), 3, 3)
        p.setBrush(QColor("#2e7d32"))
        p.drawEllipse(QPointF(s.right() - 24, s.center().y()), 3, 3)
        # numeri della legenda
        f = QFont(UI_FONT)
        f.setBold(True)
        f.setPixelSize(10)
        p.setFont(f)
        for k, rect in enumerate(r):
            c = QPointF(rect.right() - 9, rect.center().y()) if rect.height() < 40 else QPointF(rect.right() - 11,
                                                                                               rect.top() + 11)
            p.setPen(QPen(pal.color(QPalette.ColorRole.Window), 1.5))
            p.setBrush(_accent())
            p.drawEllipse(c, 8, 8)
            p.setPen(QColor("white"))
            p.drawText(QRectF(c.x() - 8, c.y() - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, str(k + 1))
        p.end()


class _Dots(QWidget):
    """Un pallino per pagina; un clic su un pallino porta a quella pagina."""

    clicked = Signal(int)
    STEP = 16

    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        self.count = count
        self.current = 0
        self.setFixedSize(count * self.STEP, 16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_current(self, i: int) -> None:
        self.current = i
        self.update()

    def mousePressEvent(self, e):
        i = int(e.position().x() // self.STEP)
        if 0 <= i < self.count:
            self.clicked.emit(i)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(self.count):
            p.setBrush(_accent() if i == self.current else self.palette().color(QPalette.ColorRole.Mid))
            r = 4.5 if i == self.current else 3.5
            p.drawEllipse(QPointF(i * self.STEP + self.STEP / 2, 8), r, r)
        p.end()


class TourDialog(QDialog):
    """Tour a pagine: Avanti/Indietro, pallini per saltare a una pagina, Salta per chiudere."""

    def __init__(self, parent=None, start: int = 0):
        super().__init__(parent)
        self.setWindowTitle(tr("Tour guidato — {app}", app=APP_NAME))
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.resize(840, 570)
        self.setMinimumSize(680, 500)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 20, 28, 16)
        outer.setSpacing(10)
        self.step = QLabel(self)
        self.step.setEnabled(False)  # colore attenuato del tema
        self.title = QLabel(self)
        tf = QFont(UI_FONT)
        tf.setPointSizeF(15)
        tf.setBold(True)
        self.title.setFont(tf)
        outer.addWidget(self.step)
        outer.addWidget(self.title)

        self.pages: list[tuple[str, QWidget]] = [
            (tr("Benvenuto in {app}", app=APP_NAME), self._page_welcome()),
            (tr("La finestra"), self._page_window()),
            (tr("I pulsanti della barra"), self._page_buttons()),
            (tr("Colori, salvataggio e modifiche su disco"), self._page_colors()),
            (tr("Collegare Claude"), self._page_connect()),
            (tr("Come Claude gestisce le tue richieste"), self._page_requests()),
            (tr("Scorciatoie da tastiera"), self._page_shortcuts()),
        ]
        self.stack = QStackedWidget(self)
        for _, w in self.pages:
            sa = QScrollArea(self.stack)  # testo lungo o caratteri grandi: si scorre invece di tagliare
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setWidget(w)
            self.stack.addWidget(sa)
        outer.addWidget(self.stack, 1)

        line = QFrame(self)
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        outer.addWidget(line)
        foot = QHBoxLayout()
        self.dots = _Dots(len(self.pages), self)
        self.dots.clicked.connect(self.go)
        self.b_skip = QPushButton(tr("Salta il tour"), self)
        self.b_back = QPushButton(tr("Indietro"), self)
        self.b_next = QPushButton(self)
        for b in (self.b_skip, self.b_back):
            b.setAutoDefault(False)  # Invio = Avanti
        self.b_next.setDefault(True)
        self.b_next.setMinimumWidth(110)
        self.b_skip.clicked.connect(self.reject)
        self.b_back.clicked.connect(lambda: self.go(self.current - 1))
        self.b_next.clicked.connect(self.next)
        foot.addWidget(self.dots)
        foot.addStretch(1)
        foot.addWidget(self.b_skip)
        foot.addWidget(self.b_back)
        foot.addWidget(self.b_next)
        outer.addLayout(foot)
        # frecce come scorciatoie: con il focus su un pulsante il tasto non arriverebbe al dialogo
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, self.next)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, lambda: self.go(self.current - 1))
        self.current = 0
        self.go(start)

    # ------------------------------------------------------------ navigazione
    @property
    def last(self) -> bool:
        return self.current == len(self.pages) - 1

    def go(self, i: int) -> None:
        self.current = max(0, min(len(self.pages) - 1, i))
        self.stack.setCurrentIndex(self.current)
        self.title.setText(self.pages[self.current][0])
        self.step.setText(tr("Passo {n} di {tot}", n=self.current + 1, tot=len(self.pages)))
        self.dots.set_current(self.current)
        self.b_back.setEnabled(self.current > 0)
        self.b_skip.setVisible(not self.last)
        self.b_next.setText(tr("Inizia") if self.last else tr("Avanti"))
        self.b_next.setFocus()

    def next(self) -> None:
        if self.last:
            self.accept()
        else:
            self.go(self.current + 1)


    # ------------------------------------------------------------ pagine
    @staticmethod
    def _column(*widgets) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 8, 4)
        lay.setSpacing(12)
        for x in widgets:
            if isinstance(x, QWidget):
                lay.addWidget(x)
            else:
                lay.addLayout(x)
        lay.addStretch(1)
        return w

    def _page_welcome(self) -> QWidget:
        return self._column(_label(tr(
            "<p>{app} mostra e modifica la logica dei file <b>.L5X</b> esportati da Studio 5000 (ladder e "
            "testo strutturato) e lavora fianco a fianco con <b>Claude</b>, che vede quello che stai guardando "
            "e può proporti modifiche.</p>"
            "<ul>"
            "<li>Il file <b>non viene mai bloccato</b>: puoi modificarlo con altri programmi, o farlo modificare "
            "a Claude, mentre è aperto qui.</li>"
            "<li>Al salvataggio cambiano <b>solo le routine che hai modificato</b>; il resto del file resta "
            "identico.</li>"
            "<li>Quando il file cambia su disco l'app lo ricarica e ti mostra <b>cosa è cambiato</b>.</li>"
            "</ul>"
            "<p><b>Per iniziare</b>: Ctrl+O, trascina un file .L5X nella finestra oppure scegline uno dai file "
            "recenti.</p>"
            "<p>Il tour dura un paio di minuti: frecce ← → o Invio per andare avanti. Puoi rivederlo quando vuoi da "
            "<i>? → Tour guidato</i>. La lingua si cambia da <i>Visualizza → Lingua / Language</i>.</p>",
            app=APP_NAME)))

    def _page_window(self) -> QWidget:
        items = [
            tr("<b>Barra principale</b>: apri, salva, ricarica, differenze, Segui Claude (pagina successiva)."),
            tr("<b>Palette delle istruzioni</b>: trascina un'istruzione sul filo di un rung, oppure un clic la "
               "inserisce dopo l'elemento selezionato. <i>Altre…</i> le elenca tutte, AOI comprese."),
            tr("<b>Albero del progetto</b>, organizzato come il Controller Organizer: doppio clic su una routine "
               "per aprirla, sui tag del controller per l'elenco dei tag. Ctrl+F filtra per nome."),
            tr("<b>Schede</b>: una per routine (ladder o ST), più elenchi dei tag e tipi di dato. Clic destro su "
               "una scheda per chiuderne tante insieme."),
            tr("<b>Pannello in basso</b>: Messaggi, Ricerca / riferimenti incrociati e Terminale. È chiuso "
               "all'avvio: si apre col pulsante <i>Messaggi</i> nella barra di stato o da solo con una ricerca; "
               "trascina il bordo per ridimensionarlo."),
            tr("<b>Barra di stato</b>: file aperto, versione di Logix Designer del file, <b>● Claude</b> quando il "
               "collegamento è attivo e lo stato del file (sincronizzato, modifiche non salvate, modificato "
               "esternamente)."),
        ]
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        for k, text in enumerate(items):
            grid.addWidget(_badge(k + 1), k, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(_label(text), k, 1)
        grid.setColumnStretch(1, 1)
        row = QHBoxLayout()
        row.setSpacing(20)
        sketch = _LayoutSketch()
        row.addWidget(sketch, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(grid, 1)
        tip = _label(tr("Passa il mouse su un pulsante o una voce di menu per una spiegazione; il clic destro su "
                        "rung, istruzioni, tag e schede apre i comandi di quell'elemento."))
        tip.setEnabled(False)
        return self._column(row, tip)

    def _page_buttons(self) -> QWidget:
        rows = [
            (("open",), tr("Apri"), tr("Apre un file L5X (Ctrl+O). Puoi anche trascinarlo nella finestra.")),
            (("save",), tr("Salva"),
             tr("Rilegge il file e scrive solo le routine che hai modificato (Ctrl+S). Se una di queste è cambiata "
                "anche su disco ti mostra le differenze e ti chiede quale versione tenere. Prima del primo "
                "salvataggio fa una copia in <i>.logix_copilot_backup</i>.")),
            (("reload",), tr("Ricarica"),
             tr("Rilegge il file dal disco (F5). Con l'aggiornamento automatico (menu <i>File</i>, attivo di "
                "serie) lo fa da solo appena il file cambia.")),
            (("diff_prev", "diff_next"), tr("Differenza precedente / successiva"),
             tr("Salta tra i rung e le righe cambiati in tutto il progetto, passando da una routine all'altra "
                "(Maiusc+F8 / F8).")),
            (("accept",), tr("Accetta modifiche"),
             tr("Dà l'ok alle modifiche arrivate dal disco e toglie i loro colori. Le tue modifiche non salvate "
                "restano evidenziate.")),
            (("follow",), tr("Segui Claude"),
             tr("Acceso: la vista va dove lavora Claude. Spento: resti dove sei e le sue proposte arrivano in "
                "secondo piano. Attivo solo con Claude collegato.")),
        ]
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        for k, (icons, name, text) in enumerate(rows):
            ic = QWidget()
            il = QHBoxLayout(ic)
            il.setContentsMargins(0, 0, 0, 0)
            il.setSpacing(2)
            for n in icons:
                lbl = QLabel()
                lbl.setPixmap(toolbar_icon(n, THEME.dark).pixmap(24, 24))
                il.addWidget(lbl)
            il.addStretch(1)
            ic.setFixedWidth(54)
            grid.addWidget(ic, k, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(_label(f"<b>{name}</b><br>{text}"), k, 1)
        grid.setColumnStretch(1, 1)
        more = _label(tr("I comandi sui rung (nuovo, duplica, sposta, elimina, commento…) sono nel menu <i>Rung</i> e "
                         "nel menu del tasto destro su un rung. I comandi per Claude sono nel menu <i>Claude</i>."))
        return self._column(grid, more)

    def _page_colors(self) -> QWidget:
        intro = _label(tr("Ogni modifica ha il suo colore, così vedi sempre chi ha cambiato cosa. La legenda compare "
                          "anche in alto in ogni routine, solo con i colori presenti."))
        cols = [(tr("Cambiato su disco"), ("added", "modified", "deleted")),
                (tr("Modificato da te (non salvato)"), ("l_added", "l_modified", "l_deleted")),
                (tr("Proposto da Claude (non salvato)"), ("c_added", "c_modified", "c_deleted"))]
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        for c, (head, states) in enumerate(cols):
            h = QLabel(f"<b>{head}</b>")
            grid.addWidget(h, 0, c)
            for r, st in enumerate(states):
                sw = QLabel(tr(LEGEND[st]))
                strike = "text-decoration: line-through;" if st.endswith("deleted") else ""
                sw.setStyleSheet(f"background: {THEME.status_fill(st).name()}; "
                                 f"border-left: 4px solid {THEME.status_mark(st).name()}; "
                                 f"color: {THEME.css('label_text')}; padding: 5px 8px; {strike}")
                grid.addWidget(sw, r + 1, c)
        notes = _label(tr(
            "<ul>"
            "<li><b>Su disco</b>: dopo un aggiornamento le routine cambiate hanno un pallino arancione nell'albero e "
            "sulla scheda; i colori restano finché non premi <i>Accetta modifiche</i>. La barra a sinistra del rung "
            "e lo sfondo si vedono insieme, così una tua modifica non nasconde quella arrivata dal disco.</li>"
            "<li><b>Non salvato</b> (tuo o di Claude): <b>*</b> sulla scheda e nell'albero. Ctrl+S salva, Ctrl+Z "
            "annulla.</li>"
            "<li>Se il file cambia su disco mentre hai modifiche non salvate <b>non viene ricaricato da solo</b>: un "
            "avviso in alto ti fa scegliere tra <i>Mostra differenze</i>, <i>Mantieni le mie</i> e <i>Scarta le mie "
            "e ricarica</i>.</li>"
            "<li><i>Visualizza → Valori dal file</i>: pallino verde sui contatti veri e sulle bobine eccitate, valori "
            "sotto i box. Sono i valori al momento dell'esportazione, non letti dal PLC.</li>"
            "</ul>"))
        return self._column(intro, grid, notes)

    def _page_connect(self) -> QWidget:
        steps = _label(tr(
            "<p>Il modo più semplice è il <b>terminale integrato</b>:</p>"
            "<ol>"
            "<li>Apri la scheda <i>Terminale</i> nel pannello in basso (<b>Ctrl+Alt+T</b>). Parte nella cartella del "
            "file.</li>"
            "<li>Scrivi <b>claude</b> e premi Invio: parte Claude Code <b>già collegato</b> all'app. La prima volta ti "
            "chiede di accedere con il tuo account; se non è installato, il terminale mostra il comando per "
            "installarlo.</li>"
            "<li>Seleziona dei rung, delle righe ST o un tag e premi <b>Ctrl+Alt+C</b> (<i>Invia a Claude</i>, anche "
            "dal tasto destro): nel terminale compare il riferimento, <b>senza premere Invio</b>. Completa la domanda "
            "e invia.</li>"
            "</ol>"))
        term = QLabel()
        term.setTextFormat(Qt.TextFormat.RichText)
        term.setWordWrap(True)
        f = QFont(MONO_FONT)
        f.setPointSizeF(9.5)
        term.setFont(f)
        term.setStyleSheet("background: #1e1e1e; color: #d4d4d4; border-radius: 6px; padding: 10px 12px;")
        term.setText("<span style='color:#6a9955'>PS C:\\PLC&gt;</span> claude<br><br>"
                     "<span style='color:#c586c0'>&gt;</span> [Logix Copilot] MainProgram/MainRoutine, rung 3–5: "
                     + tr("perché il motore non parte?"))
        other = _label(tr(
            "<p><b>Claude Code in un altro terminale o l'app Claude desktop?</b> Dal menu <i>Claude</i>: "
            "<i>Collega Claude Code</i> accende un piccolo server locale, raggiungibile solo da questo PC (il "
            "terminale integrato lo accende da solo); poi <i>Copia comando di collegamento</i>, <i>Crea .mcp.json "
            "nella cartella del file</i> oppure <i>Configurazione per l'app Claude desktop…</i></p>"
            "<p>Quando il collegamento è attivo, nella barra di stato compare <b>● Claude</b> con l'ultima "
            "richiesta ricevuta.</p>"))
        return self._column(steps, term, other)

    def _page_requests(self) -> QWidget:
        flow = QHBoxLayout()
        flow.setSpacing(6)
        boxes = [
            (tr("1. Legge"), tr("Il file aperto, la routine attiva, i rung o le righe selezionati, i tag, le tue "
                                "modifiche non salvate; può fare uno screenshot della vista."), _accent()),
            (tr("2. Ti mostra"), tr("Apre la routine e seleziona i rung di cui parla. Con <i>Segui Claude</i> spento "
                                    "resti dove sei."), _accent()),
            (tr("3. Propone"), tr("Rung, righe ST, tag nuovi, descrizione, nome, tipo o alias di un tag. Arrivano "
                                  "come modifiche <b>non salvate</b>, colorate come proposte di Claude."),
             THEME.claude_mark),
            (tr("4. Tu decidi"), tr("Le rivedi: <b>Ctrl+S</b> le salva, <b>Ctrl+Z</b> annulla una proposta alla "
                                    "volta."), THEME.added_mark),
        ]
        for k, (head, text, color) in enumerate(boxes):
            box = QFrame()
            box.setObjectName("flowBox")
            box.setStyleSheet(f"QFrame#flowBox {{ border: 1px solid palette(mid); border-top: 3px solid "
                              f"{color.name()}; border-radius: 6px; background: palette(base); }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 10)
            hl = QLabel(f"<b>{head}</b>")
            hl.setStyleSheet(f"color: {color.name()}; border: none;")
            tl = _label(text)
            tl.setStyleSheet("border: none;")
            bl.addWidget(hl)
            bl.addWidget(tl, 1)
            flow.addWidget(box, 1)
            if k < len(boxes) - 1:
                arrow = QLabel("→")
                arrow.setEnabled(False)
                flow.addWidget(arrow, 0, Qt.AlignmentFlag.AlignVCenter)
        rules = _label(tr(
            "<p><b>Le regole</b></p>"
            "<ul>"
            "<li>Claude <b>non salva mai</b> il file: lo fai tu.</li>"
            "<li>Prima di cambiare dei rung Claude passa il testo che ha letto: se nel frattempo li hai modificati, "
            "la proposta viene rifiutata e Claude deve rileggerli.</li>"
            "<li>Nessuna proposta arriva mentre è aperta una finestra di dialogo (anche questa) o l'avviso «file "
            "cambiato su disco».</li>"
            "<li>Le proposte usano i nomi delle istruzioni della versione del file (es. MOV fino alla v35, MOVE dalla "
            "v36); sui file aperti in sola lettura vengono rifiutate.</li>"
            "<li>Nel terminale integrato le letture sono già permesse; per ogni proposta Claude Code ti chiede "
            "conferma.</li>"
            "<li><i>Claude → Consenti a Claude di proporre modifiche</i> le spegne del tutto: Claude resta in sola "
            "lettura.</li>"
            "<li>Con <i>Segui Claude</i> spento la proposta arriva nella sua scheda in secondo piano, con un messaggio "
            "nella barra di stato: F8 ti ci porta.</li>"
            "</ul>"))
        return self._column(flow, rules)

    def _page_shortcuts(self) -> QWidget:
        def group(title: str, rows) -> QWidget:
            w = QWidget()
            g = QGridLayout(w)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(12)
            g.setVerticalSpacing(5)
            h = QLabel(f"<b>{tr(title)}</b>")
            g.addWidget(h, 0, 0, 1, 2)
            for r, (keys, text, _checks) in enumerate(rows, start=1):
                kw = QWidget()
                kl = QHBoxLayout(kw)
                kl.setContentsMargins(0, 0, 0, 0)
                kl.setSpacing(4)
                for i, k in enumerate(keys):
                    if i:
                        sep = QLabel("/")
                        sep.setEnabled(False)
                        kl.addWidget(sep)
                    kl.addWidget(_keycap(key_label(k)))
                kl.addStretch(1)
                g.addWidget(kw, r, 0, Qt.AlignmentFlag.AlignTop)
                g.addWidget(_label(tr(text)), r, 1)
            g.setColumnStretch(1, 1)
            return w

        (nav_t, nav), (lad_t, lad), (cl_t, cl) = SHORTCUTS
        left = QVBoxLayout()
        left.setSpacing(18)
        left.addWidget(group(nav_t, nav))
        left.addWidget(group(cl_t, cl))
        left.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(group(lad_t, lad))
        right.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(28)
        row.addLayout(left, 1)
        row.addLayout(right, 1)
        note = _label(tr("Mentre il terminale ha il focus i tasti vanno al terminale, non all'app (Ctrl+C copia se c'è "
                         "testo selezionato, altrimenti interrompe). Nei menu ogni voce mostra la sua scorciatoia."))
        note.setEnabled(False)
        return self._column(row, note)
