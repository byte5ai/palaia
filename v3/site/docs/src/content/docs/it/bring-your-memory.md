---
title: Porta qui la tua memoria esistente
description: Sposta in palaia ciò che i tuoi strumenti di AI e le tue app di note ricordano già. Il modo più semplice è chiederlo alla tua AI.
translated_from:
  _frontmatter: "5de1c9086a"
  _intro: "a9af8b58c5"
  the-easiest-way-ask-your-ai: "570b09613e"
  what-you-can-count-on: "7a2437a1c5"
  four-ways-in: "c95f0c73ec"
  every-source: "82fd4c14db"
---

I tuoi strumenti di AI e le tue app di note sanno già molto di te e del tuo lavoro.
palaia può portarne qui la maggior parte, da più strumenti insieme, senza cambiare
nulla al loro interno.

## Il modo più semplice: chiedilo alla tua AI {#the-easiest-way-ask-your-ai}

Apri una qualsiasi app di AI collegata a palaia e scrivi:

> porta la mia vecchia memoria in palaia

In inglese "bring my old memory into palaia" funziona allo stesso modo, così come
"Hol mein altes Gedächtnis nach palaia", "trae mi memoria antigua a palaia" e
"rapatrie mon ancienne mémoire dans palaia". L'AI ti chiede quali strumenti
contenevano la tua memoria, dove si trova e in quale memoria di palaia deve finire,
poi ti mostra cosa entrerebbe prima di scrivere qualsiasi cosa. palaia dà a ogni AI
collegata le stesse istruzioni per farlo, quindi non hai bisogno di conoscere i
dettagli qui sotto.

## Su cosa puoi contare {#what-you-can-count-on}

- **Nel tuo vecchio strumento non cambia nulla.** palaia legge una copia e non
  cancella né modifica mai l'originale.
- **Lo vedi prima tu.** Prima che venga scritto qualcosa, ricevi un'anteprima: quante
  note entrerebbero, cosa resta fuori e perché, e qualche titolo di esempio. Viene
  elencato anche ogni file che l'importazione non legge (una cartella nascosta come
  `.obsidian/` su una sola riga). Non viene scritto nulla finché non dici di sì.
- **Chiede quando non riesce a capire.** Quando i file potrebbero venire da più di uno
  strumento, per esempio una raccolta di note che contiene anche i file di memoria di
  Claude Code, ti viene chiesto quale intendi, invece di lasciare che palaia tiri a
  indovinare e lasci fuori le tue note.
- **Aggiunge soltanto.** Le note finiscono in una cartella tutta loro,
  `imported/<source>/`, nella memoria che hai scelto. Ciò che un'app di chat
  o un servizio di memoria ricordava di te (claude.ai, ChatGPT, Gemini,
  MemPalace, Mem0, Zep, Supermemory, la memoria LanceDB di OpenClaw e altri
  servizi di memoria) arriva come brevi voci elencate in **Da riordinare**
  in Memorie, che un processo in background trasforma in note (vedi [La tua
  memoria](/memory/)). Quel processo usa un modello di AI, quindi parte non
  appena ne scegli uno in **Impostazioni › Modello** (vedi [Strumenti di AI
  sul tuo server](/ai-tools/)); fino ad allora queste voci restano in **Da
  riordinare**. Queste voci possono invece arrivare come note già pronte:
  chiedilo alla tua AI, oppure aggiungi `--as note` sulla riga di comando.
- **Ripeterla non fa danni.** Ciò che è già entrato viene saltato, quindi
  puoi ripetere un'importazione dopo aver aggiunto qualcosa al vecchio
  strumento. Dove lo strumento dà a ogni elemento un proprio id (una pagina
  di Notion, una memoria di Mem0, una voce di palaia v2), palaia lo
  riconosce anche dopo che l'hai rinominato o spostato, e i link che puntano a esso portano alla nota che
  ha già. Una nota senza un proprio ID (un file Markdown, una nota di Evernote)
  viene riconosciuta dopo uno spostamento finché titolo e testo sono gli
  stessi. Un elemento il cui testo è cambiato non viene mai importato una
  seconda volta: l'anteprima indica la nota da aggiornare a mano (per un
  elemento arrivato con una versione precedente di palaia, o la cui voce in
  **Da riordinare** è già stata sistemata, dice solo che è già importato).
  Una pagina che compare due volte nella stessa esportazione entra una volta
  sola. Anche le note di palaia v2 e basic-memory arrivate con una versione
  precedente di palaia vengono indicate, quando il loro testo in palaia e
  nel vecchio strumento è diverso. palaia riconosce una nota di basic-memory
  dal suo indirizzo lì (il suo `permalink`): se questo è cambiato e hai
  anche modificato la nota, può entrare come nota nuova.
- **Decidi tu se riordinare dopo.** Prima che l'importazione scriva qualcosa, ti viene
  chiesto se palaia deve riordinare la memoria subito dopo: unire i doppioni, mettere le
  note importate al posto giusto e segnare quelle superate come sostituite, oppure
  proporti queste modifiche da approvare, oppure lasciare tutto com'è. Non viene
  cancellato nulla e ogni modifica si può annullare (vedi [Riordina la tua
  memoria](/tidy-up/)).
