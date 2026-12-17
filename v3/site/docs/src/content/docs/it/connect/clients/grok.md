---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Grok"
description: "Collega Grok alla tua memoria condivisa."
---

Connettori `MCP` personalizzati (bring-your-own) — web, iOS e Android

## Cosa serve prima {#what-has-to-be-true-first}

- **Se il tuo palaia è Privato:** Grok si collega da internet, quindi serve l'accesso al cloud. Attivalo nella configurazione o in Impostazioni › Accesso e login; la tua dashboard resta nella tua rete privata.
- **Se il tuo palaia è Cloud o Pubblico:** Grok accede a palaia con il tuo account, quindi l'accesso di palaia deve essere attivo. Se non lo è ancora, finisci di attivare l'accesso al cloud in Impostazioni › Accesso e login. Collegati dal web, da iOS o da Android quando l'accesso al cloud è attivo.

## Quando l'accesso è attivo {#once-sign-in-is-on}

In Grok, aggiungi un connettore personalizzato con questo indirizzo. Quando te lo chiede, accedi con il tuo account palaia e consenti l'accesso.

```text
https://palaia.example.com/mcp/default
```

«default» nell'indirizzo è il profilo di strumenti predefinito di palaia, non una memoria. Include tutte le tue memorie, a meno che tu non lo cambi in Impostazioni › Avanzate.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

Grok collega server `MCP` personalizzati, ma non carica pacchetti SKILL.md, quindi qui non c'è nulla da installare. La memoria funziona comunque: le descrizioni degli strumenti portano con sé le proprie istruzioni; devi solo chiederle.

## Controlla che funzioni {#check-it-worked}

Chiedigli di ricordare qualcosa, poi chiedi a un'altra AI collegata se sa la stessa cosa. Se rispondono entrambe allo stesso modo, la connessione funziona: vedi [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa.
