---
title: Règles des agents
description: "Écris une seule fois dans palaia les règles que tes agents d'IA doivent suivre. Chaque app les reçoit au début de chaque session, et tes fichiers AGENTS.md et CLAUDE.md restent synchronisés sur chaque ordinateur."
translated_from:
  _frontmatter: "d1e61164f6"
  _intro: "23e0e9d05f"
  what-palaia-promises: "d40d1e8eef"
  write-your-rules: "ff254554a4"
  how-each-app-gets-them: "a7279c5762"
  keep-agentsmd-and-claudemd-in-sync: "132f4af6b0"
  hooks-for-every-app: "635609a053"
  set-up-a-computer: "444570c954"
  let-your-ai-manage-the-rules: "bcc5a300be"
---

Tu répètes sans cesse la même chose à tes agents d'IA : messages de commit
en anglais, ne jamais pousser sur main, lancer les tests avant de dire
qu'ils ont fini. Avec **Règles des agents**, tu les écris une seule fois,
dans le tableau de bord de palaia. Chaque app d'IA que tu connectes les
reçoit au début de chaque session, sans qu'on le lui demande. Les fichiers
d'instructions que lisent tes apps, comme `AGENTS.md`, `CLAUDE.md` et
`GEMINI.md`, sont eux aussi écrits dans palaia et gardés identiques sur
chaque ordinateur.

## Ce que palaia promet {#what-palaia-promises}

- **Toi seul modifies une règle.** Modifier une règle, un texte d'agent ou
  un hook demande ta connexion au tableau de bord, ou un outil
  d'administration qui te montre d'abord exactement ce qui va changer. Un
  agent peut lire ses règles ; il ne peut pas les écrire.
- **Chaque modification est une version.** Chaque règle et chaque texte
  garde son historique, avec qui l'a modifié et quand, et tu peux revenir à
  n'importe quelle version.
- **Chaque app reçoit ses règles une fois par session**, de la façon dont
  cette app les lit réellement, et jamais plus qu'elle n'en absorbe d'un
  coup. palaia vérifie chaque modification par rapport à cette limite et te
  dit quelle app et quel projet la dépasseraient.
- **Ton propre texte reste le tien.** Dans un fichier d'instructions,
  palaia n'écrit qu'à l'intérieur de son propre bloc balisé. Ce que tu as
  écrit autour n'est jamais touché, et si tu modifies à la main le bloc de
  palaia, palaia le signale et le laisse tel quel jusqu'à ce que tu
  décides.
- **Rien ne se passe sur un ordinateur tant que tu ne l'y as pas
  configuré.** palaia ne modifie aucun fichier et n'ajoute aucun hook sur un
  ordinateur avant que tu y aies lancé `palaia agents setup`, et tu peux
  l'arrêter ordinateur par ordinateur à tout moment.

## Écris tes règles {#write-your-rules}

Ouvre **Règles des agents** dans le tableau de bord. Une règle est une
instruction de 1 000 caractères au plus. Pour chacune, tu choisis :

- **Pour quelles apps** : toutes les apps, ou seulement certaines (par
  exemple seulement Codex).
- **Pour quel projet** : tous les projets, ou un seul. Un projet est un
  dépôt, reconnu par son dépôt distant git ou, s'il n'en a pas, par son
  dossier. Ajoute tes projets dans l'onglet **Projets**.
- **Toujours, ou dans une situation** : une règle *toujours* est envoyée en
  entier. Une règle *de situation* tient en une ligne, dit quand elle
  s'applique et ce qu'il faut d'abord chercher dans la mémoire de palaia,
  par exemple « Avant une version : cherche la liste de contrôle de la
  version ». Utilise-la pour les longues procédures : elles restent dans ta
  mémoire, et l'agent les lit quand il en a besoin.
- **Un motif et une date de révision**, si tu veux. Une règle dont la date
  de révision est dépassée est signalée sur la page.

