---
title: Sauvegarder et restaurer
description: Un seul bouton télécharge une copie de tes mémoires et de tes réglages. Voici ce que contient ce fichier, et comment le remettre en place.
translated_from:
  _frontmatter: "1873ccff3f"
  _intro: "e3b0c44298"
  back-up: "89d8f4b0e2"
  encrypt-your-backups-with-a-password: "2d56b2c294"
  have-palaia-write-the-file-for-you: "d83df780a5"
  back-up-on-a-schedule: "ad3fd601e2"
  copy-notes-to-git: "9831b6fde1"
  restore: "20c90c37d3"
  where-palaias-data-is: "f1c66ad569"
  an-encrypted-backup-zip: "1d00595e2f"
  a-backup-without-a-password-targz: "e80dae57f4"
  not-yet-supported: "cd93988382"
---

## Sauvegarder {#back-up}

Dans le tableau de bord, **Réglages › Sauvegardes › Télécharger la sauvegarde**
enregistre un seul fichier avec tout ce que palaia a enregistré pour toi :
chaque mémoire du dossier de données de palaia avec son historique, les
réglages de palaia, ton compte propriétaire, la clé d'accès de chaque app
d'IA, les clés enregistrées pour les modules et les outils connectés, ainsi
que tes automatisations et tes webhooks.

Une mémoire que tu as créée dans un dossier à part (l'option **Dossier** à la
création) n'est pas dans ce fichier. Réglages › Sauvegardes indique chacune de
ces mémoires et son dossier ; sauvegarde ces dossiers toi-même.

Ce qu'un module enregistre pour lui-même (par exemple un portefeuille ou une
liste de suivi que tu y tiens) n'est pas non plus dans ce fichier : c'est
conservé en dehors du dossier de données de palaia. Cela reste sur la machine
où c'est ; sur une nouvelle machine, ce module démarre donc vide.

**Sans mot de passe de sauvegarde, range ce fichier comme un mot de passe.**
Il contient des données privées et des clés d'accès : quiconque l'a peut lire
tout ce qu'il contient et, s'il le restaure quelque part, utiliser ces clés.
Garde-le dans un gestionnaire de mots de passe ou sur un disque chiffré,
jamais dans un endroit ordinaire, partagé ou public, et ne l'envoie jamais à
la légère par e-mail ou dans une messagerie. Avec un mot de passe de
sauvegarde (section suivante), le fichier est chiffré, et une copie ne sert à
rien sans le mot de passe.

Tu dois être connecté au tableau de bord pour en télécharger une. Si le
tableau de bord ne demande à personne de se connecter (le réglage par défaut
quand palaia ne tourne que sur ton propre réseau), Réglages › Sauvegardes
propose à la place **Activer la connexion au tableau de bord**, et montre
comment écrire le même fichier sur le serveur : `palaia backup` sur une
installation classique, ou pour l'installation Docker

```sh
docker exec palaia sh -c 'palaia backup --out /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz
```

Avec un mot de passe de sauvegarde défini, le fichier est un `.zip` : utilise
`palaia-backup.zip` à la place de `palaia-backup.tar.gz` aux quatre endroits.

Le fichier sort par la sortie de la commande, car le `/tmp` du conteneur se
trouve en mémoire vive, où `docker cp` ne peut pas le lire.

Ne sauvegarde pas en archivant toi-même le volume de données de palaia (avec
`tar`, par exemple). Une telle copie contient les clés enregistrées par palaia
et la clé qui les déverrouille, non chiffrées, même quand un mot de passe de
sauvegarde est défini ; seule la sauvegarde propre à palaia est chiffrée avec
lui.

Deux choses sont volontairement laissées de côté pour garder le fichier plus
petit. La partie qui rend la recherche rapide n'est la trace de rien — elle
est reconstruite automatiquement à partir de tes vraies notes dès qu'une
installation restaurée démarre. Le petit modèle que palaia télécharge pour
trouver les notes par leur sens (environ 90 Mo) est retéléchargé la première
fois qu'une installation restaurée en a besoin. Les laisser de côté ne te
coûte rien.

