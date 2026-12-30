---
title: Ta mémoire
description: Ce qu'est vraiment une note, comment ce que tu dis en devient une, et comment la parcourir toi-même.
translated_from:
  _frontmatter: "99e5354839"
  _intro: "1807753f9d"
  notes-are-files: "07ffaeb3c6"
  open-them-in-your-own-editor-today: "ae1d4ad927"
  manage-your-notes: "a5a415bca3"
  how-something-you-say-becomes-a-note: "20ebe44cc0"
  when-a-new-note-looks-like-an-old-one: "0d2acaa0d1"
  when-a-note-has-a-known-problem: "429209c557"
  finding-things-again: "ac46b4e61c"
  is-your-ai-tool-actually-using-it: "95e8788bd6"
  more-than-one-memory: "4f074dedfa"
  a-temporary-memory-for-one-task: "9fff55769a"
  starting-from-something-instead-of-nothing: "a450daa089"
---

Tout ce que palaia enregistre est un simple fichier texte sur ta machine —
rien n'existe seulement dans une base de données qu'il faudrait un logiciel
spécial pour lire. Cette page explique ce qui se passe vraiment, dans l'ordre
où les choses se produisent.

## Les notes sont des fichiers {#notes-are-files}

Une note est un court document : un titre, un contenu, quelques tags et un
dossier où elle se trouve. Ouvre-en une dans n'importe quel éditeur de texte
et tu la reconnaîtras tout de suite — elle se lit comme une page de wiki bien
tenue, pas comme une ligne de tableur. Chaque modification de chaque note est
suivie, comme on suit du code source : tu peux voir exactement ce qui a changé
et quand, et rien n'est jamais écrasé en silence.

Les notes peuvent renvoyer les unes aux autres — des liens « voir aussi » dans
le texte — si bien que les idées liées restent reliées sans qu'il faille une
arborescence de dossiers pour représenter chaque relation possible. La page
**Mémoires** du tableau de bord affiche une note avec les quelques autres
auxquelles elle est directement reliée : tu peux suivre un fil sans te perdre
dans tout ce qui a jamais été enregistré.

## Ouvre-les dans ton propre éditeur, dès aujourd'hui {#open-them-in-your-own-editor-today}

Comme une mémoire n'est qu'un dossier de fichiers Markdown, tu peux y pointer
directement une app de prise de notes — Obsidian ouvre le dossier comme un
coffre prêt à l'emploi, sans export, sans conversion et sans plugin, et les
liens entre les notes s'allument dans son graphe comme dans n'importe quel
autre coffre. Tout autre éditeur Markdown fonctionne de la même façon ; un
simple éditeur de texte aussi, et `grep` aussi.

Deux choses à savoir si tu le fais :

- **Modifie librement.** palaia surveille le dossier : une note que tu
  modifies dans Obsidian est prise en compte et trouvable en quelques
  instants — tu ne modifies pas une copie.
- **Ce n'est pas une deuxième sauvegarde.** Lire le dossier depuis une autre
  app est pratique, mais ne protège rien : la même panne de disque emporte les
  deux. Pour ça, utilise [Sauvegarder et restaurer](/backup-restore/).

Le dossier se trouve là où ton hub garde ses données : dans les installations
courantes, `vaults/<name>` à l'intérieur (`/data/vaults/<name>` avec Docker).
`vaults.yaml`, dans le dossier de données, liste chaque mémoire avec son
dossier.

Pour l'installation complète — une copie à lire via git quand le hub tourne
sur son propre appareil (le cas habituel), ou Obsidian pointé directement sur
le dossier quand palaia tourne sur ta propre machine — voir
[Modifier dans Obsidian](/edit-in-obsidian/).

## Gérer tes notes {#manage-your-notes}

**Mémoires › Parcourir** montre les dossiers d'une mémoire avec leur nombre
de notes et, à côté, les notes du dossier choisi. Clique sur une colonne pour
trier, ou limite la liste par type et par tag. Coche une note, plusieurs à la
suite (avec la touche Maj) ou toutes, puis choisis **Déplacer** ou
**Supprimer**. Une note ouverte a les deux mêmes boutons.
Les liens des autres notes suivent une note déplacée.

Une note supprimée disparaît aussitôt de la mémoire et de toute recherche. Le
tableau de bord ne peut pas la récupérer.

