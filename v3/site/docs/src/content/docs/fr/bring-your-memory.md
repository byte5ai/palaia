---
title: Rapatrier ta mémoire existante
description: Transfère dans palaia ce dont se souviennent déjà tes outils d'IA et tes apps de notes. Le plus simple est de le demander à ton IA.
translated_from:
  _frontmatter: "5de1c9086a"
  _intro: "a9af8b58c5"
  the-easiest-way-ask-your-ai: "570b09613e"
  what-you-can-count-on: "7a2437a1c5"
  four-ways-in: "c95f0c73ec"
  every-source: "82fd4c14db"
---

Tes outils d'IA et tes apps de notes en savent déjà beaucoup sur toi et
sur ton travail. palaia peut en rapatrier l'essentiel, depuis plusieurs
outils à la fois, sans rien y changer.

## Le plus simple : demande à ton IA {#the-easiest-way-ask-your-ai}

Ouvre n'importe quelle app d'IA connectée à palaia et dis :

> rapatrie mon ancienne mémoire dans palaia

En anglais, « bring my old memory into palaia » fonctionne de la même
façon, tout comme « Hol mein altes Gedächtnis nach palaia » en allemand,
« trae mi memoria antigua a palaia » en espagnol et « porta la mia vecchia
memoria in palaia » en italien. L'IA te demande quels outils contenaient ta
mémoire, où elle se trouve et dans quelle mémoire palaia elle doit aller,
puis te montre ce qui arriverait avant que quoi que ce soit soit écrit.
palaia donne les mêmes instructions à chaque IA connectée pour cela : tu
n'as donc pas besoin de connaître les détails ci-dessous.

## Ce sur quoi tu peux compter {#what-you-can-count-on}

- **Rien ne change dans ton ancien outil.** palaia lit une copie et ne
  supprime ni ne modifie jamais l'original.
- **Tu vois tout d'abord.** Avant que quoi que ce soit soit écrit, tu
  reçois un aperçu : combien de notes arriveraient, ce qui est laissé de
  côté et pourquoi, et quelques exemples de titres. Chaque fichier que
  l'import ne lit pas est listé aussi (un dossier caché comme `.obsidian/`
  sur une seule ligne). Rien n'est écrit tant que tu n'as pas dit oui.
- **On te demande quand c'est ambigu.** Quand les fichiers
  pourraient venir de plusieurs outils, par exemple une bibliothèque de
  notes qui contient aussi les fichiers de mémoire de Claude Code, on te
  demande lequel tu veux dire, au lieu que palaia devine et laisse tes
  notes de côté.
- **L'import ne fait qu'ajouter.** Les notes arrivent dans leur propre
  dossier, `imported/<source>/`, dans la mémoire que tu as choisie. Ce
  qu'une app de chat ou un service de mémoire avait retenu sur toi
  (claude.ai, ChatGPT, Gemini, MemPalace, Mem0, Zep, Supermemory, la mémoire
  LanceDB d'OpenClaw et d'autres services de mémoire) arrive sous forme de
  courtes entrées listées sous **À ranger** dans Mémoires, qu'un processus
  en arrière-plan classe ensuite dans des notes (voir [Ta
  mémoire](/memory/)). Ce processus utilise un modèle d'IA : il démarre donc
  dès que tu en choisis un sous **Réglages › Modèle** (voir [Outils d'IA sur
  ton serveur](/ai-tools/)) ; d'ici là, ces entrées restent sous **À
  ranger**. Ces entrées peuvent aussi arriver directement sous forme de
  notes terminées : demande-le à ton IA, ou ajoute `--as note` en ligne de
  commande.
