---
title: Modifica in Obsidian
description: La tua memoria è una cartella di file Markdown in un repository git — quindi puoi aprirla in Obsidian. Ecco come leggerla da un hub nella tua rete e come modificarla quando palaia gira sulla tua macchina.
translated_from:
  _frontmatter: "f036e8b9b2"
  _intro: "a18af2f2b9"
  the-normal-setup-hub-on-your-network-obsidian-on-your-machine: "1a23f15ceb"
  the-shortcut-palaia-on-the-same-machine-as-obsidian: "588d53e09f"
  good-to-know: "a2c524e8de"
---

palaia salva ogni memoria come semplici file Markdown in un repository git —
non dentro un database che solo palaia sa leggere. È questo che ti permette di
aprire la tua memoria in [Obsidian](https://obsidian.md) (o in qualsiasi
editor Markdown) e modificare le stesse note su cui lavorano i tuoi strumenti
di AI. Niente viene esportato o copiato: modifichi i file veri.

Ci sono due modi per lavorare a mano sulla tua memoria, e palaia è fatto per
entrambi:

- **La via normale — la dashboard.** **Memorie** nella dashboard di palaia
  (per esempio `http://palaia.local:8420`) legge e mostra le tue note nel browser, ovunque
  giri l'hub. Niente da installare. Se ne parla in [La tua memoria](/memory/).
- **La via per esperti — Obsidian.** Apri la tua memoria come libreria di
  Obsidian: una copia che git porta sulla tua macchina per la lettura,
  oppure, quando palaia gira su quella macchina, la cartella vera per
  modificarla. Questa pagina parla di questa via.

## La configurazione normale: hub nella tua rete, Obsidian sulla tua macchina {#the-normal-setup-hub-on-your-network-obsidian-on-your-machine}

palaia dà il meglio come hub sempre acceso — una memoria condivisa che ogni
strumento di AI e ogni dispositivo raggiunge a un unico indirizzo, come fa Home
Assistant nella tua rete. Quindi gira quasi sempre su una **macchina a parte**
(un NAS, un server di casa, un Raspberry Pi), non sul portatile su cui stai
scrivendo in quel momento. Obsidian gira su quel portatile.

Obsidian apre solo cartelle **locali**, e palaia di proposito **non** espone
quella memoria come unità di rete — andrebbe contro il suo principio: tutto in
locale, e i file sono la fonte di verità. Il ponte è **git**, ed è proprio per
questo che palaia fa di ogni memoria un vero repository git, con commit
automatici che indicano chi ha fatto cosa.

Ecco come funziona:

1. **Fai copiare a palaia la memoria in un repository Git.** Nella dashboard,
   **Impostazioni › Backup › Copia le note su Git** copia le note di una
   memoria e la loro cronologia in un repository privato di tua proprietà,
   per esempio su GitHub (i passaggi sono in
   [Copia le note su Git](/backup-restore/#copy-notes-to-git)). Copia ogni
   volta che premi **Copia ora**, e con ogni backup programmato.
2. **Clona quel repository sul tuo portatile e aprilo in Obsidian** —
   `Open folder as vault` sulla cartella clonata.
3. **Installa il plugin della community [Obsidian Git](https://github.com/Vinzent03/obsidian-git)**
   e puntalo sul clone. Impostalo perché faccia pull all'avvio (o a
   intervalli), così le note più recenti di palaia arrivano da te.

**Questa copia è per leggere.** Va in una sola direzione, da palaia al
repository; palaia non prende mai modifiche da lì. Una modifica di cui fai
commit lì non arriva a palaia, e appena il branch ha un commit che non viene
da palaia, palaia smette di copiarci dentro invece di sovrascrivere qualcosa.
Quindi disattiva commit e push di Obsidian Git per questo clone. Per
cambiare una nota, chiedi a uno dei tuoi strumenti di AI, oppure fai girare
palaia sulla macchina su cui modifichi (sezione successiva).

## La scorciatoia: palaia sulla stessa macchina di Obsidian {#the-shortcut-palaia-on-the-same-machine-as-obsidian}

Far girare palaia proprio sulla macchina da cui modifichi è raro — un hub che
serve solo il portatile su cui vive rinuncia a gran parte di ciò per cui
palaia esiste (sempre acceso, raggiungibile dal telefono e dagli altri tuoi
strumenti). Ma se è la tua configurazione, lascia perdere git del tutto: la
memoria è già una cartella locale.

1. Trova la cartella della memoria. palaia elenca ogni memoria con la sua
   cartella in `vaults.yaml`, nella sua cartella dei dati; nelle
   configurazioni più comuni è `vaults/<name>` dentro quella cartella dei
   dati. Una memoria che hai creato con l'opzione **Cartella** si trova
   nella cartella che hai scelto, indicata anche in Impostazioni › Backup.
2. In Obsidian: `Open folder as vault` → scegli quella cartella.

Modifica liberamente — palaia tiene d'occhio la cartella e reindicizza una
nota cambiata in pochi istanti, e continua a fare il commit automatico di ogni
modifica su git in background, così mantieni la stessa cronologia da
sfogliare.

## Buono a sapersi {#good-to-know}

- **Lo stato dell'editor resta fuori dalla tua cronologia.** Il `.gitignore`
  della memoria di palaia ignora i file di lavoro di Obsidian in `.obsidian/`
  (e `.trash/`), così la configurazione di Obsidian, riscritta di continuo,
  non diventa mai un commit nella cronologia della tua memoria e non viene
  mai scambiata per una nota che hai scritto tu.
- **Non è un secondo backup.** Avere un clone sul portatile è comodo, non
  protettivo — un vero backup è una copia separata e ripristinabile. Vedi
  [Backup e ripristino](/backup-restore/).
- **Formattazione.** palaia e Obsidian usano lo stesso dialetto Markdown
  (`[[wikilinks]]`, tag). Gli extra specifici di Obsidian si vedono bene in
  Obsidian; palaia legge il Markdown semplice che c'è sotto.
