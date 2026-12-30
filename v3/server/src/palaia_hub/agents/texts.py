"""What palaia agents say to a person, in every hub language (issue 718).

The agent service's errors and an agent's summary follow the request's
``Accept-Language`` (:mod:`palaia_hub.i18n`): the dashboard shows them in its
own language. The same texts reach an AI app in English, because an MCP call
carries no ``Accept-Language``; a run's journal keeps the English it was
written in.
"""

from __future__ import annotations

from ..i18n import define_messages

_EN = {
    # ------------------------------------------------------------ errors
    "no_agent": "there is no agent {name!r}.",
    "no_agent_known": "there is no agent {name!r} (agents: {known}).",
    "dry_run_timeout": "the dry run did not finish in time; its outcome is in the agent's runs.",
    "exists": "an agent named {name!r} already exists. Fix: update it instead.",
    "own_profile": (
        "a tool set of your own is already called {path!r}, which is the tool set an agent "
        "named {name!r} would use. Fix: choose another name for the agent, or rename that "
        "tool set."
    ),
    "no_memory": (
        "there is no memory {memory!r}. Fix: create it first (palaia_memory_create, or "
        "Memories in the dashboard) or name an existing one."
    ),
    "unknown_addon": (
        "{addons} is not an installed add-on or connected server. Fix: install it first "
        "(palaia_addon_install), or check palaia_tools_available."
    ),
    "mount_failed": "could not set up the agent's tools: {error}",
    "profile_gone": (
        "its tool set {path!r} is not set up as the agent's. Fix: save the agent again, "
        "or restart palaia."
    ),
    "no_messenger": "this palaia has no messenger, so an agent cannot get a handle there.",
    "handle_failed": "could not give the agent its messenger handle {handle}: {error}",
    "step_data": (
        "could not remove the data of the agent's script steps: {error}. Nothing was "
        "deleted; try again once the add-on supervisor runs."
    ),
    "busy_dry_run": "agent {name!r} is running right now. Try the dry run again soon.",
    "no_supervisor": (
        "script steps run in the add-on supervisor's sandbox, and this palaia has none. "
        "Fix: install palaia with its current installer (it starts the supervisor), or "
        "remove the script steps."
    ),
    "pin_failed": "could not pin the image {image!r} of step {step!r}: {error}",
    "endpoint": (
        "the agent would send the {label} key stored in palaia to {actual}, but that key "
        "belongs to {expected}. Fix: leave model.api.base_url out, or set this endpoint for "
        "{label} in Settings › Model first."
    ),
    "endpoint_unset": "no endpoint yet (set one in Settings › Model)",
    "no_address": "no address",
    "turns": (
        "the AI tool {tool} cannot be held to limits.max_turns, so an agent that sets it "
        "does not run on it. Fix: leave limits.max_turns out (the run time still bounds "
        "every run), or choose Claude Code, Grok or an API key."
    ),
    "cron_empty": "the {field} field has an empty list entry.",
    "cron_step": "the {field} field has a bad step {part!r}.",
    "cron_range": "the {field} field has a bad range {part!r}.",
    "cron_number": "the {field} field has {part!r}, which is not a number.",
    "cron_bounds": "the {field} field must stay within {low}-{high} (got {part!r}).",
    "cron_shape": (
        "{expression!r} is not a schedule: it needs five fields (minute hour day-of-month "
        "month day-of-week), e.g. '0 7 * * *' for every day at 7:00, or one of @hourly, "
        "@daily, @weekly, @monthly."
    ),
    "timezone": (
        "{zone!r} is not a time zone palaia knows. Fix: use an IANA name such as "
        "'Europe/Berlin', or leave it empty for the server's own time zone."
    ),
    "bad_name": (
        "{name!r} cannot be an agent's name: use 1-32 lowercase letters, digits or '-', "
        "starting with a letter or digit (for example 'tender-watch')."
    ),
    "every_chat": "name one chat (its numeric id or @name), not every chat.",
    "event_needed": "an event trigger needs an event name.",
    "loop_event": (
        "an agent cannot run on {event!r}: agents never run on agent.* events (that would "
        "chain runs) or on the dashboard heartbeat."
    ),
    "model_none": (
        "an agent's model is an AI tool or an API provider; leave it empty to use the model "
        "chosen in Settings › Model."
    ),
    "reports_needs_telegram": (
        "reports_to names Telegram chats, but the agent has no Telegram tools. Fix: set "
        "tools.telegram to true, or remove the chats."
    ),
    "step_names": "script steps need different names.",
    "script_only_steps": (
        'a script-only agent needs at least one script step. Fix: add one, or set mode to "model".'
    ),
    "script_only_model": (
        'a script-only agent runs no model. Fix: leave model out, or set mode to "model".'
    ),
    "yaml_parse": "{path}: could not parse YAML ({error}). Fix: correct the syntax.",
    "yaml_list": "{path}: expected an 'agents:' list.",
    "yaml_invalid": "{path}: agent #{index} is invalid ({problems}). Fix: correct or remove it.",
    # ----------------------------------------------------------- summary
    "sum_head": "Agent “{name}”: {purpose}",
    "sum_model_settings": "Model: the one chosen in Settings › Model.",
    "sum_model_script_only": (
        "Model: none. Its script steps are the whole run; the last one's output goes to its runs "
        "journal."
    ),
    "sum_model_tool": (
        "Model: the AI tool {tool} on the palaia server (runs count against that "
        "subscription's own limits)."
    ),
    "sum_model_api": (
        "Model: the {provider} API at {host} with the stored key, at most ${budget} a month "
        "for this agent."
    ),
    "sum_server_tz": "the server's time zone",
    "sum_on_schedule": "on the schedule {schedule} ({zone})",
    "sum_on_event": "when {event} happens",
    "sum_on_event_if": "when {event} happens with {condition}",
    "sum_on_telegram": "when someone writes in Telegram chat {bot}/{chat}",
    "sum_on_messenger": "when someone writes to its messenger handle {handle}",
    "sum_on_manual": "when you start it (dashboard or palaia_agent_run)",
    "sum_runs": "Runs: {when}.",
    "sum_off": "It is switched off: nothing starts it until it is switched on.",
    "sum_memory": "the memory {memory!r} (it can read and change all of it)",
    "sum_no_memory": "no memory (it forgets everything between runs)",
    "sum_stash": "the stash",
    "sum_messenger": "the messenger (handle {handle})",
    "sum_addon": "the add-on {key!r}",
    "sum_tools": "Tools: {tools}. Nothing else; it can never manage palaia.",
    "sum_net_on": "with internet access",
    "sum_net_off": "without network",
    "sum_step": (
        "Script step {step!r}: Python in a sandboxed container ({image}), {network}, at most "
        "{seconds}s; its output goes to the model."
    ),
    "sum_speak_chat": "Telegram chat {bot}/{chat}",
    "sum_speak_asking": "the Telegram chat that wrote to it (answers)",
    "sum_speak_messenger": "who wrote to {handle} in the messenger (answers)",
    "sum_speak_dashboard": "the dashboard's notifications (failures)",
    "sum_nowhere": "nowhere",
    "sum_speaks": "Speaks up in: {where}; at most {count} messages a day on its own.",
    "sum_turns": "{turns} model turns per run",
    "sum_turns_default": (
        "{turns} model turns per run where the model allows such a limit (Claude Code, Grok, "
        "an API key; otherwise only the run time)"
    ),
    "sum_limits": "Limits: {seconds}s per run, {runs} runs a day, {turns}.",
    "msg_name_one": (
        "Several agents share this chat and the message named none of them. Write {names} in the "
        "message to choose one."
    ),
    "chat_name_one": "Several agents share this chat. Name one in your message: {names}",
    "msg_no_agent": (
        "The agent {name} does not exist any more. Choose another recipient in the rule."
    ),
    "being_deleted": "{name} is being deleted right now, so it starts no run.",
    "msg_stopped": "The agent {name} was stopped before it answered this message.",
    "chat_stopped": "{name} was stopped before it could answer. Please send your message again.",
    "msg_off": "The agent {name} is off. Switch it on under Agents.",
    "chat_off": "{name} is switched off right now.",
    "msg_full": "The agent {name} has too many runs waiting.",
    "chat_full": "{name} is too busy right now. Please try again later.",
    "msg_limit": (
        "The agent {name} reached its limit of {count} runs for today. Chat messages count too. "
        "Give it a higher limit, or wait until tomorrow."
    ),
    "chat_limit": "{name} has done all its runs for today. Please try again tomorrow.",
    "skip_title": "Agent {name} skipped a run",
    "in_use": "The agent {name} is still used by: {users}. Change or remove those first.",
    "no_model": (
        "no model is chosen, so {name} cannot run. Fix: choose one under Settings › Model, then "
        "run it again."
    ),
    "sum_model_missing": (
        "Model: none is chosen yet, so it cannot run. Choose one under Settings › Model."
    ),
}

