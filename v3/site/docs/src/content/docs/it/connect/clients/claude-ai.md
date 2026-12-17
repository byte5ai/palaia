---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude"
description: "Collega Claude alla tua memoria condivisa."
---

L'app di Claude su Mac, Windows e telefono, e claude.ai — un connettore personalizzato

## Cosa serve prima {#what-has-to-be-true-first}

- **Se il tuo palaia è Privato:** Claude si collega da internet, quindi serve l'accesso al cloud. Attivalo nella configurazione o in Impostazioni › Accesso e login; la tua dashboard resta nella tua rete privata.
- **Se il tuo palaia è Cloud o Pubblico:** Claude accede a palaia con il tuo account, quindi l'accesso di palaia deve essere attivo. Se non lo è ancora, finisci di attivare l'accesso al cloud in Impostazioni › Accesso e login. Ogni piano (anche Free) può aggiungere palaia come connettore personalizzato.

## Quando l'accesso è attivo {#once-sign-in-is-on}

In Claude sul web o nell'app desktop, apri Customize → Connectors, clicca su Add, poi su Add custom connector (o Custom → Web) e aggiungi questo indirizzo. Quando te lo chiede, accedi con il tuo account palaia e consenti l'accesso.

```text
https://palaia.example.com/mcp/default
```

«default» nell'indirizzo è il profilo di strumenti predefinito di palaia, non una memoria. Include tutte le tue memorie, a meno che tu non lo cambi in Impostazioni › Avanzate.

Nella dashboard di palaia, il pulsante **Aggiungi a Claude** apre la finestra Add custom connector di Claude con il nome e questo indirizzo già compilati. Controlla entrambi e conferma; Claude non aggiunge nulla prima che tu lo faccia. Il pulsante compare quando l'accesso cloud è attivo.

## Insegnagli a consultare e salvare da solo {#teach-it-to-look-things-up-and-save-things-on-its-own}

I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); **Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano nel repository di palaia, in [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di memoria di palaia, come prompt `palaia-memory`.

Aggiungila come skill al tuo account Claude.

1. Scarica lo ZIP della skill: Scarica ZIP, accanto a essa nella pagina App di AI di palaia.
2. In claude.ai apri Customize → Skills, clicca su + → Create skill → Upload a skill e scegli lo ZIP.
3. Vale poi sul web, sul desktop, sul telefono e in Cowork — la memoria in sé ha ancora bisogno del connettore.

## Controlla che funzioni {#check-it-worked}

Chiedigli di ricordare qualcosa, poi chiedi a un'altra AI collegata se sa la stessa cosa. Se rispondono entrambe allo stesso modo, la connessione funziona: vedi [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa.
