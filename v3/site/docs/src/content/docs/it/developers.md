---
title: Per sviluppatori
description: Il formato dei file, il protocollo di connessione e l'SDK per creare un tuo strumento, cioè i dettagli tecnici che il resto di questa guida tralascia.
translated_from:
  _frontmatter: "61536d2d7d"
  _intro: "da442d95c5"
  the-memorys-file-format: "9b6a2b522c"
  the-connection-protocol: "6304184cfc"
  building-an-add-on: "6dfe84fe57"
  automating-and-reacting-to-activity: "6796d0fde8"
  coming-from-the-previous-version: "688320bcfd"
  running-the-server-yourself: "5a5ded3de3"
---

Il resto di questo sito è scritto apposta per chi usa palaia; questa pagina è
l'eccezione, per chi ci costruisce sopra, lo estende o è semplicemente curioso di cosa
succede davvero sotto le spiegazioni in parole semplici delle altre pagine.

## Il formato dei file della memoria {#the-memorys-file-format}

Quella che questa guida chiama memoria, la documentazione tecnica la chiama `vault`:
una cartella di file Markdown con un piccolo blocco YAML in cima a ciascuno, note che si
collegano l'una all'altra per nome con `[[Note name]]`, e il tutto versionato con `git`.
Il formato completo e normativo (ogni campo, ogni regola che rende valido un file) si
trova nel repository:

- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs): il formato è
  specificato per intero nel file `vault-format.md` che trovi lì.
- [`v3/decisions/`](https://github.com/byte5ai/palaia/tree/main/v3/decisions):
  le decisioni documentate che ci stanno dietro, compreso il perché è una
  realizzazione clean-room e non deriva dal codice di un progetto esistente.

Siccome sono solo file, puoi leggere una memoria, scriverci script sopra o metterla
sotto controllo di versione con strumenti comuni: niente di tutto questo richiede che il
codice di palaia sia in esecuzione.

## Il protocollo di connessione {#the-connection-protocol}

Ogni strumento di AI in [Collega la tua AI](/connect/) parla con palaia tramite `MCP`
(il Model Context Protocol), uno standard aperto e indipendente dai produttori che
stabilisce come uno strumento di AI trova e chiama altri strumenti, non qualcosa di
specifico di palaia. Qualsiasi cosa lo parli può collegarsi, compreso uno strumento che
scrivi tu; vedi [Un'altra app di AI](/connect/clients/generic/) per i dettagli
essenziali di connessione che servono a un nuovo client.

L'accesso per gli strumenti che si collegano da fuori dalla tua rete segue il flusso
standard `OAuth 2.1`: anche qui non è un'invenzione di palaia, quindi qualsiasi libreria
client che lo parla già funziona senza codice specifico per palaia.

Alcuni dettagli in cui si imbatte chi scrive un client:

- Il modo principale di accedere è un ID client che è l'indirizzo `https://` del
  documento di metadati pubblicato dal client stesso, come fanno Claude, Claude Code e
  ChatGPT. La registrazione dinamica dei client funziona ancora, mantenuta per i client
  più vecchi.
- Ogni client che accede in questo modo è un client pubblico, con `PKCE` e senza segreti
  o chiavi propri. Un documento di metadati che elenca
  `token_endpoint_auth_methods_supported` deve includervi `none` (senza quell'elenco,
  non deve indicare un altro `token_endpoint_auth_method`); una richiesta di accesso
  che invia comunque un segreto riceve `invalid_client`.
- L'unica eccezione è un client macchina che chi gestisce il server configura con
  `palaia oauth machine-client --name <name> --profile <tool set>` (per esempio
  `default` per `/mcp/default`): riceve un segreto e accede con il grant
  `client_credentials`, legato a quell'unica connessione, senza che una persona faccia
  l'accesso.
- palaia emette e accetta un `refresh_token` solo per un client la cui registrazione
  include quel grant, oppure non indica alcun `grant_types`. Senza, il client rifà
  l'accesso quando scade il suo access token (dopo 15 minuti per impostazione
  predefinita).
- I dettagli di accesso per un indirizzo di connessione sono pubblicati in
  `/.well-known/oauth-protected-resource/mcp/<tool set>`, e ogni indirizzo di connessione
  risponde con o senza la barra finale.

## Creare un componente aggiuntivo {#building-an-add-on}

Gli strumenti del catalogo sono costruiti su un piccolo SDK installabile a parte: non
dipende dal codice dell'hub, quindi resta utilizzabile anche se non fai girare affatto
il server di palaia. Copre ciò che uno strumento dichiara di sé (cosa gli serve da un
utente, cosa ha il permesso di toccare) e i controlli che una voce deve superare per
essere pubblicata, compreso lo stesso controllo sul linguaggio semplice che tutto questo
sito è scritto per superare.

- [`v3/sdk/`](https://github.com/byte5ai/palaia/tree/main/v3/sdk): l'SDK vero e proprio,
  il pacchetto `palaia-addon-sdk` con il suo comando `palaia-addon`. Non è ancora
  pubblicato; finché non lo sarà, eseguilo da una copia del repository con
  `uv run --project v3/sdk palaia-addon --help`.
- [`v3/docs/addon-submission.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/addon-submission.md):
  il processo di pubblicazione dall'inizio alla fine.

## Automatizzare e reagire all'attività {#automating-and-reacting-to-activity}

Tutto ciò che succede in un hub (una nota salvata, una proposta creata, una sessione che
si collega) viene pubblicato come evento a cui uno script o un'automazione possono
reagire, compresi i messaggi in uscita verso un altro sistema. La forma degli eventi e
l'insieme sicuro di condizioni che un'automazione può esprimere (mai un linguaggio di
scripting generico: è un limite voluto) sono documentati in
[`v3/docs/events.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).

## Se arrivi dalla versione precedente {#coming-from-the-previous-version}

La versione prima di questa è dismessa: non riceve nuove funzioni, e solo una
correzione critica (sicurezza, perdita di dati, una release rotta) può ancora arrivare
sul suo ramo separato. Se sei uno dei suoi utenti, parti invece dalla [guida alla
migrazione](https://github.com/byte5ai/palaia/blob/main/v3/docs/migrate-from-v2.md):
spiega cosa viene portato, cosa cambia e cosa questa versione non fa ancora.

## Far girare il server da te {#running-the-server-yourself}

L'hub stesso, il programma *di cui* tutto questo sito è la documentazione, è open
source. La sua documentazione tecnica, le note sull'architettura e l'intero insieme di
specifiche con cui è stato costruito si trovano nella cartella `v3/` del repository:

- [`v3/MASTERPLAN.md`](https://github.com/byte5ai/palaia/blob/main/v3/MASTERPLAN.md):
  cos'è e perché è costruito così.
- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs): il riferimento di
  ogni sottosistema.
- [`v3/specs/`](https://github.com/byte5ai/palaia/tree/main/v3/specs): i pacchetti di
  lavoro, se vuoi la storia completa di una decisione e non solo il suo risultato.
