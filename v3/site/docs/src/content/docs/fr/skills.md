---
title: La skill de palaia dans ton app d'IA
description: Comment chaque app d'IA reçoit la skill de palaia, le petit guide qui lui fait chercher dans la mémoire et enregistrer ce qui compte, et ce que tu fais dans chacune.
translated_from:
  _frontmatter: "8cdb14cbf3"
  _intro: "b3536ea2d5"
  every-connected-app-nothing-to-install: "cbedcbb0b9"
  claude-code-the-plugin: "61e705a301"
  claude-on-the-web-claude-desktop-mobile: "5b0f42b326"
  codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd: "607e78372d"
  apps-that-cannot-load-a-skill: "1d33b64cb4"
---

Connecter une app d'IA lui donne accès à la mémoire de palaia. La **skill** de
palaia lui apprend à se servir de cette mémoire toute seule : chercher avant de
répondre ou de décider, et enregistrer les décisions et les corrections sans
qu'on le lui demande. La skill principale s'appelle `palaia-memory` ; quelques
autres couvrent des tâches plus ciblées (enregistrer seulement, travailler avec
d'autres sessions d'IA, rapatrier une ancienne mémoire).

Toutes les apps reçoivent le même texte. D'où il vient dépend de l'app.

## Chaque app connectée : rien à installer {#every-connected-app-nothing-to-install}

palaia propose `palaia-memory` sur chaque connexion à une mémoire, comme
**prompt** MCP nommé `palaia-memory` et comme fichier
`skill://palaia-memory/SKILL.md`. Une app qui affiche les prompts MCP l'y
liste :

- **Claude Code** : tape `/mcp__<server>__palaia-memory`, où `<server>` est
  le nom que tu as donné à palaia en l'ajoutant (souvent `palaia`). La skill
  est chargée pour cette session.
- **Les autres apps** affichent les prompts dans un menu, sous forme de
  commandes slash, ou pas du tout. Cherche `palaia-memory` là où ton app
  liste ce qu'offre une connexion.

Un prompt est chargé quand tu le choisis, pas tout seul. Pour une app qui doit
toujours connaître la skill, installe-la comme ci-dessous.

## Claude Code : le plugin {#claude-code-the-plugin}

Le dépôt de palaia est une marketplace de plugins Claude Code. Le plugin
`palaia` apporte toutes les skills de palaia d'un coup :

```text
/plugin marketplace add byte5ai/palaia
/plugin install palaia@palaia
```

Ou dans un terminal :

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

Démarre ensuite une nouvelle session. Après une nouvelle version de palaia,
`/plugin marketplace update palaia` récupère les nouvelles versions.

Le plugin contient aussi `palaia-install`, le guide pas à pas qu'une IA suit
pour installer palaia pour toi.

## Claude sur le web, Claude Desktop, mobile {#claude-on-the-web-claude-desktop-mobile}

Les apps Claude partagent un seul réglage de skills sur ton compte Claude, et
elles prennent une skill sous forme de ZIP :

1. Dans le tableau de bord de palaia, ouvre **Apps d'IA**, choisis **Claude**
   ou **Claude Desktop**, ouvre **Installer la skill** et clique sur
   **Télécharger le ZIP**.
2. Dans claude.ai, ouvre **Customize → Skills**, clique sur **+ → Create skill →
   Upload a skill** et choisis le ZIP.

La skill s'applique alors partout où tu utilises ce compte Claude. Chaque
version de palaia fournit aussi les ZIP, un par skill, sur sa
[page de version](https://github.com/byte5ai/palaia/releases).

L'extension palaia de Claude Desktop (le fichier `.mcpb`) déclare aussi
`palaia-memory` comme prompt.

## Codex, ChatGPT, Gemini CLI et les autres apps qui lisent `SKILL.md` {#codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd}

Ces apps lisent une skill depuis un dossier : un dossier qui porte le nom de la
skill, avec son `SKILL.md` dedans. Dans le tableau de bord de palaia, ouvre
**Apps d'IA**, choisis l'app et utilise **Copier la skill** ou
**Télécharger SKILL.md** ; les étapes pour cette app sont juste à côté.
[Connecter ton IA](/connect/) donne les mêmes étapes, app par app.

## Les apps qui ne peuvent pas charger de skill {#apps-that-cannot-load-a-skill}

Certaines apps (Grok, LM Studio) se connectent à palaia mais n'ont aucun
endroit où mettre une skill. La mémoire y fonctionne quand même : demande à
l'app de chercher ou d'enregistrer quelque chose, ou mets les consignes dans
les instructions du modèle.
