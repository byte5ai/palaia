---
title: Qu'est-ce que palaia ?
description: Une seule mémoire pour tous tes outils d'IA — ce qu'est palaia et pourquoi il existe.
translated_from:
  _frontmatter: "e115d31aa5"
  _intro: "f395125578"
  what-it-actually-does: "ff767e5ce8"
  how-the-pieces-fit-together: "238ad7ed62"
  what-else-it-can-do: "2c536c95f1"
---

Chaque outil d'IA que tu utilises commence chaque conversation à zéro. Tu
parles d'une décision à Claude le lundi, et le mardi Codex n'en a jamais
entendu parler. Tu expliques une règle de la maison à un assistant, et le
suivant se trompe exactement comme le premier avant que tu le corriges.

palaia est une mémoire unique dans laquelle chaque outil d'IA que tu connectes
peut lire et écrire. Enregistre quelque chose une fois — une décision, une
règle, une personne, un détail de projet — et chaque assistant que tu utilises
ensuite le sait déjà. Il tourne sur ta propre machine, sous forme de simples
fichiers que tu peux ouvrir, lire et sauvegarder comme n'importe quel autre
document. Rien ne dépend de la survie d'une entreprise en particulier, et rien
ne quitte ta machine, sauf si tu y connectes quelque chose qui le lit.

## Ce qu'il fait concrètement {#what-it-actually-does}

- **Il garde ce que ton équipe ou toi avez déjà décidé**, avec la raison
  — pas seulement « on utilise des tabulations » mais « on utilise des
  tabulations parce que le formateur les impose et qu'une indentation mixte a
  cassé un outil de diff en mars ».
- **Il permet à un assistant de vérifier avant de deviner.** Un nom qu'il ne
  connaît pas, une règle dont il n'est pas sûr, une décision peut-être déjà
  prise — il vérifie d'abord au lieu d'inventer.
- **Il repère ce qui mérite d'être gardé pendant que tu travailles**, pas
  seulement quand tu lui demandes explicitement de noter quelque chose. Un
  assistant bien configuré enregistre une correction ou un détail durement
  acquis dans la même réponse où tu en parles.
- **Il reste à toi.** C'est un dossier de fichiers lisibles sur ta machine,
  pas un compte dont on peut te bloquer l'accès.

## Comment les éléments s'articulent {#how-the-pieces-fit-together}

- Un petit programme (le **hub**) tourne sur ta machine, ou sur un petit
  serveur que tu contrôles, et contient ta mémoire.
- Chaque outil d'IA — Claude Code, Codex, claude.ai, ChatGPT et d'autres — se
  connecte à ce même hub comme à un outil de plus qu'il peut utiliser, comme
  il utiliserait une recherche web ou une calculatrice.
- Tu peux avoir plusieurs mémoires (travail et perso, par exemple) et décider
  quels outils voient laquelle.
- Un tableau de bord dans ton navigateur te permet de parcourir ce qui a été
  enregistré, d'inviter un nouvel outil d'IA et de décider jusqu'où ta mémoire
  est accessible — seulement aux appareils de ton réseau ou de ton VPN, ou
  aussi aux apps d'IA sur internet.

Prêt à essayer ? [Mettre palaia en route](/onboarding/) — choisis ta
plateforme, colle une seule chose, environ cinq minutes du début à la fin. Ou
lis [Installer palaia](/install/) pour la version détaillée, et
[Ta première mémoire partagée](/first-shared-memory/) pour voir à quoi
ressemble concrètement la connexion de deux outils d'IA qui partagent un même
fait.

## Ce qu'il sait faire d'autre {#what-else-it-can-do}

- **Ta mémoire :** [comment elle fonctionne](/memory/), [rapatrier ta mémoire
  existante](/bring-your-memory/), [laisser palaia la ranger](/tidy-up/),
  [la modifier dans Obsidian](/edit-in-obsidian/).
- **Tes apps d'IA :** [la skill de palaia](/skills/), [jeux d'outils et accès](/access/),
  des [modules](/marketplace/) qui donnent de nouveaux outils à toutes les apps, et des
  [identifiants](/credentials/) qu'une app utilise sans les voir.
- **Agents :** [agents et messages](/agents-messages/), [règles des agents](/agent-rules/) pour
  chaque session, et les [agents palaia](/palaia-agents/) qui travaillent sur ton serveur.
- **Réagir tout seul :** [Telegram](/telegram/) et les [automatisations](/automations/).
- **Le faire tourner :** [outils d'IA sur ton serveur](/ai-tools/),
  [laisser ton IA gérer palaia](/manage-palaia/), [route réseau](/network-route/),
  [sauvegarder et restaurer](/backup-restore/) et [dépannage](/troubleshooting/).
