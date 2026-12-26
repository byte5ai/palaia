---
title: Risoluzione dei problemi e FAQ
description: I problemi concreti che capitano davvero, e cosa fare per ciascuno.
translated_from:
  _frontmatter: "64d198b019"
  _intro: "e4cd60cacd"
  first-let-the-hub-check-itself: "edc4e87eef"
  sign-in-fails-immediately-every-time-for-every-ai-tool: "2adf1fcf50"
  i-forgot-my-password: "d1217f23fe"
  chatgpt-can-look-things-up-but-wont-save-anything: "2a1bae4c0a"
  palaialocal-doesnt-resolve-on-my-network: "93abebddb3"
  is-my-ai-app-still-using-palaia: "3e76624d64"
  how-do-i-know-a-save-actually-happened: "5650283432"
  two-ai-tools-i-connected-dont-seem-to-know-the-same-things: "4f879061ec"
  after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential: "6100216064"
  claude-shows-a-placeholder-instead-of-palaias-icon: "ec65823048"
  still-stuck: "7fd696cc31"
---

Questa pagina tratta problemi reali, osservati davvero, non il solito elenco generico
del tipo "controlla la connessione". Se qualcos'altro va storto, il comportamento esatto
conta più di un'ipotesi, quindi parti da ciò che hai visto davvero.

## Prima di tutto: lascia che l'hub si controlli da solo {#first-let-the-hub-check-itself}

Sulla macchina su cui gira il tuo hub, un solo comando controlla l'intero hub: le tue
memorie, la ricerca, gli strumenti di AI collegati, la configurazione e lo spazio di
archiviazione. Dice cosa ha trovato e cosa fare per ogni problema:

```bash
palaia doctor
```

Con `--fix` esegue anche le riparazioni che non possono far perdere nulla, come
togliere un blocco rimasto dopo un crash o ricostruire la ricerca a partire dalle tue
note, e poi riferisce cosa ha fatto. Nel container, eseguilo come
`docker exec palaia palaia doctor`.

## "L'accesso fallisce subito, ogni volta, per ogni strumento di AI" {#sign-in-fails-immediately-every-time-for-every-ai-tool}

Se il tuo hub gira in un posto che fa passare il suo traffico internet in uscita
attraverso un proxy aziendale o di un'organizzazione, il controllo di sicurezza
integrato, che scarica i dati pubblicati da uno strumento che sta accedendo, può
scambiare quel proxy per un rischio e rifiutarsi di scaricarli. Così ogni accesso
fallisce già al primo passaggio, per tutti gli strumenti, non solo per uno.

Se questo descrive la tua configurazione, imposta questo nell'ambiente del tuo hub prima
di avviarlo, accanto a `HTTPS_PROXY`, che indica il tuo proxy:

```bash
FASTMCP_SSRF_TRUST_PROXY=1
```

Impostalo solo se lavori davvero dietro un proxy di cui ti fidi: dice al controllo di
sicurezza di fidarsi di quello già configurato nel tuo ambiente, invece di disattivare
il controllo in generale.

## "Ho dimenticato la password" {#i-forgot-my-password}

È la password del tuo account palaia, quella che chiede la pagina di accesso.
Impostane una nuova sulla macchina dove gira il tuo hub (la pagina di accesso
mostra gli stessi comandi sotto **Password dimenticata?**):

```bash
palaia oauth set-password --username <name>
```

Con Docker:

```bash
docker exec -it palaia palaia oauth set-password --username <name>
```

Il comando chiede due volte la nuova password. La password che cifra i tuoi
backup è un'altra: vedi [Backup e ripristino](/backup-restore/).

## "ChatGPT riesce a consultare ma non salva niente" {#chatgpt-can-look-things-up-but-wont-save-anything}

È OpenAI a stabilire i permessi per le connessioni cloud dirette. La sua pagina di
assistenza [Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461)
(verificata il 21/12/2026) indica il supporto completo, salvataggio compreso, per
Business, Enterprise ed Edu. In uno spazio di lavoro Business solo un admin o il
proprietario può aggiungere palaia; in Enterprise ed Edu un admin può permetterlo ad
altri membri. Aggiungi la connessione cloud su [chatgpt.com](/connect/clients/chatgpt/).

Con un piano personale, anche Free e Go, usa la [connessione desktop di
ChatGPT](/connect/clients/codex/) da un computer che raggiunge il tuo hub e provala in
una nuova chat locale di Codex. Se continua a non salvare, verifica che il set di
strumenti scelto consenta il salvataggio. Con una chiave di accesso, controlla anche i
suoi permessi e che il valore di Authorization inizi con `Bearer `.

## "`palaia.local` non si risolve nella mia rete" {#palaialocal-doesnt-resolve-on-my-network}

