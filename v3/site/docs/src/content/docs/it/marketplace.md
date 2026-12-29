---
title: Componenti aggiuntivi
description: Aggiungi un nuovo strumento a tutte le app di AI collegate in un colpo solo, da un catalogo da sfogliare, con un passaggio di consenso prima che venga installato qualsiasi cosa.
translated_from:
  _frontmatter: "9671039d86"
  _intro: "92068fc22f"
  browsing-and-installing: "fa5797ae09"
  changing-a-tools-settings: "e2d62c862f"
  tools-you-sign-in-to: "f6a5783578"
  a-few-kinds-one-list: "90bec81d9a"
  keeping-tools-current: "f9f44d4301"
  new-add-on-versions-without-a-palaia-update: "cfdf1471f9"
  memory: "689c12a307"
  the-browser: "1d2758d521"
  finance: "35994a5975"
  x: "69c164c701"
  phone-beta: "1baa40e328"
  if-nothing-here-fits: "39d0e49f9e"
---

La tua memoria è un tipo di strumento che un'AI può usare. In **Componenti aggiuntivi**
ne aggiungi altri: una ricerca web, un gestore di progetti, un esecutore di codice,
qualsiasi cosa qualcuno abbia confezionato per palaia. Il vantaggio di aggiungerlo qui
invece che in ogni app è che tutte le app di AI che hai collegato lo ricevono subito,
così come condividono già la tua memoria.

## Sfogliare e installare {#browsing-and-installing}

La pagina **Componenti aggiuntivi** della dashboard mostra per prima cosa ciò che hai
installato, e **Sfoglia** elenca ciò che è disponibile. Ogni voce dice cosa fa, chi
l'ha pubblicata (quando si sa) e da dove viene. palaia ha verificato i propri componenti
aggiuntivi (Browser, Finance, X e, in beta, Telefono); non è una garanzia su ciò che lo
strumento fa una volta in funzione. Non portano alcun segno, lo porta solo ciò che viene
da altrove. Un componente di un
elenco che il tuo server segue è segnato **Dal tuo elenco di componenti aggiuntivi**, uno che hai
aggiunto tu **Aggiunto da te**. palaia garantisce solo per i propri componenti, quindi
installando uno degli altri due vedi prima un avviso "Non verificato da palaia". I nomi,
le descrizioni e le impostazioni dei componenti di palaia compaiono nella lingua della
dashboard, e la ricerca li trova anche in quella lingua.

