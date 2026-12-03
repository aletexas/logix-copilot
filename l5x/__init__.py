"""Modello L5X indipendente da Qt: lettura fedele, parser ladder, patch chirurgiche."""

from .document import Document, Routine, RoutineKey, Rung, Tag, primary_text
from .edit import RungData, rll_patches, st_patches
from .errors import L5XError, L5XParseError, ReadOnlyError, SaveError
from .rawxml import Patch, apply_patches
from .rll_parser import RLLParseError, parse_rung, serialize, validate_rung

__all__ = [
    "Document", "Routine", "RoutineKey", "Rung", "Tag", "primary_text",
    "RungData", "rll_patches", "st_patches",
    "L5XError", "L5XParseError", "ReadOnlyError", "SaveError",
    "Patch", "apply_patches",
    "RLLParseError", "parse_rung", "serialize", "validate_rung",
]
