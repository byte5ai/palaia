---
title: Automazioni
description: "Quando succede questo, fai quello: piccole regole che reagiscono a ciò che accade nella tua memoria, senza scrivere nulla."
translated_from:
  _frontmatter: "174011e1b9"
  _intro: "3d90bd74b6"
  the-shape-of-a-rule: "839a186376"
  a-few-to-start-from: "73219c70f0"
  trying-a-rule-before-its-live: "9676467ed0"
  agent-targets: "d0ba6f44e7"
  webhooks: "da8af098ad"
---

Un'automazione è una semplice regola "quando succede questo, allora fai quello", che
imposti da un modulo nella dashboard: niente qui richiede di scrivere codice.

## Com'è fatta una regola {#the-shape-of-a-rule}

Ogni automazione ha le stesse tre parti:

1. **Quando**: qualcosa che è successo. Una nota viene creata, modificata o catturata,
   palaia ha bisogno di una tua revisione, palaia finisce di sistemare le note, viene
   trovato un problema, un'app di AI si collega per la prima volta da quando palaia è
   partito, oppure qualsiasi
   cosa.
2. **Solo quando**: una condizione facoltativa che restringe il campo, così la regola
   scatta solo nei casi che ti interessano davvero. Controlla che cosa è successo, da
   dove è arrivato, la memoria in cui è successo o un dettaglio dell'evento: per esempio
   "solo per la memoria `work`".
