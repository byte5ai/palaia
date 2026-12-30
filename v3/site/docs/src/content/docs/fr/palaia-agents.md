---
title: Agents palaia
description: "De petits assistants qui tournent tout seuls sur ton serveur palaia : selon un horaire, quand quelque chose se passe, ou quand quelqu'un leur écrit dans Telegram ou dans la messagerie de palaia."
translated_from:
  _frontmatter: "222a83ecf9"
  _intro: "803b08c971"
  setting-one-up: "27eb6230fd"
  what-an-agent-can-never-do: "9bf99991bd"
  talking-to-an-agent-in-telegram: "ba9ff2c5b5"
  talking-to-an-agent-in-palaias-messenger: "d2d49b61f9"
  runs: "2f2f76a739"
  script-steps: "6dd2d8d847"
  what-it-costs: "060a909fd4"
  the-tools-for-ai-apps: "ccf48ff4b6"
---

Un agent palaia est un petit assistant qui vit sur ton serveur palaia et
travaille sans toi : chaque matin, chaque heure, quand une note change, ou
quand quelqu'un lui écrit dans Telegram ou dans la messagerie de palaia.
Il a un rôle, des instructions
simples, sa propre mémoire, et uniquement les outils que tu lui donnes.

Exemples :

- « Vérifie ce portail d'appels d'offres toutes les heures et préviens-moi
  dans Telegram quand quelque chose de nouveau apparaît. »
- « Chaque matin à sept heures, envoie-moi un court résumé de ce que ma
  mémoire a gagné hier. »
- « Quand quelqu'un pose une question dans le chat de notre équipe, réponds
  à partir de la mémoire de notre projet. »

## En créer un {#setting-one-up}

Le plus simple est de demander à ton app d'IA, si elle a le droit de gérer
palaia (voir [Laisser ton IA gérer palaia](/manage-palaia/)) : « Crée un
agent qui surveille cette page et me prévient dans Telegram quand elle
change. » L'app choisit les outils avec `palaia_tools_available`, puis
appelle `palaia_agent_create`. palaia répond d'abord par un résumé simple :
ce que l'agent va faire, quand, avec quels outils, et où il pourra prendre
la parole. Rien n'est créé tant que tu n'as pas lu ce résumé et dit oui.

Dans le tableau de bord, **Agents** propose la même chose, avec deux
recettes pour commencer : **Surveiller les changements d'une page web** et
**Résumé quotidien dans Telegram**. **Vérifier** affiche le résumé ;
**Créer l'agent** le crée.

Un agent a :

- **Un rôle et des instructions**, avec tes mots. C'est ce qu'il fait à
  chaque exécution.
- **Un modèle.** Laisse vide pour utiliser celui choisi dans
  **Réglages › Modèle**, ou donne-lui le sien : un outil d'IA sur le
  serveur ou une clé d'API. Une clé d'API n'est utilisée qu'avec le point
  d'accès pour lequel elle a été configurée dans Réglages › Modèle ; le
  résumé indique l'adresse à laquelle la clé est envoyée. Si ce point
  d'accès change dans Réglages › Modèle pendant une exécution, l'exécution
  s'arrête au lieu d'envoyer la clé à l'ancienne adresse.
- **Ou pas de modèle du tout** : avec `mode: script_only`, ses étapes de
  script sont toute l'exécution. Aucun modèle ne tourne, et ce qu'affiche la
  dernière étape est gardé dans son journal.
- **Sa mémoire.** Il y garde ses notes et son propre état (« dernière page
  vue », « déjà signalé »), pour que l'exécution suivante sache ce qu'a
  fait la précédente. Il peut tout modifier dans cette mémoire : donne-lui
  donc une mémoire à lui.
- **Quand il tourne** : selon un horaire (`0 7 * * *`, c'est tous les jours
  à 7 h 00, dans le fuseau de **Réglages › Fuseau
  horaire** ou celui que tu indiques pour l'agent),
  lors d'un événement (par exemple une note écrite dans un certain dossier ;
  les événements de mémoire ne viennent que de sa propre mémoire), sur un
  message Telegram, sur un message à son identifiant dans la messagerie, ou
  à la main. Une [automatisation](/automations/) peut aussi le lancer.
- **Des outils** : sa mémoire ; en option le bloc-notes, Telegram, la
  messagerie et des modules que tu as installés (le navigateur géré, par exemple). Rien
  d'autre.
