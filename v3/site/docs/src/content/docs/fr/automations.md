---
title: Automatisations
description: "Quand ceci arrive, fais cela : de petites règles qui réagissent à ce qui se passe dans ta mémoire, sans rien taper."
translated_from:
  _frontmatter: "174011e1b9"
  _intro: "3d90bd74b6"
  the-shape-of-a-rule: "839a186376"
  a-few-to-start-from: "73219c70f0"
  trying-a-rule-before-its-live: "9676467ed0"
  agent-targets: "d0ba6f44e7"
  webhooks: "da8af098ad"
---

Une automatisation est une simple règle « quand ceci arrive, alors fais
cela », créée à partir d'un formulaire dans le tableau de bord : rien ici
ne demande d'écrire du code.

## La forme d'une règle {#the-shape-of-a-rule}

Chaque automatisation a les trois mêmes parties :

1. **Quand** : quelque chose qui s'est passé. Une note est créée, modifiée
   ou capturée, palaia a besoin de ta relecture, palaia a fini de classer
   des notes, un problème est détecté, une app d'IA se connecte pour la
   première fois depuis le démarrage de palaia, ou n'importe quoi d'autre.
2. **Seulement quand** : une condition facultative pour restreindre la
   règle, afin qu'elle ne se déclenche que dans les cas qui t'intéressent
   vraiment. Elle vérifie ce qui s'est passé, d'où ça vient, la mémoire où
   c'est arrivé, ou un détail de l'événement : par exemple « seulement pour
   la mémoire `work` ».
