---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Une autre app d'IA"
description: "Connecte Une autre app d'IA à ta mémoire partagée."
---

Durée : environ quelques minutes.

## Copier une ligne {#copy-one-line}

Là où ton app ajoute un serveur par son adresse, saisis la première ligne comme adresse et la deuxième comme en-tête qu'elle envoie avec chaque requête.

```text
http://palaia.local:8420/mcp/default
Authorization: Bearer <paste-your-token>
```

Remplace `<paste-your-token>` par la clé que le tableau de bord affiche quand tu cliques sur **Créer une clé d'accès** sur sa page **Apps d'IA** — elle n'est affichée qu'une fois, copie-la donc à ce moment-là. Chaque requête en a besoin ; sans elle, le hub refuse l'outil. Remplace `http://palaia.local:8420` par l'adresse de ton hub, celle à laquelle tu ouvres le tableau de bord (souvent `http://palaia` après une installation avec `get.palaia.ai`). Ou copie la ligne depuis la page **Apps d'IA**, où les deux sont déjà remplies.

## Ou demande-le-lui simplement {#or-just-ask-it}

Si tu préfères ne pas toucher au terminal, colle ceci à l'IA elle-même et laisse-la se configurer toute seule :

```text
Connecte-toi comme serveur MCP à mon hub palaia :
http://palaia.local:8420/mcp/default
Envoie l'en-tête "Authorization: Bearer <paste-your-token>" avec chaque requête.
Fais ensuite une recherche de test et dis-moi ce que tu as trouvé.
```

Ici aussi : remplace `<paste-your-token>` par ta clé et l'adresse par celle de ton hub.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Si ton outil lit des dossiers SKILL.md (une quarantaine le font), ces fichiers marchent tels quels : un dossier par skill, avec SKILL.md dedans, dans le répertoire que ton outil analyse. Sinon, la mémoire fonctionne quand même sans eux.

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.
