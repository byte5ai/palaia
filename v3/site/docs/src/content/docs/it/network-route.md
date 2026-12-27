---
title: Scegliere come palaia raggiunge internet
description: Fai passare palaia, i suoi componenti aggiuntivi e gli strumenti di AI del tuo server da un proxy o da un nodo di uscita della tua rete Tailscale, per tutti insieme o uno per uno, e verifica che ognuno lo usi davvero.
translated_from:
  _frontmatter: "fe8c1c1175"
  _intro: "b980009446"
  choose-a-route: "671e496c50"
  a-proxy: "07164d335c"
  a-tailscale-exit-node: "74fb6283be"
  a-different-route-for-one-part: "796b3acde4"
  what-always-stays-direct: "693cd5776a"
  check-that-it-works: "1c12d8df41"
  if-palaia-asks-for-the-password-again: "d25d17a173"
  let-your-ai-change-the-route: "ba45379da4"
  what-the-route-does-not-cover: "4dadde427b"
  the-browser-add-on: "c9a95005b8"
---

palaia si collega a internet per molte cose: cercare aggiornamenti, caricare
il catalogo dei componenti aggiuntivi, la tua messaggistica e i tuoi webhook, i
componenti aggiuntivi stessi e gli strumenti di AI del tuo server. Di solito
tutto questo usa la connessione propria di questo server, e alla maggior parte
dei server non serve altro.

In **Impostazioni › Percorso di rete** puoi far passare questo traffico in un
altro modo:

- tramite un **proxy**, per una rete aziendale che fa uscire il traffico solo
  da lì;
- tramite un **nodo di uscita Tailscale**, un dispositivo della tua rete
  Tailscale che inoltra il traffico, per esempio un router a casa o in
  ufficio. Usalo per servizi che rifiutano o limitano le richieste dai data
  center, o per uscire da un indirizzo fisso e noto.

Scegli un percorso per tutto il server e, dove ti serve, un altro per una
singola parte di palaia.

![La pagina del percorso di rete nelle impostazioni, con il proxy scelto come percorso per tutto il server e, sotto, il campo per il suo indirizzo](./images/network-route.webp)

## Scegliere un percorso {#choose-a-route}

In **Percorso di tutto il server** scegline uno fra tre:

| Percorso | Cosa succede |
|---|---|
| La connessione propria di questo server | palaia si collega come fa il server stesso (l'impostazione predefinita). |
| Proxy | Tutto passa dal proxy che indichi. |
| Nodo di uscita Tailscale | palaia entra nella tua rete Tailscale come dispositivo a sé e fa passare il traffico dal nodo di uscita che indichi. |

Con la connessione propria di questo server, palaia continua a usare un
proxy impostato nel suo ambiente (`HTTPS_PROXY`).

Poi compila quello che serve al percorso e premi **Salva**. palaia lo applica
subito: i componenti aggiuntivi che cambiano percorso si riavviano una volta.

### Un proxy {#a-proxy}

- **Indirizzo del proxy** inizia con `http://` o `socks5://`, seguito da host e
  porta, come `http://proxy.example.com:3128`. Non mettere nome utente né
  password nell'indirizzo.
- **Nome utente** e **Password** solo se il proxy li chiede. palaia conserva la
  password nel suo archivio dei segreti e non la mostra mai più; scrivine una
  nuova per sostituirla, oppure premi il pulsante a forma di cestino
  (**Rimuovi password**).
- La password appartiene all'indirizzo del proxy e al nome utente con cui l'hai
  salvata; palaia non la invia mai a un altro proxy. Quando cambi uno dei due,
  la pagina cancella la password già scritta e la chiede di nuovo, oppure
  scegli di continuare senza. Cambia quindi prima l'indirizzo, poi scrivi la
  password.

### Un nodo di uscita Tailscale {#a-tailscale-exit-node}

- **Nodo di uscita** è il nome del dispositivo o il suo indirizzo IP Tailscale.
  Prima consentilo come nodo di uscita nella console di amministrazione di
  Tailscale.
- **Chiave di autenticazione Tailscale**: creala nella console di
  amministrazione di Tailscale, in **Settings › Keys**. A palaia serve una
  volta, per entrare nella tua rete, e la conserva nel suo archivio dei
  segreti.
- La chiave di autenticazione appartiene al nodo di uscita con cui l'hai
  salvata. Quando cambi il nodo di uscita, la pagina cancella la chiave già
  scritta e la chiede di nuovo, oppure scegli di continuare senza.

Il dispositivo di palaia nella tua rete inoltra solo il traffico di palaia. Il
server stesso, e Tailscale se gira sul server, mantengono i propri percorsi.

## Un percorso diverso per una parte {#a-different-route-for-one-part}

In **Percorso per componente** ogni parte di palaia ha la sua riga:

- **palaia** stesso: aggiornamenti, il catalogo dei componenti aggiuntivi,
  messaggistica, webhook, destinazioni agente, server collegati e accessi;
- ogni **strumento di AI** del tuo server, compresi il suo accesso e la sua
  installazione;
- ogni **componente aggiuntivo** installato.

Ogni parte usa il percorso di tutto il server, a meno che tu non scelga per lei
**Connessione propria**, **Proxy** o **Nodo di uscita**. C'è un proxy e un
nodo di uscita per server; una riga sceglie solo quale dei due usa. Così puoi,
per esempio, lasciare palaia sulla sua connessione propria e far passare un
solo strumento di AI dal nodo di uscita.

## Cosa resta sempre diretto {#what-always-stays-direct}

Gli indirizzi delle tue reti non passano mai dal percorso: il server stesso,
la tua rete di casa o dell'ufficio e la tua rete Tailscale (indirizzi da
`10.x`, da `172.16.x` a `172.31.x`, `192.168.x` e da `100.64.x` a
`100.127.x`, gli indirizzi IPv6 locali, nomi senza punto come `nas` e nomi
che finiscono in `.local`, `.lan`, `.internal`, `.home.arpa` o `.ts.net`). Un server collegato o un webhook nella tua rete
continua a funzionare come prima.

