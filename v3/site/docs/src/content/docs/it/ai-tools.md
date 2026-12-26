---
title: Usa gli strumenti di AI sul tuo server palaia
description: Lascia che palaia riordini la tua memoria con Claude Code, Codex, Antigravity o Grok Build, collegati sul tuo server con il tuo piano, oppure con una chiave API.
translated_from:
  _frontmatter: "5ffea00879"
  _intro: "c3093c8288"
  which-tools: "88c6d05752"
  install-and-sign-in-from-the-dashboard: "5f88e50b7f"
  what-palaia-never-touches: "a7cff2003f"
  what-runs-cost: "cb1d89c4c4"
  if-something-doesnt-work: "11aedf0fbc"
---

palaia può archiviare le nuove note e riordinare la tua memoria in background. Per
farlo gli serve un modello. Il modo migliore è uno strumento di AI che paghi già, con
l'accesso fatto **sul tuo server palaia** con il tuo piano. Funziona anche una chiave
API, ma allora paghi il fornitore per ogni esecuzione.

Scegli in **Impostazioni › Modello**. Senza un modello, palaia semplicemente non
riordina; tutto il resto funziona come prima. Finché non scegli un modello o non
rispondi «Non riordinare», la Panoramica te lo ricorda, e il suo pulsante
**Configura** apre **Configura il riordino**: il modello, poi quando
riordinare ogni memoria, poi cosa succede ora. Se lo strumento di AI scelto
è disconnesso o non c'è più, o se la chiave API ha raggiunto il limite
mensile, la Panoramica ti avvisa, e **Correggi** ti riporta al modello.

## Quali strumenti {#which-tools}

| Strumento | Accesso | Note |
|---|---|---|
| Claude Code (Anthropic) | il tuo piano Claude | chiede 4 GB di memoria sul server |
| Codex (OpenAI) | il tuo piano ChatGPT | richiede che l'accesso tramite dispositivo sia attivo, vedi sotto |
| Antigravity (Google) | il tuo account Google | l'uscita avviene dentro Antigravity stesso |
| Grok Build (xAI) | il tuo piano Grok | richiede un Linux più recente (glibc 2.28 o successiva) |

Tutti e quattro girano su server Linux con processori Intel/AMD (x86-64) o ARM (arm64),
Raspberry Pi compreso.

## Installare e accedere dalla dashboard {#install-and-sign-in-from-the-dashboard}

Apri **Impostazioni › Strumenti di AI**. Ogni strumento ha una riga:

- **Non installato**: *Installa* esegue l'installer ufficiale dello strumento sul tuo
  server. Mentre gira ne vedi l'output.
- **Accesso non effettuato**: *Accedi* apre una piccola finestra di terminale che esegue
  solo la procedura di accesso dello strumento. Lo strumento stampa un link e spesso un
  codice. palaia trasforma il link in un pulsante e mostra il codice in grande con un
  pulsante per copiarlo: apri il link, accedi con il tuo account, inserisci il codice.
  Con Claude Code e Antigravity il browser mostra poi un codice che incolli di nuovo
  nella finestra di terminale.
  La finestra si chiude quando l'accesso è fatto, al più tardi dopo 15 minuti.
- **Accesso effettuato**: la riga mostra il tuo piano. *Esci* esegue la procedura di
  uscita dello strumento.
- **Accesso non controllato**: palaia non è riuscito a controllare l'accesso proprio
  ora, per esempio perché il controllo ci ha messo troppo. Può darsi benissimo che
  l'accesso sia fatto. *Controlla di nuovo* chiede ancora una volta; finché quel
  controllo non va a buon fine, non puoi scegliere lo strumento come modello di palaia.
- **Controllo in corso**: palaia si assicura che lo strumento si possa limitare prima
  di proporlo (vedi sotto). Avviene dopo il primo accesso e dopo ogni
  aggiornamento dello strumento, e richiede fino a 5 minuti.
- **Controllo non concluso**: il controllo si è fermato senza risultato, allo
  scadere dei suoi 5 minuti o al limite di utilizzo dello strumento. palaia
  riprova dopo 10 minuti; *Controlla di nuovo* sulla riga lo avvia subito.
- **Non utilizzabile**: durante il controllo lo strumento ha fatto qualcosa che gli era
  stato detto di non fare. palaia non lo propone.

**Codex:** prima di accedere, attiva *device code sign-in* nelle impostazioni di
sicurezza del tuo account ChatGPT, altrimenti l'accesso viene rifiutato.

**Grok Build:** palaia tiene il proprio accesso a Grok separato da quello che magari
usi già sul server, perché solo così Grok si può limitare. Accedi una volta dalla
dashboard, anche se usi già Grok lì: nella finestra di accesso scegli *Sign in with Grok*
(frecce, poi Invio) e apri il link; la pagina potrebbe dire Cursor. Per via di questa
scelta, un'app di AI non può fare l'accesso a Grok Build al posto tuo.