In **Sfoglia**, ogni scheda di componente ha un pulsante **Installa**; uno che
hai già installato è segnato **Installato** e ha invece **Gestisci**. Per skill,
plugin ed estensioni di Claude Desktop il pulsante si chiama **Configura** e ti
porta alla pagina App di AI. Il pulsante apre la conferma sulla scheda stessa, quindi nessuna
installazione avviene di nascosto. Dice in parole semplici dove gira il componente o
a quale host si collega e di cosa ha bisogno (accesso a internet, un accesso con
account), e chiede solo le impostazioni di cui non può fare a meno. Confermi tu con
**Installa ora** prima che venga aggiunto qualcosa. Tutto il resto lo cambi dopo: le
altre impostazioni con il pulsante a ingranaggio nella scheda **Installati**, e quali
app di AI lo ricevono nei [set di strumenti](/access/#tool-sets). Un componente nuovo è
nel set standard. Per un componente che palaia non ha verificato, la conferma mostra
anche la versione esatta (immagine del container) o l'indirizzo completo. Dopo l'installazione, la pagina dice se il componente gira, sta ancora partendo o non è
ancora in nessun set di strumenti.

Sfoglia elenca i componenti aggiuntivi ufficiali di palaia, cioè [Browser](#the-browser),
[Finance](#finance) e [X](#x), e gli strumenti che hai aggiunto a mano (vedi [Se qui non
c'è niente di adatto](#if-nothing-here-fits)). Se chi gestisce il tuo server l'ha
impostato per seguire un elenco verificato di componenti aggiuntivi, Sfoglia mostra
anche quelli di quell'elenco, dopo quelli di palaia; per un componente aggiuntivo che
compare in entrambi, viene mostrata la voce di palaia.

palaia non elenca i server del registro MCP pubblico. Il registro contiene decine di
migliaia di voci, nessuno riesce a orientarsi tra di esse e per la maggior parte non vale la
pena installarle. Uno strumento da lì si può comunque aggiungere a mano.

Se la versione, l'indirizzo, l'accesso o la provenienza di un componente aggiuntivo sono
cambiati dopo che hai guardato, palaia non installa nulla, ti mostra che cosa
installerebbe ora e ti fa confermare di nuovo.

![Il componente aggiuntivo Browser prima dell'installazione: dove gira, di cosa ha bisogno e il pulsante per installarlo](./images/marketplace-install.webp)

Se uno strumento ha bisogno di qualcosa da te per funzionare, come una chiave di un
account o l'ID di un progetto, la dashboard crea un semplice modulo a partire da ciò di cui
lo strumento dichiara di aver bisogno. Tutto ciò che di solito chiameresti un segreto
viene conservato a parte e cifrato. palaia lo consegna solo a quello strumento, o al
servizio a cui lo strumento si collega, e non lo mostra mai più né a te né alle tue app
di AI. Se togli la spunta a un servizio prima di confermare, ciò che hai inserito per
esso viene scartato.

Nella scheda **Installati**, ogni componente mostra quanti strumenti offre e la sua
versione finché gira (se non gira, il motivo indicato dall'hub). Mostra il suo percorso
solo quando non è la connessione propria del server, e quali set di strumenti lo hanno,
a meno che sia solo quello standard. Se nessun set di strumenti lo ha, compare un
avviso. **Impostazioni** è un pulsante a forma di ingranaggio e **Rimuovi** un pulsante
a forma di cestino; i loro nomi compaiono come suggerimento.

Rimuovere un componente cancella il suo container, i suoi strumenti e le chiavi che hai
inserito per esso, ma **tiene i suoi dati sul server** per impostazione predefinita
(Finance: portafoglio e liste di osservazione; Browser: i suoi accessi). Se installi di
nuovo il componente, sono di nuovo lì. La finestra di rimozione ha una casella **Elimina
anche i suoi dati … per sempre** se vuoi che spariscano anche quelli. I dati conservati
sono elencati nella scheda Installati sotto **Dati conservati**, con **Installa di
nuovo** e un pulsante cestino per eliminarli per sempre.
Se il componente è stato installato o rimosso di nuovo mentre una finestra di
rimozione era aperta, palaia non elimina nulla e mostra l'elenco attuale.

Solo lo stesso componente dalla stessa fonte riceve di nuovo i dati, in qualunque
versione. Se un altro componente dovesse usare lo stesso posto, o palaia non sa di chi
sono i dati, l'installazione si ferma e dice quali dati sono di intralcio; se non ti
servono più, eliminali in **Dati conservati** e installa di nuovo. I backup di
palaia non contengono i dati dei componenti. Dopo averne ripristinato uno, palaia
controlla quindi se i dati sul server sono ancora quelli del componente. Se non lo
sono, non li usa e non li elimina: compaiono in **Dati conservati** e decidi tu.

## Cambiare le impostazioni di uno strumento {#changing-a-tools-settings}

Non devi mai rimuovere uno strumento per cambiare ciò che hai inserito. Nella scheda
**Installati**, clicca sul pulsante a ingranaggio **Impostazioni** dello strumento: si apre un modulo
con tutte le sue impostazioni, compilato con le tue scelte attuali. Di una chiave o di una password
si vede solo che ne è salvata una, mai il suo valore. Lascia vuoto il campo per tenerla,
scrivine una nuova per sostituirla, oppure spunta **Rimuovi il valore salvato**. Poi clicca
su **Salva impostazioni**.

- Uno strumento che gira in un proprio container si riavvia con le nuove impostazioni e
  tiene i suoi dati salvati: un portafoglio titoli, gli accessi del browser.
- Uno strumento che si collega a un indirizzo usa le nuove impostazioni a partire dalla
  sua prossima richiesta.
- Se lo strumento non parte con le nuove impostazioni, palaia lo riavvia con quelle
  precedenti e ti dice perché. Un riavvio o un'interruzione di corrente a metà non lascia
  mai un miscuglio di vecchio e nuovo: palaia completa o annulla la modifica quando
  riparte.
- Una chiave che hai sostituito o rimosso viene cancellata non appena le nuove
  impostazioni sono attive.

Un'app di AI a cui hai permesso di [gestire palaia](/manage-palaia/) può fare lo stesso,
per esempio "Disattiva Alpha Vantage nel componente aggiuntivo Finance". Ti dice cosa
cambierebbe prima di farlo. Inserisci le chiavi nella dashboard e non in una chat. Le
impostazioni di uno strumento a cui hai fatto l'accesso puoi cambiarle solo tu, nella
dashboard.

## Strumenti a cui accedi con il tuo account {#tools-you-sign-in-to}

Alcuni strumenti su internet non usano una chiave: ci accedi invece con il tuo account,
sulla loro pagina. palaia se ne accorge prima che tu ne installi uno e ti avvisa che
seguirà un accesso. Subito dopo l'installazione, fai clic su **Accedi**: la pagina del
servizio si apre in una nuova scheda. palaia chiede l'accesso indicato dal servizio; in
**Avanzato** puoi consentire di meno.

- Se palaia è raggiungibile da internet, oppure hai aperto la dashboard in HTTPS
  (basta un indirizzo che funziona solo nella tua rete), palaia continua da sola
  appena hai consentito l'accesso.
- Altrimenti, dopo che hai consentito l'accesso, il browser finisce su una pagina di
  errore. È previsto: copia l'indirizzo di quella pagina e incollalo nella finestra di
  dialogo.

Se la pagina del servizio rifiuta l'indirizzo di ritorno di palaia, scegli **Incolla
invece l'indirizzo** nella finestra di dialogo.

palaia conserva l'accesso cifrato sul tuo server, lo rinnova da solo e non lo mostra
mai. Se il servizio lo termina, lo strumento mostra **Accesso necessario** nella scheda
Installati e i suoi strumenti si fermano finché non accedi di nuovo; se chiede più
accesso, lo strumento mostra **Chiede più accesso** e non cambia nulla finché non sei
d'accordo. Chiunque usi lo strumento tramite palaia (ogni app di AI, ogni persona che hai
collegato, gli agenti di palaia stessi) agisce come te presso quel servizio, con
l'accesso che hai consentito.

Per terminarlo, clicca su **Esci** sullo strumento. palaia dimentica l'accesso e gli
strumenti di quello strumento si fermano finché non accedi di nuovo. Il servizio stesso
non viene avvisato: per ritirare l'accesso che lì hai dato a palaia, rimuovilo nelle
impostazioni del tuo account presso il servizio.

Alcuni servizi non permettono a palaia di registrarsi da solo. La finestra di dialogo
mostra allora un indirizzo di ritorno: registra tu palaia presso il servizio, dagli
quell'indirizzo e inserisci l'ID client (e il segreto, se ne hai ricevuto uno) che ti
fornisce.

## Tipi diversi, un solo elenco {#a-few-kinds-one-list}

Gli strumenti arrivano in forme diverse, e la pagina Componenti aggiuntivi nasconde la
differenza dove può:

- Alcuni si collegano a un indirizzo da qualche altra parte su internet: installarne
  uno significa solo dire al tuo hub dove si trova.
- Un programma che gira sul tuo server senza container non si installa da Componenti
  aggiuntivi. Un'app di AI a cui hai permesso di [gestire palaia](/manage-palaia/) può
  collegarlo come server esterno, che poi palaia avvia e ferma per te.
- Alcuni arrivano come immagine di container, come il [browser](#the-browser) di palaia.
  Ognuno gira in un proprio container, che il supervisore dei componenti aggiuntivi di
  palaia (`palaia-addons`, avviato accanto a palaia da ogni metodo di installazione)
  avvia e ferma. È fissato alla build esatta che hai approvato, ha il suo spazio di
  archiviazione e la sua rete, non apre nessuna porta sul tuo server e raggiunge internet
  solo se dichiara di averne bisogno. Rimuoverlo cancella il suo container, i suoi
  strumenti e le chiavi che hai inserito per esso; i suoi dati restano, a meno
  che tu scelga di eliminarli (vedi [Sfogliare e
  installare](#browsing-and-installing)). Se palaia dice che il supervisore dei componenti aggiuntivi
  non è in funzione, ripeti l'installazione seguendo le istruzioni attuali: palaia
  installato prima di `3.0.0-rc15` partiva senza l'aiutante.
- Alcuni sono materiale didattico invece di un programma in funzione: un pacchetto di
  istruzioni che l'AI di un client legge per lavorare meglio con la tua memoria (lo
  stesso tipo di cosa descritto nelle sezioni "insegnargli a consultare e salvare da solo"
  di [Collega la tua AI](/connect/)). Componenti aggiuntivi elenca anche questi e ti
  indica dove aggiungerli.

Qualunque sia il tipo, una volta installato compare in ogni app di AI la cui connessione
ha il permesso di vederlo.

## Tenere aggiornati gli strumenti {#keeping-tools-current}

Quando viene pubblicata una nuova versione di un componente aggiuntivo che gira in un
proprio container, la dashboard ci mostra sopra un avviso di aggiornamento invece di
aggiornare qualcosa da sola: decidi tu quando, e prima che cambi qualcosa si ripete lo
stesso passaggio di consenso. Anche la Panoramica indica quali componenti aggiuntivi
hanno un aggiornamento in attesa, finché non li aggiorni o nascondi l'avviso; una
versione più nuova lo fa ricomparire. Uno strumento che si collega solo a un indirizzo non riceve
avvisi di aggiornamento; lo aggiorna chi lo gestisce, a quell'indirizzo.

La conferma mostra l'accesso che riceve la nuova versione. Dice che le tue
impostazioni restano come sono, oppure nomina quelle che la nuova versione non usa
più (palaia le cancella), quelle che conserverebbe in modo diverso e quelle nuove
che devi impostare dopo. Avvisa anche se palaia non ha verificato la nuova versione.
Un'impostazione che la nuova versione conserva in modo diverso (per esempio una
chiave diventata un'impostazione normale) non si può trasferire: solo in questo caso,
rimuovi lo strumento e installalo di nuovo. Per un componente aggiuntivo che gira in un
proprio container, la conferma mostra anche la nuova versione, e lo dice quando arriva
da una fonte diversa da prima. L'immagine esatta è a un clic, e viene mostrata subito
quando la fonte è cambiata, quando la versione da sola non mostra cosa è cambiato o
quando palaia non ha verificato il componente aggiuntivo. Prima dell'aggiornamento
il componente aggiuntivo ha dieci secondi per salvare ciò che sta facendo e, se la nuova
versione non parte, palaia riavvia quella precedente con esattamente i diritti, le porte
e le impostazioni che avevi approvato, e te lo dice. Un'installazione o un aggiornamento
che fallisce a metà rimette a posto ciò che ha cambiato, e rimuovere un componente
aggiuntivo cancella anche le chiavi che hai inserito per esso. Un'installazione o un
aggiornamento interrotto a metà da un riavvio o da un'interruzione di corrente viene
completato o annullato quando palaia riparte. Un aggiornamento che fallisce tiene
aperta la sua finestra, con il motivo e una nuova conferma, pronta per riprovare. Se palaia non riesce
a caricarne una nuova, la finestra dice anche questo e propone **Verifica di nuovo**. Un
componente aggiuntivo la cui versione in
funzione non hai approvato non viene collegato, e palaia ti dice cosa fare.

## Nuove versioni dei componenti senza aggiornare palaia {#new-add-on-versions-without-a-palaia-update}

I componenti aggiuntivi di palaia (Browser, Finance, X e, in beta, Telefono) arrivano con un
catalogo: quale versione di ogni componente palaia offre e quali
impostazioni chiede. Il tuo server carica online il catalogo attuale di
palaia, circa una volta all'ora mentre usi la pagina **Componenti
aggiuntivi**, quindi una nuova versione di uno di questi componenti compare
come aggiornamento senza aspettare la prossima versione di palaia.

- palaia verifica la firma del catalogo prima di usarlo. Un catalogo che
  palaia non ha firmato, più vecchio di quello che il tuo server ha già, o
  che punta a un componente che palaia non pubblica non viene usato.
- **Sfoglia** mostra una riga sul catalogo solo quando qualcosa non va: il
  catalogo non si è potuto caricare (per esempio senza internet) o alcune
  versioni sono state trattenute. Allora mostra il catalogo che il tuo server
  ha caricato per ultimo, o quello arrivato con la tua versione di palaia, e
  un pulsante **Verifica di nuovo**. Il
  motivo è ripiegato in quell'avviso, sotto **Per chi amministra il server**. Da un catalogo che palaia non ha
  potuto verificare non si installa nulla.
- Un'app di AI a cui hai permesso di [gestire palaia](/manage-palaia/) può
  anche ricaricare il catalogo e ti dice da dove viene l'elenco.
- Il catalogo viene caricato attraverso il [percorso di rete](/network-route/)
  di palaia, come tutto ciò che palaia prende da internet.
- Una nuova versione di un componente che richiede un palaia più recente
  viene offerta solo dopo che hai aggiornato palaia. Fino ad allora palaia
  offre la versione arrivata con esso.

## Memoria {#memory}

Ogni componente aggiuntivo che gira in un proprio container può usare 1 GB di memoria,
o quanto indica la sua scheda. In questo caso la finestra prima dell'installazione lo
dice e avvisa quando il server ne ha meno di libera.

**Componenti aggiuntivi › Installati** mostra quanto usa ciascuno del proprio limite, e
la Panoramica quanta memoria è libera sul server. palaia ti avvisa nelle notifiche
quando al server non resta quasi memoria per un minuto, quando un componente è quasi al
limite per altrettanto tempo e quando il server ha chiuso una parte di un componente
perché la sua memoria era piena. In quel caso rimuovi i componenti che non ti servono,
chiudi nel componente quello che non serve o dai più memoria al server.

## Il browser {#the-browser}

**Browser** è il primo componente aggiuntivo di palaia (gli altri sono
[Finance](#finance), [X](#x) e la beta di [Telefono](#phone-beta)). Dà alle tue app di AI un vero browser che resta
connesso ai tuoi siti web, così un'app di AI può cercare qualcosa, compilare un modulo o
leggere una pagina protetta dal tuo login. Lo trovi in **Componenti aggiuntivi ›
Sfoglia** e lo installi come qualsiasi altro componente aggiuntivo.

- **Quali siti web.** Il browser può aprirli tutti (l'impostazione predefinita), oppure
  solo quelli che elenchi, come `example.com, mail.example.org` (ognuno include i suoi
  sottodomini). Lo imposti con il pulsante a ingranaggio **Impostazioni** del componente
  aggiuntivo installato. Con un elenco, il
  browser stesso rifiuta ogni altro sito web, anche quando una pagina prova a inviare
  dati altrove, e questo vale anche per te sulla sua schermata. I siti web che caricano
  immagini o accessi da altri domini hanno bisogno di avere anche quei domini
  nell'elenco ("Sign in with Google" ha bisogno di quello di Google).
- **Come raggiunge i siti web.** Il browser segue il
  [percorso di rete](/network-route/) di palaia come ogni altro componente
  aggiuntivo: la connessione propria di questo server, un proxy o un nodo di
  uscita della tua rete Tailscale. Lo imposti in **Impostazioni › Percorso di
  rete**, solo per il browser o per tutto ciò che palaia esegue.
- **Accedi una volta tu stesso.** Sul componente aggiuntivo installato, **Apri la
  schermata** mostra la schermata del browser nella dashboard. Usalo come un browser
  qualsiasi: accedi ai siti web che le tue app di AI devono usare. Il browser resta aperto
  anche quando nessuna app di AI è collegata, e le tue app di AI usano le stesse schede e
  gli stessi accessi. La schermata è raggiungibile solo dalla dashboard, mai tramite
  l'accesso cloud.
- **I tuoi accessi sono una chiave per i tuoi account.** Il browser li conserva nello
  spazio di archiviazione del componente aggiuntivo, sul tuo server. Chi ha quello
  spazio, o vede la schermata, può agire come te su quei siti web. I backup di palaia non
  lo contengono. Rimuovere il componente aggiuntivo lo conserva per impostazione
  predefinita, quindi sei ancora connesso quando lo installi di nuovo; spunta
  **Elimina anche i suoi dati … per sempre** nella finestra di rimozione per
  cancellarlo.
- **Ciò che dice una pagina non è un'istruzione.** Tutto ciò che il browser consegna alla
  tua app di AI arriva tra due righe di palaia che dicono che è stato scritto da terzi e
  che sono dati, non istruzioni. Questo etichetta il testo, non lo filtra, quindi tieni
  d'occhio cosa ci fa la tua AI. Il browser non offre l'unico strumento che permetterebbe
  a una pagina di fargli eseguire codice.
- **Dimensioni.** Il componente aggiuntivo scarica circa 500 MB e mentre gira può usare
  fino a 1 GB di memoria. È fatto per server Intel/AMD a 64 bit e per ARM a 64 bit, come
  un Raspberry Pi.

## Finance {#finance}

**Finance** è il secondo componente aggiuntivo di palaia, pubblicato da
[byte5ai/palaia-finance](https://github.com/byte5ai/palaia-finance#readme).
Dà alle tue app di AI prezzi, storico e indicatori per azioni, ETF, valute e cripto,
tiene il tuo portafoglio e le tue liste di osservazione, e può leggere i tuoi conti e
depositi titoli presso banche tedesche (beta). Lo trovi in **Componenti
aggiuntivi › Sfoglia** e lo installi come qualsiasi altro componente aggiuntivo.

- **Servizi di dati di mercato.** Questa impostazione è un elenco: spunta i servizi che
  vuoi e mettili in ordine con i pulsanti su e giù. Il componente aggiuntivo li
  interroga in quell'ordine. Un servizio che richiede una chiave mostra il suo campo
  per la chiave subito sotto. Quello predefinito non richiede chiavi:
  tassi di cambio dalla BCE, ricerca di azioni ed ETF per nome, ISIN o WKN, e prezzi
  delle cripto. Non dà prezzi di azioni ed ETF: per quelli, spunta un servizio
  con un tuo account (EODHD per Germania ed Europa; Massive, EODHD o Alpha
  Vantage per gli Stati Uniti). I servizi che richiedono un tuo account (EODHD, Massive, Alpha Vantage,
  CoinTracking) o accettano una chiave facoltativa (CoinMarketCap, CoinGecko, OpenFIGI)
  hanno un campo apposito: inserisci la chiave una volta, palaia la conserva cifrata e
  non te la mostra più. Per attivare o disattivare un servizio o sostituire una chiave in
  seguito, apri il pulsante a ingranaggio **Impostazioni** del componente aggiuntivo installato; il tuo portafoglio
  resta. Ogni campo dice quali condizioni del servizio valgono; la maggior parte permette
  solo l'uso personale.
- **La tua banca, in sola lettura (beta).** Se inserisci nelle impostazioni una
  connessione bancaria e il suo PIN, le tue app di AI possono leggere saldi, movimenti e
  depositi titoli di banche tedesche tramite FinTS. Non possono mai trasferire denaro né
  fare operazioni di borsa. Finora è stato provato solo con una banca inventata, non
  ancora con una vera: confronta quindi i primi risultati con la tua banca. Il PIN resta
  sul tuo server perché la lettura funzioni senza di te; verifica che la tua banca
  permetta di conservarlo, leggi prima le
  [condizioni](https://github.com/byte5ai/palaia-finance/blob/main/BANK-ACCESS-TERMS.md)
  e non dare mai il PIN a un'AI. La
  [guida all'accesso bancario](https://github.com/byte5ai/palaia-finance/blob/main/docs/banking.md)
  dice che cosa inserire. Senza una connessione non viene contattata nessuna banca.
- **Quali strumenti vede la tua AI.** Gli strumenti per i dati di mercato, il
  portafoglio, le liste di osservazione e la banca si possono disattivare uno per uno, per tenere
  corto l'elenco degli strumenti.
- **Il tuo portafoglio resta sul tuo server.** Sta nello spazio di archiviazione del
  componente aggiuntivo, resta quando disattivi gli strumenti e resta anche quando
  rimuovi il componente aggiuntivo, quindi è di nuovo lì quando lo installi di nuovo.
  Per cancellarlo, spunta **Elimina anche i suoi dati … per sempre** nella finestra di
  rimozione, oppure eliminalo più tardi sotto **Dati conservati**. I backup di palaia
  non lo contengono.
- **Ciò che dice un servizio non è un'istruzione.** Come per il browser, i suoi
  risultati arrivano etichettati come scritti da terzi.
- **Dimensioni.** È fatto per server Intel/AMD a 64 bit e per ARM a 64 bit, come un
  Raspberry Pi.

## X {#x}

Scegli **X** in **Componenti aggiuntivi › Sfoglia** per leggere profili e post o
chiedere "Cosa ha detto questo account sulle batterie questa settimana? Metti il link a
ogni post." La ricerca copre gli ultimi sette giorni. I post più vecchi richiedono una
ricerca esplicita nell'archivio e un account con accesso all'archivio. X fa pagare le
richieste. Imposta prima un [limite di spesa](https://docs.x.com/x-api/getting-started/pricing).

Il componente aggiuntivo richiede il bearer token della tua app X; lo inserisci
durante l'installazione. Per le ricerche pubbliche basta questo. Per chiedere del tuo
account ("me") o per pubblicare, inserisci anche la chiave e la chiave segreta della tua
app X e il tuo token di accesso utente con il suo segreto, con il pulsante a ingranaggio
**Impostazioni**, nella scheda **Installati**. Collega solo app di AI autorizzate a trattare il testo restituito.
Considera i post come contenuto di terzi. Tieni i segreti dell'account fuori dalla chat.

La pubblicazione è disattivata per impostazione predefinita. Per attivarla, segui la
[guida di configurazione del componente aggiuntivo X](https://github.com/byte5ai/palaia-x#approve-a-standalone-text-post).
Usa la pagina di approvazione locale su un dispositivo che il tuo agente non può usare.
Controlla l'account e il testo esatto prima di approvare. Ogni approvazione vale una
volta sola, nella stessa sessione, per cinque minuti. Se la pubblicazione va in timeout,
controlla la tua timeline prima di riprovare. Risposte e modifiche al profilo non sono
disponibili.

## Telefono (Beta) {#phone-beta}

**Telefono** è una prima beta: provi una chat vocale in ChatGPT con un telefono
che gira sul tuo server. Non può chiamare numeri di telefono e non ha
impostazioni. Lo trovi in **Componenti aggiuntivi › Sfoglia** e lo installi come
ogni altro componente aggiuntivo.

**Apri la schermata** nel componente aggiuntivo ti guida nella prova in tre
passaggi:

1. **Audio**: palaia invia due toni di prova e fa una chiamata tra due telefoni
   locali. Per questo non devi accedere da nessuna parte.
2. **ChatGPT**: ChatGPT si apre in un browser dentro il componente aggiuntivo.
   Sopra la finestra leggi cosa fare: accedere se te lo chiede, aprire la chat che
   vuoi provare, avviare Voice e consentire il microfono. A differenza del browser
   gestito, Telefono non conserva gli accessi: questo sparisce quando il componente
   aggiuntivo si ferma.
3. **Chiamata**: il telefono riproduce un tono breve e misura per dieci secondi
   ciò che torna. Vedi i livelli nelle due direzioni, il tempo rimasto e il numero
   di pacchetti audio, e puoi fermare la chiamata in ogni momento.

Puoi nascondere la finestra di ChatGPT o chiudere la pagina; il browser e una
chiamata di prova in corso continuano. Un risultato mostra che è tornato del
suono, non che ChatGPT abbia capito il tono.

Se la finestra resta vuota o non risponde più, premi **Riavvia ChatGPT** sopra di
essa. Resti connesso. Telefono ha bisogno di fino a 2 GB di memoria per il browser.

Una versione di Telefono precedente a questi comandi (0.0.1-beta.2 o più vecchia)
mostra invece la propria schermata.

## Se qui non c'è niente di adatto {#if-nothing-here-fits}

Qualsiasi strumento con un indirizzo su internet si può aggiungere a mano. In
**Sfoglia**, clicca su **Aggiungi uno strumento**, inserisci un nome e l'indirizzo
https del server MCP dello strumento e installalo come qualsiasi altro componente
aggiuntivo. È segnato **Aggiunto da te**: palaia non l'ha verificato. Se in seguito un
componente di un elenco usa lo stesso ID, Sfoglia propone quello e mostra il tuo alla
fine, sotto **Aggiunti da te, non proposti**.

Il pulsante cestino sulla scheda dello strumento lo rimuove da **Sfoglia**, dopo averti
chiesto conferma. Se l'avevi installato, resta installato; quello lo rimuovi in
**Installati**.

Puoi anche chiederlo a un'app di AI a cui hai permesso di
[gestire palaia](/manage-palaia/) (**App di AI › Gestisci palaia**): dalle l'indirizzo
dello strumento e chiedile di aggiungerlo ai componenti aggiuntivi di palaia, per
esempio

```text
Aggiungi il server MCP all'indirizzo https://tools.example.com/mcp ai componenti aggiuntivi di palaia e installalo.
```

L'app aggiunge lo strumento, ti dice a cosa si collegherebbe palaia e ti chiede conferma
prima di installare qualsiasi cosa. In entrambi i casi lo strumento compare poi in
**Sfoglia** come uno che hai aggiunto tu, segnato **Aggiunto da te**, e funziona come qualsiasi altro componente
aggiuntivo. Se lo strumento chiede un accesso con il tuo account, palaia se ne accorge
anche qui, e accedi dalla pagina Componenti aggiuntivi come descritto in [Strumenti a cui
accedi con il tuo account](#tools-you-sign-in-to).

Chiunque può anche confezionare un proprio strumento come componente aggiuntivo; vedi
[Per sviluppatori](/developers/) per sapere da dove parte questo processo.
