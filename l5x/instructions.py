"""Catalogo delle istruzioni ladder note: forma grafica e nomi dei parametri.

kind:
  contact  contatto sulla linea (XIC, XIO, ONS)
  coil     bobina a fine ramo (OTE, OTL, OTU, RES)
  box      istruzione a blocco con etichette dei parametri
I nomi dei parametri sono quelli mostrati da Studio 5000 (in inglese).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Callable

from i18n import tr


@dataclass(frozen=True)
class InstrDef:
    mnemonic: str
    kind: str
    params: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()  # bit di stato mostrati a destra del box (EN, DN, ...)
    variadic: bool = False  # numero di operandi variabile (JSR, SBR, RET, ...)
    title: str = ""


def _d(mn, kind, params=(), outputs=(), variadic=False, title=""):
    return InstrDef(mn, kind, tuple(params), tuple(outputs), variadic, title)


_SRC_DEST = ("Source", "Dest")
_AB_DEST = ("Source A", "Source B", "Dest")
_AB = ("Source A", "Source B")
_TIMER = ("Timer", "Preset", "Accum")
_COUNTER = ("Counter", "Preset", "Accum")

_DEFS = [
    # Bit
    _d("XIC", "contact", ("Bit",)),
    _d("XIO", "contact", ("Bit",)),
    _d("ONS", "contact", ("Storage Bit",)),
    _d("OTE", "coil", ("Bit",)),
    _d("OTL", "coil", ("Bit",)),
    _d("OTU", "coil", ("Bit",)),
    _d("RES", "coil", ("Structure",)),
    _d("OSR", "box", ("Storage Bit", "Output Bit"), title="One Shot Rising"),
    _d("OSF", "box", ("Storage Bit", "Output Bit"), title="One Shot Falling"),
    # Timer / contatori
    _d("TON", "box", _TIMER, ("EN", "DN"), title="Timer On Delay"),
    _d("TOF", "box", _TIMER, ("EN", "DN"), title="Timer Off Delay"),
    _d("RTO", "box", _TIMER, ("EN", "DN"), title="Retentive Timer On"),
    _d("CTU", "box", _COUNTER, ("CU", "DN"), title="Count Up"),
    _d("CTD", "box", _COUNTER, ("CD", "DN"), title="Count Down"),
    # Spostamento / copia
    _d("MOV", "box", _SRC_DEST, title="Move"),
    _d("MOVE", "box", _SRC_DEST, title="Move"),
    _d("MVM", "box", ("Source", "Mask", "Dest"), title="Masked Move"),
    _d("BTD", "box", ("Source", "Source Bit", "Dest", "Dest Bit", "Length"), title="Bit Field Distribute"),
    _d("SWPB", "box", ("Source", "Order Mode", "Dest"), title="Swap Byte"),
    _d("CLR", "box", ("Dest",), title="Clear"),
    _d("COP", "box", ("Source", "Dest", "Length"), title="Copy File"),
    _d("CPS", "box", ("Source", "Dest", "Length"), title="Synchronous Copy File"),
    _d("FLL", "box", ("Source", "Dest", "Length"), title="File Fill"),
    # Matematica
    _d("ADD", "box", _AB_DEST, title="Add"),
    _d("SUB", "box", _AB_DEST, title="Subtract"),
    _d("MUL", "box", _AB_DEST, title="Multiply"),
    _d("DIV", "box", _AB_DEST, title="Divide"),
    _d("MOD", "box", _AB_DEST, title="Modulo"),
    _d("XPY", "box", _AB_DEST, title="X To The Power Of Y"),
    _d("CPT", "box", ("Dest", "Expression"), title="Compute"),
    _d("AND", "box", _AB_DEST, title="Bitwise And"),
    _d("OR", "box", _AB_DEST, title="Bitwise Inclusive Or"),
    _d("XOR", "box", _AB_DEST, title="Bitwise Exclusive Or"),
    _d("BAND", "box", _AB_DEST, title="Boolean And"),
    _d("BOR", "box", _AB_DEST, title="Boolean Or"),
    _d("NOT", "box", _SRC_DEST, title="Bitwise Not"),
    *[_d(m, "box", _SRC_DEST, title=t) for m, t in [
        ("SQR", "Square Root"), ("SQRT", "Square Root"), ("ABS", "Absolute Value"), ("NEG", "Negate"),
        ("SIN", "Sine"), ("COS", "Cosine"), ("TAN", "Tangent"), ("ASN", "Arc Sine"),
        ("ACS", "Arc Cosine"), ("ATN", "Arc Tangent"), ("LN", "Natural Log"), ("LOG", "Log Base 10"),
        ("DEG", "Degrees"), ("RAD", "Radians"), ("TRN", "Truncate"), ("TRUNC", "Truncate"),
        ("FRD", "From BCD"), ("TOD", "To BCD"), ("UPPER", "Upper Case"), ("LOWER", "Lower Case"),
        ("DTOS", "DINT To String"), ("STOD", "String To DINT"), ("RTOS", "REAL To String"),
        ("STOR", "String To REAL"),
    ]],
    _d("SCP", "box", ("SCP", "Input", "Input Min", "Input Max", "Scaled Min", "Scaled Max", "Output"),
       title="Scale with Parameters"),
    # Confronto
    _d("CMP", "box", ("Expression",), title="Compare"),
    *[_d(m, "box", _AB, title=t) for m, t in [
        ("EQU", "Equal"), ("EQ", "Equal"), ("NEQ", "Not Equal"), ("NE", "Not Equal"),
        ("GRT", "Greater Than"), ("GT", "Greater Than"), ("GEQ", "Greater Than or Equal"),
        ("GE", "Greater Than or Equal"), ("LES", "Less Than"), ("LT", "Less Than"),
        ("LEQ", "Less Than or Equal"), ("LE", "Less Than or Equal"),
    ]],
    _d("LIM", "box", ("Low Limit", "Test", "High Limit"), title="Limit Test"),
    _d("LIMIT", "box", ("Low Limit", "Test", "High Limit"), title="Limit Test"),
    _d("MEQ", "box", ("Source", "Mask", "Compare"), title="Mask Equal"),
    # Controllo del programma
    _d("JSR", "box", ("Routine Name", "Input Count"), variadic=True, title="Jump To Subroutine"),
    _d("SBR", "box", ("Input Par",), variadic=True, title="Subroutine"),
    _d("RET", "box", ("Return Par",), variadic=True, title="Return"),
    _d("JMP", "coil", ("Label Name",)),
    _d("LBL", "contact", ("Label Name",)),
    _d("JXR", "box", ("External Routine Name", "External Routine Control", "Parameter", "Return Parameter"),
       variadic=True, title="Jump to External Routine"),
    _d("SFR", "box", ("SFC Routine Name", "Target Step"), title="SFC Reset"),
    _d("SFP", "box", ("SFC Routine Name", "Target State"), title="SFC Pause"),
    _d("AFI", "contact", (), title="Always False"),
    _d("NOP", "box", (), title="No Operation"),
    _d("TND", "box", (), title="Temporary End"),
    _d("MCR", "coil", (), title="Master Control Reset"),
    _d("UID", "box", (), title="User Interrupt Disable"),
    _d("UIE", "box", (), title="User Interrupt Enable"),
    _d("EOT", "box", ("Data Bit",), title="End of Transition"),
    _d("EVENT", "box", ("Task",), title="Trigger Event Task"),
    _d("IOT", "box", ("Output Tag",), title="Immediate Output"),
    # Comunicazione / sistema
    _d("MSG", "box", ("Message Control",), ("EN", "DN", "ER"), title="Message"),
    _d("GSV", "box", ("Class Name", "Instance Name", "Attribute Name", "Dest"), title="Get System Value"),
    _d("SSV", "box", ("Class Name", "Instance Name", "Attribute Name", "Source"), title="Set System Value"),
    # File / array
    _d("FAL", "box", ("Control", "Length", "Position", "Mode", "Dest", "Expression"), ("EN", "DN", "ER"),
       title="File Arith/Logical"),
    _d("FSC", "box", ("Control", "Length", "Position", "Mode", "Expression"), ("EN", "DN", "ER"),
       title="File Search/Compare"),
    _d("BSL", "box", ("Array", "Control", "Source Bit", "Length"), ("EN", "DN", "ER"), title="Bit Shift Left"),
    _d("BSR", "box", ("Array", "Control", "Source Bit", "Length"), ("EN", "DN", "ER"), title="Bit Shift Right"),
    _d("FFL", "box", ("Source", "FIFO", "Control", "Length", "Position"), ("EN", "DN", "EM"), title="FIFO Load"),
    _d("FFU", "box", ("FIFO", "Dest", "Control", "Length", "Position"), ("EU", "DN", "EM"), title="FIFO Unload"),
    _d("LFL", "box", ("Source", "LIFO", "Control", "Length", "Position"), ("EN", "DN", "EM"), title="LIFO Load"),
    _d("LFU", "box", ("LIFO", "Dest", "Control", "Length", "Position"), ("EU", "DN", "EM"), title="LIFO Unload"),
    _d("SQO", "box", ("Array", "Mask", "Dest", "Control", "Length", "Position"), ("EN", "DN", "ER"),
       title="Sequencer Output"),
    _d("SQI", "box", ("Array", "Mask", "Source", "Control", "Length", "Position"), title="Sequencer Input"),
    _d("SQL", "box", ("Array", "Source", "Control", "Length", "Position"), ("EN", "DN", "ER"),
       title="Sequencer Load"),
    _d("SIZE", "box", ("Source", "Dimension To Vary", "Size"), title="Size In Elements"),
    _d("CONCAT", "box", ("Source A", "Source B", "Dest"), title="String Concatenate"),
    _d("MID", "box", ("Source", "Qty", "Start", "Dest"), title="Middle String"),
    _d("FIND", "box", ("Source", "Search", "Start", "Result"), title="Find String"),
    _d("DELETE", "box", ("Source", "Qty", "Start", "Dest"), title="String Delete"),
    _d("INSERT", "box", ("Source A", "Source B", "Start", "Dest"), title="Insert String"),
    _d("PID", "box", ("PID", "Process Variable", "Tieback", "Control Variable", "PID Master Loop",
                      "Inhold Bit", "Inhold Value"), variadic=True, title="Proportional Integral Derivative"),
]

# Istruzioni di motion e safety: box con numero di operandi variabile (le etichette
# complete arriveranno con il rendering; qui servono a non segnalarle come sconosciute).
_MOTION = {
    "MSO": "Motion Servo On", "MSF": "Motion Servo Off", "MASD": "Motion Axis Shutdown",
    "MASR": "Motion Axis Shutdown Reset", "MAFR": "Motion Axis Fault Reset", "MAH": "Motion Axis Home",
    "MAJ": "Motion Axis Jog", "MAM": "Motion Axis Move", "MAS": "Motion Axis Stop",
    "MAG": "Motion Axis Gear", "MAPC": "Motion Axis Position Cam", "MATC": "Motion Axis Time Cam",
    "MCD": "Motion Change Dynamics", "MRP": "Motion Redefine Position", "MAOC": "Motion Arm Output Cam",
    "MDOC": "Motion Disarm Output Cam", "MAW": "Motion Arm Watch", "MDW": "Motion Disarm Watch",
    "MAR": "Motion Arm Registration", "MDR": "Motion Disarm Registration", "MGS": "Motion Group Stop",
    "MGSD": "Motion Group Shutdown", "MGSR": "Motion Group Shutdown Reset", "MGSP": "Motion Group Strobe Position",
    "MCS": "Motion Coordinated Stop", "MCLM": "Motion Coordinated Linear Move",
    "MCCM": "Motion Coordinated Circular Move", "MDO": "Motion Direct Drive On", "MDF": "Motion Direct Drive Off",
    "MDS": "Motion Drive Start",
}
_SAFETY = {
    "DCS": "Dual Channel Input Stop", "DCST": "Dual Channel Input Stop With Test",
    "DCSTL": "Dual Channel Input Stop With Test And Lock", "DCSTM": "Dual Channel Input Stop With Test And Mute",
    "DCM": "Dual Channel Input Monitor", "DCSRT": "Dual Channel Input Start", "DCA": "Dual Channel Input Analog",
    "DCAF": "Dual Channel Input Analog Float", "ESTOP": "Emergency Stop", "ROUT": "Redundant Output",
    "CROUT": "Configurable Redundant Output", "SMAT": "Safety Mat", "TSAM": "Two Sensor Asymmetrical Muting",
    "TSSM": "Two Sensor Symmetrical Muting", "THRS": "Two Hand Run Station", "THRSE": "Two Hand Run Station Enhanced",
    "CPM": "Configurable Press Motion", "CBCM": "Clutch Brake Continuous Mode", "CBIM": "Clutch Brake Inch Mode",
    "CBSSM": "Clutch Brake Single Stroke Mode", "SFX": "Safety Feedback Interface", "SDI": "Safe Direction",
    "SLS": "Safely-Limited Speed", "SS1": "Safe Stop 1", "SS2": "Safe Stop 2", "SOS": "Safe Operating Stop",
    "STO": "Safe Torque Off", "SBC": "Safe Brake Control", "SLP": "Safely-Limited Position",
    "SSM": "Safe Speed Monitor", "SCK": "Safety Check", "RIN": "Redundant Input", "FPMS": "Five Position Mode Selector",
    "ENPEN": "Enable Pendant", "LC": "Light Curtain",
}
for _mn, _title in {**_MOTION, **_SAFETY}.items():
    if _title:
        _DEFS.append(_d(_mn, "box", (), variadic=True, title=_title))

CATALOG: dict[str, InstrDef] = {d.mnemonic: d for d in _DEFS}


def lookup(mnemonic: str) -> InstrDef | None:
    return CATALOG.get(mnemonic.upper())


# ------------------------------------------------------------------ versioni (dialetti)
# Logix Designer v36 ha rinominato 16 istruzioni con i nomi IEC 61131-3 (note di rilascio
# Rockwell v36). I file scritti dalla v35 e precedenti usano i nomi classici, dalla v36 i nomi IEC.

RENAMES: dict[str, str] = {  # nome classico (<= v35) -> nome IEC (>= v36)
    "MOV": "MOVE", "EQU": "EQ", "NEQ": "NE", "GRT": "GT", "GEQ": "GE", "LES": "LT", "LEQ": "LE",
    "LIM": "LIMIT", "SQR": "SQRT", "TRN": "TRUNC", "XPY": "EXPT", "ACS": "ACOS", "ASN": "ASIN",
    "ATN": "ATAN", "TOD": "TO_BCD", "FRD": "BCD_TO",
}
LEGACY_NAMES: dict[str, str] = {v: k for k, v in RENAMES.items()}  # nome IEC -> nome classico

IEC_FROM_MAJOR = 36  # prima versione con i nomi IEC
MIN_SUPPORTED_MAJOR = 20
MAX_SUPPORTED_MAJOR = 38

# Le due grafie di ogni coppia sono la stessa istruzione: stessa forma, stessi parametri.
for _old, _new in RENAMES.items():
    _src = CATALOG.get(_old) or CATALOG[_new]
    for _mn in (_old, _new):
        CATALOG[_mn] = replace(_src, mnemonic=_mn)

_VERSION = re.compile(r"\s*[vV]?(\d{1,4})(?:\.\d+)*\s*")


def parse_major(software_revision: str | None) -> int | None:
    """Versione principale da SoftwareRevision ("38.00" -> 38); None se assente o illeggibile."""
    m = _VERSION.fullmatch(software_revision or "")
    return int(m.group(1)) if m else None


def is_renamed_name(name: str) -> bool:
    """Uno dei 32 nomi coinvolti nella rinomina v36 (16 classici + 16 IEC)."""
    mn = name.strip().upper()
    return mn in RENAMES or mn in LEGACY_NAMES


def lookup_unless_aoi(mnemonic: str, aoi_params: Callable[[str], list[str] | None] | None) -> InstrDef | None:
    """lookup(), ma una AOI del file che si chiama come uno dei 32 nomi rinominati e' la AOI, non l'istruzione."""
    if aoi_params is not None and is_renamed_name(mnemonic) and aoi_params(mnemonic) is not None:
        return None
    return lookup(mnemonic)


@lru_cache(maxsize=2)
def _valid_mnemonics(uses_iec: bool) -> tuple[str, ...]:
    foreign = LEGACY_NAMES if not uses_iec else RENAMES
    return tuple(sorted(mn for mn in CATALOG if mn not in foreign))


@dataclass(frozen=True)
class Dialect:
    """Grafia delle istruzioni rinominate per una versione di Logix Designer.

    major None = versione sconosciuta: si usano i nomi IEC (i più recenti), ma la
    versione non è supportata (il file va aperto in sola lettura).
    """

    major: int | None

    @property
    def uses_iec(self) -> bool:
        return self.major is None or self.major >= IEC_FROM_MAJOR

    @property
    def supported(self) -> bool:
        return self.major is not None and MIN_SUPPORTED_MAJOR <= self.major <= MAX_SUPPORTED_MAJOR

    @property
    def product(self) -> str:
        """"Logix Designer v38" (per i messaggi)."""
        return (f"Logix Designer v{self.major}" if self.major is not None
                else tr("questa versione di Logix Designer"))

    @property
    def label(self) -> str:
        """Testo breve per l'interfaccia, es. "v38 (nomi IEC)" o "v33 (nomi classici)"."""
        if self.major is not None:
            if self.uses_iec:
                return tr("v{major} (nomi IEC)", major=self.major)
            return tr("v{major} (nomi classici)", major=self.major)
        if self.uses_iec:
            return tr("versione sconosciuta (nomi IEC)")
        return tr("versione sconosciuta (nomi classici)")

    def spelling(self, mnemonic: str) -> str:
        """Il nome giusto in questo dialetto (in maiuscolo) per una delle due grafie; gli altri restano uguali."""
        mn = mnemonic.strip().upper()
        return (RENAMES if self.uses_iec else LEGACY_NAMES).get(mn, mn)

    def wrong_spelling(self, mnemonic: str) -> str | None:
        """Se il nome è la grafia dell'altro dialetto, il nome giusto per questo; altrimenti None."""
        return (RENAMES if self.uses_iec else LEGACY_NAMES).get(mnemonic.strip().upper())

    def mnemonics(self) -> list[str]:
        """Nomi del catalogo validi in questo dialetto, in ordine alfabetico."""
        return list(_valid_mnemonics(self.uses_iec))

    def foreign_mnemonics(self) -> list[str]:
        """I 16 nomi dell'altro dialetto (quelli da non usare in questo), in ordine alfabetico."""
        return sorted(RENAMES if self.uses_iec else LEGACY_NAMES)


def dialect_for(major: int | None) -> Dialect:
    return Dialect(major)
