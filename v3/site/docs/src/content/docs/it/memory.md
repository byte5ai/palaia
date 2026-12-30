---
title: La tua memoria
description: Che cos'è davvero una nota, come qualcosa che dici diventa una nota, e come sfogliarla da solo.
translated_from:
  _frontmatter: "99e5354839"
  _intro: "1807753f9d"
  notes-are-files: "07ffaeb3c6"
  open-them-in-your-own-editor-today: "ae1d4ad927"
  manage-your-notes: "a5a415bca3"
  how-something-you-say-becomes-a-note: "20ebe44cc0"
  when-a-new-note-looks-like-an-old-one: "0d2acaa0d1"
  when-a-note-has-a-known-problem: "429209c557"
  finding-things-again: "ac46b4e61c"
  is-your-ai-tool-actually-using-it: "95e8788bd6"
  more-than-one-memory: "4f074dedfa"
  a-temporary-memory-for-one-task: "9fff55769a"
  starting-from-something-instead-of-nothing: "a450daa089"
---

Tutto ciò che palaia conserva è un semplice file di testo sulla tua macchina
— niente vive solo dentro un database che ti servirebbe un software speciale
per leggere. Questa pagina spiega che cosa succede davvero, nell'ordine in cui
succede.

## Le note sono file {#notes-are-files}

Una nota è un breve documento: un titolo, un testo, un paio di tag e una
cartella in cui vive. Aprine una in un qualsiasi editor di testo e la
riconosci subito — si legge come una pagina wiki ben tenuta, non come una
riga di un foglio di calcolo. Ogni modifica a ogni nota viene tracciata, come
si fa con il codice sorgente, così puoi vedere esattamente che cosa è
cambiato e quando, e niente viene mai sovrascritto di nascosto.

Le note possono rimandare l'una all'altra — link "vedi anche" dentro il testo
— così le idee collegate restano unite senza bisogno di una struttura di
cartelle che catturi ogni possibile relazione. La pagina **Memorie** della
dashboard mostra una nota insieme alle poche altre a cui è collegata
direttamente, così puoi seguire un filo senza perderti in tutto ciò che è mai
stato salvato.

## Apri le note nel tuo editor, già oggi {#open-them-in-your-own-editor-today}

Siccome una memoria è solo una cartella di file Markdown, puoi puntarci
direttamente un'app per prendere appunti — Obsidian apre la cartella come una
libreria di lavoro senza esportazioni, senza conversioni e senza plugin, e i
link tra le note si accendono nel suo grafo come in qualsiasi altra
libreria. Qualsiasi altro editor Markdown funziona allo stesso modo; anche un
semplice editor di testo, e anche `grep`.

Due cose da sapere se lo fai:

- **Modifica liberamente.** palaia tiene d'occhio la cartella, quindi una nota
  che cambi in Obsidian viene rilevata e si può cercare nel giro di pochi
  istanti — non stai modificando una copia.
- **Non è un secondo backup.** Leggere la cartella da un'altra app è comodo,
  non protettivo: lo stesso guasto del disco si porta via entrambe. Per
  questo usa [Backup e ripristino](/backup-restore/).

La cartella si trova dove il tuo hub tiene i suoi dati: nelle configurazioni
più comuni è `vaults/<name>` lì dentro (`/data/vaults/<name>` in Docker).
`vaults.yaml` nella cartella dei dati elenca ogni memoria con la sua cartella.

Per la configurazione completa — una copia da leggere tramite git quando
l'hub gira su una macchina a parte (il caso normale), oppure Obsidian puntato
direttamente sulla cartella quando palaia gira sulla tua macchina — vedi
[Modifica in Obsidian](/edit-in-obsidian/).

## Gestisci le tue note {#manage-your-notes}

**Memorie › Sfoglia** mostra le cartelle di una memoria con il numero di
note e, accanto, le note della cartella scelta. Fai clic su una colonna per
ordinare, o limita l'elenco per tipo e tag. Spunta una nota, più note di
seguito (con il tasto Maiusc) o tutte, poi scegli **Sposta** o **Elimina**.
Una nota aperta ha gli stessi due pulsanti.
I link nelle altre note seguono una nota spostata.

Una nota eliminata sparisce subito dalla memoria e da ogni ricerca. La
dashboard non può recuperarla.

