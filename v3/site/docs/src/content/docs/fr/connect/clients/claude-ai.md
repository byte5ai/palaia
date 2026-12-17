---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude"
description: "Connecte Claude à ta mémoire partagée."
---

L'app Claude sur Mac, Windows et téléphone, et claude.ai — un connecteur personnalisé

## Ce qu'il faut d'abord {#what-has-to-be-true-first}

- **Si ton palaia est en mode Privé :** Claude se connecte depuis Internet, il faut donc l'accès cloud. Active-le dans la configuration ou dans Réglages › Accès et connexion ; ton tableau de bord reste sur ton réseau privé.
- **Si ton palaia est en mode Cloud ou Public :** Claude se connecte à palaia avec ton compte, donc la connexion de palaia doit être activée. Si elle ne l'est pas encore, termine l'activation de l'accès cloud dans Réglages › Accès et connexion. Tous les forfaits (Free compris) peuvent ajouter palaia comme connecteur personnalisé.

## Une fois la connexion activée {#once-sign-in-is-on}

Dans Claude sur le web ou dans l'app de bureau, ouvre Customize → Connectors, clique sur Add, puis sur Add custom connector (ou Custom → Web), et ajoute cette adresse. Quand il te le demande, connecte-toi avec ton compte palaia et autorise l'accès.

```text
https://palaia.example.com/mcp/default
```

« default » dans l'adresse est le profil d'outils par défaut de palaia, pas une mémoire. Il inclut toutes tes mémoires, sauf si tu changes cela dans Réglages › Avancé.

Dans le tableau de bord de palaia, le bouton **Ajouter à Claude** ouvre la boîte de dialogue Add custom connector de Claude, avec le nom et cette adresse déjà remplis. Vérifie les deux et confirme ; Claude n'ajoute rien avant que tu le fasses. Le bouton apparaît dès que l'accès cloud est activé.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Ajoute-la comme skill à ton compte Claude.

1. Télécharge le ZIP de la skill : Télécharger le ZIP, à côté d'elle sur la page Apps d'IA de palaia.
2. Dans claude.ai, ouvre Customize → Skills, clique sur + → Create skill → Upload a skill et choisis le ZIP.
3. Elle s'applique alors sur le web, sur ordinateur, sur mobile et dans Cowork — la mémoire elle-même a toujours besoin du connecteur.

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.
