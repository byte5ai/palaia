---
title: Jeux d'outils et accès
description: Jusqu'où ta mémoire est joignable, qui peut se connecter, et ce que chaque outil connecté a vraiment le droit de faire.
translated_from:
  _frontmatter: "930463ee16"
  _intro: "4dba5b2f72"
  where-your-hub-can-be-reached-from: "ca81b2ba9e"
  who-can-sign-in: "cd2bfdc79b"
  what-each-connected-tool-can-do: "cb41f509cf"
  tool-sets: "5e1f560994"
  apps-that-sign-in-with-your-account: "7055ef7015"
  if-something-looks-wrong: "8f4a392543"
---

Cette page traite de trois questions distinctes, et il vaut mieux les
garder séparées : **d'où** ton hub est joignable, **qui** peut se connecter
pour le gérer, et **ce que** chaque outil connecté a le droit de faire une
fois entré.

## D'où ton hub est joignable {#where-your-hub-can-be-reached-from}

Défini pendant la configuration initiale, et modifiable plus tard dans le
tableau de bord sous **Réglages › Accès et connexion** :

- **Privé** : uniquement les appareils de ton propre réseau ou de ton VPN.
  Rien en dehors ne peut l'atteindre, point. C'est le réglage par défaut,
  sûr, et le bon choix si chaque outil d'IA que tu utilises tourne aussi
  sur ta propre machine ou ton propre réseau.
- **Cloud** : les apps d'IA peuvent se connecter depuis internet ; le
  tableau de bord reste privé. C'est pour les outils qui se connectent
  depuis le service d'une entreprise plutôt que depuis ton appareil (une
  app mobile, un assistant sur le web), et qui ont besoin d'une adresse
  qu'ils peuvent vraiment atteindre. La connexion s'active en même temps que
  Cloud ; il est impossible d'exposer ta mémoire sur internet
  sans elle.
- **Public** : comme Cloud, mais le tableau de bord de gestion lui-même est
  aussi joignable depuis internet, pas seulement le point de connexion de
  ta mémoire. Une liste de vérifications plus stricte s'exécute avant que
  ce soit autorisé, et c'est le bon choix dans moins de situations que
  Cloud : la plupart des gens qui veulent atteindre leur mémoire depuis
  internet n'ont pas besoin d'exposer aussi le tableau de bord.

Quel que soit ton choix, [Connecter ton IA](/connect/) t'indique, outil par
outil, exactement ce qu'il faut pour que cet outil précis te joigne :
certains n'ont besoin de rien de plus que Privé, d'autres ont besoin que
Cloud soit activé.

## Qui peut se connecter {#who-can-sign-in}

Le tableau de bord lui-même (l'écran où tu parcours ta mémoire, acceptes
des propositions, ajoutes des outils et modifies tout cela) a sa propre
connexion, distincte de tout ce qu'un outil d'IA utilise pour se
connecter. Une personne est définie comme administrateur pendant la
configuration initiale, directement dans le navigateur. palaia garde
exactement un seul compte de ce type : pour changer son mot de passe plus
tard, lance `palaia oauth set-password --username <name>` là où tourne le
hub (avec Docker, ajoute `docker exec -it palaia` devant), ou connecte
plutôt un fournisseur de connexion (GitHub, ou l'OpenID Connect de ton
entreprise) ; c'est alors la liste d'autorisations de ce fournisseur qui
décide qui peut se connecter.

## Ce que chaque outil connecté peut faire {#what-each-connected-tool-can-do}

