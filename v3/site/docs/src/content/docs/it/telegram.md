---
title: Telegram
description: Parla con i tuoi strumenti di AI tramite i tuoi bot Telegram, con l'hub che decide dove va ogni messaggio e chi può rispondere.
translated_from:
  _frontmatter: "2bd0f2f21a"
  _intro: "71f71222b1"
  what-happens-to-a-message: "2d063e1c2a"
  set-up-a-bot: "acc1d1d922"
  decide-where-messages-go: "d84cc5a2ba"
  let-an-ai-tool-answer: "ae2d870948"
  keep-an-eye-on-it: "077f549091"
  talk-to-a-claude-code-session: "3aeb0644f4"
---

palaia può gestire i tuoi bot Telegram. Un messaggio che qualcuno manda a uno di essi
arriva nel posto giusto sul tuo hub, e i tuoi strumenti di AI possono rispondere tramite
il bot, ma solo nelle chat che hai consentito. Si configura tutto nella dashboard, in
**Impostazioni › Telegram**; non devi mai modificare un file né riavviare palaia per
farlo.

## Cosa succede a un messaggio {#what-happens-to-a-message}

I messaggi di ogni bot vengono smistati in base alla **chat da cui arrivano**. Per ogni
chat (oppure per "tutte le chat di questo bot") scegli dove vanno i suoi messaggi:

- **a una sessione di un agente**, come messaggio che raccoglie la prossima volta che
  controlla,
- **in una delle tue memorie**, come nota in attesa di essere archiviata,
- **come evento**, che può avviare una delle tue
  [automazioni](/automations/),
- **a un [agente di palaia](/palaia-agents/)**, che gira e risponde in quella chat,
- **a una sessione di Claude Code** in corso in quel momento, che può rispondere nella
  stessa chat (vedi sotto),
