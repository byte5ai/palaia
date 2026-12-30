---
title: Regole degli agenti
description: Scrivi una sola volta in palaia le regole che i tuoi agenti AI devono seguire. Ogni app le riceve all'inizio di ogni sessione, e i tuoi file AGENTS.md e CLAUDE.md restano sincronizzati su ogni computer.
translated_from:
  _frontmatter: "d1e61164f6"
  _intro: "23e0e9d05f"
  what-palaia-promises: "d40d1e8eef"
  write-your-rules: "ff254554a4"
  how-each-app-gets-them: "a7279c5762"
  keep-agentsmd-and-claudemd-in-sync: "132f4af6b0"
  hooks-for-every-app: "635609a053"
  set-up-a-computer: "444570c954"
  let-your-ai-manage-the-rules: "bcc5a300be"
---

Ripeti ai tuoi agenti AI sempre le stesse cose: messaggi di commit in
inglese, mai push su main, eseguire i test prima di dire di aver finito.
Con **Regole degli agenti** le scrivi una sola volta, nella dashboard di
palaia. Ogni app AI che colleghi le riceve all'inizio di ogni sessione,
senza che glielo si chieda. Anche i file di istruzioni che le tue app
leggono, come `AGENTS.md`, `CLAUDE.md` e `GEMINI.md`, vengono scritti in
palaia e mantenuti uguali su ogni computer.

## Cosa promette palaia {#what-palaia-promises}

- **Solo tu cambi una regola.** Cambiare una regola, un testo per l'agente
  o un hook richiede il tuo accesso alla dashboard, oppure uno strumento di
  amministrazione che prima ti mostra esattamente cosa cambierà. Un agente
  può leggere le sue regole; non può scriverle.
- **Ogni modifica è una versione.** Ogni regola e ogni testo conservano la
  loro cronologia, con chi li ha cambiati e quando, e puoi tornare a
  qualsiasi versione.
- **Ogni app riceve le sue regole una volta per sessione**, nel modo in cui
  quell'app le legge davvero, e mai più di quanto ne accetti in una volta.
  palaia controlla ogni modifica rispetto a quel limite e ti dice quale app
  e quale progetto lo supererebbero.
- **Il tuo testo resta tuo.** In un file di istruzioni, palaia scrive solo
  dentro il proprio blocco contrassegnato. Quello che hai scritto attorno
  non viene mai toccato, e se modifichi a mano il blocco di palaia, palaia
  lo segnala e lo lascia com'è finché non decidi tu.
- **Su un computer non succede nulla finché non lo configuri lì.** palaia
  non modifica alcun file e non aggiunge alcun hook su un computer prima che
  tu abbia eseguito `palaia agents setup` su di esso, e puoi fermarlo
  computer per computer in qualsiasi momento.

## Scrivi le tue regole {#write-your-rules}

Apri **Regole degli agenti** nella dashboard. Una regola è un'istruzione
di al massimo 1.000 caratteri. Per ognuna scegli:

- **Per quali app**: ogni app, o solo alcune (per esempio solo Codex).
- **Per quale progetto**: ogni progetto, o uno solo. Un progetto è un
  repository, riconosciuto dal suo remote git o, se non ne ha, dalla sua
  cartella. Aggiungi i tuoi progetti nella scheda **Progetti**.
- **Sempre, o in una situazione**: una regola *sempre* viene inviata per
  intero. Una regola *di situazione* occupa una riga, dice quando si applica
  e cosa cercare prima nella memoria di palaia, per esempio «Prima di una
  release: cerca la checklist della release». Usala per le procedure
  lunghe: restano nella tua memoria, e l'agente le legge quando gli
  servono.
- **Un motivo e una data di revisione**, se vuoi. Una regola che ha
  superato la data di revisione è contrassegnata nella pagina.

Quando due regole sono in contrasto, vince quella più specifica: una regola
per un progetto in un'app viene dopo una regola per ogni app, e l'agente la
legge per ultima. Una regola può anche **sostituirne** una meno specifica:
«Rispondi in tedesco» per un progetto può sostituire lì «Rispondi in
inglese», mentre tutti gli altri progetti mantengono la regola generale.

Hai già delle regole in un file? Incollalo sotto **Importa da testo**: palaia crea
una regola per ogni punto elenco o paragrafo, ti mostra l'elenco e le
aggiunge solo quando confermi.

L'anteprima nella pagina mostra esattamente cosa riceve un'app per un
progetto, e quanto è lungo.

## Come le riceve ogni app {#how-each-app-gets-them}

| App | Come arrivano le regole |
|---|---|
| Claude Code | all'inizio della sessione, tramite il suo hook (o in `CLAUDE.md`, se preferisci) |
| Codex | all'inizio della sessione, tramite il suo hook (o in `AGENTS.md`) |
| Gemini CLI | all'inizio della sessione, tramite il suo hook (o in `GEMINI.md`) |
| Antigravity | all'inizio della sessione, tramite il suo hook (o in `GEMINI.md` o `AGENTS.md`) |
| Claude Desktop, claude.ai, ChatGPT, Grok, LM Studio e altre connessioni | un breve riassunto delle regole generali nelle istruzioni del server, e tutte le regole che valgono con lo strumento `rules_briefing` |

Le prime quattro app girano sul tuo computer e lì hanno bisogno del
programma `palaia` (vedi sotto). Le altre non leggono alcun file sul tuo
computer. Per loro ci sono due vie:

- **Un breve riassunto alla connessione.** Le istruzioni che palaia invia in
  quel momento contengono le tue regole di tipo *sempre* per ogni app e ogni
  progetto, quante ce ne stanno, e chiedono all'agente di recuperare il
  resto. Puoi disattivarlo nella scheda **Come ogni app riceve le regole** con **Invia le regole per
  tutte le app quando un'app di AI si collega**; allora le istruzioni non
  contengono regole.
