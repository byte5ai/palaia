---
title: Telegram
description: Parle à tes outils d'IA via tes propres bots Telegram, le hub décidant où va chaque message et qui peut répondre.
translated_from:
  _frontmatter: "2bd0f2f21a"
  _intro: "71f71222b1"
  what-happens-to-a-message: "2d063e1c2a"
  set-up-a-bot: "acc1d1d922"
  decide-where-messages-go: "d84cc5a2ba"
  let-an-ai-tool-answer: "ae2d870948"
  keep-an-eye-on-it: "077f549091"
  talk-to-a-claude-code-session: "3aeb0644f4"
---

palaia peut faire tourner tes bots Telegram. Un message que quelqu'un
envoie à l'un d'eux arrive au bon endroit sur ton hub, et tes outils d'IA
peuvent répondre via le bot, mais seulement dans les chats que tu as
autorisés. Tout se configure dans le tableau de bord sous
**Réglages › Telegram** ; tu n'as jamais à modifier un fichier ni à
redémarrer palaia pour ça.

## Ce qui arrive à un message {#what-happens-to-a-message}

Les messages de chaque bot sont triés selon **le chat d'où ils viennent**.
Pour chaque chat (ou pour « tous les chats de ce bot »), tu choisis où vont
ses messages :

- **vers une session d'agent**, sous forme de message qu'elle récupère la
  prochaine fois qu'elle vérifie,
- **dans l'une de tes mémoires**, sous forme de note qui attend d'être
  rangée,
- **sous forme d'événement**, qui peut déclencher l'une de tes
  [automatisations](/automations/),
- **vers un [agent palaia](/palaia-agents/)**, qui s'exécute et répond dans
  ce chat,
- **vers une session Claude Code** en cours d'exécution, qui peut répondre
  dans le même chat (voir plus bas),
