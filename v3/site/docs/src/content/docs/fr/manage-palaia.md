---
title: Laisser ton IA gérer palaia
description: "Autorise une app d'IA à modifier les réglages de palaia et à lancer ses actions (installer une mise à jour, faire une sauvegarde, connecter un outil) en le lui demandant avec des mots simples."
translated_from:
  _frontmatter: "efa4438dc7"
  _intro: "c33f3a1878"
  what-an-allowed-app-can-do: "dc4eb3b73b"
  only-you-in-the-dashboard: "6a3d150b4e"
  it-says-what-happens-before-it-happens: "eba15001f8"
  allow-an-app: "91a1924814"
  see-what-it-did: "e75c4d2650"
  take-it-back: "b2316ed4ad"
  things-to-know: "8f36bd09c7"
---

palaia connecte tes apps d'IA à ta mémoire et à tes outils. Il peut aussi
laisser l'une de ces apps gérer palaia lui-même : tu dis à Claude
« installe la mise à jour de palaia » ou « passe palaia sur les versions de
test », et il le fait, via la connexion qu'il utilise déjà.

C'est désactivé pour chaque app tant que tu ne l'as pas activé pour elle.

## Ce que peut faire une app autorisée {#what-an-allowed-app-can-do}

Presque tout ce que le tableau de bord peut modifier ou lancer (ce qui
reste entre tes mains est listé [plus bas](#only-you-in-the-dashboard)) :

- **État et mises à jour** : comment va palaia, chercher une mise à jour,
  l'installer, choisir entre les versions publiées seulement ou aussi les
  versions de test. L'installation fonctionne là où le tableau de bord a
  le bouton **Mettre à jour maintenant**. Là où il ne l'a pas, l'app te
  donne à la place la commande unique qui installe la mise à jour, la même
  que celle qu'affiche Réglages › Mises à jour (voir
  [Plus tard : mettre à jour](/install/#later-updating)).
- **Réglages** : lire et modifier chaque réglage sous **Réglages › Accès et
  connexion**, **Réglages › Route réseau** et **Réglages › Mises à jour**,
  et redémarrer palaia.
- **Sauvegardes** : lister les destinations de sauvegarde, en lancer une
  tout de suite, et configurer, lancer ou arrêter
  **Copier les notes vers Git** pour une mémoire.
- **Mémoires** : en créer une, fermer une mémoire temporaire, copier des
  notes dans une mémoire durable, décider des propositions à vérifier,
  importer des notes, configurer, lancer et annuler le rangement.
- **Connexions** : lister les apps connectées, créer une clé d'accès, en
  révoquer une, et accorder ou retirer cette même autorisation à une autre
  app.
- **Modules et outils** : installer, mettre à jour, modifier les réglages,
  activer ou désactiver et retirer des modules, modifier les jeux d'outils,
  connecter des serveurs externes, stocker des secrets, supprimer les
  données qu'un module retiré avait conservées.
- **Outils d'IA et modèle** : installer un outil d'IA sur ton serveur, le
  connecter à ton compte (l'app te donne le lien et le code), le
  déconnecter, et choisir quel modèle classe et range tes mémoires. Voir
  [Outils d'IA sur ton serveur](/ai-tools/).
- **Agents et règles des agents** : créer des [agents
  palaia](/palaia-agents/) et les lancer, et modifier les
  [règles](/agent-rules/) que reçoivent tes agents de code.
- **Messages, Telegram, automatisations et webhooks** : la même chose que
  sur leurs pages du tableau de bord.

Ce que le tableau de bord ne peut pas faire, une app ne le peut pas non
plus : il n'y a aucun moyen d'atteindre la ligne de commande du serveur via
palaia. Une sauvegarde se restaure sur le serveur, comme le décrit
[Sauvegarder et restaurer](/backup-restore/).

## Toi seul, dans le tableau de bord {#only-you-in-the-dashboard}

Certaines choses, aucune app ne peut les faire, pas même une app autorisée
à gérer palaia. Tu les fais toi-même dans le tableau de bord :

- **Le mot de passe des sauvegardes** : le définir, le changer ou le
  remplacer.
- **Les identifiants** : saisir une clé, où elle peut être envoyée, qui
  peut l'utiliser, ses règles, la mettre en pause et la supprimer. Une app
  peut seulement préparer un identifiant et te donner le lien vers le
  formulaire où tu saisis la clé (voir [Identifiants](/credentials/)).
- **Les ordinateurs** : laisser un ordinateur utiliser tes identifiants
  quand il le demande, et en déconnecter un, sous
  **Réglages › Appareils**.
- **La connexion aux outils qui demandent ton compte** : connecter palaia,
  saisir un client que tu as enregistré, et se déconnecter, sur la page
  **Modules** (voir
  [Les outils auxquels tu te connectes](/marketplace/#tools-you-sign-in-to)).
  Retirer un tel outil ou changer son adresse met fin à la connexion : cela
  aussi, c'est donc à toi de le faire.
- **Répondre à une connexion** : la page où tu cliques sur **Autoriser**
  quand une app se connecte avec ton compte palaia.

## Ce qui va se passer est dit avant {#it-says-what-happens-before-it-happens}

Certaines modifications sont difficiles à annuler ou interrompent palaia un
moment, par exemple : installer une mise à jour, redémarrer, changer qui
peut accéder à palaia, installer, mettre à jour ou retirer un module ou
modifier ses réglages, installer ou déconnecter un outil d'IA, passer à une
clé d'API payante, fermer une mémoire, importer des notes, arrêter une copie
git, révoquer une connexion, supprimer un jeu d'outils, un secret, une
automatisation ou un webhook, retirer un bot Telegram, une règle ou une
autorisation d'envoi, déconnecter un serveur externe, modifier ou supprimer
un agent palaia, modifier les règles des agents, créer une clé d'accès qui
peut gérer palaia, ou laisser une autre app le gérer. Pour celles-ci, l'app
reçoit d'abord une description simple de ce qui se passerait (« Nothing was
changed yet. This would: … ») et doit vérifier avec toi. palaia ne le fait
que lorsqu'elle rappelle avec ton accord.

Si une modification devait couper la connexion de l'app elle-même
(révoquer sa propre clé, retirer sa propre autorisation, supprimer le jeu
d'outils qu'elle utilise), la description le dit aussi. Tu peux toujours
l'annuler dans le tableau de bord.

## Autoriser une app {#allow-an-app}

Choisis l'un de ces trois endroits :

- **Quand une app se connecte avec ton compte palaia.** La page où tu
  cliques sur **Autoriser** a une case à part, *Laisser cette app gérer
  palaia : mises à jour, réglages, sauvegardes, connexions*. Elle n'est
  jamais cochée à ta place, même si l'app le demande.
- **Quand tu crées une clé d'accès** sous **Apps d'IA**, ouvre
  **Plus d'options** et coche *Laisser … gérer palaia*.
- **Plus tard**, sous **Apps d'IA › Gérer palaia** : chaque app connectée
  y figure avec sa dernière requête et **Autoriser** ou **Retirer**.

Pour autoriser une app, tu dois être connecté au tableau de bord, dans
tous les modes (ce n'est pas nécessaire pour retirer l'autorisation) : sur
un palaia dont le tableau de bord ne demande pas de connexion, active-la
d'abord sous **Réglages › Accès et connexion**.

N'autorise cela que pour une app à qui tu fais confiance comme à toi-même.
Une app connectée avec ton compte reçoit l'autorisation à son prochain
renouvellement de connexion, dans les 15 minutes.

## Voir ce qu'elle a fait {#see-what-it-did}

**Réglages › Activité** liste chaque appel : quelle app, quelle action,
avec quelles valeurs, et comment ça s'est terminé (fait, demandé d'abord,
ou pas fait). Les secrets comme les clés d'API s'affichent sous la forme
`[hidden]`, tout comme les en-têtes supplémentaires et les réglages
d'environnement d'un serveur externe que l'app connecte, au cas où une clé
y aurait été placée ; aucune action ne rend jamais un secret stocké à une
app. Il est demandé à une app de garder plutôt ces clés dans le coffre des
secrets de palaia.

## Retirer l'autorisation {#take-it-back}

Sous **Apps d'IA › Gérer palaia**, clique sur **Retirer**. Cela s'applique
dès le prochain appel de l'app. Révoquer la clé d'accès de l'app, ou la
déconnecter, met aussi fin à l'autorisation.

## Bon à savoir {#things-to-know}

- **Via internet.** En mode Cloud et Public, une app se connecte à palaia
  depuis l'endroit où elle tourne. Une app que tu as autorisée à gérer
  palaia peut aussi le faire depuis là : ne l'autorise donc que pour des
  apps dont tu protèges bien le compte.
- **Les sauvegardes demandent la connexion au tableau de bord.** Une
  sauvegarde contient toutes les clés que garde palaia. Sur un palaia dont
  le tableau de bord ne demande pas de connexion, les destinations de
  sauvegarde sont refusées, au tableau de bord comme aux apps. Active
  d'abord la connexion sous **Réglages › Accès et connexion**.
- **Modifier une mémoire ou un jeu d'outils reconnecte les apps.** Créer
  une mémoire ou modifier un jeu d'outils redémarre ce jeu d'outils : les
  apps qui y sont connectées, y compris celle qui l'a demandé, se
  reconnectent juste après.
- **Pour les curieux de technique**, l'autorisation est le scope
  `hub:admin`, et chaque appel est aussi publié sous la forme de
  l'événement `admin.action`.