![La page des sauvegardes dans les réglages, avec le bouton pour en télécharger une, l'avertissement que le fichier contient des clés d'accès et, dessous, le mot de passe des sauvegardes](./images/backup-download.webp)

## Chiffrer tes sauvegardes avec un mot de passe {#encrypt-your-backups-with-a-password}

Dans **Réglages › Sauvegardes › Mot de passe de sauvegarde**, choisis un mot
de passe d'au moins 12 caractères et tape-le deux fois. À partir de là, chaque
sauvegarde est chiffrée avec lui : le téléchargement, les sauvegardes que
palaia écrit tout seul dans des dossiers, et `palaia backup` sur le serveur.
Une copie d'un tel fichier ne sert à rien à qui n'a pas le mot de passe.

- **Si tu perds le mot de passe, ses sauvegardes sont perdues.** Personne ne
  peut les ouvrir sans lui, palaia compris. Garde-le dans ton gestionnaire de
  mots de passe.
- **palaia ne garde pas le mot de passe.** Il garde une clé que seul le mot
  de passe déverrouille, ce qui lui permet d'écrire des sauvegardes chiffrées
  la nuit sans toi. Chaque sauvegarde contient cette clé verrouillée : le
  fichier et le mot de passe suffisent pour restaurer, sur n'importe quelle
  machine.
- **Changer le mot de passe** demande le mot de passe actuel. Les sauvegardes
  faites avant le changement demandent toujours l'ancien.
- **Je l'ai oublié** définit un nouveau mot de passe avec une nouvelle clé.
  Il ne protège que les nouvelles sauvegardes ; celles d'avant demandent
  toujours l'ancien mot de passe.
- palaia demande un mot de passe de sauvegarde avant de garder des clés pour
  d'autres services, car ces clés figurent dans chaque sauvegarde.
