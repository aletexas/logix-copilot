"""Traduzioni inglesi: tour guidato (ui/tour.py) e i suoi accessi dal menu e dalla pagina iniziale."""

EN = {
    # main_window.py, welcome.py
    "&Tour guidato…": "&Getting Started Tour…",
    "La finestra, i pulsanti, i colori, come lavora Claude e le scorciatoie":
        "The window, the buttons, the colors, how Claude works and the shortcuts",
    "Prima volta qui? Fai il tour guidato": "New here? Take the guided tour",

    # tour.py: scorciatoie
    "File e navigazione": "Files and navigation",
    "Apri un file L5X": "Open an L5X file",
    "Salva (solo le routine modificate)": "Save (only the modified routines)",
    "Rileggi il file dal disco": "Re-read the file from disk",
    "Differenza successiva / precedente": "Next / previous difference",
    "Cerca in tutto il progetto": "Search the whole project",
    "Cerca / sostituisci nella routine ST (nell'albero: filtra)":
        "Find / replace in the ST routine (in the tree: filter)",
    "XML della routine": "Routine XML",
    "Annulla / ripeti": "Undo / redo",
    "Ladder": "Ladder",
    "Modifica il testo del rung": "Edit the rung text",
    "Modifica gli operandi dell'istruzione": "Edit the instruction's operands",
    "Modifica il commento del rung": "Edit the rung comment",
    "Nuovo rung sotto / sopra": "New rung below / above",
    "Elimina l'elemento selezionato (o il rung)": "Delete the selected element (or the rung)",
    "Sposta il rung su / giù": "Move the rung up / down",
    "Metti in parallelo (crea un ramo)": "Put in parallel (creates a branch)",
    "Copia / incolla elementi o rung": "Copy / paste elements or rungs",
    "Zoom / zoom al 100%": "Zoom / zoom to 100%",
    "Claude": "Claude",
    "Apri il terminale": "Open the terminal",
    "Invia la selezione a Claude": "Send the selection to Claude",
    "Maiusc": "Shift",
    "Canc": "Del",
    "Invio": "Enter",
    "Su": "Up",
    "Giù": "Down",
    "rotella": "Wheel",

    # tour.py: dialogo
    "Tour guidato — {app}": "Getting started — {app}",
    "Benvenuto in {app}": "Welcome to {app}",
    "La finestra": "The window",
    "I pulsanti della barra": "The toolbar buttons",
    "Colori, salvataggio e modifiche su disco": "Colors, saving and changes on disk",
    "Collegare Claude": "Connecting Claude",
    "Come Claude gestisce le tue richieste": "How Claude handles your requests",
    "Scorciatoie da tastiera": "Keyboard shortcuts",
    "Salta il tour": "Skip tour",
    "Indietro": "Back",
    "Avanti": "Next",
    "Inizia": "Get started",
    "Passo {n} di {tot}": "Step {n} of {tot}",

    # tour.py: pagina 1
    "<p>{app} mostra e modifica la logica dei file <b>.L5X</b> esportati da Studio 5000 (ladder e "
    "testo strutturato) e lavora fianco a fianco con <b>Claude</b>, che vede quello che stai guardando "
    "e può proporti modifiche.</p>"
    "<ul>"
    "<li>Il file <b>non viene mai bloccato</b>: puoi modificarlo con altri programmi, o farlo modificare "
    "a Claude, mentre è aperto qui.</li>"
    "<li>Al salvataggio cambiano <b>solo le routine che hai modificato</b>; il resto del file resta "
    "identico.</li>"
    "<li>Quando il file cambia su disco l'app lo ricarica e ti mostra <b>cosa è cambiato</b>.</li>"
    "</ul>"
    "<p><b>Per iniziare</b>: Ctrl+O, trascina un file .L5X nella finestra oppure scegline uno dai file "
    "recenti.</p>"
    "<p>Il tour dura un paio di minuti: frecce ← → o Invio per andare avanti. Puoi rivederlo quando vuoi da "
    "<i>? → Tour guidato</i>. La lingua si cambia da <i>Visualizza → Lingua / Language</i>.</p>":
        "<p>{app} shows and edits the logic in <b>.L5X</b> files exported from Studio 5000 (ladder and "
        "structured text) and works side by side with <b>Claude</b>, which sees what you are looking at "
        "and can propose changes to you.</p>"
        "<ul>"
        "<li>The file is <b>never locked</b>: you can edit it with other programs, or have Claude edit it, "
        "while it is open here.</li>"
        "<li>When you save, <b>only the routines you modified</b> change; the rest of the file stays "
        "identical.</li>"
        "<li>When the file changes on disk the app reloads it and shows you <b>what changed</b>.</li>"
        "</ul>"
        "<p><b>To get started</b>: Ctrl+O, drag an .L5X file onto the window or pick one from the recent "
        "files.</p>"
        "<p>The tour takes a couple of minutes: ← → arrows or Enter to move on. You can see it again any time "
        "from <i>? → Getting Started Tour</i>. The language is changed from <i>View → Language / Lingua</i>.</p>",

    # tour.py: pagina 2
    "<b>Barra principale</b>: apri, salva, ricarica, differenze, Segui Claude (pagina successiva).":
        "<b>Main toolbar</b>: open, save, reload, differences, Follow Claude (next page).",
    "<b>Palette delle istruzioni</b>: trascina un'istruzione sul filo di un rung, oppure un clic la "
    "inserisce dopo l'elemento selezionato. <i>Altre…</i> le elenca tutte, AOI comprese.":
        "<b>Instruction palette</b>: drag an instruction onto a rung's wire, or click to insert it after "
        "the selected element. <i>More…</i> lists them all, AOIs included.",
    "<b>Albero del progetto</b>, organizzato come il Controller Organizer: doppio clic su una routine "
    "per aprirla, sui tag del controller per l'elenco dei tag. Ctrl+F filtra per nome.":
        "<b>Project tree</b>, organized like the Controller Organizer: double-click a routine to open it, "
        "the controller tags for the tag list. Ctrl+F filters by name.",
    "<b>Schede</b>: una per routine (ladder o ST), più elenchi dei tag e tipi di dato. Clic destro su "
    "una scheda per chiuderne tante insieme.":
        "<b>Tabs</b>: one per routine (ladder or ST), plus tag lists and data types. Right-click a tab to "
        "close many at once.",
    "<b>Pannello in basso</b>: Messaggi, Ricerca / riferimenti incrociati e Terminale. È chiuso "
    "all'avvio: si apre col pulsante <i>Messaggi</i> nella barra di stato o da solo con una ricerca; "
    "trascina il bordo per ridimensionarlo.":
        "<b>Bottom panel</b>: Messages, Search / Cross References and Terminal. It is closed at start-up: "
        "it opens with the <i>Messages</i> button in the status bar or by itself with a search; drag its "
        "edge to resize it.",
    "<b>Barra di stato</b>: file aperto, versione di Logix Designer del file, <b>● Claude</b> quando il "
    "collegamento è attivo e lo stato del file (sincronizzato, modifiche non salvate, modificato "
    "esternamente).":
        "<b>Status bar</b>: open file, the file's Logix Designer version, <b>● Claude</b> when the "
        "connection is active and the file state (synchronized, unsaved changes, modified externally).",
    "Passa il mouse su un pulsante o una voce di menu per una spiegazione; il clic destro su "
    "rung, istruzioni, tag e schede apre i comandi di quell'elemento.":
        "Hover over a button or a menu item for an explanation; right-clicking rungs, instructions, tags "
        "and tabs opens the commands for that element.",

    # tour.py: pagina 3
    "Salva": "Save",
    "Ricarica": "Reload",
    "Apre un file L5X (Ctrl+O). Puoi anche trascinarlo nella finestra.":
        "Opens an L5X file (Ctrl+O). You can also drag it onto the window.",
    "Rilegge il file e scrive solo le routine che hai modificato (Ctrl+S). Se una di queste è cambiata "
    "anche su disco ti mostra le differenze e ti chiede quale versione tenere. Prima del primo "
    "salvataggio fa una copia in <i>.logix_copilot_backup</i>.":
        "Re-reads the file and writes only the routines you modified (Ctrl+S). If one of them has also "
        "changed on disk it shows you the differences and asks which version to keep. Before the first save "
        "it makes a copy in <i>.logix_copilot_backup</i>.",
    "Rilegge il file dal disco (F5). Con l'aggiornamento automatico (menu <i>File</i>, attivo di "
    "serie) lo fa da solo appena il file cambia.":
        "Re-reads the file from disk (F5). With auto refresh (<i>File</i> menu, on by default) it does so by "
        "itself as soon as the file changes.",
    "Differenza precedente / successiva": "Previous / next difference",
    "Salta tra i rung e le righe cambiati in tutto il progetto, passando da una routine all'altra "
    "(Maiusc+F8 / F8).":
        "Jumps between the changed rungs and lines in the whole project, moving from one routine to the next "
        "(Shift+F8 / F8).",
    "Dà l'ok alle modifiche arrivate dal disco e toglie i loro colori. Le tue modifiche non salvate "
    "restano evidenziate.":
        "Acknowledges the changes that came from disk and removes their colors. Your unsaved edits stay "
        "highlighted.",
    "Acceso: la vista va dove lavora Claude. Spento: resti dove sei e le sue proposte arrivano in "
    "secondo piano. Attivo solo con Claude collegato.":
        "On: the view goes where Claude is working. Off: you stay where you are and its proposals arrive in "
        "the background. Available only while Claude is connected.",
    "I comandi sui rung (nuovo, duplica, sposta, elimina, commento…) sono nel menu <i>Rung</i> e "
    "nel menu del tasto destro su un rung. I comandi per Claude sono nel menu <i>Claude</i>.":
        "Rung commands (new, duplicate, move, delete, comment…) are in the <i>Rung</i> menu and in the "
        "right-click menu of a rung. The commands for Claude are in the <i>Claude</i> menu.",

    # tour.py: pagina 4
    "Ogni modifica ha il suo colore, così vedi sempre chi ha cambiato cosa. La legenda compare "
    "anche in alto in ogni routine, solo con i colori presenti.":
        "Every change has its own color, so you can always see who changed what. The legend also appears at "
        "the top of each routine, with only the colors in use.",
    "Cambiato su disco": "Changed on disk",
    "Modificato da te (non salvato)": "Edited by you (unsaved)",
    "Proposto da Claude (non salvato)": "Proposed by Claude (unsaved)",
    "<ul>"
    "<li><b>Su disco</b>: dopo un aggiornamento le routine cambiate hanno un pallino arancione nell'albero e "
    "sulla scheda; i colori restano finché non premi <i>Accetta modifiche</i>. La barra a sinistra del rung "
    "e lo sfondo si vedono insieme, così una tua modifica non nasconde quella arrivata dal disco.</li>"
    "<li><b>Non salvato</b> (tuo o di Claude): <b>*</b> sulla scheda e nell'albero. Ctrl+S salva, Ctrl+Z "
    "annulla.</li>"
    "<li>Se il file cambia su disco mentre hai modifiche non salvate <b>non viene ricaricato da solo</b>: un "
    "avviso in alto ti fa scegliere tra <i>Mostra differenze</i>, <i>Mantieni le mie</i> e <i>Scarta le mie "
    "e ricarica</i>.</li>"
    "<li><i>Visualizza → Valori dal file</i>: pallino verde sui contatti veri e sulle bobine eccitate, valori "
    "sotto i box. Sono i valori al momento dell'esportazione, non letti dal PLC.</li>"
    "</ul>":
        "<ul>"
        "<li><b>On disk</b>: after a refresh the changed routines have an orange dot in the tree and on their "
        "tab; the colors stay until you press <i>Accept Changes</i>. The bar to the left of the rung and the "
        "background show together, so an edit of yours does not hide one that came from disk.</li>"
        "<li><b>Unsaved</b> (yours or Claude's): <b>*</b> on the tab and in the tree. Ctrl+S saves, Ctrl+Z "
        "undoes.</li>"
        "<li>If the file changes on disk while you have unsaved edits it is <b>not reloaded by itself</b>: a "
        "notice at the top lets you choose between <i>Show Differences</i>, <i>Keep Mine</i> and <i>Discard "
        "Mine and Reload</i>.</li>"
        "<li><i>View → Values from File</i>: green dot on true contacts and energized coils, values below the "
        "boxes. These are the values at export time, not read from the PLC.</li>"
        "</ul>",

    # tour.py: pagina 5
    "<p>Il modo più semplice è il <b>terminale integrato</b>:</p>"
    "<ol>"
    "<li>Apri la scheda <i>Terminale</i> nel pannello in basso (<b>Ctrl+Alt+T</b>). Parte nella cartella del "
    "file.</li>"
    "<li>Scrivi <b>claude</b> e premi Invio: parte Claude Code <b>già collegato</b> all'app. La prima volta ti "
    "chiede di accedere con il tuo account; se non è installato, il terminale mostra il comando per "
    "installarlo.</li>"
    "<li>Seleziona dei rung, delle righe ST o un tag e premi <b>Ctrl+Alt+C</b> (<i>Invia a Claude</i>, anche "
    "dal tasto destro): nel terminale compare il riferimento, <b>senza premere Invio</b>. Completa la domanda "
    "e invia.</li>"
    "</ol>":
        "<p>The easiest way is the <b>built-in terminal</b>:</p>"
        "<ol>"
        "<li>Open the <i>Terminal</i> tab in the bottom panel (<b>Ctrl+Alt+T</b>). It starts in the file's "
        "folder.</li>"
        "<li>Type <b>claude</b> and press Enter: Claude Code starts <b>already connected</b> to the app. The "
        "first time it asks you to sign in with your account; if it is not installed, the terminal shows the "
        "command to install it.</li>"
        "<li>Select some rungs, ST lines or a tag and press <b>Ctrl+Alt+C</b> (<i>Send to Claude</i>, also "
        "from the right-click menu): the reference appears in the terminal, <b>without pressing Enter</b>. "
        "Finish the question and send it.</li>"
        "</ol>",
    "perché il motore non parte?": "why doesn't the motor start?",
    "<p><b>Claude Code in un altro terminale o l'app Claude desktop?</b> Dal menu <i>Claude</i>: "
    "<i>Collega Claude Code</i> accende un piccolo server locale, raggiungibile solo da questo PC (il "
    "terminale integrato lo accende da solo); poi <i>Copia comando di collegamento</i>, <i>Crea .mcp.json "
    "nella cartella del file</i> oppure <i>Configurazione per l'app Claude desktop…</i></p>"
    "<p>Quando il collegamento è attivo, nella barra di stato compare <b>● Claude</b> con l'ultima "
    "richiesta ricevuta.</p>":
        "<p><b>Claude Code in another terminal, or the Claude desktop app?</b> From the <i>Claude</i> menu: "
        "<i>Connect Claude Code</i> turns on a small local server, reachable only from this PC (the built-in "
        "terminal turns it on by itself); then <i>Copy Connection Command</i>, <i>Create .mcp.json in the "
        "File's Folder</i> or <i>Configuration for the Claude Desktop App…</i></p>"
        "<p>While the connection is active, <b>● Claude</b> appears in the status bar with the last request "
        "received.</p>",

    # tour.py: pagina 6
    "1. Legge": "1. Reads",
    "Il file aperto, la routine attiva, i rung o le righe selezionati, i tag, le tue "
    "modifiche non salvate; può fare uno screenshot della vista.":
        "The open file, the active routine, the selected rungs or lines, the tags, your unsaved edits; it can "
        "take a screenshot of the view.",
    "2. Ti mostra": "2. Shows you",
    "Apre la routine e seleziona i rung di cui parla. Con <i>Segui Claude</i> spento "
    "resti dove sei.":
        "Opens the routine and selects the rungs it is talking about. With <i>Follow Claude</i> off you stay "
        "where you are.",
    "3. Propone": "3. Proposes",
    "Rung, righe ST, tag nuovi, descrizione, nome, tipo o alias di un tag. Arrivano "
    "come modifiche <b>non salvate</b>, colorate come proposte di Claude.":
        "Rungs, ST lines, new tags, a tag's description, name, type or alias. They arrive as <b>unsaved</b> "
        "edits, colored as Claude's proposals.",
    "4. Tu decidi": "4. You decide",
    "Le rivedi: <b>Ctrl+S</b> le salva, <b>Ctrl+Z</b> annulla una proposta alla "
    "volta.":
        "You review them: <b>Ctrl+S</b> saves them, <b>Ctrl+Z</b> undoes one proposal at a time.",
    "<p><b>Le regole</b></p>"
    "<ul>"
    "<li>Claude <b>non salva mai</b> il file: lo fai tu.</li>"
    "<li>Prima di cambiare dei rung Claude passa il testo che ha letto: se nel frattempo li hai modificati, "
    "la proposta viene rifiutata e Claude deve rileggerli.</li>"
    "<li>Nessuna proposta arriva mentre è aperta una finestra di dialogo (anche questa) o l'avviso «file "
    "cambiato su disco».</li>"
    "<li>Le proposte usano i nomi delle istruzioni della versione del file (es. MOV fino alla v35, MOVE dalla "
    "v36); sui file aperti in sola lettura vengono rifiutate.</li>"
    "<li>Nel terminale integrato le letture sono già permesse; per ogni proposta Claude Code ti chiede "
    "conferma.</li>"
    "<li><i>Claude → Consenti a Claude di proporre modifiche</i> le spegne del tutto: Claude resta in sola "
    "lettura.</li>"
    "<li>Con <i>Segui Claude</i> spento la proposta arriva nella sua scheda in secondo piano, con un messaggio "
    "nella barra di stato: F8 ti ci porta.</li>"
    "</ul>":
        "<p><b>The rules</b></p>"
        "<ul>"
        "<li>Claude <b>never saves</b> the file: you do.</li>"
        "<li>Before changing rungs Claude passes the text it read: if you have edited them in the meantime, "
        "the proposal is rejected and Claude has to read them again.</li>"
        "<li>No proposals arrive while a dialog is open (this one included) or while the “file changed on "
        "disk” notice is shown.</li>"
        "<li>Proposals use the instruction names of the file's version (e.g. MOV up to v35, MOVE from v36); "
        "on files opened read-only they are rejected.</li>"
        "<li>In the built-in terminal reading is already allowed; Claude Code asks you to confirm each "
        "proposal.</li>"
        "<li><i>Claude → Allow Claude to Propose Changes</i> turns them off completely: Claude stays "
        "read-only.</li>"
        "<li>With <i>Follow Claude</i> off the proposal arrives in its tab in the background, with a message "
        "in the status bar: F8 takes you there.</li>"
        "</ul>",

    # tour.py: pagina 7
    "Mentre il terminale ha il focus i tasti vanno al terminale, non all'app (Ctrl+C copia se c'è "
    "testo selezionato, altrimenti interrompe). Nei menu ogni voce mostra la sua scorciatoia.":
        "While the terminal has focus, keys go to the terminal, not to the app (Ctrl+C copies if there is "
        "selected text, otherwise it interrupts). In the menus every item shows its shortcut.",
}
