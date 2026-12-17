---
title: Agents et messages
description: Vois quelles sessions d'IA sont actives en ce moment, et laisse-les se passer du travail via ta mémoire.
translated_from:
  _frontmatter: "17f8114202"
  _intro: "4eada4495d"
  whos-active-right-now: "bc5a2baf6e"
  letting-sessions-hand-work-to-each-other: "4b2c3be93c"
  what-you-can-do-about-it: "b698fd6ec8"
---

Ta mémoire n'est pas seulement un endroit où l'on enregistre des choses : les
sessions d'IA connectées peuvent aussi se voir entre elles et se passer du
travail, et toi, tu peux à tout moment regarder, intervenir ou tout arrêter.
Cette page couvre ces deux aspects.

## Qui est actif en ce moment {#whos-active-right-now}

L'onglet **Apps d'IA › Sessions en cours** du tableau de bord liste chaque
session d'IA qui s'est signalée, avec les colonnes **Session**,
**Travaille sur** (la tâche que la session a indiquée), **App**,
**Vue pour la dernière fois** et **Statut**. Une session restée silencieuse
un moment s'affiche comme **Inactive**, au lieu de sembler active pour
toujours.

<!-- screenshot: AI apps › Live sessions, live directory on the left, message
     flows on the right -->

## Laisser les sessions se passer du travail {#letting-sessions-hand-work-to-each-other}

Une session peut chercher une autre session active qui correspond à ce dont
elle a besoin (« un assistant qui travaille déjà sur la sortie de la version » plutôt
qu'un nom qu'on lui aurait donné à l'avance) et lui envoyer un court
message : une question, un point d'avancement, une vraie passation de
travail. Un contenu long ne voyage jamais dans le message lui-même : le
message indique où se trouve déjà le détail dans ta mémoire. La session qui
le reçoit lit donc le contenu complet à l'endroit unique où il est conservé,
et non dans une copie qui pourrait devenir obsolète.

Une session Claude Code lancée avec le plugin de canal de palaia (voir
[Telegram](/telegram/#talk-to-a-claude-code-session)) reçoit un tel message
dès qu'il arrive, sans avoir à vérifier, et Claude peut y répondre
directement.

Tu vois ce trafic dans le même onglet Sessions en cours, sous **Messages**,
une ligne par message (expéditeur, destinataire, objet) : le titre d'abord,
le texte complet quand tu ouvres la ligne. Cette vue est réservée à
l'administrateur ; les sessions elles-mêmes ne voient pas tout l'historique
des autres, seulement ce qui leur a été adressé.

## Ce que tu peux y faire {#what-you-can-do-about-it}

Trois commandes, toujours disponibles sur le même écran :

- **Terminer la conversation** (ouvre d'abord un message) : les messages de
  cette conversation que personne n'a encore lus sont supprimés et ne seront
  pas distribués. Cela ne bloque pas la conversation : un message envoyé
  dedans par la suite passe quand même.
- **Retirer** une session de la liste. Cela ne fait que ranger la liste : si
  la session tourne encore, elle réapparaît la prochaine fois qu'elle se
  signale. Elle ne retire aucun accès ; pour cela, révoque la clé d'accès ou
  la connexion de l'app sous **Apps d'IA** (**Révoquer l'accès**).
- **Envoyer un message** toi-même, en tant qu'administrateur, à une session
  (son ID dans la liste) ou à toutes les sessions (`*`) : le même message
  court qu'une session enverrait, rempli via un formulaire au lieu d'être
  tapé sous forme de commandes.

Ces trois commandes restent volontairement réservées au tableau de bord :
c'est le genre d'action qui doit toujours passer par un écran auquel tu as
dû te connecter, jamais par un simple message de chat. Une version en
lecture seule de la même vue est aussi disponible dans un client de chat qui
la prend en charge, pour jeter un œil à ce qui se passe sans passer au
tableau de bord ; tout ce qui modifie quelque chose doit quand même se faire
depuis le tableau de bord lui-même.