- Un dossier nommé `.palaia-restore-old-…` dans les données de palaia
  contient les fichiers d'avant une restauration qui a échoué dans une
  version précédente. Les sauvegardes l'incluent. S'il contient des secrets ou
  des clés enregistrés (des clés pour d'autres services, un jeton de bot
  Telegram, la clé de sauvegarde d'un mot de passe), palaia n'écrit aucune sauvegarde tant que tu n'as pas
  défini de mot de passe de sauvegarde, ou tant que tu n'as pas remis en place
  ce dont tu as besoin depuis ce dossier puis supprimé celui-ci.

Sur un serveur dont le tableau de bord n'a pas de connexion,
`palaia backup-password` le définit dans le terminal (`--change` pour le
changer, `--forgot` pour remplacer un mot de passe perdu ; avec Docker, mets
`docker exec -it palaia` devant).

Une sauvegarde chiffrée est un fichier `.zip` qui contient trois fichiers :
`key.age` (la clé verrouillée), `backup.tar.gz.age` (tes données) et un
`README.txt` qui explique comment l'ouvrir. Sans mot de passe de sauvegarde,
rien ne change : la sauvegarde est le même `.tar.gz` qu'avant.

## Laisser palaia écrire le fichier pour toi {#have-palaia-write-the-file-for-you}

Le téléchargement demande un navigateur et ta présence. Tu peux à la place
indiquer une fois un dossier et laisser palaia y écrire lui-même exactement
le même fichier — un disque externe, ou un dossier sur ton stockage réseau
que la machine où tourne palaia peut atteindre. Rien ne passe par ton
navigateur : la taille du fichier n'a plus d'importance.

Ajoute-le à `config.yaml` dans le dossier de données de palaia :

```yaml
backup:
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

`name` est le nom sous lequel tu désigneras ce dossier : lettres minuscules,
chiffres et tirets. `path` doit être le chemin complet tel que palaia le voit
(avec Docker, le chemin à l'intérieur du conteneur ; voir plus bas), et le
dossier est créé s'il n'existe pas. `keep_last` supprime les plus anciens
fichiers de sauvegarde de ce dossier dès qu'il y en a plus que ce nombre ;
sans ligne `keep_last`, palaia garde les 7 plus récents.
Chaque fichier nommé `palaia-backup-….tar.gz` ou `palaia-backup-….zip`
compte, y compris un fichier que tu y as mis toi-même : donne donc à palaia un
dossier rien qu'à lui ; les autres fichiers ne sont jamais touchés. Écris
`keep_last: null` pour les garder tous.

**palaia avec Docker.** Le conteneur de palaia ne voit que ses propres
données, pas les dossiers de la machine sur laquelle il tourne. Donne-lui
d'abord le dossier, en tant que `/backups` à l'intérieur du conteneur, et
écris `path: /backups` dans `config.yaml`. palaia tourne avec l'ID
utilisateur `1000` dans son conteneur : cet utilisateur doit donc avoir le
droit d'écrire dans le dossier (pour un dossier local,
`sudo chown 1000:1000 /mnt/nas/palaia-backups` ; pour un partage réseau,
l'option correspondante du partage).

- **Fichier Compose**, y compris un projet Synology : ajoute le dossier sous
  les `volumes:` du hub, puis lance `docker compose up -d` dans le dossier qui
  contient ton fichier compose.

  ```yaml
      volumes:
        - palaia_home:/data
        - palaia_addons_control:/run/palaia-addons
        - /mnt/nas/palaia-backups:/backups
  ```

- **Les commandes `docker run`** de [Installer palaia](/install/) : supprime
  le conteneur du hub avec `docker rm -f palaia` (tes données restent dans son
  volume), puis relance sa commande en ajoutant
  `-v /mnt/nas/palaia-backups:/backups` après `-v palaia_home:/data`.
  Rajoute-le chaque fois que tu relances cette commande, y compris après une
  mise à jour.
- **Installé avec la ligne `get.palaia.ai`, ou avec l'image Raspberry Pi** :
  palaia a déjà un dossier pour ça, `/var/lib/palaia/backups/palaia` sur le
  serveur, que palaia voit comme `/backups`. Seul l'utilisateur de palaia peut
  y écrire. Écris `path: /backups` dans `config.yaml` ; il n'y a rien à
  transmettre. Le dossier reste en place à chaque mise à jour et à chaque
  nouvelle exécution de l'installateur. Une installation faite avant
  l'arrivée de ce dossier le reçoit à sa prochaine mise à jour.

  Ce dossier est sur le même disque que les données de palaia : il te protège
  des erreurs, pas de la perte de ce disque. Pour mettre plutôt les fichiers
  sur un disque externe ou un partage réseau, monte-le sur ce dossier, avec
  le droit d'écriture pour l'ID utilisateur `1000`, et redémarre palaia :
  `docker restart palaia`, ou `sudo systemctl restart palaia` sur le Pi.
  Installé sous un autre nom avec `PALAIA_CONTAINER_NAME` ? Le dossier porte
  alors ce nom à la place du dernier `palaia`.

  Un Pi écrit à partir d'une image `3.0.0-rc17` ou plus ancienne n'a pas ce
  dossier, et ses mises à jour ne l'ajoutent pas : il ne vient qu'avec une
  image Pi plus récente. D'ici là, lance-y la commande `docker exec palaia …`
  de [Sauvegarder](#back-up), à la main ou via un minuteur, et fais-la écrire
  dans un dossier ; elle ne supprime pas les anciens fichiers comme le fait
  `keep_last`.

`config.yaml` se trouve dans le volume de données de palaia, à
`/data/config.yaml`. Le conteneur n'a pas d'éditeur de texte : copie le
fichier à l'extérieur, modifie-le et réécris-le :

```bash
docker exec palaia cat /data/config.yaml > config.yaml
# edit config.yaml: add the backup section, with path: /backups
docker exec -i palaia sh -c 'cat > /data/config.yaml' < config.yaml
docker restart palaia
```

Sans Docker, `path` est simplement le dossier sur cette machine.

Une fois palaia redémarré, la page **Réglages › Sauvegardes** du tableau de
bord liste ce dossier, quand palaia y a sauvegardé pour la dernière fois et si
ça a fonctionné, avec un bouton **Sauvegarder maintenant** à côté. Le fichier
va directement de palaia dans le dossier, jamais par ton navigateur. Toi seul
peux le lire, dès son premier octet, et il est entièrement sur le disque avant
que `keep_last` en supprime un plus ancien : une coupure de courant juste
après une sauvegarde ne te laisse jamais sans sauvegarde.

Sur la machine où tourne palaia, la même chose en ligne de commande :

```bash
palaia backup --target nas     # one folder
palaia backup --all-targets    # every folder you've configured
palaia backup --list-targets   # which ones are configured, and how the last backup went
```

Avec Docker, mets `docker exec palaia` devant, par exemple
`docker exec palaia palaia backup --target nas`.

### Sauvegarder selon un planning {#back-up-on-a-schedule}

Pour que palaia sauvegarde tout seul, ajoute l'intervalle en heures, dans la
même section `backup` :

```yaml
backup:
  interval_hours: 24
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

Après un redémarrage, palaia écrit une sauvegarde dans chaque dossier listé
une fois par jour — toutes les `24` heures ; le minimum possible est `1`. Avec
`keep_last`, ça donne une semaine glissante de sauvegardes quotidiennes qui se
gère toute seule. Réglages › Sauvegardes indique quand aura lieu la prochaine.

Quelques points dont il s'occupe pour toi :

- **Les redémarrages ne remettent pas le compteur à zéro.** palaia se souvient
  de sa dernière sauvegarde. S'il était éteint au moment où une sauvegarde
  était prévue, il en écrit une environ une minute après son redémarrage.
- **Un dossier en échec n'arrête pas les autres.** Un disque débranché est
  signalé, et le dossier suivant reçoit quand même sa sauvegarde.
- **Jamais deux à la fois.** Appuyer sur **Sauvegarder maintenant** pendant
  qu'une sauvegarde planifiée est en train d'être écrite dans ce dossier te
  dit simplement qu'elle est déjà en cours.

Si tu lançais `palaia backup --all-targets` avec ton propre planificateur
(une entrée `cron` ou un minuteur), retire-le une fois `interval_hours`
défini — deux planificateurs qui écrivent dans le même dossier au même moment
peuvent se gêner.

**Sans mot de passe de sauvegarde, le même avertissement s'applique, et plus
encore :** ce fichier peut faire office de ton hub.
Ne pointe cette option que vers un endroit où tu serais à l'aise de ranger un
mot de passe — un disque chiffré, ou un partage que toi seul peux lire. Un
dossier situé dans les données enregistrées de palaia lui-même est refusé
d'office : chaque sauvegarde contiendrait toutes les précédentes, et la perte
de ce disque les emporterait toutes d'un coup.

Si une sauvegarde échoue — le disque n'est pas monté, le partage est plein —,
tu en es averti au lieu de le découvrir plus tard : Réglages › Sauvegardes
indique ce qui n'a pas marché à côté de ce dossier, et la commande dit
exactement ce qui n'a pas marché et se termine avec une erreur. Chaque
sauvegarde que palaia écrit tout seul ou depuis le tableau de bord déclenche
aussi un événement, que tu peux transformer en notification comme n'importe
quel autre — en distinguant même une sauvegarde planifiée d'une sauvegarde que
tu as lancée.

![Les sauvegardes automatiques avec un dossier : la dernière sauvegarde, le bouton pour en lancer une et la prochaine exécution](./images/backup-folders.webp)

## Copier les notes vers Git {#copy-notes-to-git}

Chaque mémoire garde ses notes avec tout leur historique. palaia peut copier
tout ça dans un dépôt Git qui t'appartient, par exemple un dépôt privé sur
GitHub, pour qu'une copie de tes notes existe aussi ailleurs. Seules les
notes y vont : aucune clé, aucun mot de passe, aucun des réglages propres à
palaia. C'est pour ça que cette copie peut aller vers un service hébergé,
alors qu'une sauvegarde complète ne le devrait pas.

Il faut pour ça la connexion au tableau de bord : seul un propriétaire
connecté peut le configurer, car le jeton d'accès saisi ici peut écrire dans
ton dépôt.

1. Crée un dépôt privé **vide**, et un jeton d'accès qui peut y écrire. Sur
   GitHub : un jeton fine-grained pour ce seul dépôt, avec
   **Contents: read and write**.
2. Dans le tableau de bord, ouvre **Réglages › Sauvegardes**. Sur la carte
   **Copier les notes vers Git**, choisis **Configurer** à côté de la
   mémoire.
3. Saisis l'adresse HTTPS du dépôt (par exemple
   `https://github.com/you/notes.git`), une branche (`main` convient) et le
   jeton. Laisse le nom d'utilisateur vide pour GitHub ; certains autres
   hébergeurs veulent le nom de ton compte avec le jeton. **Enregistrer.**
