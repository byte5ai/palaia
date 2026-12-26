---
title: La tua prima memoria condivisa
description: Installa, collega due strumenti di AI e guardali condividere un fatto — il senso di tutto, in una sola guida.
translated_from:
  _frontmatter: "f00c3b9b31"
  _intro: "417bc2f9b9"
  1-install-about-five-minutes: "09d334533e"
  2-connect-your-first-ai-tool: "07623c19fa"
  3-connect-a-second-different-ai-tool: "b1f286fe80"
  4-what-just-happened: "5ef374dd8a"
---

palaia esiste per questo momento: due strumenti di AI diversi, a cui fai la
stessa domanda, danno la stessa risposta — perché condividono una sola
memoria invece di ripartire da zero ogni volta. Quindici minuti in tutto, e
per la maggior parte si aspetta che finiscano i download.

## 1. Installa (circa cinque minuti) {#1-install-about-five-minutes}

Segui [Installalo](/install/) se non l'hai già fatto: un comando, poi la
configurazione nel browser crea la tua prima memoria. Questa guida dà per
scontato che le hai dato un nome che riconosci, come "lavoro" o "casa".

## 2. Collega il tuo primo strumento di AI {#2-connect-your-first-ai-tool}

Scegline uno da [Collega la tua AI](/connect/) — [Claude Code
CLI](/connect/clients/claude-code-cli/) è un buon primo candidato se ce l'hai
già installato. Nella dashboard apri **App di AI** e clicca su **Collega**
accanto a Claude Code CLI. Il pannello mostra un passaggio alla volta, già
compilato con l'indirizzo del tuo hub:

- **Con l'accesso cloud attivo**, Claude Code accede con il tuo account
  palaia. Incolla in un terminale le righe che mostra il pannello e premi
  Invio. Si apre il browser: accedi e clicca su **Consenti**. Non c'è nessuna
  chiave da copiare.
- **Senza accesso cloud**, clicca su **Crea chiave di accesso**, poi incolla
  in un terminale il comando che mostra il pannello. La chiave è già dentro,
  e palaia la mostra una sola volta.

Il pannello dice "In attesa di Claude Code CLI …" finché palaia non riceve
sue notizie, poi **Collegato**. Ora chiedi a Claude Code che cosa trova nella
tua memoria palaia. Dovrebbe dirti che il collegamento funziona e che la tua
memoria è ancora vuota — è normale, non hai ancora salvato niente.

Ora dagli qualcosa che valga la pena conservare:

> Questo progetto lo chiamiamo "Fieldnotes". I messaggi di commit iniziano
> con il numero del ticket tra parentesi quadre, tipo `[FN-42] fix the export bug`.
> L'abbiamo deciso dopo che una PR è stata unita senza, e nessuno riusciva a
> capire a quale release appartenesse.

Uno strumento ben collegato lo salva da solo, nello stesso turno, senza che
tu glielo chieda. Se non lo fa, puoi chiederglielo direttamente: "per favore
salvalo".

## 3. Collega un secondo strumento di AI, diverso {#3-connect-a-second-different-ai-tool}

Questa è la parte che conta — una memoria che usa un solo strumento sono
solo gli appunti di quello strumento. Scegli uno strumento *diverso* dalla
stessa lista — [Codex](/connect/clients/codex/) è il secondo naturale se il
primo era Claude Code, oppure usa qualsiasi altro della lista. Stesso schema:
clicca su **Collega** accanto a lui nella pagina **App di AI** e segui il
passaggio che mostra il pannello (la pagina di ogni strumento sotto
[Collega la tua AI](/connect/) ha i dettagli).

Poi chiedigli qualcosa che al primo strumento non hai mai detto direttamente:

> Che cosa sai del formato dei messaggi di commit del progetto Fieldnotes?

Se il collegamento ha funzionato, risponde correttamente — `[FN-42] fix the export
bug` — anche se *questo* strumento non ha mai visto quella conversazione.
L'ha trovato perché il primo strumento l'ha salvato, ed entrambi erano
collegati alla stessa memoria.

## 4. Che cosa è appena successo {#4-what-just-happened}

Niente è stato copiato tra i due strumenti. C'è una sola memoria; entrambi
gli strumenti l'hanno letta e ci hanno scritto direttamente, ciascuno con il
proprio collegamento, nel momento in cui gli serviva. Aggiungi un terzo
strumento domani, e parte sapendo già tutto quello che gli hanno insegnato i
primi due.

![La pagina delle memorie con la nota Fieldnotes aperta: il testo al centro, i campi, i link e la cronologia a destra](./images/first-memory-note.webp)

Da qui:

- [La tua memoria](/memory/) spiega che cosa succede davvero quando qualcosa
  viene salvato, e come sfogliarlo da solo.
- [Porta qui la tua memoria esistente](/bring-your-memory/) sposta in palaia ciò
  che ricordano gli altri tuoi strumenti di AI e le tue app di note. Un
  assistente AI che configura palaia per te te lo chiede una volta alla
  fine; qualsiasi app di AI collegata lo avvia quando dici "porta la mia
  vecchia memoria in palaia".
- [Insegnagli a consultare e salvare da solo](/connect/) (la pagina di
  collegamento di ogni strumento ha questa sezione) rende automatico il
  comportamento descritto sopra, invece di qualcosa che devi chiedere ogni
  volta.
- [Risoluzione dei problemi e FAQ](/troubleshooting/) spiega che cosa controllare
  se il passo 2 o 3 non è andato come descrive questa pagina.
