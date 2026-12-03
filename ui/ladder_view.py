"""Vista grafica ladder in stile Studio 5000, virtualizzata.

Il layout di ogni rung (ui/ladder_layout.py) si calcola una volta e resta in
cache; il disegno riguarda solo i rung visibili, quindi anche routine con
migliaia di rung restano reattive. Lo zoom scala il disegno, non il layout.
"""

from __future__ import annotations

import json
from bisect import bisect_right
from dataclasses import dataclass, field

from PySide6.QtCore import QMimeData, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QDrag, QFontMetricsF, QGuiApplication, QKeySequence, QPainter, QPen,
                           QPolygonF)
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QMenu

from i18n import tr
from l5x import rung_edit
from l5x.rll_parser import serialize

from .ladder_layout import LadderContext, PreparedRung, Row, RungLayout, assemble, partition, prepare_rung, wrap
from .theme import THEME, Theme, ladder_fonts

LEFT = 48  # area del numero di rung; la barra sinistra è a x = LEFT
LEAD = 14  # filo tra la barra sinistra e il primo elemento
RIGHT_LEAD = 14
TOP_PAD = 6
BOTTOM_PAD = 8
COMMENT_PAD = 4

MIME_NEW = "application/x-l5x-new-instruction"  # testo: mnemonico dalla palette
MIME_MOVE = "application/x-l5x-move-element"  # json: {"rung": indice, "path": [...], "leg": opzionale}
LEGS = {"bstart": "start", "bend": "end"}  # maniglie di inizio e fine ramo
# tipo di selezione per ogni zona cliccabile: "leg" = inizio di un livello del ramo (percorso del
# livello, Canc elimina solo quella riga); "bend" = fine del ramo (percorso del ramo, da cima a fondo)
SEL_KIND = {"bstart": "leg", "bend": "bend"}


class QtMetrics:
    def __init__(self, fonts):
        self.fm = {r: QFontMetricsF(f) for r, f in fonts.items()}
        self._w: dict[tuple[str, str], float] = {}

    def width(self, text: str, role: str) -> float:
        key = (text, role)
        w = self._w.get(key)
        if w is None:
            if len(self._w) > 200_000:
                self._w.clear()
            w = self._w[key] = self.fm[role].horizontalAdvance(text)
        return w

    def line_height(self, role: str) -> float:
        return self.fm[role].height()

    def elide(self, text: str, role: str, max_w: float) -> str:
        return self.fm[role].elidedText(text, Qt.TextElideMode.ElideRight, max_w)


@dataclass
class RungItem:
    number: str
    rtype: str
    text: str
    comment: str = ""
    status: str = "same"  # same | added | modified | deleted
    rung_index: int | None = None  # indice nella routine; None per i rung eliminati
    context: bool = False
    ext_status: str = "same"  # modifica su disco (barra nel margine), anche quando il riempimento è locale
    layout: RungLayout | None = None
    prep: PreparedRung | None = None
    part: tuple | None = None  # suddivisione in righe usata per `layout`
    comment_lines: list[str] = field(default_factory=list)
    y: float = 0.0
    h: float = 0.0
    body_y: float = 0.0
    comment_h: float = 0.0


