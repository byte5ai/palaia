---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "LM Studio"
description: "Connecte LM Studio à ta mémoire partagée."
---

Durée : environ une commande · 1 min.

## Copier une ligne {#copy-one-line}

Dans LM Studio, ouvre `mcp.json` (Program › mcp.json) et ajoute l'entrée `palaia` à l'intérieur de sa section `mcpServers`.

```text
# LM Studio → Program → mcp.json
{"mcpServers": {"palaia": {"type": "streamable-http", "url": "http://palaia.local:8420/mcp/default", "headers": {"Authorization": "Bearer <paste-your-token>"}}}}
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

Ceci est un `mcp.json` complet qui ne contient que palaia. Ne l'utilise que si ce fichier ne contient encore rien d'autre : enregistré là, il remplace tout ce qui s'y trouve. Sinon, ajoute l'entrée ci-dessus au fichier que tu as déjà.

```json
{
  "mcpServers": {
    "palaia": {
      "type": "streamable-http",
      "url": "http://palaia.local:8420/mcp/default",
      "headers": {
        "Authorization": "Bearer <paste-your-token>"
      }
    }
  }
}

```

Ici aussi : remplace `<paste-your-token>` par ta clé et l'adresse par celle de ton hub.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

LM Studio est un hôte `MCP`, pas un chargeur de skills — il n'a aucun endroit où mettre un SKILL.md. La mémoire fonctionne quand même ; mets les mêmes consignes dans le prompt système du modèle, ou demande-les directement.

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.
