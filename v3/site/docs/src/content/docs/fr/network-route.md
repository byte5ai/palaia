---
title: Choisir comment palaia accède à internet
description: Fais passer palaia, ses modules et les outils d'IA de ton serveur par un proxy ou par un nœud de sortie de ton réseau Tailscale, pour tous ou un par un, et vérifie que chacun l'utilise vraiment.
translated_from:
  _frontmatter: "fe8c1c1175"
  _intro: "b980009446"
  choose-a-route: "671e496c50"
  a-proxy: "07164d335c"
  a-tailscale-exit-node: "74fb6283be"
  a-different-route-for-one-part: "796b3acde4"
  what-always-stays-direct: "693cd5776a"
  check-that-it-works: "1c12d8df41"
  if-palaia-asks-for-the-password-again: "d25d17a173"
  let-your-ai-change-the-route: "ba45379da4"
  what-the-route-does-not-cover: "4dadde427b"
  the-browser-add-on: "c9a95005b8"
---

palaia se connecte à internet pour beaucoup de choses : chercher des mises à
jour, charger le catalogue de modules, tes messageries et tes webhooks, les
modules eux-mêmes et les outils d'IA de ton serveur. Normalement, tout cela
passe par la connexion propre à ce serveur, et la plupart des serveurs n'ont
besoin de rien d'autre.

Sous **Réglages › Route réseau**, tu peux faire passer ce trafic autrement :

- par un **proxy**, pour un réseau d'entreprise qui ne laisse sortir le trafic
  que par là ;
- par un **nœud de sortie Tailscale**, un appareil de ton réseau Tailscale qui
  relaie le trafic, par exemple un routeur à la maison ou au bureau.
  Utilise-le pour des services qui refusent ou limitent les requêtes venant de
  centres de données, ou pour sortir depuis une adresse fixe et connue.

Tu choisis une route pour tout le serveur et, là où il le faut, une autre pour
une seule partie de palaia.

![La page de la route réseau dans les réglages, avec le proxy choisi comme route pour tout le serveur et, dessous, le champ pour son adresse](./images/network-route.webp)

## Choisir une route {#choose-a-route}

Sous **Route de tout le serveur**, choisis l'une des trois :

| Route | Ce qui se passe |
|---|---|
| La connexion propre à ce serveur | palaia se connecte comme le serveur lui-même (par défaut). |
| Proxy | Tout passe par le proxy que tu indiques. |
| Nœud de sortie Tailscale | palaia rejoint ton réseau Tailscale comme un appareil à part entière et fait passer le trafic par le nœud de sortie que tu indiques. |

Avec la connexion propre à ce serveur, palaia continue d'utiliser un proxy
défini dans son propre environnement (`HTTPS_PROXY`).

Remplis ensuite ce dont la route a besoin et clique sur **Enregistrer**.
palaia l'applique tout de suite : les modules dont la route change
redémarrent une fois.

### Un proxy {#a-proxy}

- **Adresse du proxy** commence par `http://` ou `socks5://`, suivi de l'hôte
  et du port, comme `http://proxy.example.com:3128`. Ne mets ni nom
  d'utilisateur ni mot de passe dans l'adresse.
- **Nom d'utilisateur** et **Mot de passe** seulement si le proxy les demande.
  palaia garde le mot de passe dans son coffre de secrets et ne l'affiche plus
  jamais ; saisis-en un nouveau pour le remplacer, ou clique sur le bouton
  corbeille (**Supprimer le mot de passe**).
- Le mot de passe appartient à l'adresse du proxy et au nom d'utilisateur avec
  lesquels tu l'as enregistré ; palaia ne l'envoie jamais à un autre proxy.
  Quand tu changes l'un des deux, la page efface le mot de passe déjà saisi et
  le redemande, ou tu choisis de continuer sans. Change donc d'abord l'adresse,
  puis saisis le mot de passe.

### Un nœud de sortie Tailscale {#a-tailscale-exit-node}

- **Nœud de sortie** est le nom de l'appareil ou son adresse IP Tailscale.
  Autorise-le d'abord comme nœud de sortie dans la console d'administration
  Tailscale.
- **Clé d'authentification Tailscale** : crée-la dans la console
  d'administration Tailscale, sous **Settings › Keys**. palaia en a besoin une
  fois, pour rejoindre ton réseau, et la garde dans son coffre de secrets.
- La clé d'authentification appartient au nœud de sortie avec lequel tu l'as
  enregistrée. Quand tu changes le nœud de sortie, la page efface la clé déjà
  saisie et la redemande, ou tu choisis de continuer sans.

L'appareil propre à palaia dans ton réseau ne relaie que le trafic de palaia.
Le serveur lui-même, et Tailscale s'il tourne sur le serveur, gardent leurs
propres routes.

## Une autre route pour une partie {#a-different-route-for-one-part}

Sous **Route par composant**, chaque partie de palaia a sa propre ligne :

- **palaia** lui-même : les mises à jour, le catalogue de modules, les
  messageries, les webhooks, les cibles d'agents, les serveurs connectés et les
  connexions aux comptes ;
- chaque **outil d'IA** de ton serveur, y compris sa connexion et son
  installation ;
- chaque **module** installé.

Chaque partie utilise la route de tout le serveur, sauf si tu choisis pour
elle **Connexion propre**, **Proxy** ou **Nœud de sortie**. Il y a un proxy et
un nœud de sortie par serveur ; une ligne choisit seulement lequel des deux
elle utilise. Tu peux ainsi, par exemple, laisser palaia sur sa connexion
propre et ne faire passer qu'un seul outil d'IA par le nœud de sortie.