_DE = {
    "no_agent": "Es gibt keinen Agenten {name!r}.",
    "no_agent_known": "Es gibt keinen Agenten {name!r} (Agenten: {known}).",
    "dry_run_timeout": (
        "Der Probelauf ist nicht rechtzeitig fertig geworden; sein Ergebnis steht in den "
        "Läufen des Agenten."
    ),
    "exists": "Ein Agent namens {name!r} existiert schon. Lösung: Ändere ihn stattdessen.",
    "own_profile": (
        "Ein eigenes Tool-Set heißt schon {path!r}; das ist das Tool-Set, das ein Agent namens "
        "{name!r} nutzen würde. Lösung: Wähle einen anderen Namen für den Agenten oder "
        "benenne das Tool-Set um."
    ),
    "no_memory": (
        "Es gibt kein Gedächtnis {memory!r}. Lösung: Leg es zuerst an (palaia_memory_create "
        "oder Gedächtnisse im Dashboard) oder nenne ein vorhandenes."
    ),
    "unknown_addon": (
        "{addons} ist kein installiertes Add-on und kein verbundener Server. Lösung: "
        "Installiere es zuerst (palaia_addon_install) oder sieh in palaia_tools_available nach."
    ),
    "mount_failed": "Die Tools des Agenten konnten nicht eingerichtet werden: {error}",
    "profile_gone": (
        "Sein Tool-Set {path!r} ist nicht als das des Agenten eingerichtet. Lösung: "
        "Speichere den Agenten erneut oder starte palaia neu."
    ),
    "no_messenger": "Dieses palaia hat keinen Messenger, also kann ein Agent dort kein "
    "Handle bekommen.",
    "handle_failed": "Der Agent konnte sein Messenger-Handle {handle} nicht bekommen: {error}",
    "step_data": (
        "Die Daten der Skript-Schritte des Agenten konnten nicht entfernt werden: {error}. "
        "Nichts wurde gelöscht; versuch es wieder, sobald der Add-on-Supervisor läuft."
    ),
    "busy_dry_run": "Agent {name!r} läuft gerade. Versuch den Probelauf gleich noch einmal.",
    "no_supervisor": (
        "Skript-Schritte laufen in der Sandbox des Add-on-Supervisors, und dieses palaia hat "
        "keinen. Lösung: Installiere palaia mit dem aktuellen Installer (er startet den "
        "Supervisor) oder entferne die Skript-Schritte."
    ),
    "pin_failed": (
        "Das Image {image!r} von Schritt {step!r} konnte nicht festgelegt werden: {error}"
    ),
    "endpoint": (
        "Der Agent würde den in palaia gespeicherten {label}-Schlüssel an {actual} schicken, "
        "aber der Schlüssel gehört zu {expected}. Lösung: Lass model.api.base_url weg oder "
        "stell diese Adresse für {label} zuerst unter Einstellungen › Modell ein."
    ),
    "endpoint_unset": "noch keiner Adresse (stell eine unter Einstellungen › Modell ein)",
    "no_address": "keine Adresse",
    "turns": (
        "Das KI-Werkzeug {tool} kann limits.max_turns nicht einhalten, deshalb läuft ein "
        "Agent, der es setzt, nicht damit. Lösung: Lass limits.max_turns weg (die Laufzeit "
        "begrenzt jeden Lauf trotzdem) oder wähle Claude Code, Grok oder einen API-Schlüssel."
    ),
    "cron_empty": "Das Feld {field} hat einen leeren Listeneintrag.",
    "cron_step": "Das Feld {field} hat eine ungültige Schrittweite {part!r}.",
    "cron_range": "Das Feld {field} hat einen ungültigen Bereich {part!r}.",
    "cron_number": "Das Feld {field} enthält {part!r}, und das ist keine Zahl.",
    "cron_bounds": "Das Feld {field} muss zwischen {low}-{high} bleiben ({part!r} angegeben).",
    "cron_shape": (
        "{expression!r} ist kein Zeitplan: Er braucht fünf Felder (Minute Stunde Tag Monat "
        "Wochentag), z. B. '0 7 * * *' für jeden Tag um 7:00, oder eines von @hourly, "
        "@daily, @weekly, @monthly."
    ),
    "timezone": (
        "{zone!r} ist keine Zeitzone, die palaia kennt. Lösung: Nimm einen IANA-Namen wie "
        "'Europe/Berlin' oder lass das Feld leer für die Zeitzone des Servers."
    ),
    "bad_name": (
        "{name!r} kann nicht der Name eines Agenten sein: Nimm 1-32 Kleinbuchstaben, Ziffern "
        "oder '-', beginnend mit einem Buchstaben oder einer Ziffer (zum Beispiel "
        "'tender-watch')."
    ),
    "every_chat": "Nenne einen Chat (seine Nummer oder @name), nicht alle Chats.",
    "event_needed": "Ein Ereignis-Auslöser braucht den Namen eines Ereignisses.",
    "loop_event": (
        "Ein Agent kann nicht bei {event!r} laufen: Agenten laufen nie bei agent.*-Ereignissen "
        "(das würde Läufe verketten) oder beim Herzschlag des Dashboards."
    ),
    "model_none": (
        "Das Modell eines Agenten ist ein KI-Werkzeug oder ein API-Anbieter; lass es leer, um "
        "das Modell aus Einstellungen › Modell zu nutzen."
    ),
    "reports_needs_telegram": (
        "reports_to nennt Telegram-Chats, aber der Agent hat keine Telegram-Tools. "
        "Lösung: Setz tools.telegram auf true oder entferne die Chats."
    ),
    "step_names": "Skript-Schritte brauchen verschiedene Namen.",
    "script_only_steps": (
        "Ein Agent nur mit Skript braucht mindestens einen Skript-Schritt. Lösung: Füg einen hinzu "
        'oder setz mode auf "model".'
    ),
    "script_only_model": (
        "Ein Agent nur mit Skript nutzt kein Modell. Lösung: Lass model weg oder setz mode auf "
        '"model".'
    ),
    "yaml_parse": (
        "{path}: YAML konnte nicht gelesen werden ({error}). Lösung: Korrigiere die Syntax."
    ),
    "yaml_list": "{path}: Eine Liste 'agents:' wurde erwartet.",
    "yaml_invalid": (
        "{path}: Agent Nr. {index} ist ungültig ({problems}). Lösung: Korrigiere oder entferne ihn."
    ),
    "sum_head": "Agent „{name}“: {purpose}",
    "sum_model_settings": "Modell: das unter Einstellungen › Modell gewählte.",
    "sum_model_script_only": (
        "Modell: keins. Die Skript-Schritte sind der ganze Lauf; die Ausgabe des letzten steht in "
        "seinen Läufen."
    ),
    "sum_model_tool": (
        "Modell: das KI-Werkzeug {tool} auf dem palaia Server (Läufe zählen gegen die "
        "Grenzen dieses Tarifs)."
    ),
    "sum_model_api": (
        "Modell: die {provider}-API unter {host} mit dem gespeicherten Schlüssel, höchstens "
        "${budget} im Monat für diesen Agenten."
    ),
    "sum_server_tz": "Zeitzone des Servers",
    "sum_on_schedule": "nach dem Zeitplan {schedule} ({zone})",
    "sum_on_event": "wenn {event} eintritt",
    "sum_on_event_if": "wenn {event} eintritt mit {condition}",
    "sum_on_telegram": "wenn jemand im Telegram-Chat {bot}/{chat} schreibt",
    "sum_on_messenger": "wenn jemand seinem Messenger-Handle {handle} schreibt",
    "sum_on_manual": "wenn du ihn startest (Dashboard oder palaia_agent_run)",
    "sum_runs": "Läuft: {when}.",
    "sum_off": "Er ist ausgeschaltet: Nichts startet ihn, bis er eingeschaltet wird.",
    "sum_memory": "das Gedächtnis {memory!r} (er kann alles darin lesen und ändern)",
    "sum_no_memory": "kein Gedächtnis (er vergisst zwischen den Läufen alles)",
    "sum_stash": "den Notizblock",
    "sum_messenger": "den Messenger (Handle {handle})",
    "sum_addon": "das Add-on {key!r}",
    "sum_tools": "Tools: {tools}. Sonst nichts; palaia verwalten kann er nie.",
    "sum_net_on": "mit Internetzugang",
    "sum_net_off": "ohne Netzwerk",
    "sum_step": (
        "Skript-Schritt {step!r}: Python in einem abgeschotteten Container ({image}), "
        "{network}, höchstens {seconds} s; seine Ausgabe geht an das Modell."
    ),
    "sum_speak_chat": "Telegram-Chat {bot}/{chat}",
    "sum_speak_asking": "den Telegram-Chat, der ihm geschrieben hat (Antworten)",
    "sum_speak_messenger": "wer {handle} im Messenger geschrieben hat (Antworten)",
    "sum_speak_dashboard": "die Benachrichtigungen im Dashboard (Fehler)",
    "sum_nowhere": "nirgends",
    "sum_speaks": "Meldet sich in: {where}; höchstens {count} Nachrichten am Tag von sich aus.",
    "sum_turns": "{turns} Modell-Runden pro Lauf",
    "sum_turns_default": (
        "{turns} Modell-Runden pro Lauf, wo das Modell eine solche Grenze erlaubt (Claude "
        "Code, Grok, ein API-Schlüssel; sonst nur die Laufzeit)"
    ),
    "sum_limits": "Grenzen: {seconds} s pro Lauf, {runs} Läufe am Tag, {turns}.",
    "msg_name_one": (
        "Mehrere Agenten teilen sich diesen Chat, und die Nachricht nannte keinen von ihnen. "
        "Schreib {names} in die Nachricht, um einen auszuwählen."
    ),
    "chat_name_one": (
        "Mehrere Agenten teilen sich diesen Chat. Nenn einen in deiner Nachricht: {names}"
    ),
    "msg_no_agent": (
        "Den Agenten {name} gibt es nicht mehr. Wähl in der Regel einen anderen Empfänger."
    ),
    "being_deleted": "{name} wird gerade gelöscht und startet deshalb keinen Lauf.",
    "msg_stopped": "Der Agent {name} wurde angehalten, bevor er diese Nachricht beantwortet hat.",
    "chat_stopped": (
        "{name} wurde angehalten und konnte nicht antworten. "
        "Bitte schick deine Nachricht noch einmal."
    ),
    "msg_off": "Der Agent {name} ist aus. Schalte ihn unter Agenten ein.",
    "chat_off": "{name} ist gerade ausgeschaltet.",
    "msg_full": "Beim Agenten {name} warten schon zu viele Läufe.",
    "chat_full": "{name} hat gerade zu viel zu tun. Versuch es später noch einmal.",
    "msg_limit": (
        "Der Agent {name} hat seine Grenze von {count} Läufen für heute erreicht. "
        "Chat-Nachrichten zählen mit. Gib ihm eine höhere Grenze oder warte bis morgen."
    ),
    "chat_limit": "{name} hat alle Läufe für heute gemacht. Versuch es morgen noch einmal.",
    "skip_title": "Agent {name} hat einen Lauf übersprungen",
    "in_use": "Der Agent {name} wird noch genutzt von: {users}. Ändere oder entferne diese zuerst.",
    "no_model": (
        "Es ist kein Modell gewählt, deshalb kann {name} nicht laufen. Lösung: Wähle eins unter "
        "Einstellungen › Modell und starte ihn noch einmal."
    ),
    "sum_model_missing": (
        "Modell: Es ist noch keins gewählt, deshalb kann er nicht laufen. Wähle eins unter "
        "Einstellungen › Modell."
    ),
}

