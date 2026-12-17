---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Desktop"
description: "Collega Claude Desktop alla tua memoria condivisa."
---

L'app di Claude su un computer della tua rete privata — un'estensione da scaricare con un clic

Serve solo senza accesso al cloud. Con l'accesso cloud attivo, usa invece il connettore [Claude](/connect/clients/claude-ai/).

## Scaricala e aprila {#download-and-open-it}

1. Apri la pagina **App di AI** della tua dashboard, scegli Claude Desktop e clicca su **Scarica l'estensione**. Crea un file indirizzato al tuo hub, quindi non c'è niente da digitare o incollare.
2. Apri il file scaricato. Lo strumento lo riconosce e ti chiede di confermare la connessione.
3. Conferma. Senza accesso con account, sei collegato.
4. Con l'accesso di palaia attivo (lo è ogni volta che l'accesso cloud è attivo), l'estensione non porta con sé nessuna chiave: la prima volta che Claude Desktop usa palaia si apre una finestra del browser. Accedi con il tuo account palaia e scegli **Consenti**.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); **Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano nel repository di palaia, in [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di memoria di palaia, come prompt `palaia-memory`.

Aggiungila come skill al tuo account Claude — la usa anche Claude Desktop.

1. Scarica lo ZIP della skill: Scarica ZIP, accanto a essa nella pagina App di AI di palaia.
2. In claude.ai apri Customize → Skills, clicca su + → Create skill → Upload a skill e scegli lo ZIP.
3. Claude Desktop la riceve con lo stesso account — la memoria in sé ha ancora bisogno dell'estensione.

## Controlla che funzioni {#check-it-worked}

Chiedigli di ricordare qualcosa, poi chiedi a un'altra AI collegata se sa la stessa cosa. Se rispondono entrambe allo stesso modo, la connessione funziona: vedi [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa.
