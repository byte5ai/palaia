---
title: Identifiants
description: Saisis une clé d'API une seule fois dans palaia. Tes apps d'IA et tes scripts peuvent ensuite l'utiliser, sans jamais la voir.
translated_from:
  _frontmatter: "6af13c9c85"
  _intro: "ddc0846648"
  what-palaia-promises: "939386cbfd"
  what-it-cannot-prevent: "30bc521623"
  add-a-credential: "35bd7f79e2"
  use-it-from-an-ai-app: "0a82d257c4"
  use-it-from-your-scripts: "e93ae0261a"
  walkthrough-higgsfield: "22203fe476"
  when-a-request-is-refused: "6673019bae"
  behind-an-outbound-proxy: "c9c45d435d"
  the-palaia-command-on-your-computer: "1dd03c0523"
---

Les agents redemandent sans cesse les mêmes clés d'API, et une clé n'a rien à
faire dans un fichier `.env` ou dans une conversation. Avec **Identifiants**,
tu saisis une clé une seule fois, dans le tableau de bord de palaia. Ensuite,
chaque app d'IA et chaque ordinateur que tu autorises peut appeler ce service.
Aucun d'eux ne détient jamais la clé : palaia l'ajoute à chaque requête au
moment de l'envoi. Pour changer la clé, tu la remplaces une fois dans le
tableau de bord, et elle change partout d'un coup.

Il s'agit ici d'appeler l'API d'un service avec ta clé. Le connecteur qu'un
service propose lui-même pour les apps d'IA est une autre offre, avec sa
propre connexion ; tu n'as pas besoin de cette page pour lui.

## Ce que palaia promet {#what-palaia-promises}

- **Ta clé ne quitte jamais palaia, sauf pour aller vers son service.** Elle
  ne sort que dans une requête vers les adresses exactes que tu as saisies,
  par une connexion sécurisée. Aucune réponse de palaia, aucun journal, aucune
  entrée d'historique et aucun message d'erreur ne la contient. Si le service
  renvoie la clé dans une réponse, palaia la masque.
- **Personne ne peut utiliser une nouvelle clé tant que tu n'as pas choisi.**
  Tu choisis les ordinateurs et les connexions d'apps d'IA qui peuvent utiliser
  chacune.
- **Tu décides à quoi elle peut servir.** Des règles bloquent les requêtes dont
  tes agents n'ont jamais besoin, ou n'en autorisent qu'un certain nombre par
  jour. Tu peux mettre une clé en pause à tout moment.
- **Tu vois chaque utilisation.** L'écran Identifiants liste qui a utilisé
  quelle clé, pour quoi, et ce qui a été refusé ; jamais ce qui a été envoyé
  ou reçu.
- **Une sauvegarde copiée ne livre rien.** Avant la première clé, palaia te
  demande un mot de passe de sauvegarde, et à partir de là, chaque sauvegarde
  est chiffrée avec lui.

## Ce qu'il ne peut pas empêcher {#what-it-cannot-prevent}

Un agent piégé par un texte qu'il lit, une page web ou un document, ne peut
pas sortir ta clé de palaia. Mais il peut quand même **utiliser** la clé, dans
les limites de ce que tu as autorisé. C'est pour ça qu'il y a les règles et
l'historique : n'autorise que les adresses et les requêtes dont l'agent a
besoin, fixe une limite par jour, et jette un œil à l'historique de temps en
temps. Un ordinateur auquel tu ne fais plus confiance : déconnecte-le dans
**Réglages › Appareils**, et il ne peut plus rien utiliser.

## Ajouter un identifiant {#add-a-credential}

1. Ouvre **Réglages › Identifiants** dans le tableau de bord. Les identifiants
   et les appareils demandent la connexion au tableau de bord, pour que
   personne d'autre sur ton réseau ne puisse décider qui peut utiliser tes
   clés : si elle est désactivée, l'écran propose de l'activer. Si palaia te
   demande d'abord un mot de passe de sauvegarde, définis-le dans
   **Réglages › Sauvegardes** et reviens.
2. Clique sur **Ajouter un identifiant** et choisis le type :
   - **Jeton Bearer** — la plupart des services : la clé est envoyée sous la
     forme `Authorization: Bearer …`.
   - **Clé dans un en-tête** — le service donne le nom de son propre en-tête,
     comme `X-Api-Key`.
   - **Clé dans l'URL** — le service n'accepte la clé que comme paramètre dans
     l'adresse, comme `?api_key=…` ; saisis le nom du paramètre.
   - **API Higgsfield** — l'ID de clé et le secret de clé de Higgsfield.