Per prima cosa controlla l'indirizzo: per un'installazione Docker è
`http://palaia.local:8420/`, con la porta. Senza `:8420` il browser bussa a una porta
della macchina a cui palaia non risponde. Se ancora non si apre, è normale in un paio di
configurazioni comuni: Docker Desktop su macOS/Windows fa girare i container dentro una
VM nascosta, oltre la quale questo tipo di annuncio di rete non arriva; anche un
container avviato su Linux con `-p 8420:8420` (invece del comando Linux di
[Installalo](/install/), che condivide la rete della macchina) non riesce a uscire dalla
rete di Docker; e alcuni router impediscono al nome di passare tra reti separate, come
una Wi-Fi per gli ospiti. Vedi [Installalo](/install/#finding-it-on-your-network-palaialocal)
per sapere esattamente con quali configurazioni funziona. È sempre una comodità, mai un
requisito: l'indirizzo normale del tuo hub (mostrato nel suo log di avvio e nella
dashboard) funziona sempre. Su un server configurato con il comando `get.palaia.ai`, usa
invece l'indirizzo che la configurazione ha stampato (di solito `http://palaia/`); quel
server si raggiunge tramite la tua tailnet, non con questo nome.

## "La mia app di AI usa ancora palaia?" {#is-my-ai-app-still-using-palaia}

Apri **App di AI**. **Gestisci palaia** elenca ogni connessione (ogni chiave di accesso,
e ogni app che ha fatto l'accesso con il tuo account palaia, con il nome che si è data)
con la sua **Ultima richiesta**: quando ha raggiunto palaia l'ultima volta. *Nessuna
richiesta finora* vuol dire che ha ricevuto la sua chiave o ha fatto l'accesso, ma da
allora non ha chiesto nulla a palaia. palaia salva quest'orario al massimo una volta al
minuto, quindi subito dopo un riavvio può essere indietro fino a un minuto. Un'app che
hai rimosso dalla sua parte mantiene il suo accesso in palaia finché non scade; la sua
ultima richiesta poi smette di aggiornarsi.

## "Come faccio a sapere che un salvataggio è avvenuto davvero?" {#how-do-i-know-a-save-actually-happened}

Chiedilo direttamente allo strumento di AI: uno collegato bene ti dice in una breve riga
cosa ha salvato, subito dopo averlo salvato. Per controllare in modo indipendente, apri
la tua memoria nella dashboard in **Memorie**: ciò che un'app di AI annota di sua iniziativa compare prima
nella sua cartella `inbox` (elencata in cima all'albero, come **Da riordinare**), e
resta lì finché un passaggio in background non lo archivia in una nota vera e propria;
quel passaggio parte non appena scegli un modello in **Impostazioni › Modello**. Vedi
[La tua memoria](/memory/) per sapere cosa fa. Se qualcosa che ti aspettavi fosse
salvato non compare da nessuna parte, probabilmente lo strumento non ha proprio chiamato
l'azione di salvataggio: vale la pena rivedere la sezione "insegnargli a consultare e
salvare da solo" di [Collega la tua AI](/connect/) per quello strumento.

## "Due strumenti di AI che ho collegato non sembrano sapere le stesse cose" {#two-ai-tools-i-connected-dont-seem-to-know-the-same-things}

Controlla che puntino davvero entrambi alla *stessa* memoria: se ne hai più di una
(lavoro e personale, per esempio), è facile collegare per sbaglio uno strumento a
ciascuna. Nella dashboard, **App di AI** › **Gestisci palaia** mostra il set di
strumenti di ogni connessione, e **Impostazioni › Avanzate** mostra quali memorie
contiene ogni set.

## "Dopo l'aggiornamento alla rc17, un'app di AI non riesce più a usare una credenziale" {#after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential}

Le versioni precedenti non distinguevano tra i set di strumenti quando concedevi una
credenziale a uno di essi. Al primo avvio dopo l'aggiornamento, palaia mantiene ogni
concessione in cui riesce a capire che si tratta dello stesso set di strumenti. Una
concessione a un set di strumenti che nel frattempo è stato cancellato o ricreato non
viene più usata. La **Panoramica** della dashboard lo dice in "palaia ha trovato questo
all'avvio", con un pulsante per **Impostazioni › Credenziali**, e quella pagina elenca
ogni credenziale da concedere di nuovo in "Concedi di nuovo queste credenziali". Apri lì
la credenziale, spunta il set di strumenti in **Chi può usarla › Connessioni delle app
di AI** e salva.

Lo stesso aggiornamento smette anche di usare una chiave di push git salvata che viene
indicata anche da uno strumento collegato. In **Impostazioni › Backup › Copia le note su
Git**, la memoria lo segnala: clicca su **È di questa copia** o **È dello strumento**.

## "Claude mostra un'icona generica invece di quella di palaia" {#claude-shows-a-placeholder-instead-of-palaias-icon}

Dipende da Claude, e non influisce sulla connessione. Claude prende l'icona di un
connettore personalizzato dal servizio di favicon di Google, usando le ultime due parti
del suo indirizzo. L'indirizzo cloud di palaia finisce con `ts.net`, il dominio di
Tailscale, quindi Claude cerca `ts.net` e mostra la sua icona generica, come fa per ogni
connettore su un indirizzo `ts.net`. Claude non legge ancora l'icona che un server
annuncia da sé
([anthropics/claude-ai-mcp#152](https://github.com/anthropics/claude-ai-mcp/issues/152)).

## Ancora bloccato? {#still-stuck}

Per tutto ciò che non è trattato qui, il posto giusto è il tracker delle issue del
progetto: [github.com/byte5ai/palaia](https://github.com/byte5ai/palaia).
