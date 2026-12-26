---
title: Utiliser les outils d'IA sur ton serveur palaia
description: Laisse palaia ranger ta mémoire avec Claude Code, Codex, Antigravity ou Grok Build, connectés sur ton serveur avec ton propre forfait, ou avec une clé d'API.
translated_from:
  _frontmatter: "5ffea00879"
  _intro: "c3093c8288"
  which-tools: "88c6d05752"
  install-and-sign-in-from-the-dashboard: "5f88e50b7f"
  what-palaia-never-touches: "a7cff2003f"
  what-runs-cost: "cb1d89c4c4"
  if-something-doesnt-work: "11aedf0fbc"
---

palaia peut classer les nouvelles notes et ranger ta mémoire en arrière-plan.
Pour cela, il lui faut un modèle. Le mieux est un outil d'IA que tu paies
déjà, connecté **sur ton serveur palaia** avec ton propre forfait. Une clé
d'API fonctionne aussi, mais tu paies alors le fournisseur à chaque
exécution.

Tu choisis sous **Réglages › Modèle**. Sans modèle, palaia ne range
simplement rien ; tout le reste fonctionne comme avant. Tant que tu n'as pas
choisi de modèle ni répondu « Ne pas ranger », l'Aperçu te le rappelle, et
son bouton **Configurer** ouvre **Configurer le rangement** : le modèle,
puis quand ranger chaque mémoire, puis ce qui se passe maintenant. Si
l'outil d'IA choisi est déconnecté ou n'est plus là, ou si la clé d'API a
atteint sa limite mensuelle, l'Aperçu te prévient, et **Corriger** te
ramène au modèle.

## Quels outils {#which-tools}

| Outil | Connexion | Remarques |
|---|---|---|
| Claude Code (Anthropic) | ton forfait Claude | demande 4 Go de mémoire vive sur le serveur |
| Codex (OpenAI) | ton forfait ChatGPT | la connexion par code d'appareil doit être activée, voir plus bas |
| Antigravity (Google) | ton compte Google | la déconnexion se fait dans Antigravity lui-même |
| Grok Build (xAI) | ton forfait Grok | demande un Linux récent (glibc 2.28 ou plus) |

Les quatre tournent sur des serveurs Linux avec des processeurs Intel/AMD
(x86-64) ou ARM (arm64), Raspberry Pi compris.

## Installer et se connecter depuis le tableau de bord {#install-and-sign-in-from-the-dashboard}

Ouvre **Réglages › Outils d'IA**. Chaque outil a une ligne :

- **Non installé** : *Installer* lance l'installateur officiel de l'outil
  sur ton serveur. Tu vois sa sortie pendant qu'il tourne.
- **Non connecté** : *Se connecter* ouvre une petite fenêtre de terminal
  qui lance uniquement la connexion propre à l'outil. L'outil affiche un
  lien et souvent un code. palaia transforme le lien en bouton et affiche
  le code en grand avec un bouton pour le copier : ouvre le lien, connecte-toi
  avec ton compte, saisis le code. Avec Claude Code et Antigravity, le
  navigateur affiche ensuite un code que tu colles dans la fenêtre de
  terminal.
  La fenêtre se ferme quand la connexion est terminée, au plus tard après
  15 minutes.
- **Connecté** : la ligne affiche ton forfait. *Se déconnecter* lance la
  déconnexion propre à l'outil.
- **Connexion non vérifiée** : palaia n'a pas pu vérifier la connexion à
  l'instant, par exemple parce que la vérification a pris trop de temps.
  L'outil est peut-être bien connecté. *Vérifier à nouveau* redemande une
  fois ; tant que cette vérification n'a pas réussi, tu ne peux pas choisir
  l'outil comme modèle de palaia.
- **Vérification** : palaia s'assure que l'outil peut être limité avant de
  le proposer (voir plus bas). Elle a lieu après la première connexion et
  après chaque mise à jour de l'outil, et prend jusqu'à 5 minutes.
- **Vérification inachevée** : la vérification s'est arrêtée sans résultat,
  au bout de ses 5 minutes ou à la limite d'utilisation de l'outil. palaia
  réessaie au bout de 10 minutes ; *Vérifier à nouveau* sur la ligne la
  relance tout de suite.
- **Inutilisable** : pendant la vérification, l'outil a fait quelque chose
  qu'on lui avait dit de ne pas faire. palaia ne le propose pas.

**Codex :** avant de te connecter, active *device code sign-in* dans les
réglages de sécurité de ton compte ChatGPT, sinon la connexion est refusée.

**Grok Build :** palaia garde sa propre connexion Grok, séparée de celle
que tu utilises peut-être déjà sur le serveur, car c'est la seule façon de
limiter Grok. Connecte-toi une fois depuis le tableau de bord, même si tu y
utilises déjà Grok : dans la fenêtre de connexion, choisis
*Sign in with Grok* (touches fléchées, puis Entrée) et ouvre le lien ; la
page peut mentionner Cursor. À cause de ce choix, une app d'IA ne peut pas
connecter Grok Build à ta place.