- **Lo strumento `rules_briefing`.** Restituisce tutte le regole che valgono,
  anche quelle per una situazione e quelle per un'app o un progetto.

Se un'app segua o no le istruzioni del server, dipende dall'app.

Se un agente parte comunque senza le sue regole, diglielo una volta:
«Prendi le tue regole da palaia.» Te lo dice anche la skill di palaia.

## Tieni sincronizzati AGENTS.md e CLAUDE.md {#keep-agentsmd-and-claudemd-in-sync}

Nella scheda **File degli agenti** scrivi un **testo globale per l'agente**,
per ogni sessione, e nella scheda **Progetti** un testo per progetto, ciascuno fino a 8.000 caratteri. Su
ogni computer che configuri, palaia li scrive nei file che ogni app legge:

| App | Per ogni sessione | In un progetto che hai registrato |
|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` | `CLAUDE.local.md` |
| Codex | `~/.codex/AGENTS.md` | `AGENTS.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` | `GEMINI.md` |
| Antigravity | `~/.gemini/GEMINI.md` o `~/.gemini/AGENTS.md` | `AGENTS.md` o `GEMINI.md` |

Il testo di palaia sta tra due righe di marcatura:

```
<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->
…
<!-- palaia:end -->
```

Tutto ciò che sta fuori è tuo. Un file che palaia crea in un repository
resta fuori dai tuoi commit: palaia lo inserisce nel file di esclusione
locale di quel repository, mai in `.gitignore`.

Se un blocco è stato modificato a mano o rimosso su un computer, palaia lo
lascia com'è e lo mostra nella scheda **Computer**. Decidi tu su quel
computer:

```
palaia agents diff
palaia agents resolve ~/.codex/AGENTS.md --take-palaia
palaia agents resolve ~/.codex/AGENTS.md --keep-mine
```

`--take-palaia` riscrive la versione di palaia; `--keep-mine` mantiene la
tua e mette palaia in pausa per quel file finché non riprendi di nuovo la
versione di palaia.

## Hook per ogni app {#hooks-for-every-app}

Nella scheda **Hook** aggiungi comandi che le tue app eseguono in momenti
precisi: quando inizia una sessione, prima o dopo l'esecuzione di uno
strumento, quando l'agente si ferma. palaia configura ogni hook per ogni
app che scegli e che ha quel momento, nel formato proprio di quell'app.

Un hook è un comando che viene eseguito sul tuo computer, quindi **ogni
computer esegue un hook nuovo o modificato solo dopo che l'hai approvato
lì**:

```
palaia agents approve
```

mostra ogni hook in attesa con il suo comando e te lo chiede. Fino ad
allora continua a girare la versione che avevi approvato prima, oppure
nessuna.

Inoltre Codex esegue una voce di hook solo dopo che le hai dato fiducia in
`/hooks`, e te lo chiede di nuovo quando la voce cambia:

- **La voce propria di palaia**, che porta le regole all'inizio di una
  sessione, resta uguale quando cambiano le tue regole, i testi o gli hook.
  Le dai fiducia una volta per computer.
- **La voce di ognuno dei tuoi hook** cambia quando approvi per esso un nuovo
  evento, filtro degli strumenti, comando o tempo massimo. Codex allora te lo
  chiede di nuovo e non esegue l'hook finché non dai fiducia alla nuova voce.

## Configurare un computer {#set-up-a-computer}

Installa prima il piccolo programma `palaia` e fai accedere il computer:
nella dashboard apri **Impostazioni › Dispositivi** e, sotto **Aggiungi un
dispositivo**, copia nel suo terminale la riga per il sistema del computer.
Poi esegui:

```
palaia agents setup
```

Trova le app su quel computer e ti chiede, per ognuna, se le regole
arrivano tramite hook o nel file, se palaia può scrivere il testo per
l'agente e, per ogni file di istruzioni già esistente, se palaia può
aggiungere il suo blocco. Registra un repository per il testo del suo
progetto con:

```
palaia agents repo add ~/code/my-project
```

Per un'app che riceve le sue regole tramite hook, palaia aggiorna i file
anche all'inizio di una sessione, se l'ultima sincronizzazione risale a più
di dieci minuti prima. Altrimenti, e quando vuoi, esegui
`palaia agents sync`, a mano o dal tuo scheduler;
`palaia agents status` mostra ogni file e ogni hook con il suo stato.
`palaia agents remove` toglie tutto ciò che palaia ha aggiunto su quel
computer.

Per fermare palaia su un computer senza andare da lui, usa **Ferma su
questo computer** nella scheda **Computer**: alla sua prossima
sincronizzazione palaia vi toglie i suoi blocchi e hook, e il computer non
riceve regole, file né hook finché non scegli **Riprendi**. Poi esegui una
volta `palaia agents sync` su di esso, per configurare di nuovo tutto.
Fermandolo si cancellano lì anche le tue approvazioni: approva di nuovo i
tuoi hook con `palaia agents approve`.

## Fai gestire le regole alla tua AI {#let-your-ai-manage-the-rules}

Con gli strumenti di amministrazione attivi, un'app AI può elencare,
aggiungere, modificare e togliere per te regole, progetti e hook, scrivere i
testi per l'agente e importare regole dai tuoi vecchi appunti. Può riportare
una versione precedente di una regola o di un testo per l'agente, ma non di
un progetto o di un hook. Ogni modifica
ti mostra prima cosa cambierà e attende la tua conferma. Vedi
[Fai gestire palaia alla tua AI](/manage-palaia/).