**Svuota memoria**, sotto le cartelle, elimina in una volta tutto ciò che c'è
in una memoria: le note, la loro cronologia e l'indice di ricerca. Poi la
memoria viene creata di nuovo con lo stesso nome, e le tue app di AI restano
collegate. Scrivi il nome per confermare. È il modo per ripetere
un'importazione dall'inizio. Una memoria in una cartella tua, o inviata a un
repository Git, non si può svuotare così.

## Come qualcosa che dici diventa una nota {#how-something-you-say-becomes-a-note}

Quando uno strumento di AI collegato salva qualcosa per conto tuo — una
decisione, una correzione, un dettaglio che vale la pena conservare — non
scrive direttamente una nota rifinita. Lascia un breve appunto strutturato:
di che cosa si tratta, perché vale la pena conservarlo, il contenuto vero e
proprio, e da dove viene. Pensalo come una pila di annotazioni rapide e non
ancora controllate, più che come un documento finito.

Un processo in background legge quella pila e fa una di due cose. Usa un
modello di AI, quindi parte non appena ne scegli uno in **Impostazioni ›
Modello**: uno strumento di AI con cui hai fatto l'accesso sul tuo server palaia,
con il tuo piano, oppure una chiave API (vedi
[Strumenti di AI sul tuo server](/ai-tools/)). Fino ad allora, le
annotazioni aspettano in **Da riordinare** dentro Memorie. Quando gira:

- **Le archivia da solo**, quando il lavoro è semplice: creare una nuova
  nota, o aggiungere un dettaglio nuovo a una nota che esiste già. Succede
  senza chiederti niente.
- **Propone una modifica invece di farla**, ogni volta che il lavoro
  toccherebbe in modo più importante qualcosa che esiste già — unire due
  note, rinominarne una, mettere da parte una che non è più attuale. Niente
  del genere succede mai in automatico. Vedi la proposta e la approvi o la
  rifiuti tu — nella dashboard in **Memorie › Da controllare**, oppure nella
  vista di revisione che il tuo strumento di AI può mostrarti.

Questa divisione è voluta: aggiungere qualcosa di nuovo è poco rischioso e
succede di continuo, quindi resta automatico; cambiare qualcosa che esiste
già può far perdere informazioni se va storto, quindi c'è sempre una persona
che decide, ogni singola volta.

![Una proposta da controllare: palaia suggerisce di unire due note e mostra perché, con sotto i pulsanti per approvarla o rifiutarla](./images/memory-review.webp)

### Quando una nuova nota somiglia a una vecchia {#when-a-new-note-looks-like-an-old-one}

Le conoscenze invecchiano in silenzio: uno strumento di AI salva "il
controllo di stato restituisce 404" mentre una nota più vecchia dice ancora
"restituisce 200", e da quel momento, a chiunque chieda, tornano entrambe le
risposte. Per cogliere quel momento, palaia confronta ogni nuova nota con ciò
che c'è già nella tua memoria. Quando una significa quasi la stessa cosa, lo
strumento di AI riceve un breve avviso insieme alla conferma "salvato", con
il nome della nota esistente — così può aggiornare quella nota invece di
tenere due versioni una accanto all'altra.

La nuova nota viene salvata in ogni caso; l'avviso è un consiglio, non un
blocco. Funziona solo quando la ricerca per significato è attiva (vedi
sotto), e non sa distinguere un aggiornamento da una nota che è solo scritta
allo stesso modo, come i verbali di due riunioni settimanali — ecco perché
parla di sovrapposizione *possibile*. Quanto vicino conta come "quasi
uguale", oppure lo spegnimento del controllo, si imposta in `config.yaml`
sulla macchina su cui gira palaia:

```yaml
nudges:
  similar_note_check: true
  similar_note_threshold: 0.7   # 0.5-1.0; higher = fewer, surer warnings
```

### Quando una nota ha un problema noto {#when-a-note-has-a-known-problem}

Alcuni problemi di una nota non si vedono nel suo testo. Un link può usare
ancora il vecchio nome di una nota che nel frattempo è stata rinominata, due
note possono rivendicare lo stesso indirizzo, oppure un file salvato in una
vecchia codifica del testo non si può modificare tramite palaia. L'hub
controlla la tua memoria per questi problemi una volta a ogni avvio. Quando
poi uno strumento di AI legge una di quelle note, riceve un avviso di una
riga con il da farsi: correggere il link (e su quale riga), oppure mettere
la modifica in una nuova nota invece di modificare quella.

