---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Code CLI"
description: "Connecte Claude Code CLI à ta mémoire partagée."
---

Durée : environ un collage · 1 min.

## Se connecter avec ton compte palaia {#sign-in-with-your-palaia-account}

Une fois l'accès cloud activé, Claude Code CLI peut se connecter avec ton compte palaia dans le navigateur, sans clé à copier. Colle ceci dans un terminal et appuie sur Entrée :

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia https://palaia.example.com/mcp/default/
claude mcp login palaia
```

La page **Apps d'IA** du tableau de bord l'affiche avec l'adresse publique de ton hub à la place de `https://palaia.example.com`. Une fenêtre de navigateur s'ouvre : connecte-toi et choisis **Autoriser**. Si aucune ne s'ouvre, le terminal affiche le lien à ouvrir toi-même.

La page **Apps d'IA** indique « En attente de Claude Code CLI … » jusqu'à ce que la connexion soit faite, puis **Connecté** avec l'heure à laquelle Claude Code CLI s'est connecté. Elle propose ensuite **Reconnecter**, pour un autre ordinateur ou après avoir retiré palaia de Claude Code CLI, et **Se déconnecter**.

Les lignes « No MCP server named palaia » sont normales. Pas de terminal ouvert ? Dans l'onglet Code de l'app Claude, choisis Terminal (Ctrl+`). Il affiche « command not found: claude » ? Installe d'abord Claude Code pour le terminal : code.claude.com/docs/en/setup

Tu as déjà ajouté palaia à Claude Code, pour un seul dossier ? Colle ceci une fois aussi dans ce dossier, sinon Claude Code y garde l'ancienne configuration.

## Ou utiliser une clé d'accès {#or-use-an-access-key}

Sans accès cloud, ou si tu préfères utiliser une clé, colle plutôt ceci dans un terminal. Comme pour la connexion par compte, cela retire d'abord une ancienne entrée palaia, donc ça marche aussi pour une nouvelle clé. Avec l'accès cloud activé, la page **Apps d'IA** propose la clé sous **Plus d'options** › **Utiliser plutôt une clé d'accès**.

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
```

Remplace `<paste-your-token>` par la clé que le tableau de bord affiche quand tu cliques sur **Créer une clé d'accès** sur sa page **Apps d'IA** — elle n'est affichée qu'une fois, copie-la donc à ce moment-là. Chaque requête en a besoin ; sans elle, le hub refuse l'outil. Remplace `http://palaia.local:8420` par l'adresse de ton hub, celle à laquelle tu ouvres le tableau de bord (souvent `http://palaia` après une installation avec `get.palaia.ai`). Ou copie la ligne depuis la page **Apps d'IA**, où les deux sont déjà remplies.

Les lignes « No MCP server named palaia » sont normales. Pas de terminal ouvert ? Dans l'onglet Code de l'app Claude, choisis Terminal (Ctrl+`). Il affiche « command not found: claude » ? Installe d'abord Claude Code pour le terminal : code.claude.com/docs/en/setup

Tu as déjà ajouté palaia à Claude Code, pour un seul dossier ? Colle ceci une fois aussi dans ce dossier, sinon Claude Code y garde l'ancienne configuration.

## Ou demande-le-lui simplement {#or-just-ask-it}

Si tu préfères ne pas toucher au terminal, colle ceci à l'IA elle-même et laisse-la se configurer toute seule :

```text
Connecte Claude Code à ma mémoire palaia pour tous mes dossiers. Exécute ces commandes dans un terminal, l'une après l'autre (un message « No MCP server named palaia » est normal) :
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
Dis-moi ensuite si la dernière affiche Connected.
```

Ici aussi : remplace `<paste-your-token>` par ta clé et l'adresse par celle de ton hub.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Installe le plugin de palaia : il apporte toutes les skills de palaia en une étape.

1. Dans Claude Code, ajoute la marketplace de palaia : /plugin marketplace add byte5ai/palaia
2. Installe le plugin : /plugin install palaia@palaia — ou lance la commande ci-dessous dans un terminal.
3. Démarre une nouvelle session ; les skills se chargent toutes seules quand une tâche en a besoin. Après une nouvelle version de palaia, /plugin marketplace update palaia récupère les nouvelles versions.
4. Sans le plugin : crée ~/.claude/skills/<nom>/ et enregistres-y SKILL.md, un dossier par skill. Ou tape /mcp__<server>__palaia-memory pour charger la principale depuis la connexion mémoire de palaia pour une session.

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.

## Lui parler depuis Telegram {#talk-to-it-from-telegram}

Une session Claude Code en cours peut aussi recevoir les messages d'un chat Telegram et y répondre : dirige le chat vers **Une session Claude Code** et démarre Claude Code avec le plugin `palaia-channel`. [Telegram](/telegram/#talk-to-a-claude-code-session) donne les étapes.

Dans une organisation avec un forfait claude.ai Team ou Enterprise, ou une organisation Console avec des réglages gérés, un admin peut autoriser le plugin pour tout le monde au lieu du flag de développement : ajoute-le à `allowedChannelPlugins` dans les réglages gérés de Claude Code, avec `channelsEnabled` activé. Cette liste remplace celle d'Anthropic, garde-y donc les plugins de canal officiels qu'utilisent tes membres.

```json
{
  "channelsEnabled": true,
  "allowedChannelPlugins": [
    { "marketplace": "palaia", "plugin": "palaia-channel" }
  ]
}
```

Les membres le démarrent ensuite avec `claude --channels plugin:palaia-channel@palaia` ([Claude Code channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).