- **Le relancer est sans risque.** Ce qui est déjà arrivé est ignoré : tu
  peux donc répéter un import après avoir ajouté des choses dans l'ancien
  outil. Quand l'outil donne à chaque élément son propre identifiant (une
  page Notion, une mémoire Mem0, une entrée de palaia v2), palaia le
  reconnaît même après que tu l'as renommé ou déplacé, et les liens vers lui mènent à la note qu'il a déjà.
  Une note sans identifiant (un fichier Markdown, une note Evernote) est
  reconnue après un déplacement tant que son titre et son texte sont les mêmes.
  Un élément dont le texte a changé n'est jamais importé une deuxième fois :
  l'aperçu indique la note à mettre à jour à la main (pour un élément arrivé
  avec un palaia plus ancien, ou dont l'entrée sous **À ranger** a déjà été
  classée, il indique seulement qu'il est déjà importé). Une page présente
  deux fois dans un même export n'arrive qu'une fois. Les notes
  de palaia v2 et de basic-memory arrivées avec un palaia plus ancien sont
  indiquées elles aussi, quand leur texte dans palaia et dans l'ancien outil
  diffère. palaia reconnaît une note de basic-memory à son adresse là-bas
  (son `permalink`) : si celle-ci a changé et que tu as aussi modifié la
  note, elle peut arriver comme une nouvelle note.
- **Tu décides s'il faut ranger ensuite.** Avant que l'import n'écrive
  quoi que ce soit, on te demande si palaia doit ranger la mémoire après
  coup : fusionner les doublons, classer les notes importées à leur place
  et marquer les notes dépassées comme remplacées, ou te le suggérer pour
  que tu décides, ou tout laisser tel quel. Rien n'est supprimé, et chaque
  modification peut être annulée (voir [Ranger ta mémoire](/tidy-up/)).
- **Ton IA ne voit jamais ni mot de passe ni clé.** Quand un outil demande
  une clé pour exporter, tu lances l'export sur ton propre ordinateur, et
  seuls les fichiers exportés arrivent dans palaia. Ou tu saisis toi-même la
  clé sur la page d'import (voir plus bas **Connecte palaia à l'ancien
  outil**) : ton hub la garde chiffrée pendant la lecture, puis la
  supprime.

## Quatre façons d'importer {#four-ways-in}

Ton IA choisit celle qui convient ; tu peux aussi en prendre une toi-même.

- **Ton IA lit les fichiers.** Quand l'IA peut lire des fichiers sur
  l'ordinateur qui contient ton ancienne mémoire (Claude Code, Codex,
  Gemini CLI et autres), elle les lit et les envoie à palaia. La
  bibliothèque d'une app de notes, ou un export trop gros pour être envoyé
  d'un coup, elle l'envoie par lots dans une seule session d'import :
  palaia les traite comme un seul import, donc les liens entre les notes
  continuent de fonctionner. L'import tourne sur ton hub, même une fois le
  chat terminé.
- **Connecte palaia à l'ancien outil.** Pour basic-memory, aucun export
  n'est nécessaire : sous **Mémoires › Importer**, choisis basic-memory,
  saisis l'adresse que ton app d'IA utilise et sélectionne **Connecter et
  lire**. Un serveur que palaia connaît déjà se trouve en haut de cette page,
  prêt à être lu. S'il demande une connexion, tu te connectes là-bas ; ton hub
  garde cet accès chiffré jusqu'à ce que tu le déconnectes. Après l'import,
  palaia demande s'il faut garder la connexion. palaia lit lui-même toutes les
  notes et n'y change rien. Les faits de MemPalace arrivent de la même façon.
  Hindsight, Honcho, Mem0, OpenViking, Roam, Supermemory et Zep demandent à la
  place une clé d'accès, que tu crées dans l'outil et saisis à côté de son
  adresse. Si palaia ne peut pas tout lire, il n'importe rien et dit pourquoi.
  Si la clé ou ta connexion expire en cours de route, saisis une nouvelle clé
  ou reconnecte-toi dans la journée qui suit : palaia reprend là où il s'est
  arrêté.
  Tant que palaia lit encore, tu peux annuler : ce qui a été lu jusque-là et la
  clé d'accès sont supprimés. Ton hub
  doit pouvoir atteindre l'adresse ; un outil qui ne tourne que sur ton
  ordinateur arrive par l'une des autres façons.