Prima di mostrare l'avviso, palaia lo confronta con la tua memoria com'è
adesso — un link che qualcuno ha riparato nel frattempo, o un indirizzo
doppio che è stato risolto, non viene citato — e appena una nota cambia,
palaia dimentica ciò che sapeva su di essa. I problemi che compaiono dopo
l'avvio dell'hub si vedono dopo il riavvio successivo. Per il controllo
completo, esegui `palaia doctor` (vedi
[Risoluzione dei problemi](/troubleshooting/)).

## Ritrovare le cose {#finding-things-again}

La barra di ricerca nella dashboard cerca sia le parole che scrivi sia le
note che significano più o meno la stessa cosa anche se sono formulate in
modo diverso — così "processo di deploy" può far emergere una nota intitolata
"checklist di release", se è quella che risponde davvero alla domanda. È la
stessa ricerca che usa uno strumento di AI quando controlla la tua memoria
prima di rispondere a qualcosa per conto tuo; vedi
[La tua prima memoria condivisa](/first-shared-memory/) per come appare dal
lato dell'AI.

Trovare le note per significato richiede un piccolo modello (circa 90 MB).
palaia lo scarica una volta sola, la prima volta che gli serve, nella sua
cartella dei dati (`/data/models` nell'installazione Docker), e da lì lo
carica dopo ogni riavvio. Finché il modello non c'è, per esempio mentre la
macchina è senza internet, la ricerca trova le note solo per parole e lo
dice.

Basta l'inizio di una parola, e una nota che non contiene nessuna delle tue
parole è segnata nell'elenco come **Contenuto simile**. Finché palaia rifà la
sua ricerca dopo un aggiornamento, trova le note solo per parole.

Per cercare in tutte le memorie insieme, premi Ctrl+K (⌘K su Mac) o `/` in
qualsiasi punto della dashboard, oppure usa il campo di ricerca in cima alla
barra laterale. Scrivi qualche lettera e scegli una nota: si apre nella sua
memoria. Lo stesso campo ti porta a qualsiasi pagina della dashboard.

Quando uno strumento di AI cerca qualcosa e diverse note rispondono più o
meno ugualmente bene, vengono prima quelle che i tuoi strumenti richiamano
più spesso — e una nota che nessuno cerca da mesi cede pian piano quel
posto. Per questo non si cancella né si sposta niente: cambia solo un po'
l'ordine dei risultati simili, mai il fatto che una nota si possa trovare.

## Il tuo strumento di AI la usa davvero? {#is-your-ai-tool-actually-using-it}

La pagina **App di AI** della dashboard mostra, per ogni app di AI, quante
volte ha cercato qualcosa e quante volte ha salvato qualcosa negli ultimi
sette giorni. Dice anche quante delle sue sessioni hanno salvato prima di
cercare qualcosa, segno di uno strumento che scrive senza leggere ciò che
c'è già. Si conservano solo i conteggi, mai che cosa è stato cercato o
salvato, e restano anche dopo un riavvio dell'hub.

Uno strumento di AI che non è sicuro di poter raggiungere la tua memoria può
chiederlo direttamente all'hub: ogni connessione ha un controllo di stato
che elenca le memorie che può leggere e scrivere.

## Più di una memoria {#more-than-one-memory}

Puoi tenere memorie separate — lavoro e personale è la divisione più comune
— e decidere per ogni strumento di AI, o per ogni connessione, quale può
vedere. Restano davvero separate: niente passa da una all'altra da solo.
[Set di strumenti e accesso](/access/) spiega come si configura.

## Una memoria temporanea per un solo compito {#a-temporary-memory-for-one-task}

Certi lavori richiedono molte letture utili solo per poco tempo: le ricerche
per un viaggio, le fonti dietro un report, il contesto per una migrazione.
Mettere tutto questo nella tua memoria di tutti i giorni seppellirebbe le
cose che vuoi davvero conservare. Dai invece al compito una memoria tutta
sua — una memoria temporanea:

1. **Creala**, se vuoi con una data di scadenza. I tuoi strumenti di AI la
   vedono come una memoria separata con un nome proprio, così le loro
   ricerche lì restano sul compito e non si mescolano mai con le tue note di
   tutti i giorni.
2. **Lavoraci.** Chiedi al tuo strumento di AI di raccogliere lì le fonti e
   le note per il compito, e di rispondere partendo da lì.
3. **Tieni ciò che conta.** Quando il compito è finito, scegli le poche note
   che vale la pena conservare e copiale nella tua memoria di tutti i
   giorni. Arrivano con titoli, tag e link intatti; se lì c'è già una nota
   con lo stesso nome, non viene copiato niente e ti viene detto quale nota
   è in conflitto.
4. **Chiudila.** La chiusura toglie la memoria temporanea a tutti gli
   strumenti di AI e sposta la sua cartella in un archivio accanto ai dati
   del tuo hub. Niente viene cancellato — puoi ancora aprire la cartella
   archiviata, o cancellarla tu quando sei sicuro.

Quando passa la data di scadenza non succede niente da solo: la memoria
continua a funzionare, e il controllo di stato dell'hub la segnala come
scaduta finché non la chiudi. Solo una memoria temporanea si può chiudere
così; le tue memorie di tutti i giorni non vengono mai tolte in questo modo.

Tutto avviene nella pagina **Memorie** della dashboard:

- **Creane una** con **Nuova memoria temporanea** accanto al selettore delle
  memorie: un nome (diventa parte dei nomi degli strumenti che vedono i tuoi
  strumenti di AI), a che cosa serve, e tra quanti giorni scade.
- **Sceglila** nel selettore delle memorie. Un banner sopra le sue note dice
  quando scade, oppure che è scaduta.
- **Tieni le note…** elenca le sue note: spunta quelle da conservare,
  scegli la memoria di tutti i giorni in cui copiarle, e copiale.
- **Chiudi…** ti chiede di scrivere il nome della memoria, poi la chiude.

## Partire da qualcosa, invece che da zero {#starting-from-something-instead-of-nothing}

Se arrivi da una configurazione esistente invece di partire da vuoto, palaia
può portarsi dietro ciò che hai: le tue vecchie note palaia, le tue note di
basic-memory, i file di memoria e di regole di Claude Code, Codex, Gemini
CLI, Cline, Cursor, Windsurf, OpenClaw, Hermes Agent, Letta e MemPalace, ciò
che claude.ai, ChatGPT e Gemini ricordano di te, ciò che contengono i servizi
di memoria Mem0, Zep, Graphiti, Supermemory, Honcho, Hindsight, OpenViking e
Holographic, le note di Obsidian, Logseq, Foam, Dendron, Joplin, Notion,
Evernote, Roam Research, Bear e Apple Notes, o qualsiasi cartella di file
Markdown, con i loro titoli, tag, link tra le note e le date originali. Il
modo più semplice è chiedere a una qualsiasi AI collegata di "portare la mia
vecchia memoria in palaia": ti chiede dov'è la tua memoria, ti mostra che
cosa creerebbe e che cosa non può prendere, e importa solo quando dai il via.
Nel vecchio strumento non cambia niente.
[Porta qui la tua memoria esistente](/bring-your-memory/) elenca ogni fonte
con il suo stato e le tre vie d'ingresso: il tuo strumento di AI, la
dashboard (**Memorie › Importa**, con uno zip della cartella o il file di
esportazione), oppure la riga di comando sulla macchina che ospita il tuo hub
(`palaia import auto <folder> --vault <memory folder> --dry-run` per avere
solo il resoconto, senza `--dry-run` per importare).
[Per sviluppatori](/developers/) ha i dettagli tecnici sul formato dei file,
per chi vuole scrivere script che ci lavorano direttamente.

Un limite vale per ogni nota, importata o scritta: il blocco di campi in cima
a una nota può essere al massimo di 256 KB e non troppo annidato, altrimenti
palaia non riuscirebbe a rileggere la nota. Un'importazione segnala un file
del genere come rotto e lo lascia fuori, e una nota che uno strumento di AI
salva o modifica in quel modo viene rifiutata con un'indicazione su cosa
correggere, così la nota resta com'era.