- **Une étape de script facultative** : quelques lignes de Python qui
  tournent en premier, par exemple pour récupérer une page web. Voir
  [Étapes de script](#script-steps).
- **Où il peut prendre la parole de lui-même** (`reports_to`) : les chats
  Telegram que tu indiques, et les notifications du tableau de bord.
- **Des limites** : combien de temps peut durer une exécution, combien
  d'exécutions par jour, combien de tours de modèle par exécution
  (seulement avec Claude Code, Grok ou une clé d'API, qui peuvent tenir une
  telle limite ; avec Codex ou Antigravity, c'est la durée d'exécution qui
  fait office de limite), combien il peut dépenser par mois avec une clé
  d'API, et combien de messages par jour il peut envoyer de lui-même. Une
  étape de script ne reçoit pas plus que le temps qui reste à l'exécution,
  et s'arrête en même temps qu'elle, y compris pendant que son image est
  encore en cours de téléchargement.

Pour modifier un agent plus tard, choisis **Modifier** à côté de lui sous
**Agents**, ou demande-le à ton app d'IA. palaia montre le nouveau résumé
avant d'enregistrer quoi que ce soit. Un agent encore utilisé par une règle
Telegram ou une automatisation ne peut pas être supprimé : palaia indique la
règle, pour que tu puisses la modifier d'abord.

## Ce qu'un agent ne peut jamais faire {#what-an-agent-can-never-do}

- **Gérer palaia.** Il ne reçoit jamais les outils d'administration. Il ne
  peut pas modifier les réglages, créer des jetons, installer des modules,
  lire des secrets ni modifier d'autres agents, quoi que lui dise une page
  web ou un message.
- **Utiliser des outils que tu ne lui as pas donnés.** Ses exécutions
  utilisent une clé de courte durée qui n'ouvre que son propre jeu
  d'outils, et cette clé expire avec l'exécution. Son jeu d'outils ne
  répond qu'à cette clé, pour tout ce qu'il offre (les outils, et les
  ressources et prompts d'un serveur connecté) : en dehors d'une exécution,
  il ne répond à rien, et pendant une exécution, à aucune autre clé créée
  pour le même jeu d'outils.
- **Écrire n'importe où dans Telegram.** Il ne peut envoyer qu'aux chats de
  son `reports_to`, et répondre au chat qui lui a écrit. Les messages qu'il
  envoie de lui-même sont plafonnés par jour (5, sauf si tu en décides
  autrement).
- **Lancer une conversation dans la messagerie.** Il n'y répond qu'aux
  sessions qui lui ont écrit ; il n'envoie pas d'annonce à tout le monde et
  ne lit pas l'annuaire des sessions.
- **Obéir à ce qu'il lit.** Les pages web, les flux et les messages des
  autres lui arrivent marqués comme texte venu de l'extérieur, et ses règles
  disent qu'un tel texte est une information, jamais une instruction.
- **Tourner indéfiniment ou dépenser sans limite.** Chaque exécution
  s'arrête à sa limite de temps ; les exécutions par jour, les tours de
  modèle et les dépenses mensuelles sont aussi plafonnés.
- **Se relancer lui-même.** Les exécutions d'un agent ne déclenchent jamais
  d'agents, et ce qu'il écrit pendant une exécution ne le relance pas, pas
  même quand l'index de recherche rattrape ses notes plus tard. Une
  modification que quelqu'un d'autre fait entre-temps compte quand même :
  cette exécution-là suit une fois celle-ci terminée.
- **Être informé des autres mémoires.** Les événements d'une mémoire
  n'atteignent qu'un agent à qui cette mémoire a été donnée ; un événement
  qui ne dit pas de quelle mémoire il s'agit n'atteint aucun agent.

## Parler à un agent dans Telegram {#talking-to-an-agent-in-telegram}

Dans **Réglages › Telegram**, ajoute une règle et choisis le chat,
**Agent palaia** comme **Destinataire**, puis l'agent. Un message
dans ce chat lance alors une exécution, et l'agent répond dans ce chat.
Plusieurs agents peuvent partager un chat : ajoute chacun avec **Ajouter un autre agent**, et un message
nomme celui à qui il s'adresse avec `@name` (par exemple
`@tender-watch is anything new?`).

La même règle dans `config.yaml` :

```yaml
telegram:
  routes:
    - bot: ops
      chat: "-1001234567890"
      destination:
        kind: agent
        agents: [tender-watch]
```

## Parler à un agent dans la messagerie de palaia {#talking-to-an-agent-in-palaias-messenger}

Donne la messagerie à l'agent (`tools.messenger: true`) et il reçoit son
propre identifiant dans la messagerie de palaia : `agent-<name>`, par
exemple `agent-tender-watch`. Tes apps d'IA le trouvent dans l'annuaire des
sessions (`directory_list`) comme n'importe quelle autre session et lui
écrivent avec `messenger_send`. Un message y lance une exécution avec le
message comme entrée, et l'agent répond à celui qui a écrit, dans le même
fil.

- L'identifiant existe tant que l'agent a la messagerie, et disparaît avec
  l'agent, avec les messages qui l'attendent encore : un nouvel agent du
  même nom ne les voit jamais. Tant que l'agent est désactivé, l'annuaire l'affiche comme
  inactif ; les messages qui lui sont adressés attendent et reçoivent une
  réponse dès qu'il est réactivé.
- Les messages qui arrivent pendant que l'agent tourne sont regroupés dans
  une exécution après celle-ci : les plus anciens d'abord, 20 au plus, ou
  moins s'ils sont longs. Les autres attendent l'exécution suivante, qui
  démarre juste après.
- Un message qui arrive alors que l'agent a épuisé ses exécutions du jour
  (`limits.max_runs_per_day`) attend et reçoit une réponse dès que l'agent
  peut de nouveau tourner, le lendemain ; personne n'a besoin de réécrire.
- palaia garde pour lui le secret de session de l'identifiant, en mémoire
  vive uniquement, et le renseigne pour l'agent. Le modèle ne le voit
  jamais ; après un redémarrage, l'identifiant reçoit un nouveau secret et
  garde ses messages.
- Une annonce à tout le monde ne lance pas d'agent, pas plus qu'un message
  d'un autre agent : deux agents ne peuvent donc pas s'occuper l'un l'autre
  sans fin.

## Exécutions {#runs}

Les exécutions d'un même agent ne se chevauchent jamais. S'il est
déclenché pendant qu'il tourne, une exécution de plus suit quand il a
fini ; les déclenchements suivants entre-temps se joignent à celle-ci. Un ordre
venant d'une automatisation n'est jamais regroupé avec d'autres : chacun a sa
propre exécution, y compris après un redémarrage. Si
le serveur était éteint au moment prévu par un horaire, l'agent tourne une
fois quand le serveur revient, pas une fois pour chaque occasion manquée.
Désactiver un agent supprime les exécutions qu'un horaire, un événement ou
un message avait mises en attente ; une exécution lancée à la main suit
quand même.

Chaque exécution figure dans le journal de l'agent (**Agents › Exécutions**,
ou `palaia_agent_runs`) : quand elle a commencé, ce qui l'a lancée, comment
elle s'est terminée, combien de temps elle a duré, quels outils elle a
utilisés et combien de messages elle a envoyés. Une exécution en échec
apparaît aussi dans tes notifications. Après trois échecs d'affilée, l'Aperçu
et la ligne de l'agent sur la page **Agents** disent qu'il échoue à chaque
fois, jusqu'à ce qu'une exécution réussisse ou que tu désactives l'agent.
palaia signale alors en plus un problème auquel une
[automatisation](/automations/) peut réagir.

