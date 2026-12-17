---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Desktop"
description: "Connecte Claude Desktop à ta mémoire partagée."
---

L'app Claude sur un ordinateur de ton réseau privé — une extension à télécharger en un clic

Nécessaire seulement sans accès cloud. Avec l'accès cloud activé, utilise plutôt le connecteur [Claude](/connect/clients/claude-ai/).

## Télécharger et ouvrir {#download-and-open-it}

1. Ouvre la page **Apps d'IA** de ton tableau de bord, choisis Claude Desktop et clique sur **Télécharger l'extension**. Elle crée un fichier adressé à ton propre hub, il n'y a donc rien à taper ni à coller.
2. Ouvre le fichier téléchargé. L'outil le reconnaît et te demande de confirmer la connexion.
3. Confirme. Sans connexion par compte, tu es connecté.
4. Avec la connexion de palaia activée (c'est le cas dès que l'accès cloud est activé), l'extension ne contient pas de clé : la première fois que Claude Desktop utilise palaia, une fenêtre de navigateur s'ouvre. Connecte-toi avec ton compte palaia et choisis **Autoriser**.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Ajoute-la comme skill à ton compte Claude — Claude Desktop l'utilise aussi.

1. Télécharge le ZIP de la skill : Télécharger le ZIP, à côté d'elle sur la page Apps d'IA de palaia.
2. Dans claude.ai, ouvre Customize → Skills, clique sur + → Create skill → Upload a skill et choisis le ZIP.
3. Claude Desktop la reprend avec le même compte — la mémoire elle-même a toujours besoin de l'extension.

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.