**Depuis ton app d'IA :** une app que tu as autorisée à
[gérer palaia](/manage-palaia/) peut faire la même chose pour toi.
Demande-lui par exemple de connecter Claude Code : elle te donne le lien
et le code, et pour Claude Code et Antigravity, elle te demande ensuite le
code que le navigateur t'affiche. Elle ne voit jamais ton mot de passe ni
les données de connexion de l'outil.

Si une [route réseau](/network-route/) fait passer un outil par un proxy ou un
nœud de sortie, sa ligne dit si palaia peut bloquer tout autre accès à internet.
Un outil dont la route ne fonctionne pas n'est pas lancé.

Les lignes n'apparaissent que si palaia a été installé avec l'installateur
(`get.palaia.ai`) ou l'image Raspberry Pi. Avec Docker Compose, Synology
ou une boutique d'apps, il n'y a rien à quoi se connecter sur le serveur ;
utilise une clé d'API dans ce cas.

## Ce à quoi palaia ne touche jamais {#what-palaia-never-touches}

- **Tes connexions.** Chaque outil garde sa propre connexion là où il la
  garde toujours. palaia ne demande, ne lit, ne copie ni ne stocke jamais
  un mot de passe, un jeton ou une session de ces outils, et rien de la
  fenêtre de connexion n'est enregistré ni journalisé.
- **Tes fichiers et tes réglages.** Chaque exécution démarre l'outil dans
  un dossier vide, avec toutes ses capacités intégrées désactivées : pas de
  commandes, pas d'accès aux fichiers, pas de web, aucun de tes propres
  réglages, plugins ou autres connexions. La seule chose qu'il peut
  utiliser, c'est ta mémoire palaia, via un laissez-passer valable pour
  cette seule exécution et uniquement pour classer et ranger.
- **Tout outil qui ne respecte pas ces limites.** Avant qu'une version d'un
  outil soit utilisée pour la première fois, palaia lui demande de lancer
  une commande et d'écrire un fichier. S'il se passe quoi que ce soit, cet
  outil n'est pas proposé. Cette vérification coûte une petite requête sur
  ton forfait par version de l'outil.

C'est un petit service auxiliaire sur le serveur qui s'en charge.
L'installateur le met en place (tu peux t'en passer avec
`PALAIA_NO_AI_TOOLS=1` ; les exécutions suivantes et les mises à jour s'en
souviennent). Il tourne sous l'utilisateur qui a installé palaia, et trouve
donc les outils auxquels cet utilisateur s'est déjà connecté ; si tu
installes en tant que `root`, il tourne sous son propre utilisateur, sans
droits particuliers. Sur un serveur que palaia a
[sécurisé](/install/#a-new-server), il tourne toujours sous son propre
utilisateur : les outils que tu avais installés sous ton compte sont
réinstallés pour lui, et l'Aperçu ainsi que cette page indiquent ceux
auxquels te reconnecter, puisque tes propres connexions restent liées à ton
compte. Il n'a pas de port réseau ; seul palaia peut lui parler.

## Ce que coûtent les exécutions {#what-runs-cost}

- **Avec ton forfait :** rien de plus. Mais chaque exécution compte dans
  les mêmes limites d'utilisation que ton propre usage de l'outil. Si une
  limite est atteinte, palaia s'arrête proprement et réessaie plus tard.
- **Avec une clé d'API :** le fournisseur facture chaque exécution. palaia
  affiche le coût du mois en cours, calculé d'après ce que le fournisseur
  indique, et s'arrête quand la limite mensuelle que tu as fixée est
  atteinte. Pris en charge : Anthropic, OpenAI, Google Gemini, xAI, et tout
  service qui parle l'API d'OpenAI (y compris un modèle qui tourne sur ton
  propre ordinateur). La clé va dans le coffre chiffré des secrets de
  palaia et n'est plus jamais affichée. Si palaia ne peut pas lire ce que
  la clé a dépensé, il ne fait aucune exécution avec elle tant qu'il n'y
  arrive pas, et **Réglages › Modèle** l'indique.

## Si quelque chose ne fonctionne pas {#if-something-doesnt-work}

- **Aucune ligne sous Réglages › Outils d'IA :** ce palaia n'a pas de
  service auxiliaire. Relance l'installateur avec `PALAIA_NO_AI_TOOLS=0`,
  ou utilise une clé d'API.
- **Le lien de connexion ne fonctionne pas :** les liens de connexion ne
  durent pas longtemps. Ferme la fenêtre et relance *Se connecter*.
- **La fenêtre de connexion s'est arrêtée avec un message sur une sortie
  trop longue :** une connexion qui affiche bien plus que ce qu'affiche
  n'importe quelle connexion est arrêtée. Relance *Se connecter*.
- **« Inutilisable » :** mets l'outil à jour (*Installer* à nouveau) et
  *Vérifier à nouveau*. Si ça reste ainsi, utilise un autre outil ou une
  clé d'API.
