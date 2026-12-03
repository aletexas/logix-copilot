"""Colori e font dell'interfaccia, con tema chiaro e scuro.

THEME è un'unica istanza condivisa: cambiare tema ne aggiorna i colori sul posto,
quindi le viste che la usano si aggiornano con un semplice repaint.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette

UI_FONT = "Segoe UI"
MONO_FONT = "Consolas"

LIGHT = {
    "background": "#ffffff", "rail": "#2b2b2b", "wire": "#2b2b2b", "box_fill": "#fbfbfb", "box_border": "#3c3c3c",
    "op_text": "#0b3d91", "desc_text": "#4a6b4a", "label_text": "#3c3c3c", "num_text": "#555555",
    "comment_text": "#1f4f1f", "comment_fill": "#f4f7ee", "comment_border": "#c9d6b8",
    "err_text": "#c00000", "err_fill": "#fff0f0", "selection": "#cfe3ff", "selection_border": "#3d7bd9",
    "added": "#d8f5d8", "modified": "#fff1b8", "deleted": "#ffd9d9",
    "added_mark": "#2e9d2e", "modified_mark": "#d9a400", "deleted_mark": "#d03030",
    "l_added": "#dcebff", "l_modified": "#e6e3ff", "l_deleted": "#efe0f5",
    "local_mark": "#3d6fd9", "local_deleted_mark": "#8e44ad",
    "c_added": "#d3f4ef", "c_modified": "#c9ece6", "c_deleted": "#dcebe8",
    "claude_mark": "#0f9488", "claude_deleted_mark": "#0b6b62",
    "pending_mark": "#e07b00", "changed_dot": "#e07b00", "context_text": "#8a8a8a",
    "gutter_fill": "#f3f3f3", "gutter_text": "#8a8a8a",
    "st_keyword": "#0033b3", "st_operator": "#9c27b0", "st_comment": "#3d8b3d", "st_string": "#b35900",
    "st_number": "#1750eb",
    "header_bg": "#f3f5f8", "header_border": "#dde2e8", "banner_bg": "#fff4d6", "banner_border": "#e8c46a",
    "energized": "#1fa34a", "energized_text": "#ffffff", "value_text": "#00796b", "alias_text": "#8a5a00",
    "tab_bg": "#e3e6eb", "tab_hover": "#eceff3", "tab_border": "#c6ccd5", "tab_text": "#3a3f47",
    "tab_active_bg": "#ffffff", "tab_active_text": "#0f3d8c", "warn_text": "#9a5b00",
}

DARK = {
    "background": "#1e1f22", "rail": "#c8c8c8", "wire": "#c8c8c8", "box_fill": "#25282c", "box_border": "#a0a4a8",
    "op_text": "#8ab4f8", "desc_text": "#8fbf8f", "label_text": "#cfcfcf", "num_text": "#a0a0a0",
    "comment_text": "#b5d99c", "comment_fill": "#243022", "comment_border": "#3e5435",
    "err_text": "#ff6b6b", "err_fill": "#3a1f1f", "selection": "#264f78", "selection_border": "#5b9bff",
    "added": "#1f3d24", "modified": "#3d3517", "deleted": "#4a2323",
    "added_mark": "#4caf50", "modified_mark": "#e0b000", "deleted_mark": "#ef5350",
    "l_added": "#1d3150", "l_modified": "#2c2a4d", "l_deleted": "#3a2540",
    "local_mark": "#5b8def", "local_deleted_mark": "#b36bd1",
    "c_added": "#123b37", "c_modified": "#16413c", "c_deleted": "#1c3230",
    "claude_mark": "#2ec4b6", "claude_deleted_mark": "#26a69a",
    "pending_mark": "#f39c12", "changed_dot": "#f39c12", "context_text": "#808080",
    "gutter_fill": "#252629", "gutter_text": "#858585",
    "st_keyword": "#569cd6", "st_operator": "#c586c0", "st_comment": "#6a9955", "st_string": "#ce9178",
    "st_number": "#b5cea8",
    "header_bg": "#2a2c30", "header_border": "#3a3d42", "banner_bg": "#4a3c12", "banner_border": "#8a6d1d",
    "energized": "#3ddc84", "energized_text": "#0c2416", "value_text": "#4dd0c4", "alias_text": "#e0b867",
    "tab_bg": "#26282c", "tab_hover": "#303338", "tab_border": "#3a3d42", "tab_text": "#a9adb4",
    "tab_active_bg": "#1e1f22", "tab_active_text": "#ffffff", "warn_text": "#f0b35a",
}


class Theme:
    def __init__(self, values: dict[str, str] = LIGHT):
        self.dark = False
        self.load(values)

    def load(self, values: dict[str, str]) -> None:
        for k, v in values.items():
            setattr(self, k, QColor(v))
        self.dark = values is DARK

    def set_dark(self, on: bool) -> None:
        self.load(DARK if on else LIGHT)

    def css(self, name: str) -> str:
        return getattr(self, name).name()

    def status_fill(self, status: str) -> QColor | None:
        return {"added": self.added, "modified": self.modified, "deleted": self.deleted,
                "l_added": self.l_added, "l_modified": self.l_modified, "l_deleted": self.l_deleted,
                "c_added": self.c_added, "c_modified": self.c_modified, "c_deleted": self.c_deleted}.get(status)

    def status_mark(self, status: str) -> QColor | None:
        return {"added": self.added_mark, "modified": self.modified_mark, "deleted": self.deleted_mark,
                "l_added": self.local_mark, "l_modified": self.local_mark,
                "l_deleted": self.local_deleted_mark, "c_added": self.claude_mark, "c_modified": self.claude_mark,
                "c_deleted": self.claude_deleted_mark}.get(status)


def ladder_fonts() -> dict[str, QFont]:
    def f(size: float, bold=False, italic=False, family=UI_FONT) -> QFont:
        q = QFont(family)
        q.setPointSizeF(size)
        q.setBold(bold)
        q.setItalic(italic)
        q.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        return q

    return {
        "op": f(9),
        "desc": f(8, italic=True),
        "mn": f(9, bold=True),
        "title": f(8),
        "label": f(8),
        "label_on": f(8, bold=True),  # lettera L/U sul pallino verde di una bobina eccitata
        "out": f(8),
        "out_on": f(8, bold=True),
        "val": f(8),
        "alias": f(8.5),
        "num": f(9, bold=True),
        "comment": f(9),
        "err": f(9, family=MONO_FONT),
    }


THEME = Theme()

_default_style: str | None = None


LIGHT_PALETTE = {
    "Window": "#f3f3f3", "WindowText": "#1b1b1b", "Base": "#ffffff", "AlternateBase": "#f5f6f8",
    "ToolTipBase": "#ffffe1", "ToolTipText": "#1b1b1b", "Text": "#1b1b1b", "Button": "#f0f0f0",
    "ButtonText": "#1b1b1b", "BrightText": "#c00000", "Highlight": "#2f65ca", "HighlightedText": "#ffffff",
    "Link": "#1a5fb4", "PlaceholderText": "#7a7a7a", "Mid": "#c8c8c8", "Dark": "#a0a0a0", "Light": "#ffffff",
    "Midlight": "#e3e3e3", "Shadow": "#696969",
}


def apply_palette(app, dark: bool) -> None:
    """Applica la palette Qt del tema, indipendentemente dal tema di Windows.

    Con Windows in modalità scura Qt userebbe testi chiari anche nel tema chiaro
    dell'app (scritte bianche su sfondo chiaro): per questo si forza sia lo schema
    di colori dello stile sia una palette completa.
    """
    global _default_style
    from PySide6.QtCore import Qt
    if _default_style is None:
        _default_style = app.style().name()
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    if not dark:
        app.setStyle(_default_style)
        p = QPalette()
        for name, col in LIGHT_PALETTE.items():
            p.setColor(getattr(QPalette.ColorRole, name), QColor(col))
        for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
            p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#9a9a9a"))
        app.setPalette(p)
        return
    app.setStyle("Fusion")
    p = QPalette()
    c = QColor
    roles = {
        QPalette.ColorRole.Window: "#2b2d30", QPalette.ColorRole.WindowText: "#dfe1e5",
        QPalette.ColorRole.Base: "#1e1f22", QPalette.ColorRole.AlternateBase: "#26282b",
        QPalette.ColorRole.ToolTipBase: "#3c3f41", QPalette.ColorRole.ToolTipText: "#eeeeee",
        QPalette.ColorRole.Text: "#dfe1e5", QPalette.ColorRole.Button: "#313337",
        QPalette.ColorRole.ButtonText: "#dfe1e5", QPalette.ColorRole.BrightText: "#ff6b6b",
        QPalette.ColorRole.Highlight: "#2f65ca", QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.Link: "#8ab4f8", QPalette.ColorRole.PlaceholderText: "#7f838a",
        QPalette.ColorRole.Mid: "#3a3d42", QPalette.ColorRole.Dark: "#1a1b1e", QPalette.ColorRole.Light: "#45484d",
    }
    for role, col in roles.items():
        p.setColor(role, c(col))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, c("#6c6f75"))
    app.setPalette(p)
