---
title: Ta première mémoire partagée
description: Installer, connecter deux outils d'IA et les voir partager un même fait — tout l'intérêt de palaia, en un seul parcours.
translated_from:
  _frontmatter: "f00c3b9b31"
  _intro: "417bc2f9b9"
  1-install-about-five-minutes: "09d334533e"
  2-connect-your-first-ai-tool: "07623c19fa"
  3-connect-a-second-different-ai-tool: "b1f286fe80"
  4-what-just-happened: "5ef374dd8a"
---

C'est pour ce moment que palaia existe : deux outils d'IA différents, à qui
on pose la même question, donnent la même réponse — parce qu'ils partagent une
seule mémoire au lieu de repartir de rien à chaque fois. Quinze minutes du
début à la fin, dont la plupart à attendre des téléchargements.

## 1. Installer (environ cinq minutes) {#1-install-about-five-minutes}

Suis [Installer palaia](/install/) si ce n'est pas déjà fait : une commande,
puis la configuration dans le navigateur crée ta première mémoire. Ce parcours
suppose que tu lui as donné un nom facile à reconnaître, comme « travail » ou
« maison ».

## 2. Connecter ton premier outil d'IA {#2-connect-your-first-ai-tool}

Choisis-en un dans [Connecter ton IA](/connect/) — [Claude Code
CLI](/connect/clients/claude-code-cli/) est un bon premier choix si tu l'as
déjà installé. Dans le tableau de bord, ouvre **Apps d'IA** et clique sur
**Connecter** à côté de Claude Code CLI. Le panneau affiche une étape à la
fois, déjà remplie avec l'adresse de ton propre hub :

- **Avec l'accès cloud activé**, Claude Code se connecte avec ton compte
  palaia. Colle les lignes affichées par le panneau dans un terminal et
  appuie sur Entrée. Ton navigateur s'ouvre : connecte-toi et clique sur
  **Autoriser**. Il n'y a aucune clé à copier.
- **Sans accès cloud**, clique sur **Créer une clé d'accès**, puis colle la
  commande affichée par le panneau dans un terminal. La clé y figure déjà, et
  palaia ne l'affiche qu'une seule fois.

Le panneau indique « En attente de Claude Code CLI … » jusqu'à ce que palaia
reçoive de ses nouvelles, puis **Connecté**. Demande maintenant à Claude Code
ce qu'il trouve dans ta mémoire palaia. Il devrait répondre que la connexion
fonctionne et que ta mémoire est encore vide — c'est normal, tu n'as encore
rien enregistré.

Donne-lui maintenant quelque chose qui mérite d'être gardé :

> Ce projet s'appelle « Fieldnotes ». Les messages de commit commencent par
> le numéro du ticket entre crochets, comme `[FN-42] fix the export bug`. On
> a décidé ça après qu'une PR a été fusionnée sans numéro et que personne ne
> savait à quelle version elle appartenait.

Un outil bien connecté l'enregistre tout seul, dans la même réponse, sans que
tu le lui demandes. Sinon, tu peux le lui demander directement :
« enregistre ça, s'il te plaît ».

## 3. Connecter un deuxième outil d'IA, différent {#3-connect-a-second-different-ai-tool}

C'est l'étape qui compte — une mémoire qu'un seul outil utilise n'est que
les notes de cet outil. Choisis un outil *différent* dans la même liste —
[Codex](/connect/clients/codex/) est un deuxième choix naturel si le premier
était Claude Code, mais n'importe quel autre de la liste convient. Même
principe : clique sur **Connecter** à côté de lui sur la page **Apps d'IA**
et suis l'étape affichée par le panneau (la page de chaque outil dans
[Connecter ton IA](/connect/) donne les détails).

Demande-lui ensuite quelque chose qu'on n'a jamais dit directement au premier
outil :

> Que sais-tu du format des messages de commit du projet Fieldnotes ?

Si la connexion a fonctionné, il répond correctement — `[FN-42] fix the export
bug` — alors que *cet* outil n'a jamais vu cette conversation. Il l'a trouvé
parce que le premier outil l'a enregistré, et que les deux outils pointent
vers la même mémoire.

## 4. Ce qui vient de se passer {#4-what-just-happened}

Rien n'a été copié d'un outil à l'autre. Il n'y a qu'une seule mémoire ; les
deux outils y ont lu et écrit directement, chacun par sa propre connexion, au
moment où il en avait besoin. Ajoute un troisième outil demain, et il connaîtra
dès le départ tout ce que les deux premiers lui ont appris.

![La page des mémoires avec la note Fieldnotes ouverte : son texte au centre, ses champs, ses liens et son historique à droite](./images/first-memory-note.webp)

Pour aller plus loin :

- [Ta mémoire](/memory/) explique ce qui se passe vraiment quand quelque chose
  est enregistré, et comment le parcourir toi-même.
- [Rapatrier ta mémoire existante](/bring-your-memory/) transfère dans palaia
  ce dont se souviennent tes autres outils d'IA et tes apps de notes. Un
  assistant IA qui installe palaia pour toi te le propose une fois à la fin ;
  n'importe quelle app d'IA connectée le lance quand tu dis « rapatrie mon
  ancienne mémoire dans palaia ».
- [Lui apprendre à chercher et à enregistrer tout seul](/connect/) (la page
  de connexion de chaque outil contient cette section) rend automatique le
  comportement décrit plus haut, au lieu de devoir le demander à chaque fois.
- [Dépannage et FAQ](/troubleshooting/) indique quoi vérifier si l'étape 2
  ou 3 ne s'est pas passée comme décrit ici.
