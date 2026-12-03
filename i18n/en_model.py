"""Traduzioni inglesi: modello L5X (l5x/) e sincronizzazione (sync/)."""

EN = {
    # l5x/errors.py
    " (riga {line}, colonna {column})": " (line {line}, column {column})",

    # l5x/document.py
    "Routine protetta": "Protected routine",
    "Routine {type} non supportata in questa versione": "{type} routines are not supported in this version",
    "Contiene modifiche online in sospeso": "Contains pending online edits",
    "Elemento di contesto (non esportato come target)": "Context element (not exported as a target)",
    "File vuoto": "Empty file",
    "Codifica non supportata: {enc}": "Unsupported encoding: {enc}",
    "XML non valido: {msg}": "Invalid XML: {msg}",
    "Struttura XML non riconosciuta: {err}": "Unrecognized XML structure: {err}",
    "Non è un file L5X (radice <{tag}>)": "Not an L5X file (root <{tag}>)",
    "Carattere non rappresentabile nella codifica {enc}: {err}": "Character cannot be represented in the {enc} encoding: {err}",
    "Versione di Logix Designer non indicata nel file (manca SoftwareRevision)":
        "Logix Designer version not specified in the file (SoftwareRevision is missing)",
    "Versione di Logix Designer non riconosciuta ({rev})": "Unrecognized Logix Designer version ({rev})",
    "Versione {m} di Logix Designer non ancora supportata (massimo {max})":
        "Logix Designer version {m} is not supported yet (maximum {max})",
    "Versione {m} di Logix Designer troppo vecchia (minimo {min})":
        "Logix Designer version {m} is too old (minimum {min})",
    "Il file dichiara Logix Designer v{major} ma contiene istruzioni con i nomi classici: {found}":
        "The file declares Logix Designer v{major} but contains instructions with classic names: {found}",
    "Il file dichiara Logix Designer v{major} ma contiene istruzioni con i nomi IEC: {found}":
        "The file declares Logix Designer v{major} but contains instructions with IEC names: {found}",

    # l5x/edit.py
    "Struttura della routine {name} non supportata": "Unsupported structure of routine {name}",
    "{label}: la routine è di tipo {type}, non {expected}": "{label}: the routine is of type {type}, not {expected}",
    "Una riga ST non può contenere caratteri di fine riga": "An ST line cannot contain line-break characters",

    # l5x/fileio.py
    "Il file è occupato da un altro processo: {path}": "The file is in use by another process: {path}",
    "Verifica fallita: il file temporaneo non corrisponde ai dati":
        "Verification failed: the temporary file does not match the data",
    "Il file generato non è valido, salvataggio annullato: {err}":
        "The generated file is not valid, save cancelled: {err}",
    "Impossibile scrivere {path}: {err}": "Cannot write {path}: {err}",

    # l5x/instructions.py
    "questa versione di Logix Designer": "this version of Logix Designer",
    "v{major} (nomi IEC)": "v{major} (IEC names)",
    "v{major} (nomi classici)": "v{major} (classic names)",
    "versione sconosciuta (nomi IEC)": "unknown version (IEC names)",
    "versione sconosciuta (nomi classici)": "unknown version (classic names)",

    # l5x/rll_parser.py
    "{message} (carattere {pos})": "{message} (character {pos})",
    "Testo dopo il ';' di fine rung": "Text after the ';' that ends the rung",
    "Manca il ';' di fine rung": "Missing ';' at the end of the rung",
    "',' fuori da un ramo": "',' outside a branch",
    "']' senza '[' corrispondente": "']' without a matching '['",
    "Carattere inatteso {char}": "Unexpected character {char}",
    "Ramo non chiuso: manca ']'": "Unclosed branch: missing ']'",
    "Stringa non chiusa": "Unterminated string",
    "Manca ']' nell'operando": "Missing ']' in the operand",
    "']' inatteso dentro un operando": "Unexpected ']' inside an operand",
    "Parentesi ')' mancante": "Missing ')'",
    "{mnemonic} non esiste in {product}: usa {fix}": "{mnemonic} does not exist in {product}: use {fix}",
    "{mnemonic}: mancano le parentesi degli operandi": "{mnemonic}: operand parentheses are missing",
    "{mnemonic} richiede {expected} operandi, trovati {found}": "{mnemonic} requires {expected} operands, found {found}",
    "AOI {mnemonic} richiede {expected} operandi, trovati {found}":
        "AOI {mnemonic} requires {expected} operands, found {found}",
    "Istruzione sconosciuta: {mnemonic}": "Unknown instruction: {mnemonic}",

    # l5x/rung_edit.py
    "Percorso di serie non valido: {path}": "Invalid series path: {path}",
    "L'elemento {path} non è un ramo": "Element {path} is not a branch",
    "Il percorso non indica un livello di ramo": "The path does not point to a branch level",
    "Frammento vuoto": "Empty fragment",
    "Posizione di inserimento non valida": "Invalid insertion position",
    "Non si può spostare un ramo dentro se stesso": "A branch cannot be moved into itself",
    "L'elemento non è un ramo": "The element is not a branch",
    "La fine del ramo si sposta solo lungo la linea che contiene il ramo":
        "The end of a branch can only be moved along the line that contains the branch",
    "L'inizio del ramo si sposta solo lungo la linea che contiene il ramo":
        "The start of a branch can only be moved along the line that contains the branch",
    "Estremo del ramo sconosciuto: {leg}": "Unknown branch end: {leg}",
    "L'elemento non è un'istruzione": "The element is not an instruction",
    "Operando": "Operand",
    "Operando {n}": "Operand {n}",

    # l5x/tag_change.py, l5x/tag_edit.py
    "Programma {name}": "Program {name}",
    "modifica tag\x04descrizione": "description",
    "modifica tag\x04costante": "constant",
    "modifica tag\x04non costante": "not constant",
    "nome {old} → {new}": "name {old} → {new}",
    "tipo {type}": "type {type}",
    "alias di {target}": "alias for {target}",
    "accesso esterno {access}": "external access {access}",
    "routine {type} non modificabile da qui": "{type} routines cannot be edited from here",
    "Tag {name} non trovato in {scope}": "Tag {name} not found in {scope}",
    "Esiste già un tag {name} in {scope}": "A tag named {name} already exists in {scope}",
    "Il programma {program} ha già un tag {name}: nelle sue routine il nome indicherebbe quel tag, non questo":
        "Program {program} already has a tag named {name}: in its routines the name would refer to that tag, not this one",
    "Esiste un tag del controller {name}: nelle routine del programma il nome indicherebbe questo tag invece di quello del controller":
        "A controller tag named {name} exists: in the program's routines the name would refer to this tag instead of the controller tag",
    "Indica il tipo di dato": "Enter the data type",
    "Tipo di dato non valido": "Invalid data type",
    "Indica l'indirizzo dell'alias": "Enter the alias address",
    "Accesso esterno non valido": "Invalid external access",
    "Nel file non c'è il Controller": "The file has no Controller",
    "Nel file manca l'elenco dei tag di {scope}: non posso aggiungerne":
        "The file has no tag list for {scope}: cannot add tags",
    "Il nome è vuoto": "The name is empty",
    "Il nome può contenere solo lettere, cifre e _, deve iniziare con una lettera o _ e avere al massimo 40 caratteri":
        "The name can contain only letters, digits and _, must start with a letter or _ and can be at most 40 characters long",
    "Il nome non può contenere due _ consecutivi": "The name cannot contain two consecutive underscores",
    "Il nome non può finire con _": "The name cannot end with _",
    "Programma inesistente: {name}": "Program does not exist: {name}",
    "Il tag {name} è già in attesa di essere salvato": "Tag {name} is already waiting to be saved",

    # sync/merge.py
    "La routine non esiste più nel file su disco": "The routine no longer exists in the file on disk",
    "Su disco la routine è ora: {reason}": "On disk the routine is now: {reason}",
    "Su disco la routine è ora di tipo {type}": "On disk the routine is now of type {type}",
    "La routine è stata modificata anche su disco": "The routine was also modified on disk",

    # sync/session.py
    "File in sola lettura: {reason}": "File is read-only: {reason}",
    "Tag {name} non trovato": "Tag {name} not found",
    "{name}: si possono modificare solo i tag del controller e dei programmi":
        "{name}: only Controller Tags and Program Tags can be edited",
    "Non posso aggiornare tutti i riferimenti a {old}: {where}": "Cannot update all references to {old}: {where}",
    "Routine non trovata: {label}": "Routine not found: {label}",
    "{label}: {reason}": "{label}: {reason}",
    "{label} non è una routine {kind}": "{label} is not a {kind} routine",
    "Il file su disco non è leggibile (forse è in scrittura): {err}":
        "The file on disk cannot be read (it may be being written): {err}",
    "Il file su disco è in sola lettura: {reason}": "The file on disk is read-only: {reason}",
    "Il file è cambiato durante il salvataggio": "The file changed during the save",
    "Il file continua a cambiare durante il salvataggio: riprova":
        "The file keeps changing during the save: try again",
}
