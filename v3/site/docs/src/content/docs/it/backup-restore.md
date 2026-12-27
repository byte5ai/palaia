---
title: Backup e ripristino
description: Un pulsante scarica una copia delle tue memorie e impostazioni. Ecco che cosa c'è in quel file e come riportarlo indietro.
translated_from:
  _frontmatter: "1873ccff3f"
  _intro: "e3b0c44298"
  back-up: "89d8f4b0e2"
  encrypt-your-backups-with-a-password: "2d56b2c294"
  have-palaia-write-the-file-for-you: "d83df780a5"
  back-up-on-a-schedule: "ad3fd601e2"
  copy-notes-to-git: "9831b6fde1"
  restore: "20c90c37d3"
  where-palaias-data-is: "f1c66ad569"
  an-encrypted-backup-zip: "1d00595e2f"
  a-backup-without-a-password-targz: "e80dae57f4"
  not-yet-supported: "cd93988382"
---

## Fare il backup {#back-up}

Nella dashboard, **Impostazioni › Backup › Scarica il backup** salva un solo
file con tutto ciò che palaia ha salvato per te: ogni memoria nella cartella
dei dati di palaia con la sua cronologia, le impostazioni di palaia,
l'account del proprietario, la chiave di accesso di ogni app di AI, le chiavi
salvate per i componenti aggiuntivi e gli strumenti collegati, e le tue
automazioni e i tuoi webhook.

Una memoria che hai creato in una cartella tutta sua (l'opzione **Cartella**
quando ne crei una) non è in quel file. Impostazioni › Backup indica ognuna
di queste memorie con la sua cartella; di quelle cartelle fai il backup tu.

Anche ciò che un componente aggiuntivo salva per sé (per esempio un
portafoglio o una lista di titoli da seguire che tieni al suo interno) non è
in quel file: è conservato fuori dalla cartella dei dati di palaia. Resta
sulla macchina in cui si trova, quindi su una macchina nuova quel componente
parte vuoto.

**Senza una password del backup, conserva quel file come una password.**
Contiene dati privati e chiavi di accesso: chiunque lo abbia può leggere
tutto ciò che contiene e, se lo ripristina da qualche parte, usare quelle
chiavi. Tienilo in un gestore di password o su un disco cifrato, mai in un
posto semplice, condiviso o pubblico, e non mandarlo mai alla leggera per
email o in chat. Con una password del backup (sezione successiva) il file è
cifrato, e una copia è inutile senza la password.

Per scaricarne uno devi aver effettuato l'accesso alla dashboard. Se la
dashboard non chiede a nessuno di accedere (l'impostazione predefinita quando
palaia gira solo nella tua rete), Impostazioni › Backup ti offre invece
**Attiva l'accesso alla dashboard**, e mostra come scrivere lo stesso file sul
server: `palaia backup` su un'installazione semplice, oppure per
l'installazione Docker

```sh
docker exec palaia sh -c 'palaia backup --out /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz
```

Con una password del backup impostata, il file è uno `.zip`: usa
`palaia-backup.zip` al posto di `palaia-backup.tar.gz` in tutti e quattro i
punti.

Il file esce attraverso l'output del comando perché la `/tmp` del container
sta in memoria, dove `docker cp` non può leggerla.

Non fare il backup archiviando tu stesso il volume dei dati di palaia (per
esempio con `tar`). Una copia del genere contiene le chiavi salvate da
palaia e la chiave che le sblocca, non cifrate, anche quando è impostata una
password del backup; solo il backup di palaia è cifrato con essa.

Due cose restano fuori di proposito, per tenere il file più piccolo. La
parte che rende veloce la ricerca non conserva niente di suo — viene
ricostruita automaticamente dalle tue note vere nel momento in cui
un'installazione ripristinata si avvia. Il piccolo modello che palaia
scarica per trovare le note per significato (circa 90 MB) viene scaricato
di nuovo la prima volta che un'installazione ripristinata ne ha bisogno.
Lasciarle fuori non ti costa niente.

