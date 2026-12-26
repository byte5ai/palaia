---
title: Credenziali
description: Inserisci una chiave API una volta sola in palaia. Da quel momento le tue app di AI e i tuoi script possono usarla, senza mai vederla.
translated_from:
  _frontmatter: "6af13c9c85"
  _intro: "ddc0846648"
  what-palaia-promises: "939386cbfd"
  what-it-cannot-prevent: "30bc521623"
  add-a-credential: "35bd7f79e2"
  use-it-from-an-ai-app: "0a82d257c4"
  use-it-from-your-scripts: "e93ae0261a"
  walkthrough-higgsfield: "22203fe476"
  when-a-request-is-refused: "6673019bae"
  behind-an-outbound-proxy: "c9c45d435d"
  the-palaia-command-on-your-computer: "1dd03c0523"
---

Gli agenti continuano a chiedere le stesse chiavi API, e una chiave non deve
stare in un file `.env` o in una chat. Con **Credenziali** inserisci una
chiave una volta sola, nella dashboard di palaia. Da quel momento ogni app di
AI e ogni computer che autorizzi può chiamare quel servizio. Nessuno di loro
ha mai la chiave: palaia la aggiunge a ogni richiesta in uscita. Per cambiare
la chiave, la sostituisci una volta nella dashboard, e cambia ovunque in un
colpo solo.

Qui si parla di chiamare l'API di un servizio con la tua chiave. Il
connettore che un servizio offre per le app di AI è un'altra cosa, con un
proprio accesso; per quello non ti serve questa pagina.

## Che cosa promette palaia {#what-palaia-promises}

- **La tua chiave non lascia mai palaia, se non verso il suo servizio.** Esce
  solo dentro una richiesta agli indirizzi esatti che hai inserito, su una
  connessione sicura. Nessuna risposta di palaia, nessun log, nessuna voce
  della cronologia e nessun messaggio di errore la contiene. Se il servizio
  rimanda indietro la chiave in una risposta, palaia la oscura.
- **Nessuno può usare una nuova chiave finché non scegli tu.** Scegli i
  computer e le connessioni delle app di AI che possono usare ciascuna.
- **Decidi tu per cosa può essere usata.** Le regole bloccano le richieste di
  cui i tuoi agenti non hanno mai bisogno, oppure ne consentono solo un certo
  numero al giorno. Puoi mettere in pausa una chiave in qualsiasi momento.
- **Vedi ogni uso.** La schermata Credenziali elenca chi ha usato quale
  chiave, per cosa, e che cosa è stato rifiutato; mai che cosa è stato
  inviato o ricevuto.
- **Un backup copiato non rivela nulla.** Prima della prima chiave, palaia ti
  chiede una password del backup, e da quel momento ogni backup viene cifrato
  con essa.

## Che cosa non può impedire {#what-it-cannot-prevent}

Un agente ingannato da un testo che legge, una pagina web o un documento, non
può tirare fuori la tua chiave da palaia. Ma può comunque **usarla**, entro
ciò che hai consentito. Per questo ci sono le regole e la cronologia: consenti
solo gli indirizzi e le richieste di cui l'agente ha bisogno, imposta un
limite giornaliero, e ogni tanto dai un'occhiata alla cronologia. Un computer
di cui non ti fidi più: disconnettilo in **Impostazioni › Dispositivi**, e
non potrà più usare niente.

## Aggiungere una credenziale {#add-a-credential}

1. Apri **Impostazioni › Credenziali** nella dashboard. Credenziali e
   dispositivi richiedono l'accesso alla dashboard, così nessun altro nella
   tua rete può decidere chi usa le tue chiavi: se è disattivato, la
   schermata ti propone di attivarlo. Se palaia ti chiede prima una password
   del backup, impostala in **Impostazioni › Backup** e torna qui.
2. Clicca su **Aggiungi una credenziale** e scegli il tipo:
   - **Token bearer** — la maggior parte dei servizi: la chiave viene inviata
     come `Authorization: Bearer …`.
   - **Chiave in un header** — il servizio indica il proprio header, per
     esempio `X-Api-Key`.
   - **Chiave nell'URL** — il servizio accetta la chiave solo come parametro
     nell'indirizzo, per esempio `?api_key=…`; inserisci il nome del
     parametro.
   - **API di Higgsfield** — l'ID chiave e il segreto della chiave di
     Higgsfield.