- **vers une [cible d'agent](/automations/#agent-targets)**, un agent
  externe comme une routine Claude, un Claude Managed Agent, un agent
  d'espace de travail ChatGPT ou un service web. La réponse d'un Claude
  Managed Agent revient dans le chat en réponse au message ; les autres
  peuvent répondre avec les outils Telegram de palaia. Chacune de ces
  règles a sa propre limite d'appels par heure.

Un message venant d'un chat sans règle n'est livré nulle part. Il apparaît
sous *Messages récents* avec la mention « Aucune règle ne correspond »,
accompagné des clés de chat qu'une règle pourrait utiliser.

Tes outils d'IA ne peuvent **pas** lire tes chats Telegram. Les messages ne
leur parviennent que de la façon dont tu les as acheminés.

## Configurer un bot {#set-up-a-bot}

1. **Crée le bot.** Dans Telegram, écris à
   [@BotFather](https://t.me/botfather), crée un bot et copie le jeton qu'il
   te donne.
2. **Ajoute-le dans le tableau de bord.** Ouvre **Réglages › Telegram**, choisis
   **Ajouter un bot**, donne-lui un nom court (par exemple `support`) et
   colle le jeton. Le jeton est stocké chiffré sur ton hub et n'est plus
   jamais affiché.
   Sous **Comment les messages arrivent à palaia**, choisis :
   - **palaia va les chercher** : palaia demande à Telegram les nouveaux
     messages. Ça marche derrière un pare-feu et en mode Privé, et c'est le
     choix simple.
   - **Telegram les envoie** : Telegram livre chaque message à l'adresse
     publique de palaia, ce qui demande le mode Cloud ou Public (voir
     [Jeux d'outils et accès](/access/)). Saisis un **Secret de livraison**, une
     valeur aléatoire de ton choix. Ensuite, pointe toi-même le bot vers
     palaia avec l'appel `setWebhook` de Telegram : l'adresse est l'adresse
     publique de ton palaia suivie de `/telegram/webhook/` et du nom du bot,
     et `secret_token` est ce même secret de livraison. palaia refuse les
     messages qui ne le portent pas.
3. **Vérifie la connexion.** **Vérifier la connexion** demande à Telegram
   si le jeton fonctionne et affiche le `@username` du bot, ou la raison
   pour laquelle Telegram l'a refusé.
4. **Laisse-le voir le chat.** Dans un groupe, un bot ne voit que les
   messages qui le mentionnent, sauf si tu désactives **Group Privacy**
   dans BotFather (`/setprivacy`). Pour un canal, ajoute le bot comme
   administrateur.

## Décider où vont les messages {#decide-where-messages-go}

Envoie un message dans le chat. Sous *Messages récents*, il apparaît avec
la mention « Aucune règle ne correspond » et l'identifiant du chat. Clique
sur l'identifiant, choisis où doivent aller les messages de ce chat, et
enregistre. Le message suivant suit la règle.

Les identifiants de groupes et de canaux commencent par un signe moins
(`-1001234567890`) ; c'est normal. Une règle pour un chat précis l'emporte
toujours sur une règle pour « tous les chats ».

**Seulement certaines personnes.** Une règle peut aussi nommer les
personnes qu'elle accepte, sous **Avancé › Seulement ces personnes**, par leur
identifiant d'utilisateur Telegram (un nombre). Les messages de toute autre
personne dans ce chat ne sont pas livrés ; *Messages récents* affiche leur
identifiant, pour que tu puisses les ajouter s'ils doivent passer. Laisse
le champ vide pour accepter tout le monde dans le chat.

Une règle appartient au chat lui-même, pas à son `@nom` public : palaia
enregistre le numéro du chat, donc personne ne reçoit tes messages en
reprenant le nom.

**La messagerie d'une app d'IA.** Choisis une app d'IA ou un projet, et
palaia remet chaque message à la session qui y est ouverte à ce moment-là.
S'il y en a plusieurs, il prend la dernière utilisée. S'il n'y en a aucune,
le message n'est pas livré et n'est pas non plus gardé pour plus tard.

## Laisser un outil d'IA répondre {#let-an-ai-tool-answer}

L'envoi est **désactivé par défaut**. Sous *Qui peut envoyer*, clique sur
**Autoriser un jeu d'outils à envoyer** et choisis quel
[jeu d'outils](/access/#tool-sets) peut envoyer via quel bot vers quels
chats. Sous **Réglages › Avancé › Jeux d'outils**, ce même jeu d'outils
doit aussi avoir **Inclure les outils Telegram** activé. Un outil d'IA de
ce jeu d'outils peut alors envoyer des messages, y répondre, modifier ou
supprimer les siens dans exactement ces chats, et nulle part ailleurs.

## Garder un œil dessus {#keep-an-eye-on-it}

Réglages › Telegram affiche l'état de chaque bot (connecté, en échec avec
la dernière erreur, désactivé, ou sans jeton), le moment où il a reçu un
message pour la dernière fois, et les 50 derniers messages de tous les
bots : où chacun est allé, ou pourquoi il n'a pas été livré. Il ne stocke
ni n'affiche jamais le texte d'un message, et la liste repart de zéro quand
le hub redémarre.

Quand un message n'atteint personne, par exemple parce que l'agent est
désactivé ou que l'agent externe le refuse, l'entrée en donne la raison. Si
un agent devait répondre, le bot le dit aussi dans le chat.

## Parler à une session Claude Code {#talk-to-a-claude-code-session}

Tu peux écrire depuis Telegram à une session Claude Code sur ton
ordinateur, et elle répond dans le même chat. Cela utilise les *channels*
de Claude Code, qu'Anthropic présente encore comme un aperçu de recherche
(research preview).

1. **Achemine le chat.** Sur la page Telegram, donne une règle au chat et
   choisis **Session Claude Code**. Une session déjà à l'écoute figure dans la
   liste. Sinon, choisis le jeu d'outils dont la
   session reçoit les messages, et garde le nom de canal `claude-code` ou
   donne à chaque ordinateur son propre nom (par exemple `laptop`). Seule
   une session connectée avec une clé d'accès pour ce jeu d'outils les
   reçoit.
2. **Laisse le jeu d'outils répondre là-bas.** Sous *Qui peut envoyer*,
   autorise le jeu d'outils qu'utilise la session à envoyer vers ce chat.
   Une session ne reçoit que les messages des chats auxquels elle a le
   droit de répondre.
3. **Configure le plugin.** Crée une clé d'accès pour ce jeu d'outils et
   enregistre ces lignes dans `~/.claude/channels/palaia/.env` sur ton
   ordinateur :

   ```text
   PALAIA_HUB_URL=https://your-palaia/mcp/default/
   PALAIA_TOKEN=ta clé d'accès
   PALAIA_CHANNEL=claude-code
   ```

   Si tu définis plutôt `PALAIA_HUB_URL` dans l'environnement, définis
   aussi la clé à cet endroit : le plugin ignore alors l'adresse et la clé
   du fichier.

4. **Installe-le et démarre Claude Code avec.** Le plugin demande Node.js
   18 ou plus récent :

   ```bash
   claude plugin marketplace add byte5ai/palaia
   claude plugin install palaia-channel@palaia
   claude --dangerously-load-development-channels plugin:palaia-channel@palaia
   ```

   Claude Code demande une fois s'il doit charger le canal. Cela ne
   fonctionne que dans une session interactive normale, pas avec
   `claude -p`.

Tant que la session tourne, la règle sur la page Telegram indique quel
ordinateur écoute. Une deuxième session du même jeu d'outils avec le même
nom de canal ne lui prend pas les messages : elle attend, et prend le
relais quand la première session se termine, ou tout de suite si tu
demandes à Claude, dans cette session, de prendre le relais. Une session
Claude Code démarrée sans l'option de canal propose quand même les outils
du plugin, mais n'écoute pas.

**Approuver l'utilisation d'outils depuis Telegram.** Si la règle nomme
ses personnes (*Seulement ces personnes*, plus haut), la session leur
envoie aussi ses demandes d'approbation d'outils : quand Claude veut lancer
un outil qui a besoin de ton accord, la question arrive dans le chat, et tu
réponds `yes` ou `no` avec le code court qu'elle affiche. Le terminal pose
quand même la question aussi ; la première réponse compte. Les réponses de
toute personne absente de la liste sont ignorées, et une réponse ne compte
qu'une fois, pour une question encore ouverte. Ne nomme que des personnes
que tu laisserais utiliser ton clavier. Modifier cette liste demande la
connexion au tableau de bord : seuls toi, une fois connecté, ou une app que
tu as autorisée à [gérer palaia](/manage-palaia/) pouvez le faire.

**Messages d'autres agents.** D'autres sessions d'IA connectées à palaia
peuvent aussi envoyer des [messages](/agents-messages/) à cette session.
Quand le jeu d'outils a le messenger activé, ils apparaissent dans la
session Claude Code dès leur arrivée, et Claude peut y répondre dans la
même conversation. L'expéditeur ne voit un message comme lu qu'une fois que
Claude y a répondu ou l'a marqué comme lu ; jusque-là, il apparaît comme
remis.

Bon à savoir :

- **Les messages ne sont pas conservés.** Si aucune session n'écoute, le
  message n'est pas livré, et *Messages récents* l'indique.
- **Les approbations demandent des personnes nommées.** Pour une règle
  ouverte à tout le monde dans le chat, la session continue de demander les
  approbations uniquement dans le terminal.
- **N'importe qui dans le chat peut donner des instructions à la
  session.** N'achemine que des chats où tu fais confiance à chaque
  membre comme à quelqu'un assis à ton clavier.