Chaque outil d'IA que tu connectes reçoit sa propre connexion nommée
(« Claude Code sur mon portable », « l'assistant du bureau ») au lieu d'un
mot de passe partagé que tout le monde utilise. Chacune peut être limitée à
exactement ce dont l'outil a besoin :

- Quelle mémoire ou quelles mémoires il peut voir, si tu en as plusieurs.
- S'il peut seulement consulter, ou aussi enregistrer et modifier.

![La page des apps d'IA : trois apps connectées avec leur état et leur dernière requête et, dessous, celles que tu peux encore connecter](./images/access-apps.webp)

C'est surtout important quand un outil se trouve à un endroit moins fiable
que ton propre portable (un service partagé, quelque chose que tu es en
train d'essayer), où tu préfères qu'il puisse consulter mais jamais rien
écrire. Révoquer une connexion prend effet immédiatement et ne touche à
aucune des autres.

## Jeux d'outils {#tool-sets}

Un jeu d'outils décide de ce que voit une app d'IA : quelles mémoires,
quels [modules](/marketplace/), et si elle reçoit les outils du bloc-notes
et de Telegram. Chaque app se connecte via un jeu d'outils. Une app qui
n'en a choisi aucun utilise le jeu d'outils **default**, qui inclut toutes
les mémoires ; la plupart des installations n'ont besoin que de celui-là.

Pour en créer un autre, ouvre **Réglages › Avancé › Jeux d'outils** et
clique sur **Nouveau jeu d'outils**. Son nom dans l'adresse devient une
partie de l'adresse de l'app (`…/mcp/` suivi du nom) et ne peut plus être
changé ensuite. Dans le jeu d'outils, tu coches :

- **Mémoires que ce jeu d'outils peut voir** et **Modules que ce jeu
  d'outils peut utiliser**.
- **Inclure les outils du bloc-notes**, pour de courtes valeurs partagées.
- **Inclure les outils Telegram**, pour que les apps de ce jeu d'outils
  puissent envoyer des messages via tes bots, mais seulement dans les chats
  que [Telegram](/telegram/) autorise pour ce jeu d'outils.
- Sous **Masquer des outils**, chaque outil que tu veux retirer de la liste
  de l'app.

D'autres écrans attribuent aussi des choses par jeu d'outils : quand tu
installes un module (**Jeux d'outils qui le reçoivent**, visible dès que tu
en as plus d'un), et
quand tu choisis qui peut utiliser un [identifiant](/credentials/)
(**Qui peut l'utiliser › Connexions d'apps d'IA**). Modifier un jeu
d'outils oblige les apps qui y sont connectées à se reconnecter.

## Les apps qui se connectent avec ton compte {#apps-that-sign-in-with-your-account}

Les apps qui se connectent depuis internet, comme Claude et ChatGPT, se
connectent avec ton compte palaia au lieu d'utiliser une clé. Une fois
l'accès cloud activé, Claude Code peut faire de même, via l'adresse cloud
de palaia (voir [Claude Code CLI](/connect/clients/claude-code-cli/)). Une
telle connexion n'a pas de clé à révoquer. Chaque app qui s'est connectée
ainsi apparaît comme connectée sur la page **Apps d'IA**. Son panneau
indique quand elle s'est connectée ou a envoyé sa dernière requête et
propose **Se déconnecter**. Ensuite, l'app ne peut plus renouveler sa
connexion et arrête de lire et d'enregistrer dès que la connexion en cours
expire, en 15 minutes au plus par défaut.

Une app ne reste connectée que si elle l'a demandé lors de sa première
connexion, ou si elle n'a nommé aucune méthode de connexion. Claude,
Claude Code, Codex et l'extension Claude Desktop restent connectés. Une
app qui ne l'a pas demandé se reconnecte chaque fois que son accès expire,
au bout de 15 minutes par défaut.

## Si quelque chose semble anormal {#if-something-looks-wrong}

L'état de connexion d'un outil est vérifié séparément par l'outil et par
ton hub, et les deux vérifications ne sont pas toujours d'accord au moment
précis où tu te connectes : un outil peut brièvement afficher « not
connected » juste avant de se connecter avec succès.
[Dépannage et FAQ](/troubleshooting/) traite de ce cas et des autres
aspérités qu'il vaut mieux connaître d'avance.
