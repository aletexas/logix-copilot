"""Sessione di lavoro su un file L5X (senza Qt): caricamento, modifiche locali, salvataggio.

La sessione non tiene mai aperto il file: ogni lettura è "leggi tutto e chiudi".
La GUI la usa così:
    s = Session(path); s.load()
    s.set_rungs(key, rungs)            # modifiche locali (in memoria)
    res = s.save()                     # merge con il file attuale su disco
    if res.status is SaveStatus.CONFLICTS: ... s.save({key: "mine"|"disk"})
"""

from __future__ import annotations

import enum
import os
import re
from dataclasses import dataclass, field

from i18n import tr

from l5x.document import Document, RoutineKey, sha256
from l5x.edit import RungData, current_rungs
from l5x.errors import ExternalChangeError, L5XError, ReadOnlyError, SaveBlockedError, SaveError
from l5x.fileio import FileStamp, make_backup, read_bytes, safe_write, stamp
from l5x.rawxml import apply_patches
from l5x.tag_change import (RenamePlan, TagChange, TagOverlay, change_error, normalize, rename_plan, spec_error,
                            tag_change_patches)
from l5x.tag_edit import TagSpec, tag_patches, validate as validate_tag

from .merge import Conflict, RoutineEdit, plan_merge


class SaveStatus(enum.Enum):
    NOTHING = "nothing"  # nessuna modifica effettiva: il file non è stato scritto
    SAVED = "saved"
    CONFLICTS = "conflicts"


@dataclass
class SaveResult:
    status: SaveStatus
    conflicts: list[Conflict] = field(default_factory=list)
    backup_path: str | None = None
    applied: list[RoutineKey] = field(default_factory=list)
    dropped: list[RoutineKey] = field(default_factory=list)
    tags_added: list[TagSpec] = field(default_factory=list)
    tags_skipped: list[TagSpec] = field(default_factory=list)  # esistevano già su disco
    tags_changed: list[TagChange] = field(default_factory=list)
    tags_missing: list[TagChange] = field(default_factory=list)  # tag modificati spariti dal disco