_ES = {
    "no_agent": "No hay ningún agente {name!r}.",
    "no_agent_known": "No hay ningún agente {name!r} (agentes: {known}).",
    "dry_run_timeout": (
        "La prueba no terminó a tiempo; su resultado está en las ejecuciones del agente."
    ),
    "exists": "Ya existe un agente llamado {name!r}. Solución: modifícalo en su lugar.",
    "own_profile": (
        "Un conjunto de herramientas tuyo ya se llama {path!r}, que es el conjunto de "
        "herramientas que usaría un agente llamado {name!r}. Solución: elige otro nombre "
        "para el agente o cambia el nombre de ese conjunto de herramientas."
    ),
    "no_memory": (
        "No hay ninguna memoria {memory!r}. Solución: créala primero (palaia_memory_create, "
        "o Memorias en el panel) o indica una que exista."
    ),
    "unknown_addon": (
        "{addons} no es un complemento instalado ni un servidor conectado. Solución: "
        "instálalo primero (palaia_addon_install) o consulta palaia_tools_available."
    ),
    "mount_failed": "No se pudieron configurar las herramientas del agente: {error}",
    "profile_gone": (
        "su conjunto de herramientas {path!r} no está configurado como el del agente. "
        "Solución: guarda el agente de nuevo o reinicia palaia."
    ),
    "no_messenger": "Este palaia no tiene messenger, así que un agente no puede tener un "
    "handle allí.",
    "handle_failed": "No se pudo dar al agente su handle del messenger {handle}: {error}",
    "step_data": (
        "No se pudieron eliminar los datos de los pasos de script del agente: {error}. No se "
        "eliminó nada; inténtalo de nuevo cuando el supervisor de complementos esté en marcha."
    ),
    "busy_dry_run": (
        "El agente {name!r} está en marcha ahora mismo. Repite la prueba en un momento."
    ),
    "no_supervisor": (
        "Los pasos de script se ejecutan en el entorno aislado del supervisor de "
        "complementos, y este palaia no tiene ninguno. Solución: instala palaia con su "
        "instalador actual (arranca el supervisor) o quita los pasos de script."
    ),
    "pin_failed": "No se pudo fijar la imagen {image!r} del paso {step!r}: {error}",
    "endpoint": (
        "El agente enviaría la clave de {label} guardada en palaia a {actual}, pero esa clave "
        "pertenece a {expected}. Solución: quita model.api.base_url o configura primero esa "
        "dirección para {label} en Ajustes › Modelo."
    ),
    "endpoint_unset": "ninguna dirección todavía (configura una en Ajustes › Modelo)",
    "no_address": "ninguna dirección",
    "turns": (
        "La herramienta de IA {tool} no puede respetar limits.max_turns, así que un agente "
        "que lo fija no se ejecuta con ella. Solución: quita limits.max_turns (el tiempo de "
        "ejecución sigue limitando cada ejecución) o elige Claude Code, Grok o una clave de API."
    ),
    "cron_empty": "El campo {field} tiene una entrada vacía en la lista.",
    "cron_step": "El campo {field} tiene un paso no válido {part!r}.",
    "cron_range": "El campo {field} tiene un rango no válido {part!r}.",
    "cron_number": "El campo {field} contiene {part!r}, que no es un número.",
    "cron_bounds": "El campo {field} debe quedar entre {low}-{high} (se indicó {part!r}).",
    "cron_shape": (
        "{expression!r} no es un horario: necesita cinco campos (minuto hora día mes día de "
        "la semana), p. ej. '0 7 * * *' para cada día a las 7:00, o uno de @hourly, @daily, "
        "@weekly, @monthly."
    ),
    "timezone": (
        "{zone!r} no es una zona horaria que palaia conozca. Solución: usa un nombre IANA "
        "como 'Europe/Berlin' o déjalo vacío para usar la zona horaria del servidor."
    ),
    "bad_name": (
        "{name!r} no puede ser el nombre de un agente: usa de 1 a 32 minúsculas, cifras o "
        "'-', empezando por una letra o una cifra (por ejemplo 'tender-watch')."
    ),
    "every_chat": "Indica un chat (su número o @name), no todos los chats.",
    "event_needed": "Un disparador de evento necesita el nombre de un evento.",
    "loop_event": (
        "Un agente no puede ejecutarse con {event!r}: los agentes nunca se ejecutan con "
        "eventos agent.* (encadenaría ejecuciones) ni con el latido del panel."
    ),
    "model_none": (
        "El modelo de un agente es una herramienta de IA o un proveedor de API; déjalo vacío "
        "para usar el modelo elegido en Ajustes › Modelo."
    ),
    "reports_needs_telegram": (
        "reports_to nombra chats de Telegram, pero el agente no tiene herramientas de "
        "Telegram. Solución: pon tools.telegram en true o quita los chats."
    ),
    "step_names": "Los pasos de script necesitan nombres distintos.",
    "script_only_steps": (
        "Un agente solo de script necesita al menos un paso de script. Solución: añade uno o pon "
        'mode en "model".'
    ),
    "script_only_model": (
        "Un agente solo de script no usa ningún modelo. Solución: quita model o pon mode en "
        '"model".'
    ),
    "yaml_parse": "{path}: no se pudo leer el YAML ({error}). Solución: corrige la sintaxis.",
    "yaml_list": "{path}: se esperaba una lista 'agents:'.",
    "yaml_invalid": (
        "{path}: el agente n.º {index} no es válido ({problems}). Solución: corrígelo o quítalo."
    ),
    "sum_head": "Agente «{name}»: {purpose}",
    "sum_model_settings": "Modelo: el elegido en Ajustes › Modelo.",
    "sum_model_script_only": (
        "Modelo: ninguno. Sus pasos de script son toda la ejecución; la salida del último queda en "
        "sus ejecuciones."
    ),
    "sum_model_tool": (
        "Modelo: la herramienta de IA {tool} en el servidor de palaia (las ejecuciones cuentan "
        "para los límites de esa suscripción)."
    ),
    "sum_model_api": (
        "Modelo: la API de {provider} en {host} con la clave guardada, como máximo ${budget} "
        "al mes para este agente."
    ),
    "sum_server_tz": "la zona horaria del servidor",
    "sum_on_schedule": "según el horario {schedule} ({zone})",
    "sum_on_event": "cuando ocurre {event}",
    "sum_on_event_if": "cuando ocurre {event} con {condition}",
    "sum_on_telegram": "cuando alguien escribe en el chat de Telegram {bot}/{chat}",
    "sum_on_messenger": "cuando alguien escribe a su handle del messenger {handle}",
    "sum_on_manual": "cuando lo inicias tú (panel o palaia_agent_run)",
    "sum_runs": "Se ejecuta: {when}.",
    "sum_off": "Está desactivado: nada lo inicia hasta que se active.",
    "sum_memory": "la memoria {memory!r} (puede leer y cambiar todo lo que contiene)",
    "sum_no_memory": "ninguna memoria (lo olvida todo entre ejecuciones)",
    "sum_stash": "el bloc de notas",
    "sum_messenger": "el messenger (handle {handle})",
    "sum_addon": "el complemento {key!r}",
    "sum_tools": "Herramientas: {tools}. Nada más; nunca puede administrar palaia.",
    "sum_net_on": "con acceso a internet",
    "sum_net_off": "sin red",
    "sum_step": (
        "Paso de script {step!r}: Python en un contenedor aislado ({image}), {network}, como "
        "máximo {seconds} s; su salida va al modelo."
    ),
    "sum_speak_chat": "chat de Telegram {bot}/{chat}",
    "sum_speak_asking": "el chat de Telegram que le escribió (respuestas)",
    "sum_speak_messenger": "quien escribió a {handle} en el messenger (respuestas)",
    "sum_speak_dashboard": "las notificaciones del panel (fallos)",
    "sum_nowhere": "en ningún sitio",
    "sum_speaks": "Habla en: {where}; como máximo {count} mensajes al día por su cuenta.",
    "sum_turns": "{turns} turnos del modelo por ejecución",
    "sum_turns_default": (
        "{turns} turnos del modelo por ejecución donde el modelo admite ese límite (Claude "
        "Code, Grok, una clave de API; si no, solo el tiempo de ejecución)"
    ),
    "sum_limits": "Límites: {seconds} s por ejecución, {runs} ejecuciones al día, {turns}.",
    "msg_name_one": (
        "Varios agentes comparten este chat y el mensaje no nombró a ninguno. Escribe {names} en "
        "el mensaje para elegir uno."
    ),
    "chat_name_one": "Varios agentes comparten este chat. Nombra a uno en tu mensaje: {names}",
    "msg_no_agent": "El agente {name} ya no existe. Elige otro destinatario en la regla.",
    "being_deleted": "{name} se está eliminando ahora mismo, así que no inicia ninguna ejecución.",
    "msg_stopped": "El agente {name} se detuvo antes de responder a este mensaje.",
    "chat_stopped": "{name} se detuvo antes de poder responder. Envía tu mensaje otra vez.",
    "msg_off": "El agente {name} está desactivado. Actívalo en Agentes.",
    "chat_off": "{name} está desactivado ahora mismo.",
    "msg_full": "El agente {name} tiene demasiadas ejecuciones en espera.",
    "chat_full": "{name} tiene demasiado trabajo ahora mismo. Inténtalo más tarde.",
    "msg_limit": (
        "El agente {name} ha llegado a su límite de {count} ejecuciones por hoy. Los mensajes "
        "del chat también cuentan. Dale un límite más alto o espera a mañana."
    ),
    "chat_limit": "{name} ya ha hecho todas sus ejecuciones de hoy. Inténtalo mañana.",
    "skip_title": "El agente {name} omitió una ejecución",
    "in_use": "El agente {name} todavía lo usan: {users}. Cámbialos o quítalos primero.",
    "no_model": (
        "No hay ningún modelo elegido, así que {name} no puede ejecutarse. Solución: elige uno "
        "en Ajustes › Modelo y vuelve a ejecutarlo."
    ),
    "sum_model_missing": (
        "Modelo: todavía no hay ninguno elegido, así que no puede ejecutarse. Elige uno en "
        "Ajustes › Modelo."
    ),
}