- **La tua AI non vede mai una password o una chiave.** Dove uno strumento ha bisogno
  di una chiave per esportare, l'esportazione la fai sul tuo computer e a palaia
  arrivano solo i file esportati. Oppure inserisci tu la chiave nella pagina di
  importazione (vedi sotto **Collega palaia al vecchio strumento**): il tuo hub la
  conserva cifrata mentre legge e poi la elimina.

## Quattro strade {#four-ways-in}

La tua AI sceglie quella adatta; puoi anche sceglierne una tu.

- **La tua AI legge i file.** Quando l'AI può leggere i file sul computer che contiene
  la tua vecchia memoria (Claude Code, Codex, Gemini CLI e simili), li legge e li manda
  a palaia. La raccolta di un'app di note, o un'esportazione troppo grande per un solo
  invio, la manda a blocchi all'interno di una sessione di importazione: palaia la
  tratta come un'unica importazione, così i link tra le note continuano a funzionare.
  L'importazione gira sul tuo hub, anche dopo la fine della chat.
- **Collega palaia al vecchio strumento.** Per basic-memory non serve alcuna
  esportazione: in **Memorie › Importa** scegli basic-memory, inserisci
  l'indirizzo che usa la tua app di AI e seleziona **Collega e leggi**. Un server
  che palaia conosce già è in cima a quella pagina, pronto da leggere. Se chiede
  l'accesso, lo fai lì; il tuo hub conserva l'accesso cifrato finché non lo
  scolleghi. Dopo l'importazione palaia chiede se mantenere il collegamento. palaia
  legge da sola tutte le note e lì non cambia nulla. I fatti di MemPalace entrano
  allo stesso modo. Hindsight, Honcho, Mem0, OpenViking, Roam, Supermemory e Zep
  chiedono invece una chiave di accesso, che crei nello strumento e inserisci
  accanto al suo indirizzo. Se palaia non riesce a leggere tutto, non importa nulla e dice perché.
  Se la chiave o il tuo accesso scade a metà strada, inserisci una nuova
  chiave o accedi di nuovo entro un giorno: palaia riprende da dove si è
  fermato.
  Finché palaia sta ancora leggendo, puoi annullare: ciò che ha letto fino a quel
  momento e la chiave di accesso vengono rimossi. Il tuo hub deve poter raggiungere
  l'indirizzo; uno strumento che gira solo sul tuo computer entra per una
  delle altre strade.
- **Carica l'esportazione nella dashboard.** Se usi la tua AI solo in un browser o sul
  telefono, carica l'esportazione (uno zip della cartella, oppure l'unico file di
  esportazione) in **Memorie › Importa**. Vedi la stessa anteprima e importi con un clic
  (fino a 8 GB, purché il tuo hub abbia lo spazio su disco). L'hub importa da solo: puoi
  chiudere la pagina e ricevi una notifica quando ha finito.
