---
title: Pour les développeurs
description: Le format des fichiers, le protocole de connexion et le SDK pour créer ton propre outil, soit les détails techniques que ce guide laisse de côté ailleurs.
translated_from:
  _frontmatter: "61536d2d7d"
  _intro: "da442d95c5"
  the-memorys-file-format: "9b6a2b522c"
  the-connection-protocol: "6304184cfc"
  building-an-add-on: "6dfe84fe57"
  automating-and-reacting-to-activity: "6796d0fde8"
  coming-from-the-previous-version: "688320bcfd"
  running-the-server-yourself: "5a5ded3de3"
---

Le reste de ce site est écrit volontairement pour les personnes qui
utilisent palaia. Cette page est l'exception : elle s'adresse à celles et
ceux qui développent avec palaia, l'étendent, ou sont simplement curieux de
savoir ce qui se passe vraiment derrière les explications simples des
autres pages.

## Le format des fichiers d'une mémoire {#the-memorys-file-format}

Ce que ce guide appelle une mémoire, la documentation technique l'appelle
un `vault` : un dossier de fichiers Markdown avec un petit bloc YAML en haut
de chacun, des notes qui se lient entre elles par leur nom avec
`[[Note name]]`, et l'ensemble versionné avec `git`. Le format complet et
normatif (chaque champ, chaque règle qui rend un fichier valide) se trouve
dans le dépôt :

- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs) : le
  format lui-même est entièrement spécifié dans le fichier nommé
  `vault-format.md` à cet endroit.
- [`v3/decisions/`](https://github.com/byte5ai/palaia/tree/main/v3/decisions)
  : les décisions consignées qui le sous-tendent, y compris pourquoi il a
  été conçu de zéro (clean-room) plutôt que dérivé du code d'un projet
  existant.

Comme ce ne sont que des fichiers, tu peux lire une mémoire, l'exploiter
avec des scripts ou la versionner avec des outils ordinaires : rien de tout
cela n'exige que le code de palaia tourne.

## Le protocole de connexion {#the-connection-protocol}

Chaque outil d'IA de [Connecter ton IA](/connect/) parle à palaia via `MCP`
(le Model Context Protocol), un standard ouvert, commun à plusieurs
éditeurs, qui décrit comment un outil d'IA découvre et appelle des outils.
Ce n'est pas propre à palaia. Tout ce qui le parle peut se connecter, y
compris un outil que tu écris toi-même ; voir
[Une autre app d'IA](/connect/clients/generic/) pour les détails de
connexion de base dont un nouveau client a besoin.

La connexion des outils qui se connectent depuis l'extérieur de ton propre
réseau suit le flux standard `OAuth 2.1`. Là encore, ce n'est pas une
invention de palaia : toute bibliothèque cliente qui le parle déjà
fonctionne sans code spécifique à palaia.

Quelques détails sur lesquels tombe l'auteur d'un client :

- La principale façon de se connecter est un ID client qui est l'adresse
  `https://` du document de métadonnées publié par le client lui-même,
  comme le font Claude, Claude Code et ChatGPT. L'enregistrement dynamique
  des clients fonctionne toujours, conservé pour les clients plus anciens.
- Chaque client qui se connecte ainsi est un client public, avec `PKCE` et
  sans secret ni clé propre. Un document de métadonnées qui liste des
  `token_endpoint_auth_methods_supported` doit y inclure `none` (sans cette
  liste, il ne doit pas nommer un autre `token_endpoint_auth_method`) ; une
  demande de connexion qui envoie quand même un secret reçoit
  `invalid_client`.
- La seule exception est un client machine que l'opérateur du serveur
  configure avec
  `palaia oauth machine-client --name <name> --profile <tool set>` (par
  exemple `default` pour `/mcp/default`) : il reçoit un secret et se
  connecte avec le grant `client_credentials`, lié à cette seule
  connexion, sans qu'une personne ait à se connecter.
- palaia n'émet et n'accepte un `refresh_token` que pour un client dont
  l'enregistrement inclut ce grant, ou qui ne nomme aucun `grant_types`.
  Sans lui, le client se reconnecte quand son jeton d'accès expire (au
  bout de 15 minutes par défaut).
- Les détails de connexion d'une adresse de connexion sont publiés à
  `/.well-known/oauth-protected-resource/mcp/<tool set>`, et chaque adresse
  de connexion répond avec ou sans barre oblique à la fin.

## Créer un module {#building-an-add-on}

Les outils de la marketplace sont construits avec un petit SDK installable
séparément. Il ne dépend pas du code du hub, donc il reste utilisable même
si tu ne fais pas tourner le serveur de palaia. Il couvre ce qu'un outil
déclare sur lui-même (ce dont il a besoin de la part d'un utilisateur, ce
qu'il a le droit de toucher) et les vérifications qu'une fiche doit passer
à la soumission, y compris le même contrôle de langage simple que tout ce
site cherche à respecter.

- [`v3/sdk/`](https://github.com/byte5ai/palaia/tree/main/v3/sdk) : le SDK
  lui-même, le paquet `palaia-addon-sdk` avec sa commande `palaia-addon`.
  Il n'est pas encore publié ; en attendant, lance-le depuis une copie
  locale du dépôt avec `uv run --project v3/sdk palaia-addon --help`.
- [`v3/docs/addon-submission.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/addon-submission.md)
  : le processus de soumission de bout en bout.

## Automatiser et réagir à l'activité {#automating-and-reacting-to-activity}

Tout ce qui se passe dans un hub (une note enregistrée, une proposition
créée, une session qui se connecte) est publié sous forme d'événement
auquel un script ou une automatisation peut réagir, y compris par des
messages sortants vers un autre système. La forme des événements et le
sous-ensemble sûr de conditions qu'une automatisation peut exprimer (jamais
un langage de script général : c'est une limite voulue) sont documentés
dans
[`v3/docs/events.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).

## Si tu viens de la version précédente {#coming-from-the-previous-version}

La version précédente est retirée : elle ne reçoit plus de nouvelles
fonctions, et seul un correctif critique (sécurité, perte de données, une
version cassée) peut encore arriver sur sa propre branche séparée. Si tu
en es utilisateur, commence plutôt par le
[guide de migration](https://github.com/byte5ai/palaia/blob/main/v3/docs/migrate-from-v2.md) :
il explique ce qui est repris, ce qui change et ce que cette version ne
fait pas encore.

## Faire tourner le serveur toi-même {#running-the-server-yourself}

Le hub lui-même, le programme que documente tout ce site, est open source.
Sa propre documentation technique, ses notes d'architecture et l'ensemble
complet des spécifications qui ont servi à le construire se trouvent dans le
dossier `v3/` du dépôt :

- [`v3/MASTERPLAN.md`](https://github.com/byte5ai/palaia/blob/main/v3/MASTERPLAN.md)
  : ce qu'il est et pourquoi il est construit ainsi.
- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs) : la
  référence propre à chaque sous-système.
- [`v3/specs/`](https://github.com/byte5ai/palaia/tree/main/v3/specs) : les
  lots de travail, si tu veux l'historique complet d'une décision plutôt
  que son seul résultat.