3. Donne-lui un nom (par exemple `github`), dis à quoi il sert (tes apps
   d'IA le lisent), et indique où il peut être envoyé : l'adresse exacte du
   service, comme `api.github.com`.
4. Sous **Variables d'environnement**, saisis le nom dans lequel ton programme
   lit la clé, par exemple `GITHUB_TOKEN` (plusieurs : sépare-les par des
   virgules). Seuls les programmes de tes ordinateurs en ont besoin, et seuls
   les noms saisis ici reçoivent une valeur de remplacement ; sans nom,
   `palaia run` ne donne rien à lire à ton programme. Les noms dont palaia a
   besoin lui-même, comme `PATH`, `HOME`, `SSL_CERT_FILE` ou `HTTPS_PROXY`,
   sont refusés. Le type Higgsfield a ses noms intégrés et n'affiche pas ce
   champ.
5. Colle la clé. Elle est stockée chiffrée et n'est plus jamais affichée ;
   pour la changer, tu en saisis une nouvelle.
6. Sous **Qui peut l'utiliser**, coche les ordinateurs sous **Appareils** et
   les [jeux d'outils](/access/#tool-sets) sous
   **Connexions d'apps d'IA** qui peuvent l'utiliser.

Une app d'IA qui a le droit de gérer palaia peut préparer un identifiant pour
toi. Elle te donne alors le lien vers cet écran, où tu tapes la clé toi-même.
Aucune app d'IA ne peut saisir, lire ou modifier une clé, ni s'en donner
l'accès.

## L'utiliser depuis une app d'IA {#use-it-from-an-ai-app}

Sur l'identifiant, sous **Qui peut l'utiliser › Connexions d'apps d'IA**,
coche le [jeu d'outils](/access/#tool-sets) par lequel l'app d'IA se connecte
(la plupart des apps utilisent celui par défaut). Chaque app de ce jeu
d'outils a alors deux outils de plus : l'un liste les identifiants qu'elle
peut utiliser, l'autre appelle le service avec l'un d'eux. Demande à ton
assistant de s'en servir, par exemple : « Utilise mon identifiant `github`
pour lister mes issues ouvertes. »

## L'utiliser depuis tes scripts {#use-it-from-your-scripts}

Les programmes de ton ordinateur utilisent la clé via la petite commande
`palaia`.

1. Dans le tableau de bord, ouvre **Réglages › Appareils**. Sous
   **Ajouter un appareil**, copie la ligne correspondant au système de
   l'ordinateur et colle-la dans son terminal. Elle installe `palaia` et
   connecte l'ordinateur ; tu confirmes dans le tableau de bord après avoir
   vérifié que le code correspond.
2. Accorde l'identifiant à cet ordinateur.
3. Lance ton programme via palaia :

   ```sh
   palaia run -- python make_video.py
   ```

Ton programme voit une valeur de remplacement dans les variables
d'environnement que tu as indiquées pour l'identifiant (par exemple
`GITHUB_TOKEN`, ou `HF_KEY` pour Higgsfield), et ses requêtes vers le service
passent par palaia, qui y met la vraie clé. Les requêtes vers toute autre
adresse partent directement, sans modification. Un programme qui contourne
palaia n'envoie que la valeur de remplacement, que le service refuse : rien
ne fuit.

En dehors de ton réseau domestique, ça fonctionne via ton accès cloud (voir
[Jeux d'outils et accès](/access/)) une fois qu'il est activé.

## Exemple pas à pas : Higgsfield {#walkthrough-higgsfield}

1. **Réglages › Identifiants › Ajouter un identifiant**, type
   **API Higgsfield**. L'adresse `api.higgsfield.ai` est déjà remplie ; garde
   le nom `higgsfield-api`.
2. Colle ton **ID de clé** et ton **secret de clé** depuis les réglages d'API de
   Higgsfield.
3. Coche l'ordinateur sur lequel tu fais tes vidéos et, si tu veux, le jeu
   d'outils par lequel ton app d'IA se connecte.
4. Facultatif : ajoute une règle **POST vers /** avec une limite par jour,
   pour qu'un script qui s'emballe ne puisse pas dépenser tes crédits.
5. Sur l'ordinateur : `palaia run -- python make_video.py`. Les bibliothèques
   Python et JavaScript de Higgsfield trouvent toutes seules les valeurs de
   remplacement dans `HF_KEY`, `HF_CREDENTIALS`, `HF_API_KEY` et
   `HF_API_SECRET` ; tu ne changes rien à ton script.

## Quand une requête est refusée {#when-a-request-is-refused}

Ton programme ou ton app d'IA reçoit une courte réponse qui dit
pourquoi, et l'écran Identifiants l'affiche dans l'historique :

| Réponse | Que faire |
|---|---|
| not allowed for this caller | Coche l'ordinateur ou l'app d'IA sous **Qui peut l'utiliser** |
| not an address it may be sent to | Ajoute l'adresse, ou le chemin, sous **Où il va** |
| the address is on a private network | Le nom du service pointe vers un réseau privé (un réseau domestique ou de bureau, un VPN ou un tailnet). Si c'est un service que tu fais tourner toi-même, active **Le service tourne sur mon propre réseau** sous **Où il va** |
| could not be reached through the hub's outbound proxy | Ton palaia accède à internet via un proxy, et le proxy a refusé la connexion. Voir [Derrière un proxy sortant](#behind-an-outbound-proxy) |
| blocked by a rule / today's limit is used up | Modifie la règle, ou attends demain |
| paused | Désactive **En pause** |
| no value entered yet | Colle la clé |
| the device is not signed in | Lance `palaia signin` sur cet ordinateur |

## Derrière un proxy sortant {#behind-an-outbound-proxy}

Si ton palaia n'accède à internet que via un proxy (la route **Proxy** sous
[Réglages › Route réseau](/network-route/), ou le réglage `HTTPS_PROXY`, courant
dans les réseaux d'entreprise), les clés ne vont
toujours que vers des adresses en dehors de tes réseaux privés. palaia
cherche lui-même vers quelle adresse pointe le nom du service, vérifie cette
adresse, et demande au proxy de se connecter exactement à cette adresse, pas
au nom. Sinon, le proxy chercherait le nom de son côté et pourrait aboutir à
l'intérieur de ton réseau. Une clé pour laquelle tu as activé
**Le service tourne sur mon propre réseau** est envoyée par son nom, car il
n'y a pas d'adresse à imposer au proxy.

Pour ça, palaia doit pouvoir résoudre le nom du service. Un proxy qui
n'autorise que les connexions vers des noms qu'il connaît refuse une
connexion vers une adresse seule. La requête échoue alors avec « could not be
reached through the hub's outbound proxy », et la clé ne part nulle part
ailleurs. Autorise sur le proxy les connexions vers les adresses du service.
Un proxy SOCKS indiqué dans `HTTPS_PROXY` ne peut pas transporter de clés :
utilise là un proxy HTTP ou HTTPS, ou saisis plutôt le proxy SOCKS sous
**Réglages › Route réseau**.

## La commande `palaia` sur ton ordinateur {#the-palaia-command-on-your-computer}

La ligne de **Réglages › Appareils** télécharge la commande `palaia` de la
version de ton palaia, vérifie qu'il s'agit bien du fichier publié, et
l'installe dans `~/.local/bin` (Mac et Linux) ou dans le dossier
`Programs\palaia` de ton utilisateur (Windows). Ensuite, elle connecte
l'ordinateur. Après ça :

| Commande | Ce qu'elle fait |
|---|---|
| `palaia run -- <command>` | Lance un programme qui peut utiliser les identifiants accordés à cet ordinateur |
| `palaia status` | Affiche ton palaia, cet ordinateur et les identifiants qu'il peut utiliser, jamais leurs valeurs |
| `palaia signin --hub <address>` | Reconnecte l'ordinateur, par exemple après qu'il a été déconnecté ; `<address>` est celle à laquelle tu ouvres le tableau de bord |
| `palaia signout` | Déconnecte l'ordinateur et supprime sa clé. Si palaia ne peut pas joindre ton hub ou lire la clé, rien ne change et il te le dit ; retire l'ordinateur dans **Réglages › Appareils**, puis lance `palaia signout --local` |
| `palaia version` | Affiche la version |

La clé propre à l'ordinateur, qui prouve à palaia qu'il s'agit bien de cet
ordinateur, est gardée dans le trousseau du système quand il y en a un (le
Trousseau macOS, le Gestionnaire d'identifiants Windows, ou un trousseau
déverrouillé sur un bureau Linux), sinon dans un fichier que seul ton
utilisateur peut lire.

Deux sortes de programmes ne peuvent pas utiliser les identifiants via
`palaia run` : les programmes compilés avec une version de Go antérieure à
1.27 sur Mac ou sur Windows, et `curl -q`. Leurs requêtes échouent, et la
vraie clé n'est jamais envoyée.
