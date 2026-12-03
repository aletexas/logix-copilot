"""Traduzioni inglesi."""

EN = {
    # search_panel.py
    "Rung": "Rung",
    "Commento": "Comment",
    "Riga": "Line",
    "Testo o nome del tag da cercare in tutti i rung e le righe ST":
        "Text or tag name to search for in all rungs and ST lines",
    "Testo": "Text",
    "Riferimenti tag": "Tag references",
    "Maiusc/minusc": "Match case",
    "Parola intera": "Whole word",
    "Anche nei commenti": "Include comments",
    "Cerca": "Find",
    "Ricerca automatica": "Auto search",
    "Con la spunta, un clic sul nome di un tag nella ladder lo cerca qui\n"
    "e mostra subito tutti i suoi riferimenti":
        "When checked, clicking a tag name in the ladder searches for it here\n"
        "and immediately shows all its references",
    "Il tag cercato non esiste: crealo scegliendo tipo, ambito e descrizione":
        "The tag you searched for does not exist: create it by choosing data type, scope and description",
    "Cerca:": "Find:",
    "Routine": "Routine",
    "Dove": "Where",
    "Istruzioni": "Instructions",
    "{n} risultati in {routines} routine": "{n} results in {routines} routines",
    "Nessun risultato": "No results",
    "Crea il tag «{q}»…": "Create tag “{q}”…",

    # xml_dialog.py
    "\n\n… (troncato)": "\n\n… (truncated)",
    "Chiudi": "Close",

    # compare_dialog.py
    "{n} modificato": "{n} modified",
    "{n} modificati": "{n} modified",
    "{n} solo nella tua versione": "{n} only in your version",
    "{n} solo su disco": "{n} only on disk",
    "{n} rung diverso": "{n} rung differs",
    "{n} rung diversi": "{n} rungs differ",
    "{n} righe diverso": "{n} line differs",
    "{n} righe diversi": "{n} lines differ",
    "Nessuna differenza nel contenuto (cambiano solo numerazione o attributi).":
        "No difference in content (only numbering or attributes change).",
    "Rung {n} · solo su disco": "Rung {n} · only on disk",
    "Riga {n} · solo su disco": "Line {n} · only on disk",
    "Rung {n} · solo nella tua versione": "Rung {n} · only in your version",
    "Riga {n} · solo nella tua versione": "Line {n} · only in your version",
    "Rung {n} · modificato": "Rung {n} · modified",
    "Riga {n} · modificato": "Line {n} · modified",
    "<b>La tua versione (non salvata)</b>": "<b>Your version (unsaved)</b>",
    "<b>Versione attuale su disco</b>": "<b>Current version on disk</b>",
    "— non presente —": "— not present —",
    "Rung non presente nella tua versione": "Rung not present in your version",
    "Rung non presente su disco": "Rung not present on disk",
    "Conflitto: {label}": "Conflict: {label}",
    "<b>{label}</b>: {message}.<br>"
    "Scegli quale versione salvare. Le altre routine vengono salvate comunque, "
    "senza perdere le modifiche fatte su disco.":
        "<b>{label}</b>: {message}.<br>"
        "Choose which version to save. The other routines are saved anyway, "
        "without losing the changes made on disk.",
    "La routine non è più disponibile su disco: la tua modifica non può essere applicata.":
        "The routine is no longer available on disk: your change cannot be applied.",
    "Annulla salvataggio": "Cancel save",
    "Usa quella su disco": "Use the one on disk",
    "Scarta la mia modifica": "Discard my change",
    "Mantieni la mia": "Keep mine",
    "Cambiate su disco ma non modificate da te (verranno caricate così come sono): {names}":
        "Changed on disk but not modified by you (they will be loaded as they are): {names}",
    "Routine non più presente su disco.": "Routine no longer present on disk.",
    "Nessuna delle routine che hai modificato è cambiata su disco.":
        "None of the routines you modified has changed on disk.",
    "Info": "Info",

    # terminal_panel.py
    "Claude Code non è installato. Per installarlo (una volta sola):":
        "Claude Code is not installed. To install it (one time only):",
    "Terminale di Logix Copilot. Scrivi claude per avviare Claude Code collegato all'app.":
        "Logix Copilot terminal. Type claude to start Claude Code connected to the app.",
    "Impossibile avviare PowerShell: {e}": "Unable to start PowerShell: {e}",
    "[terminale chiuso — premi un tasto per aprirne uno nuovo]":
        "[terminal closed — press any key to open a new one]",
    "Copia": "Copy",
    "Incolla": "Paste",
    "Pulisci lo schermo": "Clear screen",

    # claude_link.py
    ".mcp.json non contiene un oggetto JSON": ".mcp.json does not contain a JSON object",
    "'mcpServers' in .mcp.json non è un oggetto": "'mcpServers' in .mcp.json is not an object",

    # claude_tools.py
    "modifica": "change",
    " (in secondo piano: F8 per andarci)": " (in the background: press F8 to go there)",
    "Claude: {msg}{where}. Ctrl+Z per annullare, Ctrl+S per salvare.":
        "Claude: {msg}{where}. Ctrl+Z to undo, Ctrl+S to save.",
    "{summary} ({label}, riga {line})": "{summary} ({label}, line {line})",
    "Claude: proposto il tag {name} ({data_type}, {scope}). Per toglierlo: "
    "tasto destro sul tag → Elimina tag nuovo.":
        "Claude: proposed tag {name} ({data_type}, {scope}). To remove it: "
        "right-click the tag → Delete new tag.",
    "Claude: modificato il tag {name}. Per tornare indietro: tasto destro sul tag → Modifica tag.":
        "Claude: changed tag {name}. To revert: right-click the tag → Edit tag.",
}