Quand deux règles se contredisent, la plus spécifique l'emporte : une règle
pour un projet dans une app vient après une règle pour toutes les apps, et
l'agent la lit en dernier. Une règle peut aussi **remplacer** une règle
moins spécifique : « Réponds en allemand » pour un projet peut y remplacer
« Réponds en anglais », tandis que tous les autres projets gardent la règle
générale.

Tu as déjà des règles dans un fichier ? Colle-le sous **Importer depuis un texte** : palaia
fait une règle par puce ou par paragraphe, te montre la liste et ne les
ajoute que lorsque tu confirmes.

L'aperçu sur la page montre exactement ce qu'une app reçoit pour un projet,
et sa longueur.

## Comment chaque app les reçoit {#how-each-app-gets-them}

| App | Comment les règles arrivent |
|---|---|
| Claude Code | au début de la session, par son hook (ou dans `CLAUDE.md`, si tu préfères) |
| Codex | au début de la session, par son hook (ou dans `AGENTS.md`) |
| Gemini CLI | au début de la session, par son hook (ou dans `GEMINI.md`) |
| Antigravity | au début de la session, par son hook (ou dans `GEMINI.md` ou `AGENTS.md`) |
| Claude Desktop, claude.ai, ChatGPT, Grok, LM Studio et autres connexions | un court résumé des règles générales dans les instructions du serveur, et toutes les règles applicables avec l'outil `rules_briefing` |

Les quatre premières apps tournent sur ton ordinateur et y ont besoin du
programme `palaia` (voir plus bas). Les autres ne lisent aucun fichier de
ton ordinateur. Pour elles, il y a deux voies :

- **Un court résumé à la connexion.** Les instructions que palaia envoie
  alors contiennent tes règles *toujours* pour toutes les apps et
  tous les projets, autant qu'il en tient, et demandent à l'agent de
  récupérer le reste. Tu peux le désactiver dans l'onglet **Comment chaque app reçoit les règles** avec
  **Envoyer les règles pour toutes les apps quand une app d'IA se
  connecte** ; les instructions ne contiennent alors aucune règle.
- **L'outil `rules_briefing`.** Il renvoie toutes les règles applicables, y
  compris celles de situation et celles d'une app ou d'un projet.

Que l'app suive ou non les instructions du serveur, c'est à elle de le
décider.

Si un agent démarre quand même sans ses règles, dis-le-lui une fois :
« Va chercher tes règles dans palaia. » La skill palaia le lui dit aussi.

## Garde AGENTS.md et CLAUDE.md synchronisés {#keep-agentsmd-and-claudemd-in-sync}

Dans l'onglet **Fichiers des agents**, tu écris un **texte d'agent global**,
pour toutes les sessions, et dans l'onglet **Projets** un texte par projet, chacun de 8 000 caractères au plus.
Sur chaque ordinateur que tu configures, palaia les écrit dans les fichiers
que lit chaque app :