class LadderView(QAbstractScrollArea):
    rungActivated = Signal(int)  # doppio clic su un rung (indice nella routine)
    commentActivated = Signal(int)  # doppio clic sul commento di un rung (indice nella routine)
    elementActivated = Signal(int, list)  # doppio clic su un'istruzione: (indice rung, percorso)
    tagClicked = Signal(str)  # clic sul nome di un tag (per la ricerca automatica)
    dropRequested = Signal(object, list, int, dict)  # (indice rung o None = nuovo, serie, posizione, dati)
    selectionChanged = Signal()
    zoomChanged = Signal(float)

    def __init__(self, parent=None, theme: Theme = THEME):
        super().__init__(parent)
        self.theme = theme
        self.fonts = ladder_fonts()
        self.metrics = QtMetrics(self.fonts)
        self.items: list[RungItem] = []
        self.ctx = LadderContext()
        self.zoom = 1.0
        self.selected: set[int] = set()
        self._anchor: int | None = None
        self._ys: list[float] = []
        self._total_h = 0.0
        self._max_w = 0.0
        self._layout_w: float | None = None
        self.elem_sel = None  # (indice visualizzato, percorso, "ins"|"branch"|"leg"|"bend")
        self.edit_enabled = False  # trascinamenti e modifica grafica (solo routine modificabili)
        self._press = None
        self._drop = None
        self._drag_info = None
        self._scroll_dir = 0
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(40)
        self._scroll_timer.timeout.connect(self._autoscroll_tick)
        self.viewport().setAcceptDrops(True)
        self.viewport().setMouseTracking(True)
        self.empty_message = tr("Routine vuota")
        self.wrap = True  # i rung più larghi della vista vanno a capo
        self.menu_actions: list = []  # azioni aggiuntive del menu contestuale (None = separatore)
        self.tag_menu = None  # callable(operando, menu) -> azioni sul tag sotto il puntatore (in cima al menu)
        self.comment_action = None  # azione "Modifica commento rung" (in cima al menu su numero e commento)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().setSingleStep(24)
        self.horizontalScrollBar().setSingleStep(24)
        self._copy_action = QAction(tr("Copia"), self)
        self._copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        self._copy_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._copy_action.triggered.connect(self.copy_selected)
        self.addAction(self._copy_action)

    # ------------------------------------------------------------ contenuto
    def set_items(self, items: list[RungItem], ctx: LadderContext, keep_state: bool = True) -> None:
        st = self.state() if keep_state and self.items else None
        self.items = items
        self.ctx = ctx
        self.selected = set()
        self._anchor = None
        self.elem_sel = None
        self._relayout(force=True)
        if st:
            self.restore_state(st)
        self.viewport().update()

    def _avail_w(self) -> float:
        return max(200.0, self.viewport().width() / self.zoom)

    def _relayout(self, force: bool = False) -> None:
        m = self.metrics
        cw = max(280.0, self._avail_w() - LEFT - 30)
        if not force and self._layout_w == cw:
            self._update_scrollbars()
            return
        self._layout_w = cw
        lh_c = m.line_height("comment")
        wrap_w = (self._avail_w() - LEFT - LEAD - RIGHT_LEAD - 24) if self.wrap else None
        y = 0.0
        maxw = 0.0
        ys = []
        for it in self.items:
            if it.prep is None:
                it.prep = prepare_rung(it.text, self.ctx, m)
            part = partition(it.prep, wrap_w)
            if it.layout is None or part != it.part:
                it.layout = assemble(it.prep, wrap_w)
                it.part = part
            it.comment_lines = wrap(it.comment, "comment", cw - 2 * COMMENT_PAD, m) if it.comment else []
            it.comment_h = (len(it.comment_lines) * lh_c + 2 * COMMENT_PAD + 4) if it.comment_lines else 0.0
            it.y = y
            it.body_y = y + TOP_PAD + it.comment_h
            it.h = TOP_PAD + it.comment_h + it.layout.h + BOTTOM_PAD
            y += it.h
            maxw = max(maxw, it.layout.w)
            ys.append(it.y)
        self._ys, self._total_h, self._max_w = ys, y, maxw
        self._update_scrollbars()

    def rail_right(self) -> float:
        return max(self._avail_w() - 12, LEFT + LEAD + self._max_w + RIGHT_LEAD + 20)

    def _update_scrollbars(self) -> None:
        vw, vh = self.viewport().width(), self.viewport().height()
        total_h = (self._total_h + 20) * self.zoom
        total_w = (self.rail_right() + 12) * self.zoom
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        vs.setPageStep(vh)
        vs.setRange(0, max(0, int(total_h - vh)))
        hs.setPageStep(vw)
        hs.setRange(0, max(0, int(total_w - vw)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.viewport().update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.viewport().update()

    # ------------------------------------------------------------ disegno
    def paintEvent(self, e):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.fillRect(self.viewport().rect(), self.theme.background)
        if not self.items:
            p.setPen(self.theme.num_text)
            p.setFont(self.fonts["comment"])
            p.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self.empty_message)
            return
        z = self.zoom
        sx, sy = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        p.translate(-sx, -sy)
        p.scale(z, z)
        vy0 = sy / z
        vy1 = (sy + self.viewport().height()) / z
        rr = self.rail_right()
        i0 = max(0, bisect_right(self._ys, vy0) - 1)
        for idx in range(i0, len(self.items)):
            it = self.items[idx]
            if it.y > vy1:
                break
            self._paint_item(p, idx, it, rr)
        p.end()

    def _paint_item(self, p: QPainter, idx: int, it: RungItem, rr: float) -> None:
        t = self.theme
        lay = it.layout
        y0, h = it.y, it.h
        row = QRectF(0, y0, rr + 12, h)
        # riempimento = stato della modifica (le tue hanno la precedenza);
        # barra nel margine = modifica su disco; selezione = solo contorno, mai riempimento
        fill = t.status_fill(it.status)
        if fill is not None:
            p.fillRect(row, fill)
        mark = t.status_mark(it.ext_status if it.ext_status != "same" else it.status)
        if mark is not None:
            p.fillRect(QRectF(0, y0, 5, h), mark)

        wire_abs = it.body_y + lay.wire_y
        selected = idx in self.selected
        if selected:
            # rung selezionato: si colora solo la colonna del numero (pieno con il focus, tenue senza)
            col = QColor(t.selection_border)
            if not self.hasFocus():
                col.setAlpha(110)
            p.fillRect(QRectF(6, y0 + 1, LEFT - 8, h - 2), col)
        p.setFont(self.fonts["num"])
        p.setPen(QColor("white") if selected and self.hasFocus() else t.num_text)
        p.drawText(QRectF(4, wire_abs - 10, LEFT - 12, 20),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, it.number)
        if it.rtype and it.rtype != "N":
            r = QRectF(LEFT - 26, wire_abs + 10, 18, 16)
            p.fillRect(r, t.pending_mark)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, it.rtype)

        if it.comment_lines:
            cr = QRectF(LEFT + 6, y0 + TOP_PAD, rr - LEFT - 12, it.comment_h - 4)
            p.setPen(QPen(t.comment_border, 1))
            p.setBrush(t.comment_fill)
            p.drawRect(cr)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(t.comment_text)
            p.setFont(self.fonts["comment"])
            lh = self.metrics.line_height("comment")
            for k, line in enumerate(it.comment_lines):
                p.drawText(QRectF(cr.x() + COMMENT_PAD, cr.y() + COMMENT_PAD + k * lh, cr.width() - 2 * COMMENT_PAD,
                                  lh), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, line)

        rail = QPen(t.rail, 2)
        p.setPen(rail)
        p.drawLine(QPointF(LEFT, y0), QPointF(LEFT, y0 + h))
        p.drawLine(QPointF(rr, y0), QPointF(rr, y0 + h))

        bx, by = LEFT + LEAD, it.body_y
        wire = QPen(t.wire, 1.4)
        if lay.error:
            p.fillRect(QRectF(bx - 4, by - 2, min(lay.w, rr - bx - 8) + 8, lay.h), t.err_fill)
            for op in lay.ops:
                self._draw_op(p, op, bx + op.x, by + op.y, wire)
        else:
            rows = lay.rows or [Row(0.0, lay.wire_y, 0.0, lay.w, True)]
            last = rows[-1]
            delta = 0.0
            if lay.tail_x is not None:
                delta = max(0.0, rr - RIGHT_LEAD - (bx + last.w))
            p.setPen(wire)
            # solo la prima riga parte dalla barra sinistra e solo l'ultima arriva a quella destra
            p.drawLine(QPointF(LEFT, by + rows[0].wire_y), QPointF(bx, by + rows[0].wire_y))
            wy = by + last.wire_y
            if delta and lay.tail_x is not None:
                p.drawLine(QPointF(bx + lay.tail_x, wy), QPointF(bx + lay.tail_x + delta, wy))
            p.drawLine(QPointF(bx + last.w + delta, wy), QPointF(rr, wy))
            for op in lay.ops:
                self._draw_op(p, op, bx + op.x + (delta if op.group else 0.0), by + op.y, wire)

        gone = it.status in ("deleted", "l_deleted", "c_deleted")
        if gone or it.context:
            veil = QColor(t.background)
            veil.setAlpha(130)
            p.fillRect(QRectF(LEFT + 1, y0, rr - LEFT - 2, h), veil)
        if gone:
            p.setPen(QPen(t.status_mark(it.status), 2))
            mid = by + lay.h / 2
            p.drawLine(QPointF(LEFT + 4, mid), QPointF(rr - 4, mid))
        if self.elem_sel is not None and self.elem_sel[0] == idx and not lay.error:
            d = self._delta(it)
            sel_kind = self.elem_sel[2]
            for x, y, w, hh, path, kind, g in lay.hits:
                if kind in SEL_KIND and SEL_KIND[kind] == sel_kind and path == self.elem_sel[1]:
                    # barra piena come in Studio 5000: corta sull'inizio del livello,
                    # da cima a fondo sulla fine del ramo
                    cx = bx + x + w / 2 + (d if g else 0)
                    p.fillRect(QRectF(cx - 4.5, by + y - 3, 9, hh + 6), t.selection_border)
                    break
            for x, y, w, hh, path, kind, g in lay.hits:
                if kind not in ("tag", *SEL_KIND) and path == self.elem_sel[1] and kind == sel_kind:
                    pen = QPen(t.pending_mark, 1.8)
                    p.setPen(pen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(QRectF(bx + x + (d if g else 0) - 2, by + y - 2, w + 4, hh + 4), 3, 3)
                    break
        if self._drop is not None and self._drop[0] == idx and self._drop[3] is not None:
            x, y = self._drop[3]
            col = t.selection_border
            p.setPen(QPen(col, 3))
            p.drawLine(QPointF(bx + x, by + y - 14), QPointF(bx + x, by + y + 14))
            p.setBrush(col)
            p.drawEllipse(QPointF(bx + x, by + y), 4, 4)
            p.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_op(self, p: QPainter, op, x: float, y: float, wire: QPen) -> None:
        k = op.kind
        t = self.theme
        if k == "line":
            p.setPen(wire)
            p.drawLine(QPointF(x, y), QPointF(x + op.w, y + op.h))
        elif k == "contact":
            if op.role == "on":
                self._dot(p, x, y, op.w, op.h)
            p.setPen(QPen(t.wire, 1.6))
            p.drawLine(QPointF(x, y), QPointF(x, y + op.h))
            p.drawLine(QPointF(x + op.w, y), QPointF(x + op.w, y + op.h))
            if op.flag:
                p.drawLine(QPointF(x + op.w - 5, y + 3), QPointF(x + 5, y + op.h - 3))
        elif k == "coil":
            lit = op.role == "on"
            if lit:
                # con la lettera (OTL/OTU) il pallino riempie lo spazio tra le parentesi e la lettera
                # va sopra in un colore che si legge sul verde
                r = min(op.h / 2 - 2.5, (op.w - 10) / 2 - 0.5) if op.text else None
                self._dot(p, x, y, op.w, op.h, r)
            p.setPen(QPen(t.wire, 1.6))
            p.drawArc(QRectF(x, y, 10, op.h), 90 * 16, 180 * 16)
            p.drawArc(QRectF(x + op.w - 10, y, 10, op.h), -90 * 16, 180 * 16)
            if op.text:
                p.setFont(self.fonts["label_on" if lit else "label"])
                p.setPen(t.energized_text if lit else t.label_text)
                p.drawText(QRectF(x, y, op.w, op.h), Qt.AlignmentFlag.AlignCenter, op.text)
        elif k == "tagbox":
            p.setPen(QPen(t.box_border, 1.2))
            p.setBrush(t.box_fill)
            p.drawRect(QRectF(x, y, op.w, op.h))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setFont(self.fonts["label"])
            p.setPen(t.label_text)
            p.drawText(QRectF(x, y, op.w, op.h), Qt.AlignmentFlag.AlignCenter, op.text or "")
        elif k == "arrow":
            # freccia di continuazione del rung su più righe
            col = t.selection_border
            mid = y + op.h / 2
            p.setPen(QPen(col, 1.6))
            p.setBrush(col)
            if op.flag == "out":
                p.drawLine(QPointF(x, mid), QPointF(x + op.w - 8, mid))
                p.drawPolygon(QPolygonF([QPointF(x + op.w - 9, y), QPointF(x + op.w, mid),
                                         QPointF(x + op.w - 9, y + op.h)]))
            else:
                p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + 9, mid), QPointF(x, y + op.h)]))
                p.drawLine(QPointF(x + 9, mid), QPointF(x + op.w + 4, mid))
            p.setBrush(Qt.BrushStyle.NoBrush)
        elif k == "box":
            p.setPen(QPen(t.box_border, 1.2))
            p.setBrush(t.box_fill)
            p.drawRect(QRectF(x, y, op.w, op.h))
            p.setBrush(Qt.BrushStyle.NoBrush)
        elif k == "text":
            role = op.role
            p.setFont(self.fonts[role])
            p.setPen({"op": t.op_text, "desc": t.desc_text, "err": t.err_text, "val": t.value_text,
                      "out_on": t.energized, "alias": t.alias_text}.get(role, t.label_text))
            al = {"l": Qt.AlignmentFlag.AlignLeft, "r": Qt.AlignmentFlag.AlignRight}.get(
                op.flag, Qt.AlignmentFlag.AlignHCenter)
            p.drawText(QRectF(x, y, op.w, op.h), al | Qt.AlignmentFlag.AlignVCenter, op.text)

    def _dot(self, p: QPainter, x: float, y: float, w: float, h: float, r: float | None = None) -> None:
        """Pallino verde: bit a 1 per XIC/bobine, a 0 per XIO (istruzione vera), dal valore nel file."""
        if r is None:
            r = min(w, h) * 0.26
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.energized)
        p.drawEllipse(QPointF(x + w / 2, y + h / 2), r, r)
        p.setBrush(Qt.BrushStyle.NoBrush)

    # ------------------------------------------------------------ interazione
    def _item_at(self, pos) -> int | None:
        y = (pos.y() + self.verticalScrollBar().value()) / self.zoom
        i = bisect_right(self._ys, y) - 1
        if 0 <= i < len(self.items) and y < self.items[i].y + self.items[i].h:
            return i
        return None

    # ---- coordinate locali del corpo di un rung, zone cliccabili e punti di inserimento
    def _delta(self, it: RungItem) -> float:
        lay = it.layout
        if lay is None or lay.tail_x is None or not lay.rows:
            return 0.0
        return max(0.0, self.rail_right() - RIGHT_LEAD - (LEFT + LEAD + lay.rows[-1].w))

    def _local(self, pos):
        """(indice, x, y) nelle coordinate del corpo del rung sotto il puntatore."""
        i = self._item_at(pos)
        if i is None:
            return None, 0.0, 0.0
        it = self.items[i]
        lx = (pos.x() + self.horizontalScrollBar().value()) / self.zoom - (LEFT + LEAD)
        ly = (pos.y() + self.verticalScrollBar().value()) / self.zoom - it.body_y
        return i, lx, ly

    def _zone(self, pos):
        """(indice, zona) sotto il puntatore: "num" (colonna del numero), "comment" (riquadro del
        commento) oppure "body" (resto del rung)."""
        i = self._item_at(pos)
        if i is None:
            return None, None
        it = self.items[i]
        x = (pos.x() + self.horizontalScrollBar().value()) / self.zoom
        y = (pos.y() + self.verticalScrollBar().value()) / self.zoom
        if x < LEFT:
            return i, "num"
        if it.comment_lines and it.y + TOP_PAD <= y <= it.y + TOP_PAD + it.comment_h:
            return i, "comment"
        return i, "body"

    def _hit(self, i: int, lx: float, ly: float):
        it = self.items[i]
        if it.layout is None or it.rung_index is None:
            return None
        d = self._delta(it)
        best = None
        for x, y, w, h, path, kind, g in it.layout.hits:
            if kind == "tag":
                continue
            x += d if g else 0.0
            if x <= lx <= x + w and y <= ly <= y + h:
                area = w * h
                if best is None or area < best[0]:
                    best = (area, path, kind)
        return (best[1], best[2]) if best else None

    def _tag_at(self, i: int, lx: float, ly: float) -> str | None:
        """Operando (nome del tag) sotto il puntatore, se il clic è sul testo di un tag."""
        it = self.items[i]
        if it.layout is None:
            return None
        d = self._delta(it)
        for x, y, w, h, operand, kind, g in it.layout.hits:
            if kind != "tag":
                continue
            x += d if g else 0.0
            if x - 2 <= lx <= x + w + 2 and y - 1 <= ly <= y + h + 1:
                return operand
        return None

    def _slot(self, i: int, lx: float, ly: float, allowed=None):
        """Punto di inserimento più vicino nel rung sotto il puntatore (nessuna distanza massima:
        sopra un box alto o lontano dal filo si sceglie comunque il punto più vicino)."""
        it = self.items[i]
        if it.layout is None or it.rung_index is None or it.layout.error:
            return None
        d = self._delta(it)
        best = None
        for x, y, spath, index, g in it.layout.slots:
            if allowed is not None and tuple(spath) not in allowed:
                continue
            x += d if g else 0.0
            dist = ((x - lx) ** 2 + (1.8 * (y - ly)) ** 2) ** 0.5
            if best is None or dist < best[0]:
                best = (dist, spath, index, x, y)
        return best[1:] if best else None

    def selected_element(self):
        """(indice del rung nella routine, percorso, tipo) dell'elemento selezionato, oppure None.
        Tipi: "ins", "branch" (anche con la fine del ramo selezionata) e "leg" (un livello del ramo:
        il percorso è quello della serie del livello)."""
        if self.elem_sel is None:
            return None
        i, path, kind = self.elem_sel
        if i >= len(self.items) or self.items[i].rung_index is None:
            return None
        return self.items[i].rung_index, path, "branch" if kind == "bend" else kind

    def select_element(self, rung_index: int, path, kind: str = "ins") -> None:
        for i, it in enumerate(self.items):
            if it.rung_index == rung_index:
                self.selected = {i}
                self._anchor = i
                self.elem_sel = (i, tuple(path), kind)
                self.viewport().update()
                self.selectionChanged.emit()
                return

    def mousePressEvent(self, e):
        if e.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return super().mousePressEvent(e)
        i, lx, ly = self._local(e.position())
        if i is None:
            return
        mods = e.modifiers()
        hit = self._hit(i, lx, ly)
        if e.button() == Qt.MouseButton.RightButton and i in self.selected and (
                hit is None or self.elem_sel == (i, hit[0], SEL_KIND.get(hit[1], hit[1]))):
            return
        if mods & Qt.KeyboardModifier.ShiftModifier and self._anchor is not None:
            a, b = sorted((self._anchor, i))
            self.selected = set(range(a, b + 1))
            self.elem_sel = None
        elif mods & Qt.KeyboardModifier.ControlModifier:
            self.selected ^= {i}
            self._anchor = i
            self.elem_sel = None
        else:
            self.selected = {i}
            self._anchor = i
            if hit:
                self.elem_sel = (i, hit[0], SEL_KIND.get(hit[1], hit[1]))
            else:
                self.elem_sel = None
        self._press = (e.position(), i, hit) if (e.button() == Qt.MouseButton.LeftButton and hit) else None
        self.viewport().update()
        self.selectionChanged.emit()
        if e.button() == Qt.MouseButton.LeftButton and not mods:
            tag = self._tag_at(i, lx, ly)
            if tag:
                self.tagClicked.emit(tag)

    def mouseMoveEvent(self, e):
        if not (e.buttons() & Qt.MouseButton.LeftButton):
            # al passaggio sulle linee verticali di un ramo: cursore di trascinamento orizzontale
            if self.edit_enabled:
                i, lx, ly = self._local(e.position())
                hit = self._hit(i, lx, ly) if i is not None else None
                if hit is not None and hit[1] in LEGS:
                    self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)
                else:
                    self.viewport().unsetCursor()
            return super().mouseMoveEvent(e)
        if self._press is None or not self.edit_enabled:
            return super().mouseMoveEvent(e)
        start, i, hit = self._press
        if (e.position() - start).manhattanLength() < QApplication.startDragDistance():
            return
        self._press = None
        it = self.items[i]
        payload = {"rung": it.rung_index, "path": list(hit[0])}
        if hit[1] in LEGS:
            payload["leg"] = LEGS[hit[1]]
            if hit[1] == "bstart":  # l'inizio è per livello: si sposta l'inizio dell'intero ramo
                payload["path"] = list(hit[0][:-1])
        md = QMimeData()
        md.setData(MIME_MOVE, json.dumps(payload).encode())
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.exec(Qt.DropAction.MoveAction)
        self._drag_info = None
        self._scroll_timer.stop()

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        i, lx, ly = self._local(e.position())
        if i is None or self.items[i].rung_index is None:
            return
        if self._zone(e.position())[1] == "comment":
            self.commentActivated.emit(self.items[i].rung_index)
            return
        hit = self._hit(i, lx, ly)
        if hit is not None and hit[1] == "ins":
            self.elem_sel = (i, hit[0], hit[1])
            self.viewport().update()
            self.elementActivated.emit(self.items[i].rung_index, list(hit[0]))
        elif hit is not None and hit[1] in LEGS:
            return
        else:
            self.rungActivated.emit(self.items[i].rung_index)

    # ---- trascinamento: dalla palette (nuova istruzione) o da un rung (spostamento)
    def _drop_target(self, pos):
        info = self._drag_info or {}
        leg = info.get("leg")
        i, lx, ly = self._local(pos)
        if leg:
            # estremo di un ramo: solo nello stesso rung, lungo la linea che contiene il ramo
            # o dentro il primo livello del ramo
            if i is None or self.items[i].rung_index != info.get("rung"):
                return None
            bpath = tuple(info.get("path", ()))
            s = self._slot(i, lx, ly, allowed={bpath[:-1], bpath + (0,)})
        elif i is None:
            # sotto l'ultimo rung: nuovo rung in fondo
            y = (pos.y() + self.verticalScrollBar().value()) / self.zoom
            return (-1, (), 0, None) if y >= self._total_h else None
        else:
            s = self._slot(i, lx, ly)
        if s is None:
            return None
        spath, index, x, y = s
        return (i, spath, index, (x, y))

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if self.edit_enabled and (md.hasFormat(MIME_NEW) or md.hasFormat(MIME_MOVE)):
            try:
                self._drag_info = json.loads(bytes(md.data(MIME_MOVE)).decode()) if md.hasFormat(MIME_MOVE) else {}
            except ValueError:
                self._drag_info = {}
            e.acceptProposedAction()
        else:
            e.ignore()

    def _autoscroll_dir(self, pos) -> int:
        """Vicino al bordo alto o basso durante un trascinamento la vista scorre da sola."""
        h = self.viewport().height()
        margin = min(40, h // 6)
        if pos.y() < margin:
            return -1
        if pos.y() > h - margin:
            return 1
        return 0

    def _autoscroll_tick(self) -> None:
        if not self._scroll_dir:
            self._scroll_timer.stop()
            return
        vs = self.verticalScrollBar()
        vs.setValue(vs.value() + self._scroll_dir * 24)
        self.viewport().update()

    def dragMoveEvent(self, e):
        self._scroll_dir = self._autoscroll_dir(e.position())
        if self._scroll_dir and not self._scroll_timer.isActive():
            self._scroll_timer.start()
        t = self._drop_target(e.position())
        if t != self._drop:
            self._drop = t
            self.viewport().update()
        if t is None:
            e.ignore()
        else:
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._drop = None
        self._scroll_dir = 0
        self._scroll_timer.stop()
        self.viewport().update()

    def dropEvent(self, e):
        self._scroll_dir = 0
        self._scroll_timer.stop()
        t = self._drop_target(e.position())
        self._drop = None
        self._drag_info = None
        self.viewport().update()
        if t is None:
            e.ignore()
            return
        md = e.mimeData()
        if md.hasFormat(MIME_NEW):
            payload = {"new": bytes(md.data(MIME_NEW)).decode()}
        else:
            payload = json.loads(bytes(md.data(MIME_MOVE)).decode())
        i, spath, index, _xy = t
        target = self.items[i].rung_index if i >= 0 else None
        e.acceptProposedAction()
        self.dropRequested.emit(target, list(spath), index, payload)

    def contextMenuEvent(self, e):
        self.context_menu(QPointF(e.pos())).exec(e.globalPos())

    def context_menu(self, pos: QPointF) -> QMenu:
        """Menu contestuale per un punto della viewport (non ancora mostrato)."""
        menu = QMenu(self)
        tag_acts = []
        if self.tag_menu is not None:
            i, lx, ly = self._local(pos)
            tag = self._tag_at(i, lx, ly) if i is not None else None
            if tag:
                tag_acts = self.tag_menu(tag, menu) or []
        # tasto destro sul numero del rung o sul commento: prima voce "Modifica commento rung"
        top = None
        if not tag_acts and self.comment_action is not None:
            i, zone = self._zone(pos)
            if zone in ("num", "comment") and self.items[i].rung_index is not None:
                top = self.comment_action
                tag_acts = [top]
        for a in tag_acts:
            menu.addAction(a)
        if tag_acts:
            menu.setDefaultAction(tag_acts[0])
            menu.addSeparator()
        for a in self.menu_actions:
            if a is None:
                menu.addSeparator()  # separatori doppi: QMenu li riduce a uno
            elif a is not top:
                menu.addAction(a)
        if self.menu_actions:
            menu.addSeparator()
        menu.addAction(self._copy_action)
        self._copy_action.setEnabled(bool(self.selected))
        return menu

    def selected_rung_indexes(self) -> list[int]:
        """Indici (nella lista dei rung) dei rung selezionati, esclusi quelli eliminati."""
        return sorted(self.items[i].rung_index for i in self.selected
                      if i < len(self.items) and self.items[i].rung_index is not None)

    def select_rungs(self, indexes, scroll: bool = True) -> None:
        want = set(indexes)
        sel = {i for i, it in enumerate(self.items) if it.rung_index in want}
        self.selected = sel
        self._anchor = min(sel) if sel else None
        if sel and scroll:
            self.ensure_visible(min(sel))
        self.viewport().update()
        self.selectionChanged.emit()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.items:
            cur = (max(self.selected) if k == Qt.Key.Key_Down else min(self.selected)) if self.selected else -1
            nxt = min(len(self.items) - 1, cur + 1) if k == Qt.Key.Key_Down else max(0, cur - 1)
            self.select_index(nxt)
            return
        if e.matches(QKeySequence.StandardKey.SelectAll):
            self.selected = set(range(len(self.items)))
            self.viewport().update()
            self.selectionChanged.emit()
            return
        if k == Qt.Key.Key_Home and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.verticalScrollBar().setValue(0)
            return
        if k == Qt.Key.Key_End and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
            return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            steps = e.angleDelta().y() / 120.0
            self.set_zoom(self.zoom * (1.1 ** steps), e.position())
            return
        super().wheelEvent(e)


    # ------------------------------------------------------------ API
    def set_wrap(self, on: bool) -> None:
        if bool(on) != self.wrap:
            self.wrap = bool(on)
            self._relayout(force=True)
            self.viewport().update()

    def set_zoom(self, z: float, anchor=None) -> None:
        z = max(0.3, min(3.0, z))
        if abs(z - self.zoom) < 1e-6:
            return
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        ax = anchor.x() if anchor is not None else 0.0
        ay = anchor.y() if anchor is not None else 0.0
        lx, ly = (hs.value() + ax) / self.zoom, (vs.value() + ay) / self.zoom
        self.zoom = z
        self._relayout(force=True)
        hs.setValue(int(lx * z - ax))
        vs.setValue(int(ly * z - ay))
        self.viewport().update()
        self.zoomChanged.emit(z)

    def select_index(self, i: int, scroll: bool = True) -> None:
        if not (0 <= i < len(self.items)):
            return
        self.selected = {i}
        self._anchor = i
        self.elem_sel = None  # selezione del rung intero (frecce su/giù, navigazione tra le differenze)
        if scroll:
            self.ensure_visible(i)
        self.viewport().update()
        self.selectionChanged.emit()

    def ensure_visible(self, i: int, top: bool = False) -> None:
        it = self.items[i]
        vs = self.verticalScrollBar()
        z, vh = self.zoom, self.viewport().height()
        top_px, bot_px = it.y * z, (it.y + it.h) * z
        if top or top_px < vs.value() or (bot_px - top_px) > vh:
            vs.setValue(int(top_px - 8))
        elif bot_px > vs.value() + vh:
            vs.setValue(int(bot_px - vh + 8))

    def top_index(self) -> int:
        y = self.verticalScrollBar().value() / self.zoom
        return max(0, bisect_right(self._ys, y + 1) - 1)

    def goto_change(self, forward: bool = True, from_edge: bool = False) -> bool:
        """Va alla modifica successiva/precedente; False se in quella direzione non ce ne sono più
        (niente giro interno: a fine routine la finestra passa alla routine seguente).
        `from_edge` parte dall'inizio (avanti) o dalla fine (indietro) della routine."""
        changed = [i for i, it in enumerate(self.items) if it.status != "same"]
        if not changed:
            return False
        if from_edge:
            cur = -1 if forward else len(self.items)
        elif self.selected:
            cur = max(self.selected) if forward else min(self.selected)
        else:
            cur = self.top_index() - (1 if forward else -1)
        if forward:
            nxt = next((i for i in changed if i > cur), None)
        else:
            nxt = next((i for i in reversed(changed) if i < cur), None)
        if nxt is None:
            return False
        self.select_index(nxt, scroll=False)
        self.ensure_visible(nxt, top=True)
        return True

    def selected_texts(self) -> list[str]:
        return [self.items[i].text for i in sorted(self.selected)]

    def selected_element_text(self) -> str | None:
        """Testo neutro dell'elemento selezionato (istruzione o ramo), senza ';'."""
        el = self.selected_element()
        if el is None:
            return None
        i = self.elem_sel[0]
        try:
            if el[2] == "leg":  # livello del ramo: i suoi elementi in serie
                return rung_edit.level_text(self.items[i].text, tuple(el[1])) or None
            return serialize(rung_edit.get_element(self.items[i].text, tuple(el[1]))).strip()
        except Exception:  # noqa: BLE001 - testo non analizzabile: si ripiega sul rung
            return None

    def copy_selected(self) -> None:
        """Ctrl+C: con un elemento selezionato copia l'elemento, altrimenti i rung selezionati."""
        frag = self.selected_element_text()
        if frag:
            QGuiApplication.clipboard().setText(frag)
            return
        texts = self.selected_texts()
        if texts:
            QGuiApplication.clipboard().setText("\n".join(texts))

    def state(self) -> dict:
        return {"v": self.verticalScrollBar().value(), "h": self.horizontalScrollBar().value(), "zoom": self.zoom,
                "sel": [self.items[i].rung_index for i in sorted(self.selected) if i < len(self.items)]}

    def restore_state(self, st: dict) -> None:
        if abs(st.get("zoom", 1.0) - self.zoom) > 1e-6:
            self.zoom = st["zoom"]
            self._relayout(force=True)
        sel = {r for r in st.get("sel", []) if r is not None}
        self.selected = {i for i, it in enumerate(self.items) if it.rung_index in sel}
        self.verticalScrollBar().setValue(st.get("v", 0))
        self.horizontalScrollBar().setValue(st.get("h", 0))