4. **Copier maintenant.**

Ensuite, les notes sont copiées chaque fois que tu appuies sur
**Copier maintenant**, et à chaque sauvegarde planifiée si tu en as configuré
une (voir plus haut). La copie va dans un seul sens, de palaia vers le
dépôt : palaia n'en reprend jamais les modifications.

- **Le jeton est stocké chiffré** dans le coffre des secrets de palaia et n'est
  plus jamais affiché. Pour le remplacer, clique sur le crayon
  (**Modifier**) et tapes-en un nouveau ; laisse le champ vide pour le garder.
- **HTTPS uniquement.** Une adresse `http://`, une adresse SSH (`git@…`) ou
  une adresse contenant un mot de passe est refusée.
- **Rien n'est jamais écrasé.** Si la branche a déjà des commits qui ne
  viennent pas de cette mémoire, la copie s'arrête et le signale. Utilise un
  dépôt vide, ou une branche dans laquelle seule cette mémoire écrit.
- **Arrêter de copier** oublie l'adresse et supprime le jeton. Ce qui a déjà
  été copié reste dans ton dépôt.
- **Un jeton enregistré avec rc15 ou rc16** qui est aussi utilisé par un
  serveur externe ou un bot Telegram ne sert à aucun des deux tant que tu n'as
  pas dit à qui il appartient : la ligne de la mémoire sous
  **Copier les notes vers Git** te le demande, avec
  **Elle est pour cette copie** et **Elle est pour l'outil**.

