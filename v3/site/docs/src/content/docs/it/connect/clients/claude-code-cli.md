---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Code CLI"
description: "Collega Claude Code CLI alla tua memoria condivisa."
---

Tempo: circa un incolla · 1 min.

## Accedi con il tuo account palaia {#sign-in-with-your-palaia-account}

Quando l'accesso cloud è attivo, Claude Code CLI può accedere con il tuo account palaia nel browser, senza nessuna chiave da copiare. Incolla questo in un terminale e premi Invio:

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia https://palaia.example.com/mcp/default/
claude mcp login palaia
```

La pagina **App di AI** della dashboard lo mostra con l'indirizzo pubblico del tuo hub al posto di `https://palaia.example.com`. Si apre una finestra del browser: accedi e scegli **Consenti**. Se non se ne apre nessuna, il terminale mostra il link da aprire tu stesso.

La pagina **App di AI** mostra «In attesa di Claude Code CLI …» finché l'accesso non è completato, poi **Collegato** con l'ora in cui Claude Code CLI ha effettuato l'accesso. Da quel momento offre **Collega di nuovo**, per un altro computer o dopo che hai rimosso palaia da Claude Code CLI, ed **Esci**.

Le righe che dicono «No MCP server named palaia» vanno bene. Nessun terminale aperto? Nella scheda Code dell'app di Claude scegli Terminal (Ctrl+`). Dice «command not found: claude»? Allora installa prima Claude Code per il terminale: code.claude.com/docs/en/setup

Hai già aggiunto palaia a Claude Code, solo per una cartella? Incolla questo una volta anche in quella cartella, altrimenti Claude Code lì continua a usare la vecchia configurazione.

## Oppure usa una chiave di accesso {#or-use-an-access-key}

Senza accesso cloud, o se preferisci usare una chiave, incolla invece questo in un terminale. Come l'incolla per l'accesso, prima rimuove una voce di palaia precedente, quindi funziona di nuovo anche con una nuova chiave. Con l'accesso cloud attivo, la pagina **App di AI** ha la chiave sotto **Altre opzioni** › **Usa invece una chiave di accesso**.

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
```

Sostituisci `<paste-your-token>` con la chiave che la dashboard mostra quando clicchi su **Crea chiave di accesso** nella sua pagina **App di AI**: viene mostrata una sola volta, quindi copiala subito. Ogni richiesta ne ha bisogno; senza, l'hub respinge lo strumento. Sostituisci `http://palaia.local:8420` con l'indirizzo del tuo hub, quello con cui apri la dashboard (spesso `http://palaia` dopo un'installazione con `get.palaia.ai`). Oppure copia la riga dalla pagina **App di AI**, che li ha già entrambi compilati.

Le righe che dicono «No MCP server named palaia» vanno bene. Nessun terminale aperto? Nella scheda Code dell'app di Claude scegli Terminal (Ctrl+`). Dice «command not found: claude»? Allora installa prima Claude Code per il terminale: code.claude.com/docs/en/setup

Hai già aggiunto palaia a Claude Code, solo per una cartella? Incolla questo una volta anche in quella cartella, altrimenti Claude Code lì continua a usare la vecchia configurazione.

## Oppure chiedilo all'AI {#or-just-ask-it}

Se preferisci non toccare un terminale, incolla questo direttamente all'AI e lascia che si configuri da sola:

```text
Collega Claude Code alla mia memoria palaia per tutte le mie cartelle. Esegui questi comandi in un terminale, uno dopo l'altro (un messaggio «No MCP server named palaia» va bene):
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
Poi dimmi se l'ultimo dice Connected.
```

Anche qui: sostituisci `<paste-your-token>` con la tua chiave e l'indirizzo con quello del tuo hub.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); **Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano nel repository di palaia, in [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di memoria di palaia, come prompt `palaia-memory`.

Installa il plugin di palaia: porta tutte le skill di palaia in un solo passaggio.

1. In Claude Code, aggiungi il marketplace di palaia: /plugin marketplace add byte5ai/palaia
2. Installa il plugin: /plugin install palaia@palaia — oppure esegui il comando qui sotto in un terminale.
3. Avvia una nuova sessione; le skill si caricano da sole quando un compito ne ha bisogno. Dopo una nuova versione di palaia, /plugin marketplace update palaia scarica le nuove versioni.
4. Senza il plugin: crea ~/.claude/skills/<nome>/ e salvaci dentro SKILL.md, una cartella per skill. Oppure scrivi /mcp__<server>__palaia-memory per caricare quella principale dalla connessione di memoria di palaia per una sessione.

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

## Controlla che funzioni {#check-it-worked}

Chiedigli di ricordare qualcosa, poi chiedi a un'altra AI collegata se sa la stessa cosa. Se rispondono entrambe allo stesso modo, la connessione funziona: vedi [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa.

## Parlagli da Telegram {#talk-to-it-from-telegram}

Una sessione di Claude Code in esecuzione può anche ricevere messaggi da una chat di Telegram e rispondere lì: indirizza la chat a **Una sessione di Claude Code** e avvia Claude Code con il plugin `palaia-channel`. In [Telegram](/telegram/#talk-to-a-claude-code-session) trovi i passaggi.

In un'organizzazione con un piano claude.ai Team o Enterprise, o in un'organizzazione Console con impostazioni gestite, un admin può consentire il plugin per tutti invece del flag di sviluppo: aggiungilo a `allowedChannelPlugins` nelle impostazioni gestite di Claude Code, con `channelsEnabled` attivo. Quell'elenco sostituisce quello di Anthropic, quindi tienici anche i plugin di canale ufficiali che usano i tuoi membri.

```json
{
  "channelsEnabled": true,
  "allowedChannelPlugins": [
    { "marketplace": "palaia", "plugin": "palaia-channel" }
  ]
}
```

Poi i membri lo avviano con `claude --channels plugin:palaia-channel@palaia` ([Claude Code channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).
