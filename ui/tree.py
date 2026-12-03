"""Albero del progetto, organizzato come l'Organizer di Studio 5000.

    Controller <nome>
        Tag del controller            (doppio clic: elenco dei tag)
        Gestore guasti / power-up     (se definiti)
    Task
        <task>                        programmi nell'ordine di esecuzione
            <programma>
                Parametri e tag locali
                <routine principale>
                <altre routine in ordine alfabetico>
        Non pianificati
    Add-On Instructions
    Tipi di dato                      (doppio clic su un tipo: elenco dei membri)
    Configurazione I/O                (moduli per porta: backplane, Ethernet)
"""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QLineEdit, QMenu, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout,
                               QWidget)

from i18n import tr, trc
from l5x.document import AOI, Document, Module, Program, Routine, RoutineKey, primary_text

from .icons import icon, routine_icon_name, with_dot

ROLE_ID = Qt.ItemDataRole.UserRole
ROLE_KEY = Qt.ItemDataRole.UserRole + 1
ROLE_ACT = Qt.ItemDataRole.UserRole + 2  # ("tags", scope) | ("datatype", nome) | ("module", nome)

_GREY = QBrush(QColor("#8a8a8a"))
_EDITED = QColor("#3d6fd9")

BUS_LABEL = {"5069": "5069 Backplane", "ICP": "1756 Backplane", "Compact": "Compact Bus", "CompactBus": "Compact Bus",
             "PointIO": "Point I/O", "Flex": "Flex Bus", "FlexBus": "Flex Bus", "DeviceNet": "DeviceNet",
             "ControlNet": "ControlNet", "RIO": "Remote I/O", "SERCOS": "SERCOS"}


def _desc(t: dict, lang) -> str:
    return primary_text(t, lang).strip()


def _natural(s: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)]


