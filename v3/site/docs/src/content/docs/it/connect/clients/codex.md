---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT desktop / Codex"
description: "Collega Codex alla tua memoria condivisa."
---

## Collegati dall'app desktop {#connect-from-the-desktop-app}

Sul computer su cui gira ChatGPT, apri la tua dashboard di palaia e scegli **ChatGPT desktop / Codex**. Copia l'URL del set di strumenti che vuoi usare.

1. In ChatGPT apri **Settings › MCP servers** e scegli **Add server**. Se palaia è già presente, modifica invece la sua voce.
2. Chiama il server **palaia**, scegli **Streamable HTTP** e incolla l'URL.
3. Se la dashboard offre l'accesso nel browser, scegli **Save** e poi **Restart**. Accanto a palaia scegli **Authenticate** e consenti l'accesso nel browser. Se annulli, scegli di nuovo **Authenticate**.
4. Se la dashboard ti chiede di creare una chiave di accesso, creala prima. In **Headers** scegli **Add header**, scrivi `Authorization` come nome e incolla il valore completo, `Bearer ` compreso. Lascia vuoto **Bearer token env var**. Scegli **Save** e poi **Restart**.

Apri una nuova chat locale di Codex e fai la [verifica della connessione](#check-it-worked). Con l'accesso in sola lettura, chiedi invece a Codex di cercare in palaia. Se manca **MCP servers**, aggiorna ChatGPT e controlla i tuoi permessi nello spazio di lavoro.

## Configura la connessione con il file delle impostazioni {#set-up-the-connection-with-the-settings-file}

Per configurarla a mano, crea una chiave di accesso in palaia (se offre l'accesso nel browser, scegli prima **Altre opzioni** › **Usa invece una chiave di accesso**), poi apri la scheda **File delle impostazioni**.

1. Nell'app desktop passa a Codex. In Settings › Configuration scegli User config e apri `config.toml`.
2. Incolla queste impostazioni in quel file e salvalo. Se palaia c'è già, sostituisci solo la sua voce del server.
3. Riavvia ChatGPT e avvia una chat locale di Codex (anche con Free e Go).

```toml
[mcp_servers.palaia]
url = "http://palaia.local:8420/mcp/default"
http_headers = { Authorization = "Bearer <paste-your-token>" }

```

Tieni la chiave nelle tue impostazioni locali. Il prompt di prova si può incollare in chat senza rischi.

ChatGPT può raggiungere il tuo hub attraverso la tua rete privata. Per la connessione cloud, vedi [ChatGPT sul web](/connect/clients/chatgpt/).

## Codex CLI {#codex-cli}

Incolla questo in un terminale in cui lo strumento è già configurato. Aggiunge la connessione.

```bash
export PALAIA_TOKEN=<paste-your-token>
codex mcp add palaia --url http://palaia.local:8420/mcp/default --bearer-token-env-var PALAIA_TOKEN
```

Sostituisci `<paste-your-token>` con la chiave che la dashboard mostra quando clicchi su **Crea chiave di accesso** nella sua pagina **App di AI**: viene mostrata una sola volta, quindi copiala subito. Ogni richiesta ne ha bisogno; senza, l'hub respinge lo strumento. Sostituisci `http://palaia.local:8420` con l'indirizzo del tuo hub, quello con cui apri la dashboard (spesso `http://palaia` dopo un'installazione con `get.palaia.ai`). Oppure copia la riga dalla pagina **App di AI**, che li ha già entrambi compilati.

La riga export imposta la chiave solo in questo terminale, e Codex la legge a ogni avvio. Aggiungi quella riga anche al file di avvio della tua shell (ad esempio ~/.zshrc o ~/.bashrc), altrimenti Codex perde la connessione nel prossimo terminale.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); **Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano nel repository di palaia, in [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di memoria di palaia, come prompt `palaia-memory`.

Codex legge le Agent Skills dalla propria cartella delle skill.

1. Salva SKILL.md in una cartella con il nome della skill.
2. Sposta quella cartella nella cartella delle skill che legge Codex (condivisa con i plugin di ChatGPT da luglio 2026 — la documentazione della tua versione di Codex indica il percorso esatto).
3. Avvia una nuova sessione di Codex e la skill è disponibile.

## Controlla che funzioni {#check-it-worked}

```text
Salva in palaia una nota di prova con un titolo univoco che inizia con "Palaia connection check" e una breve frase univoca. Leggi la nota salvata da palaia e ripetimi quella frase.
```
