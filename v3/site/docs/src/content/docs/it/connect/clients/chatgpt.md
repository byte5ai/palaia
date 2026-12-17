---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT"
description: "Collega ChatGPT alla tua memoria condivisa."
---

ChatGPT sul web si collega tramite l'indirizzo cloud del tuo hub.

Sulla stessa rete privata del tuo hub, usa [ChatGPT desktop / Codex](/connect/clients/codex/) per l'accesso diretto. I passaggi qui sotto sono per ChatGPT sul web.

## Cosa serve prima {#what-has-to-be-true-first}

- **Se il tuo palaia è Privato:** ChatGPT si collega da internet, quindi serve l'accesso al cloud. Attivalo nella configurazione o in Impostazioni › Accesso e login; la tua dashboard resta nella tua rete privata.
- **Se il tuo palaia è Cloud o Pubblico:** ChatGPT accede a palaia con il tuo account, quindi l'accesso di palaia deve essere attivo. Se non lo è ancora, finisci di attivare l'accesso al cloud in Impostazioni › Accesso e login. Per salvare note con la connessione web serve uno spazio di lavoro ChatGPT Business, Enterprise o Edu, dove forse un admin deve aggiungere palaia o consentirtelo. Con Pro ChatGPT può solo consultare; OpenAI non cita Plus, Go né Free (centro assistenza OpenAI, verificato il 2026-11-28).

## Quando l'accesso è attivo {#once-sign-in-is-on}

In ChatGPT, aggiungi un connettore personalizzato con questo indirizzo. Quando te lo chiede, accedi con il tuo account palaia e consenti l'accesso.

```text
https://palaia.example.com/mcp/default
```

«default» nell'indirizzo è il profilo di strumenti predefinito di palaia, non una memoria. Include tutte le tue memorie, a meno che tu non lo cambi in Impostazioni › Avanzate.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); **Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano nel repository di palaia, in [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di memoria di palaia, come prompt `palaia-memory`.

Skill e connettori stanno in un'unica cartella dei plugin, condivisa con Codex.

1. Salva SKILL.md in una cartella con il nome della skill.
2. Aggiungila alla cartella dei plugin che ChatGPT e Codex condividono.
3. La memoria in sé ha ancora bisogno del connettore, e salvare note attraverso di esso dipende dal tuo piano ChatGPT.

## Controlla che funzioni {#check-it-worked}

Con l'accesso in scrittura, chiedi a ChatGPT di salvare una nota di prova e di rileggerla. Con Pro, chiedigli di cercare in palaia e di riferirti il risultato, anche quando la ricerca non trova nulla.
