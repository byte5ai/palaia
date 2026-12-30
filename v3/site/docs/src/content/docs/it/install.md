---
title: Installalo
description: Cinque minuti, un comando, poi il browser — installare palaia su qualsiasi piattaforma.
translated_from:
  _frontmatter: "1eb7c066b3"
  _intro: "8a48df9444"
  the-one-command: "67988bd140"
  raspberry-pi: "7ced49d695"
  prefer-a-config-file-or-already-run-other-containers: "899bc90072"
  on-a-server-that-already-runs-other-things: "b40f42c327"
  a-new-server: "c430ef7f27"
  check-first: "bcb1c025c2"
  options: "6edb283e05"
  when-a-port-is-taken: "c50de0b954"
  when-a-container-has-palaias-name: "c0d35377c2"
  update-or-start-fresh: "fbfa28672d"
  from-a-claude-chat-the-setup-extension: "44c93d5369"
  finding-it-on-your-network-palaialocal: "16f6b89435"
  later-updating: "161171e3da"
---

palaia gira come un unico container. Se hai già Docker (Docker Engine su
Linux, oppure Docker Desktop su macOS/Windows), l'installazione è tutta qui.

![Il primo passo della configurazione: scegli se usare palaia con ChatGPT e Claude o solo sui tuoi dispositivi](./images/install-welcome.webp)

## Il comando unico {#the-one-command}

Su una macchina Linux — un server di casa, un NAS, un Raspberry Pi:

```bash
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v palaia_addons_control:/run/palaia-addons \
  -e PALAIA_HUB_CONTAINER=palaia \
  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \
  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \
  --read-only --tmpfs /tmp \
  ghcr.io/byte5ai/palaia:stable supervisor
```

Il secondo comando avvia il supervisore dei componenti aggiuntivi. Permette a palaia di far girare i componenti aggiuntivi che installi dal suo store; è l'unico container di palaia con accesso a Docker, e non ha rete.

Con Docker Desktop su macOS o Windows — ogni comando sta su una riga sola, quindi si incolla
allo stesso modo in Terminal, PowerShell o Command Prompt:

```bash
docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp ghcr.io/byte5ai/palaia:stable supervisor
```

