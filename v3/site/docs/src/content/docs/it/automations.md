---
title: Automazioni
description: "Quando succede questo, fai quello: piccole regole che reagiscono a ciò che accade nella tua memoria, senza scrivere nulla."
---

Un'automazione è una semplice regola "quando succede questo, allora fai quello", che
imposti da un modulo nella dashboard: niente qui richiede di scrivere codice.

## Com'è fatta una regola {#the-shape-of-a-rule}

Ogni automazione ha le stesse tre parti:

1. **Quando**: qualcosa che è successo. Una nota viene creata, modificata o catturata,
   palaia ha bisogno di una tua revisione, palaia finisce di sistemare le note, viene
   trovato un problema, un'app di AI si collega per la prima volta, oppure qualsiasi
   cosa.
2. **Solo quando**: una condizione facoltativa che restringe il campo, così la regola
   scatta solo nei casi che ti interessano davvero. Controlla che cosa è successo, da
   dove è arrivato, la memoria in cui è successo o un dettaglio dell'evento: per esempio
   "solo per la memoria `work`".
3. **Allora**: una di tre azioni: **Mandami una notifica** (mostrata nella dashboard),
   **Salva una nota in una memoria** oppure **Salva un valore nel blocco appunti**. Per
   mandare qualcosa a un altro sistema fuori da palaia, usa invece un
   [webhook](#webhooks).

<!-- screenshot: the automations editor, three cards (when / if / then)
     stacked in a rule -->

## Qualche regola da cui partire {#a-few-to-start-from}

Quando l'elenco è vuoto, la schermata delle automazioni offre una manciata di regole già
pronte, per esempio "Avvisami quando palaia ha bisogno di una revisione". Se ne scegli
una, l'editor si compila con la regola già costruita; non parte nulla finché non l'hai
controllata e salvata tu.

## Provare una regola prima che sia attiva {#trying-a-rule-before-its-live}

Ogni regola ha un pulsante **Prova** che la esegue una volta, subito. La prova non manda
dati di un evento reale: una regola con una condizione di solito mostra quindi che la
condizione non è stata soddisfatta, e non fa nulla. Una regola senza condizione esegue
davvero la sua azione (manda la notifica, salva la nota o imposta il valore), quindi
controlla cosa fa la parte "allora" prima di provarla. Ogni volta che una regola scatta,
dal vivo o come prova, viene registrata insieme all'esito, così vedi a colpo d'occhio se
una regola impostata tempo fa sta ancora facendo qualcosa.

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
| `client.connected` | un'app di AI si collega per la prima volta |

L'elenco completo, con ciò che porta ogni evento, è nel
[riferimento degli eventi](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