**Vider la mémoire**, sous les dossiers, supprime d'un coup tout ce qu'une
mémoire contient : les notes, leur historique et l'index de recherche. La
mémoire est ensuite recréée sous le même nom, et tes apps d'IA restent
connectées. Tu saisis le nom pour confirmer. C'est ainsi que tu reprends un
import depuis le début. Une mémoire dans un dossier à toi, ou envoyée vers un
dépôt Git, ne peut pas être vidée ainsi.

## Comment ce que tu dis devient une note {#how-something-you-say-becomes-a-note}

Quand un outil d'IA connecté enregistre quelque chose pour toi — une décision,
une correction, un détail qui mérite d'être gardé — il n'écrit pas directement
une note bien finie. Il dépose une courte fiche structurée : de quoi il
s'agit, pourquoi ça mérite d'être gardé, le contenu lui-même et d'où ça vient.
Vois ça comme une pile d'entrées rapides, pas encore vérifiées, plutôt que
comme un document terminé.

Un processus en arrière-plan lit cette pile et fait l'une des deux choses suivantes. Il
utilise un modèle d'IA : il démarre donc dès que tu en choisis un dans
**Réglages › Modèle** — un outil d'IA connecté sur ton serveur palaia avec ton
propre forfait, ou une clé d'API (voir
[Outils d'IA sur ton serveur](/ai-tools/)). D'ici là, les entrées attendent
sous **À ranger** dans Mémoires. Quand il tourne :

- **Il range tout seul**, quand la tâche est simple : créer une nouvelle
  note, ou ajouter un nouveau détail à une note existante. Ça se fait sans
  rien te demander.
- **Il propose une modification au lieu de la faire**, chaque fois que la
  tâche toucherait plus profondément à quelque chose qui existe déjà —
  fusionner deux notes, en renommer une, en retirer une devenue obsolète.
  Rien de tel n'arrive jamais automatiquement. Tu vois la proposition et tu
  l'acceptes ou la refuses toi-même — dans le tableau de bord, sous
  **Mémoires › À vérifier**, ou dans la vue de vérification que ton outil
  d'IA peut t'afficher.

Ce partage est voulu : ajouter quelque chose de nouveau est peu risqué et
permanent, donc ça reste automatique ; modifier quelque chose d'existant peut
faire perdre des informations si ça tourne mal, donc une personne garde la
main à chaque fois.

![Une proposition à vérifier : palaia suggère de fusionner deux notes et montre pourquoi, avec dessous les boutons pour l'approuver ou la refuser](./images/memory-review.webp)

### Quand une nouvelle note ressemble à une ancienne {#when-a-new-note-looks-like-an-old-one}

Le savoir devient obsolète sans bruit : un outil d'IA enregistre « le health
check renvoie 404 » alors qu'une note plus ancienne dit encore « renvoie
200 », et à partir de là, les deux réponses reviennent chaque fois que
quelqu'un pose la question. Pour repérer ce moment, palaia compare chaque
nouvelle note avec ce qui est déjà dans ta mémoire. Quand une note dit presque
la même chose, l'outil d'IA reçoit un court avertissement avec la confirmation
« enregistré », qui nomme la note existante — il peut ainsi mettre à jour
cette note au lieu de garder deux versions côte à côte.

La nouvelle note est enregistrée dans tous les cas ; l'avertissement est un
conseil, pas un blocage. Il ne fonctionne qu'une fois la recherche par le sens
en route (voir plus bas), et il ne sait pas distinguer une mise à jour d'une
note simplement rédigée de la même façon, comme deux comptes rendus de réunion
hebdomadaire — c'est pourquoi il parle de chevauchement *possible*. Le seuil à
partir duquel deux notes sont « presque pareilles », ou la désactivation de
cette vérification, se règle dans `config.yaml` sur la machine où tourne
palaia :

```yaml
nudges:
  similar_note_check: true
  similar_note_threshold: 0.7   # 0.5-1.0; higher = fewer, surer warnings
```

### Quand une note a un problème connu {#when-a-note-has-a-known-problem}

Certains problèmes d'une note ne se voient pas dans son texte. Un lien peut
encore utiliser l'ancien nom d'une note renommée depuis, deux notes peuvent
revendiquer la même adresse, ou un fichier enregistré dans un ancien encodage
de texte ne peut pas être modifié via palaia. Le hub vérifie ta mémoire à la
recherche de ces problèmes une fois à chaque démarrage. Quand un outil d'IA
lit ensuite l'une de ces notes, il reçoit un avertissement d'une ligne avec la
marche à suivre : corriger le lien (et à quelle ligne), ou mettre la
modification dans une nouvelle note au lieu de modifier celle-ci.

Avant d'afficher l'avertissement, palaia le vérifie par rapport à ta mémoire
telle qu'elle est maintenant — un lien que quelqu'un a réparé entre-temps, ou
une adresse en double qui a été résolue, n'est pas signalé — et dès qu'une
note change, palaia oublie ce qu'il savait d'elle. Les problèmes apparus après
le démarrage du hub s'affichent après son prochain redémarrage. Pour la
vérification complète, lance `palaia doctor` (voir
[Dépannage](/troubleshooting/)).

## Retrouver les choses {#finding-things-again}

La barre de recherche du tableau de bord cherche à la fois les mots que tu
tapes et les notes qui veulent dire à peu près la même chose, même avec
d'autres mots — ainsi « processus de déploiement » peut faire remonter une
note intitulée « checklist de mise en production » si c'est elle qui répond
vraiment à la question. C'est la même recherche qu'utilise un outil d'IA
quand il consulte ta mémoire avant de répondre à quelque chose pour toi ; voir
[Ta première mémoire partagée](/first-shared-memory/) pour voir à quoi ça
ressemble du côté de l'IA.

Trouver des notes par leur sens demande un petit modèle (environ 90 Mo).
palaia le télécharge une fois, la première fois qu'il en a besoin, dans son
propre dossier de données (`/data/models` dans l'installation Docker), et le
charge depuis là après chaque redémarrage. Tant que le modèle n'est pas là,
par exemple quand la machine n'a pas internet, la recherche ne trouve les
notes que par leurs mots, et le signale.

Le début d'un mot suffit, et une note qui ne contient aucun de tes mots porte
dans la liste la mention **Contenu proche**. Tant que palaia refait sa
recherche après une mise à jour, il ne trouve les notes que par leurs mots.

Pour chercher dans toutes les mémoires à la fois, appuie sur Ctrl+K (⌘K sur
un Mac) ou sur `/` n'importe où dans le tableau de bord, ou utilise le champ de
recherche en haut de la barre latérale. Tape quelques lettres et choisis une
note : elle s'ouvre dans sa mémoire. Le même champ t'amène aussi à n'importe
quelle page du tableau de bord.

Quand un outil d'IA cherche quelque chose et que plusieurs notes répondent à
peu près aussi bien, celles que tes outils consultent souvent passent en
premier — et une note que personne n'a demandée depuis des mois cède peu à peu
sa place. Rien n'est supprimé ni déplacé pour ça : ça ne fait que modifier
légèrement l'ordre des résultats proches, jamais la possibilité de trouver une
note.

## Ton outil d'IA s'en sert-il vraiment ? {#is-your-ai-tool-actually-using-it}

La page **Apps d'IA** du tableau de bord affiche, pour chaque app d'IA,
combien de fois elle a cherché quelque chose et combien de fois elle a
enregistré quelque chose au cours des sept derniers jours. Elle indique aussi
combien de ses sessions ont enregistré avant d'avoir cherché quoi que ce soit,
signe d'un outil qui écrit sans lire ce qui existe déjà. Seuls des compteurs
sont gardés, jamais ce qui a été cherché ou enregistré, et ils survivent à un
redémarrage du hub.

Un outil d'IA qui ne sait pas s'il peut joindre ta mémoire peut le demander
directement au hub : chaque connexion a une vérification d'état qui liste les
mémoires qu'il a le droit de lire et d'écrire.

## Plusieurs mémoires {#more-than-one-memory}

Tu peux avoir des mémoires séparées — travail et perso, c'est la séparation la
plus courante — et décider, par outil d'IA ou par connexion, laquelle il peut
voir. Elles restent vraiment séparées : rien ne passe de l'une à l'autre tout
seul. [Jeux d'outils et accès](/access/) explique comment le configurer.

## Une mémoire temporaire pour une tâche {#a-temporary-memory-for-one-task}

Certains travaux demandent beaucoup de lecture qui ne sert que peu de temps :
les recherches pour un voyage, les sources d'un rapport, le contexte d'une
migration. Tout mettre dans ta mémoire de tous les jours enfouirait ce que tu
veux vraiment garder. Donne plutôt à la tâche sa propre mémoire — une mémoire
temporaire :

1. **Crée-la**, avec une date de fin si tu veux. Tes outils d'IA la voient
   comme une mémoire séparée, avec son propre nom : leurs recherches dedans
   restent centrées sur la tâche et ne se mélangent jamais avec tes notes de
   tous les jours.
2. **Travaille dedans.** Demande à ton outil d'IA d'y rassembler les sources
   et les notes de la tâche, et de répondre à partir d'elle.
3. **Garde ce qui compte.** Une fois la tâche terminée, choisis les quelques
   notes qui méritent d'être gardées et copie-les dans ta mémoire de tous les
   jours. Elles arrivent avec leurs titres, tags et liens intacts ; si une
   note du même nom s'y trouve déjà, rien n'est copié et on te dit laquelle
   pose problème.
4. **Ferme-la.** La fermeture retire la mémoire temporaire à tous les outils
   d'IA et déplace son dossier dans une archive à côté des données de ton hub.
   Rien n'est supprimé — tu peux encore ouvrir le dossier archivé, ou le
   supprimer toi-même quand tu es sûr.

Rien ne se passe tout seul à la date de fin : la mémoire continue de
fonctionner, et la vérification d'état du hub la signale en retard jusqu'à ce
que tu la fermes. Seule une mémoire temporaire peut être fermée ainsi ; tes
mémoires de tous les jours ne te sont jamais retirées de cette façon.

Tout se passe sur la page **Mémoires** du tableau de bord :

- **Crées-en une** avec **Nouvelle mémoire temporaire**, à côté du sélecteur
  de mémoire : un nom (il fait partie des noms d'outils que voient tes outils
  d'IA), à quoi elle sert, et dans combien de jours elle arrive à échéance.
- **Choisis-la** dans le sélecteur de mémoire. Un bandeau au-dessus de ses
  notes indique quand elle arrive à échéance, ou qu'elle est en retard.
- **Garder des notes…** liste ses notes : coche celles qui méritent d'être
  gardées, choisis la mémoire de tous les jours où les copier, et copie-les.
- **Fermer…** te demande de taper le nom de la mémoire, puis la ferme.

## Partir de quelque chose plutôt que de rien {#starting-from-something-instead-of-nothing}

Si tu viens d'une installation existante au lieu de partir de zéro, palaia
peut reprendre ce que tu as : tes anciennes notes palaia, tes notes
basic-memory, les fichiers de mémoire et de règles de Claude Code, Codex,
Gemini CLI, Cline, Cursor, Windsurf, OpenClaw, Hermes Agent, Letta et
MemPalace, ce dont claude.ai, ChatGPT et Gemini se souviennent à ton sujet, ce
que contiennent les services de mémoire Mem0, Zep, Graphiti, Supermemory,
Honcho, Hindsight, OpenViking et Holographic, les notes d'Obsidian, Logseq,
Foam, Dendron, Joplin, Notion, Evernote, Roam Research, Bear et Apple Notes,
ou n'importe quel dossier de fichiers Markdown, avec leurs titres, leurs tags,
les liens entre les notes et leurs dates d'origine. Le plus simple est de
demander à n'importe quelle IA connectée de « rapatrier mon ancienne mémoire
dans palaia » : elle te demande où se trouve ta mémoire, te montre ce qu'elle
créerait et ce qu'elle ne peut pas reprendre, et n'importe rien sans ton accord.
Rien ne change dans l'ancien outil.
[Rapatrier ta mémoire existante](/bring-your-memory/) liste chaque source avec
son état et les trois façons de faire : ton outil d'IA, le tableau de bord
(**Mémoires › Importer**, avec un zip du dossier ou le fichier d'export), ou
la ligne de commande sur la machine qui héberge ton hub
(`palaia import auto <folder> --vault <memory folder> --dry-run` pour
seulement faire un rapport, sans `--dry-run` pour importer).
[Pour les développeurs](/developers/) donne les détails techniques sur le
format de fichier lui-même, pour qui veut écrire des scripts directement
dessus.

Une limite s'applique à chaque note, importée ou écrite : le bloc de champs en
haut d'une note ne doit pas dépasser 256 Ko ni être trop profondément
imbriqué, sinon palaia ne pourrait pas relire la note. Un import signale un
tel fichier comme cassé et le laisse de côté, et une note qu'un outil d'IA
enregistre ou modifie ainsi est refusée avec une indication sur ce qu'il faut
corriger : la note reste telle qu'elle était.