I due comandi dell'hub differiscono solo nella parte di rete; il comando
del supervisore è lo stesso per entrambi. Su Linux il container condivide la
rete della macchina, quindi il suo nome, `palaia.local`, raggiunge gli altri
tuoi dispositivi (vedi [più sotto](#finding-it-on-your-network-palaialocal)), e
`PALAIA_CLOUD_BIND` tiene l'ingresso per le app di AI nel cloud sulla
macchina stessa. Docker Desktop fa girare i container dentro una macchina
virtuale nascosta, quindi lì vengono invece esposte le porte: 8420 per la
dashboard e 8422, l'ingresso per le app di AI nel cloud, solo per questo
computer.

I cinque flag in più sull'hub chiudono ciò che un processo del container
senza privilegi di root potrebbe altrimenti ancora raggiungere — se li
lasci fuori l'installazione non cambia, rendono solo più difficile uscire
dal container se un giorno qualcosa al suo interno venisse compromesso.

Questo scarica l'immagine, avvia entrambi i container e li tiene in
funzione (riavviandoli anche dopo un reboot). Tutto ciò che palaia salva
vive nel volume `palaia_home`, quindi il container in sé è usa e getta —
puoi rimuoverlo e ricrearlo senza perdere niente.

Apri `http://palaia.local:8420/` nel browser da qualsiasi dispositivo della
stessa rete — un portatile, un telefono — oppure `http://localhost:8420/`
sulla macchina stessa (con Docker Desktop, sempre `http://localhost:8420/`).
La configurazione di palaia si apre da sola e ti guida, un passaggio alla
volta:

1. **Come userai palaia** — con ChatGPT e Claude (raggiungono palaia
   tramite un indirizzo web sicuro e fanno l'accesso; la dashboard resta
   nella tua rete privata), oppure solo sui tuoi dispositivi.
2. **La tua prima memoria** — un nome come `work`. A cosa serve è
   facoltativo; le app di AI lo leggono per scegliere la memoria giusta.
3. **Il tuo account** — un nome utente e una password di almeno 12
   caratteri. Serve per ChatGPT e Claude; è facoltativo quando palaia resta
   privato. Il gestore di password del tuo solito browser può crearne una
   robusta e conservarla. Niente gestore di password? **Suggerisci una
   password** mette una password lunga e facile da leggere in entrambi i
   campi e la mostra, con un pulsante **Copia**. Salvala prima di
   continuare: palaia non può mostrarla di nuovo. Poi palaia si riavvia una
   volta e da quel momento la dashboard chiede questo account.
4. **Accesso cloud** — solo per ChatGPT e Claude: l'indirizzo pubblico
   `https://` di palaia. palaia si riavvia ancora una volta, poi controlla
   quell'indirizzo nel modo in cui lo raggiungono ChatGPT e Claude. Con **Non
   ora** l'accesso alla dashboard resta attivo.
5. **Collega un'app di AI** — i passaggi per l'app che usi, fino a quando
   palaia riceve la sua prima richiesta.
6. **Riordino** — se palaia riordina le tue memorie in background con un
   modello di AI (unendo i doppioni, collegando ciò che va insieme), e con
   quale: uno strumento di AI sul server di palaia, una chiave API, o nessun
   modello.

La configurazione ricorda dove sei arrivato: dopo un ricaricamento, un
riavvio o in un altro browser allo stesso indirizzo, riprende dal primo
passaggio ancora aperto. Vedi [Collega la tua AI](/connect/) per
ogni app.

palaia parla inglese, tedesco, spagnolo, francese e italiano: la pagina di
configurazione, la configurazione, tutta la dashboard e le pagine di accesso
di palaia seguono la lingua preferita dal tuo browser, e l'inglese per
qualsiasi altra lingua. Per vedere palaia in un'altra di queste lingue,
mettila al primo posto nelle impostazioni della lingua del browser e
ricarica la pagina.

Installi invece su un server Linux? [Avvia palaia](/onboarding/) ha il
comando unico che configura anche Docker e Tailscale.
[Su un server che fa già girare altro](#on-a-server-that-already-runs-other-things)
qui sotto spiega che cosa cambia lì, e le sue opzioni.

## Raspberry Pi {#raspberry-pi}

**Consigliato:** su un Raspberry Pi 4 o 5, installa Raspberry Pi OS a 64 bit
con Docker ed esegui [il comando unico](#the-one-command), come su qualsiasi
altra macchina Linux.

> **L'immagine per scheda è sperimentale.** Ogni
> [release di palaia](https://github.com/byte5ai/palaia/releases) include
> un'immagine per scheda, `palaia-appliance-v<version>.img.xz`, che non
> richiede né terminale né un tuo Docker. Viene creata e controllata a ogni
> release, ma non è mai stata avviata su un Pi vero
> ([#280](https://github.com/byte5ai/palaia/issues/280)). Finché non
> succede, usala solo per provare, e per un palaia su cui fai affidamento
> segui la via descritta sopra.

Per provare l'immagine:

1. Scarica l'immagine dalla release.
2. Scrivila su una scheda microSD o un SSD USB con
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/): **Choose
   OS** › **Use custom**, poi il file scaricato. Imager la scompatta da
   solo.
3. Inserisci la scheda nel Pi, collega il Pi alla tua rete con un cavo e
   accendilo. Il primo avvio scarica palaia, e ci vuole qualche minuto.
4. Apri `http://palaia.local/` (oppure `http://palaia.local:8420/`) da un
   portatile o un telefono nella stessa rete. Si apre la configurazione di
   palaia, con i passaggi descritti sopra.

Sull'immagine SSH è disattivato. Se vuoi accedere al Pi dalla rete, attiva
SSH nelle impostazioni di Raspberry Pi Imager (**Edit settings** ›
**Services** › **Enable SSH**) prima di scrivere la scheda. Gli
aggiornamenti arrivano dal pulsante **Aggiorna ora** della dashboard; vedi
[In seguito: aggiornare](#later-updating).

## Preferisci un file di configurazione, o fai già girare altri container? {#prefer-a-config-file-or-already-run-other-containers}

Un file pronto all'uso si trova in `v3/deploy/docker-compose.yml` nel
repository di palaia. È impostato come il comando Linux qui sopra; le sue
prime righe indicano le tre modifiche per Docker Desktop.

```bash
git clone https://github.com/byte5ai/palaia.git
cd palaia/v3/deploy && docker compose up -d
```

Oppure uno script che esegue quello giusto dei due comandi con un paio di
controlli di base (Docker presente, Docker effettivamente in funzione) e
alla fine stampa l'indirizzo da aprire:

```bash
curl -fsSL https://get.palaia.ai/docker | bash
```

Nessuna di queste tre vie è più "giusta" delle altre — scegli quella che si
adatta a come gestisci già i container.

## Su un server che fa già girare altro {#on-a-server-that-already-runs-other-things}

Su un server Linux a cui accedi via SSH, una riga installa Docker e
Tailscale se mancano, aggiunge il server alla tua tailnet se non ne fa già
parte, e lì avvia palaia:

```bash
curl -fsSL https://get.palaia.ai | sh
```

Su un server che fa già girare altri servizi, è palaia a farsi da parte,
mai loro. Condivide Docker e la connessione Tailscale del server e il suo
nome, aggiunge solo voci Tailscale proprie, e non ferma, non reimposta e non
cancella mai nient'altro. Lascia SSH, il firewall, gli account e gli
aggiornamenti esattamente come sono. Alla fine, l'installer dice se gli
altri servizi sono come prima, e nomina quelli che non lo sono.

### Un server nuovo {#a-new-server}

Un server su cui prima non girava niente si affida a palaia per la sua
sicurezza, quindi la configurazione guidata dall'AI propone di proteggerlo,
e lo fa solo dopo che hai acconsentito: un tuo accesso con una chiave dal
tuo computer e una password che scegli tu, accessi con password disattivati
(per ogni account, compreso quello del provider), aggiornamenti di
sicurezza automatici, protezione contro chi tenta di indovinare le password,
e un firewall che lascia entrare solo SSH e la tua rete privata Tailscale.
L'accesso del tuo provider resta, con la tua chiave. SSH resta raggiungibile
da internet con la tua chiave, a meno che tu non scelga di chiuderlo: la
configurazione lo chiede una volta e consiglia di tenerlo, perché se
Tailscale dovesse mai non funzionare, con la tua chiave entri comunque. Se
lo chiudi, la configurazione controlla prima che il tuo accesso funzioni
tramite Tailscale; se il controllo non riesce entro 10 minuti, il server
riapre SSH da solo (solo con chiave). Senza un terminale sul tuo computer
non c'è nessuna chiave: ottieni gli aggiornamenti automatici, il blocco di
chi tenta di indovinare le password e il firewall, ma l'accesso con
password resta, quindi chiunque su internet può ancora provare a indovinare
la password. La configurazione propone di completare la protezione più
tardi da un computer con un terminale. Il controllo qui sotto dice se un
server conta come nuovo; quando non è sicuro, lo considera un server già
configurato prima, e non cambia niente.

Su un server protetto, l'aiutante di palaia per gli [strumenti di AI sul tuo
server](/ai-tools/) gira con l'utente di palaia. Se prima girava con il tuo
account, l'installer reinstalla gli strumenti dal tuo account per l'utente
di palaia, e la fine dell'installazione, la Panoramica e
**Impostazioni › Strumenti di AI** indicano gli strumenti a cui accedere di
nuovo; i tuoi accessi personali restano con il tuo account. Una regola del
firewall che aggiungi più tardi resta com'è, e il controllo la nomina. Il
file di configurazione per un nuovo server cloud in [Avvia
palaia](/onboarding/) protegge il server allo stesso modo per impostazione
predefinita; `PALAIA_SECURE="no"` al suo interno lascia il server come l'ha
creato il tuo provider.

Quando il server non è ancora nella tua tailnet, l'installer apre la stessa
pagina di configurazione monouso di un nuovo server cloud, all'indirizzo
`http://<server-address>:8420/`, e ne stampa indirizzo e codice. Quella
pagina parla inglese, tedesco, spagnolo, francese o italiano, a seconda di
cosa preferisce il tuo browser.

### Prima controlla {#check-first}

Per vedere che cosa farebbe l'installer, esegui il controllo. Si limita a
guardare e non cambia niente:

```bash
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

Elenca se palaia c'è già, gli altri container e programmi, Tailscale con il
suo nome e le sue voci, e il firewall. Poi dice che cosa userebbe palaia: la
sua porta, il suo indirizzo e il suo indirizzo cloud, e se il server è
nuovo.
La sua ultima riga indica le opzioni da aggiungere alla riga di
installazione, oppure dice `options: none`. La configurazione guidata
dall'AI in [Avvia palaia](/onboarding/) esegue per prima cosa questo
controllo.

### Opzioni {#options}

Un'opzione va subito prima di `sh`, come fa il controllo qui sopra. Più
opzioni vanno una accanto all'altra, per esempio
`curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=memory PALAIA_INSTALL_PORT=8430 sh`.

- **`PALAIA_TS_HOSTNAME=<name>`** — il nome di palaia nella tua tailnet, e
  quindi il suo indirizzo: `http://<name>/`. Il valore predefinito è
  `palaia`. Un server che è già nella tua tailnet mantiene il nome che ha
  lì, perché gli altri servizi vengono raggiunti con quello; l'installer lo
  dice. Nel file di configurazione per un nuovo server cloud, la riga
  `PALAIA_TS_HOSTNAME` fa la stessa cosa. Rinominare un server più tardi è
  possibile solo prima che la configurazione di palaia sia finita; le
  [note di deploy](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md)
  hanno i passaggi.
- **`PALAIA_INSTALL_PORT=<port>`** — la porta di palaia per la sua pagina di
  configurazione e la dashboard. Il valore predefinito è `8420`.
- **`PALAIA_FRESH=1`** — riparti da zero invece di aggiornare (vedi sotto).
- **`PALAIA_CLOUD=0`** — tieni palaia privato: niente accesso cloud per
  ChatGPT e Claude. Le esecuzioni e gli aggiornamenti successivi lo tengono
  privato, come dopo "Lascialo privato" nella pagina di configurazione,
  fino a un'esecuzione con `PALAIA_CLOUD=1`. Un accesso cloud configurato
  prima resta, e l'installer lo dice: scegli **Privato** nella dashboard di
  palaia in Impostazioni › Accesso e login per tenere fuori le app di AI su
  internet.

Il commento in cima all'
[installer](https://github.com/byte5ai/palaia/blob/main/v3/deploy/get-palaia.sh)
elenca tutte le opzioni.

### Quando una porta è occupata {#when-a-port-is-taken}

Quando un altro programma, container o voce Tailscale usa già la porta di
palaia, l'installer si ferma prima di avviare palaia. Indica che cosa usa la
porta, e una porta libera da usare. Esegui di nuovo la riga con quella
porta, per esempio
`curl -fsSL https://get.palaia.ai | PALAIA_INSTALL_PORT=8430 sh`; la pagina
di configurazione e l'indirizzo di palaia useranno quella. Quando qualcos'altro
usa la porta 80 nella tailnet, l'indirizzo di palaia mantiene il suo numero
di porta, per esempio `http://palaia:8420/`.

L'accesso cloud passa da Tailscale sulla porta 443 del nome del server.
Quando un altro servizio ha già quella porta, palaia usa la 8443 o la 10000,
e il suo indirizzo cloud finisce con quella porta, per esempio
`https://palaia.<your-tailnet>.ts.net:8443`. L'installer spiega il perché.
Quando sono occupate tutte e tre, palaia salta l'accesso cloud e funziona
solo nella tua rete privata.

### Quando un container ha il nome di palaia {#when-a-container-has-palaias-name}

I container di palaia si chiamano `palaia` e `palaia-addons`. Quando esiste
già un container con uno di questi nomi e non l'ha avviato palaia,
l'installer non lo rimuove mai. Il controllo lo dice, e l'installazione si
ferma prima di cambiare qualsiasi cosa, con l'unico comando che risolve il
problema, per esempio
`curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh`,
che installa palaia accanto a quello con un altro nome.

### Aggiornare o ripartire da zero {#update-or-start-fresh}

Eseguire di nuovo la riga su un server che ha palaia lo aggiorna. Mantiene
i dati di palaia, le sue porte, il suo nome e la tua scelta sull'accesso
cloud: un palaia tenuto privato resta privato, uno con l'accesso cloud lo
mantiene, fino a un'esecuzione con `PALAIA_CLOUD=1` o `PALAIA_CLOUD=0`.
Quando palaia c'è già, la configurazione guidata dall'AI chiede se
aggiornare o ripartire da zero.

La riga installa la release più recente di palaia. Finché non c'è ancora
una release, installa la versione di prova più recente e lo dice. Con
`PALAIA_CHANNEL=beta` installa la più nuova tra le due: la release più
recente o la versione di prova più recente.

**Aggiornare dalla dashboard.** La riga configura anche il piccolo
programma di aggiornamento dietro il pulsante **Aggiorna ora** della
dashboard; vedi [In seguito: aggiornare](#later-updating).

Per ripartire invece da zero, aggiungi `PALAIA_FRESH=1`. L'installer ferma
palaia e fa un backup dei suoi dati in `/var/backups/palaia/`, in un file
che solo root può leggere. Solo quando quel backup è riuscito ed è sul
disco cancella il container e i dati di palaia, e nient'altro: il backup
deve contenere ogni file (l'installer controlla prima che palaia riesca a
leggerli tutti), viene riletto fino alla fine nel modo in cui lo legge
`palaia restore`, e con una password del backup impostata deve essere
cifrato. Se una qualsiasi di queste cose non va, non viene cancellato
niente e palaia continua a funzionare. Per riportare indietro quei dati più
tardi, vedi
[Backup e ripristino](/backup-restore/#restore).

### Da una chat di Claude: l'estensione di configurazione {#from-a-claude-chat-the-setup-extension}

Con Claude Desktop su un computer Mac o Windows, Claude può installare
palaia sul tuo server da una normale chat, senza terminale e senza la
scheda Code. Una piccola estensione, **palaia setup**, gli dà i tre
passaggi che gli servono: controllare il server, avviare l'installer, e
seguire l'installazione finché non compaiono l'indirizzo e il codice della
pagina di configurazione.

Ti serve un server Linux a cui puoi accedere come `root` (la maggior parte
dei provider ti dà root), oppure come utente che può usare `sudo` senza
digitare una password, e un account [Tailscale](https://tailscale.com/)
gratuito con l'app Tailscale sul dispositivo da cui aprirai palaia.

1. Scarica `palaia-setup.mcpb` dalla release v3 più recente nella
   [pagina delle release di palaia](https://github.com/byte5ai/palaia/releases)
   (sotto **Assets**).
2. Fai doppio clic sul file. Claude Desktop mostra l'estensione e ti chiede
   di installarla (oppure: **Settings › Extensions › Advanced settings ›
   Install Extension…**).
3. Nelle impostazioni dell'estensione, inserisci l'indirizzo del tuo
   server, il nome utente che ti ha dato il provider, e la password del
   server che il provider ti ha mostrato o mandato per email. Se accedi con
   una chiave SSH, lascia vuota la password: vengono provate prima la tua
   solita chiave (`~/.ssh/id_ed25519`, `id_ecdsa` o `id_rsa`) e un agente
   SSH in funzione, e **SSH key** sceglie un altro file di chiave. La
   password e la passphrase di una chiave restano nell'archivio sicuro del
   tuo computer (Portachiavi su Mac, Gestione credenziali su Windows); non
   finiscono mai in una chat.
4. In una nuova chat, chiedi a Claude: "Configura palaia sul mio server."
   Prima controlla il server, cosa che non cambia niente, ti dice che cosa
   ha trovato e chiede prima di cambiare qualsiasi cosa. Poi avvia
   l'installer e ti dà l'indirizzo e il codice della pagina di
   configurazione; la pagina continua come in
   [Un server nuovo](#a-new-server) e [Avvia palaia](/onboarding/).

Per aggiornare palaia più tardi, chiedilo a Claude allo stesso modo:
l'estensione esegue di nuovo l'installer, che mantiene i tuoi dati.

**Che cosa può fare l'estensione, e che cosa no.** Esegue esattamente tre
comandi fissi sul tuo server: il controllo di palaia (`PALAIA_CHECK=1`), la
riga dell'installer di palaia (quella qui sopra, con le opzioni indicate
dal controllo), e una lettura del log dell'installer. Non può eseguire
nessun altro comando, quindi non può nemmeno proteggere un server nuovo; lo
fa la configurazione guidata dall'AI in [Avvia palaia](/onboarding/), da un
terminale. Alla prima connessione si ricorda la chiave del tuo server; se
più tardi il server ne mostra un'altra, si ferma prima di inviare la tua
password e ti dice la sua nuova impronta. Claude non può accettare quella
chiave al posto tuo. Solo se hai riconfigurato tu il server: confronta
l'impronta con quella mostrata dalla console del provider del server,
inseriscila nelle impostazioni dell'estensione in
**Accept a changed server key**, poi chiudi e riapri l'app Claude.
Questo accetta solo questa modifica, una volta; poi puoi svuotare il campo.

Quando palaia è in funzione, svuota il campo della password dell'estensione
e rimuovi l'estensione in **Settings › Extensions**. Le note sulla sicurezza
sono nel
[modello delle minacce](https://github.com/byte5ai/palaia/blob/main/v3/docs/security/threat-model.md#79-the-setup-extension-issue-656).

## Trovarlo nella tua rete: `palaia.local` {#finding-it-on-your-network-palaialocal}

Il container si annuncia come `palaia.local` nella tua rete locale, così non
devi ricordarti un indirizzo IP: `http://palaia.local:8420/` lo apre dagli
altri tuoi dispositivi, come un box Home Assistant si apre con il suo nome
e `:8123`. Il `:8420` resta parte dell'indirizzo — il container gira senza
diritti speciali, e la porta web normale (80) li richiede. Se il nome
raggiunge i tuoi dispositivi dipende da come il tuo motore di container
gestisce il traffico di rete:

- **Docker su Linux** — il comando Linux e il file compose fanno girare il
  container sulla rete della macchina, quindi `palaia.local` viene
  risolto dagli altri dispositivi della stessa rete che lo supportano (la
  maggior parte dei computer e dei telefoni lo fa). Alcuni router
  impediscono al nome di passare tra reti separate, come una Wi-Fi per gli
  ospiti.
- **Docker Desktop (macOS/Windows)** fa girare i container dentro una VM
  nascosta, quindi l'annuncio non raggiunge mai la tua rete vera.
  `palaia.local` qui non viene risolto — usa `http://localhost:8420/` su
  quel computer.

In ogni caso, la configurazione non dipende da questo. Su Linux,
l'indirizzo IP della macchina con `:8420` funziona sempre, per esempio
`http://192.168.1.20:8420/`, e anche lì la configurazione è
raggiungibile. `docker logs palaia` elenca gli indirizzi della macchina
nella riga che inizia con `mdns_announce: advertising`.

## In seguito: aggiornare {#later-updating}

**Impostazioni › Aggiornamenti** nella dashboard mostra la versione che stai
usando e se ne esiste una più recente. **Controlla ora** lo chiede subito;
quando viene pubblicata una versione più recente, compare anche un avviso
in cima alla dashboard, con lo stesso pulsante **Aggiorna ora** o comando
di Impostazioni › Aggiornamenti.

**Quali aggiornamenti ricevi** lo scegli lì:

- **Solo versioni rilasciate** (l'impostazione predefinita) — le release
  finite.
- **Anche versioni di prova** — anche le versioni di prova, che arrivano
  prima e possono avere ancora qualche difetto. palaia allora propone la
  più nuova tra le due: la release più recente o la versione di prova più
  recente.

La scelta vale subito; palaia non si riavvia per questo. Prima della
prima release, "Solo versioni rilasciate" non ha ancora niente da proporre e
lo dice.

**Aggiorna ora.** Su un server configurato con la riga `get.palaia.ai`, e
sull'immagine per Raspberry Pi, palaia ha accanto a sé un piccolo programma
di aggiornamento. In quel caso Impostazioni › Aggiornamenti mostra
**Aggiorna ora** quando c'è un aggiornamento disponibile: palaia scarica la
nuova versione, si riavvia con quella, e la pagina mostra com'è andata. I
tuoi dati, le porte, il nome e l'accesso cloud restano. Se la nuova
versione non parte, quella vecchia continua a girare e la pagina dice
perché. Un server configurato prima che esistesse il programma di
aggiornamento lo riceve quando esegui ancora una volta la riga
`get.palaia.ai`.

Che cosa può e non può fare il programma di aggiornamento:

- Aggiorna solo a una versione di palaia più recente e pubblicata. Non
  torna mai a una versione più vecchia e non installa mai nient'altro.
- Su un server configurato con la riga, esegue l'installer della nuova
  versione con le opzioni con cui è stato installato il tuo palaia,
  esattamente come farebbe eseguire di nuovo la riga. Sul Raspberry Pi
  passa palaia alla nuova immagine e porta l'helper degli strumenti di AI e
  se stesso alla stessa versione, così l'aggiornamento successivo lo fa già
  il nuovo programma di aggiornamento. Un Raspberry Pi scritto con
  un'immagine precedente a `3.0.0-rc23` tiene l'helper e il programma di
  aggiornamento della sua immagine: il suo programma di aggiornamento non li
  rinnova ancora.
- Non apre nessuna porta e non è in ascolto sulla rete. Agisce solo su una
  richiesta che palaia scrive nella propria cartella dei dati.

**Senza il programma di aggiornamento**, l'avviso in cima alla dashboard e
Impostazioni › Aggiornamenti dicono che cosa fare con il tuo tipo di
installazione: il comando unico che installa l'aggiornamento, con un
pulsante per copiarlo, oppure l'app store che se ne occupa. I tuoi dati
restano in ogni caso: vivono nel volume `palaia_home`, separati dal
programma.

- **Configurato con la riga `get.palaia.ai`**, prima che esistesse il
  programma di aggiornamento o dove non è stato possibile configurarlo:
  esegui la riga ancora una volta sul server di palaia. Installa la nuova
  versione e il programma di aggiornamento, e mantiene i tuoi dati, il
  nome, le porte e l'accesso cloud; da lì in poi gli aggiornamenti sono un
  clic.

  ```bash
  curl -fsSL https://get.palaia.ai | sh
  ```

  Con **Anche versioni di prova** scelto, la riga della dashboard dice anche
  `PALAIA_CHANNEL=beta`, e un'installazione fatta con altre opzioni (un
  altro nome del container, senza Tailscale) ha anche quelle opzioni nella
  riga.
- **Immagine per Raspberry Pi**: il programma di aggiornamento è incluso
  nell'immagine. Se il pulsante dovesse mancare, accedi al Pi (tastiera e
  schermo, oppure SSH) ed esegui la riga che mostra la dashboard. Scarica la
  nuova versione, riavvia palaia con quella e riattiva il pulsante; per la
  versione `3.0.0` è questa:

  ```bash
  sudo docker pull ghcr.io/byte5ai/palaia:3.0.0 && echo PALAIA_IMAGE=ghcr.io/byte5ai/palaia:3.0.0 | sudo tee /etc/palaia/palaia.env >/dev/null && sudo systemctl restart palaia palaia-addons && sudo systemctl start --no-block palaia-updater-setup
  ```

  Un Pi scritto con un'immagine da `3.0.0-rc12` a `3.0.0-rc14` non ha il
  programma di aggiornamento. Si aggiorna con
  `sudo docker pull ghcr.io/byte5ai/palaia:beta && sudo systemctl restart palaia`;
  il pulsante e il supervisore dei componenti aggiuntivi arrivano solo con
  un'immagine per Pi più recente.
- **Avviato con i due comandi `docker run`** di
  [Il comando unico](#the-one-command): scarica la nuova versione e, solo
  quando è riuscito, rimuovi entrambi i container ed esegui di nuovo
  entrambi i comandi. La dashboard mostra tutto, pronto da copiare, con il
  tag della versione disponibile: su Linux un comando che si ferma se il
  download fallisce, con Docker Desktop due passaggi, prima il download.
  Se palaia è stato avviato senza la porta 8422, un passaggio intermedio
  controlla che la porta sia libera. Per una versione pubblicata:

  ```bash
  docker pull ghcr.io/byte5ai/palaia:stable
  # only once the download worked:
  docker rm -f palaia palaia-addons
  # then both `docker run` commands from "The one command", unchanged
  ```

  Se in quei comandi hai cambiato un nome, una porta o il volume, cambialo di
  nuovo allo stesso modo. Con un altro nome di volume si avvia un palaia
  vuoto. I tuoi dati sono ancora nel vecchio volume.
- **Docker Compose**: nella cartella con il tuo file compose, esegui la riga
  che mostra la dashboard. Prima imposta entrambe le immagini di palaia in
  `docker-compose.yml` sul tag della versione disponibile, tenendo il
  vecchio file come `docker-compose.yml.bak`. Poi chiede a Docker Compose
  quale versione avvierebbe, e si ferma prima del download se una
  variabile (`palaia:${PALAIA_TAG}`) o un digest (`@sha256:…`) nel file ne
  sceglie ancora un'altra; in quel caso imposta tu quelle righe. Per una
  release:

  ```bash
  sed -i.bak -E 's#(ghcr\.io/byte5ai/palaia):[A-Za-z0-9_.-]+#\1:stable#' docker-compose.yml && docker compose config --images | awk -v repo=ghcr.io/byte5ai/palaia -v want=ghcr.io/byte5ai/palaia:stable -v msg='palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' 'index($0, repo ":") == 1 || index($0, repo "@") == 1 { n++; if ($0 != want) bad = 1 } END { if (bad || n == 0) { print msg > "/dev/stderr"; exit 1 } }' && docker compose pull && docker compose up -d
  ```

  Su Windows, senza `sed`: nelle due righe di palaia di `docker-compose.yml`,
  cambia tu ciò che segue `palaia:` con il tag (`stable` per una release),
  poi esegui in PowerShell il comando della dashboard per Windows. Controlla
  le stesse cose e funziona in Windows PowerShell e PowerShell 7:

  ```powershell
  $p = @(docker compose config --images | Where-Object { $_ -like 'ghcr.io/byte5ai/palaia:*' -or $_ -like 'ghcr.io/byte5ai/palaia@*' }); if ($p.Count -gt 0 -and @($p | Where-Object { $_ -ne 'ghcr.io/byte5ai/palaia:stable' }).Count -eq 0) { docker compose pull; if ($?) { docker compose up -d } } else { Write-Host 'palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' }
  ```

  `docker compose pull && docker compose up -d` da solo scarica la versione
  che indica il tuo file compose: `ghcr.io/byte5ai/palaia:stable` per le
  release, `ghcr.io/byte5ai/palaia:beta` anche per le versioni di prova. Su
  un NAS Synology senza terminale, aggiorna invece in Container Manager:
  [Synology: aggiornare in seguito](/install-synology/#later-updating).
- **Un app store per il self-hosting** (Umbrel, CasaOS, Runtipi, TrueNAS
  SCALE): è lo store ad aggiornare palaia. Aprilo dove hai installato palaia
  e installa lì l'aggiornamento; la dashboard nomina lo store. Un'inserzione
  potrebbe non essere ancora disponibile in ogni store.
- **Qualsiasi altra cosa** — un'installazione che palaia non riconosce —
  rimanda a questa sezione. Trova sopra il tuo tipo di installazione e usa
  il suo comando.