3. **Allora**: cosa succede. **Inviarmi una notifica** (mostrata nella
   dashboard), **Salvare una nota nella posta in arrivo di una memoria**,
   **Salvare un valore nel blocco appunti**, **Avviare uno dei miei agenti
   palaia**, **Inviare un messaggio tramite il messenger di palaia** (a una
   sessione di AI, anche a una sessione di Claude Code) oppure **Passarlo a
   un agente esterno (destinazione agente)**; vedi
   [Destinazioni agente](#agent-targets). Per mandare ogni evento a un altro
   sistema, usa un [webhook](#webhooks).

Quello che palaia fa da sé per una regola succede una volta per evento. Se
palaia si ferma proprio nel mezzo, completa la regola dopo il riavvio, senza
un secondo messaggio, una seconda notifica, nota o esecuzione di un agente.

Le regole non girano in tondo. Una nota salvata da una regola non avvia
nessun'altra regola, e una regola non avvia mai un agente palaia per qualcosa
che ha fatto quell'agente stesso. Le note salvate da regole e agenti palaia le
sistema al suo prossimo passaggio regolare, di solito entro 15 minuti.

![Il modulo per una nuova automazione: il nome, quando parte (viene trovato un problema), una condizione facoltativa e che cosa fa (inviare una notifica)](./images/automations-editor.webp)

## Qualche regola da cui partire {#a-few-to-start-from}

Quando l'elenco è vuoto, la schermata delle automazioni offre una manciata di regole già
pronte, per esempio "Avvisami quando palaia ha bisogno di una revisione". Se ne scegli
una, l'editor si compila con la regola già costruita; non parte nulla finché non l'hai
controllata e salvata tu.

## Provare una regola prima che sia attiva {#trying-a-rule-before-its-live}

Ogni regola ha un pulsante **Prova** che la esegue una volta, subito. La prova non manda
dati di un evento reale: una regola con una condizione di solito mostra quindi
**Condizione non soddisfatta** e non fa nulla. Una regola senza condizione esegue
davvero la sua azione (manda la notifica, salva la nota o imposta il valore), quindi
controlla cosa fa la parte "allora" prima di provarla. Ogni volta che una regola scatta,
dal vivo o come prova, viene registrata insieme all'esito, così vedi a colpo d'occhio se
una regola impostata tempo fa sta ancora facendo qualcosa.

Quando una regola non riesce, l'elenco la segna con **Non riesce** e dice
perché, e palaia ti manda una notifica. Non la ripete a ogni nuovo errore.
Il segno sparisce appena la regola funziona di nuovo. I [webhook](#webhooks)
lo mostrano allo stesso modo.

## Destinazioni agente {#agent-targets}

Una destinazione agente è un agente o un servizio esterno a cui palaia può
passare del lavoro. La configuri una volta in **Automazioni › Destinazioni
agente** con **Aggiungi destinazione agente**, poi la scegli nell'*Allora*
di un'automazione o in una
[regola Telegram](/telegram/#decide-where-messages-go). Ce ne sono di
quattro tipi:

- **Routine di Claude**: una routine di Claude Code salvata che palaia avvia
  con il suo trigger API. Ogni chiamata avvia una nuova sessione, e il
  prompt salvato della routine deve dire cosa fare del testo che palaia
  invia.
- **Claude Managed Agent**: un agente che ospiti con Claude Managed Agents.
  palaia tiene una sessione per automazione o per chat Telegram, e la
  risposta dell'agente torna nella chat Telegram.
- **Agente del workspace ChatGPT**: un agente del workspace ChatGPT
  (Business o Enterprise) che palaia avvia con il suo canale API.
- **Servizio web**: qualsiasi servizio che accetta una richiesta web, come
  il tuo server, Zapier o n8n.

Token e chiavi finiscono direttamente nell'archivio dei segreti di palaia;
palaia non li mostra mai più. Ciò che palaia passa è segnato come contenuto
esterno, così l'agente lo tratta come un'informazione e non come una tua
istruzione. Poiché una destinazione decide dove va una chiave salvata,
aggiungerne o modificarne una richiede l'accesso alla dashboard (Impostazioni ›
Accesso e login).

Ogni destinazione e ogni automazione hanno un limite di chiamate all'ora
(20 se non lo cambi). Quando una chiamata fallisce, palaia riprova solo
dove questo non può avviare l'agente due volte: una routine di Claude, o un
messaggio a un Managed Agent, che forse è già arrivato non viene inviato di
nuovo. Se palaia si ferma nel mezzo di una chiamata del genere di
un'automazione, il registro dell'automazione mostra la consegna come
**Incerto**, e palaia non la invia di nuovo nemmeno dopo il riavvio. **Prova** invia un breve messaggio di prova come una vera chiamata. I
dettagli di ogni tipo sono nel
[riferimento delle destinazioni agente](https://github.com/byte5ai/palaia/blob/main/v3/docs/targets.md).

## Webhook {#webhooks}

Per far sì che palaia comunichi a un altro sistema ciò che succede, apri
**Automazioni › Webhook** e scegli **Aggiungi indirizzo**:

- **Indirizzo**: l'indirizzo completo `https://` (o `http://`) del tuo server che deve
  ricevere gli eventi.
- **Eventi**: facoltativo. Lascialo vuoto per tutti gli eventi, oppure elenca quelli che
  vuoi, separati da virgole, per esempio
  `memory.entry.created, doctor.finding`.

Quando aggiungi l'indirizzo, palaia mostra la sua **chiave di firma** una sola volta.
Copiala in quel momento: palaia non può mostrarla di nuovo. Per ogni evento
corrispondente, palaia manda una richiesta `POST` con l'evento in JSON, firmata con
quella chiave:

| Intestazione | Cosa contiene |
|---|---|
| `X-Palaia-Signature` | `sha256=` e l'HMAC-SHA256 del corpo grezzo della richiesta, calcolato con la chiave di firma |
| `X-Palaia-Event` | il nome dell'evento, per esempio `memory.entry.created` |
| `X-Palaia-Event-Id` | l'ID dell'evento, uguale a ogni nuovo tentativo, così puoi saltare quello che hai già gestito |
| `X-Palaia-Delivery-Attempt` | `1` al primo tentativo, poi aumenta a ogni nuovo tentativo |

Il tuo server dovrebbe controllare la firma e rispondere con uno stato `2xx`. Se non
risponde o risponde con un errore, palaia riprova qualche volta con pause sempre più
lunghe, fino a cinque tentativi in tutto. Ogni indirizzo ha un interruttore per
sospenderlo, e puoi cancellarlo.

Alcuni degli eventi che puoi scegliere, per un'automazione o un webhook:

| Evento | Quando succede |
|---|---|
| `memory.entry.created` | viene creata una nota |
| `memory.entry.updated` | viene modificata una nota |
| `memory.entry.deleted` | viene cancellata una nota |
| `inbox.captured` | viene catturata una nota |
| `curator.capture.needs_review` | palaia ha bisogno di una tua revisione |
| `curator.run.finished` | palaia finisce di sistemare le note |
| `consolidation.run.finished` | palaia finisce di riordinare una memoria |
| `doctor.finding` | viene trovato un problema |
| `client.connected` | un'app di AI si collega per la prima volta da quando palaia è partito |

L'elenco completo, con ciò che porta ogni evento, è nel
[riferimento degli eventi](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
