---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Antigravity / Gemini CLI"
description: "Connecte Antigravity / Gemini CLI à ta mémoire partagée."
---

Durée : environ une commande · 1 min.

## Copier une ligne {#copy-one-line}

Ajoute l'entrée `palaia` dans `~/.gemini/settings.json`, à l'intérieur de sa section `mcpServers` (ajoute cette section si le fichier n'en a pas), puis redémarre Gemini CLI.

```text
# add to ~/.gemini/settings.json under "mcpServers"
{"palaia": {"httpUrl": "http://palaia.local:8420/mcp/default", "headers": {"Authorization": "Bearer <paste-your-token>"}}}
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

## Ou enregistrer un fichier {#or-save-a-file}

Ceci est un `~/.gemini/settings.json` complet qui ne contient que palaia. Ne l'utilise que si ce fichier ne contient encore rien d'autre : enregistré là, il remplace tout ce qui s'y trouve. Sinon, ajoute l'entrée ci-dessus au fichier que tu as déjà.

```json
{
  "mcpServers": {
    "palaia": {
      "httpUrl": "http://palaia.local:8420/mcp/default",
      "headers": {
        "Authorization": "Bearer <paste-your-token>"
      }
    }
  }
}

```

Ici aussi : remplace `<paste-your-token>` par ta clé et l'adresse par celle de ton hub.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Gemini CLI prend en charge les Agent Skills.

1. Enregistre SKILL.md dans un dossier qui porte le nom de la skill.
2. Mets ce dossier dans le répertoire de skills que lit ta version de Gemini CLI (sa documentation donne le chemin).
3. Démarre une nouvelle session pour qu'elle soit prise en compte.

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.