3. Dalle un nome (per esempio `github`), scrivi a cosa serve (le tue app di
   AI lo leggono) e indica dove può essere inviata: l'indirizzo esatto del
   servizio, per esempio `api.github.com`.
4. In **Variabili d'ambiente** inserisci il nome da cui il tuo programma
   legge la chiave, per esempio `GITHUB_TOKEN` (più nomi: separali con
   virgole). Serve solo ai programmi sui tuoi computer, e solo i nomi che
   inserisci qui ricevono un valore segnaposto; senza, `palaia run` non dà
   nulla da leggere al tuo programma. I nomi che servono a palaia stesso,
   come `PATH`, `HOME`, `SSL_CERT_FILE` o `HTTPS_PROXY`, vengono rifiutati.
   Il tipo Higgsfield ha i suoi nomi già inclusi e non mostra questo campo.
5. Incolla la chiave. Viene salvata cifrata e non viene più mostrata; per
   cambiarla, ne inserisci una nuova.
6. In **Chi può usarla** spunta i computer sotto **Dispositivi** e i
   [set di strumenti](/access/#tool-sets) sotto **Connessioni delle app di
   AI** che possono usarla.

Un'app di AI con il permesso di gestire palaia può preparare una credenziale
per te. Poi ti dà il link a questa schermata, dove la chiave la scrivi tu.
Nessuna app di AI può inserire, leggere o cambiare una chiave, né darsi
l'accesso da sola.

## Usarla da un'app di AI {#use-it-from-an-ai-app}

Nella credenziale, in **Chi può usarla › Connessioni delle app di AI**,
spunta il [set di strumenti](/access/#tool-sets) attraverso cui si collega
l'app di AI (la maggior parte delle app usa quello predefinito). Ogni app su
quel set di strumenti ha allora due strumenti in più: uno che elenca le
credenziali che può usare, e uno che chiama il servizio con una di esse.
Chiedi al tuo assistente di usarla, per esempio: "Usa la mia credenziale
`github` per elencare le mie issue aperte."

## Usarla dai tuoi script {#use-it-from-your-scripts}

I programmi sul tuo computer usano la chiave attraverso il piccolo comando
`palaia`.

1. Nella dashboard apri **Impostazioni › Dispositivi**. In **Aggiungi un
   dispositivo** copia la riga per il sistema del computer e incollala nel
   suo terminale. Installa `palaia` e fa accedere il computer; tu confermi
   nella dashboard dopo aver controllato che il codice corrisponda.
2. Concedi la credenziale a quel computer.
3. Avvia il tuo programma attraverso palaia:

   ```sh
   palaia run -- python make_video.py
   ```

Il tuo programma vede un valore segnaposto nelle variabili d'ambiente che
hai indicato per la credenziale (per esempio `GITHUB_TOKEN`, oppure `HF_KEY`
per Higgsfield), e le sue richieste al servizio passano da palaia, che ci
mette la chiave vera. Le richieste a qualsiasi altro indirizzo escono
direttamente, senza modifiche. Un programma che aggira palaia invia solo il
segnaposto, che il servizio rifiuta, quindi non trapela niente.

Fuori dalla rete di casa, questo funziona attraverso il tuo accesso cloud
(vedi [Set di strumenti e accesso](/access/)), una volta attivato.

## Esempio passo passo: Higgsfield {#walkthrough-higgsfield}

1. **Impostazioni › Credenziali › Aggiungi una credenziale**, tipo **API di
   Higgsfield**. L'indirizzo `api.higgsfield.ai` è già compilato; tieni il
   nome `higgsfield-api`.
2. Incolla il tuo **ID chiave** e il tuo **Segreto della chiave** dalle
   impostazioni API di Higgsfield.
3. Spunta il computer su cui crei i video e, se vuoi, il set di strumenti
   attraverso cui si collega la tua app di AI.
4. Facoltativo: aggiungi una regola **POST a /** con un limite giornaliero,
   così uno script fuori controllo non può consumare i tuoi crediti.
5. Sul computer: `palaia run -- python make_video.py`. Le librerie Python e
   JavaScript di Higgsfield trovano da sole i valori segnaposto in `HF_KEY`,
   `HF_CREDENTIALS`, `HF_API_KEY` e `HF_API_SECRET`; nel tuo script non
   cambi niente.

## Quando una richiesta viene rifiutata {#when-a-request-is-refused}

Il tuo programma o la tua app di AI riceve una breve risposta
che dice il perché, e la schermata Credenziali la mostra nella cronologia:

| Risposta | Che cosa fare |
|---|---|
| not allowed for this caller | Spunta il computer o l'app di AI in **Chi può usarla** |
| not an address it may be sent to | Aggiungi l'indirizzo, o il percorso, in **Dove va** |
| the address is on a private network | Il nome del servizio punta dentro una rete privata (una rete di casa o dell'ufficio, una VPN o una tailnet). Se è un servizio che gestisci tu, attiva **Il servizio gira sulla mia rete** in **Dove va** |
| could not be reached through the hub's outbound proxy | Il tuo palaia raggiunge internet attraverso un proxy, e il proxy ha rifiutato la connessione. Vedi [Dietro un proxy in uscita](#behind-an-outbound-proxy) |
| blocked by a rule / today's limit is used up | Cambia la regola, oppure aspetta domani |
| paused | Disattiva **In pausa** |
| no value entered yet | Incolla la chiave |
| the device is not signed in | Esegui `palaia signin` su quel computer |

## Dietro un proxy in uscita {#behind-an-outbound-proxy}

Se il tuo palaia raggiunge internet solo attraverso un proxy (il percorso
**Proxy** in [Impostazioni › Percorso di rete](/network-route/), o
l'impostazione `HTTPS_PROXY`, comune nelle reti aziendali), le chiavi
vanno comunque solo a indirizzi fuori dalle tue reti private. palaia cerca
da sé dove punta il nome del servizio, controlla quell'indirizzo e chiede
al proxy di collegarsi esattamente a quell'indirizzo, non al nome.
Altrimenti il proxy cercherebbe il nome per conto suo e potrebbe finire
dentro la tua rete. Una chiave per cui hai attivato **Il servizio gira
sulla mia rete** viene inviata per nome, perché non c'è un indirizzo a cui
vincolare il proxy.

Per questo palaia deve poter risolvere il nome del servizio. Un proxy che
consente solo connessioni a nomi che conosce rifiuta una connessione a un
indirizzo nudo. La richiesta allora fallisce con "could not be reached
through the hub's outbound proxy", e la chiave non va da nessun'altra
parte. Sul proxy, consenti le connessioni agli indirizzi del servizio. Un proxy SOCKS indicato in `HTTPS_PROXY` non può trasportare chiavi: usa lì un
proxy HTTP o HTTPS, oppure inserisci il proxy SOCKS in **Impostazioni ›
Percorso di rete**.

## Il comando `palaia` sul tuo computer {#the-palaia-command-on-your-computer}

La riga di **Impostazioni › Dispositivi** scarica il comando `palaia` della
stessa versione del tuo palaia, controlla che sia il file pubblicato e lo
installa in `~/.local/bin` (Mac e Linux) o nella cartella `Programs\palaia`
del tuo utente (Windows). Poi fa accedere il computer. Dopo di che:

| Comando | Che cosa fa |
|---|---|
| `palaia run -- <command>` | Avvia un programma che può usare le credenziali concesse a questo computer |
| `palaia status` | Mostra il tuo palaia, questo computer e le credenziali che può usare, mai i loro valori |
| `palaia signin --hub <address>` | Fa accedere di nuovo il computer, per esempio dopo che è stato disconnesso; `<address>` è quello a cui apri la dashboard |
| `palaia signout` | Disconnette il computer e rimuove la sua chiave. Se palaia non riesce a raggiungere il tuo hub o a leggere la chiave, non cambia niente e te lo dice; rimuovi il computer in **Impostazioni › Dispositivi**, poi esegui `palaia signout --local` |
| `palaia version` | Mostra la versione |

La chiave del computer stesso, che dimostra a palaia che è proprio questo
computer, è conservata nel portachiavi del sistema dove ce n'è uno (il
Portachiavi di macOS, la Gestione credenziali di Windows, o un keyring
sbloccato su un desktop Linux), altrimenti in un file che solo il tuo utente
può leggere.

Due tipi di programma non possono usare le credenziali tramite `palaia run`:
i programmi compilati con Go precedente alla 1.27 su Mac o su Windows, e
`curl -q`. Le loro richieste falliscono, e la chiave vera non viene mai
inviata.
