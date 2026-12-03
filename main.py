"""Punto di avvio di Logix Copilot: `python main.py [file.L5X]`.

Con `--mcp-stdio [--port N]` fa solo da ponte tra l'app Claude desktop e Logix Copilot aperto
(vedi mcp_link/stdio_bridge.py): nessuna finestra.
"""

import sys

if __name__ == "__main__":
    if "--mcp-stdio" in sys.argv:
        from mcp_link.stdio_bridge import main as bridge
        sys.exit(bridge(sys.argv))
    # la lingua va scelta prima di importare la GUI: alcuni testi sono tradotti a livello di modulo
    from i18n import load_saved_language
    load_saved_language()
    from ui.main_window import run
    sys.exit(run(sys.argv))