## Restaurer {#restore}

La restauration se fait en quelques étapes manuelles plutôt qu'avec un
bouton, exprès — remettre en place un téléchargement complet comme celui-ci
est une action plus lourde et plus rare que tout ce que le tableau de bord
fait au quotidien, et il est plus sûr de la faire pas à pas, en connaissance
de cause, que de la déclencher par accident depuis une page web.

Le principe en trois étapes : **arrête palaia, remplace ses données
enregistrées par le contenu de ton téléchargement, redémarre-le.**

### Où se trouvent les données de palaia {#where-palaias-data-is}

Les étapes ci-dessous restaurent dans le volume Docker `palaia_home`, le nom
qu'utilisent l'installateur et les commandes `docker run`. Compose met le nom
de son projet devant : lancé depuis `palaia/v3/deploy`, les données de palaia
sont dans `deploy_palaia_home`. Restaurer dans `palaia_home` remplirait alors
un nouveau volume vide, et palaia démarrerait sur les anciennes données sans
aucune erreur. Demande d'abord le vrai nom à Docker, tant que le conteneur de
palaia existe encore :

```bash
docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}'
```

Si rien ne s'affiche, le conteneur a déjà disparu : `docker volume ls` liste
les volumes, et celui de palaia est celui qui se termine par `palaia_home`.
Utilise ce nom partout où une étape ci-dessous indique `palaia_home`.

