"""The texts consolidation writes for a person (issue 718, SPEC-702).

Refusals are raised with ``_T.later(...)``: the dashboard API shows them in
the language of the request, the CLI, the MCP tools and the logs in English.
"""

from __future__ import annotations

from palaia_hub.i18n import define_messages

TEXTS = define_messages(
    "consolidation",
    {
        "en": {
            "setting_off": "off",
            "setting_suggest": "suggest",
            "setting_auto": "auto",
            "run_server_stopped": "the palaia server stopped during this run",
            "run_import_busy": (
                "an import into this memory was still running after {hours} hours, so "
                "nothing was changed. The next run starts once the import has finished."
            ),
            "run_import_said_no": (
                "the import this run waited for was answered with 'no tidying up', so the "
                "run did not go on."
            ),
            "run_memory_replaced": (
                "the memory was closed and created anew under the same name. This run "
                "belonged to the earlier one and changed nothing."
            ),
            "run_switched": "the memory's consolidation was switched to {mode}",
            "run_outside_edits": (
                "edits made outside palaia could not be recorded ({detail}), so notes a "
                "person edited cannot be told apart. Nothing was changed, the next run "
                "tries again."
            ),
            "run_limit": (
                "the model's usage limit was reached ({detail}). Runs pause until it resets."
            ),
            "run_no_model": "the model could not be started: {detail}",
            "run_sessions_failed": "{count} sessions in a row failed ({detail})",
            "did_merge": "Merged “{source}” into “{target}”",
            "did_retire": "Marked “{note}” superseded by {by}",
            "did_move": "Moved “{note}” to {folder}",
            "top_folder": "the top folder",
            "did_retitle": "Retitled “{note}” to “{title}”",
            "did_append": "Added to “{note}”",
            "did_rewrite": "Rewrote “{note}”",
            "did_propose": "Proposed {count} change(s) in {note}",
            "setting_unset": "unset",
            "model_of_hub": "The model from Settings › Model",
            "model_tool": "{tool} (AI tool on the palaia server)",
            "model_command": "The command configured for the curator",
            "model_none": "No model chosen",
            "no_memory": "there is no memory '{vault}'.",
            "no_run": "there is no consolidation run '{run}'.",
            "no_change": "run '{run}' has no change {number}.",
            "mode_unset": (
                "mode 'unset' cannot be chosen; it only means nobody answered yet. "
                "Fix: choose off, suggest or auto."
            ),
            "runner_unavailable": (
                "runner '{runner}' is not available here. Fix: choose one of {options}, "
                "or none for the model chosen in Settings > Model."
            ),
            "bad_answer": "consolidation must be off, suggest or auto, not '{answer}'.",
            "unanswered": (
                "the memory '{vault}' has no consolidation setting yet, and an import has to "
                "ask first. Fix: ask the user whether palaia should tidy this memory up after "
                "the import — 'off' (no), 'suggest' (proposals to approve) or 'auto' (tidy up "
                "automatically; nothing is deleted, every change can be undone) — and pass the "
                "answer as consolidation. Never answer for the user."
            ),
            "refused_unset": (
                "consolidation is not set for the memory '{vault}', so nothing runs. Fix: "
                "choose 'suggest' or 'auto' in the memory's consolidation settings "
                "(dashboard: Memories › Tidying up; CLI: palaia consolidate <memory> "
                "--mode suggest|auto)."
            ),
            "refused_off": (
                "consolidation is off for the memory '{vault}', so nothing runs. Fix: "
                "choose 'suggest' or 'auto' in the memory's consolidation settings "
                "(dashboard: Memories › Tidying up; CLI: palaia consolidate <memory> "
                "--mode suggest|auto)."
            ),
            "already_running": (
                "a consolidation run of '{vault}' is already running. Fix: wait for it to "
                "finish; its journal shows the result."
            ),
            "proposal_not_undoable": (
                "a proposal is not a change to the memory; reject it in the review queue instead."
            ),
            "undo_while_running": (
                "a consolidation run of this memory is running. Fix: undo once it finished."
            ),
            "memory_replaced": (
                "the memory '{vault}' was closed and created anew since this run was asked "
                "for, so it does not run on the new memory."
            ),
            "undo_other_memory": (
                "run {run} belonged to an earlier memory named '{vault}', which was closed; "
                "the memory of that name now is another one, so nothing of it is undone."
            ),
            "change_name": "change {number} of consolidation run {run}",
            "gone": "“{note}” is no longer in this memory.",
            "edited_after_interruption": (
                "“{note}” was edited after {change} was interrupted, so it is left as it is."
            ),
            "gone_before_undo": (
                "“{note}” is no longer in this memory, so {change} cannot be undone. "
                "Nothing was changed."
            ),
            "changed_again": (
                "“{note}” was changed again later by change {number} of consolidation run "
                "{run}. Undo that change first. Nothing was changed."
            ),
            "edited_outside": (
                "“{note}” was edited after {change} (outside consolidation). Undoing it "
                "would overwrite that edit, so nothing was changed."
            ),
        },
        "de": {
            "setting_off": "„Nicht aufräumen“",
            "setting_suggest": "„Änderungen vorschlagen“",
            "setting_auto": "„Automatisch aufräumen“",
            "run_server_stopped": "Der palaia-Server wurde währenddessen beendet.",
            "run_import_busy": (
                "Nach {hours} Stunden lief noch ein Import in dieses Gedächtnis, deshalb "
                "wurde nichts geändert. Nach dem Import räumt palaia auf."
            ),
            "run_import_said_no": (
                "Beim Import wurde „Nicht aufräumen“ gewählt, deshalb hat palaia aufgehört."
            ),
            "run_memory_replaced": (
                "Das Gedächtnis wurde inzwischen geschlossen und unter demselben Namen neu "
                "angelegt. Geändert wurde nichts."
            ),
            "run_switched": "Die Einstellung wurde währenddessen auf {mode} geändert.",
            "run_outside_edits": (
                "Änderungen von außerhalb konnten nicht erfasst werden ({detail}). palaia "
                "kann deshalb nicht erkennen, welche Notizen ein Mensch bearbeitet hat, und"
                " hat nichts geändert. Beim nächsten Aufräumen versucht palaia es wieder."
            ),
            "run_limit": (
                "Das Nutzungslimit des Modells ist erreicht ({detail}). palaia räumt weiter"
                " auf, sobald es zurückgesetzt ist."
            ),
            "run_no_model": "Das Modell konnte nicht gestartet werden: {detail}",
            "run_sessions_failed": (
                "Das Modell hat {count} Mal hintereinander nicht geantwortet ({detail})."
            ),
            "did_merge": "„{source}“ mit „{target}“ zusammengeführt",
            "did_retire": "„{note}“ als überholt markiert, ersetzt durch {by}",
            "did_move": "„{note}“ nach {folder} verschoben",
            "top_folder": "ganz oben",
            "did_retitle": "„{note}“ in „{title}“ umbenannt",
            "did_append": "„{note}“ ergänzt",
            "did_rewrite": "„{note}“ neu geschrieben",
            "did_propose": "Vorschlag mit Änderungen ({count}) in {note}",
            "setting_unset": "„Nicht festgelegt“",
            "model_of_hub": "Das Modell aus Einstellungen › Modell",
            "model_tool": "{tool} (KI-Werkzeug auf dem palaia-Server)",
            "model_command": "Der fürs Aufräumen eingestellte Befehl",
            "model_none": "Kein Modell gewählt",
            "no_memory": "es gibt kein Gedächtnis namens '{vault}'.",
            "no_run": "es gibt keinen Aufräumlauf '{run}'.",
            "no_change": "Lauf '{run}' hat keine Änderung {number}.",
            "mode_unset": (
                "'unset' kannst du nicht wählen; es heißt nur, dass noch niemand geantwortet "
                "hat. Lösung: wähle off, suggest oder auto."
            ),
            "runner_unavailable": (
                "'{runner}' ist hier nicht verfügbar. Lösung: wähle {options} oder nichts für "
                "das Modell aus Einstellungen > Modell."
            ),
            "bad_answer": "Aufräumen muss off, suggest oder auto sein, nicht '{answer}'.",
            "unanswered": (
                "für das Gedächtnis '{vault}' ist noch nicht festgelegt, ob palaia aufräumt, "
                "und ein Import muss das zuerst fragen. Lösung: frag die Person, ob palaia "
                "dieses Gedächtnis nach dem Import aufräumen soll — 'off' (nein), 'suggest' "
                "(Vorschläge zum Freigeben) oder 'auto' (automatisch aufräumen; nichts wird "
                "gelöscht, jede Änderung lässt sich rückgängig machen) — und gib die Antwort "
                "als consolidation mit. Antworte nie an ihrer Stelle."
            ),
            "refused_unset": (
                "für das Gedächtnis '{vault}' ist Aufräumen nicht festgelegt, also läuft "
                "nichts. Lösung: wähle 'suggest' oder 'auto' in den Aufräum-Einstellungen "
                "des Gedächtnisses (Dashboard: Gedächtnisse › Aufräumen; CLI: palaia "
                "consolidate <memory> --mode suggest|auto)."
            ),
            "refused_off": (
                "für das Gedächtnis '{vault}' ist Aufräumen aus, also läuft nichts. Lösung: "
                "wähle 'suggest' oder 'auto' in den Aufräum-Einstellungen des Gedächtnisses "
                "(Dashboard: Gedächtnisse › Aufräumen; CLI: palaia consolidate <memory> "
                "--mode suggest|auto)."
            ),
            "already_running": (
                "für '{vault}' läuft schon ein Aufräumlauf. Lösung: warte, bis er fertig "
                "ist; sein Protokoll zeigt das Ergebnis."
            ),
            "proposal_not_undoable": (
                "ein Vorschlag ist keine Änderung am Gedächtnis; lehne ihn stattdessen in der "
                "Prüfliste ab."
            ),
            "undo_while_running": (
                "für dieses Gedächtnis läuft gerade ein Aufräumlauf. Lösung: mach es "
                "rückgängig, wenn er fertig ist."
            ),
            "memory_replaced": (
                "das Gedächtnis '{vault}' wurde geschlossen und neu angelegt, seit dieser "
                "Lauf angefordert wurde; er läuft deshalb nicht auf dem neuen Gedächtnis."
            ),
            "undo_other_memory": (
                "Lauf {run} gehörte zu einem früheren Gedächtnis namens '{vault}', das "
                "geschlossen wurde; das Gedächtnis dieses Namens ist jetzt ein anderes, "
                "daher wird nichts davon rückgängig gemacht."
            ),
            "change_name": "Änderung {number} von Aufräumlauf {run}",
            "gone": "„{note}“ ist nicht mehr in diesem Gedächtnis.",
            "edited_after_interruption": (
                "„{note}“ wurde bearbeitet, nachdem {change} unterbrochen wurde, und bleibt "
                "deshalb, wie sie ist."
            ),
            "gone_before_undo": (
                "„{note}“ ist nicht mehr in diesem Gedächtnis, deshalb lässt sich {change} "
                "nicht rückgängig machen. Nichts wurde geändert."
            ),
            "changed_again": (
                "„{note}“ wurde später noch einmal geändert, von Änderung {number} von "
                "Aufräumlauf {run}. Mach zuerst diese Änderung rückgängig. Nichts wurde "
                "geändert."
            ),
            "edited_outside": (
                "„{note}“ wurde nach {change} bearbeitet (nicht vom Aufräumen). Rückgängig "
                "machen würde diese Bearbeitung überschreiben, deshalb wurde nichts geändert."
            ),
        },
        "es": {
            "setting_off": "«No ordenar»",
            "setting_suggest": "«Sugerir cambios»",
            "setting_auto": "«Ordenar automáticamente»",
            "run_server_stopped": "El servidor de palaia se detuvo mientras tanto.",
            "run_import_busy": (
                "Tras {hours} horas seguía en marcha una importación en esta memoria, así "
                "que no se cambió nada. palaia ordenará cuando termine la importación."
            ),
            "run_import_said_no": (
                "En la importación se eligió no ordenar, así que palaia no siguió."
            ),
            "run_memory_replaced": (
                "La memoria se cerró y se creó de nuevo con el mismo nombre. No se cambió nada."
            ),
            "run_switched": "Mientras tanto, el ajuste cambió a {mode}.",
            "run_outside_edits": (
                "No se pudieron registrar los cambios hechos fuera de palaia ({detail}), "
                "así que no se distinguen las notas editadas por una persona. No se cambió "
                "nada, palaia lo intentará la próxima vez."
            ),
            "run_limit": (
                "Se alcanzó el límite de uso del modelo ({detail}). palaia seguirá cuando "
                "se restablezca."
            ),
            "run_no_model": "No se pudo iniciar el modelo: {detail}",
            "run_sessions_failed": "El modelo no respondió {count} veces seguidas ({detail}).",
            "did_merge": "«{source}» combinada con «{target}»",
            "did_retire": "«{note}» marcada como obsoleta, sustituida por {by}",
            "did_move": "«{note}» movida a {folder}",
            "top_folder": "la carpeta principal",
            "did_retitle": "«{note}» ahora se llama «{title}»",
            "did_append": "«{note}» ampliada",
            "did_rewrite": "«{note}» reescrita",
            "did_propose": "Propuesta con cambios ({count}) en {note}",
            "setting_unset": "«Sin definir»",
            "model_of_hub": "El modelo de Ajustes › Modelo",
            "model_tool": "{tool} (herramienta de IA en el servidor de palaia)",
            "model_command": "El comando configurado",
            "model_none": "Ningún modelo elegido",
            "no_memory": "no hay ninguna memoria llamada '{vault}'.",
            "no_run": "no hay ninguna consolidación '{run}'.",
            "no_change": "la consolidación '{run}' no tiene el cambio {number}.",
            "mode_unset": (
                "no puedes elegir 'unset'; solo significa que nadie ha respondido todavía. "
                "Solución: elige off, suggest o auto."
            ),
            "runner_unavailable": (
                "'{runner}' no está disponible aquí. Solución: elige {options}, o nada para "
                "el modelo elegido en Ajustes > Modelo."
            ),
            "bad_answer": "la consolidación debe ser off, suggest o auto, no '{answer}'.",
            "unanswered": (
                "la memoria '{vault}' aún no tiene ajuste de consolidación, y una importación "
                "tiene que preguntarlo antes. Solución: pregunta a la persona si palaia debe "
                "ordenar esta memoria después de la importación — 'off' (no), 'suggest' "
                "(propuestas para aprobar) o 'auto' (ordenar automáticamente; no se borra "
                "nada y cada cambio se puede deshacer) — y pasa la respuesta como "
                "consolidation. Nunca respondas por ella."
            ),
            "refused_unset": (
                "la consolidación no está definida para la memoria '{vault}', así que no se "
                "ejecuta nada. Solución: elige 'suggest' o 'auto' en los ajustes de "
                "consolidación de la memoria (panel: Memorias › Ordenar; CLI: palaia "
                "consolidate <memory> --mode suggest|auto)."
            ),
            "refused_off": (
                "la consolidación está desactivada para la memoria '{vault}', así que no se "
                "ejecuta nada. Solución: elige 'suggest' o 'auto' en los ajustes de "
                "consolidación de la memoria (panel: Memorias › Ordenar; CLI: palaia "
                "consolidate <memory> --mode suggest|auto)."
            ),
            "already_running": (
                "ya hay una consolidación de '{vault}' en marcha. Solución: espera a que "
                "termine; su registro muestra el resultado."
            ),
            "proposal_not_undoable": (
                "una propuesta no es un cambio en la memoria; recházala en «Por revisar»."
            ),
            "undo_while_running": (
                "hay una consolidación de esta memoria en marcha. Solución: deshaz cuando "
                "haya terminado."
            ),
            "memory_replaced": (
                "la memoria '{vault}' se cerró y se creó de nuevo desde que se pidió esta "
                "ejecución, así que no se ejecuta sobre la memoria nueva."
            ),
            "undo_other_memory": (
                "la ejecución {run} pertenecía a una memoria anterior llamada '{vault}', que "
                "se cerró; la memoria con ese nombre es ahora otra, así que no se deshace nada."
            ),
            "change_name": "el cambio {number} de la consolidación {run}",
            "gone": "«{note}» ya no está en esta memoria.",
            "edited_after_interruption": (
                "«{note}» se editó después de que se interrumpiera {change}, así que se deja "
                "como está."
            ),
            "gone_before_undo": (
                "«{note}» ya no está en esta memoria, así que no se puede deshacer {change}. "
                "No se ha cambiado nada."
            ),
            "changed_again": (
                "«{note}» se cambió de nuevo más tarde con el cambio {number} de la "
                "consolidación {run}. Deshaz primero ese cambio. No se ha cambiado nada."
            ),
            "edited_outside": (
                "«{note}» se editó después de {change} (fuera de la consolidación). "
                "Deshacerlo sobrescribiría esa edición, así que no se ha cambiado nada."
            ),
        },
        "fr": {
            "setting_off": "« Ne pas ranger »",
            "setting_suggest": "« Suggérer des modifications »",
            "setting_auto": "« Ranger automatiquement »",
            "run_server_stopped": "Le serveur palaia s'est arrêté entre-temps.",
            "run_import_busy": (
                "Après {hours} heures, un import dans cette mémoire était encore en cours, "
                "rien n'a donc été modifié. palaia rangera une fois l'import terminé."
            ),
            "run_import_said_no": (
                "Lors de l'import, le choix était de ne pas ranger, palaia s'est donc arrêté."
            ),
            "run_memory_replaced": (
                "La mémoire a été fermée puis recréée sous le même nom. Rien n'a été modifié."
            ),
            "run_switched": "Entre-temps, le réglage est passé à {mode}.",
            "run_outside_edits": (
                "Les modifications faites hors de palaia n'ont pas pu être enregistrées "
                "({detail}), les notes modifiées par une personne ne sont donc pas "
                "reconnaissables. Rien n'a été modifié, palaia réessaiera la prochaine "
                "fois."
            ),
            "run_limit": (
                "La limite d'utilisation du modèle est atteinte ({detail}). palaia "
                "reprendra dès sa réinitialisation."
            ),
            "run_no_model": "Le modèle n'a pas pu démarrer : {detail}",
            "run_sessions_failed": "Le modèle n'a pas répondu {count} fois de suite ({detail}).",
            "did_merge": "« {source} » fusionnée avec « {target} »",
            "did_retire": "« {note} » marquée comme obsolète, remplacée par {by}",
            "did_move": "« {note} » déplacée vers {folder}",
            "top_folder": "le dossier principal",
            "did_retitle": "« {note} » renommée en « {title} »",
            "did_append": "« {note} » complétée",
            "did_rewrite": "« {note} » réécrite",
            "did_propose": "Proposition avec des modifications ({count}) dans {note}",
            "setting_unset": "« Non défini »",
            "model_of_hub": "Le modèle de Réglages › Modèle",
            "model_tool": "{tool} (outil d'IA sur le serveur palaia)",
            "model_command": "La commande configurée",
            "model_none": "Aucun modèle choisi",
            "no_memory": "aucune mémoire nommée '{vault}'.",
            "no_run": "aucune consolidation '{run}'.",
            "no_change": "la consolidation '{run}' n'a pas de modification {number}.",
            "mode_unset": (
                "tu ne peux pas choisir 'unset' ; cela veut seulement dire que personne n'a "
                "encore répondu. Solution : choisis off, suggest ou auto."
            ),
            "runner_unavailable": (
                "'{runner}' n'est pas disponible ici. Solution : choisis {options}, ou rien "
                "pour le modèle choisi dans Réglages > Modèle."
            ),
            "bad_answer": "la consolidation doit être off, suggest ou auto, pas '{answer}'.",
            "unanswered": (
                "la mémoire '{vault}' n'a pas encore de réglage de consolidation, et une "
                "importation doit d'abord le demander. Solution : demande à la personne si "
                "palaia doit ranger cette mémoire après l'importation — 'off' (non), "
                "'suggest' (propositions à approuver) ou 'auto' (ranger automatiquement ; "
                "rien n'est supprimé, chaque modification peut être annulée) — et transmets "
                "la réponse comme consolidation. Ne réponds jamais à sa place."
            ),
            "refused_unset": (
                "la consolidation n'est pas définie pour la mémoire '{vault}', donc rien ne "
                "s'exécute. Solution : choisis 'suggest' ou 'auto' dans les réglages de "
                "consolidation de la mémoire (tableau de bord : Mémoires › Rangement ; "
                "CLI : palaia consolidate <memory> --mode suggest|auto)."
            ),
            "refused_off": (
                "la consolidation est désactivée pour la mémoire '{vault}', donc rien ne "
                "s'exécute. Solution : choisis 'suggest' ou 'auto' dans les réglages de "
                "consolidation de la mémoire (tableau de bord : Mémoires › Rangement ; "
                "CLI : palaia consolidate <memory> --mode suggest|auto)."
            ),
            "already_running": (
                "une consolidation de '{vault}' est déjà en cours. Solution : attends "
                "qu'elle se termine ; son journal montre le résultat."
            ),
            "proposal_not_undoable": (
                "une proposition n'est pas une modification de la mémoire ; refuse-la plutôt "
                "dans la file de revue."
            ),
            "undo_while_running": (
                "une consolidation de cette mémoire est en cours. Solution : annule quand "
                "elle sera terminée."
            ),
            "memory_replaced": (
                "la mémoire '{vault}' a été fermée puis recréée depuis que cette exécution a "
                "été demandée ; elle ne s'exécute donc pas sur la nouvelle mémoire."
            ),
            "undo_other_memory": (
                "l'exécution {run} appartenait à une ancienne mémoire nommée '{vault}', qui a "
                "été fermée ; la mémoire de ce nom est maintenant une autre, rien n'est "
                "donc annulé."
            ),
            "change_name": "la modification {number} de la consolidation {run}",
            "gone": "« {note} » n'est plus dans cette mémoire.",
            "edited_after_interruption": (
                "« {note} » a été modifiée après l'interruption de {change}, elle est donc "
                "laissée telle quelle."
            ),
            "gone_before_undo": (
                "« {note} » n'est plus dans cette mémoire, donc {change} ne peut pas être "
                "annulée. Rien n'a été modifié."
            ),
            "changed_again": (
                "« {note} » a de nouveau été modifiée plus tard par la modification {number} "
                "de la consolidation {run}. Annule d'abord cette modification. Rien n'a été "
                "modifié."
            ),
            "edited_outside": (
                "« {note} » a été modifiée après {change} (hors consolidation). L'annuler "
                "écraserait cette modification, donc rien n'a été modifié."
            ),
        },
        "it": {
            "setting_off": "«Non riordinare»",
            "setting_suggest": "«Suggerire modifiche»",
            "setting_auto": "«Riordinare automaticamente»",
            "run_server_stopped": "Nel frattempo il server palaia si è fermato.",
            "run_import_busy": (
                "Dopo {hours} ore era ancora in corso un'importazione in questa memoria, "
                "quindi non è stato cambiato nulla. palaia riordinerà al termine "
                "dell'importazione."
            ),
            "run_import_said_no": (
                "Durante l'importazione è stato scelto di non riordinare, quindi palaia si "
                "è fermato."
            ),
            "run_memory_replaced": (
                "La memoria è stata chiusa e ricreata con lo stesso nome. Non è stato "
                "cambiato nulla."
            ),
            "run_switched": "Nel frattempo l'impostazione è passata a {mode}.",
            "run_outside_edits": (
                "Le modifiche fatte fuori da palaia non sono state registrate ({detail}), "
                "quindi non si riconoscono le note modificate da una persona. Non è stato "
                "cambiato nulla, palaia riproverà la prossima volta."
            ),
            "run_limit": (
                "È stato raggiunto il limite di utilizzo del modello ({detail}). palaia "
                "riprenderà quando verrà azzerato."
            ),
            "run_no_model": "Non è stato possibile avviare il modello: {detail}",
            "run_sessions_failed": (
                "Il modello non ha risposto {count} volte di seguito ({detail})."
            ),
            "did_merge": "«{source}» unita a «{target}»",
            "did_retire": "«{note}» segnata come superata, sostituita da {by}",
            "did_move": "«{note}» spostata in {folder}",
            "top_folder": "la cartella principale",
            "did_retitle": "«{note}» rinominata in «{title}»",
            "did_append": "«{note}» completata",
            "did_rewrite": "«{note}» riscritta",
            "did_propose": "Proposta con modifiche ({count}) in {note}",
            "setting_unset": "«Non impostato»",
            "model_of_hub": "Il modello di Impostazioni › Modello",
            "model_tool": "{tool} (strumento IA sul server palaia)",
            "model_command": "Il comando configurato",
            "model_none": "Nessun modello scelto",
            "no_memory": "nessuna memoria di nome '{vault}'.",
            "no_run": "nessun consolidamento '{run}'.",
            "no_change": "il consolidamento '{run}' non ha la modifica {number}.",
            "mode_unset": (
                "non puoi scegliere 'unset'; significa solo che nessuno ha ancora risposto. "
                "Soluzione: scegli off, suggest o auto."
            ),
            "runner_unavailable": (
                "'{runner}' non è disponibile qui. Soluzione: scegli {options}, oppure niente "
                "per il modello scelto in Impostazioni > Modello."
            ),
            "bad_answer": "il consolidamento deve essere off, suggest o auto, non '{answer}'.",
            "unanswered": (
                "la memoria '{vault}' non ha ancora un'impostazione di consolidamento, e "
                "un'importazione deve prima chiederla. Soluzione: chiedi alla persona se "
                "palaia deve riordinare questa memoria dopo l'importazione — 'off' (no), "
                "'suggest' (proposte da approvare) o 'auto' (riordinare automaticamente; "
                "niente viene eliminato, ogni modifica si può annullare) — e passa la "
                "risposta come consolidation. Non rispondere mai al suo posto."
            ),
            "refused_unset": (
                "il consolidamento non è impostato per la memoria '{vault}', quindi non parte "
                "nulla. Soluzione: scegli 'suggest' o 'auto' nelle impostazioni di "
                "consolidamento della memoria (dashboard: Memorie › Riordino; CLI: "
                "palaia consolidate <memory> --mode suggest|auto)."
            ),
            "refused_off": (
                "il consolidamento è disattivato per la memoria '{vault}', quindi non parte "
                "nulla. Soluzione: scegli 'suggest' o 'auto' nelle impostazioni di "
                "consolidamento della memoria (dashboard: Memorie › Riordino; CLI: "
                "palaia consolidate <memory> --mode suggest|auto)."
            ),
            "already_running": (
                "un consolidamento di '{vault}' è già in corso. Soluzione: aspetta che "
                "finisca; il suo registro mostra il risultato."
            ),
            "proposal_not_undoable": (
                "una proposta non è una modifica alla memoria; rifiutala invece nella coda "
                "di revisione."
            ),
            "undo_while_running": (
                "è in corso un consolidamento di questa memoria. Soluzione: annulla quando è "
                "finito."
            ),
            "memory_replaced": (
                "la memoria '{vault}' è stata chiusa e creata di nuovo da quando è stata "
                "richiesta questa esecuzione, quindi non viene eseguita sulla nuova memoria."
            ),
            "undo_other_memory": (
                "l'esecuzione {run} apparteneva a una memoria precedente chiamata '{vault}', "
                "che è stata chiusa; la memoria con quel nome ora è un'altra, quindi non "
                "viene annullato nulla."
            ),
            "change_name": "la modifica {number} del consolidamento {run}",
            "gone": "«{note}» non è più in questa memoria.",
            "edited_after_interruption": (
                "«{note}» è stata modificata dopo che {change} è stata interrotta, quindi "
                "resta com'è."
            ),
            "gone_before_undo": (
                "«{note}» non è più in questa memoria, quindi {change} non si può annullare. "
                "Non è stato cambiato nulla."
            ),
            "changed_again": (
                "«{note}» è stata cambiata di nuovo più tardi dalla modifica {number} del "
                "consolidamento {run}. Annulla prima quella modifica. Non è stato cambiato "
                "nulla."
            ),
            "edited_outside": (
                "«{note}» è stata modificata dopo {change} (fuori dal consolidamento). "
                "Annullarla sovrascriverebbe quella modifica, quindi non è stato cambiato "
                "nulla."
            ),
        },
    },
)

#: How a model is named where nobody's language is known: in the journal,
#: for AI apps and in the logs.
MODEL_OF_HUB = "The model from Settings > Model"
MODEL_TOOL_SUFFIX = " (AI tool on the palaia server)"
MODEL_COMMAND = "The command configured for the curator"
MODEL_NONE = "No model chosen"


def said_model(label: str) -> str:
    """A model's name in the language of the request. The journal keeps the
    English one, so runs from before this are said right too; a provider's
    name ("Anthropic API") is the same in every language."""
    if label == MODEL_OF_HUB:
        return TEXTS("model_of_hub")
    if label == MODEL_COMMAND:
        return TEXTS("model_command")
    if label == MODEL_NONE:
        return TEXTS("model_none")
    if label.endswith(MODEL_TOOL_SUFFIX):
        return TEXTS("model_tool", tool=label.removesuffix(MODEL_TOOL_SUFFIX))
    return label


__all__ = [
    "MODEL_COMMAND",
    "MODEL_NONE",
    "MODEL_OF_HUB",
    "MODEL_TOOL_SUFFIX",
    "TEXTS",
    "said_model",
]