_FR = {
    "no_agent": "Il n'y a pas d'agent {name!r}.",
    "no_agent_known": "Il n'y a pas d'agent {name!r} (agents : {known}).",
    "dry_run_timeout": (
        "L'essai ne s'est pas terminé à temps ; son résultat est dans les exécutions de l'agent."
    ),
    "exists": "Un agent nommé {name!r} existe déjà. Solution : modifie-le plutôt.",
    "own_profile": (
        "Un de tes jeux d'outils s'appelle déjà {path!r}, le jeu d'outils qu'utiliserait un "
        "agent nommé {name!r}. Solution : choisis un autre nom pour l'agent, ou renomme ce "
        "jeu d'outils."
    ),
    "no_memory": (
        "Il n'y a pas de mémoire {memory!r}. Solution : crée-la d'abord (palaia_memory_create, "
        "ou Mémoires dans le tableau de bord) ou indiques-en une qui existe."
    ),
    "unknown_addon": (
        "{addons} n'est ni un module installé ni un serveur connecté. Solution : installe-le "
        "d'abord (palaia_addon_install), ou regarde palaia_tools_available."
    ),
    "mount_failed": "Impossible de configurer les outils de l'agent : {error}",
    "profile_gone": (
        "son jeu d'outils {path!r} n'est pas configuré comme celui de l'agent. Solution : "
        "enregistre de nouveau l'agent ou redémarre palaia."
    ),
    "no_messenger": "Ce palaia n'a pas de messagerie, un agent ne peut donc pas y avoir de handle.",
    "handle_failed": "Impossible de donner à l'agent son handle de messagerie {handle} : {error}",
    "step_data": (
        "Impossible de supprimer les données des étapes de script de l'agent : {error}. Rien "
        "n'a été supprimé ; réessaie quand le superviseur des modules tourne."
    ),
    "busy_dry_run": "L'agent {name!r} est en cours d'exécution. Relance l'essai dans un instant.",
    "no_supervisor": (
        "Les étapes de script tournent dans le bac à sable du superviseur des modules, et ce "
        "palaia n'en a pas. Solution : installe palaia avec son installateur actuel (il "
        "démarre le superviseur), ou retire les étapes de script."
    ),
    "pin_failed": "Impossible de fixer l'image {image!r} de l'étape {step!r} : {error}",
    "endpoint": (
        "L'agent enverrait la clé {label} enregistrée dans palaia à {actual}, mais cette clé "
        "appartient à {expected}. Solution : retire model.api.base_url, ou règle d'abord "
        "cette adresse pour {label} dans Réglages › Modèle."
    ),
    "endpoint_unset": "aucune adresse pour l'instant (règles-en une dans Réglages › Modèle)",
    "no_address": "aucune adresse",
    "turns": (
        "L'outil d'IA {tool} ne peut pas respecter limits.max_turns, donc un agent qui le "
        "fixe ne tourne pas avec lui. Solution : retire limits.max_turns (la durée limite "
        "quand même chaque exécution), ou choisis Claude Code, Grok ou une clé d'API."
    ),
    "cron_empty": "Le champ {field} a une entrée de liste vide.",
    "cron_step": "Le champ {field} a un pas invalide {part!r}.",
    "cron_range": "Le champ {field} a une plage invalide {part!r}.",
    "cron_number": "Le champ {field} contient {part!r}, qui n'est pas un nombre.",
    "cron_bounds": "Le champ {field} doit rester entre {low}-{high} ({part!r} indiqué).",
    "cron_shape": (
        "{expression!r} n'est pas un horaire : il faut cinq champs (minute heure jour mois "
        "jour de la semaine), par ex. '0 7 * * *' pour tous les jours à 7 h 00, ou l'un de "
        "@hourly, @daily, @weekly, @monthly."
    ),
    "timezone": (
        "{zone!r} n'est pas un fuseau horaire que palaia connaît. Solution : utilise un nom "
        "IANA comme 'Europe/Berlin', ou laisse vide pour le fuseau du serveur."
    ),
    "bad_name": (
        "{name!r} ne peut pas être le nom d'un agent : utilise 1 à 32 minuscules, chiffres "
        "ou '-', en commençant par une lettre ou un chiffre (par exemple 'tender-watch')."
    ),
    "every_chat": "Indique un chat (son numéro ou @name), pas tous les chats.",
    "event_needed": "Un déclencheur d'événement a besoin d'un nom d'événement.",
    "loop_event": (
        "Un agent ne peut pas tourner sur {event!r} : les agents ne tournent jamais sur les "
        "événements agent.* (cela enchaînerait les exécutions) ni sur le battement du "
        "tableau de bord."
    ),
    "model_none": (
        "Le modèle d'un agent est un outil d'IA ou un fournisseur d'API ; laisse-le vide pour "
        "utiliser le modèle choisi dans Réglages › Modèle."
    ),
    "reports_needs_telegram": (
        "reports_to nomme des chats Telegram, mais l'agent n'a pas d'outils Telegram. "
        "Solution : mets tools.telegram à true, ou retire les chats."
    ),
    "step_names": "Les étapes de script doivent avoir des noms différents.",
    "script_only_steps": (
        "Un agent uniquement script a besoin d'au moins une étape de script. Solution : "
        'ajoutes-en une ou mets mode sur "model".'
    ),
    "script_only_model": (
        "Un agent uniquement script n'utilise aucun modèle. Solution : retire model ou mets mode "
        'sur "model".'
    ),
    "yaml_parse": "{path} : impossible de lire le YAML ({error}). Solution : corrige la syntaxe.",
    "yaml_list": "{path} : une liste 'agents:' était attendue.",
    "yaml_invalid": (
        "{path} : l'agent n° {index} n'est pas valide ({problems}). Solution : corrige-le ou "
        "retire-le."
    ),
    "sum_head": "Agent « {name} » : {purpose}",
    "sum_model_settings": "Modèle : celui choisi dans Réglages › Modèle.",
    "sum_model_script_only": (
        "Modèle : aucun. Ses étapes de script sont toute l'exécution ; la sortie de la dernière va "
        "dans ses exécutions."
    ),
    "sum_model_tool": (
        "Modèle : l'outil d'IA {tool} sur le serveur palaia (les exécutions comptent dans les "
        "limites de ce forfait)."
    ),
    "sum_model_api": (
        "Modèle : l'API {provider} à {host} avec la clé enregistrée, au plus ${budget} par mois "
        "pour cet agent."
    ),
    "sum_server_tz": "le fuseau horaire du serveur",
    "sum_on_schedule": "selon l'horaire {schedule} ({zone})",
    "sum_on_event": "quand {event} se produit",
    "sum_on_event_if": "quand {event} se produit avec {condition}",
    "sum_on_telegram": "quand quelqu'un écrit dans le chat Telegram {bot}/{chat}",
    "sum_on_messenger": "quand quelqu'un écrit à son handle de messagerie {handle}",
    "sum_on_manual": "quand tu le lances (tableau de bord ou palaia_agent_run)",
    "sum_runs": "Exécutions : {when}.",
    "sum_off": "Il est désactivé : rien ne le lance tant qu'il n'est pas activé.",
    "sum_memory": "la mémoire {memory!r} (il peut tout y lire et tout y modifier)",
    "sum_no_memory": "aucune mémoire (il oublie tout entre les exécutions)",
    "sum_stash": "le stash",
    "sum_messenger": "la messagerie (handle {handle})",
    "sum_addon": "le module {key!r}",
    "sum_tools": "Outils : {tools}. Rien d'autre ; il ne peut jamais gérer palaia.",
    "sum_net_on": "avec accès à internet",
    "sum_net_off": "sans réseau",
    "sum_step": (
        "Étape de script {step!r} : du Python dans un conteneur isolé ({image}), {network}, "
        "au plus {seconds} s ; sa sortie va au modèle."
    ),
    "sum_speak_chat": "chat Telegram {bot}/{chat}",
    "sum_speak_asking": "le chat Telegram qui lui a écrit (réponses)",
    "sum_speak_messenger": "qui a écrit à {handle} dans la messagerie (réponses)",
    "sum_speak_dashboard": "les notifications du tableau de bord (échecs)",
    "sum_nowhere": "nulle part",
    "sum_speaks": "S'exprime dans : {where} ; au plus {count} messages par jour de lui-même.",
    "sum_turns": "{turns} tours de modèle par exécution",
    "sum_turns_default": (
        "{turns} tours de modèle par exécution là où le modèle permet une telle limite "
        "(Claude Code, Grok, une clé d'API ; sinon seulement la durée)"
    ),
    "sum_limits": "Limites : {seconds} s par exécution, {runs} exécutions par jour, {turns}.",
    "msg_name_one": (
        "Plusieurs agents partagent ce chat et le message n'en nommait aucun. Écris {names} dans "
        "le message pour en choisir un."
    ),
    "chat_name_one": "Plusieurs agents partagent ce chat. Nommes-en un dans ton message : {names}",
    "msg_no_agent": "L'agent {name} n'existe plus. Choisis un autre destinataire dans la règle.",
    "being_deleted": "{name} est en cours de suppression et ne lance donc aucune exécution.",
    "msg_stopped": "L'agent {name} a été arrêté avant de répondre à ce message.",
    "chat_stopped": (
        "{name} a été arrêté avant de pouvoir répondre. Renvoie ton message, s'il te plaît."
    ),
    "msg_off": "L'agent {name} est désactivé. Active-le sous Agents.",
    "chat_off": "{name} est désactivé en ce moment.",
    "msg_full": "L'agent {name} a trop d'exécutions en attente.",
    "chat_full": "{name} a trop à faire en ce moment. Réessaie plus tard.",
    "msg_limit": (
        "L'agent {name} a atteint sa limite de {count} exécutions pour aujourd'hui. Les messages "
        "du chat comptent aussi. Donne-lui une limite plus haute, ou attends demain."
    ),
    "chat_limit": "{name} a fait toutes ses exécutions pour aujourd'hui. Réessaie demain.",
    "skip_title": "L'agent {name} a sauté une exécution",
    "in_use": "L'agent {name} est encore utilisé par : {users}. Modifie-les ou retire-les d'abord.",
    "no_model": (
        "Aucun modèle n'est choisi, donc {name} ne peut pas s'exécuter. Solution : choisis-en un "
        "dans Réglages › Modèle, puis relance-le."
    ),
    "sum_model_missing": (
        "Modèle : aucun n'est encore choisi, il ne peut donc pas s'exécuter. Choisis-en un dans "
        "Réglages › Modèle."
    ),
}