- **Envoie l'export dans le tableau de bord.** Quand tu n'utilises ton IA
  que dans un navigateur ou sur ton téléphone, envoie l'export (un zip du
  dossier, ou le fichier d'export unique) sous **Mémoires › Importer**. Tu
  vois le même aperçu et tu importes en un clic (jusqu'à 8 Go, tant que ton
  hub a la place sur le disque). Le hub importe tout seul : tu peux fermer
  la page, et tu reçois une notification quand c'est terminé.
- **La ligne de commande sur ton hub.** Si tu peux ouvrir un terminal sur
  la machine où tourne palaia, `palaia import <source> <folder, zip or file>
  --vault <memory folder> --dry-run` affiche l'aperçu ; relance-la sans
  `--dry-run` pour importer. Dans l'installation Docker, copie d'abord
  l'export dans le conteneur : le [guide de
  déploiement](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md#importing-memory-from-another-tool-issue-739)
  donne les étapes.

Les outils d'IA comme Claude Code gardent des fichiers du même nom dans
plusieurs dossiers : un `CLAUDE.md` dans ton dossier personnel et un dans
chaque projet. Ton IA les envoie avec leur chemin depuis ton dossier
personnel, pour qu'ils restent distincts ; un fichier situé en dehors de
ton dossier personnel garde son chemin complet.
Pour le tableau de bord ou la ligne de commande, copie-les d'abord dans un
seul dossier en respectant ces chemins ; sinon, le deuxième fichier d'un
même nom est laissé de côté comme déjà importé. La [référence
d'import](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md#ai-tools)
indique à partir de quel dossier chaque outil compte.

Les apps de chat (claude.ai, ChatGPT, Gemini) ne proposent aucun
téléchargement de leur mémoire. Ton IA te donne une courte demande à
coller dans un nouveau chat de cette app ; tu lui rapportes la réponse, et
elle passe par le même aperçu. Sans IA sous la main, choisis l'app sous
**Mémoires › Importer** : tu peux y copier la demande et coller la réponse.

## Toutes les sources {#every-source}

**Pris en charge** : palaia l'importe dès aujourd'hui. **Sur demande** :
pas encore d'importateur ; il sera créé quand des gens le demanderont.
**Aucune sortie** : l'outil ne propose aucun export.

| Source | État | Comment l'importer |
|---|---|---|
| palaia v2 | pris en charge | Le dossier `.palaia/` de ton installation v2. |
| basic-memory | pris en charge | Connecte palaia directement, ou son dossier de projet, par défaut `~/basic-memory`. |
| Faits MemPalace (son graphe de connaissances) | pris en charge | Connecte palaia directement, ou une liste de ses faits, que ton IA établit avec les outils propres à MemPalace. |
| Tiroirs MemPalace (drawers) | pris en charge | Le dossier qu'écrit `mempalace export`. |
| Mem0 | pris en charge | Connecte palaia directement au service hébergé de Mem0, ou une liste que ton IA t'aide à établir sur ton propre ordinateur, pour que ta clé y reste. |
| Zep | pris en charge | Connecte palaia directement, ou une liste que ton IA t'aide à établir sur ton propre ordinateur avec les outils propres à Zep, pour que ta clé y reste. |
| Graphiti | pris en charge | Une liste établie là où tourne ton app, avec les fonctions de lecture propres à Graphiti. |
| Supermemory | pris en charge | Connecte palaia directement, ou une liste que ton IA t'aide à établir sur ton propre ordinateur, pour que ta clé y reste. |
| Mémoire LanceDB d'OpenClaw (plugin `memory-lancedb`) | pris en charge | Une liste que ton IA établit avec `openclaw ltm list` d'OpenClaw sur ton ordinateur, un fichier par agent. |
| Mémoire Honcho d'OpenClaw (plugin `openclaw-honcho`) | pris en charge | Une liste que ton IA t'aide à établir sur ton propre ordinateur, comme pour Honcho avec Hermes. |
| Intentions permanentes d'OpenClaw (standing intents) | pris en charge | Une liste que ton IA établit à partir du Gateway d'OpenClaw en cours d'exécution sur ton ordinateur, un fichier par agent ; sa clé y reste. |
| Fichier d'agent Letta (`.af`) | pris en charge | Le fichier `.af` qu'exporte Letta ; ses blocs de mémoire sont importés, pas l'historique des chats. |
| Fournisseur de mémoire Hermes : Honcho | pris en charge | Connecte palaia directement, ou une liste que ton IA t'aide à établir sur ton propre ordinateur, pour que ta clé y reste. |
| Fournisseur de mémoire Hermes : Hindsight | pris en charge | Connecte palaia directement, ou une liste établie avec l'outil en ligne de commande propre à Hindsight. |
| Fournisseur de mémoire Hermes : OpenViking | pris en charge | Connecte palaia directement, ou le paquet qu'écrit `ov export`, la commande propre à OpenViking. |
| Fournisseur de mémoire Hermes : Holographic | pris en charge | Une liste établie avec la carte mémoire propre à Holographic, là où tourne Hermes. |
| Claude Code | pris en charge | Ses fichiers de mémoire et d'instructions dans `~/.claude/` et dans tes projets. |
| OpenAI Codex | pris en charge | Ses mémoires dans `~/.codex/`. |
| Gemini CLI | pris en charge | `GEMINI.md` et ses mémoires dans `~/.gemini/`. |
| Cline | pris en charge | La banque de mémoire et les fichiers de règles de ton projet. |
| Cursor | pris en charge | Les fichiers de règles de ton projet. |
| OpenClaw | pris en charge | Les fichiers de mémoire de l'espace de travail de chaque agent, son memory-wiki et ses coffres Knowledge, le tout sous `~/.openclaw`. |
| Hermes Agent | pris en charge | Ses fichiers de mémoire dans `~/.hermes/memories/`. |
| Letta | pris en charge | Le dossier de mémoire de l'agent dans `~/.letta/agents/`. |
| Règles Windsurf | pris en charge | Les fichiers de règles, en Markdown simple. |
| claude.ai | pris en charge | Sa réponse à une demande que ton IA te donne, une fois par projet. |
| ChatGPT | pris en charge | Sa réponse à une demande que ton IA te donne. |
| App Gemini | pris en charge | Sa réponse à une demande que ton IA te donne. |
| Mémoire de GitHub Copilot | aucune sortie | — |
| Mémoires Windsurf | aucune sortie | — |
| Obsidian | pris en charge | Le dossier de ta bibliothèque. |
| Logseq | pris en charge | Le dossier de ton graphe. |
| Logseq, version DB | pris en charge | Son Markdown Mirror (app de bureau : Settings, Markdown Mirror), le dossier `mirror/markdown/` du graphe. |
| Foam | pris en charge | Le dossier de ton espace de travail. |
| Dendron | pris en charge | Le dossier de ton espace de travail. |
| Joplin | pris en charge | Un export en Markdown. |
| Joplin JEX | pris en charge | Un fichier JEX décompressé dans un dossier, ou l'export RAW de Joplin. |
| Notion | pris en charge | L'export de Notion en Markdown & CSV, en un seul import : le tableau de bord, la ligne de commande, ou une session d'import de ton IA. |
| Evernote | pris en charge | Des fichiers `.enex` exportés depuis l'app de bureau d'Evernote. |
| Roam Research | pris en charge | Connecte palaia directement, ou son export JSON. |
| Bear | pris en charge | Une sauvegarde Bear (`.bear2bk`) : File, Backup Notes. |
| Apple Notes | pris en charge | Le dossier qu'écrit le script d'export de palaia sur ton Mac ; ton IA te donne le script. |
| N'importe quel dossier Markdown | pris en charge | N'importe quel dossier de fichiers `.md`. |

Les pièces jointes (images, PDF) ne sont pas importées ; l'aperçu nomme
chacune de celles qui sont laissées de côté.
[Pour les développeurs](/developers/) et la [référence
d'import](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md)
indiquent exactement ce que chaque source conserve et perd.
