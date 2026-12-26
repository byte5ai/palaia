---
title: Fai gestire palaia alla tua AI
description: Permetti a un'app di AI di cambiare le impostazioni di palaia e avviarne le azioni (installare un aggiornamento, fare un backup, collegare uno strumento) chiedendoglielo a parole tue.
translated_from:
  _frontmatter: "efa4438dc7"
  _intro: "c33f3a1878"
  what-an-allowed-app-can-do: "dc4eb3b73b"
  only-you-in-the-dashboard: "6a3d150b4e"
  it-says-what-happens-before-it-happens: "eba15001f8"
  allow-an-app: "91a1924814"
  see-what-it-did: "e75c4d2650"
  take-it-back: "b2316ed4ad"
  things-to-know: "8f36bd09c7"
---

palaia collega le tue app di AI alla tua memoria e ai tuoi strumenti. Può anche
lasciare che una di queste app gestisca palaia stesso: dici a Claude "installa
l'aggiornamento di palaia" oppure "passa palaia alle versioni di prova", e lui lo fa,
tramite la stessa connessione che usa già.

È disattivato per ogni app finché non lo attivi per quell'app.

## Cosa può fare un'app autorizzata {#what-an-allowed-app-can-do}

Quasi tutto ciò che la dashboard può cambiare o avviare (ciò che resta a te è elencato
[più sotto](#only-you-in-the-dashboard)):

- **Stato e aggiornamenti**: come sta palaia, cercare un aggiornamento, installarlo,
  scegliere tra solo le versioni ufficiali o anche quelle di prova. L'installazione
  funziona dove la dashboard ha il pulsante **Aggiorna ora**. Dove non c'è, l'app ti dà
  invece l'unico comando che installa l'aggiornamento, lo stesso che mostra
  Impostazioni › Aggiornamenti (vedi [In seguito: aggiornare](/install/#later-updating)).
- **Impostazioni**: leggere e cambiare ogni impostazione in **Impostazioni ›
  Accesso e login**, **Impostazioni › Percorso di rete** e **Impostazioni ›
  Aggiornamenti**, e riavviare palaia.
- **Backup**: elencare le destinazioni di backup, farne partire uno subito, e
  configurare, avviare o fermare **Copia le note su Git** per una memoria.
- **Memorie**: crearne una, chiuderne una temporanea, copiare note in una
  permanente, decidere sulle proposte di revisione, importare note,
  configurare, avviare e annullare il riordino.
- **Connessioni**: elencare le app collegate, creare una chiave di accesso, revocarne
  una, e concedere o ritirare proprio questo permesso a un'altra app.
- **Componenti aggiuntivi e strumenti**: installare, aggiornare, cambiare le
  impostazioni, attivare o disattivare e rimuovere componenti aggiuntivi,
  cambiare i set di strumenti, collegare server esterni, conservare segreti,
  cancellare i dati conservati di un componente aggiuntivo rimosso.
- **Strumenti di AI e modello**: installare uno strumento di AI sul tuo server, farlo
  accedere al tuo account (l'app ti dà il link e il codice), farlo uscire, e scegliere
  quale modello archivia e riordina le tue memorie. Vedi [Strumenti di AI sul tuo
  server](/ai-tools/).
- **Agenti e regole degli agenti**: creare [agenti di
  palaia](/palaia-agents/) e avviarli, e cambiare le [regole](/agent-rules/)
  che ricevono i tuoi agenti di programmazione.
- **Messaggi, Telegram, automazioni e webhook**: le stesse cose delle loro pagine nella
  dashboard.

Ciò che non può fare la dashboard non può farlo nemmeno un'app: tramite palaia non c'è
modo di raggiungere la riga di comando del server. Un backup si ripristina sul server,
come descritto in [Backup e ripristino](/backup-restore/).

## Solo tu, nella dashboard {#only-you-in-the-dashboard}

Alcune cose nessuna app può farle, nemmeno una autorizzata a gestire palaia. Le fai tu
nella dashboard:

- **La password dei backup**: impostarla, cambiarla o sostituirla.
- **Credenziali**: scrivere una chiave, dove può essere inviata, chi può usarla, le sue
  regole, sospenderla e cancellarla. Un'app può solo preparare una credenziale e darti il
  link al modulo in cui scrivi la chiave (vedi [Credenziali](/credentials/)).
- **Computer**: permettere a un computer di usare le tue credenziali quando lo chiede, e
  scollegarlo, in **Impostazioni › Dispositivi**.
- **Accedere a strumenti che chiedono il tuo account**: far accedere palaia, inserire un
  client che hai registrato e uscire, nella pagina **Componenti aggiuntivi** (vedi
  [Strumenti a cui accedi con il tuo account](/marketplace/#tools-you-sign-in-to)).
  Rimuovere uno strumento del genere o cambiarne l'indirizzo termina l'accesso, quindi
  anche questo spetta a te.
- **Rispondere a una richiesta di accesso**: la pagina in cui clicchi su **Consenti**
  quando un'app si collega con il tuo account palaia.

## Dice cosa succede prima che succeda {#it-says-what-happens-before-it-happens}

Alcune modifiche sono difficili da annullare o interrompono palaia per un
momento, per esempio: installare un aggiornamento, riavviare, cambiare chi
può raggiungere palaia, installare, aggiornare o rimuovere un componente
aggiuntivo o cambiarne le impostazioni, installare o far uscire uno
strumento di AI, passare a una chiave API a pagamento, chiudere una memoria,
importare note, fermare una copia su git, revocare una connessione,
cancellare un set di strumenti, un segreto, un'automazione o un webhook,
rimuovere un bot, una regola o un permesso di invio di Telegram, scollegare
un server esterno, cambiare o cancellare un agente di palaia, cambiare le
regole degli agenti, creare una chiave di accesso che può gestire palaia, o
permettere a un'altra app di gestirlo. Per queste l'app riceve prima una
descrizione semplice di cosa succederebbe ("Nothing was changed yet. This
would: …") e le viene chiesto di confermare con te. Solo quando chiama di
nuovo con il tuo consenso palaia lo fa.

Se una modifica taglierebbe fuori la connessione dell'app stessa (revocare la sua
chiave, ritirare il suo permesso, cancellare il set di strumenti che usa), la
descrizione lo dice. Puoi sempre annullarla dalla dashboard.

## Autorizzare un'app {#allow-an-app}

Scegli uno di tre posti:

- **Quando un'app accede con il tuo account palaia.** La pagina in cui clicchi su
  **Consenti** ha una casella a parte, *Lascia che questa app gestisca palaia:
  aggiornamenti, impostazioni, backup, connessioni*. Non viene mai spuntata al posto
  tuo, nemmeno quando l'app lo chiede.
- **Quando crei una chiave di accesso** in **App di AI**, apri **Altre opzioni** e
  spunta *Lascia che … gestisca palaia*.
- **In seguito**, in **App di AI › Gestisci palaia**: ogni app collegata è elencata con
  la sua ultima richiesta e **Consenti** o **Revoca**.

Per autorizzare un'app devi aver fatto l'accesso alla dashboard, in ogni modalità (per
ritirare il permesso no): su un palaia la cui dashboard non chiede l'accesso, attivalo
prima in **Impostazioni › Accesso e login**.

Consentilo solo a un'app di cui ti fidi come di te stesso. Un'app che ha fatto
l'accesso con il tuo account riceve il permesso al prossimo rinnovo del suo accesso,
entro 15 minuti.

## Vedere cosa ha fatto {#see-what-it-did}

**Impostazioni › Attività** elenca ogni chiamata: quale app, quale azione, con quali
valori e come è finita (fatta, chiesta prima, oppure non fatta). I segreti come le
chiavi API compaiono come `[hidden]`, e così anche le intestazioni aggiuntive e le
impostazioni d'ambiente di un server esterno che l'app collega, nel caso ci sia stata
messa una chiave; nessuna azione restituisce mai a un'app un segreto conservato. All'app
viene detto di tenere quelle chiavi nell'archivio dei segreti di palaia.

## Ritirare il permesso {#take-it-back}

In **App di AI › Gestisci palaia**, clicca su **Revoca**. Vale già dalla chiamata
successiva dell'app. Anche revocare la chiave di accesso dell'app, o farla uscire, pone
fine al permesso.

## Cose da sapere {#things-to-know}

- **Via internet.** In modalità Cloud e Pubblico un'app si collega a palaia da dovunque
  giri. Un'app a cui hai permesso di gestire palaia può farlo anche da lì, quindi
  consentilo solo ad app il cui account proteggi bene.
- **I backup richiedono l'accesso alla dashboard.** Un backup contiene ogni chiave che
  palaia conserva. Su un palaia la cui dashboard non chiede l'accesso, le destinazioni di
  backup vengono rifiutate, sia alla dashboard sia alle app. Attiva prima l'accesso in
  **Impostazioni › Accesso e login**.
- **Cambiare una memoria o un set di strumenti ricollega le app.** Creare una memoria o
  cambiare un set di strumenti riavvia quel set di strumenti, quindi le app collegate a
  esso, compresa quella che l'ha chiesto, si ricollegano subito dopo.
- **Per i più curiosi dal lato tecnico**, il permesso è lo scope `hub:admin`, e ogni
  chiamata viene pubblicata anche come evento `admin.action`.