3. **Alors** : ce qui se passe. **M'envoyer une notification** (affichée
   dans le tableau de bord), **Enregistrer une note dans la boîte de
   réception d'une mémoire**, **Enregistrer une valeur dans le bloc-notes**,
   **Lancer un de mes agents palaia**, **Envoyer un message par la
   messagerie de palaia** (à une session d'IA, y compris une session Claude
   Code) ou **Le confier à un agent externe (cible d'agent)** ; voir
   [Cibles d'agents](#agent-targets). Pour envoyer chaque événement à un
   autre système, utilise un [webhook](#webhooks).

Ce que palaia fait lui-même pour une règle n'a lieu qu'une fois par
événement. Si palaia s'arrête en plein milieu, il termine la règle après le
redémarrage, sans deuxième message, notification, note ni exécution d'agent.

Les règles ne tournent pas en rond. Une note enregistrée par une règle ne
déclenche aucune autre règle, et une règle ne lance jamais un agent palaia à
cause de quelque chose que cet agent a fait lui-même. Les notes enregistrées
par les règles et les agents, palaia les classe à son prochain passage
habituel, en général dans les 15 minutes.

![Le formulaire d'une nouvelle automatisation : le nom, quand elle démarre (un problème est trouvé), une condition facultative et ce qu'elle fait (envoyer une notification)](./images/automations-editor.webp)

## Quelques règles pour commencer {#a-few-to-start-from}

Quand la liste est vide, l'écran des automatisations propose une poignée de
règles toutes prêtes, par exemple « Me prévenir quand palaia a besoin d'une
relecture ». Si tu en choisis une, l'éditeur se remplit avec la règle déjà
construite ; rien ne s'exécute tant que tu ne l'as pas vérifiée et
enregistrée toi-même.

## Essayer une règle avant de l'activer {#trying-a-rule-before-its-live}

Chaque règle a un bouton **Tester** qui l'exécute une fois, tout de suite.
Le test n'envoie aucune vraie donnée d'événement : une règle avec une
condition indique donc en général **Condition non remplie**, et
ne fait rien. Une règle sans condition exécute vraiment son action (elle
envoie la notification, enregistre la note ou définit la valeur), alors
vérifie ce que fait la partie « alors » avant de la tester. Chaque fois
qu'une règle se déclenche, en vrai ou en test, c'est consigné avec le
résultat : tu vois ainsi d'un coup d'œil si une règle créée il y a un
moment fait encore quelque chose.

Quand une règle échoue, la liste la marque **En échec** et dit pourquoi, et
palaia t'envoie une notification. Il ne la répète pas à chaque nouvel échec.
La marque disparaît dès que la règle fonctionne à nouveau. Les
[webhooks](#webhooks) l'affichent de la même façon.

## Cibles d'agents {#agent-targets}

Une cible d'agent est un agent ou un service externe à qui palaia peut
confier du travail. Tu la configures une fois dans **Automatisations ›
Cibles d'agents** avec **Ajouter une cible d'agent**, puis tu la choisis
dans le *Alors* d'une automatisation ou dans une
[règle Telegram](/telegram/#decide-where-messages-go). Il en existe quatre
sortes :

- **Routine Claude** : une routine Claude Code enregistrée que palaia lance
  par son déclencheur API. Chaque appel lance une nouvelle session, et le
  prompt enregistré de la routine doit dire quoi faire du texte que palaia
  envoie.
- **Claude Managed Agent** : un agent que tu héberges avec Claude Managed
  Agents. palaia garde une session par automatisation ou par discussion
  Telegram, et la réponse de l'agent revient dans la discussion Telegram.
- **Agent d'espace de travail ChatGPT** : un agent d'espace de travail
  ChatGPT (Business ou Enterprise) que palaia lance par son canal API.
- **Service web** : tout service qui accepte une requête web, comme ton
  propre serveur, Zapier ou n8n.

Les jetons et les clés vont directement dans le coffre de secrets de
palaia ; palaia ne les affiche plus jamais. Ce que palaia transmet est
marqué comme venant de l'extérieur, pour que l'agent le traite comme une
information et non comme tes instructions. Comme une cible décide où va une
clé enregistrée, ajouter ou modifier une cible demande la connexion au
tableau de bord (Réglages › Accès et connexion).

Chaque cible et chaque automatisation ont une limite d'appels par heure
(20 si tu ne la changes pas). Quand un appel échoue, palaia ne réessaie que
là où cela ne peut pas lancer l'agent deux fois : une routine Claude, ou un
message à un Managed Agent, qui est peut-être déjà arrivé n'est pas renvoyé.
Si palaia s'arrête au milieu d'un tel appel d'une automatisation, le journal
de l'automatisation affiche la livraison comme **Incertain**, et palaia ne la
renvoie pas non plus après le redémarrage.
**Tester** envoie un court message de test comme un vrai appel. Les détails
de chaque sorte sont dans la
[référence des cibles d'agents](https://github.com/byte5ai/palaia/blob/main/v3/docs/targets.md).

## Webhooks {#webhooks}

Pour que palaia informe un autre système de ce qui se passe, ouvre
**Automatisations › Webhooks** et choisis **Ajouter une adresse** :

- **Adresse** : l'adresse complète `https://` (ou `http://`) de ton serveur
  qui doit recevoir les événements.
- **Événements** : facultatif. Laisse vide pour tous les événements, ou
  liste ceux que tu veux, séparés par des virgules, par exemple
  `memory.entry.created, doctor.finding`.

Quand tu ajoutes l'adresse, palaia affiche une seule fois sa **clé de
signature**. Copie-la à ce moment-là : palaia ne peut pas la montrer une
seconde fois. Pour chaque événement qui correspond, palaia envoie une
requête `POST` avec l'événement en JSON, signée avec cette clé :

| En-tête | Ce qu'il contient |
|---|---|
| `X-Palaia-Signature` | `sha256=` suivi du HMAC-SHA256 du corps brut de la requête, calculé avec la clé de signature |
| `X-Palaia-Event` | le nom de l'événement, par exemple `memory.entry.created` |
| `X-Palaia-Event-Id` | l'ID de l'événement, identique à chaque nouvel essai, pour que tu puisses ignorer un événement déjà traité |
| `X-Palaia-Delivery-Attempt` | `1` au premier essai, puis augmente à chaque nouvel essai |

Ton serveur doit vérifier la signature et répondre avec un statut `2xx`.
S'il ne répond pas ou répond par une erreur, palaia réessaie quelques fois
avec des pauses de plus en plus longues, jusqu'à cinq essais en tout.
Chaque adresse a un interrupteur pour la mettre en pause, et tu peux la
supprimer.

Quelques-uns des événements que tu peux choisir, pour une automatisation
ou un webhook :

| Événement | Quand il se produit |
|---|---|
| `memory.entry.created` | une note est créée |
| `memory.entry.updated` | une note est modifiée |
| `memory.entry.deleted` | une note est supprimée |
| `inbox.captured` | une note est capturée |
| `curator.capture.needs_review` | palaia a besoin de ta relecture |
| `curator.run.finished` | palaia a fini de classer des notes |
| `consolidation.run.finished` | palaia a fini de ranger une mémoire |
| `doctor.finding` | un problème est détecté |
| `client.connected` | une app d'IA se connecte pour la première fois depuis le démarrage de palaia |

La liste complète, avec ce que contient chaque événement, se trouve dans la
[référence des événements](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