**Dalla tua app di AI:** un'app a cui hai permesso di [gestire palaia](/manage-palaia/)
può fare lo stesso per te. Chiedile per esempio di far accedere Claude Code: ti dà il
link e il codice e, per Claude Code e Antigravity, ti chiede il codice che il browser ti
mostra dopo. Non vede mai la tua password né i dati di accesso dello strumento.

Se un [percorso di rete](/network-route/) fa passare uno strumento da un proxy o
da un nodo di uscita, la sua riga dice se palaia può bloccare ogni altra uscita
verso internet. Uno strumento il cui percorso non funziona non viene avviato.

Le righe compaiono solo se palaia è stato installato con l'installer (`get.palaia.ai`)
o con l'immagine per Raspberry Pi. Con Docker Compose, Synology o un app store non c'è
nulla a cui accedere sul server; lì usa una chiave API.

## Cosa palaia non tocca mai {#what-palaia-never-touches}

- **I tuoi accessi.** Ogni strumento conserva il proprio accesso dove lo tiene sempre.
  palaia non chiede, legge, copia né conserva mai una password, un token o una sessione
  di questi strumenti, e nulla della finestra di accesso viene salvato o registrato.
- **I tuoi file e le tue impostazioni.** Ogni esecuzione avvia lo strumento in una
  cartella vuota con tutte le funzioni integrate disattivate: niente comandi, niente
  accesso ai file, niente web, nessuna delle tue impostazioni, plugin o altre
  connessioni. L'unica cosa che può usare è la tua memoria palaia, tramite un
  lasciapassare che vale per quella sola esecuzione e solo per archiviare e riordinare.
- **Qualsiasi cosa a cui uno strumento non si attiene.** Prima che una versione di uno
  strumento venga usata per la prima volta, palaia le chiede di eseguire un comando e di
  scrivere un file. Se succede qualcosa, quello strumento non viene proposto. Questo
  controllo costa una piccola richiesta sul tuo piano per ogni versione dello strumento.

Se ne occupa un piccolo aiutante sul server. Lo configura l'installer (puoi saltarlo con
`PALAIA_NO_AI_TOOLS=1`; le esecuzioni successive e gli aggiornamenti se lo ricordano).
Gira come l'utente che ha installato palaia, così trova gli strumenti a cui quell'utente
ha già fatto l'accesso; se installi come `root`, gira come utente a sé, senza diritti
speciali. Su un server che palaia ha [messo in sicurezza](/install/#a-new-server) gira
sempre come utente a sé: gli strumenti che avevi installato con il tuo account vengono
installati di nuovo per lui, e la Panoramica e questa pagina indicano quelli a cui
accedere di nuovo, perché i tuoi accessi restano legati al tuo account. Non ha nessuna
porta di rete; solo palaia può parlarci.

## Quanto costano le esecuzioni {#what-runs-cost}

- **Con il tuo piano:** niente in più. Però ogni esecuzione conta sugli stessi limiti di
  utilizzo di quando usi tu lo strumento. Se si raggiunge un limite, palaia si ferma in
  modo ordinato e riprova più tardi.
- **Con una chiave API:** il fornitore addebita ogni esecuzione. palaia mostra il costo
  del mese in corso, calcolato da ciò che riporta il fornitore, e si ferma quando viene
  raggiunto il limite mensile che hai impostato. Supportati: Anthropic, OpenAI, Google
  Gemini, xAI e qualsiasi servizio che parli l'API di OpenAI (compreso un modello che
  gira sul tuo computer). La chiave finisce nell'archivio cifrato dei segreti di palaia
  e non viene mai più mostrata. Se palaia non riesce a leggere quanto ha speso la chiave,
  non fa esecuzioni con essa finché non ci riesce, e **Impostazioni › Modello** lo dice.

## Se qualcosa non funziona {#if-something-doesnt-work}

- **Nessuna riga in Impostazioni › Strumenti di AI:** questo palaia non ha l'aiutante.
  Esegui di nuovo l'installer con `PALAIA_NO_AI_TOOLS=0`, oppure usa una chiave API.
- **Il link di accesso non funziona:** i link di accesso durano poco. Chiudi la finestra
  e avvia di nuovo *Accedi*.
- **La finestra di accesso si è fermata con un messaggio su troppo output:** una
  procedura di accesso che stampa molto più di quanto faccia qualsiasi accesso viene
  fermata. Avvia di nuovo *Accedi*.
- **"Non utilizzabile":** aggiorna lo strumento (di nuovo *Installa*) e *Controlla di
  nuovo*. Se resta così, usa un altro strumento o una chiave API.
