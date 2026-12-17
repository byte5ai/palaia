---
title: "Synology (senza terminale)"
description: "Fai girare palaia su un NAS Synology con Container Manager: incolli un file e non digiti nulla in una riga di comando."
translated_from:
  _frontmatter: "a9e6ed25ca"
  _intro: "f2a897d362"
  what-you-need: "865352a4f8"
  open-container-manager-and-start-a-new-project: "678b053d92"
  paste-the-compose-file: "dbd763699a"
  about-that-shared-folder-and-where-your-memory-actually-lives: "d46fbd9341"
  start-it: "e6fa4eb7d6"
  open-the-hub: "554b56bd1f"
  later-updating: "652a9466a4"
---

L'app Container Manager di Synology fa girare la stessa immagine container che usano tutte le altre pagine di installazione di questo sito: ci arrivi solo incollando un file in un modulo invece di eseguire un comando. Niente di quello che segue richiede la riga di comando del NAS.

## Cosa ti serve {#what-you-need}

- Un NAS Synology con DSM 7.2 o successivo, con **Container Manager** installato (Package Center → cerca "Container Manager" → Install, se non c'è ancora).
- Qualche minuto e un browser aperto sull'interfaccia web del tuo NAS: la stessa che hai usato per installare Container Manager.

<!-- screenshot: Container Manager's own overview screen right after opening it, showing the left-hand navigation (Project, Container, Image, Registry) -->

## Apri Container Manager e crea un nuovo progetto {#open-container-manager-and-start-a-new-project}

1. Apri **Container Manager** dal menu principale di DSM.
2. Vai alla sezione **Project** nella barra di navigazione a sinistra.
3. Usa il pulsante che crea un nuovo progetto (nelle versioni attuali di Container Manager si chiama **Create**).
4. Dagli un nome: `palaia` va bene, e non deve corrispondere a nient'altro.
5. Scegli o crea la cartella condivisa in cui Container Manager deve tenere i file di questo progetto. Anche il nome della cartella non ha importanza: è solo il posto in cui Container Manager salva il file che incolli dopo, non quello in cui palaia tiene ciò che ci salvi dentro (ne parliamo più sotto).

## Incolla il file compose {#paste-the-compose-file}

Il passaggio successivo di Container Manager chiede come vuoi fornire la configurazione del progetto. Cerca l'opzione che ti permette di scrivere o incollare direttamente un file compose, invece di caricarne uno: a seconda della versione si chiama più o meno **Create docker-compose.yml**. Incolla lì il file qui sotto esattamente com'è, poi continua.

<!-- screenshot: the project-creation step with this page's compose file pasted into Container Manager's text box, before continuing to the next step -->

```yaml
%COMPOSE%
```

È lo stesso file che usa l'opzione Compose della pagina [Installalo](/install/): non è stato cambiato nulla per Synology, quindi resta corretto finché lo è quel file.

<!-- rc-channel-note -->
> **Release candidate:** finché `3.0.0` non è definitiva non esiste ancora un'immagine `stable`. Prima di incollare
> il file qui sopra, cambia la sua riga `image:` da `ghcr.io/byte5ai/palaia:stable` a
> `ghcr.io/byte5ai/palaia:beta`.

## Quella cartella condivisa, e dove vive davvero la tua memoria {#about-that-shared-folder-and-where-your-memory-actually-lives}

La cartella che hai scelto due passaggi fa contiene il file compose del progetto: non è lì che palaia tiene ciò che salvi. Quello vive nel volume `palaia_home` dichiarato in fondo al file incollato, che Docker gestisce da solo e conserva anche se elimini il progetto e lo ricrei più tardi. Non devi fare nulla al riguardo; lo diciamo solo perché, se un giorno elimini la cartella del progetto, non sembri che avrebbe dovuto eliminare anche la tua memoria: non lo fa.

## Avvialo {#start-it}

Prosegui oltre le eventuali schermate di configurazione rimaste (Container Manager può proporti di configurare anche un accesso web rapido: puoi saltarlo, non serve) e completa la creazione del progetto. Container Manager scarica l'immagine e avvia i suoi due container: `palaia`, l'hub, e `palaia-addons`, il supervisore dei componenti aggiuntivi, che fa girare i componenti aggiuntivi che installi. Lo stato del progetto mostra **Running** quando entrambi sono attivi.

<!-- screenshot: the finished project showing status Running, with its two containers (palaia, palaia-addons) listed -->

Se non arriva a **Running**, apri il log del container direttamente da Container Manager, invece che da un terminale: sezione **Container**, seleziona `palaia`, poi la sua scheda **Log** (o **Details**). Lì compaiono i messaggi di avvio dell'hub.

## Apri l'hub {#open-the-hub}

Sei appena arrivato a Container Manager con l'indirizzo del tuo NAS in un browser: lo stesso indirizzo, con `:8420` al posto della porta di DSM, raggiunge palaia:

```text
http://<your-NAS-address>:8420
```

Il file compose fa girare il container sulla rete del NAS, quindi si annuncia anche per nome: `http://palaia.local:8420` lo apre anche dagli altri tuoi dispositivi, come per ogni altra installazione Linux. Se quel nome funziona dipende da come lo gestisce la tua rete: alcuni router non lo lasciano passare tra reti separate, il limite che descrive [Installalo](/install/#finding-it-on-your-network-palaialocal). In ogni caso, l'indirizzo qui sopra funziona sempre.

Da lì prende il via una breve configurazione guidata: vedi [Avvia palaia](/onboarding/) per come si presenta, oppure [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa una volta finita.

## In seguito: aggiornare {#later-updating}

Ricostruire il progetto non scarica nulla: riusa l'immagine che il NAS ha già. Scarica prima la nuova versione, poi ricostruisci e avvia il progetto con quella:

1. Nella sezione **Image** di Container Manager, seleziona `ghcr.io/byte5ai/palaia`, clicca su **Action** → **Update** (oppure **Update available** nella sua colonna Tag) e conferma.
2. Nella sezione **Project**, seleziona il progetto palaia e clicca su **Action** → **Build**. Sostituisce i container con altri sulla nuova versione.
3. Poi **Action** → **Start**.

La tua memoria non viene toccata: vive nel volume separato `palaia_home`, non nei container né nella cartella del progetto.

Qualcosa che qui non trovi? [Risoluzione dei problemi e FAQ](/troubleshooting/) copre i problemi che le persone incontrano davvero, oppure c'è l'[issue tracker](https://github.com/byte5ai/palaia) del progetto per qualsiasi cosa nuova.

<!--
Owner verification checklist (for whoever owns a real Synology device — not part of the guide above):
- [ ] Walk through every numbered step on an actual Synology NAS running Container Manager, and fix any
      step whose wording no longer matches what's on screen.
- [ ] Confirm the compose block above still pastes cleanly into Container Manager's project editor with
      no manual edits needed.
- [ ] Replace each screenshot marker above (the "screenshot: ..." comments) with a real image,
      following SHOTLIST.md's instructions, then delete that marker's row from SHOTLIST.md.
- [ ] Once every marker above is replaced, delete this comment block too.
-->
