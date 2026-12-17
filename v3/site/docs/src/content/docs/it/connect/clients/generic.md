---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Un'altra app di AI"
description: "Collega Un'altra app di AI alla tua memoria condivisa."
---

Tempo: circa un paio di minuti.

## Copia una riga {#copy-one-line}

Dove la tua app aggiunge un server tramite il suo indirizzo, inserisci la prima riga come indirizzo e la seconda come header che invia con ogni richiesta.

```text
http://palaia.local:8420/mcp/default
Authorization: Bearer <paste-your-token>
```

Sostituisci `<paste-your-token>` con la chiave che la dashboard mostra quando clicchi su **Crea chiave di accesso** nella sua pagina **App di AI**: viene mostrata una sola volta, quindi copiala subito. Ogni richiesta ne ha bisogno; senza, l'hub respinge lo strumento. Sostituisci `http://palaia.local:8420` con l'indirizzo del tuo hub, quello con cui apri la dashboard (spesso `http://palaia` dopo un'installazione con `get.palaia.ai`). Oppure copia la riga dalla pagina **App di AI**, che li ha già entrambi compilati.

## Oppure chiedilo all'AI {#or-just-ask-it}

Se preferisci non toccare un terminale, incolla questo direttamente all'AI e lascia che si configuri da sola:

```text
Collegati come server MCP al mio hub palaia:
http://palaia.local:8420/mcp/default
Invia l'header "Authorization: Bearer <paste-your-token>" con ogni richiesta.
Poi fai una ricerca di prova e dimmi cosa hai trovato.
```

Anche qui: sostituisci `<paste-your-token>` con la tua chiave e l'indirizzo con quello del tuo hub.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); **Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano nel repository di palaia, in [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di memoria di palaia, come prompt `palaia-memory`.

Se il tuo strumento legge cartelle SKILL.md (una quarantina lo fanno), questi file funzionano così come sono: una cartella per skill, con dentro SKILL.md, nella cartella che il tuo strumento analizza. Se non lo fa, la memoria funziona comunque senza.

## Controlla che funzioni {#check-it-worked}

Chiedigli di ricordare qualcosa, poi chiedi a un'altra AI collegata se sa la stessa cosa. Se rispondono entrambe allo stesso modo, la connessione funziona: vedi [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa.
