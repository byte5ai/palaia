---
title: Installer palaia
description: Cinq minutes, une commande, puis ton navigateur — installer palaia sur n'importe quelle plateforme.
translated_from:
  _frontmatter: "1eb7c066b3"
  _intro: "8a48df9444"
  the-one-command: "67988bd140"
  raspberry-pi: "7ced49d695"
  prefer-a-config-file-or-already-run-other-containers: "899bc90072"
  on-a-server-that-already-runs-other-things: "b40f42c327"
  a-new-server: "c430ef7f27"
  check-first: "bcb1c025c2"
  options: "6edb283e05"
  when-a-port-is-taken: "c50de0b954"
  when-a-container-has-palaias-name: "c0d35377c2"
  update-or-start-fresh: "fbfa28672d"
  from-a-claude-chat-the-setup-extension: "44c93d5369"
  finding-it-on-your-network-palaialocal: "16f6b89435"
  later-updating: "161171e3da"
---

palaia tourne dans un seul conteneur. Si tu as déjà Docker (Docker Engine sur
Linux, ou Docker Desktop sur macOS/Windows), voici toute l'installation.

![La première étape de la configuration : tu choisis d'utiliser palaia avec ChatGPT et Claude ou seulement sur tes propres appareils](./images/install-welcome.webp)

## La commande unique {#the-one-command}

Sur une machine Linux — un serveur à la maison, un NAS, un Raspberry Pi :

```bash
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v palaia_addons_control:/run/palaia-addons \
  -e PALAIA_HUB_CONTAINER=palaia \
  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \
  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \
  --read-only --tmpfs /tmp \
  ghcr.io/byte5ai/palaia:stable supervisor
```

La deuxième commande démarre le superviseur des modules. Il permet à palaia de faire tourner les modules que tu installes depuis sa boutique ; c'est le seul conteneur palaia qui a accès à Docker, et il n'a pas de réseau.

Avec Docker Desktop sur macOS ou Windows — chaque commande tient sur une ligne,
elles se collent donc de la même façon dans Terminal, PowerShell ou l'invite
de commandes :

```bash
docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp ghcr.io/byte5ai/palaia:stable supervisor
```

Les deux commandes du hub ne diffèrent que par leur partie réseau ; la
commande du superviseur est la même dans les deux cas. Sur Linux, le
conteneur partage le réseau de la machine elle-même : son nom, `palaia.local`,
atteint donc tes autres appareils (voir [plus bas](#finding-it-on-your-network-palaialocal)),
et `PALAIA_CLOUD_BIND` garde l'entrée des apps d'IA dans le cloud sur la
machine elle-même. Docker Desktop fait tourner les conteneurs dans une machine
virtuelle cachée : là, ce sont les ports qui sont transmis à la place : 8420
pour le tableau de bord et 8422, l'entrée des apps d'IA dans le cloud, pour cet
ordinateur seulement.

Les cinq options supplémentaires du hub ferment ce qu'un processus non root
du conteneur pourrait sinon encore atteindre — rien ne change à
l'installation si tu les omets ; elles rendent simplement plus difficile de
sortir du conteneur si quelque chose à l'intérieur était un jour compromis.

Ça télécharge l'image, démarre les deux conteneurs et les garde en marche (et
les redémarre après un redémarrage de la machine). Tout ce que palaia
enregistre se trouve dans le volume `palaia_home` : le conteneur lui-même est
jetable — tu peux le supprimer et le recréer sans rien perdre.

Ouvre `http://palaia.local:8420/` dans ton navigateur depuis n'importe quel
appareil du même réseau — un portable, un téléphone — ou
`http://localhost:8420/` sur la machine elle-même (avec Docker Desktop,
toujours `http://localhost:8420/`). La configuration de palaia s'ouvre toute
seule et te guide, une étape à la fois :

1. **Comment tu utiliseras palaia** — avec ChatGPT et Claude (ils atteignent
   palaia par une adresse web sécurisée et se connectent ; le tableau de bord
   reste sur ton réseau privé), ou seulement sur tes propres appareils.
2. **Ta première mémoire** — un nom comme `work`. À quoi elle sert est
   facultatif ; les apps d'IA le lisent pour choisir la bonne mémoire.
3. **Ton compte** — un nom d'utilisateur et un mot de passe d'au moins
   12 caractères. Nécessaire pour ChatGPT et Claude ; facultatif quand palaia
   reste privé. Le gestionnaire de mots de passe de ton navigateur habituel
   peut en créer un solide et le garder. Pas de gestionnaire de mots de passe ?
   **Suggérer un mot de passe** met un mot de passe long et facile à lire dans
   les deux champs et l'affiche, avec un bouton **Copier**. Enregistre-le avant
   de continuer : palaia ne peut pas le réafficher. Ensuite, palaia redémarre
   une fois et, à partir de là, le tableau de bord demande ce compte.
4. **Accès cloud** — seulement pour ChatGPT et Claude : l'adresse publique
   `https://` de palaia. palaia redémarre encore une fois, puis vérifie cette
   adresse comme ChatGPT et Claude l'atteignent. Avec **Pas maintenant**, la
   connexion au tableau de bord reste activée.
5. **Connecter une app d'IA** — les étapes pour l'app que tu utilises, jusqu'à
   ce que palaia reçoive sa première requête.
6. **Rangement** — si palaia range tes mémoires en arrière-plan avec un modèle
   d'IA (fusionner les doublons, relier ce qui va ensemble), et avec lequel :
   un outil d'IA sur le serveur palaia, une clé d'API, ou aucun modèle.

La configuration se souvient de là où tu en es : après un rechargement, un
redémarrage ou dans un autre navigateur à la même adresse, elle reprend à la
première étape encore ouverte. Voir [Connecter ton IA](/connect/) pour
chaque app.

palaia parle anglais, allemand, espagnol, français et italien : la page de
configuration, la configuration, tout le tableau de bord et les pages de
connexion de palaia suivent la langue préférée de ton navigateur, et
l'anglais pour toute autre langue. Pour voir palaia dans une autre de ces
langues, mets-la en premier dans les réglages de langue de ton navigateur et
recharge la page.

Tu installes plutôt sur un serveur Linux ? [Mettre palaia en route](/onboarding/)
donne la commande unique qui installe aussi Docker et Tailscale.
[Sur un serveur qui fait déjà tourner d'autres choses](#on-a-server-that-already-runs-other-things)
ci-dessous dit ce qu'elle y change, et ses options.

## Raspberry Pi {#raspberry-pi}

**Recommandé :** sur un Raspberry Pi 4 ou 5, installe Raspberry Pi OS 64 bits
avec Docker et lance [la commande unique](#the-one-command), comme sur
n'importe quelle autre machine Linux.

> **L'image pour carte est expérimentale.** Chaque
> [version de palaia](https://github.com/byte5ai/palaia/releases) est livrée
> avec une image pour carte, `palaia-appliance-v<version>.img.xz`, qui ne te
> demande ni terminal ni Docker à installer toi-même. Elle est construite et vérifiée à
> chaque version, mais n'a encore jamais été démarrée sur un vrai Pi
> ([#280](https://github.com/byte5ai/palaia/issues/280)). D'ici là, ne
> l'utilise que pour essayer, et garde la méthode ci-dessus pour un palaia
> sur lequel tu comptes.

Pour essayer l'image :

1. Télécharge l'image depuis la page de la version.
2. Écris-la sur une carte microSD ou un SSD USB avec
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/) : **Choose
   OS** › **Use custom**, puis le fichier téléchargé. Imager le décompresse
   lui-même.
3. Mets la carte dans le Pi, relie le Pi à ton réseau avec un câble et
   allume-le. Le premier démarrage télécharge palaia, ce qui prend quelques
   minutes.
4. Ouvre `http://palaia.local/` (ou `http://palaia.local:8420/`) depuis un
   portable ou un téléphone du même réseau. La configuration de palaia
   s'ouvre, avec les étapes ci-dessus.

SSH est désactivé sur l'image. Si tu veux te connecter au Pi par le réseau,
active SSH dans les réglages de Raspberry Pi Imager (**Edit settings** ›
**Services** › **Enable SSH**) avant d'écrire la carte. Les mises à jour
passent par le bouton **Mettre à jour maintenant** du tableau de bord ; voir
[Plus tard : mettre à jour](#later-updating).

## Tu préfères un fichier de configuration, ou tu fais déjà tourner d'autres conteneurs ? {#prefer-a-config-file-or-already-run-other-containers}

Un fichier prêt à l'emploi se trouve dans `v3/deploy/docker-compose.yml`,
dans le dépôt de palaia. Il est configuré comme la commande Linux ci-dessus ;
ses premières lignes indiquent les trois modifications pour Docker Desktop.

```bash
git clone https://github.com/byte5ai/palaia.git
cd palaia/v3/deploy && docker compose up -d
```

Ou un script qui lance celle des deux commandes qui convient, avec quelques
vérifications de base (Docker présent, Docker vraiment en marche), et affiche
à la fin l'adresse à ouvrir :

```bash
curl -fsSL https://get.palaia.ai/docker | bash
```

Aucune de ces trois méthodes n'est plus « correcte » qu'une autre — choisis
celle qui correspond à ta façon de gérer tes conteneurs.

## Sur un serveur qui fait déjà tourner d'autres choses {#on-a-server-that-already-runs-other-things}

Sur un serveur Linux auquel tu te connectes en SSH, une ligne installe Docker
et Tailscale s'ils manquent, fait rejoindre ton tailnet au serveur s'il n'y
est pas déjà, et y démarre palaia :

```bash
curl -fsSL https://get.palaia.ai | sh
```

Sur un serveur qui fait déjà tourner d'autres services, c'est palaia qui
s'adapte, jamais eux. Il partage Docker ainsi que la connexion et le nom
Tailscale du serveur, n'ajoute que ses propres entrées Tailscale, et
n'arrête, ne réinitialise ni ne supprime jamais rien d'autre. Il laisse SSH,
le pare-feu, les comptes et les mises à jour exactement comme ils sont. À la
fin, l'installateur dit si les autres services sont comme avant, et nomme
ceux qui ne le sont pas.

### Un nouveau serveur {#a-new-server}

Un serveur qui ne faisait rien tourner avant compte sur palaia pour sa
sécurité : la configuration guidée par l'IA propose donc de le sécuriser, et
ne le fait qu'avec ton accord : ta propre connexion avec une clé de ton
ordinateur et un mot de passe que tu choisis, les connexions par mot de passe
désactivées (pour tous les comptes, y compris celui du fournisseur), les mises
à jour de sécurité automatiques, une protection contre les tentatives de
deviner les mots de passe, et un pare-feu qui ne laisse entrer que SSH et ton
réseau Tailscale privé. La connexion de ton fournisseur reste, avec ta clé.
SSH reste joignable depuis internet avec ta clé, sauf si tu choisis de le
fermer : la configuration pose la question une fois et recommande de le
garder, car si Tailscale tombe un jour en panne, ta clé te permet toujours
d'entrer. Si tu le fermes, la configuration vérifie d'abord que ta connexion
fonctionne via Tailscale ; si cette vérification ne réussit pas dans les
10 minutes, le serveur rouvre SSH tout seul (par clé uniquement). Sans
terminal sur ton ordinateur, il n'y a pas de clé : tu as les mises à jour
automatiques, le blocage de ceux qui essaient de deviner les mots de passe et
le pare-feu, mais la connexion par mot de passe reste, donc n'importe qui sur
internet peut encore essayer de deviner le mot de passe. La configuration
propose de terminer la sécurisation plus tard depuis un ordinateur avec un
terminal. La vérification ci-dessous dit si un serveur compte comme nouveau ;
en cas de doute, il compte comme un serveur déjà configuré, et rien ne change.

Sur un serveur sécurisé, le service auxiliaire de palaia pour les
[outils d'IA sur ton serveur](/ai-tools/) tourne sous l'utilisateur propre à
palaia. S'il tournait avant sous ton compte, l'installateur réinstalle les
outils de ton compte pour l'utilisateur de palaia, et la fin de
l'installation, l'Aperçu et **Réglages › Outils d'IA** nomment les outils
auxquels te reconnecter ; tes propres connexions restent liées à ton compte.
Une règle de pare-feu que tu ajoutes plus tard reste telle quelle, et la
vérification la signale. Le fichier de configuration pour un nouveau serveur
cloud sur [Mettre palaia en route](/onboarding/) sécurise le serveur de la
même façon par défaut ; `PALAIA_SECURE="no"` dans ce fichier laisse le
serveur tel que ton fournisseur l'a livré.

Quand le serveur n'est pas encore sur ton tailnet, l'installateur ouvre la
même page de configuration à usage unique que pour un nouveau serveur cloud,
à `http://<server-address>:8420/`, et affiche son adresse et son code. Cette
page parle anglais, allemand, espagnol, français ou italien, selon la langue
préférée de ton navigateur.

### Vérifier d'abord {#check-first}

Pour voir ce que ferait l'installateur, lance la vérification. Elle ne fait
que regarder et ne change rien :

```bash
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

Elle indique si palaia est déjà là, les autres conteneurs et programmes,
Tailscale avec son nom et ses entrées, et le pare-feu. Puis elle dit ce que
palaia utiliserait : son port, son adresse et son adresse cloud, et si le
serveur est nouveau.
Sa dernière ligne nomme les options à ajouter à la ligne d'installation, ou
indique `options: none`. La configuration guidée par l'IA sur
[Mettre palaia en route](/onboarding/) lance d'abord cette vérification.

### Options {#options}

Une option se place juste avant `sh`, comme dans la vérification ci-dessus.
Plusieurs se mettent côte à côte, par exemple
`curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=memory PALAIA_INSTALL_PORT=8430 sh`.

- **`PALAIA_TS_HOSTNAME=<name>`** — le nom de palaia dans ton tailnet, et
  donc son adresse : `http://<name>/`. Par défaut, c'est `palaia`. Un serveur
  déjà sur ton tailnet garde le nom qu'il y a, puisque d'autres services sont
  joints par ce nom ; l'installateur le signale. Dans le fichier de
  configuration pour un nouveau serveur cloud, la ligne `PALAIA_TS_HOSTNAME`
  fait la même chose. Renommer un serveur plus tard n'est possible qu'avant la
  fin de la configuration de palaia ; les
  [notes de déploiement](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md)
  donnent les étapes.
- **`PALAIA_INSTALL_PORT=<port>`** — le port de palaia pour sa page de
  configuration et son tableau de bord. Par défaut, c'est `8420`.
- **`PALAIA_FRESH=1`** — repartir de zéro au lieu de mettre à jour (voir plus
  bas).
- **`PALAIA_CLOUD=0`** — garder palaia privé : pas d'accès cloud pour ChatGPT
  et Claude. Les exécutions et mises à jour suivantes le gardent privé, comme
  après « Garder privé » sur la page de configuration, jusqu'à une exécution
  avec `PALAIA_CLOUD=1`. Un accès cloud configuré avant reste en place, et
  l'installateur le signale : choisis **Privé** dans le tableau de bord de
  palaia, sous Réglages › Accès et connexion, pour tenir à l'écart les apps
  d'IA sur internet.

Le commentaire en haut de
l'[installateur](https://github.com/byte5ai/palaia/blob/main/v3/deploy/get-palaia.sh)
liste toutes les options.

### Quand un port est déjà pris {#when-a-port-is-taken}

Quand un autre programme, un autre conteneur ou une entrée Tailscale utilise
déjà le port de palaia, l'installateur s'arrête avant de démarrer palaia. Il
nomme ce qui utilise le port, et un port libre à utiliser. Relance la ligne
avec ce port, par exemple
`curl -fsSL https://get.palaia.ai | PALAIA_INSTALL_PORT=8430 sh` ; la page de
configuration et l'adresse de palaia l'utilisent alors. Quand autre chose
utilise le port 80 sur le tailnet, l'adresse de palaia garde son numéro de
port, par exemple `http://palaia:8420/`.

L'accès cloud passe par Tailscale, sur le port 443 du nom du serveur. Quand un
autre service a déjà ce port, palaia utilise 8443 ou 10000, et son adresse
cloud se termine par ce port, par exemple
`https://palaia.<your-tailnet>.ts.net:8443`. L'installateur dit pourquoi.
Quand les trois sont pris, palaia se passe de l'accès cloud et ne fonctionne
que sur ton réseau privé.

### Quand un conteneur porte le nom de palaia {#when-a-container-has-palaias-name}

Les conteneurs de palaia s'appellent `palaia` et `palaia-addons`. Quand un
conteneur portant l'un de ces noms existe déjà et que ce n'est pas palaia qui
l'a démarré, l'installateur ne le supprime jamais. La vérification le
signale, et l'installation s'arrête avant de modifier quoi que ce soit, avec
la commande qui règle le problème, par exemple
`curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh`, qui
installe palaia à côté sous un autre nom.

### Mettre à jour ou repartir de zéro {#update-or-start-fresh}

Relancer la ligne sur un serveur qui a déjà palaia le met à jour. Elle garde
les données de palaia, ses ports, son nom et ton choix concernant l'accès
cloud : un palaia gardé privé reste privé, un palaia avec accès cloud le
garde, jusqu'à une exécution avec `PALAIA_CLOUD=1` ou `PALAIA_CLOUD=0`. Quand
palaia est déjà là, la configuration guidée par l'IA demande s'il faut mettre
à jour ou repartir de zéro.

La ligne installe la version publiée la plus récente de palaia. Tant qu'il n'y
a pas encore de version publiée, elle installe la version de test la plus
récente et le signale. Avec `PALAIA_CHANNEL=beta`, elle installe la plus
récente des deux : la dernière version publiée ou la dernière version de test.

**Mettre à jour depuis le tableau de bord.** La ligne installe aussi le petit
outil de mise à jour derrière le bouton **Mettre à jour maintenant** du
tableau de bord ; voir [Plus tard : mettre à jour](#later-updating).

Pour repartir de zéro à la place, ajoute `PALAIA_FRESH=1`. L'installateur
arrête palaia et sauvegarde ses données dans `/var/backups/palaia/`, dans un
fichier que seul root peut lire. Ce n'est qu'une fois cette sauvegarde réussie
et présente sur le disque qu'il supprime le conteneur et les données de
palaia, et rien d'autre : la sauvegarde doit contenir tous les fichiers
(l'installateur vérifie d'abord que palaia peut tous les lire), elle est
relue jusqu'au bout comme `palaia restore` la lit, et avec un mot de passe de
sauvegarde défini, elle doit être chiffrée. Si l'un de ces points échoue, rien
n'est supprimé et palaia continue de tourner. Pour récupérer ces données plus
tard, voir
[Sauvegarder et restaurer](/backup-restore/#restore).

### Depuis une conversation Claude : l'extension d'installation {#from-a-claude-chat-the-setup-extension}

Avec Claude Desktop sur un ordinateur Mac ou Windows, Claude peut installer
palaia sur ton serveur depuis une conversation ordinaire, sans terminal et
sans l'onglet Code. Une petite extension, **palaia setup**, lui donne les
trois étapes dont il a besoin : vérifier le serveur, lancer l'installateur,
et suivre l'installation jusqu'à ce que l'adresse et le code de la page de
configuration s'affichent.

Il te faut un serveur Linux auquel tu peux te connecter en tant que `root` (la
plupart des fournisseurs te donnent root), ou en tant qu'utilisateur qui peut
utiliser `sudo` sans taper de mot de passe, et un compte
[Tailscale](https://tailscale.com/) gratuit avec l'app Tailscale sur
l'appareil depuis lequel tu ouvriras palaia.

1. Télécharge `palaia-setup.mcpb` depuis la version v3 la plus récente sur la
   [page des versions de palaia](https://github.com/byte5ai/palaia/releases)
   (sous **Assets**).
2. Double-clique sur le fichier. Claude Desktop affiche l'extension et te
   propose de l'installer (ou : **Settings › Extensions › Advanced settings ›
   Install Extension…**).
3. Dans les réglages de l'extension, saisis l'adresse de ton serveur, le nom
   d'utilisateur que ton fournisseur t'a donné, et le mot de passe du serveur
   que ton fournisseur t'a affiché ou envoyé par e-mail. Si tu te connectes
   avec une clé SSH, laisse le mot de passe vide : ta clé habituelle
   (`~/.ssh/id_ed25519`, `id_ecdsa` ou `id_rsa`) et un agent SSH en marche
   sont essayés en premier, et **SSH key** choisit un autre fichier de clé.
   Le mot de passe et la phrase secrète d'une clé restent dans le stockage
   sécurisé de ton ordinateur (le Trousseau sur Mac, le Gestionnaire
   d'identifiants sur Windows) ; ils ne passent jamais dans une conversation.
4. Dans une nouvelle conversation, demande à Claude : « Installe palaia sur
   mon serveur. » Il vérifie d'abord le serveur, ce qui ne change rien, te dit
   ce qu'il a trouvé et te demande ton accord avant tout changement. Puis il
   lance l'installateur et te donne l'adresse et le code de la page de
   configuration ; la page continue comme dans
   [Un nouveau serveur](#a-new-server) et
   [Mettre palaia en route](/onboarding/).

Pour mettre palaia à jour plus tard, demande-le à Claude de la même façon :
l'extension relance l'installateur, qui garde tes données.

**Ce que l'extension peut faire, et ce qu'elle ne peut pas faire.** Elle lance
exactement trois commandes fixes sur ton serveur : la vérification de palaia
(`PALAIA_CHECK=1`), la ligne d'installation de palaia (celle ci-dessus, avec
les options que la vérification indique), et une lecture du journal de
l'installateur. Elle ne peut lancer aucune autre commande, donc elle ne peut
pas non plus sécuriser un nouveau serveur ; c'est la configuration guidée par
l'IA sur [Mettre palaia en route](/onboarding/) qui le fait depuis un
terminal. À la première connexion, elle retient la clé de ton serveur ; si le
serveur en présente plus tard une autre, elle s'arrête avant d'envoyer ton
mot de passe et t'indique sa nouvelle empreinte. Claude ne peut pas accepter
cette clé à ta place. Seulement si tu as réinstallé le serveur : compare
l'empreinte avec celle qu'affiche la console de ton fournisseur, saisis-la
dans les réglages de l'extension sous **Accept a changed server key**, puis
quitte et rouvre l'app Claude. Cela accepte ce seul changement, une fois ;
ensuite tu peux vider le champ.

Une fois palaia en marche, vide le champ du mot de passe de l'extension et
supprime l'extension dans **Settings › Extensions**. Les notes de sécurité se
trouvent dans le
[modèle de menaces](https://github.com/byte5ai/palaia/blob/main/v3/docs/security/threat-model.md#79-the-setup-extension-issue-656).

## Le trouver sur ton réseau : `palaia.local` {#finding-it-on-your-network-palaialocal}

Le conteneur s'annonce sous le nom `palaia.local` sur ton réseau local, pour
que tu n'aies pas à retenir une adresse IP : `http://palaia.local:8420/`
l'ouvre depuis tes autres appareils, comme un boîtier Home Assistant s'ouvre
à son nom suivi de `:8123`. Le `:8420` fait partie de l'adresse — le conteneur
tourne sans droits particuliers, et le port web standard (80) en demande.
Que le nom atteigne ou non tes appareils dépend de la façon dont ton moteur de
conteneurs gère le trafic réseau :

- **Docker sur Linux** — la commande Linux et le fichier compose font tourner
  le conteneur sur le réseau de la machine elle-même : `palaia.local` se
  résout donc pour les autres appareils du même réseau qui le prennent en
  charge (la plupart des ordinateurs et des téléphones le font). Certains
  routeurs empêchent le nom de passer d'un réseau à un autre, par exemple vers
  un Wi-Fi invité.
- **Docker Desktop (macOS/Windows)** fait tourner les conteneurs dans une
  machine virtuelle cachée : l'annonce n'atteint donc jamais ton vrai réseau.
  `palaia.local` ne se résoudra pas ici — utilise `http://localhost:8420/`
  sur cet ordinateur.

Dans tous les cas, rien dans la configuration ne dépend de ce mécanisme. Sur
Linux, l'adresse IP de la machine suivie de `:8420` fonctionne toujours, par
exemple `http://192.168.1.20:8420/`, et l'assistant de configuration y est
aussi accessible. `docker logs palaia` liste les adresses de la machine dans
la ligne qui commence par `mdns_announce: advertising`.

## Plus tard : mettre à jour {#later-updating}

**Réglages › Mises à jour**, dans le tableau de bord, affiche la version que
tu utilises et indique s'il en existe une plus récente.
**Vérifier maintenant** pose la question tout de suite ; quand une version
plus récente est publiée, un avis apparaît aussi en haut du tableau de bord,
avec le même bouton **Mettre à jour maintenant** ou la même commande que dans
Réglages › Mises à jour.

**Les mises à jour que tu reçois**, c'est toi qui les choisis là :

- **Versions publiées uniquement** (par défaut) — les versions finalisées.
- **Versions de test aussi** — également les versions de test, qui arrivent
  plus tôt et peuvent encore avoir des défauts. palaia propose alors la plus
  récente des deux : la dernière version publiée ou la dernière version de
  test.

Le choix s'applique tout de suite ; palaia ne redémarre pas pour ça. Avant la
première version publiée, « Versions publiées uniquement » n'a encore rien à
proposer et le signale.

**Mettre à jour maintenant.** Sur un serveur installé avec la ligne
`get.palaia.ai`, et sur l'image Raspberry Pi, palaia a un petit outil de mise
à jour à côté de lui. Réglages › Mises à jour affiche alors
**Mettre à jour maintenant** quand une mise à jour est disponible : palaia
télécharge la nouvelle version, redémarre avec, et la page montre comment ça
s'est passé. Tes données, tes ports, ton nom et ton accès cloud restent en
place. Si la nouvelle version ne démarre pas, l'ancienne continue de tourner
et la page dit pourquoi. Un serveur installé avant l'existence de l'outil de
mise à jour le reçoit quand tu relances la ligne `get.palaia.ai` une fois de
plus.

Ce que l'outil de mise à jour peut faire et ne peut pas faire :

- Il ne fait que mettre à jour vers une version de palaia plus récente et
  publiée. Il ne revient jamais à une version plus ancienne et n'installe
  jamais rien d'autre.
- Sur un serveur installé avec la ligne, il lance l'installateur de la
  nouvelle version avec les options utilisées pour installer ton palaia,
  exactement comme si tu relançais la ligne. Sur le Raspberry Pi, il fait
  passer palaia à la nouvelle image et amène l'assistant des outils d'IA et
  lui-même à cette version : la mise à jour suivante passe donc déjà par le
  nouvel outil de mise à jour. Un Raspberry Pi flashé avec une image
  antérieure à `3.0.0-rc23` garde l'assistant et l'outil de mise à jour de
  son image : son outil de mise à jour ne les renouvelle pas encore.
- Il n'ouvre aucun port et n'écoute pas sur le réseau. Il n'agit que sur une
  demande que palaia écrit dans son propre dossier de données.

**Sans l'outil de mise à jour**, l'avis en haut du tableau de bord et
Réglages › Mises à jour disent quoi faire selon ton type d'installation : la
commande qui installe la mise à jour, avec un bouton pour la copier, ou la
boutique d'applications qui s'en charge. Tes données restent dans tous les
cas : elles se trouvent dans le volume `palaia_home`, à part du programme.

- **Installé avec la ligne `get.palaia.ai`**, avant l'existence de l'outil de
  mise à jour ou là où il n'a pas pu être installé : relance la ligne une fois
  de plus sur le serveur palaia. Elle installe la nouvelle version et l'outil
  de mise à jour, et garde tes données, ton nom, tes ports et ton accès cloud ;
  ensuite, les mises à jour se font en un clic.

  ```bash
  curl -fsSL https://get.palaia.ai | sh
  ```

  Avec **Versions de test aussi** choisi, la ligne du tableau de bord contient
  aussi `PALAIA_CHANNEL=beta`, et une installation faite avec d'autres options
  (un autre nom de conteneur, pas de Tailscale) a aussi ces options dans la
  ligne.
- **Image Raspberry Pi** : l'outil de mise à jour est fourni avec l'image. Si
  le bouton manque, connecte-toi au Pi (clavier et écran, ou SSH) et lance la
  ligne que le tableau de bord affiche. Elle télécharge la nouvelle version,
  redémarre palaia avec et réactive le bouton ; pour la version `3.0.0`, elle
  se présente ainsi :

  ```bash
  sudo docker pull ghcr.io/byte5ai/palaia:3.0.0 && echo PALAIA_IMAGE=ghcr.io/byte5ai/palaia:3.0.0 | sudo tee /etc/palaia/palaia.env >/dev/null && sudo systemctl restart palaia palaia-addons && sudo systemctl start --no-block palaia-updater-setup
  ```

  Un Pi flashé avec une image de `3.0.0-rc12` à `3.0.0-rc14` n'a pas d'outil
  de mise à jour. Il se met à jour avec
  `sudo docker pull ghcr.io/byte5ai/palaia:beta && sudo systemctl restart palaia` ;
  le bouton et le superviseur des modules ne viennent qu'avec une image Pi plus
  récente.
- **Démarré avec les deux commandes `docker run`** de
  [La commande unique](#the-one-command) : télécharge la nouvelle version et,
  seulement une fois que ça a marché, supprime les deux conteneurs et relance
  les deux commandes. Le tableau de bord affiche tout ça, prêt à copier, avec
  le tag de la version disponible : sur Linux, une commande qui s'arrête si le
  téléchargement échoue ; avec Docker Desktop, deux étapes, le téléchargement
  d'abord. Si palaia a été démarré sans le port 8422, une étape entre les
  deux vérifie que le port est libre. Pour une version publiée :

  ```bash
  docker pull ghcr.io/byte5ai/palaia:stable
  # only once the download worked:
  docker rm -f palaia palaia-addons
  # then both `docker run` commands from "The one command", unchanged
  ```

  Si tu as changé un nom, un port ou le volume dans ces commandes, change-le
  de nouveau de la même façon. Avec un autre nom de volume, c'est un palaia
  vide qui démarre. Tes données sont toujours dans l'ancien volume.
- **Docker Compose** : dans le dossier qui contient ton fichier compose, lance
  la ligne que le tableau de bord affiche. Elle règle d'abord les deux images
  palaia de `docker-compose.yml` sur le tag de la version disponible, en
  gardant l'ancien fichier sous le nom `docker-compose.yml.bak`. Puis elle
  demande à Docker Compose quelle version il démarrerait, et s'arrête avant le
  téléchargement si une variable (`palaia:${PALAIA_TAG}`) ou un digest
  (`@sha256:…`) dans le fichier en choisit encore une autre ; règle alors ces
  lignes toi-même. Pour une version publiée :

  ```bash
  sed -i.bak -E 's#(ghcr\.io/byte5ai/palaia):[A-Za-z0-9_.-]+#\1:stable#' docker-compose.yml && docker compose config --images | awk -v repo=ghcr.io/byte5ai/palaia -v want=ghcr.io/byte5ai/palaia:stable -v msg='palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' 'index($0, repo ":") == 1 || index($0, repo "@") == 1 { n++; if ($0 != want) bad = 1 } END { if (bad || n == 0) { print msg > "/dev/stderr"; exit 1 } }' && docker compose pull && docker compose up -d
  ```

  Sur Windows, sans `sed` : dans les deux lignes palaia de
  `docker-compose.yml`, remplace toi-même ce qui suit `palaia:` par le tag
  (`stable` pour une version publiée), puis lance la commande Windows du
  tableau de bord dans PowerShell. Elle vérifie la même chose et fonctionne
  dans Windows PowerShell et PowerShell 7 :

  ```powershell
  $p = @(docker compose config --images | Where-Object { $_ -like 'ghcr.io/byte5ai/palaia:*' -or $_ -like 'ghcr.io/byte5ai/palaia@*' }); if ($p.Count -gt 0 -and @($p | Where-Object { $_ -ne 'ghcr.io/byte5ai/palaia:stable' }).Count -eq 0) { docker compose pull; if ($?) { docker compose up -d } } else { Write-Host 'palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' }
  ```

  `docker compose pull && docker compose up -d` seul récupère la version que
  nomme ton fichier compose : `ghcr.io/byte5ai/palaia:stable` pour les
  versions publiées, `ghcr.io/byte5ai/palaia:beta` pour les versions de test
  aussi. Sur un NAS Synology sans terminal, mets plutôt à jour dans Container
  Manager :
  [Synology : mettre à jour plus tard](/install-synology/#later-updating).
- **Une boutique d'applications d'auto-hébergement** (Umbrel, CasaOS,
  Runtipi, TrueNAS SCALE) : c'est la boutique qui met palaia à jour.
  Ouvre-la là où tu as installé palaia et installe la mise à jour depuis là ;
  le tableau de bord nomme la boutique. Une fiche n'est peut-être pas encore
  en ligne dans toutes les boutiques.
- **Tout le reste** — une installation que palaia ne reconnaît pas — renvoie
  vers cette section. Trouve ton type d'installation ci-dessus et utilise sa
  commande.