## Ce qui reste toujours direct {#what-always-stays-direct}

Les adresses de tes propres réseaux ne passent jamais par la route : le
serveur lui-même, ton réseau à la maison ou au bureau et ton réseau Tailscale
(les adresses de `10.x`, de `172.16.x` à `172.31.x`, `192.168.x` et de
`100.64.x` à `100.127.x`, les adresses IPv6 locales, les noms sans point
comme `nas` et les noms qui se terminent par `.local`, `.lan`, `.internal`,
`.home.arpa` ou `.ts.net`). Un serveur connecté ou un webhook dans
ton propre réseau continue de fonctionner comme avant.

## Vérifier que ça marche {#check-that-it-works}

**État de la route**, en haut de la page, montre le proxy et le nœud de
sortie : si palaia peut les joindre et par quelle adresse palaia sort.
**Vérifier maintenant** réessaie tout de suite.

Chaque ligne sous **Route par composant** indique où en est cette partie :

| État | Signification |
|---|---|
| Fonctionne | Son trafic passe par la route ; la ligne montre l'adresse par laquelle il sort. |
| Échoue | La route est définie, mais elle ne fonctionne pas en ce moment. La ligne dit pourquoi. |
| Pas encore vérifié | palaia n'a pas encore vérifié cette partie. |
| Pas encore de trafic par la route | La route est définie, mais la partie ne s'est connectée à rien depuis. |
| Ignore la route | Elle a tourné depuis que la route est définie, mais aucun de ses échanges n'est passé par elle. S'affiche aussi pour un module qui n'utilise pas les réglages de proxy : sur une route, il n'a pas accès à internet. |
| Non imposée sur ce serveur | Ce serveur ne peut pas la contraindre à la route ; elle pourrait encore se connecter directement. |

Une partie réglée sur un proxy ou un nœud de sortie ne se rabat jamais sur la
connexion propre à ce serveur. Si la route ne fonctionne pas, cette partie
reste hors ligne jusqu'à ce qu'elle fonctionne, et la page l'indique. Cela vaut
aussi pour un module que tu démarres toi-même avec Docker : il reste hors ligne
jusqu'à ce que palaia l'ait mis sur sa route, en une minute environ.

Un outil d'IA est tenu à sa route : il ne peut se connecter qu'à la route et à
palaia lui-même. Il faut pour cela un noyau Linux 6.7 ou plus récent ; sur un
noyau plus ancien, sa ligne indique **Non imposée sur ce serveur**.

**Réglages › Outils d'IA** l'affiche aussi pour chaque outil et indique quand
sa route ne fonctionne pas.

## Si palaia redemande le mot de passe {#if-palaia-asks-for-the-password-again}

palaia reprend le mot de passe du proxy et la clé d'authentification Tailscale
d'une version antérieure une seule fois, au premier démarrage après la mise à
jour. Si tu reviens à la version antérieure, y changes l'un des deux et mets de
nouveau à jour, ou si tu as utilisé une version de test, palaia ne peut pas
savoir à quelle adresse il appartient. Il n'est alors pas utilisé, et la page
affiche **Saisis à nouveau le mot de passe du proxy** ou **Saisis à nouveau la
clé d'authentification Tailscale**. Saisis-le pour l'adresse affichée, ou
choisis de continuer sans.

Une sauvegarde garde les deux avec leur adresse. Si tu la restaures avec une
version antérieure de palaia, cette version ne trouve ni l'un ni l'autre ;
saisis-les-y de nouveau.

## Laisser ton IA changer la route {#let-your-ai-change-the-route}

Ton app d'IA peut lire et changer la route avec les outils de réglages, comme
tout autre réglage (voir [Laisser ton IA gérer palaia](/manage-palaia/)) :
demande-lui, par exemple, « fais passer les outils d'IA de mon serveur palaia
par le proxy ». Elle enregistre le mot de passe du proxy et la clé
d'authentification Tailscale comme secrets, jamais comme réglage, si bien
qu'ils n'apparaissent jamais dans une réponse.

Avant de changer l'adresse du proxy, le nom d'utilisateur ou le nœud de
sortie, elle supprime le mot de passe ou la clé enregistrés pour les
précédents, puis enregistre les nouveaux. Si quelqu'un d'autre a modifié la
route entre-temps, ni la page du tableau de bord ni ton IA n'enregistrent ou ne
suppriment quoi que ce soit ; la page te montre d'abord les réglages actuels.

## Ce que la route ne couvre pas {#what-the-route-does-not-cover}

- **Le téléchargement des modules et des mises à jour.** Docker les télécharge
  lui-même et suit son propre réglage de proxy, pas celui-ci.
- **L'installation de palaia.** La commande d'installation s'exécute avant
  palaia.
- **Le trafic propre au serveur.** Les programmes du serveur que palaia n'a pas
  lancés gardent la connexion du serveur.
- **Les programmes des serveurs connectés.** Quand palaia lance un serveur
  connecté comme programme sur le serveur, celui-ci reçoit les réglages de
  proxy de la route, mais palaia ne peut pas l'y contraindre : un programme
  qui les ignore se connecte directement.

## Le module navigateur {#the-browser-add-on}

Le [navigateur](/marketplace/#the-browser) avait auparavant son propre réglage
de route. Il suit maintenant cette page comme tout autre module. Une route que
tu y avais définie a été déplacée ici une fois : la ligne du navigateur sous
**Route par composant** la montre, et son proxy ou son nœud de sortie a rempli
les champs ci-dessus s'ils étaient encore vides. L'ancien appareil du
navigateur dans ton réseau Tailscale ne sert plus ; tu peux le supprimer dans
la console d'administration Tailscale.
