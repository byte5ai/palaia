---
title: Agenti e messaggi
description: Guarda quali sessioni di AI sono attive in questo momento e lascia che si passino il lavoro tramite la tua memoria.
translated_from:
  _frontmatter: "17f8114202"
  _intro: "4eada4495d"
  whos-active-right-now: "bc5a2baf6e"
  letting-sessions-hand-work-to-each-other: "4b2c3be93c"
  what-you-can-do-about-it: "b698fd6ec8"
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

<!-- screenshot: AI apps › Live sessions, live directory on the left, message
     flows on the right -->

## Lasciare che le sessioni si passino il lavoro {#letting-sessions-hand-work-to-each-other}

Una sessione può cercarne un'altra attiva che corrisponda a ciò che le serve ("un
assistente che sta già lavorando alla release" invece di un nome che le è stato detto in
anticipo) e mandarle un breve messaggio: una domanda, un aggiornamento sullo stato, un
vero e proprio passaggio di consegne. I contenuti lunghi non viaggiano mai dentro il
messaggio: il messaggio indica invece dove si trovano già i dettagli nella tua memoria,
così la sessione che lo riceve legge tutto dall'unico posto in cui è conservato, e non
da una copia che può diventare vecchia.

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
- **Rimuovi** una sessione dall'elenco. Serve solo a fare ordine nell'elenco: se la
  sessione è ancora in corso, ricompare alla prossima volta che si fa viva. Non toglie
  alcun accesso: per farlo, revoca la chiave di accesso o l'accesso dell'app in **App di
  AI** (**Revoca l'accesso**).
- **Invia un messaggio** tu stesso, come amministratore, a una sessione (il suo ID
  dall'elenco) o a tutte le sessioni (`*`): lo stesso breve messaggio che manderebbe una
  sessione, compilato tramite un modulo invece che scritto come comandi.

Questi tre restano apposta solo nella dashboard: sono il tipo di azione che deve sempre
passare da una schermata per raggiungere la quale hai dovuto accedere, mai solo da un
messaggio in chat. Una versione in sola lettura della stessa vista è disponibile anche
dentro un client di chat che la supporta, per dare un'occhiata a cosa succede senza
passare alla dashboard; tutto ciò che cambia qualcosa deve comunque avvenire dalla
dashboard stessa.
