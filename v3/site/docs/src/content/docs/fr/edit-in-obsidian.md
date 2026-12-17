---
title: Modifier dans Obsidian
description: "Ta mémoire est un dossier de fichiers Markdown dans un dépôt git : tu peux donc l'ouvrir dans Obsidian. Voici comment la lire depuis un hub sur ton réseau, et comment la modifier quand palaia tourne sur ta propre machine."
translated_from:
  _frontmatter: "f036e8b9b2"
  _intro: "a18af2f2b9"
  the-normal-setup-hub-on-your-network-obsidian-on-your-machine: "1a23f15ceb"
  the-shortcut-palaia-on-the-same-machine-as-obsidian: "588d53e09f"
  good-to-know: "a2c524e8de"
---

palaia enregistre chaque mémoire sous forme de simples fichiers Markdown dans
un dépôt git — pas dans une base de données que seul palaia sait lire. C'est
ce qui te permet d'ouvrir ta mémoire dans [Obsidian](https://obsidian.md) (ou
n'importe quel éditeur Markdown) et de modifier les mêmes notes que tes outils
d'IA. Rien n'est exporté ni copié : tu modifies les vrais fichiers.

Il y a deux façons de travailler à la main sur ta mémoire, et palaia est conçu
pour les deux :

- **La voie par défaut — le tableau de bord.** **Mémoires**, dans le tableau
  de bord de palaia (par exemple `http://palaia.local:8420`), lit et affiche tes notes dans le navigateur, où que
  tourne le hub. Rien à installer. C'est expliqué dans [Ta mémoire](/memory/).
- **La voie avancée — Obsidian.** Ouvre ta mémoire comme coffre Obsidian :
  une copie que git amène sur ta machine pour la lecture, ou, quand palaia
  tourne sur cette machine, le vrai dossier pour la modification. Cette page
  traite de cette voie.

## L'installation habituelle : le hub sur ton réseau, Obsidian sur ta machine {#the-normal-setup-hub-on-your-network-obsidian-on-your-machine}

palaia prend tout son sens comme hub toujours allumé — une mémoire partagée que
chaque outil d'IA et chaque appareil joint à une seule adresse, comme Home
Assistant installé sur ton réseau. Il tourne donc presque toujours sur un
**appareil à part** (un NAS, un serveur maison, un Raspberry Pi), pas sur le
portable sur lequel tu tapes en ce moment. Obsidian, lui, tourne sur ce
portable.

Obsidian n'ouvre que des dossiers **locaux**, et palaia ne partage volontairement
**pas** la mémoire comme lecteur réseau — cela irait à l'encontre de sa
conception : tout en local, et les fichiers comme seule source de vérité. Le
pont, c'est **git**, et c'est justement pour ça que palaia fait de chaque
mémoire un vrai dépôt git, avec des commits automatiques qui indiquent leur
auteur.

Les grandes lignes de l'installation :

1. **Fais copier la mémoire vers un dépôt Git par palaia.** Dans le tableau
   de bord, **Réglages › Sauvegardes › Copier les notes vers Git** copie les
   notes d'une mémoire et leur historique vers un dépôt privé qui t'appartient,
   par exemple sur GitHub (voir
   [Copier les notes vers Git](/backup-restore/#copy-notes-to-git) pour les
   étapes). La copie se fait chaque fois que tu appuies sur
   **Copier maintenant**, et à chaque sauvegarde planifiée.
2. **Clone ce dépôt sur ton portable et ouvre-le dans Obsidian** —
   `Open folder as vault` sur le dossier cloné.
3. **Installe le plugin communautaire
   [Obsidian Git](https://github.com/Vinzent03/obsidian-git)** et
   pointe-le vers le clone. Règle-le pour qu'il fasse un pull au démarrage
   (ou à intervalle régulier), afin que les dernières notes de palaia
   arrivent chez toi.

**Cette copie sert à la lecture.** Elle va dans un seul sens, de palaia vers
le dépôt ; palaia n'en reprend jamais les modifications. Une modification que
tu y commites n'atteint pas palaia, et dès que la branche contient un commit
qui ne vient pas de palaia, palaia arrête d'y copier plutôt que d'écraser quoi
que ce soit. Désactive donc le commit et le push d'Obsidian Git pour ce clone.
Pour modifier une note, demande-le à l'un de tes outils d'IA, ou fais tourner
palaia sur la machine où tu modifies (section suivante).

## Le raccourci : palaia sur la même machine qu'Obsidian {#the-shortcut-palaia-on-the-same-machine-as-obsidian}

Faire tourner palaia sur la machine même où tu modifies tes notes est rare —
un hub qui ne sert que le portable sur lequel il est installé perd l'essentiel
de ce qui fait l'intérêt de palaia (toujours allumé, joignable depuis ton
téléphone et tes autres outils). Mais si c'est ton cas, oublie git : la mémoire
est déjà un dossier local.

1. Trouve le dossier de la mémoire. palaia liste chaque mémoire avec son
   dossier dans `vaults.yaml`, dans son dossier de données ; dans les
   installations courantes, c'est `vaults/<name>` à l'intérieur de ce dossier
   de données. Une mémoire que tu as créée avec l'option **Dossier** se trouve
   dans le dossier que tu as choisi, que Réglages › Sauvegardes indique aussi.
2. Dans Obsidian : `Open folder as vault` → choisis ce dossier.

Modifie librement — palaia surveille le dossier et réindexe une note modifiée
en quelques instants, et continue de commiter automatiquement chaque
modification dans git en arrière-plan : tu gardes donc le même historique
consultable.

## Bon à savoir {#good-to-know}

- **L'état de l'éditeur reste hors de ton historique.** Le `.gitignore` de la
  mémoire palaia ignore les fichiers d'espace de travail `.obsidian/`
  d'Obsidian (et `.trash/`) : la configuration qu'Obsidian réécrit sans cesse
  ne devient donc jamais un commit dans l'historique de ta mémoire, et n'est
  jamais prise pour une note que tu as écrite.
- **Ce n'est pas une deuxième sauvegarde.** Avoir un clone sur ton portable
  est pratique, mais ne protège rien — une vraie sauvegarde est une copie
  séparée que tu peux restaurer. Voir
  [Sauvegarder et restaurer](/backup-restore/).
- **Mise en forme.** palaia et Obsidian partagent le même dialecte Markdown
  (`[[wikilinks]]`, tags). Les extras propres à Obsidian s'affichent bien
  dans Obsidian ; palaia lit le Markdown simple qui est dessous.
