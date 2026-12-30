---
title: Ranger ta mémoire
description: Comment palaia fusionne les doublons, classe les notes importées et marque celles qui sont dépassées, ce qu'il ne fait jamais, et comment tout annuler.
translated_from:
  _frontmatter: "654c47ad92"
  _intro: "62b9e08533"
  you-decide-per-memory: "64f98e216b"
  what-a-run-does: "658e0600c8"
  what-it-never-does: "845504508a"
  the-journal-and-undo: "9e578bc1d5"
  which-model-and-what-it-costs: "47de214ea9"
---

Une mémoire s'effiloche avec le temps. Le même fait se retrouve dans trois
notes, des notes importées restent dans `imported/<source>/` au lieu d'être
à leur place, et une vieille note dit quelque chose qu'une plus récente
contredit. palaia peut ranger tout ça pour toi. Il ne le fait qu'après que
tu as dit si et comment, pour chaque mémoire.

## Tu décides, mémoire par mémoire {#you-decide-per-memory}

palaia pose la question à quatre endroits, et ne change rien tant que tu
n'as pas répondu :

- quand tu configures palaia (l'étape **Quand ranger**),
- dans l'Aperçu : sans modèle, il dit que palaia ne range pas encore, avec
  **Configurer** (qui ouvre **Configurer le rangement**) et **Ne pas
  ranger** ; après cette réponse, il ne dit plus rien. Avec un modèle, il
  nomme chaque mémoire sans réponse sur le moment du rangement et mène à
  cette étape. Les mémoires que palaia peut seulement lire ne comptent
  jamais,
- avant chaque import (l'écran d'import du tableau de bord, ton IA dans le
  chat, ou `palaia import` en ligne de commande),
- à tout moment sous **Mémoires › Rangement**.

Il y a trois réponses :

| Réponse | Ce qui se passe |
|---|---|
| **Ne pas ranger** | palaia ne modifie jamais tes notes de lui-même. |
| **Suggérer des modifications, je décide** | palaia propose quoi faire ; chaque proposition attend sous **Mémoires › À vérifier** jusqu'à ce que tu l'acceptes ou la refuses. |
| **Ranger automatiquement** | palaia fait les modifications lui-même et les note toutes dans le journal, où tu peux les annuler. |

Tu choisis aussi quand : après chaque import dans la mémoire, chaque jour
ou chaque semaine à l'heure que tu choisis, ou seulement quand tu appuies
sur **Lancer maintenant**. Ton IA peut aussi lancer un passage quand tu le
lui demandes (`<memory>_memory_consolidate_run`), et en ligne de commande
`palaia consolidate <memory>` fait la même chose.

Les heures valent dans le fuseau horaire choisi sous **Réglages › Fuseau
horaire** (sans choix, celui de ton serveur palaia) et suivent l'heure d'été. Un passage qui tombe pendant qu'un import dans la mémoire est encore
en cours l'attend, et c'est d'abord ta réponse pour cet import qui décide :
avec « Ne pas ranger », le passage en attente s'arrête, avec « Suggérer des
modifications, je décide », il ne fait que suggérer. Si l'import tourne
encore au bout de six heures, le passage s'arrête sans rien changer.

## Ce que fait un passage {#what-a-run-does}

palaia cherche les notes qui vont ensemble : les doublons exacts, les notes
qui ont le même titre, les notes au contenu très proche, les notes encore
sous `imported/` et les liens qui ne mènent nulle part. Il ne regarde que
les notes qui ont changé depuis le dernier passage : un passage sur une
mémoire qui n'a pas changé ne coûte donc rien.

Pour chaque groupe, un modèle d'IA juge quoi faire. Il peut proposer de :

- **fusionner** deux notes en une (chaque fait et chaque lien des deux
  sont conservés),
- **déplacer** une note dans le dossier où elle a sa place,
- **renommer** une note,
- **ajouter** une ligne manquante à une note,
- **réécrire** le texte d'une note, tant que chaque fait, chaque lien et
  chaque source restent ; de lui-même, palaia ne fait que réordonner et
  ajouter, et une réécriture qui supprime du texte est toujours une
  suggestion que tu dois accepter,
- **marquer une note comme remplacée** par une plus récente.

Le modèle ne fait que lire ; il ne peut rien écrire. palaia vérifie chaque
proposition avec du code simple avant de modifier une note, et la refuse
si elle ferait perdre un fait, un lien ou une source, casserait un lien
vers la note, toucherait quelque chose en dehors du groupe, ou irait dans
`inbox/`, `review/` ou `meta/`. Ce que le modèle laisse tel quel, on ne
le lui redemande pas tant qu'aucune de ces notes ne change.

## Ce qu'il ne fait jamais {#what-it-never-does}

- **Il ne supprime jamais une note.** Une note fusionnée ou dépassée est
  marquée `superseded` et va dans `archive/`, avec un lien vers la note
  qui la remplace. Les liens vers l'ancienne note continuent de
  fonctionner.
- **Il ne touche pas aux notes que tu as écrites toi-même.** Une note
  modifiée en dernier par une personne reste telle quelle, sauf si tu
  l'autorises sous **Mémoires › Rangement**. Cela inclut les
  modifications que tu enregistres toi-même avec git : seule une note que
  palaia a modifiée en dernier compte comme celle de palaia. Une note qui
  a la ligne `consolidation: locked` dans son en-tête n'est jamais
  modifiée.
- **Il ne touche pas aux entrées rapides qui attendent d'être classées.**
  Les entrées sous **À ranger** sont classées par le processus de fond de
  palaia, voir [Ta mémoire](/memory/).
- **Il fait au plus 50 modifications par passage** (tu peux régler de 1 à
  500), et soumet au modèle 200 groupes au maximum, ou autant que les
  modifications que tu autorises si c'est plus. Le reste attend le prochain
  passage, de même qu'un groupe dont les modifications ne tiennent plus dans
  ce qui reste d'un passage.
- **Il n'écrase jamais une modification plus récente.** Si toi ou l'une de
  tes apps modifiez une note pendant que palaia l'examine, palaia laisse la
  note et la regarde à nouveau la fois suivante. Une suggestion que tu
  acceptes plus tard n'est pas appliquée si l'une de ses notes a changé
  entre-temps.

## Le journal et l'annulation {#the-journal-and-undo}

Chaque passage apparaît dans le journal sous **Mémoires › Rangement**,
le plus récent d'abord, avec le nombre de groupes examinés et le nombre de
ceux qui restent pour la prochaine fois. Un passage qui a modifié quelque
chose est aussi une note dans `meta/consolidation/`. **Afficher les détails**
liste chaque modification et ce qui est resté inchangé, avec la raison donnée
par le modèle. **Annuler** revient sur une modification ou sur tout le passage.

palaia n'annule une modification que si personne n'a modifié la note
depuis. Si toi ou une app d'IA l'avez modifiée ensuite, l'annulation est
refusée et t'indique quelle modification ultérieure bloque, pour que rien
de ce que tu as fait plus tard ne soit perdu. Une annulation remet chaque
note exactement dans l'état où elle était, commentaires de son en-tête
compris, et restaure toutes les notes d'une modification ou aucune.

## Quel modèle, et ce que ça coûte {#which-model-and-what-it-costs}

Un passage utilise le modèle que tu as choisi sous **Réglages › Modèle**
(voir [Outils d'IA sur ton serveur](/ai-tools/)) ; une mémoire peut aussi
utiliser son propre modèle. Sans modèle, rien n'est rangé, quelle que soit
ta réponse. Avec une clé d'API, la limite de dépenses mensuelle que tu as
fixée là-bas s'applique : quand elle est atteinte, les passages sont mis
en pause jusqu'au mois suivant et le journal l'indique. Chaque groupe de
notes correspond à un court appel au modèle ; une mémoire inchangée n'en
fait aucun.

Quand le modèle choisi ne peut pas travailler (l'outil d'IA est déconnecté
ou n'est plus installé, palaia ne peut pas l'exécuter en sécurité sur ce
serveur, ou la clé d'API a atteint sa limite mensuelle), l'Aperçu indique
**palaia ne peut pas ranger pour l'instant**, avec **Corriger**.