- **La riga di comando sul tuo hub.** Se puoi aprire un terminale sulla macchina su cui
  gira palaia, `palaia import <source> <folder, zip or file>
  --vault <memory folder> --dry-run` mostra l'anteprima; eseguilo di nuovo senza
  `--dry-run` per importare. Con l'installazione Docker, copia prima l'esportazione nel
  container: la [guida al
  deploy](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md#importing-memory-from-another-tool-issue-739)
  spiega i passaggi.

Strumenti di AI come Claude Code tengono file con lo stesso nome in più cartelle: un
`CLAUDE.md` nella tua cartella home e uno in ogni progetto. La tua AI li manda con il
loro percorso a partire dalla cartella home, così restano separati; uno che sta fuori
dalla cartella home conserva il percorso completo.
Per la dashboard o la riga di comando, copiali prima in un'unica cartella mantenendo
quei percorsi; altrimenti il secondo file con lo stesso nome viene lasciato fuori come
già importato. Il [riferimento per
l'importazione](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md#ai-tools)
dice da quale cartella parte il conteggio per ciascuno strumento.

Le app di chat (claude.ai, ChatGPT, Gemini) non permettono di scaricare la loro
memoria. La tua AI ti dà una breve richiesta da incollare in una nuova chat in
quell'app; tu le riporti la risposta, che passa per la stessa anteprima. Se non hai
un'AI a portata di mano, scegli l'app in **Memorie › Importa**: lì puoi copiare
la richiesta e incollare la risposta.

## Tutte le fonti {#every-source}

**Supportato**: palaia lo importa già oggi. **Su richiesta**: non c'è ancora un
importatore; viene creato quando qualcuno lo chiede. **Nessuna via d'uscita**: lo
strumento non offre alcuna esportazione.

| Fonte | Stato | Come portarla qui |
|---|---|---|
| palaia v2 | supportato | La cartella `.palaia/` della tua installazione v2. |
| basic-memory | supportato | Collega palaia direttamente, oppure la sua cartella di progetto, per impostazione predefinita `~/basic-memory`. |
| Fatti di MemPalace (il suo grafo della conoscenza) | supportato | Collega palaia direttamente, oppure un elenco dei suoi fatti, che la tua AI crea con gli strumenti di MemPalace. |
| Cassetti di MemPalace | supportato | La cartella che scrive `mempalace export`. |
| Mem0 | supportato | Collega palaia direttamente al servizio ospitato di Mem0, oppure un elenco che la tua AI ti aiuta a creare sul tuo computer, così la tua chiave resta lì. |
| Zep | supportato | Collega palaia direttamente, oppure un elenco che la tua AI ti aiuta a creare sul tuo computer con gli strumenti di Zep, così la tua chiave resta lì. |
| Graphiti | supportato | Un elenco creato dove gira la tua app, con le funzioni di lettura di Graphiti. |
| Supermemory | supportato | Collega palaia direttamente, oppure un elenco che la tua AI ti aiuta a creare sul tuo computer, così la tua chiave resta lì. |
| Memoria LanceDB di OpenClaw (plugin `memory-lancedb`) | supportato | Un elenco che la tua AI crea con `openclaw ltm list` di OpenClaw sul tuo computer, un file per agente. |
| Memoria Honcho di OpenClaw (plugin `openclaw-honcho`) | supportato | Un elenco che la tua AI ti aiuta a creare sul tuo computer, come per Honcho con Hermes. |
| Standing intents di OpenClaw | supportato | Un elenco che la tua AI crea dal Gateway di OpenClaw in funzione sul tuo computer, un file per agente; la sua chiave resta lì. |
| File agente di Letta (`.af`) | supportato | Il file `.af` che esporta Letta; entrano i suoi blocchi di memoria, non la cronologia della chat. |
| Provider di memoria Honcho di Hermes | supportato | Collega palaia direttamente, oppure un elenco che la tua AI ti aiuta a creare sul tuo computer, così la tua chiave resta lì. |
| Provider di memoria Hindsight di Hermes | supportato | Collega palaia direttamente, oppure un elenco creato con lo strumento a riga di comando di Hindsight. |
| Provider di memoria OpenViking di Hermes | supportato | Collega palaia direttamente, oppure il pacchetto che scrive `ov export` di OpenViking. |
| Provider di memoria Holographic di Hermes | supportato | Un elenco creato con la mappa della memoria di Holographic, dove gira Hermes. |
| Claude Code | supportato | I suoi file di memoria e di istruzioni in `~/.claude/` e nei tuoi progetti. |
| OpenAI Codex | supportato | Le sue memorie in `~/.codex/`. |
| Gemini CLI | supportato | `GEMINI.md` e le sue memorie in `~/.gemini/`. |
| Cline | supportato | La memory bank e i file di regole nel tuo progetto. |
| Cursor | supportato | I file di regole nel tuo progetto. |
| OpenClaw | supportato | I file di memoria dello spazio di lavoro di ogni agente, il suo memory-wiki e i suoi vault Knowledge, tutto in `~/.openclaw`. |
| Hermes Agent | supportato | I suoi file di memoria in `~/.hermes/memories/`. |
| Letta | supportato | La cartella di memoria dell'agente in `~/.letta/agents/`. |
| Regole di Windsurf | supportato | I file di regole, come semplice Markdown. |
| claude.ai | supportato | La sua risposta a una richiesta che ti dà la tua AI, una volta per progetto. |
| ChatGPT | supportato | La sua risposta a una richiesta che ti dà la tua AI. |
| App Gemini | supportato | La sua risposta a una richiesta che ti dà la tua AI. |
| Memoria di GitHub Copilot | nessuna via d'uscita | — |
| Memorie di Windsurf | nessuna via d'uscita | — |
| Obsidian | supportato | La cartella della tua raccolta. |
| Logseq | supportato | La cartella del tuo grafo. |
| Logseq versione DB | supportato | Il suo Markdown Mirror (app desktop: Settings, Markdown Mirror), la cartella `mirror/markdown/` del grafo. |
| Foam | supportato | La cartella del tuo spazio di lavoro. |
| Dendron | supportato | La cartella del tuo spazio di lavoro. |
| Joplin | supportato | Un'esportazione in Markdown. |
| Joplin JEX | supportato | Un file JEX estratto in una cartella, oppure l'esportazione RAW di Joplin. |
| Notion | supportato | L'esportazione di Notion come Markdown & CSV, in un'unica importazione: la dashboard, la riga di comando o una sessione di importazione della tua AI. |
| Evernote | supportato | File `.enex` esportati dall'app desktop di Evernote. |
| Roam Research | supportato | Collega palaia direttamente, oppure la sua esportazione JSON. |
| Bear | supportato | Un backup di Bear (`.bear2bk`): File, Backup Notes. |
| Apple Notes | supportato | La cartella che lo script di esportazione di palaia scrive sul tuo Mac; lo script te lo dà la tua AI. |
| Qualsiasi cartella Markdown | supportato | Qualsiasi cartella di file `.md`. |

Gli allegati (immagini, PDF) non vengono portati; l'anteprima indica ciascuno di quelli
lasciati fuori. [Per sviluppatori](/developers/) e il [riferimento per
l'importazione](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md)
dicono esattamente cosa conserva e cosa perde ciascuna fonte.