class Session:
    def __init__(self, path: str, *, backup: bool = True, keep_backups: int = 10, write_timeout: float = 5.0):
        self.path = os.path.abspath(path)
        self.backup = backup
        self.keep_backups = keep_backups
        self.write_timeout = write_timeout
        self.doc: Document | None = None
        self.stamp: FileStamp | None = None
        self.edits: dict[RoutineKey, RoutineEdit] = {}
        self.tag_adds: list[TagSpec] = []  # tag nuovi, scritti nel file al salvataggio
        self.tag_changes: list[TagChange] = []  # tag esistenti modificati (nome, descrizione...)
        # cosa hanno introdotto o tolto le proposte di Claude (per evidenziarle a parte), per routine:
        # chiavi dei rung (RungData.key) e testi delle righe ST
        self.claude_added: dict[RoutineKey, set] = {}
        self.claude_removed: dict[RoutineKey, set] = {}
        self._backup_done = False

    # ------------------------------------------------------------ lettura
    def read_document(self) -> Document:
        """Legge e analizza il file attuale (non modifica lo stato della sessione)."""
        return Document(read_bytes(self.path), self.path)

    def load(self, keep_edits: bool = False) -> Document:
        """Carica (o ricarica) il file. In caso di errore lo stato precedente resta intatto."""
        st = stamp(self.path)
        doc = self.read_document()
        self.doc, self.stamp = doc, st
        if not keep_edits:
            self.edits.clear()
            self.tag_adds.clear()
            self.tag_changes.clear()
        return doc

    reload = load

    def accept(self, doc: Document, st: FileStamp | None, keep_edits: bool = True) -> None:
        """Adotta un documento letto altrove (es. in un thread di caricamento)."""
        self.doc, self.stamp = doc, st
        if not keep_edits:
            self.edits.clear()
            self.tag_adds.clear()
            self.tag_changes.clear()
        self._prune_marks()

    def disk_changed(self) -> bool:
        """True se il contenuto su disco è diverso dall'ultimo caricato."""
        st = stamp(self.path)
        if st is not None and st == self.stamp:
            return False
        try:
            return sha256(read_bytes(self.path)) != (self.doc.sha256 if self.doc else None)
        except OSError:
            return True

    # ------------------------------------------------------------ modifiche locali
    @property
    def read_only_reason(self) -> str | None:
        """Perché l'intero file è in sola lettura (versione di Logix Designer non supportata), o None."""
        return self.doc.version_problem if self.doc is not None else None

    def _check_writable(self) -> None:
        reason = self.read_only_reason
        if reason:
            raise ReadOnlyError(tr("File in sola lettura: {reason}", reason=reason))

    @property
    def has_changes(self) -> bool:
        return bool(self.edits or self.tag_adds or self.tag_changes)

    def overlay(self) -> TagOverlay:
        """Il documento con i tag nuovi e le modifiche ai tag non ancora salvati."""
        return TagOverlay(self.doc, self.tag_changes, self.tag_adds)

    def add_tag(self, spec: TagSpec) -> None:
        """Prepara un tag nuovo: viene scritto nel file al prossimo salvataggio."""
        self._check_writable()
        err = validate_tag(self.doc, spec, self.tag_adds)
        if not err and self.overlay().has_tag(spec.scope, spec.name):
            err = tr("Esiste già un tag {name} in {scope}", name=spec.name, scope=spec.scope_label)
        if err:
            raise L5XError(err)
        self.tag_adds.append(spec)

    def plan_rename(self, scope: tuple[str, str], old: str, new: str) -> RenamePlan:
        """Riferimenti che cambierebbero rinominando il tag `old` (nome attuale) in `new`."""
        return rename_plan(self.doc, scope, old, new, self.rungs_of, self.lines_of, self.overlay())

    def edit_tag(self, scope: tuple[str, str], name: str, *, new_name: str | None = None,
                 description: str | None = None, data_type: str | None = None, alias_for: str | None = None,
                 constant: bool | None = None, external_access: str | None = None,
                 dry_run: bool = False) -> RenamePlan | None:
        """Modifica un tag (name = nome attuale). None = campo invariato.

        Con la rinomina aggiorna anche rung, righe ST e alias che lo usano; restituisce
        il piano della rinomina (None se il nome non cambia). Solleva L5XError se non si può.
        dry_run: solo controlli e piano, senza cambiare nulla (per la finestra di modifica).
        """
        self._check_writable()
        ov = self.overlay()
        t, prev, spec = ov.in_scope(scope, name)
        rename = new_name is not None and new_name != name
        if spec is not None:  # tag nuovo, non ancora nel file
            err = spec_error(spec, new_name, ov) if rename else None
            if not err and data_type is not None:
                dt = data_type.strip()
                if not dt:
                    err = tr("Indica il tipo di dato")
                elif not re.match(r"^[A-Za-z_][A-Za-z0-9_:]*$", dt):
                    err = tr("Tipo di dato non valido")
            if err:
                raise L5XError(err)
            plan = self._rename_refs(scope, name, new_name, dry_run) if rename else None
            if dry_run:
                return plan
            if rename:
                spec.name = new_name
            if description is not None:
                spec.description = description.strip()
            if data_type is not None:
                spec.data_type = data_type.strip()
            return plan
        if t is None:
            raise L5XError(tr("Tag {name} non trovato", name=name))
        if t.kind != "Tag" or scope[0] not in ("Controller", "Program"):
            raise ReadOnlyError(tr("{name}: si possono modificare solo i tag del controller e dei programmi", name=name))
        cand = TagChange(scope[0], scope[1], t.name)
        if prev is not None:
            cand.merge(prev)
        cand.merge(TagChange(scope[0], scope[1], t.name, new_name=new_name if rename else None,
                             description=description, data_type=data_type, alias_for=alias_for,
                             constant=constant, external_access=external_access))
        normalize(self.doc, cand)
        err = change_error(self.doc, cand, ov)
        if err:
            raise L5XError(err)
        plan = self._rename_refs(scope, name, new_name, dry_run) if rename else None
        if not dry_run:
            self._put_change(cand, replace=True)
        return plan

    def _rename_refs(self, scope, old: str, new: str, dry_run: bool = False) -> RenamePlan:
        plan = self.plan_rename(scope, old, new)
        if plan.blocked:
            where = ", ".join(f"{k.label()} ({why})" for k, why in plan.blocked)
            raise L5XError(tr("Non posso aggiornare tutti i riferimenti a {old}: {where}", old=old, where=where))
        if dry_run:
            return plan
        for k, rungs in plan.rungs.items():
            self.set_rungs(k, rungs)
        for k, lines in plan.lines.items():
            self.set_lines(k, lines)
        for ac in plan.alias_changes:
            self._put_change(ac)
        return plan

    def _put_change(self, ch: TagChange, replace: bool = False) -> None:
        i = next((i for i, c in enumerate(self.tag_changes)
                  if c.scope == ch.scope and c.name.lower() == ch.name.lower()), None)
        if i is not None and not replace:
            merged = self.tag_changes[i]
            merged.merge(ch)
            ch = merged
        normalize(self.doc, ch)
        if i is not None:
            del self.tag_changes[i]
        if not ch.empty:
            self.tag_changes.insert(i if i is not None else len(self.tag_changes), ch)

    def remove_pending_tag(self, scope: tuple[str, str], name: str) -> bool:
        """Toglie un tag nuovo non ancora salvato. False se non c'era."""
        n = name.lower()
        for i, t in enumerate(self.tag_adds):
            if t.scope == tuple(scope) and t.name.lower() == n:
                del self.tag_adds[i]
                return True
        return False

    def pending_tag(self, name: str, scope: tuple[str, str] | None = None) -> TagSpec | None:
        n = name.lower()
        return next((t for t in self.tag_adds if t.name.lower() == n and (scope is None or t.scope == scope)), None)

    def _editable(self, key: RoutineKey, kind: str):
        self._check_writable()
        r = self.doc.routine(key) if self.doc else None
        if r is None:
            raise ReadOnlyError(tr("Routine non trovata: {label}", label=key.label()))
        if r.read_only_reason:
            raise ReadOnlyError(tr("{label}: {reason}", label=key.label(), reason=r.read_only_reason))
        if r.type != kind:
            raise ReadOnlyError(tr("{label} non è una routine {kind}", label=key.label(), kind=kind))
        return r

    # ------------------------------------------------------------ proposte di Claude
    def _mark(self, key: RoutineKey, before: list, after: list, by_claude: bool) -> None:
        added = set(after) - set(before)
        removed = set(before) - set(after)
        a = self.claude_added.setdefault(key, set())
        r = self.claude_removed.setdefault(key, set())
        if by_claude:
            a |= added
            r |= removed
        else:
            # Conta il contenuto: un rung che l'utente riscrive ha testo nuovo e quindi è suo; se annulla e torna
            # la versione di Claude, torna "di Claude". Le eliminazioni fatte dall'utente sono sue.
            a -= added
            r -= removed

    def mark_claude_rungs(self, key: RoutineKey, before: list[RungData], after: list[RungData],
                          by_claude: bool = True) -> None:
        self._mark(key, [x.key for x in before], [x.key for x in after], by_claude)

    def mark_claude_lines(self, key: RoutineKey, before: list[str], after: list[str], by_claude: bool = True) -> None:
        self._mark(key, list(before), list(after), by_claude)

    def claude_marks(self, key: RoutineKey) -> tuple[set, set]:
        """(introdotti, tolti) da Claude in questa routine; vuoti se la routine non ha modifiche locali."""
        if key not in self.edits:
            return set(), set()
        return self.claude_added.get(key, set()), self.claude_removed.get(key, set())

    def claude_marked(self) -> list[RoutineKey]:
        """Routine con modifiche non salvate proposte (almeno in parte) da Claude."""
        out = []
        for k, e in self.edits.items():
            added, removed = self.claude_marks(k)
            items = [x.key for x in e.rungs] if e.rungs is not None else list(e.lines or [])
            if removed or any(x in added for x in items):
                out.append(k)
        return out

    def _prune_marks(self) -> None:
        for d in (self.claude_added, self.claude_removed):
            for k in [k for k, v in d.items() if k not in self.edits or not v]:
                del d[k]

    def set_rungs(self, key: RoutineKey, rungs: list[RungData]) -> None:
        r = self._editable(key, "RLL")
        prev = self.edits.get(key)
        rungs = list(rungs)
        if [x.key for x in rungs] == [x.key for x in current_rungs(r)] and (prev is None or prev.base_hash == r.sha256):
            self.edits.pop(key, None)
            return
        self.edits[key] = RoutineEdit(key, prev.base_hash if prev else r.sha256, rungs=rungs)

    def set_lines(self, key: RoutineKey, lines: list[str]) -> None:
        r = self._editable(key, "ST")
        prev = self.edits.get(key)
        lines = list(lines)
        if lines == (r.lines or []) and (prev is None or prev.base_hash == r.sha256):
            self.edits.pop(key, None)  # i segni di Claude restano: con Ripeti la proposta torna "di Claude"
            return
        self.edits[key] = RoutineEdit(key, prev.base_hash if prev else r.sha256, lines=lines)

    def rungs_of(self, key: RoutineKey) -> list[RungData]:
        e = self.edits.get(key)
        if e is not None and e.rungs is not None:
            return list(e.rungs)
        return current_rungs(self.doc.routine(key))

    def lines_of(self, key: RoutineKey) -> list[str]:
        e = self.edits.get(key)
        if e is not None and e.lines is not None:
            return list(e.lines)
        return list(self.doc.routine(key).lines or [])

    def discard(self, key: RoutineKey | None = None) -> None:
        if key is None:
            self.edits.clear()
            self.tag_adds.clear()
            self.tag_changes.clear()
        else:
            self.edits.pop(key, None)
        self._prune_marks()

    # ------------------------------------------------------------ salvataggio
    def save(self, resolutions: dict | None = None) -> SaveResult:
        """Rilegge il disco, fonde le modifiche e scrive solo se qualcosa cambia davvero."""
        if not self.has_changes:
            return SaveResult(SaveStatus.NOTHING)
        for _attempt in range(3):
            st = stamp(self.path)
            data = read_bytes(self.path)
            if self.doc is not None and sha256(data) == self.doc.sha256:
                disk = self.doc
            else:
                try:
                    disk = Document(data, self.path)
                except L5XError as e:
                    raise SaveError(tr("Il file su disco non è leggibile (forse è in scrittura): {err}", err=e)) from e
            if disk.version_problem:
                raise SaveBlockedError(tr("Il file su disco è in sola lettura: {reason}", reason=disk.version_problem))
            plan = plan_merge(disk, list(self.edits.values()), resolutions)
            if plan.conflicts:
                return SaveResult(SaveStatus.CONFLICTS, conflicts=plan.conflicts)
            # tag nuovi: se nel frattempo qualcuno li ha creati su disco, si tengono quelli
            added, skipped = [], []
            for spec in self.tag_adds:
                if disk.tags_in_scope(spec.scope).get(spec.name.lower()) is not None:
                    skipped.append(spec)
                    continue
                plan.patches += tag_patches(disk, spec)
                added.append(spec)
            # tag modificati: se nel frattempo sono spariti dal disco, la modifica si perde (e si dice)
            changed, missing = [], []
            for ch in self.tag_changes:
                if disk.tags_in_scope(ch.scope).get(ch.name.lower()) is None:
                    missing.append(ch)
                    continue
                plan.patches += tag_change_patches(disk, ch)
                changed.append(ch)
            new = apply_patches(disk.data, plan.patches)
            if new == disk.data:
                self._adopt(disk, st, plan.applied + plan.dropped)
                self.tag_adds.clear()
                self.tag_changes.clear()
                return SaveResult(SaveStatus.NOTHING, applied=plan.applied, dropped=plan.dropped,
                                  tags_skipped=skipped, tags_missing=missing)
            backup_path = None
            if self.backup and not self._backup_done:
                backup_path = make_backup(self.path, self.keep_backups, data=disk.data)
                self._backup_done = True

            def precondition(expected=disk.sha256):
                if sha256(read_bytes(self.path)) != expected:
                    raise ExternalChangeError(tr("Il file è cambiato durante il salvataggio"))

            try:
                safe_write(self.path, new, verify=lambda b: Document(b), precondition=precondition,
                           timeout=self.write_timeout)
            except ExternalChangeError:
                continue
            self._adopt(Document(new, self.path), stamp(self.path), plan.applied + plan.dropped)
            self.tag_adds.clear()
            self.tag_changes.clear()
            return SaveResult(SaveStatus.SAVED, backup_path=backup_path, applied=plan.applied, dropped=plan.dropped,
                              tags_added=added, tags_skipped=skipped, tags_changed=changed, tags_missing=missing)
        raise SaveError(tr("Il file continua a cambiare durante il salvataggio: riprova"))

    def _adopt(self, doc: Document, st: FileStamp | None, done_keys) -> None:
        self.doc, self.stamp = doc, st
        for k in done_keys:
            self.edits.pop(k, None)
        self._prune_marks()
