---
title: Dépannage et FAQ
description: Les problèmes concrets qui arrivent vraiment, et quoi faire pour chacun.
translated_from:
  _frontmatter: "64d198b019"
  _intro: "e4cd60cacd"
  first-let-the-hub-check-itself: "edc4e87eef"
  sign-in-fails-immediately-every-time-for-every-ai-tool: "2adf1fcf50"
  i-forgot-my-password: "d1217f23fe"
  chatgpt-can-look-things-up-but-wont-save-anything: "2a1bae4c0a"
  palaialocal-doesnt-resolve-on-my-network: "93abebddb3"
  is-my-ai-app-still-using-palaia: "3e76624d64"
  how-do-i-know-a-save-actually-happened: "5650283432"
  two-ai-tools-i-connected-dont-seem-to-know-the-same-things: "4f879061ec"
  after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential: "6100216064"
  claude-shows-a-placeholder-instead-of-palaias-icon: "ec65823048"
  still-stuck: "7fd696cc31"
---

Cette page traite de problèmes réels, constatés, et non d'une liste
générique du genre « vérifie ta connexion ». Si autre chose ne va pas, le
comportement exact compte plus qu'une supposition : pars donc de ce que tu
as vraiment vu.

## D'abord : laisse le hub se vérifier lui-même {#first-let-the-hub-check-itself}

Sur la machine où tourne ton hub, une seule commande vérifie tout le hub :
tes mémoires, la recherche, les outils d'IA connectés, le modèle qui range,
la configuration et le stockage. Elle dit ce qu'elle a trouvé et quoi faire pour chaque
constat :

```bash
palaia doctor
```

Avec `--fix`, elle effectue aussi les réparations qui ne peuvent rien faire
perdre, comme supprimer un verrou laissé par un plantage ou reconstruire la
recherche à partir de tes notes, puis indique ce qu'elle a fait. Dans le
conteneur, lance-la sous la forme `docker exec palaia palaia doctor`.

## « La connexion échoue immédiatement, à chaque fois, pour chaque outil d'IA » {#sign-in-fails-immediately-every-time-for-every-ai-tool}

Si ton hub tourne dans un environnement qui fait passer son propre trafic
internet sortant par un proxy d'entreprise ou d'organisation, le contrôle
de sécurité intégré qui récupère les informations publiées par un outil qui
se connecte peut prendre ce proxy pour un risque et refuser de les
récupérer. Chaque connexion échoue alors dès la toute première étape, pour
chaque outil, pas seulement un.

Si cela correspond à ton installation, définis ceci dans l'environnement de
ton hub avant de le démarrer, à côté du `HTTPS_PROXY` qui désigne ton proxy :

```bash
FASTMCP_SSRF_TRUST_PROXY=1
```

Ne le définis que si tu passes vraiment par un proxy de confiance : cela
dit au contrôle de sécurité de faire confiance au proxy déjà configuré dans
ton environnement, au lieu de désactiver le contrôle en général.

## « J'ai oublié mon mot de passe » {#i-forgot-my-password}

Il s'agit du mot de passe de ton compte palaia, celui que demande la page de
connexion. Définis-en un nouveau sur la machine où tourne ton hub (la page de
connexion affiche les mêmes commandes sous **Mot de passe oublié ?**) :

```bash
palaia oauth set-password --username <name>
```

Avec Docker :

```bash
docker exec -it palaia palaia oauth set-password --username <name>
```

La commande demande deux fois le nouveau mot de passe. Celui qui chiffre tes
sauvegardes est différent : voir
[Sauvegarder et restaurer](/backup-restore/).

## « ChatGPT peut consulter mais n'enregistre rien » {#chatgpt-can-look-things-up-but-wont-save-anything}

C'est OpenAI qui fixe les autorisations des connexions cloud directes. Sa
page d'aide
[Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461)
(vérifiée le 21 décembre 2026) indique une prise en charge complète,
enregistrement compris, pour Business, Enterprise et Edu. Dans un espace de
travail Business, seul un administrateur ou le propriétaire peut ajouter
palaia ; dans Enterprise et Edu, un administrateur peut l'autoriser à
d'autres membres. Ajoute la connexion cloud sur
[chatgpt.com](/connect/clients/chatgpt/).

Avec un forfait personnel, Free et Go compris, utilise la
[connexion de ChatGPT pour ordinateur](/connect/clients/codex/) depuis un
ordinateur qui peut atteindre ton hub, et teste-la dans une nouvelle
conversation Codex locale. Si rien n'est toujours enregistré, vérifie que le
jeu d'outils choisi autorise l'enregistrement. Avec une clé d'accès, vérifie
aussi ses droits et que la valeur Authorization commence par `Bearer `.

## « `palaia.local` ne se résout pas sur mon réseau » {#palaialocal-doesnt-resolve-on-my-network}