![La pagina dei backup nelle impostazioni, con il pulsante per scaricarne uno, l'avviso che il file contiene chiavi di accesso e, sotto, la password dei backup](./images/backup-download.webp)

## Cifra i tuoi backup con una password {#encrypt-your-backups-with-a-password}

In **Impostazioni › Backup › Password del backup**, scegli una password di
almeno 12 caratteri e scrivila due volte. Da quel momento ogni backup viene cifrato con essa: il download, i
backup che palaia scrive da solo nelle cartelle, e `palaia backup` sul
server. Una copia di un file del genere è inutile a chiunque non abbia la
password.

- **Se perdi la password, i suoi backup sono persi.** Nessuno può aprirli
  senza, nemmeno palaia. Tienila nel tuo gestore di password.
- **palaia non conserva la password.** Conserva una chiave che solo la
  password sblocca, ed è per questo che può scrivere backup cifrati di notte
  senza di te. Ogni backup porta con sé quella chiave bloccata, quindi per
  ripristinare, su qualsiasi macchina, ti bastano il file e la password.
- **Cambia password** chiede quella attuale. I backup fatti prima della
  modifica richiedono ancora la vecchia password.
- **L'ho dimenticata** imposta una nuova password con una nuova chiave.
  Protegge solo i nuovi backup; quelli fatti prima richiedono ancora la
  vecchia password.
- palaia chiede una password del backup prima di conservare chiavi per altri
  servizi, perché quelle chiavi sono in ogni backup.
- Una cartella chiamata `.palaia-restore-old-…` nei dati di palaia contiene i
  file di prima di un ripristino fallito in una versione precedente. I
  backup la includono. Se contiene segreti o chiavi salvati (chiavi per altri
  servizi, un token di un bot Telegram, la chiave del backup di una
  password), palaia non scrive nessun backup finché non imposti una password del backup, oppure
  finché non sposti indietro ciò che ti serve da quella cartella e la
  cancelli.

Su un server la cui dashboard non ha l'accesso, `palaia backup-password` la
imposta nel terminale (`--change` per cambiarla, `--forgot` per sostituirne
una persa; in Docker metti davanti `docker exec -it palaia`).

Un backup cifrato è un file `.zip` che contiene tre file: `key.age` (la
chiave bloccata), `backup.tar.gz.age` (i tuoi dati) e un `README.txt` che
spiega come aprirlo. Senza una password del backup non cambia niente: il
backup è lo stesso `.tar.gz` di prima.

## Fai scrivere il file a palaia {#have-palaia-write-the-file-for-you}

Per scaricare servono un browser e te. Puoi invece indicare una cartella una
volta sola e far scrivere lì a palaia esattamente lo stesso file — un disco
esterno, o una cartella sul tuo spazio di rete che la macchina su cui gira
palaia riesce a raggiungere. Niente passa dal browser, quindi la dimensione
del file non conta più.

Aggiungila a `config.yaml` nella cartella dei dati di palaia:

```yaml
backup:
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

`name` è il nome con cui indicherai quella cartella: lettere minuscole,
cifre e trattini. `path` deve essere il percorso completo come lo vede
palaia (in Docker, il percorso dentro il container; vedi sotto), e la
cartella viene creata se non c'è. `keep_last` cancella i file di backup più
vecchi in quella cartella quando sono più di quel numero; senza una riga
`keep_last`, palaia tiene i 7 più recenti. Conta ogni file
chiamato `palaia-backup-….tar.gz` o `palaia-backup-….zip`, anche uno che ci
hai messo tu, quindi dai a palaia una cartella tutta sua; gli altri file non
vengono mai toccati. Scrivi `keep_last: null` per tenerli tutti.

**palaia in Docker.** Il container di palaia vede solo i propri dati, non le
cartelle della macchina su cui gira. Prima passagli la cartella, come `/backups` dentro il container,
e scrivi `path: /backups` in `config.yaml`. palaia gira con l'ID utente
`1000` nel suo container, quindi quell'utente deve poter scrivere nella
cartella (per una cartella locale, `sudo chown 1000:1000 /mnt/nas/palaia-backups`;
per una condivisione di rete, l'opzione corrispondente della condivisione).

- **File Compose**, anche un progetto Synology: aggiungi la cartella sotto i
  `volumes:` dell'hub, poi esegui `docker compose up -d` nella cartella con
  il tuo file compose.

  ```yaml
      volumes:
        - palaia_home:/data
        - palaia_addons_control:/run/palaia-addons
        - /mnt/nas/palaia-backups:/backups
  ```

- **I comandi `docker run`** di [Installalo](/install/): rimuovi il
  container dell'hub con `docker rm -f palaia` (i tuoi dati restano nel suo
  volume), poi esegui di nuovo il suo comando aggiungendo
  `-v /mnt/nas/palaia-backups:/backups` dopo `-v palaia_home:/data`.
  Aggiungilo di nuovo ogni volta che riesegui quel comando, anche dopo un
  aggiornamento.
- **Installato con la riga `get.palaia.ai`, o con l'immagine per Raspberry
  Pi**: palaia ha già una cartella per questo,
  `/var/lib/palaia/backups/palaia` sul server, che palaia vede come
  `/backups`. Solo l'utente di palaia può scriverci. Scrivi
  `path: /backups` in `config.yaml`; non c'è niente da passare. La cartella
  resta dopo ogni aggiornamento e ogni nuova esecuzione dell'installer.
  Un'installazione fatta prima che esistesse questa cartella la riceve con
  il suo prossimo aggiornamento.

  Quella cartella è sullo stesso disco dei dati di palaia: ti protegge dagli
  errori, non dalla perdita di quel disco. Per mettere invece i file su un
  disco esterno o su una condivisione di rete, montali su quella cartella,
  scrivibili per l'ID utente `1000`, e riavvia palaia: `docker restart palaia`,
  oppure `sudo systemctl restart palaia` sul Pi. Installato con un altro
  nome tramite `PALAIA_CONTAINER_NAME`? Allora la cartella ha quel nome al
  posto dell'ultimo `palaia`.

  Un Pi scritto da un'immagine `3.0.0-rc17` o precedente non ha la cartella,
  e i suoi aggiornamenti non la aggiungono: arriva solo con un'immagine per
  Pi più recente. Fino ad allora, esegui lì il comando `docker exec palaia …`
  di [Fare il backup](#back-up), a mano o con un timer, e fagli scrivere in
  una cartella; non cancella i file vecchi come fa `keep_last`.

`config.yaml` è nel volume dei dati di palaia, in `/data/config.yaml`. Il
container non ha un editor di testo, quindi copia fuori il file, modificalo
e riscrivilo dentro:

```bash
docker exec palaia cat /data/config.yaml > config.yaml
# edit config.yaml: add the backup section, with path: /backups
docker exec -i palaia sh -c 'cat > /data/config.yaml' < config.yaml
docker restart palaia
```

Senza Docker, `path` è semplicemente la cartella su quella macchina.

Dopo il riavvio di palaia, la pagina **Impostazioni › Backup** della
dashboard elenca quella cartella, quando palaia ci ha fatto l'ultimo backup
e se è andato a buon fine, con un pulsante **Fai il backup ora** accanto. Il file va direttamente da palaia alla cartella, mai
attraverso il browser. Solo tu puoi leggerlo, fin dal primo byte, ed è
completamente sul disco prima che `keep_last` ne cancelli uno più vecchio,
quindi un'interruzione di corrente subito dopo un backup non ti lascia mai
senza.

Sulla macchina su cui gira palaia, la stessa cosa da riga di comando:

```bash
palaia backup --target nas     # one folder
palaia backup --all-targets    # every folder you've configured
palaia backup --list-targets   # which ones are configured, and how the last backup went
```

In Docker, metti davanti `docker exec palaia`, per esempio
`docker exec palaia palaia backup --target nas`.

### Backup programmati {#back-up-on-a-schedule}

Per far fare a palaia il backup da solo, aggiungi ogni quante ore, nella
stessa sezione `backup`:

```yaml
backup:
  interval_hours: 24
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

Dopo un riavvio, palaia scrive un backup in ogni cartella che hai elencato
una volta al giorno — a `24` ore di distanza; il minimo che puoi impostare è
`1`. Insieme a `keep_last`, ottieni una settimana di backup giornalieri a
rotazione che si gestisce da sola. Impostazioni › Backup mostra quando è
previsto il prossimo.

Alcune cose di cui si occupa per te:

- **I riavvii non azzerano l'orologio.** palaia ricorda quando ha fatto
  l'ultimo backup. Se era spento quando un backup era previsto, ne scrive
  uno circa un minuto dopo essere ripartito.
- **Una cartella che fallisce non ferma le altre.** Un disco scollegato
  viene segnalato, e la cartella successiva riceve comunque il suo backup.
- **Mai due alla volta.** Se premi **Fai il backup ora** mentre in quella
  cartella si sta scrivendo un backup programmato, ti viene solo detto che
  è già in corso.

Se prima eseguivi `palaia backup --all-targets` con un tuo pianificatore
(una voce di `cron` o un timer), rimuovilo appena hai impostato
`interval_hours` — due pianificatori che scrivono nella stessa cartella
nello stesso momento possono intralciarsi.

**Senza una password del backup vale lo stesso avvertimento, e a maggior
ragione:** quel file può fare le veci del tuo hub.
Usa solo un posto in cui saresti tranquillo a conservare una password — un
disco cifrato, o una condivisione che solo tu puoi leggere. Una cartella
dentro i dati salvati di palaia viene rifiutata del tutto: ogni backup
conterrebbe tutti quelli precedenti, e perdere quel disco li porterebbe via
tutti in una volta.

Se un backup fallisce — il disco non è montato, la condivisione è piena —
lo vieni a sapere subito invece di scoprirlo più tardi: Impostazioni ›
Backup mostra che cosa è andato storto accanto a quella cartella, e il
comando dice esattamente che cosa è andato storto ed esce con un errore.
Ogni backup che palaia scrive da solo o dalla dashboard genera anche un
evento, che puoi trasformare in una notifica come qualsiasi altro —
distinguendo anche uno programmato da uno che hai avviato tu.

![I backup automatici con una cartella: l'ultimo backup, il pulsante per farne uno subito e la prossima esecuzione](./images/backup-folders.webp)

## Copia le note su Git {#copy-notes-to-git}

Ogni memoria conserva le sue note con tutta la loro cronologia. palaia può
copiarla in un repository Git di tua proprietà, per esempio un repository
privato su GitHub, così una copia delle tue note vive anche altrove. Lì vanno
solo le note: niente chiavi, niente password, nessuna delle impostazioni di
palaia. Per questo può andare su un servizio ospitato, quando un backup
completo non dovrebbe.

Serve l'accesso alla dashboard: solo un proprietario che ha effettuato
l'accesso può configurarlo, perché il token di accesso inserito qui può
scrivere nel tuo repository.

1. Crea un repository privato **vuoto**, e un token di accesso che possa
   scriverci. Su GitHub: un fine-grained token per quel solo repository con
   **Contents: read and write**.
2. Nella dashboard apri **Impostazioni › Backup**. Nella scheda **Copia le
   note su Git**, scegli **Configura** accanto alla memoria.
3. Inserisci l'indirizzo HTTPS del repository (per esempio
   `https://github.com/you/notes.git`), un branch (`main` va bene) e il
   token. Per GitHub lascia vuoto il nome utente; alcuni altri host vogliono
   il nome del tuo account insieme al token. **Salva.**
4. **Copia ora.**

Da quel momento le note vengono copiate ogni volta che premi **Copia ora**,
e con ogni backup programmato, se ne hai configurato uno (vedi sopra). La
copia va in una sola direzione, da palaia al repository: palaia non prende
mai modifiche da lì.

- **Il token viene salvato cifrato** nell'archivio dei segreti di palaia e
  non viene più mostrato. Per sostituirlo, premi la matita (**Modifica**) e
  scrivine uno nuovo; lascia vuoto il campo per tenerlo.
- **Solo HTTPS.** Un indirizzo `http://`, un indirizzo SSH (`git@…`) o un
  indirizzo con dentro una password viene rifiutato.
- **Niente viene mai sovrascritto.** Se il branch ha già dei commit che non
  vengono da questa memoria, la copia si ferma e lo dice. Usa un repository
  vuoto, o un branch in cui scrive solo questa memoria.
- **Smetti di copiare** dimentica l'indirizzo e cancella il token. Ciò che è
  già stato copiato resta nel tuo repository.
- **Un token salvato con rc15 o rc16** con cui è configurato anche un server
  esterno o un bot Telegram non viene usato per nessuno dei due finché non
  dici di chi è: la riga della memoria in **Copia le note su Git** te lo
  chiede, con **È di questa copia** ed **È dello strumento**.

## Ripristino {#restore}

Il ripristino è fatto di qualche passaggio manuale invece che di un
pulsante, di proposito — riportare indietro un download completo come
questo è un'azione più grossa e più rara di qualsiasi altra cosa che la
dashboard fa ogni giorno, ed è più sicuro farla con attenzione che farla
partire per sbaglio da una pagina web.

L'idea in tre passaggi: **ferma palaia, sostituisci i suoi dati salvati con
ciò che c'è nel tuo download, riavvialo.**

### Dove sono i dati di palaia {#where-palaias-data-is}

I passaggi qui sotto ripristinano nel volume Docker `palaia_home`, il nome
che usano l'installer e i comandi `docker run`. Compose ci mette davanti il
nome del suo progetto: se avviato da `palaia/v3/deploy`, i dati di palaia
sono in `deploy_palaia_home`. Ripristinare lì in `palaia_home` riempirebbe
un volume nuovo e vuoto, e palaia partirebbe con i vecchi dati senza alcun
errore. Chiedi prima a Docker il nome vero, finché il container di palaia
esiste ancora:

```bash
docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}'
```

Se non stampa niente, il container non c'è già più: `docker volume ls`
elenca i volumi, e quello di palaia è quello che finisce con `palaia_home`.
Usa quel nome ovunque un passaggio qui sotto dice `palaia_home`.

### Un backup cifrato (`.zip`) {#an-encrypted-backup-zip}

Il comando `restore` di palaia chiede la password del backup, la controlla
prima di toccare qualsiasi cosa e scompatta il backup nei dati di palaia.
Esegui questi comandi dalla cartella in cui si trova il file:

```bash
docker rm -f palaia

docker run --rm -it \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  --entrypoint palaia \
  ghcr.io/byte5ai/palaia:stable \
  restore /backup/palaia-backup-YOUR-FILE.zip --into /data --replace
```

`--replace` cancella prima i dati attuali di palaia, e solo dopo che la
password è stata accettata: una password sbagliata non cambia niente. Se il
ripristino viene interrotto mentre sostituisce i dati (terminato, o per
un'interruzione di corrente), il ripristino successivo, il backup
successivo o il prossimo avvio di palaia lo porta a termine, quindi la
cartella contiene o i dati vecchi o l'intero backup, mai un miscuglio. Un
backup avviato durante un ripristino si ferma con un messaggio. Poi riavvia
palaia
nel modo in cui l'hai installato: `curl -fsSL https://get.palaia.ai | sh` per
l'installer, il comando `docker run -d …` qui sotto per l'installazione con
una riga, oppure `docker compose up -d` per il file compose. Con il file
compose, fermalo con `docker compose down` invece di `docker rm -f palaia`,
e usa il nome del suo volume dei dati al posto di `palaia_home` (vedi
[Dove sono i dati di palaia](#where-palaias-data-is)).

**Senza palaia**, lo strumento gratuito [age](https://age-encryption.org)
apre il file su qualsiasi computer, con la password del backup:

```bash
unzip palaia-backup-YOUR-FILE.zip
age -d -i key.age -o backup.tar.gz backup.tar.gz.age
```

age chiede la password del backup. `backup.tar.gz` è allora un backup
normale, e i passaggi qui sotto lo ripristinano, con `backup.tar.gz` come
nome del file.

### Un backup senza password (`.tar.gz`) {#a-backup-without-a-password-targz}

Se hai installato su un server con `curl -fsSL https://get.palaia.ai | sh`:

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

curl -fsSL https://get.palaia.ai | sh
```

L'ultima riga è di nuovo l'installer: avvia palaia con le stesse
impostazioni di prima e mantiene i dati ripristinati. Ricorda le scelte
della tua prima installazione, come tenere palaia privato con
`PALAIA_CLOUD=0`, quindi basta la riga semplice.

Hai avviato palaia da zero con `PALAIA_FRESH=1` (vedi
[Installalo](/install/#update-or-start-fresh))? Il suo backup dei vecchi
dati è in `/var/backups/palaia/`, con il nome
`palaia-backup-<date>T<time>Z.tar.gz`, e solo root può leggerlo. Si
ripristina con gli stessi passaggi: eseguili come root (`sudo -i`) da quella
cartella, con il nome di quel file al posto di
`palaia-backup-YOUR-FILE.tar.gz`. Con una password del backup impostata è
invece uno `.zip`, cifrato come ogni altro backup, e si ripristina come
descritto in [Un backup cifrato](#an-encrypted-backup-zip), con la password.
Il `restore` di palaia gira con l'utente di palaia, che non può leggere
quella cartella, quindi prima copia fuori il file per lui ed esegui quei
passaggi da `/tmp`:

```bash
sudo install -o 1000 -g 1000 -m 600 \
  /var/backups/palaia/palaia-backup-YOUR-FILE.zip /tmp/
cd /tmp
```

Se hai installato con il comando di una riga di [Installalo](/install/):

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
```

Il supervisore dei componenti aggiuntivi (`palaia-addons`) non viene toccato
da `docker rm -f palaia`; deve solo essere in esecuzione. Se hai rimosso
anche quello, riavvialo con il secondo comando di [Installalo](/install/).

Quell'ultimo comando è quello per Linux. Con Docker Desktop
(macOS/Windows), riavvialo invece con il comando per Docker Desktop di
[Installalo](/install/) — lo stesso, con `-p 8420:8420` al posto della riga
`--network host`.

<!-- rc-channel-note -->
> **Release candidate:** finché `3.0.0` non è definitiva non esiste ancora
> un'immagine `stable`. Dove un comando o un file in questa pagina dice
> `ghcr.io/byte5ai/palaia:stable`, per ora usa
> `ghcr.io/byte5ai/palaia:beta`.

Se hai installato con il file docker-compose, le prime righe cercano il
nome del suo volume dei dati (vedi
[Dove sono i dati di palaia](#where-palaias-data-is)):

```bash
cd palaia/v3/deploy     # the folder with your docker-compose.yml
VOLUME=$(docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
echo "$VOLUME"          # for example deploy_palaia_home
docker compose down

docker run --rm \
  -v "$VOLUME":/data \
  -v "$HOME/Downloads":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker compose up -d
```

`"$HOME/Downloads"` è la cartella in cui si trova il tuo file di backup;
cambiala se l'hai salvato altrove. Esegui questi comandi dalla cartella con
il tuo file compose, così `docker compose` lo trova.

Sostituisci `palaia-backup-YOUR-FILE.tar.gz` con il nome vero del file che
hai scaricato; per le altre installazioni, esegui i passaggi dalla cartella
in cui l'hai salvato. Il `chown` restituisce i file all'utente con cui gira palaia (`1000`); senza,
palaia non riesce ad aprire i suoi database dopo il ripristino da un backup
più vecchio.

Apri la dashboard appena è di nuovo attiva — tutto dovrebbe apparire
esattamente com'era quando hai fatto il backup, compresi i tuoi strumenti
collegati. Fa eccezione ciò che i componenti aggiuntivi hanno salvato per sé,
che non è in nessun backup (vedi [Fare il backup](#back-up)).

I componenti aggiuntivi che girano sul server di palaia tornano da soli:
palaia scarica di nuovo ognuno e lo avvia esattamente nella versione che hai
approvato, con le stesse impostazioni e sullo stesso percorso di rete. Per
questo il server ha bisogno di internet, e può richiedere qualche minuto.
Intanto **Componenti aggiuntivi › Installati** dice che cosa sta facendo
palaia. Se un componente non si può scaricare o avviare, lì c'è il motivo, e
palaia riprova da solo. Un componente che palaia non può avviare esattamente
come l'hai approvato resta spento, e nello stesso punto c'è scritto che cosa
fare.

Su una macchina nuova di zecca funziona allo stesso modo:
installa prima palaia lì (così esiste la posizione vuota per i dati
salvati), poi esegui i passaggi di ripristino su quella, prima di collegare
qualsiasi cosa.

## Non ancora supportato {#not-yet-supported}

Il ripristino caricando un file direttamente dalla dashboard non è ancora
disponibile — i passaggi offline qui sopra sono l'unica via di ritorno in
questa release.

Un backup completo può andare solo in una cartella (un disco locale o una
condivisione montata). Altri tipi di destinazione, come un bucket di
archiviazione cloud, non ci sono.

Per ripristinare da una cartella in cui ha scritto palaia, usa il file
`palaia-backup-*` più recente lì dentro (`.zip` con una password del
backup, `.tar.gz` senza) — è lo stesso tipo di file che ti dà il pulsante
**Scarica il backup**, e i passaggi qui sopra funzionano senza modifiche.