- **a una [destinazione agente](/automations/#agent-targets)**, un agente
  esterno come una routine di Claude, un Claude Managed Agent, un agente
  del workspace ChatGPT o un servizio web. La risposta di un Claude Managed
  Agent torna nella chat come risposta al messaggio; gli altri possono
  rispondere con gli strumenti Telegram di palaia. Ognuna di queste regole
  ha il suo limite di chiamate all'ora.

Un messaggio da una chat senza regola non viene consegnato da nessuna parte. Compare in
*Messaggi recenti* come "Nessuna regola corrisponde", insieme alle chiavi della chat che
una regola potrebbe usare.

I tuoi strumenti di AI **non** possono leggere le tue chat Telegram. I messaggi arrivano
loro solo nel modo in cui li hai indirizzati.

## Configurare un bot {#set-up-a-bot}

1. **Crea il bot.** Su Telegram, scrivi a [@BotFather](https://t.me/botfather), crea un
   bot e copia il token che ti dà.
2. **Aggiungilo nella dashboard.** Apri **Impostazioni › Telegram**, scegli **Aggiungi un bot**, dagli
   un nome breve (per esempio `support`) e incolla il token. Il token viene conservato
   cifrato sul tuo hub e non viene mai più mostrato.
   In **Come i messaggi arrivano a palaia**, scegli:
   - **palaia li preleva**: palaia chiede a Telegram i nuovi messaggi. Funziona dietro
     un firewall e in modalità Privato, ed è la scelta semplice.
   - **Telegram li invia**: Telegram consegna ogni messaggio all'indirizzo pubblico di
     palaia, quindi serve la modalità Cloud o Pubblico (vedi
     [Set di strumenti e accesso](/access/)). Inserisci un **Segreto di consegna**, un valore
     casuale a tua scelta. Poi punta tu il bot su palaia con la chiamata `setWebhook` di
     Telegram: l'indirizzo è l'indirizzo pubblico del tuo palaia seguito da
     `/telegram/webhook/` e dal nome del bot, e `secret_token` è lo stesso segreto di
     consegna. palaia rifiuta i messaggi che non lo contengono.
3. **Controlla la connessione.** **Controlla connessione** chiede a Telegram se il token
   funziona e mostra lo `@username` del bot, oppure il motivo per cui Telegram l'ha
   rifiutato.
4. **Fagli vedere la chat.** In un gruppo, un bot vede solo i messaggi che lo menzionano,
   a meno che tu non disattivi **Group Privacy** in BotFather (`/setprivacy`). Per un
   canale, aggiungi il bot come amministratore.

## Decidere dove vanno i messaggi {#decide-where-messages-go}

Manda un messaggio nella chat. In *Messaggi recenti* compare come "Nessuna regola
corrisponde", con l'id della chat. Clicca sull'id, scegli dove devono andare i
messaggi di quella chat e salva. Il messaggio successivo segue la regola.

Gli id di gruppi e canali iniziano con un segno meno (`-1001234567890`); è normale. Una
regola per una chat precisa vince sempre su una regola per "tutte le chat".

**Solo alcune persone.** Una regola può anche indicare le persone che accetta, in
**Avanzate › Solo queste persone**, con il loro id utente di Telegram (un numero). I messaggi di
chiunque altro in quella chat non vengono consegnati; *Messaggi recenti* mostra il loro
id, così puoi aggiungerli se devono passare. Lascia il campo vuoto per accettare tutti
nella chat.

Una regola appartiene alla chat stessa, non al suo `@nome` pubblico: palaia
salva il numero della chat, quindi nessuno riceve i tuoi messaggi
prendendosi il nome.

**Il messenger di un'app di AI.** Scegli un'app di AI o un progetto, e
palaia consegna ogni messaggio alla sessione aperta lì in quel momento. Se
ce ne sono più di una, prende l'ultima usata. Se non ce n'è nessuna, il
messaggio non viene consegnato e non viene nemmeno tenuto per dopo.

## Lasciar rispondere uno strumento di AI {#let-an-ai-tool-answer}

L'invio è **disattivato per impostazione predefinita**. In *Chi può inviare*, clicca
su **Lascia inviare a un set di strumenti** e scegli quale [set di
strumenti](/access/#tool-sets) può inviare, tramite quale bot e a quali chat. In
**Impostazioni › Avanzate › Set di strumenti**, lo stesso set di strumenti deve anche
avere attivato **Includi gli strumenti di Telegram**. Uno strumento di AI con quel set
di strumenti può allora inviare, rispondere, modificare o cancellare i propri messaggi
esattamente in quelle chat, e da nessun'altra parte.

## Tenerlo d'occhio {#keep-an-eye-on-it}

Impostazioni › Telegram mostra lo stato di ogni bot (connesso, in errore con l'ultimo
errore, disattivato o senza token), quando ha ricevuto l'ultimo messaggio e gli ultimi
50 messaggi di tutti i bot: dove è andato ciascuno, o perché non è stato consegnato. Non
conserva né mostra mai il testo di un messaggio, e l'elenco riparte da zero quando l'hub
si riavvia.

Quando un messaggio non raggiunge nessuno, per esempio perché l'agente è
disattivato o l'agente esterno lo rifiuta, la voce ne indica il motivo. Se
doveva rispondere un agente, il bot lo dice anche nella chat.

## Parlare con una sessione di Claude Code {#talk-to-a-claude-code-session}

Puoi scrivere da Telegram a una sessione di Claude Code sul tuo computer, e lei risponde
nella stessa chat. Questo usa i *channels* di Claude Code, che Anthropic chiama ancora
un'anteprima di ricerca.

1. **Indirizza la chat.** Nella pagina Telegram, dai una regola alla chat e scegli
   **Sessione di Claude Code**. Una sessione già in ascolto è nell'elenco.
   Altrimenti scegli il set di strumenti la cui sessione riceve i
   messaggi, e tieni il nome del canale `claude-code` oppure dai a ogni computer un nome
   suo (per esempio `laptop`). Li riceve solo una sessione collegata con una chiave di
   accesso per quel set di strumenti.
2. **Lascia che il set di strumenti risponda lì.** In *Chi può inviare*, consenti al set
   di strumenti usato dalla sessione di inviare a quella chat. Una sessione riceve solo i
   messaggi delle chat a cui può rispondere.
3. **Configura il plugin.** Crea una chiave di accesso per quel set di strumenti e salva
   queste righe in `~/.claude/channels/palaia/.env` sul tuo computer:

   ```text
   PALAIA_HUB_URL=https://your-palaia/mcp/default/
   PALAIA_TOKEN=la tua chiave di accesso
   PALAIA_CHANNEL=claude-code
   ```

   Se invece imposti `PALAIA_HUB_URL` nell'ambiente, imposta lì anche la chiave: il
   plugin ignora allora l'indirizzo e la chiave nel file.

4. **Installalo e avvia Claude Code con il plugin.** Il plugin richiede Node.js 18 o
   successivo:

   ```bash
   claude plugin marketplace add byte5ai/palaia
   claude plugin install palaia-channel@palaia
   claude --dangerously-load-development-channels plugin:palaia-channel@palaia
   ```

   Claude Code chiede una volta se caricare il canale. Funziona solo in una normale
   sessione interattiva, non con `claude -p`.

Mentre la sessione è in corso, la regola nella pagina Telegram dice quale computer sta
ascoltando. Una seconda sessione dello stesso set di strumenti con lo stesso nome del
canale non le porta via i messaggi: aspetta, e subentra quando la prima sessione
finisce, oppure subito se chiedi a Claude in quella sessione di subentrare. Una sessione
di Claude Code avviata senza l'opzione del canale offre comunque gli strumenti del
plugin, ma non ascolta.

**Approva l'uso degli strumenti da Telegram.** Se la regola indica le sue persone
(*Solo queste persone*, sopra), la sessione manda a loro anche le sue richieste di
approvazione: quando Claude vuole usare uno strumento che richiede il tuo sì, la domanda
arriva nella chat, e tu rispondi `yes` o `no` con il codice breve che mostra. Anche il
terminale continua a chiedere; vale la prima risposta. Le risposte di chi non è
nell'elenco vengono ignorate, e una risposta vale una sola volta e solo per una
domanda ancora aperta. Indica solo persone a cui lasceresti usare la tua
tastiera. Per cambiare chi è nell'elenco serve l'accesso alla
dashboard: puoi farlo solo tu, dopo aver effettuato l'accesso, oppure un'app a cui hai
permesso di [gestire palaia](/manage-palaia/).

**Messaggi da altri agenti.** Anche altre sessioni di AI collegate a palaia possono
mandare [messaggi](/agents-messages/) a questa sessione. Quando il set di strumenti ha
il messenger attivo, compaiono nella sessione di Claude Code appena arrivano, e Claude
può rispondere nella stessa conversazione. Chi li ha mandati vede un messaggio come letto
solo quando Claude ha risposto o lo ha segnato come letto; fino ad allora risulta
consegnato.

Buono a sapersi:

- **I messaggi non vengono conservati.** Se nessuna sessione sta ascoltando, il
  messaggio non viene consegnato, e *Messaggi recenti* lo dice.
- **Le approvazioni richiedono persone indicate per nome.** Per una regola aperta a
  tutti nella chat, la sessione continua a chiedere le approvazioni solo nel terminale.
- **Chiunque nella chat può dare istruzioni alla sessione.** Indirizza solo chat in cui
  ti fidi di ogni membro come ti fideresti di qualcuno alla tua tastiera.
