---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT desktop / Codex"
description: "Connecte Codex à ta mémoire partagée."
---

## Se connecter depuis l'app de bureau {#connect-from-the-desktop-app}

Sur l'ordinateur où tourne ChatGPT, ouvre ton tableau de bord palaia et choisis **ChatGPT desktop / Codex**. Copie l'URL du jeu d'outils que tu veux utiliser.

1. Dans ChatGPT, ouvre **Settings › MCP servers** et choisis **Add server**. Si palaia y figure déjà, modifie plutôt son entrée.
2. Nomme le serveur **palaia**, choisis **Streamable HTTP** et colle l'URL.
3. Si le tableau de bord propose la connexion dans le navigateur, choisis **Save**, puis **Restart**. À côté de palaia, choisis **Authenticate** et autorise l'accès dans ton navigateur. Si tu annules, choisis à nouveau **Authenticate**.
4. Si le tableau de bord te demande de créer une clé d'accès, fais-le d'abord. Sous **Headers**, choisis **Add header**, saisis `Authorization` comme nom et colle la valeur complète, `Bearer ` compris. Laisse **Bearer token env var** vide. Choisis **Save**, puis **Restart**.

Ouvre une nouvelle conversation Codex locale et fais le [test de connexion](#check-it-worked). Avec un accès en lecture seule, demande plutôt à Codex de chercher dans palaia. Si **MCP servers** n'apparaît pas, mets ChatGPT à jour et vérifie tes droits dans l'espace de travail.

## Configurer la connexion avec le fichier de réglages {#set-up-the-connection-with-the-settings-file}

Pour la configurer à la main, crée une clé d'accès dans palaia (s'il propose la connexion dans le navigateur, choisis d'abord **Plus d'options** › **Utiliser plutôt une clé d'accès**), puis ouvre l'onglet **Fichier de réglages**.

1. Dans l'app de bureau, passe à Codex. Dans Settings › Configuration, choisis User config et ouvre `config.toml`.
2. Colle ces réglages dans ce fichier et enregistre-le. Si palaia y figure déjà, remplace seulement son entrée de serveur.
3. Redémarre ChatGPT et lance une conversation Codex locale (aussi avec Free et Go).

```toml
[mcp_servers.palaia]
url = "http://palaia.local:8420/mcp/default"
http_headers = { Authorization = "Bearer <paste-your-token>" }

```

Garde la clé dans tes réglages locaux. Tu peux coller sans risque le prompt de test dans la conversation.

ChatGPT peut joindre ton hub via ton réseau privé. Pour la connexion cloud, vois [ChatGPT sur le web](/connect/clients/chatgpt/).

## Codex CLI {#codex-cli}

Colle ceci dans un terminal où l'outil est déjà installé. Cela ajoute la connexion.

```bash
export PALAIA_TOKEN=<paste-your-token>
codex mcp add palaia --url http://palaia.local:8420/mcp/default --bearer-token-env-var PALAIA_TOKEN
```

Remplace `<paste-your-token>` par la clé que le tableau de bord affiche quand tu cliques sur **Créer une clé d'accès** sur sa page **Apps d'IA** — elle n'est affichée qu'une fois, copie-la donc à ce moment-là. Chaque requête en a besoin ; sans elle, le hub refuse l'outil. Remplace `http://palaia.local:8420` par l'adresse de ton hub, celle à laquelle tu ouvres le tableau de bord (souvent `http://palaia` après une installation avec `get.palaia.ai`). Ou copie la ligne depuis la page **Apps d'IA**, où les deux sont déjà remplies.

La ligne export ne définit la clé que dans ce terminal, et Codex la lit à chaque démarrage. Ajoute aussi cette ligne au fichier de démarrage de ton shell (par exemple ~/.zshrc ou ~/.bashrc), sinon Codex perd la connexion dans le terminal suivant.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Codex lit les Agent Skills dans son propre répertoire de skills.

1. Enregistre SKILL.md dans un dossier qui porte le nom de la skill.
2. Déplace ce dossier dans le répertoire de skills que lit Codex (partagé avec les plugins ChatGPT depuis juillet 2026 — la documentation de ta version de Codex donne le chemin exact).
3. Démarre une nouvelle session Codex et la skill est disponible.

## Vérifier que ça marche {#check-it-worked}

```text
Enregistre dans palaia une note de test avec un titre unique commençant par "Palaia connection check" et une courte phrase unique. Relis la note enregistrée depuis palaia et cite-moi cette phrase.
```