| App | Pour toutes les sessions | Dans un projet que tu as enregistré |
|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` | `CLAUDE.local.md` |
| Codex | `~/.codex/AGENTS.md` | `AGENTS.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` | `GEMINI.md` |
| Antigravity | `~/.gemini/GEMINI.md` ou `~/.gemini/AGENTS.md` | `AGENTS.md` ou `GEMINI.md` |

Le texte de palaia se trouve entre deux lignes de repère :

```
<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->
…
<!-- palaia:end -->
```

Tout ce qui est en dehors est à toi. Un fichier que palaia crée dans un
dépôt reste hors de tes commits : palaia l'inscrit dans le fichier
d'exclusion local de ce dépôt, jamais dans `.gitignore`.

Si un bloc a été modifié à la main ou supprimé sur un ordinateur, palaia le
laisse tel quel et le montre dans l'onglet **Ordinateurs**. Tu décides sur
cet ordinateur :

```
palaia agents diff
palaia agents resolve ~/.codex/AGENTS.md --take-palaia
palaia agents resolve ~/.codex/AGENTS.md --keep-mine
```

`--take-palaia` réécrit la version de palaia ; `--keep-mine` garde la
tienne et met palaia en pause pour ce fichier jusqu'à ce que tu reprennes
de nouveau la version de palaia.

## Des hooks pour chaque app {#hooks-for-every-app}

Dans l'onglet **Hooks**, tu ajoutes des commandes que tes apps exécutent à
des moments précis : au début d'une session, avant ou après l'exécution
d'un outil, quand l'agent s'arrête. palaia configure chaque hook pour
chaque app que tu choisis et qui connaît ce moment, dans le format propre à
cette app.

Un hook est une commande qui s'exécute sur ton ordinateur, donc **chaque
ordinateur n'exécute un hook nouveau ou modifié qu'après que tu l'y as
approuvé** :

```
palaia agents approve
```

montre chaque hook en attente avec sa commande et te demande. D'ici là, la
version que tu avais approuvée continue de s'exécuter, ou aucune.

De plus, Codex n'exécute une entrée de hook qu'une fois que tu lui fais
confiance dans `/hooks`, et te redemande quand l'entrée change :

- **L'entrée propre à palaia**, qui apporte les règles au début d'une session,
  reste la même quand tes règles, textes ou hooks changent. Tu lui fais
  confiance une fois par ordinateur.
- **L'entrée de chacun de tes propres hooks** change quand tu approuves pour
  lui un autre événement, un autre filtre d'outils, une autre commande ou un
  autre délai maximal. Codex te redemande alors et n'exécute pas le hook tant
  que tu ne fais pas confiance à la nouvelle entrée.

## Configurer un ordinateur {#set-up-a-computer}

Installe d'abord le petit programme `palaia` et connecte l'ordinateur :
dans le tableau de bord, ouvre **Réglages › Appareils** et, sous **Ajouter
un appareil**, copie dans son terminal la ligne correspondant au système de
l'ordinateur. Lance ensuite :

```
palaia agents setup
```

Il trouve les apps de cet ordinateur et te demande, pour chacune, si les
règles arrivent par hook ou dans le fichier, si palaia peut écrire le
texte d'agent et, pour chaque fichier d'instructions qui existe déjà, si
palaia peut y ajouter son bloc. Enregistre un dépôt pour le texte de son
projet avec :

```
palaia agents repo add ~/code/my-project
```

Pour une app qui reçoit ses règles par hook, palaia met aussi les fichiers
à jour au début d'une session, si la dernière synchronisation date de plus
de dix minutes. Sinon, et quand tu veux, lance
`palaia agents sync`, à la main ou depuis ton propre planificateur ;
`palaia agents status` montre chaque fichier et chaque hook avec son état.
`palaia agents remove` retire tout ce que palaia a ajouté sur cet
ordinateur.

Pour arrêter palaia sur un ordinateur sans aller jusqu'à lui, utilise
**Arrêter sur cet ordinateur** dans l'onglet **Ordinateurs** : à sa
prochaine synchronisation, palaia y retire ses blocs et ses hooks, et
l'ordinateur ne reçoit ni règles, ni fichiers, ni hooks tant que tu n'as pas
choisi **Reprendre**. Lance ensuite une fois `palaia agents sync` sur
celui-ci, pour tout reconfigurer. L'arrêt y supprime aussi tes
approbations : approuve de nouveau tes propres hooks avec
`palaia agents approve`.

## Laisser ton IA gérer les règles {#let-your-ai-manage-the-rules}

Avec les outils d'administration activés, une app d'IA peut lister,
ajouter, modifier et retirer pour toi des règles, des projets et des hooks,
écrire les textes d'agent et importer des règles depuis tes anciennes notes.
Elle peut rétablir une version antérieure d'une règle ou d'un texte d'agent,
mais pas d'un projet ni d'un hook.
Chaque modification te montre d'abord ce qui va changer, et attend ta
confirmation. Voir [Laisser ton IA gérer palaia](/manage-palaia/).
