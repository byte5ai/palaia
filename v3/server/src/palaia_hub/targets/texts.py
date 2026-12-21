"""What a call to a target says about itself, in the owner's language.

These lines end up in an automation's delivery log, the Telegram panel's
recent list and the dashboard's test result. None of them ever quotes a
secret, a secret address or the forwarded content.
"""

from __future__ import annotations

from ..i18n import define_messages

T = define_messages(
    "targets_calls",
    {
        "en": {
            "missing_target": (
                "there is no target named {target!r}. Fix: create it, or pick another target."
            ),
            "missing_secret": (
                "target {target!r} names the secret {secret!r}, but palaia's secret store holds "
                "nothing under that name. Fix: store the value under that name in palaia's "
                "secrets."
            ),
            "invalid": (
                "target {target!r} is not valid as it is saved, so nothing was sent. Edit it "
                "and save it again: {problem}"
            ),
            "disabled": "target {target!r} is switched off, so nothing was sent.",
            "limit_target": (
                "target {target!r} already took {maximum} calls in the last hour, its limit, so "
                "this call was not made."
            ),
            "limit_rule": (
                "this rule already made {maximum} calls in the last hour, its limit, so this "
                "call was not made."
            ),
            "private": (
                "{host} is on a private network, so palaia did not call it. If the service "
                "really runs on your own network, allow that in the target's settings."
            ),
            "unreachable": "{host} could not be reached ({error}); nothing was sent.",
            "timeout": "{host} did not answer in time; the call may or may not have arrived.",
            "broken": "the connection to {host} broke off; the call may or may not have arrived.",
            "redirect": (
                "{host} answered with a redirect (HTTP {status}). palaia does not follow "
                "redirects with a credential. Fix: use the final address."
            ),
            "auth": (
                "{host} refused the credential (HTTP {status}). Fix: check the token or key "
                "stored for this target."
            ),
            "rate_limited": "{host} said there were too many requests (HTTP 429).",
            "status": "{host} answered HTTP {status}.",
            "bad_url": (
                "the address stored for this target is not a full http:// or https:// address."
            ),
            "bad_body": (
                "the body template did not produce valid JSON ({error}). Fix: check the "
                "template; put {{text}} inside quotes."
            ),
            "http_ok": "{host} accepted the call (HTTP {status}).",
            "routine_started": "the routine started a new session: {url}",
            "managed_sent": "sent to Managed Agents session {session}.",
            "managed_replied": "Managed Agents session {session} answered ({chars} characters).",
            "managed_no_reply": (
                "Managed Agents session {session} got the message but gave no answer within "
                "{seconds} seconds; it may still be working."
            ),
            "managed_stopped": (
                "Managed Agents session {session} stopped without an answer ({reason})."
            ),
            "chatgpt_queued": "the workspace agent queued the run{run}.",
            "duplicate": (
                "this message was handed to target {target!r} before, so it was not sent again."
            ),
            "managed_unclear": (
                "sent to Managed Agents session {session}, but its answer cannot be told apart "
                "from the answer to another message in that session, so it was not passed on."
            ),
            "unexpected": "the call failed unexpectedly ({error}); the hub log has details.",
        },
        "de": {
            "missing_target": (
                "Es gibt kein Ziel namens {target!r}. Lösung: Leg es an oder wähl ein anderes Ziel."
            ),
            "missing_secret": (
                "Das Ziel {target!r} nennt das Geheimnis {secret!r}, aber palaias "
                "Geheimnisspeicher hat nichts unter diesem Namen. Lösung: Speicher den Wert "
                "unter diesem Namen in palaias Geheimnissen."
            ),
            "invalid": (
                "Das Ziel {target!r} ist so, wie es gespeichert ist, nicht gültig, darum wurde "
                "nichts gesendet. Bearbeite es und speicher es erneut: {problem}"
            ),
            "disabled": "Das Ziel {target!r} ist ausgeschaltet, darum wurde nichts gesendet.",
            "limit_target": (
                "Das Ziel {target!r} hatte in der letzten Stunde schon {maximum} Aufrufe, seine "
                "Grenze, darum wurde dieser Aufruf nicht gemacht."
            ),
            "limit_rule": (
                "Diese Regel hat in der letzten Stunde schon {maximum} Aufrufe gemacht, ihre "
                "Grenze, darum wurde dieser Aufruf nicht gemacht."
            ),
            "private": (
                "{host} liegt in einem privaten Netz, darum hat palaia es nicht aufgerufen. "
                "Läuft der Dienst wirklich in deinem eigenen Netz, erlaub das in den "
                "Einstellungen des Ziels."
            ),
            "unreachable": "{host} war nicht erreichbar ({error}); nichts wurde gesendet.",
            "timeout": (
                "{host} hat nicht rechtzeitig geantwortet; der Aufruf ist vielleicht angekommen, "
                "vielleicht nicht."
            ),
            "broken": (
                "Die Verbindung zu {host} ist abgebrochen; der Aufruf ist vielleicht angekommen, "
                "vielleicht nicht."
            ),
            "redirect": (
                "{host} hat mit einer Weiterleitung geantwortet (HTTP {status}). palaia folgt "
                "Weiterleitungen mit Zugangsdaten nicht. Lösung: Nimm die endgültige Adresse."
            ),
            "auth": (
                "{host} hat die Zugangsdaten abgelehnt (HTTP {status}). Lösung: Prüf den Token "
                "oder Schlüssel, der für dieses Ziel gespeichert ist."
            ),
            "rate_limited": "{host} meldet zu viele Anfragen (HTTP 429).",
            "status": "{host} hat mit HTTP {status} geantwortet.",
            "bad_url": (
                "Die für dieses Ziel gespeicherte Adresse ist keine vollständige http://- oder "
                "https://-Adresse."
            ),
            "bad_body": (
                "Die Inhaltsvorlage ergab kein gültiges JSON ({error}). Lösung: Prüf die "
                "Vorlage; setz {{text}} in Anführungszeichen."
            ),
            "http_ok": "{host} hat den Aufruf angenommen (HTTP {status}).",
            "routine_started": "Die Routine hat eine neue Sitzung gestartet: {url}",
            "managed_sent": "An die Managed-Agents-Sitzung {session} gesendet.",
            "managed_replied": (
                "Die Managed-Agents-Sitzung {session} hat geantwortet ({chars} Zeichen)."
            ),
            "managed_no_reply": (
                "Die Managed-Agents-Sitzung {session} hat die Nachricht bekommen, aber binnen "
                "{seconds} Sekunden nicht geantwortet; vielleicht arbeitet sie noch."
            ),
            "managed_stopped": (
                "Die Managed-Agents-Sitzung {session} hat ohne Antwort aufgehört ({reason})."
            ),
            "chatgpt_queued": "Der Workspace-Agent hat den Lauf eingereiht{run}.",
            "duplicate": (
                "Diese Nachricht wurde dem Ziel {target!r} schon übergeben, darum wurde sie "
                "nicht noch einmal gesendet."
            ),
            "managed_unclear": (
                "An die Managed-Agents-Sitzung {session} gesendet. Ihre Antwort lässt sich aber "
                "nicht sicher von der Antwort auf eine andere Nachricht dieser Sitzung "
                "unterscheiden, darum wurde sie nicht weitergegeben."
            ),
            "unexpected": (
                "Der Aufruf ist unerwartet fehlgeschlagen ({error}); Einzelheiten stehen im "
                "Hub-Protokoll."
            ),
        },
        "es": {
            "missing_target": (
                "No hay ningún destino llamado {target!r}. Solución: créalo o elige otro destino."
            ),
            "missing_secret": (
                "El destino {target!r} nombra el secreto {secret!r}, pero el almacén de "
                "secretos de palaia no tiene nada con ese nombre. Solución: guarda el valor "
                "con ese nombre en los secretos de palaia."
            ),
            "invalid": (
                "El destino {target!r} no es válido tal como está guardado, así que no se envió "
                "nada. Edítalo y vuelve a guardarlo: {problem}"
            ),
            "disabled": "El destino {target!r} está apagado, así que no se envió nada.",
            "limit_target": (
                "El destino {target!r} ya recibió {maximum} llamadas en la última hora, su "
                "límite, así que esta llamada no se hizo."
            ),
            "limit_rule": (
                "Esta regla ya hizo {maximum} llamadas en la última hora, su límite, así que "
                "esta llamada no se hizo."
            ),
            "private": (
                "{host} está en una red privada, así que palaia no lo llamó. Si el servicio "
                "funciona de verdad en tu propia red, permítelo en los ajustes del destino."
            ),
            "unreachable": "No se pudo llegar a {host} ({error}); no se envió nada.",
            "timeout": "{host} no respondió a tiempo; la llamada puede haber llegado o no.",
            "broken": "La conexión con {host} se cortó; la llamada puede haber llegado o no.",
            "redirect": (
                "{host} respondió con una redirección (HTTP {status}). palaia no sigue "
                "redirecciones con credenciales. Solución: usa la dirección final."
            ),
            "auth": (
                "{host} rechazó la credencial (HTTP {status}). Solución: revisa el token o la "
                "clave guardados para este destino."
            ),
            "rate_limited": "{host} dijo que había demasiadas peticiones (HTTP 429).",
            "status": "{host} respondió HTTP {status}.",
            "bad_url": (
                "La dirección guardada para este destino no es una dirección completa http:// "
                "o https://."
            ),
            "bad_body": (
                "La plantilla del cuerpo no produjo JSON válido ({error}). Solución: revisa la "
                "plantilla; pon {{text}} entre comillas."
            ),
            "http_ok": "{host} aceptó la llamada (HTTP {status}).",
            "routine_started": "La rutina inició una sesión nueva: {url}",
            "managed_sent": "Enviado a la sesión de Managed Agents {session}.",
            "managed_replied": (
                "La sesión de Managed Agents {session} respondió ({chars} caracteres)."
            ),
            "managed_no_reply": (
                "La sesión de Managed Agents {session} recibió el mensaje pero no respondió en "
                "{seconds} segundos; puede que siga trabajando."
            ),
            "managed_stopped": (
                "La sesión de Managed Agents {session} se detuvo sin respuesta ({reason})."
            ),
            "chatgpt_queued": "El agente del espacio de trabajo puso la ejecución en cola{run}.",
            "duplicate": (
                "Este mensaje ya se entregó al destino {target!r}, así que no se envió de nuevo."
            ),
            "managed_unclear": (
                "Enviado a la sesión de Managed Agents {session}, pero su respuesta no se puede "
                "distinguir con seguridad de la respuesta a otro mensaje de esa sesión, así que "
                "no se reenvió."
            ),
            "unexpected": (
                "La llamada falló de forma inesperada ({error}); el registro del hub tiene los "
                "detalles."
            ),
        },
        "fr": {
            "missing_target": (
                "Il n'y a aucune cible nommée {target!r}. Solution : crée-la ou choisis une autre "
                "cible."
            ),
            "missing_secret": (
                "La cible {target!r} nomme le secret {secret!r}, mais le stock de secrets de "
                "palaia ne contient rien sous ce nom. Solution : enregistre la valeur sous ce "
                "nom dans les secrets de palaia."
            ),
            "invalid": (
                "La cible {target!r} n'est pas valide telle qu'elle est enregistrée, donc rien "
                "n'a été envoyé. Modifie-la et enregistre-la à nouveau : {problem}"
            ),
            "disabled": "La cible {target!r} est désactivée, donc rien n'a été envoyé.",
            "limit_target": (
                "La cible {target!r} a déjà reçu {maximum} appels dans la dernière heure, sa "
                "limite, donc cet appel n'a pas été fait."
            ),
            "limit_rule": (
                "Cette règle a déjà fait {maximum} appels dans la dernière heure, sa limite, "
                "donc cet appel n'a pas été fait."
            ),
            "private": (
                "{host} est sur un réseau privé, donc palaia ne l'a pas appelé. Si le service "
                "tourne vraiment sur ton propre réseau, autorise-le dans les réglages de la "
                "cible."
            ),
            "unreachable": "{host} n'a pas pu être joint ({error}) ; rien n'a été envoyé.",
            "timeout": (
                "{host} n'a pas répondu à temps ; l'appel est peut-être arrivé, peut-être pas."
            ),
            "broken": (
                "La connexion à {host} s'est coupée ; l'appel est peut-être arrivé, peut-être pas."
            ),
            "redirect": (
                "{host} a répondu par une redirection (HTTP {status}). palaia ne suit pas les "
                "redirections avec des identifiants. Solution : utilise l'adresse finale."
            ),
            "auth": (
                "{host} a refusé les identifiants (HTTP {status}). Solution : vérifie le jeton "
                "ou la clé enregistrés pour cette cible."
            ),
            "rate_limited": "{host} signale trop de requêtes (HTTP 429).",
            "status": "{host} a répondu HTTP {status}.",
            "bad_url": (
                "L'adresse enregistrée pour cette cible n'est pas une adresse complète http:// "
                "ou https://."
            ),
            "bad_body": (
                "Le modèle de contenu n'a pas donné de JSON valide ({error}). Solution : "
                "vérifie le modèle ; mets {{text}} entre guillemets."
            ),
            "http_ok": "{host} a accepté l'appel (HTTP {status}).",
            "routine_started": "La routine a démarré une nouvelle session : {url}",
            "managed_sent": "Envoyé à la session Managed Agents {session}.",
            "managed_replied": (
                "La session Managed Agents {session} a répondu ({chars} caractères)."
            ),
            "managed_no_reply": (
                "La session Managed Agents {session} a reçu le message mais n'a pas répondu "
                "en {seconds} secondes ; elle travaille peut-être encore."
            ),
            "managed_stopped": (
                "La session Managed Agents {session} s'est arrêtée sans réponse ({reason})."
            ),
            "chatgpt_queued": "L'agent de l'espace de travail a mis l'exécution en file{run}.",
            "duplicate": (
                "Ce message a déjà été remis à la cible {target!r}, donc il n'a pas été renvoyé."
            ),
            "managed_unclear": (
                "Envoyé à la session Managed Agents {session}, mais sa réponse ne se distingue "
                "pas avec certitude de la réponse à un autre message de cette session, donc "
                "elle n'a pas été transmise."
            ),
            "unexpected": (
                "L'appel a échoué de façon inattendue ({error}) ; le journal du hub a les détails."
            ),
        },
        "it": {
            "missing_target": (
                "Non esiste nessuna destinazione chiamata {target!r}. Soluzione: creala o "
                "scegline un'altra."
            ),
            "missing_secret": (
                "La destinazione {target!r} indica il segreto {secret!r}, ma l'archivio dei "
                "segreti di palaia non contiene nulla con quel nome. Soluzione: salva il valore "
                "con quel nome nei segreti di palaia."
            ),
            "invalid": (
                "La destinazione {target!r} non è valida così come è salvata, quindi non è stato "
                "inviato nulla. Modificala e salvala di nuovo: {problem}"
            ),
            "disabled": "La destinazione {target!r} è spenta, quindi non è stato inviato nulla.",
            "limit_target": (
                "La destinazione {target!r} ha già ricevuto {maximum} chiamate nell'ultima ora, "
                "il suo limite, quindi questa chiamata non è stata fatta."
            ),
            "limit_rule": (
                "Questa regola ha già fatto {maximum} chiamate nell'ultima ora, il suo limite, "
                "quindi questa chiamata non è stata fatta."
            ),
            "private": (
                "{host} si trova su una rete privata, quindi palaia non l'ha chiamato. Se il "
                "servizio gira davvero sulla tua rete, consentilo nelle impostazioni della "
                "destinazione."
            ),
            "unreachable": "{host} non è raggiungibile ({error}); non è stato inviato nulla.",
            "timeout": (
                "{host} non ha risposto in tempo; la chiamata potrebbe essere arrivata oppure no."
            ),
            "broken": (
                "La connessione con {host} si è interrotta; la chiamata potrebbe essere arrivata "
                "oppure no."
            ),
            "redirect": (
                "{host} ha risposto con un reindirizzamento (HTTP {status}). palaia non segue "
                "reindirizzamenti con credenziali. Soluzione: usa l'indirizzo finale."
            ),
            "auth": (
                "{host} ha rifiutato la credenziale (HTTP {status}). Soluzione: controlla il "
                "token o la chiave salvati per questa destinazione."
            ),
            "rate_limited": "{host} segnala troppe richieste (HTTP 429).",
            "status": "{host} ha risposto HTTP {status}.",
            "bad_url": (
                "L'indirizzo salvato per questa destinazione non è un indirizzo completo "
                "http:// o https://."
            ),
            "bad_body": (
                "Il modello del contenuto non ha prodotto JSON valido ({error}). Soluzione: "
                "controlla il modello; metti {{text}} tra virgolette."
            ),
            "http_ok": "{host} ha accettato la chiamata (HTTP {status}).",
            "routine_started": "La routine ha avviato una nuova sessione: {url}",
            "managed_sent": "Inviato alla sessione Managed Agents {session}.",
            "managed_replied": (
                "La sessione Managed Agents {session} ha risposto ({chars} caratteri)."
            ),
            "managed_no_reply": (
                "La sessione Managed Agents {session} ha ricevuto il messaggio ma non ha "
                "risposto entro {seconds} secondi; potrebbe essere ancora al lavoro."
            ),
            "managed_stopped": (
                "La sessione Managed Agents {session} si è fermata senza risposta ({reason})."
            ),
            "chatgpt_queued": "L'agente del workspace ha messo in coda l'esecuzione{run}.",
            "duplicate": (
                "Questo messaggio era già stato consegnato alla destinazione {target!r}, quindi "
                "non è stato inviato di nuovo."
            ),
            "managed_unclear": (
                "Inviato alla sessione Managed Agents {session}, ma la sua risposta non si "
                "distingue con certezza dalla risposta a un altro messaggio di quella sessione, "
                "quindi non è stata inoltrata."
            ),
            "unexpected": (
                "La chiamata è fallita in modo inatteso ({error}); il log dell'hub ha i dettagli."
            ),
        },
    },
)

__all__ = ["T"]
