---
title: La skill di palaia nella tua app di AI
description: Come ogni app di AI riceve la skill di palaia, la breve guida che le fa consultare la memoria e salvare ciò che conta, e che cosa fai tu in ciascuna.
translated_from:
  _frontmatter: "8cdb14cbf3"
  _intro: "b3536ea2d5"
  every-connected-app-nothing-to-install: "cbedcbb0b9"
  claude-code-the-plugin: "61e705a301"
  claude-on-the-web-claude-desktop-mobile: "5b0f42b326"
  codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd: "607e78372d"
  apps-that-cannot-load-a-skill: "1d33b64cb4"
---

Collegare un'app di AI le dà la memoria di palaia. La **skill** di palaia le
insegna a usare quella memoria da sola: consultarla prima di rispondere o
decidere, e salvare decisioni e correzioni senza che tu lo chieda. La skill
principale si chiama `palaia-memory`; alcune altre coprono compiti più
ristretti (solo salvare, lavorare insieme ad altre sessioni di AI, portare
qui una vecchia memoria).

Ogni app riceve lo stesso testo. Da dove arriva dipende dall'app.

## Ogni app collegata: niente da installare {#every-connected-app-nothing-to-install}

palaia offre `palaia-memory` su ogni connessione di memoria, come **prompt**
MCP chiamato `palaia-memory` e come file `skill://palaia-memory/SKILL.md`.
Un'app che mostra i prompt MCP la elenca lì:

- **Claude Code**: scrivi `/mcp__<server>__palaia-memory`, dove `<server>` è
  il nome che hai dato a palaia quando l'hai aggiunto (spesso `palaia`). La
  skill viene caricata per quella sessione.
- **Altre app** mostrano i prompt in un menu, come comandi con la barra, o
  per niente. Cerca `palaia-memory` dove la tua app elenca ciò che offre una
  connessione.

Un prompt si carica quando lo scegli, non da solo. Per un'app che deve
conoscere sempre la skill, installala come descritto qui sotto.

## Claude Code: il plugin {#claude-code-the-plugin}

Il repository di palaia è un marketplace di plugin per Claude Code. Il plugin
`palaia` porta tutte le skill di palaia in un colpo solo:

```text
/plugin marketplace add byte5ai/palaia
/plugin install palaia@palaia
```

Oppure in un terminale:

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

Poi avvia una nuova sessione. Dopo una nuova versione di palaia,
`/plugin marketplace update palaia` scarica le nuove versioni.

Il plugin contiene anche `palaia-install`, la guida passo dopo passo che
un'AI segue per configurare palaia per te.

## Claude sul web, Claude Desktop, telefono {#claude-on-the-web-claude-desktop-mobile}

Le app di Claude condividono un'unica impostazione delle skill sul tuo
account Claude, e accettano una skill come ZIP:

1. Nella dashboard di palaia apri **App di AI**, scegli **Claude** o **Claude
   Desktop**, apri **Installa la skill** e clicca su **Scarica ZIP**.
2. In claude.ai apri **Customize → Skills**, clicca su **+ → Create skill →
   Upload a skill** e scegli lo ZIP.

La skill vale poi ovunque usi quell'account Claude. Ogni release di palaia
contiene anche gli ZIP, uno per skill, nella sua
[pagina della release](https://github.com/byte5ai/palaia/releases).

Anche l'estensione palaia di Claude Desktop (il file `.mcpb`) dichiara
`palaia-memory` come prompt.

## Codex, ChatGPT, Gemini CLI e altre app che leggono `SKILL.md` {#codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd}

Queste app leggono una skill da una cartella: una cartella con il nome della
skill, con dentro il suo `SKILL.md`. Nella dashboard di palaia apri **App di
AI**, scegli l'app e usa **Copia la skill** o **Scarica SKILL.md**; i
passaggi per quell'app sono proprio lì accanto. [Collega la tua AI](/connect/)
ha gli stessi passaggi per ogni app.

## App che non possono caricare una skill {#apps-that-cannot-load-a-skill}

Alcune app (Grok, LM Studio) si collegano a palaia ma non hanno un posto per
una skill. La memoria lì funziona comunque: chiedi all'app di cercare o
salvare qualcosa, oppure aggiungi queste indicazioni alle istruzioni del modello.
