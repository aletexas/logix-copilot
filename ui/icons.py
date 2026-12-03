"""Icone disegnate a runtime (nessun file di risorse da distribuire)."""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap)

S = 32  # disegnate a 32 px e ridotte da Qt: nitide anche su schermi ad alta densità


def _pix() -> tuple[QPixmap, QPainter]:
    pm = QPixmap(S, S)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    return pm, p


def _badge_pixmap(text: str, bg: str) -> QPixmap:
    pm, p = _pix()
    p.setBrush(QColor(bg))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(2, 4, S - 4, S - 8), 6, 6)
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(13 if len(text) <= 2 else 10)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(QRectF(2, 4, S - 4, S - 8), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return pm


def _folder_pixmap() -> QPixmap:
    pm, p = _pix()
    path = QPainterPath()
    path.moveTo(3, 9)
    path.lineTo(12, 9)
    path.lineTo(15, 12)
    path.lineTo(29, 12)
    path.lineTo(29, 27)
    path.lineTo(3, 27)
    path.closeSubpath()
    p.setBrush(QColor("#f2c14e"))
    p.setPen(QPen(QColor("#c99a2e"), 1.5))
    p.drawPath(path)
    p.end()
    return pm


def _lock(p: QPainter) -> None:
    p.setPen(QPen(QColor("#424242"), 2.2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(17, 13, 10, 11), 0, 180 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#424242"))
    p.drawRoundedRect(QRectF(15, 19, 14, 11), 2, 2)


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    if name == "folder":
        return QIcon(_folder_pixmap())
    if name.endswith("+lock"):
        pm = _badge_pixmap(*_BADGES[name[:-5]])
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _lock(p)
        p.end()
        return QIcon(pm)
    return QIcon(_badge_pixmap(*_BADGES.get(name, _BADGES["unknown"])))


_BADGES = {
    "RLL": ("LD", "#2e7d32"),
    "ST": ("ST", "#1565c0"),
    "FBD": ("FB", "#6a1b9a"),
    "SFC": ("SF", "#00838f"),
    "unknown": ("?", "#757575"),
    "controller": ("C", "#37474f"),
    "program": ("P", "#795548"),
    "aoi": ("A", "#ef6c00"),
    "tag": ("T", "#607d8b"),
    "param": ("p", "#8d6e63"),
    "datatype": ("{}", "#5c6bc0"),
    "member": ("m", "#9e9e9e"),
    "tags": ("T", "#c79100"),
    "program_safety": ("P", "#c62828"),
    "task_CONTINUOUS": ("TC", "#00796b"),
    "task_PERIODIC": ("TP", "#00796b"),
    "task_EVENT": ("TE", "#00796b"),
    "task_safety": ("TP", "#c62828"),
    "module": ("M", "#455a64"),
    "module_off": ("M", "#b0bec5"),
    "bus": ("BP", "#546e7a"),
    "ethernet": ("ET", "#1e88e5"),
}


@lru_cache(maxsize=None)
def with_dot(name: str) -> QIcon:
    """Icona con il pallino delle modifiche (routine cambiata nell'ultimo refresh)."""
    base = icon(name).pixmap(S, S)
    p = QPainter(base)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("white"), 2))
    p.setBrush(QBrush(QColor("#e07b00")))
    p.drawEllipse(QPointF(S - 7, 7), 6, 6)
    p.end()
    return QIcon(base)


def routine_icon_name(rtype: str, protected: bool) -> str:
    base = rtype if rtype in ("RLL", "ST", "FBD", "SFC") else "unknown"
    return base + "+lock" if protected else base


# --------------------------------------------------------------- icone a colori della barra principale
# Un'unica famiglia, nello spirito delle icone Fluent a colori di Windows 11:
# - griglia 20×20 con 1,5 unità di margine, disegnata a ogni dimensione (niente pixmap ingrandite);
# - riempimenti con sfumatura dall'alto (chiaro) verso il basso (scuro), angoli smussati;
# - tratti da 1,6 unità con estremi tondi; i distintivi (+, ×) e la matita sono staccati dal
#   disegno sotto da un anello trasparente, così restano leggibili su qualsiasi sfondo;
# - un colore = un significato: frecce indaco, aggiungi verde, elimina rosso, modifica arancio,
#   differenze ambra (come l'evidenziazione delle modifiche), il rung è neutro;
# - nella palette delle istruzioni il filo è neutro e il simbolo colorato: contatti (ingressi) blu,
#   bobine (uscite) arancio, percorso del ramo parallelo verde acqua.
# Le versioni disattivate sono in grigio e semitrasparenti, per non sembrare cliccabili.

_TB_SIZES = (16, 20, 24, 25, 30, 32, 40, 48)

_HUE = {  # (alto, basso) della sfumatura
    "folder_back": ("#EDAA35", "#D2860F"),
    "folder": ("#FFD86A", "#F6AE2D"),
    "blue": ("#5AA2FF", "#1F63D8"),
    "teal": ("#2FCABF", "#0A8C9E"),
    "indigo": ("#8C80FF", "#5243D8"),
    "amber": ("#FFD24D", "#F09E00"),
    "green": ("#47D586", "#159E48"),
    "red": ("#FF7070", "#D92C38"),
    "orange": ("#FFC25C", "#F08A0C"),
}


def _grad(hue: str, dark: bool, y1: float = 2.0, y2: float = 18.0) -> QBrush:
    top, bottom = QColor(_HUE[hue][0]), QColor(_HUE[hue][1])
    if dark:  # su fondo scuro la parte bassa si schiarisce, altrimenti si perde
        top, bottom = top.lighter(108), bottom.lighter(122)
    g = QLinearGradient(0.0, y1, 0.0, y2)
    g.setColorAt(0.0, top)
    g.setColorAt(1.0, bottom)
    return QBrush(g)


def _neutral(dark: bool) -> QColor:
    return QColor("#A7AFBB" if dark else "#626C79")


def _path(*pts, closed: bool = True) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(*pts[0])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    if closed:
        path.closeSubpath()
    return path


def _pen(brush, width: float) -> QPen:
    pen = QPen(brush, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _fill(p: QPainter, path: QPainterPath, brush: QBrush, soft: float = 1.0) -> None:
    """Riempie il tracciato; un bordo dello stesso colore con giunti tondi ne smussa gli spigoli."""
    p.setPen(_pen(brush, soft) if soft else Qt.PenStyle.NoPen)
    p.setBrush(brush)
    p.drawPath(path)


def _knockout(p: QPainter, draw) -> None:
    """Rende trasparente l'area disegnata da draw(p): l'anello che stacca un distintivo dal resto."""
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    draw(p)
    p.restore()


def _rung(p: QPainter, y: float, dark: bool, contact: bool = True) -> None:
    """Pezzo di ladder: barre di alimentazione a tutta altezza e, alla quota y, il filo del rung con un contatto -| |-."""
    p.setPen(_pen(_neutral(dark), 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for x in (2.4, 17.6):
        p.drawLine(QPointF(x, 2.0), QPointF(x, 18.0))
    if not contact:
        p.drawLine(QPointF(2.4, y), QPointF(17.6, y))
        return
    p.drawLine(QPointF(2.4, y), QPointF(8.2, y))
    p.drawLine(QPointF(11.8, y), QPointF(17.6, y))
    for x in (8.2, 11.8):
        p.drawLine(QPointF(x, y - 2.2), QPointF(x, y + 2.2))


def _badge(p: QPainter, cx: float, cy: float, r: float, hue: str, glyph: str, dark: bool) -> None:
    c = QPointF(cx, cy)

    def ring(q: QPainter) -> None:
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor("black"))
        q.drawEllipse(c, r + 1.2, r + 1.2)

    _knockout(p, ring)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_grad(hue, dark, cy - r, cy + r))
    p.drawEllipse(c, r, r)
    p.setPen(_pen(QColor("white"), 1.6))
    a = r * 0.48
    if glyph == "+":
        p.drawLine(QPointF(cx - a, cy), QPointF(cx + a, cy))
        p.drawLine(QPointF(cx, cy - a), QPointF(cx, cy + a))
    else:  # ×
        a *= 0.82
        p.drawLine(QPointF(cx - a, cy - a), QPointF(cx + a, cy + a))
        p.drawLine(QPointF(cx - a, cy + a), QPointF(cx + a, cy - a))


def _arrow(p: QPainter, x: float, tail: float, tip: float, dark: bool) -> None:
    """Freccia verticale indaco: asta con estremo tondo e punta piena."""
    s = -1.0 if tip < tail else 1.0  # verso della punta (-1 = su)
    head, half = 4.4, 4.0
    brush = _grad("indigo", dark, min(tip, tail), max(tip, tail))
    p.setPen(_pen(brush, 2.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(x, tail), QPointF(x, tip - s * (head - 1.0)))
    _fill(p, _path((x, tip), (x - half, tip - s * head), (x + half, tip - s * head)), brush, 1.3)


def _pencil(p: QPainter, tip: tuple[float, float], length: float, dark: bool) -> None:
    """Matita inclinata a 45°, punta in basso a sinistra."""
    w = 2.0  # mezza larghezza
    p.save()
    p.translate(*tip)
    p.rotate(-45)
    outline = _path((0, 0), (3.2, -w), (length, -w), (length, w), (3.2, w))

    def ring(q: QPainter) -> None:
        q.setPen(_pen(QColor("black"), 2.6))
        q.setBrush(QColor("black"))
        q.drawPath(outline)

    _knockout(p, ring)
    wood = QColor("#E9C48C" if dark else "#F3D2A0")
    _fill(p, _path((0, 0), (3.2, -w), (3.2, w)), QBrush(wood), 0.6)
    _fill(p, _path((0, 0), (1.3, -w * 0.41), (1.3, w * 0.41)), QBrush(QColor("#5C6573" if dark else "#2F3540")), 0.5)
    body_end = length - 2.8
    body = QLinearGradient(0, -w, 0, w)  # sfumatura sulla larghezza: la matita sembra tonda
    top, bottom = QColor(_HUE["orange"][0]), QColor(_HUE["orange"][1])
    if dark:
        top, bottom = top.lighter(108), bottom.lighter(118)
    body.setColorAt(0.0, top)
    body.setColorAt(1.0, bottom)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(body))
    p.drawRect(QRectF(3.2, -w, body_end - 3.2, 2 * w))
    p.setBrush(QColor("#B9C3CE"))
    p.drawRect(QRectF(body_end, -w, 1.0, 2 * w))
    eraser = QPainterPath()
    eraser.addRoundedRect(QRectF(body_end + 1.0, -w, length - body_end - 1.0, 2 * w), 0.9, 0.9)
    p.setBrush(QColor("#F2738C"))
    p.drawPath(eraser)
    p.restore()


def _draw_toolbar_icon(p: QPainter, name: str, dark: bool) -> None:
    if name == "open":  # cartella aperta: retro più scuro, aletta davanti inclinata
        _fill(p, _path((2.2, 4.0), (7.4, 4.0), (9.2, 5.8), (16.4, 5.8), (16.4, 15.6), (2.2, 15.6)),
              _grad("folder_back", dark, 4, 16), 1.3)
        _fill(p, _path((4.6, 8.6), (18.4, 8.6), (16.2, 16.2), (1.8, 16.2)), _grad("folder", dark, 8.6, 16.2), 1.2)
        p.setPen(_pen(QColor(255, 255, 255, 140), 0.8))
        p.drawLine(QPointF(5.2, 9.3), QPointF(17.6, 9.3))
    elif name == "save":  # dischetto blu con otturatore ed etichetta
        _fill(p, _path((3.2, 3.2), (13.6, 3.2), (16.8, 6.4), (16.8, 16.8), (3.2, 16.8)), _grad("blue", dark, 3, 17), 1.4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#DCEBFF"))
        p.drawRoundedRect(QRectF(6.0, 3.2, 7.0, 4.4), 0.8, 0.8)
        p.setBrush(QColor(_HUE["blue"][1]))
        p.drawRoundedRect(QRectF(10.6, 4.0, 1.4, 2.8), 0.4, 0.4)
        p.setBrush(QColor("white"))
        p.drawRoundedRect(QRectF(5.4, 10.2, 9.2, 6.6), 1.2, 1.2)
        p.setPen(_pen(QColor("#9FC2F5"), 0.9))
        p.drawLine(QPointF(7.2, 12.8), QPointF(12.8, 12.8))
        p.drawLine(QPointF(7.2, 14.8), QPointF(11.2, 14.8))
    elif name == "reload":  # freccia circolare in senso orario, punta in alto
        cx, cy, r = 10.0, 10.6, 6.2
        brush = _grad("teal", dark, cy - r - 2, cy + r + 1)
        p.setPen(_pen(brush, 2.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        start = 98.0
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(start * 16), int(282 * 16))
        phi = math.radians(start)
        bx, by = cx + r * math.cos(phi), cy - r * math.sin(phi)
        dx, dy = math.sin(phi), math.cos(phi)  # direzione oraria sullo schermo
        nx, ny = -dy, dx
        _fill(p, _path((bx + dx * 4.2, by + dy * 4.2), (bx + nx * 3.6 - dx * 0.4, by + ny * 3.6 - dy * 0.4),
                       (bx - nx * 3.6 - dx * 0.4, by - ny * 3.6 - dy * 0.4)), brush, 1.2)
    elif name in ("diff_prev", "diff_next"):  # freccia indaco verso una modifica (barra ambra)
        up = name == "diff_prev"
        bar = QRectF(3.2, 2.2 if up else 14.2, 13.6, 3.6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_grad("amber", dark, bar.top(), bar.bottom()))
        p.drawRoundedRect(bar, 1.8, 1.8)
        _arrow(p, 10.0, 18.0 if up else 2.0, 8.0 if up else 12.0, dark)
    elif name == "follow":  # occhio viola: la vista segue Claude
        smooth = QPainterPath()
        smooth.moveTo(1.6, 10.0)
        smooth.cubicTo(5.0, 3.6, 15.0, 3.6, 18.4, 10.0)
        smooth.cubicTo(15.0, 16.4, 5.0, 16.4, 1.6, 10.0)
        _fill(p, smooth, _grad("indigo", dark, 4.0, 16.0), 1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(10.0, 10.0), 3.9, 3.9)
        p.setBrush(QColor("#2B2370"))
        p.drawEllipse(QPointF(10.0, 10.0), 2.1, 2.1)
    elif name == "terminal":  # finestra scura con il prompt verde ">_"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3A4250" if dark else "#2D3440"))
        p.drawRoundedRect(QRectF(1.8, 3.2, 16.4, 13.6), 2.6, 2.6)
        green = _grad("green", dark, 6.0, 14.0)
        p.setPen(_pen(green, 1.9))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(_path((5.0, 7.0), (8.0, 10.0), (5.0, 13.0), closed=False))
        p.drawLine(QPointF(9.8, 13.4), QPointF(14.6, 13.4))
    elif name == "accept":  # cerchio verde con spunta bianca: ok alle modifiche, vista normale
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_grad("green", dark, 2.4, 17.6))
        p.drawEllipse(QPointF(10.0, 10.0), 7.6, 7.6)
        p.setPen(_pen(QColor("white"), 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(_path((6.2, 10.3), (8.9, 13.0), (14.0, 7.4), closed=False))
    elif name in ("rung_above", "rung_below"):  # rung + distintivo verde con "+" sopra o sotto
        above = name == "rung_above"
        _rung(p, 14.4 if above else 5.6, dark)
        _badge(p, 10.0, 5.2 if above else 14.8, 4.4, "green", "+", dark)
    elif name == "rung_edit":  # rung + matita
        _rung(p, 5.6, dark)
        _pencil(p, (5.2, 17.8), 13.2, dark)
    elif name == "rung_delete":  # rung barrato da un distintivo rosso con "×"
        _rung(p, 10.0, dark, contact=False)
        _badge(p, 10.0, 10.0, 4.6, "red", "x", dark)
    elif name in ("move_up", "move_down"):  # rung + freccia indaco nella direzione dello spostamento
        up = name == "move_up"
        _rung(p, 14.6 if up else 5.4, dark)
        _arrow(p, 10.0, 10.0 if up else 10.0, 2.0 if up else 18.0, dark)
    # simboli ladder della palette (come la barra Bit di Studio 5000)
    elif name in ("XIC", "XIO"):  # contatto -| |-  /  -|/|-
        _wire(p, 10.0, ((0.8, 6.0), (14.0, 19.2)), dark)
        _contact(p, 7.0, 13.0, 4.0, 16.0, dark, width=2.0)  # piastre sui pixel interi: nitide a 20 px
        if name == "XIO":  # barra obliqua staccata dalle piastre, altrimenti a 20 px sembra una "N"
            p.setPen(_pen(_grad("blue", dark, 5.6, 14.4), 1.5))
            p.drawLine(QPointF(9.2, 14.4), QPointF(10.8, 5.6))
    elif name in ("OTE", "OTL", "OTU"):  # bobina -( )-  /  -(L)-  /  -(U)-
        _wire(p, 10.0, ((0.8, 3.7), (16.3, 19.2)), dark)
        brush = _grad("orange", dark, 3.6, 16.4)
        p.setPen(_pen(brush, 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(3.6, 3.6, 8.4, 12.8), 118 * 16, 124 * 16)
        p.drawArc(QRectF(8.0, 3.6, 8.4, 12.8), -62 * 16, 124 * 16)
        p.setPen(_pen(brush, 1.7))
        if name == "OTL":
            p.drawPath(_path((8.7, 6.9), (8.7, 13.1), (11.7, 13.1), closed=False))
        elif name == "OTU":
            u = QPainterPath()
            u.moveTo(8.5, 6.9)
            u.lineTo(8.5, 11.2)
            u.cubicTo(8.5, 13.7, 11.5, 13.7, 11.5, 11.2)
            u.lineTo(11.5, 6.9)
            p.drawPath(u)
    elif name == "Ramo":  # ramo parallelo: filo sopra, percorso in parallelo sotto con un contatto
        _wire(p, 5.6, ((0.8, 19.2),), dark)
        p.setPen(_pen(_grad("teal", dark, 5.6, 15.0), 1.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(_path((4.0, 5.6), (4.0, 14.6), (8.1, 14.6), closed=False))
        p.drawPath(_path((11.9, 14.6), (16.0, 14.6), (16.0, 5.6), closed=False))
        _contact(p, 8.6, 11.4, 10.6, 18.6, dark, width=1.8)


def _wire(p: QPainter, y: float, spans, dark: bool) -> None:
    """Tratti di filo neutro alla quota y."""
    p.setPen(_pen(_neutral(dark), 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for x1, x2 in spans:
        p.drawLine(QPointF(x1, y), QPointF(x2, y))


def _contact(p: QPainter, x1: float, x2: float, y1: float, y2: float, dark: bool, width: float = 2.2) -> None:
    """Le due piastre di un contatto: barre piene blu con la sfumatura della famiglia."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_grad("blue", dark, y1, y2))
    for x in (x1, x2):
        p.drawRoundedRect(QRectF(x - width / 2, y1, width, y2 - y1), width / 2, width / 2)


def _disabled(pm: QPixmap) -> QPixmap:
    """Versione disattivata: in scala di grigi e semitrasparente."""
    img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    data = bytearray(img.constBits())
    for row in range(h):
        base = row * bpl
        for i in range(base, base + 4 * w, 4):  # B G R A
            a = data[i + 3]
            if a:
                g = (data[i] * 29 + data[i + 1] * 150 + data[i + 2] * 77) >> 8
                data[i] = data[i + 1] = data[i + 2] = g
                data[i + 3] = a * 9 // 20
    out = QImage(bytes(data), w, h, bpl, QImage.Format.Format_ARGB32)
    return QPixmap.fromImage(out.copy())


@lru_cache(maxsize=None)
def toolbar_icon(name: str, dark: bool = False) -> QIcon:
    """Icona a colori della barra principale (versioni per tema chiaro e scuro)."""
    ic = QIcon()
    for size in _TB_SIZES:
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 20.0, size / 20.0)
        _draw_toolbar_icon(p, name, dark)
        p.end()
        ic.addPixmap(pm, QIcon.Mode.Normal)
        ic.addPixmap(_disabled(pm), QIcon.Mode.Disabled)
    return ic


PALETTE_ICONS = ("XIC", "XIO", "OTE", "OTL", "OTU", "Ramo")
TOOLBAR_ICONS = ("open", "save", "reload", "diff_prev", "diff_next", "accept", "follow", "terminal", "rung_above",
                 "rung_below",
                 "rung_edit", "rung_delete", "move_up", "move_down")


# --------------------------------------------------------------- icona dell'applicazione
# Un rung |—( ✦ )—| su una piastrella blu: barre di alimentazione e filo bianchi, bobina arancio
# (il colore delle uscite nella palette) e dentro la bobina la stella dell'assistente.
# Niente contatto: con barre, contatto e bobina i tratti verticali erano troppi e a 16-24 px si
# confondevano ("HЮH"). Sopra i 32 px il disegno è su griglia 64; a 16 e 24 px (barra del titolo,
# barra delle applicazioni) è ridisegnato a pixel interi e la bobina diventa un pallino arancio.

APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
_APP_TILE = ("#3388F6", "#1443AE")  # sfumatura della piastrella (alto, basso)
_APP_SPARK = QColor("#FFF1D2")
_APP_SHADOW = QColor(8, 30, 90, 70)
_APP_PIXELS = {  # dimensione: (raggio della piastrella, rettangoli bianchi x y w h, pallino della bobina)
    16: (3.5, ((2, 3, 2, 10), (12, 3, 2, 10), (4, 7, 2, 2), (10, 7, 2, 2)), QRectF(5.4, 5.4, 5.2, 5.2)),
    24: (5.0, ((3, 4, 2, 16), (19, 4, 2, 16), (5, 11, 3, 2), (16, 11, 3, 2)), QRectF(9.0, 9.0, 6.0, 6.0)),
}


def _sparkle(cx: float, cy: float, r: float, waist: float = 0.2) -> QPainterPath:
    """Stella a quattro punte con i lati concavi."""
    c = QPointF(cx, cy)
    tips = [QPointF(cx, cy - r), QPointF(cx + r, cy), QPointF(cx, cy + r), QPointF(cx - r, cy)]
    path = QPainterPath()
    path.moveTo(tips[0])
    for a, b in zip(tips, tips[1:] + tips[:1]):
        path.quadTo(c + (a + b - c * 2) * waist, b)
    path.closeSubpath()
    return path


def _app_tile(p: QPainter, rect: QRectF, radius: float, rim: bool) -> QPainterPath:
    tile = QPainterPath()
    tile.addRoundedRect(rect, radius, radius)
    g = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
    g.setColorAt(0.0, QColor(_APP_TILE[0]))
    g.setColorAt(1.0, QColor(_APP_TILE[1]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawPath(tile)
    if rim:  # bordo interno chiaro in alto che sfuma verso il basso: dà spessore senza stacchi netti
        fade = QLinearGradient(0.0, rect.top(), 0.0, rect.top() + rect.height() * 0.45)
        fade.setColorAt(0.0, QColor(255, 255, 255, 90))
        fade.setColorAt(1.0, QColor(255, 255, 255, 0))
        inner = QPainterPath()
        inner.addRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), radius - 0.6, radius - 0.6)
        p.setPen(QPen(QBrush(fade), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(inner)
    return tile


def _app_rung(p: QPainter, line, coil, spark) -> None:
    """Il rung su griglia 64: barre, filo, i due archi della bobina e la stella al centro."""
    y = cx = 32.0
    off, w, h = 4.2, 12.5, 24.0  # scostamento di ciascun arco dal centro, larghezza e altezza dell'ellisse
    reach = off + w / 2
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(line, 4.6))
    for x in (12.0, 52.0):
        p.drawLine(QPointF(x, 13.0), QPointF(x, 51.0))
    p.setPen(_pen(line, 3.4))
    p.drawLine(QPointF(12.0, y), QPointF(cx - reach + 1.0, y))
    p.drawLine(QPointF(cx + reach - 1.0, y), QPointF(52.0, y))
    p.setPen(_pen(coil, 4.4))
    p.drawArc(QRectF(cx - off - w / 2, y - h / 2, w, h), 116 * 16, 128 * 16)
    p.drawArc(QRectF(cx + off - w / 2, y - h / 2, w, h), -64 * 16, 128 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(spark)
    p.drawPath(_sparkle(cx, y, 7.0))


def _draw_app_icon(p: QPainter, size: int) -> None:
    if size in _APP_PIXELS:
        radius, bars, dot = _APP_PIXELS[size]
        _app_tile(p, QRectF(0.5, 0.5, size - 1.0, size - 1.0), radius, rim=False)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)  # tratti sui pixel interi: nitidi
        for x, y, w, h in bars:
            p.fillRect(x, y, w, h, QColor("white"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_grad("orange", False, dot.top(), dot.bottom()))
        p.drawEllipse(dot)
        return
    p.scale(size / 64.0, size / 64.0)
    detailed = size >= 48  # bordo chiaro e ombra a 32 px sarebbero solo sporcizia
    p.setClipPath(_app_tile(p, QRectF(2, 2, 60, 60), 13.5, rim=detailed))
    if detailed:  # ombra appena sotto il disegno: lo stacca dalla piastrella
        p.save()
        p.translate(0, 1.4)
        _app_rung(p, _APP_SHADOW, _APP_SHADOW, _APP_SHADOW)
        p.restore()
    _app_rung(p, QColor("white"), _grad("orange", False, 20, 44), _APP_SPARK)


@lru_cache(maxsize=None)
def app_icon() -> QIcon:
    """Icona dell'applicazione (finestra ed EXE: tools/make_icon.py ne ricava il file .ico)."""
    ic = QIcon()
    for size in APP_ICON_SIZES:
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _draw_app_icon(p, size)
        p.end()
        ic.addPixmap(pm)
    return ic
