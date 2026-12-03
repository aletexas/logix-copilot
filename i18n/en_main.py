"""Traduzioni inglesi: finestra principale, menu, pagina iniziale, versione."""

EN = {
    "Lingua / Language": "Language / Lingua",
    "La nuova lingua sarà usata al prossimo avvio di {app}.\nRiavviare ora?":
        "The new language will be used the next time {app} starts.\nRestart now?",

    # version.py
    "{version} (da sorgente)": "{version} (from source)",

    # welcome.py
    "Apri un file L5X…": "Open an L5X File…",
    "Nessun file aperto": "No file open",
    "Apri un file .L5X esportato da Studio 5000 (Ctrl+O) oppure trascinalo in questa "
    "finestra. Il file non viene mai bloccato: puoi continuare a modificarlo con altri "
    "programmi mentre è aperto qui.":
        "Open an .L5X file exported from Studio 5000 (Ctrl+O) or drag it into this window. "
        "The file is never locked: you can keep editing it with other programs while it is open here.",
    "File recenti": "Recent Files",
    "\n\nApri una routine con un doppio clic nell'albero a sinistra. "
    "F8 porta al prossimo rung cambiato; Ctrl+Maiusc+F cerca in tutto il progetto.":
        "\n\nOpen a routine by double-clicking it in the tree on the left. "
        "F8 goes to the next changed rung; Ctrl+Shift+F searches the whole project.",
    "Routine cambiate nell'ultimo aggiornamento": "Routines changed in the last refresh",

    # main_window.py - banner e avvisi
    "Mostra differenze": "Show Differences",
    "Mantieni le mie": "Keep Mine",
    "Scarta le mie e ricarica": "Discard Mine and Reload",
    "Scarta le modifiche non salvate e carica la versione su disco":
        "Discards the unsaved changes and loads the version on disk",
    "Carica le modifiche esterne alle altre routine e conserva le tue modifiche;\n"
    "se una routine è cambiata in entrambi i posti, al salvataggio ti verrà chiesto":
        "Loads the external changes to the other routines and keeps your changes;\n"
        "if a routine changed in both places, you will be asked when saving",
    "Nascondi": "Hide",

    # main_window.py - struttura
    "Progetto": "Project",
    "Messaggi": "Messages",
    "Ricerca / riferimenti incrociati": "Search / Cross References",
    "Apertura del terminale…": "Opening terminal…",
    "Terminale": "Terminal",
    "Mostra o nascondi il pannello messaggi e ricerca": "Show or hide the messages and search panel",
    "Nascondi pannello": "Hide Panel",
    "Principale": "Main",

    # main_window.py - azioni
    "&Apri…": "&Open…",
    "&Salva": "&Save",
    "Salva le modifiche nel file L5X (Ctrl+S)": "Save the changes to the L5X file (Ctrl+S)",
    "&Ricarica": "&Reload",
    "Rilegge il file dal disco (F5)": "Reload the file from disk (F5)",
    "Aggiornamento &automatico": "&Auto Refresh",
    "Ricarica da solo quando il file cambia su disco": "Reloads automatically when the file changes on disk",
    "Backup prima del primo salvataggio": "Backup Before First Save",
    "Copia il file in .logix_copilot_backup prima del primo salvataggio della sessione":
        "Copies the file to .logix_copilot_backup before the first save of the session",
    "Annulla": "Undo",
    "Ripeti": "Redo",
    "Differenza successiva": "Next Difference",
    "Vai al prossimo rung o riga cambiati (F8)": "Go to the next changed rung or line (F8)",
    "Differenza precedente": "Previous Difference",
    "Vai al rung o riga cambiati precedenti (Maiusc+F8)": "Go to the previous changed rung or line (Shift+F8)",
    "Accetta modifiche": "Accept Changes",
    "Dà l'ok alle modifiche arrivate dal disco: toglie i colori delle differenze "
    "e torna alla vista normale.\nLe tue modifiche non salvate restano evidenziate "
    "finché non salvi.":
        "Accepts the changes that came from disk: removes the difference colors "
        "and returns to the normal view.\nYour unsaved changes stay highlighted "
        "until you save.",
    "Zoom avanti": "Zoom In",
    "Zoom indietro": "Zoom Out",
    "Zoom 100%": "Zoom 100%",
    "Copia (Ctrl+C)": "Copy (Ctrl+C)",
    "Copia l'elemento selezionato; se è selezionato solo il rung, "
    "copia il testo neutro dei rung selezionati (Ctrl+C)":
        "Copies the selected element; if only the rung is selected, "
        "copies the neutral text of the selected rungs (Ctrl+C)",
    "Cerca…": "Find…",
    "Sostituisci…": "Replace…",
    "Cerca in tutto il progetto…": "Find in Project…",
    "Cerca un testo o i riferimenti di un tag in tutti i rung e le righe ST":
        "Searches for text or a tag's references in all rungs and ST lines",
    "Elenco dei tag": "Tag List",
    "XML della routine…": "Routine XML…",
    "Mostra l'XML grezzo della routine corrente (sola lettura)":
        "Shows the raw XML of the current routine (read-only)",
    "Valori dal file": "Values from File",
    "Mostra nella ladder i valori dei tag salvati nel file L5X (pallino verde sui "
    "contatti veri e sulle bobine eccitate, valori degli operandi nei box). "
    "Sono i valori al momento dell'esportazione, non letti dal PLC.":
        "Shows in the ladder the tag values saved in the L5X file (green dot on true "
        "contacts and energized coils, operand values in the boxes). "
        "They are the values at export time, not read from the PLC.",
    "Rung lunghi a capo": "Wrap Long Rungs",
    "Se un rung non sta nella larghezza della finestra continua sulla riga sotto":
        "If a rung does not fit the window width, it continues on the next line",
    "Tema scuro": "Dark Theme",
    "&Esci": "E&xit",
    "&Informazioni": "&About",
    "Collega Claude Code": "Connect Claude Code",
    "Avvia un piccolo server locale (solo su questo PC) che permette a Claude Code "
    "di vedere\nil file aperto, la routine e i rung selezionati":
        "Starts a small local server (on this PC only) that lets Claude Code see\n"
        "the open file, the routine and the selected rungs",
    "Copia comando di collegamento": "Copy Connection Command",
    "Copia il comando 'claude mcp add …' da eseguire una volta nel terminale":
        "Copies the 'claude mcp add …' command to run once in the terminal",
    "Crea .mcp.json nella cartella del file": "Create .mcp.json in the File's Folder",
    "Claude Code avviato in quella cartella si collega da solo "
    "(serve anche nell'app desktop di Claude)":
        "Claude Code started in that folder connects by itself "
        "(also needed for the Claude desktop app)",
    "Configurazione per l'app Claude desktop…": "Configuration for the Claude Desktop App…",
    "Copia la voce da aggiungere alla configurazione dell'app Claude desktop "
    "(chat): serve quando Claude non raggiunge il server locale":
        "Copies the entry to add to the Claude desktop app configuration "
        "(chat): needed when Claude cannot reach the local server",
    "Come funziona…": "How It Works…",
    "Consenti a Claude di proporre modifiche": "Allow Claude to Propose Changes",
    "Claude può proporre rung, righe ST e tag: arrivano come "
    "modifiche non salvate (Ctrl+Z annulla, Ctrl+S salva)":
        "Claude can propose rungs, ST lines and tags: they arrive as "
        "unsaved changes (Ctrl+Z undoes, Ctrl+S saves)",
    "Segui Claude": "Follow Claude",
    "Attivo: la vista va dove lavora Claude (routine che legge, ricerche, rung che "
    "ti mostra o che modifica).\nSpento: resti dove sei e lavori su altro; le "
    "proposte di Claude arrivano in secondo piano (F8 per vederle).":
        "On: the view goes where Claude is working (routines it reads, searches, rungs it "
        "shows you or edits).\nOff: you stay where you are and work on something else; "
        "Claude's proposals arrive in the background (F8 to see them).",
    "Apre la scheda Terminale nel pannello in basso (Ctrl+Alt+T). Scrivendo "
    "claude parte Claude Code già collegato all'app.":
        "Opens the Terminal tab in the bottom panel (Ctrl+Alt+T). Typing "
        "claude starts Claude Code already connected to the app.",
    "Invia selezione a Claude": "Send Selection to Claude",
    "Scrive nel terminale di Claude il riferimento a ciò che hai selezionato "
    "(rung, righe ST, tag), senza premere Invio (Ctrl+Alt+C)":
        "Writes into Claude's terminal a reference to what you selected "
        "(rungs, ST lines, tags), without pressing Enter (Ctrl+Alt+C)",
    "Modifica rung… (Invio)": "Edit Rung… (Enter)",
    "Modifica commento rung… (Ctrl+M)": "Edit Rung Comment… (Ctrl+M)",
    "Nuovo rung sopra… (Maiusc+Ins)": "New Rung Above… (Shift+Ins)",
    "Nuovo rung sotto… (Ins)": "New Rung Below… (Ins)",
    "Duplica (Ctrl+D)": "Duplicate (Ctrl+D)",
    "Elimina (Canc)": "Delete (Del)",
    "Sposta su (Alt+Su)": "Move Up (Alt+Up)",
    "Sposta giù (Alt+Giù)": "Move Down (Alt+Down)",
    "Incolla (Ctrl+V)": "Paste (Ctrl+V)",
    "Modifica operandi… (F2)": "Edit Operands… (F2)",
    "Metti in parallelo (Ctrl+B)": "Wrap in Branch (Ctrl+B)",
    "Aggiungi livello al ramo": "Add Branch Level",

    # main_window.py - menu
    "&File": "&File",
    "File &recenti": "Recent &Files",
    "&Modifica": "&Edit",
    "R&ung": "R&ung",
    "&Visualizza": "&View",
    "&Claude": "&Claude",
    "&?": "&Help",
    "(nessuno)": "(none)",
    "Rilegge il file dal disco (F5)\nAggiornamento automatico attivo (menu File)":
        "Reload the file from disk (F5)\nAuto Refresh on (File menu)",
    "Rilegge il file dal disco (F5)\nAggiornamento automatico disattivato (menu File)":
        "Reload the file from disk (F5)\nAuto Refresh off (File menu)",

    # main_window.py - apertura e caricamento
    "Apri file L5X": "Open L5X File",
    "File L5X (*.L5X *.l5x);;Tutti i file (*)": "L5X Files (*.L5X *.l5x);;All Files (*)",
    "File non trovato:\n{path}": "File not found:\n{path}",
    "Apertura di {path}": "Opening {path}",
    "Impossibile aprire {path}: {msg}": "Cannot open {path}: {msg}",
    "Impossibile aprire il file:\n{path}\n\n{msg}": "Cannot open the file:\n{path}\n\n{msg}",
    "Lettura non riuscita ({msg}). Vista precedente mantenuta, nuovo tentativo tra poco.":
        "Read failed ({msg}). Previous view kept, retrying shortly.",
    "Il file è stato modificato su disco. Premi F5 per ricaricare.":
        "The file was modified on disk. Press F5 to reload.",
    "File ricaricato: nessuna differenza nella logica.": "File reloaded: no differences in the logic.",
    "{label} (aggiunta)": "{label} (added)",
    "{label} (eliminata)": "{label} (deleted)",
    "{label} ({n} modifica)": "{label} ({n} change)",
    "{label} ({n} modifiche)": "{label} ({n} changes)",
    "File ricaricato. Routine cambiate: {routines}": "File reloaded. Changed routines: {routines}",

    # main_window.py - versione di Logix Designer
    "nomi IEC": "IEC names",
    "nomi classici": "classic names",
    "Logix Designer v{rev} — sola lettura": "Logix Designer v{rev} — read-only",
    "Versione non riconosciuta — sola lettura": "Unrecognized version — read-only",
    "Versione non indicata — sola lettura": "Version not specified — read-only",
    "Sola lettura: {reason}": "Read-only: {reason}",
    "Logix Designer v{rev} — {names}": "Logix Designer v{rev} — {names}",
    "Versione di Logix Designer che ha esportato il file: decide come si "
    "scrivono alcune istruzioni (MOV/MOVE, EQU/EQ...)":
        "Logix Designer version that exported the file: it decides how some "
        "instructions are written (MOV/MOVE, EQU/EQ...)",
    "<b>Sola lettura:</b> {reason}. Il file si può consultare ma non "
    "modificare né salvare.":
        "<b>Read-only:</b> {reason}. The file can be viewed but not "
        "edited or saved.",
    "<b>Attenzione:</b> {warn}. Nell'editor del testo del rung "
    "(Modifica rung…) le istruzioni con il nome sbagliato sono sottolineate.":
        "<b>Warning:</b> {warn}. In the rung text editor "
        "(Edit Rung…) instructions with the wrong name are underlined.",

    # main_window.py - banner modifiche esterne
    "<b>Il file è stato modificato su disco</b> mentre hai modifiche non salvate.":
        "<b>The file was modified on disk</b> while you have unsaved changes.",
    " Il file su disco ora è di una versione non supportata: {problem}. "
    "Le tue modifiche non si possono più salvare.":
        " The file on disk is now of an unsupported version: {problem}. "
        "Your changes can no longer be saved.",
    " Anche routine che hai modificato sono cambiate: {routines}.":
        " Routines you edited have changed too: {routines}.",
    "File modificato su disco con modifiche locali non salvate: scegli nel banner come procedere.":
        "File modified on disk with unsaved local changes: choose in the banner how to proceed.",
    "Modifiche locali scartate, ricaricata la versione su disco.":
        "Local changes discarded, version on disk reloaded.",
    "Mantenute le tue modifiche. Routine cambiate anche su disco (al salvataggio sceglierai): "
    "{routines}":
        "Your changes were kept. Routines also changed on disk (you will choose when saving): "
        "{routines}",
    "Caricate le modifiche esterne; le tue modifiche sono state mantenute.":
        "External changes loaded; your changes were kept.",
    "Differenze tra le tue modifiche e il file su disco": "Differences between your changes and the file on disk",

    # main_window.py - salvataggio
    "Nessuna modifica da salvare: il file non è stato scritto.": "No changes to save: the file was not written.",
    "Salvataggio NON riuscito: {error}. Le modifiche restano in memoria.":
        "Save FAILED: {error}. The changes remain in memory.",
    "Le modifiche non sono andate perse, ma questo file non si può salvare: scartale "
    "e ricarica, oppure copiale altrove.":
        "Your changes were not lost, but this file cannot be saved: discard them "
        "and reload, or copy them elsewhere.",
    "Le modifiche non sono andate perse: riprova.": "Your changes were not lost: try again.",
    "Salvataggio non riuscito.\n\n{error}\n\n{tail}": "Save failed.\n\n{error}\n\n{tail}",
    "Salvataggio annullato.": "Save canceled.",
    "Salvato: {routines}": "Saved: {routines}",
    "nessuna routine": "no routines",
    "; mantenuta la versione su disco per {routines}": "; kept the version on disk for {routines}",
    "; integrate le modifiche esterne a {routines}": "; merged the external changes to {routines}",
    "; tag creati: {tags}": "; tags created: {tags}",
    "; già presenti su disco (non ricreati): {tags}": "; already on disk (not recreated): {tags}",
    "; tag modificati: {tags}": "; tags changed: {tags}",
    "; tag non più presenti su disco (modifica non applicata): {tags}":
        "; tags no longer on disk (change not applied): {tags}",
    ". Backup: {path}": ". Backup: {path}",
    "Nessuna differenza rispetto al file su disco: il file non è stato scritto.":
        "No differences from the file on disk: the file was not written.",
    "Ci sono modifiche non salvate. Salvarle nel file?": "There are unsaved changes. Save them to the file?",

    # main_window.py - schede e navigazione
    "Chiudi": "Close",
    "Chiudi tutte le altre": "Close All Others",
    "Chiudi tutte le schede": "Close All Tabs",
    "Nessuna modifica da mostrare.": "No changes to show.",
    "Ultima differenza del progetto superata: si riparte dalla prima.":
        "Passed the last difference in the project: starting again from the first.",
    "Prima differenza del progetto superata: si riparte dall'ultima.":
        "Passed the first difference in the project: starting again from the last.",

    # main_window.py - tag
    "Tag non creato: {error}": "Tag not created: {error}",
    "Tag {name} ({data_type}, {scope}) pronto: verrà scritto nel file "
    "al prossimo salvataggio (Ctrl+S).":
        "Tag {name} ({data_type}, {scope}) ready: it will be written to the file "
        "at the next save (Ctrl+S).",
    "Tag nuovo {name} eliminato (non era ancora nel file).": "New tag {name} deleted (it was not in the file yet).",
    "Elimina tag nuovo «{name}» (non salvato)": "Delete New Tag “{name}” (unsaved)",
    "Modifica tag «{name}»…": "Edit Tag “{name}”…",
    "Cerca riferimenti di {name}": "Find References to {name}",
    "Invia «{name}» a Claude": "Send “{name}” to Claude",
    "Crea tag «{name}»…": "Create Tag “{name}”…",
    "Il tag {name} non si può modificare da qui": "Tag {name} cannot be edited from here",
    "Tag {name} non modificato: {error}": "Tag {name} not changed: {error}",
    "Il tag {name} non è stato modificato.\n\n{error}": "Tag {name} was not changed.\n\n{error}",
    "nome {name} → {new}": "name {name} → {new}",
    "descrizione": "description",
    "tipo {type}": "type {type}",
    "alias di {alias}": "alias for {alias}",
    "costante": "constant",
    "non costante": "not constant",
    "accesso esterno {access}": "external access {access}",
    "Tag {name} modificato ({changes})": "Tag {name} changed ({changes})",
    ": aggiornati {count} rung/righe in {routines} routine": ": updated {count} rungs/lines in {routines} routines",
    "; alias aggiornati: {names}": "; aliases updated: {names}",
    "Routine protette non aggiornate (contenuto non leggibile): {routines}":
        "Protected routines not updated (content not readable): {routines}",
    ". Verrà scritto nel file al prossimo salvataggio (Ctrl+S).":
        ". It will be written to the file at the next save (Ctrl+S).",
    "Modulo {name} — {catalog}": "Module {name} — {catalog}",
    "Versione su disco: le modifiche non salvate non compaiono qui.":
        "Version on disk: unsaved changes do not appear here.",
    "XML — {label}": "XML — {label}",

    # main_window.py - barra di stato
    "● Lettura in corso…": "● Reading…",
    "● Modifiche non salvate": "● Unsaved changes",
    "● Sincronizzato": "● In sync",
    "● Modificato esternamente (vedi avviso)": "● Modified externally (see notice)",
    "● Modificato esternamente (F5 per ricaricare)": "● Modified externally (F5 to reload)",
    "● Errore di lettura: nuovo tentativo…": "● Read error: retrying…",
    "Ultima modifica su disco: {when}": "Last modified on disk: {when}",
    "<b>{app}</b><br>Versione {version}"
    "<br><br>Visualizzatore ed editor della logica dei file L5X di Studio 5000."
    "<br><br>Il file non viene mai bloccato, non viene scritto se non ci sono modifiche e al "
    "salvataggio cambiano solo le routine modificate.":
        "<b>{app}</b><br>Version {version}"
        "<br><br>Viewer and editor for the logic of Studio 5000 L5X files."
        "<br><br>The file is never locked, it is not written if there are no changes, and when "
        "saving only the modified routines change.",

    # main_window.py - Claude Code
    "Collegamento con Claude Code attivo: {url}": "Claude Code connection active: {url}",
    "Collegamento con Claude Code non avviato: porta {port} occupata "
    "(forse un'altra finestra di Logix Copilot è già collegata). {error}":
        "Claude Code connection not started: port {port} is in use "
        "(maybe another Logix Copilot window is already connected). {error}",
    "Collegamento con Claude Code disattivato.": "Claude Code connection turned off.",
    "Segui Claude attivo: la vista va dove lavora Claude": "Follow Claude on: the view goes where Claude is working",
    "Segui Claude spento: la vista resta dove sei": "Follow Claude off: the view stays where you are",
    "Claude può proporre modifiche.": "Claude can propose changes.",
    "Claude non può più proporre modifiche (solo lettura).": "Claude can no longer propose changes (read-only).",
    "Claude Code può collegarsi a {url}": "Claude Code can connect to {url}",
    "\nUltima richiesta: {name} alle {when}": "\nLast request: {name} at {when}",
    "{name} (errore)": "{name} (error)",
    "Comando copiato: incollalo una volta nel terminale dove usi Claude Code":
        "Command copied: paste it once in the terminal where you use Claude Code",
    ".mcp.json non creato: {error}": ".mcp.json not created: {error}",
    "Creato {path}: Claude Code avviato in quella cartella userà Logix Copilot "
    "(alla prima apertura chiede conferma).":
        "Created {path}: Claude Code started in that folder will use Logix Copilot "
        "(it asks for confirmation the first time).",
    "Configurazione per l'app Claude desktop copiata negli appunti.":
        "Configuration for the Claude desktop app copied to the clipboard.",
    "<b>Configurazione copiata negli appunti</b>": "<b>Configuration copied to the clipboard</b>",
    "Nell'app Claude desktop: <i>Impostazioni → Sviluppatore → Modifica configurazione</i>.<br>"
    "Se il file è vuoto incolla tutto; se c'è già <code>\"mcpServers\"</code> aggiungi solo la voce "
    "<code>\"logix-copilot\"</code>. Salva e <b>riavvia completamente</b> Claude (anche dall'icona "
    "vicino all'orologio).<br><br>"
    "Claude avvia questo programma come «ponte» verso la finestra aperta: tieni Logix Copilot aperto "
    "con <i>Collega Claude Code</i> attivo. Se sposti l'EXE, ripeti questa operazione.":
        "In the Claude desktop app: <i>Settings → Developer → Edit Config</i>.<br>"
        "If the file is empty, paste everything; if <code>\"mcpServers\"</code> is already there, add only the "
        "<code>\"logix-copilot\"</code> entry. Save and <b>fully restart</b> Claude (including from the icon "
        "in the system tray).<br><br>"
        "Claude starts this program as a “bridge” to the open window: keep Logix Copilot open "
        "with <i>Connect Claude Code</i> on. If you move the EXE, repeat this procedure.",
    "<b>Claude Code e Logix Copilot</b><br><br>"
    "Con <i>Claude → Collega Claude Code</i> attivo, Claude Code può vedere cosa stai guardando: "
    "il file aperto, la routine attiva, i rung o le righe selezionati, i tag e le modifiche non salvate, "
    "e può fare uno screenshot della vista.<br><br>"
    "Il server ascolta solo su questo PC "
    "(<code>{url}</code>).<br><br>"
    "<b>Per collegare Claude Code</b> (una volta sola):<br>"
    "• nel terminale: <i>Claude → Copia comando di collegamento</i> e incollalo, oppure<br>"
    "• <i>Claude → Crea .mcp.json nella cartella del file</i> e apri Claude Code in quella cartella.<br><br>"
    "Poi chiedi per esempio: <i>«spiegami il rung selezionato»</i>.":
        "<b>Claude Code and Logix Copilot</b><br><br>"
        "With <i>Claude → Connect Claude Code</i> on, Claude Code can see what you are looking at: "
        "the open file, the active routine, the selected rungs or lines, the tags and the unsaved changes, "
        "and it can take a screenshot of the view.<br><br>"
        "The server listens only on this PC "
        "(<code>{url}</code>).<br><br>"
        "<b>To connect Claude Code</b> (one time only):<br>"
        "• in the terminal: <i>Claude → Copy Connection Command</i> and paste it, or<br>"
        "• <i>Claude → Create .mcp.json in the File's Folder</i> and open Claude Code in that folder.<br><br>"
        "Then ask, for example: <i>“explain the selected rung”</i>.",
    "Niente da inviare: seleziona dei rung, delle righe ST o un tag":
        "Nothing to send: select some rungs, ST lines or a tag",
    "Nel terminale è ancora in esecuzione: {programs}.\nChiudere comunque?":
        "Still running in the terminal: {programs}.\nClose anyway?",
    # conteggi (doc_counts): chiave "uno"/"molti" + testo
    "Caricato: {counts}": "Loaded: {counts}",
    "uno\x04{n} programma": "{n} program",
    "molti\x04{n} programmi": "{n} programs",
    "uno\x04{n} AOI": "{n} AOI",
    "molti\x04{n} AOI": "{n} AOIs",
    "uno\x04{n} Add-On Instruction": "{n} Add-On Instruction",
    "molti\x04{n} Add-On Instructions": "{n} Add-On Instructions",
    "uno\x04{n} routine": "{n} routine",
    "molti\x04{n} routine": "{n} routines",
    "uno\x04{n} rung": "{n} rung",
    "molti\x04{n} rung": "{n} rungs",
    "uno\x04{n} task": "{n} task",
    "molti\x04{n} task": "{n} tasks",
}
