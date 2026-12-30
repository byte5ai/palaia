"""Why an automation's delivery did not work, in the reader's language
(issue #1389): kept with the delivery, shown in its history, on the row of a
failing automation and in the notification when it starts to fail."""

from __future__ import annotations

from ..i18n import define_messages

T = define_messages(
    "automations",
    {
        "en": {
            "failing": "The automation {name} does not work any more",
            "removed": "The automation was removed before this ran.",
            "off_too_long": "The automation stayed off for more than 7 days, so this was dropped.",
            "paused": "The automation is off. This runs when it is on again.",
            "interrupted": (
                "palaia stopped while it was handing this to the external agent {target}. The "
                "call may have arrived, and a second one would start a second run, so palaia did "
                "not send it again. Check there."
            ),
            "gave_up": "{reason} It was not taken within a day, so palaia gave up.",
            "unexpected": "Something went wrong: {error}",
            "no_targets": "This server has no external agents. Choose another action.",
            "no_agents": "This server runs no palaia agents. Choose another action.",
            "agent_off": (
                "The agent {name} is off. Switch it on under Agents, or choose another agent."
            ),
            "agent_busy": (
                "The agent {name} is busy, too many of its runs are waiting. palaia tries again "
                "in a minute."
            ),
            "agent_refused": "The agent {name} did not take the run ({state}).",
            "no_messenger": "The messenger is off on this server. Choose another action.",
            "no_memories": "This server has no memories to write to. Choose another action.",
            "no_stash": "The stash is off on this server. Choose another action.",
            "no_notifications": "Notifications are off on this server. Choose another action.",
            "condition": "The test data does not match the condition, so nothing was done.",
        },
        "de": {
            "failing": "Die Automation {name} funktioniert nicht mehr",
            "removed": "Die Automation wurde entfernt, bevor das hier lief.",
            "off_too_long": (
                "Die Automation war länger als 7 Tage aus, deshalb wurde das hier verworfen."
            ),
            "paused": "Die Automation ist aus. Das hier läuft, sobald sie wieder an ist.",
            "interrupted": (
                "palaia wurde beendet, während es das hier an den externen Agenten {target} "
                "übergab. Der Aufruf kann angekommen sein, und ein zweiter würde einen zweiten "
                "Lauf starten. Deshalb hat palaia ihn nicht noch einmal gesendet. Sieh dort nach."
            ),
            "gave_up": (
                "{reason} Es wurde innerhalb eines Tages nicht angenommen, deshalb hat palaia "
                "aufgegeben."
            ),
            "unexpected": "Etwas ist schiefgegangen: {error}",
            "no_targets": "Dieser Server hat keine externen Agenten. Wähl eine andere Aktion.",
            "no_agents": "Auf diesem Server laufen keine palaia-Agenten. Wähl eine andere Aktion.",
            "agent_off": (
                "Der Agent {name} ist aus. Schalte ihn unter Agenten ein oder wähl einen anderen."
            ),
            "agent_busy": (
                "Der Agent {name} ist beschäftigt, zu viele seiner Läufe warten. palaia versucht "
                "es in einer Minute wieder."
            ),
            "agent_refused": "Der Agent {name} hat den Lauf nicht angenommen ({state}).",
            "no_messenger": "Der Messenger ist auf diesem Server aus. Wähl eine andere Aktion.",
            "no_memories": (
                "Dieser Server hat kein Gedächtnis, in das geschrieben werden kann. Wähl eine "
                "andere Aktion."
            ),
            "no_stash": "Der Stash ist auf diesem Server aus. Wähl eine andere Aktion.",
            "no_notifications": (
                "Benachrichtigungen sind auf diesem Server aus. Wähl eine andere Aktion."
            ),
            "condition": "Die Testdaten passen nicht zur Bedingung, deshalb wurde nichts gemacht.",
        },
        "es": {
            "failing": "La automatización {name} ya no funciona",
            "removed": "La automatización se quitó antes de que esto se ejecutara.",
            "off_too_long": (
                "La automatización estuvo desactivada más de 7 días, así que esto se descartó."
            ),
            "paused": (
                "La automatización está desactivada. Esto se ejecuta cuando vuelva a activarse."
            ),
            "interrupted": (
                "palaia se detuvo mientras entregaba esto al agente externo {target}. La llamada "
                "pudo haber llegado y una segunda iniciaría otra ejecución, así que palaia no la "
                "envió de nuevo. Compruébalo allí."
            ),
            "gave_up": "{reason} No se aceptó en un día, así que palaia se rindió.",
            "unexpected": "Algo salió mal: {error}",
            "no_targets": "Este servidor no tiene agentes externos. Elige otra acción.",
            "no_agents": "Este servidor no ejecuta agentes de palaia. Elige otra acción.",
            "agent_off": "El agente {name} está desactivado. Actívalo en Agentes o elige otro.",
            "agent_busy": (
                "El agente {name} está ocupado, hay demasiadas ejecuciones en espera. palaia lo "
                "intenta de nuevo en un minuto."
            ),
            "agent_refused": "El agente {name} no aceptó la ejecución ({state}).",
            "no_messenger": "El mensajero está desactivado en este servidor. Elige otra acción.",
            "no_memories": (
                "Este servidor no tiene memorias en las que escribir. Elige otra acción."
            ),
            "no_stash": "El stash está desactivado en este servidor. Elige otra acción.",
            "no_notifications": (
                "Las notificaciones están desactivadas en este servidor. Elige otra acción."
            ),
            "condition": "Los datos de prueba no cumplen la condición, así que no se hizo nada.",
        },
        "fr": {
            "failing": "L'automatisation {name} ne fonctionne plus",
            "removed": "L'automatisation a été retirée avant que cela ne s'exécute.",
            "off_too_long": (
                "L'automatisation est restée désactivée plus de 7 jours, cela a donc été abandonné."
            ),
            "paused": "L'automatisation est désactivée. Cela s'exécute dès qu'elle est réactivée.",
            "interrupted": (
                "palaia s'est arrêté pendant qu'il transmettait ceci à l'agent externe {target}. "
                "L'appel est peut-être arrivé, et un second lancerait une deuxième exécution. "
                "palaia ne l'a donc pas renvoyé. Vérifie là-bas."
            ),
            "gave_up": "{reason} Rien n'a été accepté en une journée, palaia a donc abandonné.",
            "unexpected": "Quelque chose s'est mal passé : {error}",
            "no_targets": "Ce serveur n'a pas d'agents externes. Choisis une autre action.",
            "no_agents": "Ce serveur n'exécute aucun agent palaia. Choisis une autre action.",
            "agent_off": (
                "L'agent {name} est désactivé. Active-le sous Agents ou choisis-en un autre."
            ),
            "agent_busy": (
                "L'agent {name} est occupé, trop de ses exécutions attendent. palaia réessaie "
                "dans une minute."
            ),
            "agent_refused": "L'agent {name} n'a pas accepté l'exécution ({state}).",
            "no_messenger": (
                "La messagerie est désactivée sur ce serveur. Choisis une autre action."
            ),
            "no_memories": "Ce serveur n'a aucune mémoire où écrire. Choisis une autre action.",
            "no_stash": "Le stash est désactivé sur ce serveur. Choisis une autre action.",
            "no_notifications": (
                "Les notifications sont désactivées sur ce serveur. Choisis une autre action."
            ),
            "condition": (
                "Les données de test ne remplissent pas la condition, rien n'a donc été fait."
            ),
        },
        "it": {
            "failing": "L'automazione {name} non funziona più",
            "removed": "L'automazione è stata rimossa prima che questo partisse.",
            "off_too_long": (
                "L'automazione è rimasta spenta per più di 7 giorni, quindi questo è stato "
                "scartato."
            ),
            "paused": "L'automazione è spenta. Questo parte quando viene riaccesa.",
            "interrupted": (
                "palaia si è fermato mentre passava questo all'agente esterno {target}. La "
                "chiamata può essere arrivata e una seconda avvierebbe un'altra esecuzione, "
                "quindi palaia non l'ha inviata di nuovo. Controlla lì."
            ),
            "gave_up": (
                "{reason} Non è stato accettato entro un giorno, quindi palaia ha rinunciato."
            ),
            "unexpected": "Qualcosa è andato storto: {error}",
            "no_targets": "Questo server non ha agenti esterni. Scegli un'altra azione.",
            "no_agents": "Questo server non esegue agenti di palaia. Scegli un'altra azione.",
            "agent_off": "L'agente {name} è spento. Accendilo in Agenti o scegline un altro.",
            "agent_busy": (
                "L'agente {name} è occupato, troppe esecuzioni sono in attesa. palaia riprova "
                "tra un minuto."
            ),
            "agent_refused": "L'agente {name} non ha accettato l'esecuzione ({state}).",
            "no_messenger": "Il messenger è spento su questo server. Scegli un'altra azione.",
            "no_memories": "Questo server non ha memorie in cui scrivere. Scegli un'altra azione.",
            "no_stash": "Lo stash è spento su questo server. Scegli un'altra azione.",
            "no_notifications": (
                "Le notifiche sono spente su questo server. Scegli un'altra azione."
            ),
            "condition": (
                "I dati di prova non soddisfano la condizione, quindi non è stato fatto nulla."
            ),
        },
    },
)

__all__ = ["T"]