class ProjectTree(QWidget):
    routineActivated = Signal(object)  # RoutineKey: doppio clic o Invio -> apre (anche in una scheda nuova)
    routineSelected = Signal(object)  # RoutineKey: clic singolo -> passa alla scheda solo se già aperta
    xmlRequested = Signal(object)  # RoutineKey
    tagRefsRequested = Signal(str)  # nome del tag
    tagsRequested = Signal(str)  # scope da mostrare nell'elenco tag ("Tutti", "Programma X", "AOI X")
    dataTypeRequested = Signal(str)
    moduleRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.filter = QLineEdit(self)
        self.filter.setPlaceholderText(tr("Filtra per nome…"))
        self.filter.setClearButtonEnabled(True)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setExpandsOnDoubleClick(True)
        lay.addWidget(self.filter)
        lay.addWidget(self.tree)
        self.filter.textChanged.connect(self._apply_filter)
        self.tree.itemClicked.connect(self._on_click)
        self.tree.itemActivated.connect(self.activate)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self._saved_expansion: set[str] | None = None
        self._items_by_key: dict[RoutineKey, QTreeWidgetItem] = {}
        self._first = True

    # ------------------------------------------------------------ costruzione
    def _node(self, parent, text: str, nid: str, icon_name: str = "folder", tooltip: str = "",
              act: tuple | None = None) -> QTreeWidgetItem:
        it = QTreeWidgetItem(parent, [text])
        it.setData(0, ROLE_ID, nid)
        it.setIcon(0, icon(icon_name))
        if tooltip:
            it.setToolTip(0, tooltip)
        if act is not None:
            it.setData(0, ROLE_ACT, act)
        return it

    def _routine(self, parent, r: Routine, changed: bool, main: bool, lang) -> None:
        nid = "r:" + "|".join(r.key)
        name = routine_icon_name(r.type, r.protected)
        it = self._node(parent, r.name, nid, name)
        it.setData(0, ROLE_KEY, r.key)
        tips = [tr("Routine {type}", type=r.type or "?")]
        d = _desc(r.description, lang)
        if d:
            tips.append(d)
        if r.read_only_reason:
            tips.append(tr("Sola lettura: {reason}", reason=r.read_only_reason))
            if r.type not in ("RLL", "ST") or r.protected or r.is_context:
                it.setForeground(0, _GREY)
        if main:
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
            tips.append(tr("Routine principale"))
        if changed:
            it.setIcon(0, with_dot(name))
            tips.append(tr("Modificata nell'ultimo aggiornamento"))
        it.setToolTip(0, "\n".join(tips))
        self._items_by_key[r.key] = it

    def _program(self, parent, pr: Program, changed: set, lang) -> None:
        label = pr.name + (tr("  (contesto)") if pr.use == "Context" else "")
        ic = "program_safety" if (pr.class_ or "").lower() == "safety" else "program"
        pi = self._node(parent, label, f"p:{pr.name}", ic, _desc(pr.description, lang))
        if pr.use == "Context":
            pi.setForeground(0, _GREY)
        self._node(pi, tr("Parametri e tag locali"), f"pt:{pr.name}", "tags",
                   tr("{n} tag — doppio clic per l'elenco", n=len(pr.tags)), ("tags", f"Programma {pr.name}"))
        for r in pr.ordered_routines():
            self._routine(pi, r, r.key in changed, r.name == pr.main_routine, lang)

    def _aoi(self, parent, a: AOI, changed: set, lang) -> None:
        label = a.name + (f"  v{a.revision}" if a.revision else "") + (tr("  (contesto)") if a.use == "Context" else "")
        ai = self._node(parent, label, f"a:{a.name}", "aoi+lock" if a.protected else "aoi",
                        _desc(a.description, lang) + (tr("\nAOI protetta") if a.protected else ""))
        if a.use == "Context":
            ai.setForeground(0, _GREY)
        n = len(a.parameters) + len(a.local_tags)
        self._node(ai, tr("Parametri e tag locali"), f"ap:{a.name}", "tags",
                   tr("{n} tag — doppio clic per l'elenco", n=n), ("tags", f"AOI {a.name}"))
        for r in a.ordered_routines():
            self._routine(ai, r, r.key in changed, False, lang)

    def _io(self, doc: Document) -> None:
        mods = doc.modules
        if not mods:
            return
        lang = doc.language
        root = self._node(self.tree, tr("Configurazione I/O"), "io", "folder")
        names = {m.name for m in mods}
        kids: dict[tuple[str, str], list[Module]] = {}
        local = next((m for m in mods if m.parent == m.name), None)
        orphans = []
        for m in mods:
            if m is local:
                continue
            if m.parent in names:
                kids.setdefault((m.parent, m.parent_port), []).append(m)
            else:
                orphans.append(m)

        def sort_key(m: Module):
            a = m.address or ""
            return (0, int(a), "") if a.isdigit() else (1, 0, _natural(m.name))

        def module_node(parent, m: Module, on_bus: bool, label_name: str | None = None,
                        slot: str | None = None) -> QTreeWidgetItem:
            nm = label_name or m.name
            addr = slot if slot is not None else m.address
            label = f"[{addr}] {m.catalog} {nm}" if on_bus and addr else f"{m.catalog} {nm}"
            tip = [f"{m.name} — {m.catalog}"]
            if addr:
                tip.append(tr("Slot {addr}", addr=addr) if on_bus else tr("Indirizzo {addr}", addr=addr))
            d = _desc(m.description, lang)
            if d:
                tip.append(d)
            if m.inhibited:
                tip.append(tr("Modulo inibito"))
            it = self._node(parent, label, f"m:{m.name}", "module_off" if m.inhibited else "module", "\n".join(tip),
                            ("module", m.name))
            if m.inhibited or m.use == "Context":
                it.setForeground(0, _GREY)
            return it

        def add_ports(parent, m: Module, is_local: bool, depth: int = 0) -> None:
            if depth > 20:
                return
            eth = 0
            for p in m.ports:
                if p.upstream:
                    continue
                children = sorted(kids.get((m.name, p.id), []), key=sort_key)
                is_eth = p.type == "Ethernet"
                if is_eth:
                    eth += 1
                if not children and not is_local:
                    continue
                if is_eth:
                    label = f"A{eth}, Ethernet" if is_local else "Ethernet"
                else:
                    label = BUS_LABEL.get(p.type, p.type or "Bus")
                pi = self._node(parent, label, f"io:{m.name}:{p.id}", "ethernet" if is_eth else "bus")
                if is_local and p.id == m.parent_port:
                    module_node(pi, m, True, doc.controller_name or m.name, p.address or "0")
                for k in children:
                    ki = module_node(pi, k, not is_eth)
                    add_ports(ki, k, False, depth + 1)

        if local is not None:
            add_ports(root, local, True)
        for m in sorted(orphans, key=lambda m: _natural(m.name)):
            module_node(root, m, False)

    def populate(self, doc: Document, changed: set[RoutineKey] | None = None) -> None:
        changed = changed or set()
        expanded = self._expanded_ids() if not self._first else None
        current = self.tree.currentItem().data(0, ROLE_ID) if self.tree.currentItem() else None
        vscroll = self.tree.verticalScrollBar().value()
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        self._items_by_key.clear()
        lang = doc.language
        progs = {p.name: p for p in doc.programs}

        if doc.target_type == "Controller":
            title = tr("Controller {name}", name=doc.controller_name or doc.target_name)
        else:
            title = tr("{type} {name}  (esportazione parziale)", type=doc.target_type, name=doc.target_name)
        root = self._node(self.tree, title, "root", "controller", _desc(doc.controller_description, lang))
        n_tags = len(doc.controller_tags)
        self._node(root, tr("Tag del controller"), "ct", "tags",
                   tr("{n} tag del controller — doppio clic per l'elenco completo dei tag", n=n_tags),
                   ("tags", "Tutti"))
        handlers = []
        for attr, label in (("MajorFaultProgram", tr("Gestore guasti del controller")),
                            ("PowerLossProgram", tr("Gestore power-up"))):
            pname = doc.controller_attrs.get(attr)
            hi = self._node(root, label, f"h:{attr}", "folder")
            if pname and pname in progs:
                handlers.append(pname)
                self._program(hi, progs[pname], changed, lang)

        if doc.tasks:
            tk = self._node(self.tree, tr("Task"), "tasks", "folder")
            scheduled = set()
            for t in doc.tasks:
                safety = (t.class_ or "").lower() == "safety"
                label = t.name + (tr(" ({rate} ms)", rate=t.rate) if t.type == "PERIODIC" and t.rate else "")
                tip = [tr("Task {type}", type=t.type.lower())]
                if t.priority:
                    tip.append(tr("Priorità {n}", n=t.priority))
                if t.watchdog:
                    tip.append(tr("Watchdog {n} ms", n=t.watchdog))
                if t.inhibited:
                    tip.append(tr("Task inibito"))
                ti = self._node(tk, label, f"t:{t.name}", "task_safety" if safety else f"task_{t.type}",
                                "\n".join(tip))
                if t.inhibited:
                    ti.setForeground(0, _GREY)
                for pn in t.programs:
                    if pn in progs:
                        scheduled.add(pn)
                        self._program(ti, progs[pn], changed, lang)
            rest = [p for p in doc.programs if p.name not in scheduled and p.name not in handlers]
            ui = self._node(tk, tr("Non pianificati"), "unscheduled", "folder")
            for p in sorted(rest, key=lambda p: p.name.lower()):
                self._program(ui, p, changed, lang)
        elif doc.programs:
            pr = self._node(self.tree, tr("Programmi"), "programs", "folder")
            for p in doc.programs:
                if p.name not in handlers:
                    self._program(pr, p, changed, lang)

        if doc.aois:
            ao = self._node(self.tree, tr("Add-On Instructions"), "aois", "folder")
            for a in sorted(doc.aois, key=lambda a: a.name.lower()):
                self._aoi(ao, a, changed, lang)
        orphans = [r for r in doc.routines if r.key.kind == ""]
        if orphans:
            oi = self._node(self.tree, trc("cartella", "Routine"), "orphans", "folder")
            for r in orphans:
                self._routine(oi, r, r.key in changed, False, lang)
        if doc.datatypes:
            dts = self._node(self.tree, tr("Tipi di dato"), "dts", "folder")
            groups = [(tr("Definiti dall'utente"), "dtu", [d for d in doc.datatypes if d.family != "StringFamily"]),
                      (tr("Stringhe"), "dts_str", [d for d in doc.datatypes if d.family == "StringFamily"])]
            for label, gid, items in groups:
                if not items:
                    continue
                gi = self._node(dts, label, gid, "folder")
                for dt in sorted(items, key=lambda d: d.name.lower()):
                    n = sum(not m.hidden for m in dt.members)
                    tip = "\n".join(x for x in (_desc(dt.description, lang), tr("{n} membri — doppio clic per l'elenco", n=n))
                                    if x)
                    di = self._node(gi, dt.name, f"dt:{dt.name}", "datatype", tip, ("datatype", dt.name))
                    if dt.use == "Context":
                        di.setForeground(0, _GREY)
        self._io(doc)

        if expanded is None:
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                top.setExpanded(True)
                if top.data(0, ROLE_ID) == "tasks":
                    for k in range(top.childCount()):
                        top.child(k).setExpanded(True)
                if top.data(0, ROLE_ID) == "programs":
                    for k in range(top.childCount()):
                        top.child(k).setExpanded(True)
            self._first = False
        else:
            self._restore_expanded(expanded)
        if current:
            for it in self._iter():
                if it.data(0, ROLE_ID) == current:
                    self.tree.setCurrentItem(it)
                    break
        self.tree.setUpdatesEnabled(True)
        self.tree.verticalScrollBar().setValue(vscroll)
        if self.filter.text():
            self._apply_filter(self.filter.text())

    def reset(self) -> None:
        self.tree.clear()
        self._items_by_key.clear()
        self._first = True

    # ------------------------------------------------------------ utilità
    def _iter(self):
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            yield it.value()
            it += 1

    def find_item(self, nid: str) -> QTreeWidgetItem | None:
        return next((i for i in self._iter() if i.data(0, ROLE_ID) == nid), None)

    def _expanded_ids(self) -> set[str]:
        return {i.data(0, ROLE_ID) for i in self._iter() if i.isExpanded()}

    def _restore_expanded(self, ids: set[str]) -> None:
        for i in self._iter():
            i.setExpanded(i.data(0, ROLE_ID) in ids)

    def set_edited(self, keys: set[RoutineKey]) -> None:
        """Segna con * (e in corsivo) le routine con modifiche non salvate."""
        for key, it in self._items_by_key.items():
            edited = key in keys
            it.setText(0, key.name + (" *" if edited else ""))
            f = it.font(0)
            f.setItalic(edited)
            it.setFont(0, f)
            if edited:
                it.setForeground(0, QBrush(_EDITED))
            elif it.foreground(0).color() == _EDITED:
                it.setData(0, Qt.ItemDataRole.ForegroundRole, None)

    def item_for(self, key: RoutineKey) -> QTreeWidgetItem | None:
        return self._items_by_key.get(key)

    def select_routine(self, key: RoutineKey) -> None:
        it = self._items_by_key.get(key)
        if it is not None:
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)

    def routine_order(self) -> list[RoutineKey]:
        return [i.data(0, ROLE_KEY) for i in self._iter() if i.data(0, ROLE_KEY) is not None]

    def _on_click(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        key = item.data(0, ROLE_KEY)
        if key is not None:
            self.routineSelected.emit(key)

    def activate(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        """Doppio clic o Invio."""
        key = item.data(0, ROLE_KEY)
        if key is not None:
            self.routineActivated.emit(key)
            return
        act = item.data(0, ROLE_ACT)
        if not act:
            return
        kind, arg = act
        if kind == "tags":
            self.tagsRequested.emit(arg)
        elif kind == "datatype":
            self.dataTypeRequested.emit(arg)
        elif kind == "module":
            self.moduleRequested.emit(arg)

    def _context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        key = item.data(0, ROLE_KEY)
        act = item.data(0, ROLE_ACT)
        if key is not None:
            menu.addAction(tr("Apri"), lambda: self.routineActivated.emit(key))
            menu.addAction(tr("Mostra XML…"), lambda: self.xmlRequested.emit(key))
        elif act:
            text = {"tags": tr("Mostra elenco tag"), "datatype": tr("Mostra membri"),
                    "module": tr("Mostra XML del modulo…")}
            menu.addAction(text[act[0]], lambda: self.activate(item))
        if not menu.isEmpty():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _apply_filter(self, text: str) -> None:
        text = text.strip().lower()
        if text and self._saved_expansion is None:
            self._saved_expansion = self._expanded_ids()

        def visit(item: QTreeWidgetItem) -> bool:
            any_child = False
            for i in range(item.childCount()):
                any_child |= visit(item.child(i))
            match = not text or text in item.text(0).lower()
            visible = match or any_child
            item.setHidden(not visible)
            if text and any_child:
                item.setExpanded(True)
            return visible

        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i))
        if not text and self._saved_expansion is not None:
            self._restore_expanded(self._saved_expansion)
            self._saved_expansion = None