Vérifie d'abord l'adresse : pour une installation Docker, c'est
`http://palaia.local:8420/`, avec le port. Sans `:8420`, le navigateur
frappe à une porte de la machine à laquelle palaia ne répond pas. Si ça ne
s'ouvre toujours pas, c'est normal dans quelques installations courantes :
Docker Desktop sur macOS/Windows fait tourner les conteneurs dans une
machine virtuelle cachée que ce type d'annonce réseau ne peut pas
traverser ; un conteneur lancé sous Linux avec `-p 8420:8420` (au lieu de la
commande Linux de [Installer palaia](/install/), qui partage le
réseau de la machine) ne peut pas non plus dépasser le réseau propre de
Docker ; et certains routeurs empêchent le nom de passer d'un réseau à un
autre, par exemple vers un Wi-Fi invité. Consulte
[Installer palaia](/install/#finding-it-on-your-network-palaialocal)
pour savoir exactement dans quelles installations ça fonctionne. C'est
toujours une commodité, jamais une obligation : l'adresse habituelle de ton
hub (affichée dans son journal de démarrage et dans le tableau de bord)
fonctionne toujours. Sur un serveur installé avec la commande
`get.palaia.ai`, utilise plutôt l'adresse que l'installation a affichée
(en général `http://palaia/`) ; ce serveur se joint via ton tailnet, pas
par ce nom.

## « Mon app d'IA utilise-t-elle encore palaia ? » {#is-my-ai-app-still-using-palaia}

Ouvre **Apps d'IA**. **Gérer palaia** liste chaque connexion (chaque clé
d'accès, et chaque app qui s'est connectée avec ton compte palaia, sous le
nom qu'elle s'est donné) avec sa **Dernière requête** : le moment où elle a
joint palaia pour la dernière fois. *Pas encore de requête* signifie
qu'elle a reçu sa clé ou s'est connectée, mais n'a rien demandé à palaia
depuis. palaia enregistre ce moment au plus une fois par minute : juste
après un redémarrage, il peut donc avoir jusqu'à une minute de retard. Une
app que tu as retirée de son côté garde sa connexion dans palaia jusqu'à
ce qu'elle expire ; sa dernière requête cesse alors d'avancer.

## « Comment savoir si un enregistrement a vraiment eu lieu ? » {#how-do-i-know-a-save-actually-happened}

Demande-le directement à l'outil d'IA : un outil bien connecté te dit en
une courte ligne ce qu'il a enregistré, juste après l'avoir fait. Pour
vérifier par toi-même, ouvre ta mémoire dans le tableau de bord sous
**Mémoires** : ce qu'une app d'IA note d'elle-même apparaît d'abord dans
son dossier `inbox` (en haut de l'arborescence, sous **À ranger**), et y
reste jusqu'à ce qu'une étape en arrière-plan le classe dans une vraie
note ; cette étape tourne dès que tu choisis un modèle sous
**Réglages › Modèle**. Consulte [Ta mémoire](/memory/) pour ce qu'elle fait.
Si quelque chose que tu pensais enregistré n'apparaît nulle part, l'outil
n'a probablement pas du tout appelé l'action d'enregistrement : la section
« Lui apprendre à chercher et à enregistrer tout seul » de
[Connecter ton IA](/connect/) pour cet outil mérite d'être relue.

## « Deux outils d'IA que j'ai connectés ne semblent pas savoir les mêmes choses » {#two-ai-tools-i-connected-dont-seem-to-know-the-same-things}

Vérifie que les deux pointent vraiment vers la *même* mémoire : si tu en
as plusieurs (travail et perso, par exemple), il est facile de connecter
par erreur un outil à chacune. Dans le tableau de bord, **Apps d'IA** ›
**Gérer palaia** montre le jeu d'outils de chaque connexion, et
**Réglages › Avancé** montre quelles mémoires chaque jeu d'outils contient.

## « Après la mise à jour vers rc17, une app d'IA ne peut plus utiliser un identifiant » {#after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential}

Les versions précédentes ne distinguaient pas les jeux d'outils quand tu
accordais un identifiant à l'un d'eux. Au premier démarrage après la mise
à jour, palaia garde chaque autorisation pour laquelle il peut savoir qu'il
s'agit du même jeu d'outils. Une autorisation donnée à un jeu d'outils
supprimé ou recréé depuis n'est plus utilisée. L'**Aperçu** du tableau de
bord l'indique sous « palaia a trouvé ceci au démarrage », avec un bouton
vers **Réglages › Identifiants**, et cette page liste chaque identifiant à
accorder de nouveau sous « Accorde de nouveau ces identifiants ». Ouvre
l'identifiant à cet endroit, coche le jeu d'outils sous
**Qui peut l'utiliser › Connexions d'apps d'IA** et enregistre.

La même mise à jour arrête aussi d'utiliser une clé git push enregistrée
qu'un outil connecté désigne également. Sous
**Réglages › Sauvegardes › Copier les notes vers Git**, la mémoire
l'indique : clique sur **Elle est pour cette copie** ou
**Elle est pour l'outil**.

## « Claude affiche une icône générique au lieu de celle de palaia » {#claude-shows-a-placeholder-instead-of-palaias-icon}

C'est le fait de Claude, et cela n'affecte pas la connexion. Claude prend
l'icône d'un connecteur personnalisé dans le service de favicons de
Google, pour les deux dernières parties de son adresse. L'adresse cloud de
palaia se termine par `ts.net`, le domaine de Tailscale : Claude cherche
donc `ts.net` et affiche son icône générique, comme pour tout connecteur
sur une adresse `ts.net`. Claude ne lit pas encore l'icône qu'un serveur
annonce lui-même
([anthropics/claude-ai-mcp#152](https://github.com/anthropics/claude-ai-mcp/issues/152)).

## Toujours bloqué ? {#still-stuck}

Le suivi des tickets du projet est le bon endroit pour tout ce qui n'est
pas couvert ici :
[github.com/byte5ai/palaia](https://github.com/byte5ai/palaia).
