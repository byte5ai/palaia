"""What a live import (:mod:`.live`) tells the user when it cannot go on.

One catalog for all its modules: a job keeps the reason in ``job.json`` by
key, and after a restart of the hub :func:`~palaia_hub.i18n.text_from_json`
finds it only in a catalog that is defined by then. This one is as soon as
:mod:`.jobs` is imported; the readers are imported only when one is used.
"""

from __future__ import annotations

from ..i18n import define_messages

LIVE_MESSAGES = define_messages(
    "importers.live",
    {
        "en": {
            # live.py
            "connection_failed": "The connection to {name} failed while palaia was reading from "
            "it ({reason}). Nothing was imported. Check that it is running, then check again.",
            "no_reader": "palaia cannot read {source!r} directly from a running service. Import "
            "its export file instead.",
            "tools_missing": "{name} does not offer what palaia needs to read it ({missing}). "
            "Check that the address belongs to the tool you chose and that the tool is up to date.",
            "repeats": "{name} gives the same entries again instead of the next ones, so palaia "
            "cannot read it to its end and imported nothing rather than a part. Update it, then "
            "check again.",
            "kept_changing": "{name} kept changing while palaia was reading it, so palaia "
            "imported nothing rather than a part. Check again when nothing is being written "
            "there.",
            "too_few": "{name} counts {total} entries but gave palaia only {read}, so palaia "
            "imported nothing rather than a part. If something was deleted there meanwhile, "
            "check again.",
            # connect.py
            "not_connected": "palaia is no longer connected to {server!r}. Connect it again, "
            "then check again.",
            "switched_off": "{name} is switched off. Switch it on under Add-ons, then check again.",
            "sign_in": "{name} needs you to sign in (again). Sign in on this page, then check "
            "again.",
            "server_unreachable": "palaia could not reach {name}: {reason}. Check that it is "
            "running and that its address is right, then check again.",
            # jobs.py
            "key_missing": "{tool} gives nothing out without an access key. Enter the key, then "
            "check again.",
            "cannot_take": "palaia cannot take what {name} holds ({reason}), so it imported "
            "nothing rather than a part. Import its export files instead.",
            # basic_memory_live.py
            "bm_too_old": "The basic-memory behind {name} is too old to be read directly. Update "
            "basic-memory, or import a .zip of its folder.",
            "bm_kept_adding": "{name} kept adding notes while palaia was reading it, so palaia "
            "imported nothing rather than a part. Wait until it is done, then check again.",
            "no_notes": "There are no notes in {name}.",
            "no_projects": "There are no projects in {name}.",
            "bm_none_returned": "{name} listed notes but returned none of them. Check that your "
            "access allows reading, then check again.",
            "bm_note_failed": "{name} answered with an error when palaia read its note {path}: "
            "{reason}. Nothing was imported. Check again later, or import a .zip of"
            " the folder of basic-memory instead.",
            "bm_unreadable": "palaia could not read {what} completely from {name}, so it imported "
            "nothing rather than a part. This version of basic-memory may answer differently "
            "than palaia expects: import a .zip of its folder instead.",
            "bm_its_projects": "its list of projects",
            "bm_its_folder": "its folder /{folder}",
            "bm_its_note": "its note {path}",
            # mempalace_live.py
            "facts_unreadable": "palaia could not read the facts of {name} completely, so it "
            "imported nothing rather than a part. Update MemPalace, or let your AI app bring the "
            "facts over.",
            "no_facts": "There are no facts in {name}.",
            # api_live.py
            "service_unreachable": "palaia could not reach {name} ({reason}). Nothing was "
            "imported. Check the address and that the service is running, then check again.",
            "answer_too_big": "{name} sent more than palaia takes in one answer ({mb} MB). Import "
            "its export files instead.",
            "moved": "{name} has moved: it sends palaia on to {address} ({status}). palaia does "
            "not follow, so that your key goes only to an address you entered. Nothing was "
            "imported. If you trust the new address, start a new import and enter it.",
            "moved_elsewhere": "{name} has moved: it sends palaia on to another path on {address} "
            "({status}). palaia does not follow, so that your key goes only to an address you "
            "entered. Nothing was imported. If you trust it, look up the new address, start a new "
            "import and enter it.",
            "sent_on": "{name} sends palaia on to {address} ({status}) instead of answering, as a "
            "sign-in page or another website does. Nothing was imported. Enter the address of the "
            "tool's API in a new import.",
            "key_refused": "{name} refused the access key ({status}). Check that the key is "
            "complete, still valid and may read everything, then check again.",
            "not_found": "{name} does not know what palaia asked for (404). Check that the "
            "address belongs to the tool you chose and that the tool is up to date.",
            "too_many_requests": "{name} takes no more requests at the moment (429). Nothing was "
            "imported. Check again later.",
            "service_error": "{name} answered with an error ({status}). Nothing was imported. "
            "Check again later, or import its export file instead.",
            "unexpected": "{name} answered differently than palaia expects, so palaia imported "
            "nothing rather than a part. Check that the address belongs to the tool you chose, or "
            "import its export file instead.",
            "no_web_address": "This is not a web address. Enter one that starts with https:// or "
            "http://.",
            "address_with_login": "Leave the user name and password out of the address; enter the "
            "key in its field.",
            "key_unusable": "The access key holds characters no key has. Copy it again, enter "
            "it, then check again.",
            # api_readers.py
            "nothing": "There is nothing to import in {name}.",
            "package_damaged": "{name} sent a damaged package, so palaia imported nothing rather "
            "than a part. Check again; if it happens again, {export} and import that file here "
            "instead.",
            "package_too_large": "{name} sent a package that is too large to read directly "
            "({files} files, {mb} MB unpacked), so palaia imported nothing rather than a part. "
            "Check again; if it happens again, {export} and import that file here instead.",
            "export_command": "run 'ov export {uri} memories.ovpack' where OpenViking runs",
            "export_these": "export these memories with 'ov export' where OpenViking runs",
            "no_roam_graph": "This is not the address of a Roam graph. Open the graph in the "
            "browser and copy its address (https://roamresearch.com/#/app/ and the graph's name).",
        },
        "de": {
            "connection_failed": "Die Verbindung zu {name} ist abgebrochen, während palaia dort "
            "gelesen hat ({reason}). Es wurde nichts importiert. Prüf, ob der Dienst läuft, und "
            "versuch es noch einmal.",
            "no_reader": "palaia kann {source!r} nicht direkt aus einem laufenden Dienst lesen. "
            "Importiere stattdessen die Exportdatei.",
            "tools_missing": "{name} bietet nicht an, was palaia zum Lesen braucht ({missing}). "
            "Prüf, ob die Adresse zum gewählten Tool gehört und ob das Tool aktuell ist.",
            "repeats": "{name} liefert dieselben Einträge noch einmal statt der nächsten. palaia "
            "kann deshalb nicht bis zum Ende lesen und hat lieber nichts importiert als nur "
            "einen Teil. Aktualisiere das Tool und versuch es noch einmal.",
            "kept_changing": "{name} hat sich beim Lesen ständig verändert, deshalb hat palaia "
            "lieber nichts importiert als nur einen Teil. Versuch es noch einmal, wenn dort "
            "gerade nichts geschrieben wird.",
            "too_few": "{name} zählt {total} Einträge, hat palaia aber nur {read} gegeben. "
            "Deshalb hat palaia lieber nichts importiert als nur einen Teil. Falls dort "
            "inzwischen etwas gelöscht wurde, versuch es noch einmal.",
            "not_connected": "palaia ist nicht mehr mit {server!r} verbunden. Verbinde den Server "
            "neu und versuch es noch einmal.",
            "switched_off": "{name} ist ausgeschaltet. Schalte den Server unter Add-ons ein und "
            "versuch es noch einmal.",
            "sign_in": "Für {name} musst du dich (erneut) anmelden. Melde dich auf dieser Seite "
            "an und versuch es noch einmal.",
            "server_unreachable": "palaia konnte {name} nicht erreichen: {reason}. Prüf, ob der "
            "Server läuft und die Adresse stimmt, und versuch es noch einmal.",
            "key_missing": "{tool} gibt ohne Zugangsschlüssel nichts heraus. Gib den Schlüssel "
            "ein und versuch es noch einmal.",
            "cannot_take": "palaia kann nicht übernehmen, was {name} enthält ({reason}), und hat "
            "lieber nichts importiert als nur einen Teil. Importiere stattdessen die "
            "Exportdateien.",
            "bm_too_old": "Das basic-memory hinter {name} ist zu alt, um direkt gelesen zu "
            "werden. Aktualisiere basic-memory oder importiere seinen Ordner als .zip.",
            "bm_kept_adding": "In {name} kamen beim Lesen ständig neue Notizen dazu, deshalb hat "
            "palaia lieber nichts importiert als nur einen Teil. Warte, bis dort alles fertig "
            "ist, und versuch es noch einmal.",
            "no_notes": "In {name} gibt es keine Notizen.",
            "no_projects": "In {name} gibt es keine Projekte.",
            "bm_none_returned": "{name} hat Notizen aufgelistet, aber keine davon herausgegeben. "
            "Prüf, ob dein Zugang das Lesen erlaubt, und versuch es noch einmal.",
            "bm_note_failed": "{name} hat mit einem Fehler geantwortet, als palaia die Notiz "
            "{path} lesen wollte: {reason}. Es wurde nichts importiert. Versuch es später noch "
            "einmal oder importiere stattdessen den Ordner von basic-memory als .zip-Datei.",
            "bm_unreadable": "palaia konnte {what} von {name} nicht vollständig lesen und hat "
            "lieber nichts importiert als nur einen Teil. Vielleicht antwortet diese Version von "
            "basic-memory anders, als palaia es erwartet: Importiere stattdessen den Ordner von "
            "basic-memory als .zip.",
            "bm_its_projects": "die Projektliste",
            "bm_its_folder": "den Ordner /{folder}",
            "bm_its_note": "die Notiz {path}",
            "facts_unreadable": "palaia konnte die Fakten von {name} nicht vollständig lesen und "
            "hat lieber nichts importiert als nur einen Teil. Aktualisiere MemPalace oder lass "
            "deine KI-App die Fakten herüberholen.",
            "no_facts": "In {name} gibt es keine Fakten.",
            "service_unreachable": "palaia konnte {name} nicht erreichen ({reason}). Es wurde "
            "nichts importiert. Prüf die Adresse und ob der Dienst läuft, und versuch es noch "
            "einmal.",
            "answer_too_big": "{name} hat mehr geschickt, als palaia in einer Antwort annimmt "
            "({mb} MB). Importiere stattdessen die Exportdateien.",
            "moved": "{name} ist umgezogen und leitet palaia an {address} weiter ({status}). "
            "palaia folgt der Weiterleitung nicht, damit dein Schlüssel nur an eine Adresse geht, "
            "die du eingegeben hast. Es wurde nichts importiert. Wenn du der neuen Adresse "
            "vertraust, starte einen neuen Import und gib sie ein.",
            "moved_elsewhere": "{name} ist umgezogen und leitet palaia an einen anderen Pfad auf "
            "{address} weiter ({status}). palaia folgt der Weiterleitung nicht, damit dein "
            "Schlüssel nur an eine Adresse geht, die du eingegeben hast. Es wurde nichts "
            "importiert. Wenn du dem Ziel vertraust, such die neue Adresse heraus, starte einen "
            "neuen Import und gib sie ein.",
            "sent_on": "{name} leitet palaia an {address} weiter ({status}), statt zu antworten, "
            "wie es eine Anmeldeseite oder eine andere Website tut. Es wurde nichts importiert. "
            "Gib in einem neuen Import die Adresse der API des Tools ein.",
            "key_refused": "{name} hat den Zugangsschlüssel abgelehnt ({status}). Prüf, ob der "
            "Schlüssel vollständig ist, noch gilt und alles lesen darf, und versuch es noch "
            "einmal.",
            "not_found": "{name} kennt nicht, wonach palaia gefragt hat (404). Prüf, ob die "
            "Adresse zum gewählten Tool gehört und ob das Tool aktuell ist.",
            "too_many_requests": "{name} nimmt im Moment keine weiteren Anfragen an (429). Es "
            "wurde nichts importiert. Versuch es später noch einmal.",
            "service_error": "{name} hat mit einem Fehler geantwortet ({status}). Es wurde nichts "
            "importiert. Versuch es später noch einmal oder importiere stattdessen die "
            "Exportdatei.",
            "unexpected": "{name} hat anders geantwortet, als palaia es erwartet, deshalb hat "
            "palaia lieber nichts importiert als nur einen Teil. Prüf, ob die Adresse zum "
            "gewählten Tool gehört, oder importiere stattdessen die Exportdatei.",
            "no_web_address": "Das ist keine Webadresse. Gib eine ein, die mit https:// oder "
            "http:// beginnt.",
            "address_with_login": "Lass Benutzername und Passwort in der Adresse weg und gib den "
            "Schlüssel in seinem Feld ein.",
            "key_unusable": "Der Zugangsschlüssel enthält Zeichen, die in keinem Schlüssel "
            "vorkommen. Kopiere ihn noch einmal, gib ihn ein und prüf noch einmal.",
            "nothing": "In {name} gibt es nichts zu importieren.",
            "package_damaged": "{name} hat ein beschädigtes Paket geschickt, deshalb hat palaia "
            "lieber nichts importiert als nur einen Teil. Versuch es noch einmal. Passiert es "
            "wieder, {export} und importiere stattdessen diese Datei hier.",
            "package_too_large": "{name} hat ein Paket geschickt, das zum direkten Lesen zu groß "
            "ist ({files} Dateien, entpackt {mb} MB), deshalb hat palaia lieber nichts "
            "importiert als nur einen Teil. Versuch es noch einmal. Passiert es wieder, {export} "
            "und importiere stattdessen diese Datei hier.",
            "export_command": "führ dort, wo OpenViking läuft, 'ov export {uri} memories.ovpack' "
            "aus",
            "export_these": "exportiere diese Erinnerungen dort, wo OpenViking läuft, mit "
            "'ov export'",
            "no_roam_graph": "Das ist nicht die Adresse eines Roam-Graphen. Öffne den Graphen im "
            "Browser und kopiere seine Adresse (https://roamresearch.com/#/app/ und der Name des "
            "Graphen).",
        },
        "es": {
            "connection_failed": "La conexión con {name} falló mientras palaia leía ({reason}). "
            "No se importó nada. Comprueba que el servicio esté en marcha e inténtalo de nuevo.",
            "no_reader": "palaia no puede leer {source!r} directamente de un servicio en marcha. "
            "Importa en su lugar el archivo de exportación.",
            "tools_missing": "{name} no ofrece lo que palaia necesita para leerlo ({missing}). "
            "Comprueba que la dirección sea de la herramienta que elegiste y que la herramienta "
            "esté actualizada.",
            "repeats": "{name} devuelve otra vez las mismas entradas en lugar de las siguientes, "
            "así que palaia no puede leerlo hasta el final y ha preferido no importar nada antes "
            "que solo una parte. Actualiza la herramienta e inténtalo de nuevo.",
            "kept_changing": "{name} no dejó de cambiar mientras palaia leía, así que palaia ha "
            "preferido no importar nada antes que solo una parte. Inténtalo de nuevo cuando no se "
            "esté escribiendo nada allí.",
            "too_few": "{name} cuenta {total} entradas, pero solo le dio {read} a palaia, así que "
            "palaia ha preferido no importar nada antes que solo una parte. Si mientras tanto se "
            "borró algo allí, inténtalo de nuevo.",
            "not_connected": "palaia ya no está conectado a {server!r}. Conecta el servidor otra "
            "vez e inténtalo de nuevo.",
            "switched_off": "{name} está apagado. Enciéndelo en Complementos e inténtalo de nuevo.",
            "sign_in": "Tienes que iniciar sesión (de nuevo) en {name}. Hazlo en esta página e "
            "inténtalo otra vez.",
            "server_unreachable": "palaia no pudo conectar con {name}: {reason}. Comprueba que "
            "esté en marcha y que su dirección sea correcta, e inténtalo de nuevo.",
            "key_missing": "{tool} no entrega nada sin una clave de acceso. Introduce la clave e "
            "inténtalo de nuevo.",
            "cannot_take": "palaia no puede importar lo que contiene {name} ({reason}), así que "
            "ha preferido no importar nada antes que solo una parte. Importa en su lugar los "
            "archivos de exportación.",
            "bm_too_old": "El basic-memory que hay detrás de {name} es demasiado antiguo para "
            "leerlo directamente. Actualiza basic-memory o importa un .zip de su carpeta.",
            "bm_kept_adding": "En {name} no dejaron de aparecer notas nuevas mientras palaia "
            "leía, así que palaia ha preferido no importar nada antes que solo una parte. Espera "
            "a que termine e inténtalo de nuevo.",
            "no_notes": "No hay notas en {name}.",
            "no_projects": "No hay proyectos en {name}.",
            "bm_none_returned": "{name} mostró una lista de notas, pero no entregó ninguna. "
            "Comprueba que tu acceso permita leer e inténtalo de nuevo.",
            "bm_note_failed": "{name} respondió con un error cuando palaia leyó la nota {path}: "
            "{reason}. No se importó nada. Vuelve a comprobarlo más tarde o importa"
            " un .zip de la carpeta de basic-memory.",
            "bm_unreadable": "palaia no pudo leer por completo {what} de {name}, así que ha "
            "preferido no importar nada antes que solo una parte. Puede que esta versión de "
            "basic-memory responda de otra forma de la que palaia espera: importa en su lugar un "
            ".zip de su carpeta.",
            "bm_its_projects": "la lista de proyectos",
            "bm_its_folder": "la carpeta /{folder}",
            "bm_its_note": "la nota {path}",
            "facts_unreadable": "palaia no pudo leer por completo los datos de {name}, así que ha "
            "preferido no importar nada antes que solo una parte. Actualiza MemPalace o deja que "
            "tu app de IA traiga los datos.",
            "no_facts": "No hay datos en {name}.",
            "service_unreachable": "palaia no pudo conectar con {name} ({reason}). No se importó "
            "nada. Comprueba la dirección y que el servicio esté en marcha, e inténtalo de nuevo.",
            "answer_too_big": "{name} envió más de lo que palaia admite en una respuesta ({mb} "
            "MB). Importa en su lugar los archivos de exportación.",
            "moved": "{name} se ha mudado y redirige a palaia a {address} ({status}). palaia no "
            "sigue la redirección, para que tu clave solo llegue a una dirección que tú hayas "
            "introducido. No se importó nada. Si confías en la nueva dirección, inicia una nueva "
            "importación e introdúcela.",
            "moved_elsewhere": "{name} se ha mudado y redirige a palaia a otra ruta de {address} "
            "({status}). palaia no sigue la redirección, para que tu clave solo llegue a una "
            "dirección que tú hayas introducido. No se importó nada. Si confías en ese destino, "
            "busca la nueva dirección, inicia una nueva importación e introdúcela.",
            "sent_on": "{name} redirige a palaia a {address} ({status}) en lugar de responder, "
            "como hace una página de inicio de sesión u otro sitio web. No se importó nada. "
            "Introduce la dirección de la API de la herramienta en una nueva importación.",
            "key_refused": "{name} rechazó la clave de acceso ({status}). Comprueba que la clave "
            "esté completa, siga siendo válida y pueda leerlo todo, e inténtalo de nuevo.",
            "not_found": "{name} no conoce lo que palaia le pidió (404). Comprueba que la "
            "dirección sea de la herramienta que elegiste y que la herramienta esté actualizada.",
            "too_many_requests": "{name} no admite más peticiones por ahora (429). No se importó "
            "nada. Inténtalo de nuevo más tarde.",
            "service_error": "{name} respondió con un error ({status}). No se importó nada. "
            "Inténtalo de nuevo más tarde o importa en su lugar el archivo de exportación.",
            "unexpected": "{name} respondió de otra forma de la que palaia espera, así que palaia "
            "ha preferido no importar nada antes que solo una parte. Comprueba que la dirección "
            "sea de la herramienta que elegiste o importa en su lugar el archivo de exportación.",
            "no_web_address": "Esto no es una dirección web. Introduce una que empiece por "
            "https:// o http://.",
            "address_with_login": "Quita el nombre de usuario y la contraseña de la dirección e "
            "introduce la clave en su campo.",
            "key_unusable": "La clave de acceso contiene caracteres que ninguna clave tiene. "
            "Cópiala otra vez, introdúcela y vuelve a comprobar.",
            "nothing": "No hay nada que importar en {name}.",
            "package_damaged": "{name} envió un paquete dañado, así que palaia ha preferido no "
            "importar nada antes que solo una parte. Inténtalo de nuevo. Si vuelve a ocurrir, "
            "{export} y luego importa aquí ese archivo.",
            "package_too_large": "{name} envió un paquete demasiado grande para leerlo "
            "directamente ({files} archivos, {mb} MB descomprimido), así que palaia ha preferido "
            "no importar nada antes que solo una parte. Inténtalo de nuevo. Si vuelve a ocurrir, "
            "{export} y luego importa aquí ese archivo.",
            "export_command": "ejecuta 'ov export {uri} memories.ovpack' donde funciona OpenViking",
            "export_these": "exporta estos recuerdos con 'ov export' donde funciona OpenViking",
            "no_roam_graph": "Esta no es la dirección de un grafo de Roam. Abre el grafo en el "
            "navegador y copia su dirección (https://roamresearch.com/#/app/ y el nombre del "
            "grafo).",
        },
        "fr": {
            "connection_failed": "La connexion à {name} a été coupée pendant que palaia y lisait "
            "({reason}). Rien n'a été importé. Vérifie que le service tourne, puis réessaie.",
            "no_reader": "palaia ne peut pas lire {source!r} directement depuis un service en "
            "marche. Importe plutôt son fichier d'export.",
            "tools_missing": "{name} n'offre pas ce dont palaia a besoin pour le lire "
            "({missing}). Vérifie que l'adresse est bien celle de l'outil choisi et que l'outil "
            "est à jour.",
            "repeats": "{name} redonne les mêmes entrées au lieu des suivantes. palaia ne peut "
            "donc pas lire jusqu'au bout et a préféré ne rien importer plutôt qu'une partie. Mets "
            "l'outil à jour, puis réessaie.",
            "kept_changing": "{name} n'a pas cessé de changer pendant la lecture, palaia a donc "
            "préféré ne rien importer plutôt qu'une partie. Réessaie quand rien n'est en train "
            "d'y être écrit.",
            "too_few": "{name} compte {total} entrées mais n'en a donné que {read} à palaia, qui "
            "a donc préféré ne rien importer plutôt qu'une partie. Si quelque chose y a été "
            "supprimé entre-temps, réessaie.",
            "not_connected": "palaia n'est plus connecté à {server!r}. Reconnecte ce serveur, "
            "puis réessaie.",
            "switched_off": "{name} est désactivé. Active-le dans Modules, puis réessaie.",
            "sign_in": "Tu dois te connecter (à nouveau) à {name}. Connecte-toi sur cette page, "
            "puis réessaie.",
            "server_unreachable": "palaia n'a pas pu joindre {name} : {reason}. Vérifie qu'il "
            "tourne et que son adresse est correcte, puis réessaie.",
            "key_missing": "{tool} ne donne rien sans clé d'accès. Saisis la clé, puis réessaie.",
            "cannot_take": "palaia ne peut pas reprendre ce que contient {name} ({reason}) et a "
            "préféré ne rien importer plutôt qu'une partie. Importe plutôt ses fichiers d'export.",
            "bm_too_old": "Le basic-memory derrière {name} est trop ancien pour être lu "
            "directement. Mets basic-memory à jour ou importe un .zip de son dossier.",
            "bm_kept_adding": "De nouvelles notes n'ont pas cessé d'arriver dans {name} pendant "
            "la lecture, palaia a donc préféré ne rien importer plutôt qu'une partie. Attends que "
            "ce soit terminé, puis réessaie.",
            "no_notes": "Il n'y a pas de notes dans {name}.",
            "no_projects": "Il n'y a pas de projets dans {name}.",
            "bm_none_returned": "{name} a listé des notes mais n'en a donné aucune. Vérifie que "
            "ton accès permet la lecture, puis réessaie.",
            "bm_note_failed": "{name} a répondu par une erreur quand palaia a lu la note {path} : "
            "{reason}. Rien n'a été importé. Vérifie à nouveau plus tard ou "
            "importe un .zip du dossier de basic-memory.",
            "bm_unreadable": "palaia n'a pas pu lire entièrement {what} de {name} et a préféré ne "
            "rien importer plutôt qu'une partie. Cette version de basic-memory répond peut-être "
            "autrement que palaia ne l'attend : importe plutôt un .zip de son dossier.",
            "bm_its_projects": "la liste des projets",
            "bm_its_folder": "le dossier /{folder}",
            "bm_its_note": "la note {path}",
            "facts_unreadable": "palaia n'a pas pu lire entièrement les faits de {name} et a "
            "préféré ne rien importer plutôt qu'une partie. Mets MemPalace à jour ou laisse ton "
            "app d'IA apporter les faits.",
            "no_facts": "Il n'y a pas de faits dans {name}.",
            "service_unreachable": "palaia n'a pas pu joindre {name} ({reason}). Rien n'a été "
            "importé. Vérifie l'adresse et que le service tourne, puis réessaie.",
            "answer_too_big": "{name} a envoyé plus que ce que palaia accepte en une réponse "
            "({mb} Mo). Importe plutôt ses fichiers d'export.",
            "moved": "{name} a déménagé et redirige palaia vers {address} ({status}). palaia ne "
            "suit pas la redirection, pour que ta clé n'aille qu'à une adresse que tu as saisie. "
            "Rien n'a été importé. Si tu fais confiance à la nouvelle adresse, démarre un nouvel "
            "import et saisis-la.",
            "moved_elsewhere": "{name} a déménagé et redirige palaia vers un autre chemin sur "
            "{address} ({status}). palaia ne suit pas la redirection, pour que ta clé n'aille "
            "qu'à une adresse que tu as saisie. Rien n'a été importé. Si tu fais confiance à "
            "cette destination, cherche la nouvelle adresse, démarre un nouvel import et "
            "saisis-la.",
            "sent_on": "{name} redirige palaia vers {address} ({status}) au lieu de répondre, "
            "comme le fait une page de connexion ou un autre site web. Rien n'a été importé. "
            "Saisis l'adresse de l'API de l'outil dans un nouvel import.",
            "key_refused": "{name} a refusé la clé d'accès ({status}). Vérifie que la clé est "
            "complète, toujours valable et autorisée à tout lire, puis réessaie.",
            "not_found": "{name} ne connaît pas ce que palaia a demandé (404). Vérifie que "
            "l'adresse est bien celle de l'outil choisi et que l'outil est à jour.",
            "too_many_requests": "{name} n'accepte plus de requêtes pour le moment (429). Rien "
            "n'a été importé. Réessaie plus tard.",
            "service_error": "{name} a répondu par une erreur ({status}). Rien n'a été importé. "
            "Réessaie plus tard ou importe plutôt son fichier d'export.",
            "unexpected": "{name} a répondu autrement que palaia ne l'attend, palaia a donc "
            "préféré ne rien importer plutôt qu'une partie. Vérifie que l'adresse est bien celle "
            "de l'outil choisi ou importe plutôt son fichier d'export.",
            "no_web_address": "Ce n'est pas une adresse web. Saisis-en une qui commence par "
            "https:// ou http://.",
            "address_with_login": "Retire le nom d'utilisateur et le mot de passe de l'adresse et "
            "saisis la clé dans son champ.",
            "key_unusable": "La clé d'accès contient des caractères qu'aucune clé ne contient. "
            "Copie-la à nouveau, saisis-la, puis réessaie.",
            "nothing": "Il n'y a rien à importer dans {name}.",
            "package_damaged": "{name} a envoyé un paquet endommagé, palaia a donc préféré ne "
            "rien importer plutôt qu'une partie. Réessaie. Si cela se reproduit, {export}, puis "
            "importe ce fichier ici.",
            "package_too_large": "{name} a envoyé un paquet trop volumineux pour être lu "
            "directement ({files} fichiers, {mb} Mo une fois décompressé), palaia a donc préféré "
            "ne rien importer plutôt qu'une partie. Réessaie. Si cela se reproduit, {export}, "
            "puis importe ce fichier ici.",
            "export_command": "lance 'ov export {uri} memories.ovpack' là où OpenViking tourne",
            "export_these": "exporte ces souvenirs avec 'ov export' là où OpenViking tourne",
            "no_roam_graph": "Ce n'est pas l'adresse d'un graphe Roam. Ouvre le graphe dans le "
            "navigateur et copie son adresse (https://roamresearch.com/#/app/ et le nom du "
            "graphe).",
        },
        "it": {
            "connection_failed": "La connessione a {name} si è interrotta mentre palaia leggeva "
            "({reason}). Non è stato importato nulla. Controlla che il servizio sia in "
            "esecuzione e riprova.",
            "no_reader": "palaia non può leggere {source!r} direttamente da un servizio in "
            "esecuzione. Importa invece il suo file di esportazione.",
            "tools_missing": "{name} non offre ciò che serve a palaia per leggerlo ({missing}). "
            "Controlla che l'indirizzo sia dello strumento che hai scelto e che lo strumento sia "
            "aggiornato.",
            "repeats": "{name} restituisce di nuovo le stesse voci invece delle successive, "
            "quindi palaia non può leggere fino in fondo e ha preferito non importare nulla "
            "piuttosto che solo una parte. Aggiorna lo strumento e riprova.",
            "kept_changing": "{name} ha continuato a cambiare durante la lettura, quindi palaia "
            "ha preferito non importare nulla piuttosto che solo una parte. Riprova quando non "
            "vi si sta scrivendo nulla.",
            "too_few": "{name} conta {total} voci ma ne ha date a palaia solo {read}, quindi "
            "palaia ha preferito non importare nulla piuttosto che solo una parte. Se nel "
            "frattempo lì è stato eliminato qualcosa, riprova.",
            "not_connected": "palaia non è più collegato a {server!r}. Collega di nuovo il server "
            "e riprova.",
            "switched_off": "{name} è spento. Accendilo in Componenti aggiuntivi e riprova.",
            "sign_in": "Devi accedere (di nuovo) a {name}. Accedi in questa pagina e riprova.",
            "server_unreachable": "palaia non è riuscito a raggiungere {name}: {reason}. "
            "Controlla che sia in esecuzione e che il suo indirizzo sia giusto, poi riprova.",
            "key_missing": "{tool} non fornisce nulla senza una chiave di accesso. Inserisci la "
            "chiave e riprova.",
            "cannot_take": "palaia non può importare ciò che contiene {name} ({reason}), quindi "
            "ha preferito non importare nulla piuttosto che solo una parte. Importa invece i suoi "
            "file di esportazione.",
            "bm_too_old": "Il basic-memory dietro {name} è troppo vecchio per essere letto "
            "direttamente. Aggiorna basic-memory o importa uno .zip della sua cartella.",
            "bm_kept_adding": "In {name} hanno continuato ad arrivare note nuove durante la "
            "lettura, quindi palaia ha preferito non importare nulla piuttosto che solo una "
            "parte. Aspetta che abbia finito e riprova.",
            "no_notes": "Non ci sono note in {name}.",
            "no_projects": "Non ci sono progetti in {name}.",
            "bm_none_returned": "{name} ha elencato delle note ma non ne ha restituita nessuna. "
            "Controlla che il tuo accesso permetta la lettura e riprova.",
            "bm_note_failed": "{name} ha risposto con un errore quando palaia ha letto la nota "
            "{path}: {reason}. Non è stato importato nulla. Controlla di nuovo più "
            "tardi oppure importa uno .zip della cartella di basic-memory.",
            "bm_unreadable": "palaia non è riuscito a leggere per intero {what} di {name}, quindi "
            "ha preferito non importare nulla piuttosto che solo una parte. Forse questa versione "
            "di basic-memory risponde in modo diverso da come palaia si aspetta: importa invece "
            "uno .zip della sua cartella.",
            "bm_its_projects": "l'elenco dei progetti",
            "bm_its_folder": "la cartella /{folder}",
            "bm_its_note": "la nota {path}",
            "facts_unreadable": "palaia non è riuscito a leggere per intero i fatti di {name}, "
            "quindi ha preferito non importare nulla piuttosto che solo una parte. Aggiorna "
            "MemPalace o lascia che la tua app di AI porti qui i fatti.",
            "no_facts": "Non ci sono fatti in {name}.",
            "service_unreachable": "palaia non è riuscito a raggiungere {name} ({reason}). Non è "
            "stato importato nulla. Controlla l'indirizzo e che il servizio sia in esecuzione, "
            "poi riprova.",
            "answer_too_big": "{name} ha inviato più di quanto palaia accetta in una risposta "
            "({mb} MB). Importa invece i suoi file di esportazione.",
            "moved": "{name} si è trasferito e reindirizza palaia a {address} ({status}). palaia "
            "non segue il reindirizzamento, così la tua chiave arriva solo a un indirizzo che hai "
            "inserito tu. Non è stato importato nulla. Se ti fidi del nuovo indirizzo, avvia una "
            "nuova importazione e inseriscilo.",
            "moved_elsewhere": "{name} si è trasferito e reindirizza palaia a un altro percorso "
            "su {address} ({status}). palaia non segue il reindirizzamento, così la tua chiave "
            "arriva solo a un indirizzo che hai inserito tu. Non è stato importato nulla. Se ti "
            "fidi di quella destinazione, cerca il nuovo indirizzo, avvia una nuova importazione "
            "e inseriscilo.",
            "sent_on": "{name} reindirizza palaia a {address} ({status}) invece di rispondere, "
            "come fa una pagina di accesso o un altro sito web. Non è stato importato nulla. "
            "Inserisci l'indirizzo dell'API dello strumento in una nuova importazione.",
            "key_refused": "{name} ha rifiutato la chiave di accesso ({status}). Controlla che la "
            "chiave sia completa, ancora valida e autorizzata a leggere tutto, poi riprova.",
            "not_found": "{name} non conosce ciò che palaia ha chiesto (404). Controlla che "
            "l'indirizzo sia dello strumento che hai scelto e che lo strumento sia aggiornato.",
            "too_many_requests": "{name} al momento non accetta altre richieste (429). Non è "
            "stato importato nulla. Riprova più tardi.",
            "service_error": "{name} ha risposto con un errore ({status}). Non è stato importato "
            "nulla. Riprova più tardi o importa invece il suo file di esportazione.",
            "unexpected": "{name} ha risposto in modo diverso da come palaia si aspetta, quindi "
            "palaia ha preferito non importare nulla piuttosto che solo una parte. Controlla che "
            "l'indirizzo sia dello strumento che hai scelto o importa invece il suo file di "
            "esportazione.",
            "no_web_address": "Questo non è un indirizzo web. Inseriscine uno che inizi con "
            "https:// o http://.",
            "address_with_login": "Togli il nome utente e la password dall'indirizzo e inserisci "
            "la chiave nel suo campo.",
            "key_unusable": "La chiave di accesso contiene caratteri che nessuna chiave ha. "
            "Copiala di nuovo, inseriscila, poi riprova.",
            "nothing": "Non c'è nulla da importare in {name}.",
            "package_damaged": "{name} ha inviato un pacchetto danneggiato, quindi palaia ha "
            "preferito non importare nulla piuttosto che solo una parte. Riprova. Se succede di "
            "nuovo, {export} e importa qui quel file.",
            "package_too_large": "{name} ha inviato un pacchetto troppo grande per essere letto "
            "direttamente ({files} file, {mb} MB una volta decompresso), quindi palaia ha "
            "preferito non importare nulla piuttosto che solo una parte. Riprova. Se succede di "
            "nuovo, {export} e importa qui quel file.",
            "export_command": "esegui 'ov export {uri} memories.ovpack' dove è in esecuzione "
            "OpenViking",
            "export_these": "esporta questi ricordi con 'ov export' dove è in esecuzione "
            "OpenViking",
            "no_roam_graph": "Questo non è l'indirizzo di un grafo di Roam. Apri il grafo nel "
            "browser e copia il suo indirizzo (https://roamresearch.com/#/app/ e il nome del "
            "grafo).",
        },
    },
)

__all__ = ["LIVE_MESSAGES"]
