---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT"
description: "Connecte ChatGPT à ta mémoire partagée."
---

ChatGPT sur le web se connecte via l'adresse cloud de ton propre hub.

Sur le même réseau privé que ton hub, utilise [ChatGPT desktop / Codex](/connect/clients/codex/) pour un accès direct. Les étapes ci-dessous concernent ChatGPT sur le web.

## Ce qu'il faut d'abord {#what-has-to-be-true-first}

- **Si ton palaia est en mode Privé :** ChatGPT se connecte depuis Internet, il faut donc l'accès cloud. Active-le dans la configuration ou dans Réglages › Accès et connexion ; ton tableau de bord reste sur ton réseau privé.
- **Si ton palaia est en mode Cloud ou Public :** ChatGPT se connecte à palaia avec ton compte, donc la connexion de palaia doit être activée. Si elle ne l'est pas encore, termine l'activation de l'accès cloud dans Réglages › Accès et connexion. Pour enregistrer des notes via la connexion web, il faut un espace de travail ChatGPT Business, Enterprise ou Edu, où un admin doit peut-être ajouter palaia ou te le permettre. Avec Pro, ChatGPT peut seulement consulter ; OpenAI ne mentionne pas Plus, Go ni Free (centre d'aide OpenAI, vérifié le 2026-11-28).

## Une fois la connexion activée {#once-sign-in-is-on}

Dans ChatGPT, ajoute un connecteur personnalisé avec cette adresse. Quand il te le demande, connecte-toi avec ton compte palaia et autorise l'accès.

```text
https://palaia.example.com/mcp/default
```

« default » dans l'adresse est le profil d'outils par défaut de palaia, pas une mémoire. Il inclut toutes tes mémoires, sauf si tu changes cela dans Réglages › Avancé.

## Lui apprendre à chercher et à enregistrer tout seul {#teach-it-to-look-things-up-and-save-things-on-its-own}

Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire de palaia, sous forme du prompt `palaia-memory`.

Les skills et les connecteurs vivent dans un seul répertoire de plugins, partagé avec Codex.

1. Enregistre SKILL.md dans un dossier qui porte le nom de la skill.
2. Ajoute-la au répertoire de plugins que ChatGPT et Codex partagent.
3. La mémoire elle-même a toujours besoin du connecteur, et y enregistrer des notes dépend de ton abonnement ChatGPT.

## Vérifier que ça marche {#check-it-worked}

Avec l'accès en écriture, demande à ChatGPT d'enregistrer une note de test et de la relire. Avec Pro, demande-lui de chercher dans palaia et de rapporter le résultat, même si la recherche ne trouve rien.