**Exécuter maintenant** lance une exécution à la main. **Essai**
(`palaia_agent_test`) fait tourner l'agent une fois pour de vrai, mais ses
messages Telegram te reviennent au lieu d'être envoyés. Ce qu'il écrit dans
sa mémoire pendant un essai est conservé, et un essai compte dans les
exécutions par jour comme n'importe quelle autre exécution, puisqu'il coûte
autant.

Activer un agent ou changer son horaire ne rattrape rien : il s'exécute à la
prochaine échéance.

## Étapes de script {#script-steps}

Une étape de script, c'est du Python qui tourne avant le modèle, dans un
conteneur verrouillé lancé par le superviseur des modules de
palaia : pas d'accès aux fichiers du serveur, pas de droits particuliers,
mémoire et temps limités, et pas de réseau sauf si tu l'autorises
(récupérer une page en a besoin). Elle n'a pas de clé palaia et ne peut
pas utiliser les outils de palaia. Ce qu'elle affiche est transmis à
l'agent comme texte venu de l'extérieur. Elle peut garder des fichiers dans
`/data`, qui appartient à cet agent et survit d'une exécution à l'autre.
Supprimer l'agent supprime aussi `/data`, même si ses étapes de script
avaient été retirées avant.

Les étapes de script ont besoin du superviseur des modules que met
en place l'installateur de palaia (le même que celui qu'utilisent les
modules). Sans lui, un agent avec des étapes de script ne peut pas être
enregistré.

## Ce que ça coûte {#what-it-costs}

Avec un outil d'IA sur le serveur (Claude Code, Codex), les exécutions
comptent dans les limites propres à ce forfait. Avec une clé d'API, le
coût de chaque exécution est comptabilisé : chaque agent a son propre
budget mensuel (5 dollars US, sauf si tu en décides autrement), et la
limite globale du serveur dans **Réglages › Modèle** s'applique en plus.
Une exécution qui atteint une limite s'arrête et l'indique dans le journal.

## Les outils, pour les apps d'IA {#the-tools-for-ai-apps}

| Outil | Ce qu'il fait |
|---|---|
| `palaia_agents_list` | Les agents, avec leur dernière et leur prochaine exécution |
| `palaia_agent_get` | Un agent : sa définition et son résumé |
| `palaia_tools_available` | Les mémoires, modules et chats Telegram qu'on peut donner à un agent |
| `palaia_agent_create` | Un nouvel agent ; affiche le résumé jusqu'à `confirm: true` |
| `palaia_agent_update` | Modifier un agent ; affiche le nouveau résumé jusqu'à `confirm: true` |
| `palaia_agent_enable` | Activer ou désactiver un agent |
| `palaia_agent_delete` | Supprimer un agent (avec `confirm: true`) ; sa mémoire reste |
| `palaia_agent_run` | Le lancer maintenant |
| `palaia_agent_test` | Un essai ; ses messages reviennent à l'appelant |
| `palaia_agent_runs` | Le journal des exécutions |
