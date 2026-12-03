"""Merge a livello di routine tra le modifiche locali e il file attuale su disco.

Ogni modifica locale ricorda l'hash della routine *base* (come era quando l'utente
ha iniziato a modificarla). Al salvataggio:
* routine invariata su disco  -> si applicano le patch al file attuale;
* routine cambiata su disco   -> conflitto, a meno che l'utente non scelga
                                 "mine" (vince la mia) o "disk" (vince il disco);
* le routine non toccate da me restano esattamente come sono su disco.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from i18n import tr

from l5x.document import Document, Routine, RoutineKey
from l5x.edit import RungData, rll_patches, st_patches
from l5x.rawxml import Patch

MINE = "mine"
DISK = "disk"


@dataclass
class RoutineEdit:
    key: RoutineKey
    base_hash: str
    rungs: list[RungData] | None = None
    lines: list[str] | None = None

    @property
    def kind(self) -> str:
        return "RLL" if self.rungs is not None else "ST"


@dataclass
class Conflict:
    key: RoutineKey
    reason: str  # "modified" | "missing" | "readonly" | "type"
    message: str
    edit: RoutineEdit
    disk_routine: Routine | None = None

    @property
    def resolvable(self) -> bool:
        """Solo i conflitti "modified" ammettono la scelta "Mantieni la mia"."""
        return self.reason == "modified"


@dataclass
class MergePlan:
    patches: list[Patch] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    applied: list[RoutineKey] = field(default_factory=list)
    dropped: list[RoutineKey] = field(default_factory=list)


def routine_patches(doc: Document, routine: Routine, edit: RoutineEdit) -> list[Patch]:
    if edit.rungs is not None:
        return rll_patches(doc, routine, edit.rungs)
    return st_patches(doc, routine, edit.lines or [])


def plan_merge(disk: Document, edits, resolutions: dict | None = None) -> MergePlan:
    resolutions = resolutions or {}
    plan = MergePlan()
    for e in edits:
        res = resolutions.get(e.key)
        if res == DISK:
            plan.dropped.append(e.key)
            continue
        r = disk.routine(e.key)
        if r is None:
            plan.conflicts.append(Conflict(e.key, "missing", tr("La routine non esiste più nel file su disco"), e))
            continue
        if r.read_only_reason:
            plan.conflicts.append(Conflict(e.key, "readonly", tr("Su disco la routine è ora: {reason}", reason=r.read_only_reason),
                                           e, r))
            continue
        if r.type != e.kind:
            plan.conflicts.append(Conflict(e.key, "type", tr("Su disco la routine è ora di tipo {type}", type=r.type), e, r))
            continue
        if r.sha256 != e.base_hash and res != MINE:
            plan.conflicts.append(Conflict(e.key, "modified", tr("La routine è stata modificata anche su disco"), e, r))
            continue
        plan.patches += routine_patches(disk, r, e)
        plan.applied.append(e.key)
    return plan
