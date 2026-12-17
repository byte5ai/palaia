---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Grok"
description: "Connecte Grok à ta mémoire partagée."
---

Connecteurs `MCP` personnalisés (bring-your-own) — web, iOS et Android

## Ce qu'il faut d'abord {#what-has-to-be-true-first}

- **Si ton palaia est en mode Privé :** Grok se connecte depuis Internet, il faut donc l'accès cloud. Active-le dans la configuration ou dans Réglages › Accès et connexion ; ton tableau de bord reste sur ton réseau privé.
- **Si ton palaia est en mode Cloud ou Public :** Grok se connecte à palaia avec ton compte, donc la connexion de palaia doit être activée. Si elle ne l'est pas encore, termine l'activation de l'accès cloud dans Réglages › Accès et connexion. Connecte-toi depuis le web, iOS ou Android dès que l'accès cloud est activé.

## Une fois la connexion activée {#once-sign-in-is-on}

Dans Grok, ajoute un connecteur personnalisé avec cette adresse. Quand il te le demande, connecte-toi avec ton compte palaia et autorise l'accès.

```text
https://palaia.example.com/mcp/default
```

« default » dans l'adresse est le profil d'outils par défaut de palaia, pas une mémoire. Il inclut toutes tes mémoires, sauf si tu changes cela dans Réglages › Avancé.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Grok connecte des serveurs `MCP` personnalisés, mais ne charge pas de paquets SKILL.md : il n'y a donc rien à installer ici. La mémoire fonctionne quand même — les descriptions des outils portent leurs propres consignes ; il suffit de les demander.

## Vérifier que ça marche {#check-it-worked}

Demande-lui de retenir quelque chose, puis demande à une autre IA connectée si elle sait la même chose. Si les deux répondent pareil, la connexion fonctionne — vois [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet.