### Une sauvegarde chiffrée (`.zip`) {#an-encrypted-backup-zip}

La commande `restore` de palaia demande le mot de passe de sauvegarde, le
vérifie avant de toucher à quoi que ce soit, et décompresse la sauvegarde
dans les données de palaia. Lance ces commandes depuis le dossier où se trouve le
fichier :

```bash
docker rm -f palaia

docker run --rm -it \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  --entrypoint palaia \
  ghcr.io/byte5ai/palaia:stable \
  restore /backup/palaia-backup-YOUR-FILE.zip --into /data --replace
```

`--replace` supprime d'abord les données actuelles de palaia, et seulement
une fois le mot de passe accepté : un mauvais mot de passe ne change rien. Si
la restauration est interrompue pendant qu'elle remplace les données (arrêt
forcé ou coupure de courant), la restauration suivante, la sauvegarde
suivante ou le prochain démarrage de palaia la termine : le dossier contient
soit les anciennes données, soit la sauvegarde entière, jamais un mélange
des deux. Une sauvegarde lancée pendant une restauration s'arrête avec un
message. Redémarre
ensuite palaia de la façon dont tu l'as installé :
`curl -fsSL https://get.palaia.ai | sh` pour l'installateur, la commande
`docker run -d …` ci-dessous pour l'installation en une ligne, ou
`docker compose up -d` pour le fichier compose. Avec le fichier compose,
arrête-le avec `docker compose down` au lieu de `docker rm -f palaia`, et
utilise le nom de son volume de données à la place de `palaia_home` (voir
[Où se trouvent les données de palaia](#where-palaias-data-is)).

**Sans palaia**, l'outil gratuit [age](https://age-encryption.org) ouvre le
fichier sur n'importe quel ordinateur, avec le mot de passe de sauvegarde :

```bash
unzip palaia-backup-YOUR-FILE.zip
age -d -i key.age -o backup.tar.gz backup.tar.gz.age
```

age demande le mot de passe de sauvegarde. `backup.tar.gz` est alors une
sauvegarde ordinaire, et les étapes ci-dessous la restaurent, avec
`backup.tar.gz` comme nom de fichier.

### Une sauvegarde sans mot de passe (`.tar.gz`) {#a-backup-without-a-password-targz}

Si tu as installé sur un serveur avec `curl -fsSL https://get.palaia.ai | sh` :

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

curl -fsSL https://get.palaia.ai | sh
```

La dernière ligne relance l'installateur : il démarre palaia avec les mêmes
réglages qu'avant et garde les données restaurées. Il se souvient des choix
de ta première installation, comme garder palaia privé avec
`PALAIA_CLOUD=0` : la ligne simple suffit.

Tu as redémarré palaia à neuf avec `PALAIA_FRESH=1` (voir
[Installer palaia](/install/#update-or-start-fresh)) ? Sa sauvegarde des
anciennes données se trouve dans `/var/backups/palaia/`, sous le nom
`palaia-backup-<date>T<time>Z.tar.gz`, et seul root peut la lire. Elle se
restaure avec les mêmes étapes : lance-les en tant que root (`sudo -i`)
depuis ce dossier, avec le nom de ce fichier à la place de
`palaia-backup-YOUR-FILE.tar.gz`. Avec un mot de passe de sauvegarde défini,
c'est un `.zip`, chiffré comme toutes les autres sauvegardes, qui se restaure
comme décrit sous [Une sauvegarde chiffrée](#an-encrypted-backup-zip), avec le
mot de passe. Le `restore` de palaia tourne avec l'utilisateur propre à
palaia, qui ne peut pas lire ce dossier : copie d'abord le fichier ailleurs
pour lui et lance ces étapes depuis `/tmp` :

```bash
sudo install -o 1000 -g 1000 -m 600 \
  /var/backups/palaia/palaia-backup-YOUR-FILE.zip /tmp/
cd /tmp
```

Si tu as installé avec la commande en une ligne de
[Installer palaia](/install/) :

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
```

Le superviseur des modules (`palaia-addons`) n'est pas touché par
`docker rm -f palaia` ; il suffit qu'il tourne. Si tu l'as supprimé aussi,
relance-le avec la deuxième commande de [Installer palaia](/install/).

Cette dernière commande est celle pour Linux. Avec Docker Desktop
(macOS/Windows), relance plutôt avec la commande Docker Desktop de
[Installer palaia](/install/) — la même, avec `-p 8420:8420` à la place de
la ligne `--network host`.

<!-- rc-channel-note -->
> **Version candidate :** tant que la `3.0.0` n'est pas finalisée, il n'y a
> pas encore d'image `stable`. Là où une commande ou un fichier de cette page
> indique `ghcr.io/byte5ai/palaia:stable`, utilise
> `ghcr.io/byte5ai/palaia:beta` pour l'instant.

Si tu as installé avec le fichier docker-compose, les premières lignes
cherchent le nom de son volume de données (voir
[Où se trouvent les données de palaia](#where-palaias-data-is)) :

```bash
cd palaia/v3/deploy     # the folder with your docker-compose.yml
VOLUME=$(docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
echo "$VOLUME"          # for example deploy_palaia_home
docker compose down

docker run --rm \
  -v "$VOLUME":/data \
  -v "$HOME/Downloads":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker compose up -d
```

`"$HOME/Downloads"` est le dossier où se trouve ton fichier de sauvegarde ;
change-le si tu l'as enregistré ailleurs. Lance ces commandes depuis le
dossier qui contient ton fichier compose, pour que `docker compose` le trouve.

Remplace `palaia-backup-YOUR-FILE.tar.gz` par le vrai nom du fichier que tu
as téléchargé ; pour les autres installations, lance les étapes depuis le
dossier où tu l'as enregistré. Le `chown` rend les fichiers à l'utilisateur
avec lequel tourne palaia (`1000`) ; sans lui, palaia ne peut pas ouvrir ses
bases de données après la restauration d'une ancienne sauvegarde.

Ouvre le tableau de bord une fois qu'il est revenu — tout devrait être
exactement comme au moment de la sauvegarde, y compris tes outils connectés.
L'exception : ce que les modules ont enregistré pour eux-mêmes n'est dans
aucune sauvegarde (voir [Sauvegarder](#back-up)).

Les modules qui tournent sur le serveur de palaia reviennent d'eux-mêmes :
palaia retélécharge chacun d'eux et le démarre exactement dans la version que
tu as approuvée, avec les mêmes réglages et sur la même route réseau. Pour
cela, le serveur a besoin d'internet, et cela peut prendre quelques minutes.
En attendant, **Modules › Installés** indique ce que fait palaia. Si un module
ne peut pas être téléchargé ou démarré, la raison y est indiquée, et palaia
réessaie de lui-même. Un module que palaia ne peut pas démarrer exactement
comme tu l'as approuvé reste arrêté, et le même endroit dit quoi faire.

L'installation sur une machine toute neuve se fait de la même façon :
installe d'abord palaia dessus (pour que l'emplacement vide des données
enregistrées existe), puis lance les étapes de restauration dessus avant de
connecter quoi que ce soit.

## Pas encore pris en charge {#not-yet-supported}

Restaurer en envoyant un fichier directement depuis le tableau de bord n'est
pas encore possible — les étapes hors ligne ci-dessus sont le seul moyen de
revenir en arrière dans cette version.

Une sauvegarde complète ne peut aller que dans un dossier (un disque local ou
un partage monté). Les autres types de destination, comme un bucket de
stockage cloud, n'existent pas encore.

Pour restaurer depuis un dossier dans lequel palaia a écrit, utilise le
fichier `palaia-backup-*` le plus récent qu'il contient (`.zip` avec un mot
de passe de sauvegarde, `.tar.gz` sans) — c'est le même type de fichier que
celui que te donne le bouton **Télécharger la sauvegarde**, et les étapes
ci-dessus fonctionnent telles quelles.
