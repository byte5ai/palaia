---
title: Agenti e messaggi
description: Guarda quali sessioni di AI sono attive in questo momento e lascia che si passino il lavoro tramite la tua memoria.
translated_from:
  _frontmatter: "17f8114202"
  _intro: "4eada4495d"
  whos-active-right-now: "76dd3a750e"
  letting-sessions-hand-work-to-each-other: "a40bd9d029"
  what-you-can-do-about-it: "f76bdfd1dc"
---

La tua memoria non è solo un posto dove si salvano le cose: le sessioni di AI collegate
possono anche vedersi a vicenda e passarsi il lavoro, mentre tu puoi guardare,
intervenire o fermare tutto in qualsiasi momento. Questa pagina tratta entrambe le
parti.

## Chi è attivo in questo momento {#whos-active-right-now}

La scheda **App di AI › Sessioni attive** della dashboard elenca ogni sessione di AI che
si è fatta viva, con le colonne **Sessione**, **Sta lavorando a** (il compito che la
sessione ha comunicato), **App**, **Ultima attività** e **Stato**. Una sessione rimasta
in silenzio per un po' compare come **Ferma**, invece di sembrare attiva per sempre.

![Le sessioni attive delle app di AI: tre sessioni con ciò a cui lavora ciascuna e, sotto, i messaggi tra loro](./images/agents-sessions.webp)

## Lasciare che le sessioni si passino il lavoro {#letting-sessions-hand-work-to-each-other}

Una sessione può cercarne un'altra attiva che corrisponda a ciò che le serve ("un
assistente che sta già lavorando alla release" invece di un nome che le è stato detto in
anticipo) e mandarle un breve messaggio: una domanda, un aggiornamento sullo stato, un
vero e proprio passaggio di consegne. I contenuti lunghi non viaggiano mai dentro il
messaggio: il messaggio indica invece dove si trovano già i dettagli nella tua memoria,
così la sessione che lo riceve legge tutto dall'unico posto in cui è conservato, e non
da una copia che può diventare vecchia. Un messaggio viene conservato per 24
ore (chi lo invia può chiedere fino a sette giorni) e poi viene cancellato,
letto o no.

Una sessione di Claude Code avviata con il plugin del canale di palaia (vedi
[Telegram](/telegram/#talk-to-a-claude-code-session)) riceve un messaggio del genere nel
momento in cui arriva, senza doverlo controllare, e Claude può rispondere subito lì.

Vedi questo traffico nella stessa scheda Sessioni attive, in **Messaggi**, una riga per
messaggio (mittente, destinatario, oggetto), prima il titolo e poi il testo completo
quando apri la riga. È una vista riservata all'amministratore; le sessioni stesse non
vedono la cronologia completa delle altre, ma solo ciò che era indirizzato proprio a
loro.

## Cosa puoi fare {#what-you-can-do-about-it}

Tre comandi, sempre disponibili dalla stessa schermata:

- **Termina la conversazione** (prima apri un messaggio): i messaggi di quella
  conversazione che nessuno ha ancora letto vengono cancellati e non saranno consegnati.
  Non blocca la conversazione: un messaggio inviato dopo passa comunque.
- **Rimuovi** (il pulsante a forma di cestino) una sessione dall'elenco. Il suo ID smette di funzionare: non può più
  farsi viva né leggere ciò che le è stato inviato. Se è ancora in corso, può
  registrarsi di nuovo e allora compare con un nuovo ID. Rimuoverla non toglie
  alcun accesso: per farlo, revoca la chiave di accesso o l'accesso dell'app in **App di
  AI** (**Revoca l'accesso**).
- **Invia un messaggio** tu stesso, come amministratore, a una sessione (il suo ID
  dall'elenco) o a tutte le sessioni (`*`): lo stesso breve messaggio che manderebbe una
  sessione, compilato tramite un modulo invece che scritto come comandi. Un
  messaggio a tutte le sessioni viene rifiutato se a riceverlo sarebbero più di 20.

Anche un'app a cui hai permesso di [gestire palaia](/manage-palaia/) può fare queste
tre cose per te. La stessa vista è inoltre disponibile dentro un client di chat che la
supporta: mostra le sessioni e i titoli dei messaggi, e da lì una sessione può inviare
un messaggio. Terminare una conversazione o rimuovere una sessione lì non si può: ti
rimanda alla dashboard.