## Verificare che funzioni {#check-that-it-works}

**Stato del percorso**, in cima alla pagina, mostra il proxy e il nodo di
uscita: se palaia riesce a raggiungerli e da quale indirizzo esce palaia.
**Verifica ora** riprova subito.

Ogni riga in **Percorso per componente** dice come va quella parte:

| Stato | Significato |
|---|---|
| Funziona | Il suo traffico passa dal percorso; la riga mostra l'indirizzo da cui esce. |
| Non funziona | Il percorso è impostato, ma in questo momento non funziona. La riga dice perché. |
| Non ancora verificato | palaia non ha ancora verificato questa parte. |
| Ancora nessun traffico sul percorso | Il percorso è impostato, ma da allora la parte non si è collegata a niente. |
| Ignora il percorso | È stata eseguita da quando il percorso è impostato, ma niente del suo traffico è passato da lì. Compare anche per un componente aggiuntivo che non usa le impostazioni del proxy: su un percorso non ha accesso a internet. |
| Non imposto su questo server | Questo server non può vincolarla al percorso, quindi potrebbe ancora collegarsi direttamente. |

Una parte impostata su un proxy o un nodo di uscita non ripiega mai sulla
connessione propria di questo server. Se il percorso non funziona, quella
parte resta offline finché non funziona, e la pagina lo dice. Vale anche per un
componente aggiuntivo che avvii tu con Docker: resta offline finché palaia non
lo ha messo sul suo percorso, entro un minuto circa.

Uno strumento di AI è vincolato al suo percorso: può collegarsi solo al
percorso e a palaia stesso. Serve un kernel Linux 6.7 o più recente; su uno più
vecchio la sua riga dice **Non imposto su questo server**.

**Impostazioni › Strumenti di AI** lo mostra anche per ogni strumento e dice
quando il suo percorso non funziona.

## Se palaia chiede di nuovo la password {#if-palaia-asks-for-the-password-again}

palaia riprende la password del proxy e la chiave di autenticazione Tailscale di
una versione precedente una sola volta, al primo avvio dopo l'aggiornamento. Se
torni alla versione precedente, lì ne cambi una e aggiorni di nuovo, o se hai
usato una versione di prova, palaia non può sapere a quale indirizzo appartiene.
Allora non la usa, e la pagina dice **Scrivi di nuovo la password del proxy** o
**Scrivi di nuovo la chiave di autenticazione Tailscale**. Scrivila per
l'indirizzo mostrato, oppure scegli di continuare senza.

Un backup conserva entrambe insieme al loro indirizzo. Se lo ripristini con una
versione precedente di palaia, quella versione non trova nessuna delle due;
scrivile lì di nuovo.

## Lasciare che la tua AI cambi il percorso {#let-your-ai-change-the-route}

La tua app di AI può leggere e cambiare il percorso con gli strumenti delle
impostazioni, come ogni altra impostazione (vedi
[Fai gestire palaia alla tua AI](/manage-palaia/)): chiedile, per esempio,
"fai passare gli strumenti di AI del mio server palaia dal proxy". Imposta la
password del proxy e la chiave di autenticazione Tailscale come segreti, mai
come impostazione, così non compaiono mai in una risposta.

Prima di cambiare l'indirizzo del proxy, il nome utente o il nodo di uscita,
rimuove la password o la chiave salvata per i precedenti e poi salva quella
nuova. Se nel frattempo qualcun altro ha cambiato il percorso, né la pagina
della dashboard né la tua AI salvano o rimuovono nulla; la pagina ti mostra
prima le impostazioni attuali.

## Cosa il percorso non copre {#what-the-route-does-not-cover}

- **Scaricare componenti aggiuntivi e aggiornamenti.** Docker li scarica da sé
  e segue la propria impostazione del proxy, non questa.
- **Installare palaia.** Il comando di installazione gira prima di palaia.
- **Il traffico proprio del server.** I programmi sul server che palaia non ha
  avviato mantengono la connessione del server.
- **I programmi dei server collegati.** Se palaia avvia un server collegato
  come programma sul server, questo riceve le impostazioni del proxy del
  percorso, ma palaia non può vincolarlo: un programma che le ignora si
  collega direttamente.

## Il componente aggiuntivo browser {#the-browser-add-on}

Il [browser](/marketplace/#the-browser) prima aveva una sua impostazione del
percorso. Ora segue questa pagina come ogni altro componente aggiuntivo. Un
percorso che avevi impostato lì è stato spostato qui una volta: la riga del
browser in **Percorso per componente** lo mostra, e il suo proxy o nodo di
uscita ha compilato i campi qui sopra se erano ancora vuoti. Il vecchio
dispositivo del browser nella tua rete Tailscale non viene più usato; puoi
rimuoverlo nella console di amministrazione di Tailscale.