_IT = {
    "no_agent": "Non c'è nessun agente {name!r}.",
    "no_agent_known": "Non c'è nessun agente {name!r} (agenti: {known}).",
    "dry_run_timeout": (
        "La prova non è finita in tempo; il suo esito è nelle esecuzioni dell'agente."
    ),
    "exists": "Esiste già un agente di nome {name!r}. Soluzione: modificalo invece.",
    "own_profile": (
        "Un tuo set di strumenti si chiama già {path!r}, cioè il set di strumenti che "
        "userebbe un agente di nome {name!r}. Soluzione: scegli un altro nome per l'agente o "
        "rinomina quel set di strumenti."
    ),
    "no_memory": (
        "Non c'è nessuna memoria {memory!r}. Soluzione: creala prima (palaia_memory_create, o "
        "Memorie nella dashboard) o indicane una esistente."
    ),
    "unknown_addon": (
        "{addons} non è un componente aggiuntivo installato né un server collegato. "
        "Soluzione: installalo prima (palaia_addon_install) o controlla palaia_tools_available."
    ),
    "mount_failed": "Impossibile configurare gli strumenti dell'agente: {error}",
    "profile_gone": (
        "il suo set di strumenti {path!r} non è configurato come quello dell'agente. "
        "Soluzione: salva di nuovo l'agente o riavvia palaia."
    ),
    "no_messenger": "Questo palaia non ha un messenger, quindi un agente non può avervi un handle.",
    "handle_failed": "Impossibile dare all'agente il suo handle del messenger {handle}: {error}",
    "step_data": (
        "Impossibile rimuovere i dati dei passi di script dell'agente: {error}. Non è stato "
        "eliminato nulla; riprova quando il supervisore dei componenti è in funzione."
    ),
    "busy_dry_run": "L'agente {name!r} è in esecuzione proprio ora. Riprova la prova tra poco.",
    "no_supervisor": (
        "I passi di script girano nella sandbox del supervisore dei componenti, e questo "
        "palaia non ne ha uno. Soluzione: installa palaia con il suo installer attuale (avvia "
        "il supervisore) o togli i passi di script."
    ),
    "pin_failed": "Impossibile fissare l'immagine {image!r} del passo {step!r}: {error}",
    "endpoint": (
        "L'agente invierebbe la chiave {label} salvata in palaia a {actual}, ma quella chiave "
        "appartiene a {expected}. Soluzione: togli model.api.base_url o imposta prima questo "
        "indirizzo per {label} in Impostazioni › Modello."
    ),
    "endpoint_unset": "nessun indirizzo per ora (impostane uno in Impostazioni › Modello)",
    "no_address": "nessun indirizzo",
    "turns": (
        "Lo strumento di AI {tool} non può rispettare limits.max_turns, quindi un agente che "
        "lo imposta non gira con esso. Soluzione: togli limits.max_turns (la durata limita "
        "comunque ogni esecuzione) o scegli Claude Code, Grok o una chiave API."
    ),
    "cron_empty": "Il campo {field} ha una voce di elenco vuota.",
    "cron_step": "Il campo {field} ha un passo non valido {part!r}.",
    "cron_range": "Il campo {field} ha un intervallo non valido {part!r}.",
    "cron_number": "Il campo {field} contiene {part!r}, che non è un numero.",
    "cron_bounds": "Il campo {field} deve restare tra {low}-{high} (indicato {part!r}).",
    "cron_shape": (
        "{expression!r} non è un orario: servono cinque campi (minuto ora giorno mese giorno "
        "della settimana), ad es. '0 7 * * *' per ogni giorno alle 7:00, oppure uno di "
        "@hourly, @daily, @weekly, @monthly."
    ),
    "timezone": (
        "{zone!r} non è un fuso orario che palaia conosce. Soluzione: usa un nome IANA come "
        "'Europe/Berlin' o lascia vuoto per il fuso orario del server."
    ),
    "bad_name": (
        "{name!r} non può essere il nome di un agente: usa da 1 a 32 lettere minuscole, cifre "
        "o '-', iniziando con una lettera o una cifra (per esempio 'tender-watch')."
    ),
    "every_chat": "Indica una chat (il suo numero o @name), non tutte le chat.",
    "event_needed": "Un attivatore di evento ha bisogno del nome di un evento.",
    "loop_event": (
        "Un agente non può girare su {event!r}: gli agenti non girano mai sugli eventi "
        "agent.* (concatenerebbe le esecuzioni) né sul battito della dashboard."
    ),
    "model_none": (
        "Il modello di un agente è uno strumento di AI o un fornitore di API; lascialo vuoto "
        "per usare il modello scelto in Impostazioni › Modello."
    ),
    "reports_needs_telegram": (
        "reports_to nomina chat Telegram, ma l'agente non ha strumenti Telegram. Soluzione: "
        "imposta tools.telegram a true o togli le chat."
    ),
    "step_names": "I passi di script hanno bisogno di nomi diversi.",
    "script_only_steps": (
        "Un agente solo script ha bisogno di almeno un passo di script. Soluzione: aggiungine uno "
        'o imposta mode su "model".'
    ),
    "script_only_model": (
        "Un agente solo script non usa alcun modello. Soluzione: togli model o imposta mode su "
        '"model".'
    ),
    "yaml_parse": "{path}: impossibile leggere lo YAML ({error}). Soluzione: correggi la sintassi.",
    "yaml_list": "{path}: era atteso un elenco 'agents:'.",
    "yaml_invalid": (
        "{path}: l'agente n. {index} non è valido ({problems}). Soluzione: correggilo o toglilo."
    ),
    "sum_head": "Agente «{name}»: {purpose}",
    "sum_model_settings": "Modello: quello scelto in Impostazioni › Modello.",
    "sum_model_script_only": (
        "Modello: nessuno. I suoi passi di script sono tutta l'esecuzione; l'output dell'ultimo "
        "finisce nelle sue esecuzioni."
    ),
    "sum_model_tool": (
        "Modello: lo strumento di AI {tool} sul server palaia (le esecuzioni contano nei "
        "limiti di quel piano)."
    ),
    "sum_model_api": (
        "Modello: l'API {provider} su {host} con la chiave salvata, al massimo ${budget} al "
        "mese per questo agente."
    ),
    "sum_server_tz": "il fuso orario del server",
    "sum_on_schedule": "secondo l'orario {schedule} ({zone})",
    "sum_on_event": "quando avviene {event}",
    "sum_on_event_if": "quando avviene {event} con {condition}",
    "sum_on_telegram": "quando qualcuno scrive nella chat Telegram {bot}/{chat}",
    "sum_on_messenger": "quando qualcuno scrive al suo handle del messenger {handle}",
    "sum_on_manual": "quando lo avvii tu (dashboard o palaia_agent_run)",
    "sum_runs": "Esecuzioni: {when}.",
    "sum_off": "È disattivato: niente lo avvia finché non viene attivato.",
    "sum_memory": "la memoria {memory!r} (può leggere e modificare tutto)",
    "sum_no_memory": "nessuna memoria (dimentica tutto tra un'esecuzione e l'altra)",
    "sum_stash": "lo stash",
    "sum_messenger": "il messenger (handle {handle})",
    "sum_addon": "il componente aggiuntivo {key!r}",
    "sum_tools": "Strumenti: {tools}. Nient'altro; non può mai gestire palaia.",
    "sum_net_on": "con accesso a internet",
    "sum_net_off": "senza rete",
    "sum_step": (
        "Passo di script {step!r}: Python in un container isolato ({image}), {network}, al "
        "massimo {seconds} s; il suo output va al modello."
    ),
    "sum_speak_chat": "chat Telegram {bot}/{chat}",
    "sum_speak_asking": "la chat Telegram che gli ha scritto (risposte)",
    "sum_speak_messenger": "chi ha scritto a {handle} nel messenger (risposte)",
    "sum_speak_dashboard": "le notifiche della dashboard (errori)",
    "sum_nowhere": "da nessuna parte",
    "sum_speaks": (
        "Interviene in: {where}; al massimo {count} messaggi al giorno di sua iniziativa."
    ),
    "sum_turns": "{turns} turni del modello per esecuzione",
    "sum_turns_default": (
        "{turns} turni del modello per esecuzione dove il modello consente un tale limite "
        "(Claude Code, Grok, una chiave API; altrimenti solo la durata)"
    ),
    "sum_limits": "Limiti: {seconds} s per esecuzione, {runs} esecuzioni al giorno, {turns}.",
    "msg_name_one": (
        "Più agenti condividono questa chat e il messaggio non ne nominava nessuno. Scrivi "
        "{names} nel messaggio per sceglierne uno."
    ),
    "chat_name_one": "Più agenti condividono questa chat. Nominane uno nel tuo messaggio: {names}",
    "msg_no_agent": "L'agente {name} non esiste più. Scegli un altro destinatario nella regola.",
    "being_deleted": "{name} viene eliminato proprio ora, quindi non avvia nessuna esecuzione.",
    "msg_stopped": "L'agente {name} è stato fermato prima di rispondere a questo messaggio.",
    "chat_stopped": (
        "{name} è stato fermato prima di poter rispondere. Invia di nuovo il messaggio."
    ),
    "msg_off": "L'agente {name} è spento. Accendilo in Agenti.",
    "chat_off": "{name} è spento in questo momento.",
    "msg_full": "L'agente {name} ha troppe esecuzioni in attesa.",
    "chat_full": "{name} ha troppo da fare in questo momento. Riprova più tardi.",
    "msg_limit": (
        "L'agente {name} ha raggiunto il limite di {count} esecuzioni per oggi. Contano anche i "
        "messaggi della chat. Dagli un limite più alto, oppure aspetta domani."
    ),
    "chat_limit": "{name} ha fatto tutte le esecuzioni di oggi. Riprova domani.",
    "skip_title": "L'agente {name} ha saltato un'esecuzione",
    "in_use": "L'agente {name} è ancora usato da: {users}. Prima modificali o rimuovili.",
    "no_model": (
        "Non è scelto alcun modello, quindi {name} non può essere eseguito. Soluzione: scegline "
        "uno in Impostazioni › Modello, poi eseguilo di nuovo."
    ),
    "sum_model_missing": (
        "Modello: non ne è ancora scelto uno, quindi non può essere eseguito. Scegline uno in "
        "Impostazioni › Modello."
    ),
}

T = define_messages("agents", {"en": _EN, "de": _DE, "es": _ES, "fr": _FR, "it": _IT})

__all__ = ["T"]
