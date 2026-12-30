---
title: Riordina la tua memoria
description: Come palaia unisce i doppioni, sistema le note importate e segna quelle superate, cosa non fa mai e come annullare.
translated_from:
  _frontmatter: "654c47ad92"
  _intro: "62b9e08533"
  you-decide-per-memory: "64f98e216b"
  what-a-run-does: "658e0600c8"
  what-it-never-does: "845504508a"
  the-journal-and-undo: "9e578bc1d5"
  which-model-and-what-it-costs: "47de214ea9"
---

Con il tempo una memoria si sfilaccia. Lo stesso fatto finisce in tre note, le note
importate restano in `imported/<source>/` invece che dove dovrebbero stare, e una nota
vecchia dice qualcosa che una più recente contraddice. palaia può fare ordine al posto
tuo. Lo fa solo dopo che hai detto se e come, per ogni memoria.

## Decidi tu, memoria per memoria {#you-decide-per-memory}

palaia lo chiede in quattro punti, e non cambia nulla finché non hai risposto:

- quando configuri palaia (il passaggio **Quando riordinare**),
- nella Panoramica: senza modello dice che palaia non riordina ancora, con
  **Configura** (che apre **Configura il riordino**) e **Non riordinare**;
  dopo questa risposta non dice più nulla. Con un modello, nomina ogni
  memoria senza risposta su quando riordinare e porta a quel passaggio. Le
  memorie che palaia può solo leggere non contano mai,
- prima di ogni importazione (la schermata di importazione della dashboard, la tua AI
  nella chat, oppure `palaia import` sulla riga di comando),
- in qualsiasi momento in **Memorie › Riordino**.

Le risposte possibili sono tre:

| Risposta | Cosa succede |
|---|---|
| **Non riordinare** | palaia non cambia mai le tue note da solo. |
| **Suggerisci modifiche, decido io** | palaia propone cosa fare; ogni proposta aspetta in **Memorie › Da controllare** finché non la approvi o la rifiuti. |
| **Riordina automaticamente** | palaia fa le modifiche da solo e le elenca tutte nel registro, dove puoi annullarle. |

Scegli anche quando: dopo ogni importazione nella memoria, ogni giorno o ogni settimana
a un'ora che scegli tu, oppure solo quando premi **Esegui ora**. Anche la tua AI può
avviare un'esecuzione quando glielo chiedi (`<memory>_memory_consolidate_run`), e sulla
riga di comando `palaia consolidate <memory>` fa lo stesso.

Gli orari valgono nel fuso orario scelto in **Impostazioni › Fuso orario** (senza
una scelta, quello del tuo server palaia) e seguono l'ora legale.
Un'esecuzione che arriva mentre è ancora in corso un'importazione nella
memoria la aspetta, e prima decide la risposta che hai dato per quella
importazione: con «Non riordinare» l'esecuzione in attesa si ferma, con
«Suggerisci modifiche, decido io» si limita a suggerire. Se dopo sei ore
l'importazione è ancora in corso, l'esecuzione si ferma senza cambiare nulla.

## Cosa fa un'esecuzione {#what-a-run-does}

palaia cerca le note che vanno insieme: doppioni esatti, note con lo stesso titolo, note
dal contenuto molto simile, note ancora in `imported/` e link che non portano da nessuna
parte. Guarda solo le note cambiate dall'ultima esecuzione, quindi un'esecuzione su una
memoria che non è cambiata non costa nulla.

Per ogni gruppo, un modello di AI valuta cosa fare. Può proporre di:

- **unire** due note in una (ogni fatto e ogni link di entrambe vengono mantenuti),
- **spostare** una nota nella cartella in cui deve stare,
- **rinominare** una nota,
- **aggiungere** una riga mancante a una nota,
- **riscrivere** il testo di una nota, purché ogni fatto, link e fonte restino; da solo
  palaia si limita a riordinare e aggiungere, e una riscrittura che toglie testo è
  sempre un suggerimento che approvi tu,
- **segnare una nota come sostituita** da una più recente.

Il modello si limita a leggere; non può scrivere nulla. palaia controlla ogni proposta
con codice normale prima di modificare una nota e la rifiuta se farebbe perdere un
fatto, un link o una fonte, romperebbe un link alla nota, toccherebbe qualcosa fuori dal
gruppo o finirebbe in `inbox/`, `review/` o `meta/`. Ciò che il modello lascia stare non
gli viene richiesto di nuovo finché una di quelle note non cambia.

## Cosa non fa mai {#what-it-never-does}

- **Non cancella mai una nota.** Una nota unita o superata viene segnata `superseded` e
  spostata in `archive/`, con un link alla nota che la sostituisce. I link alla vecchia
  nota continuano a funzionare.
- **Non tocca le note che hai scritto tu.** Una nota modificata per ultima da una
  persona resta com'è, a meno che tu non lo consenta in **Memorie › Riordino**.
  Questo vale anche per le modifiche che fai tu stesso con un commit git: conta come di
  palaia solo una nota che palaia stesso ha modificato per ultimo. Una nota con la riga
  `consolidation: locked` nella sua intestazione non viene mai modificata.
- **Non tocca le voci veloci in attesa di essere archiviate.** Le voci in **Da
  riordinare** le archivia il processo in background di palaia, vedi
  [La tua memoria](/memory/).
- **Fa al massimo 50 modifiche per esecuzione** (puoi impostare da 1 a 500), e chiede al
  modello al massimo di 200 gruppi, o di tanti quante sono le modifiche che permetti se
  sono di più. Il resto aspetta l'esecuzione successiva,
  anche un gruppo le cui modifiche non stanno in ciò che resta di un'esecuzione.
- **Non sovrascrive mai una modifica più recente.** Se tu o una delle tue app modificate
  una nota mentre palaia la sta guardando, palaia la lascia stare e la riguarda la volta
  successiva. Un suggerimento che approvi più tardi non viene applicato se nel frattempo
  una delle sue note è cambiata.

## Il registro e l'annullamento {#the-journal-and-undo}

Ogni esecuzione compare nel registro in **Memorie › Riordino**, la più recente per
prima, con quanti gruppi palaia ha esaminato e quanti restano per la prossima volta.
Un'esecuzione che ha cambiato qualcosa è anche una nota in `meta/consolidation/`.
**Mostra i dettagli** elenca ogni modifica e ciò che è rimasto invariato, con la
motivazione del modello. **Annulla** ripristina una modifica o l'intera
esecuzione.

palaia annulla una modifica solo se nessuno ha modificato la nota da allora. Se tu o
un'app di AI l'avete cambiata dopo, l'annullamento viene rifiutato e ti dice quale
modifica successiva è d'intralcio, così non perdi nulla di ciò che hai fatto dopo.
Un annullamento riporta ogni nota esattamente com'era, compresi i commenti nella
sua intestazione, e ripristina tutte le note di una modifica o nessuna.

## Quale modello, e quanto costa {#which-model-and-what-it-costs}

Un'esecuzione usa il modello che hai scelto in **Impostazioni › Modello** (vedi
[Strumenti di AI sul tuo server](/ai-tools/)); una memoria può anche usare un modello
suo. Senza un modello non si riordina nulla, qualunque cosa tu abbia risposto. Con una
chiave API vale il limite di spesa mensile che hai impostato lì: quando viene raggiunto,
le esecuzioni si fermano fino al mese successivo e il registro lo dice. Ogni gruppo di
note è una breve chiamata al modello; una memoria che non è cambiata non ne fa nessuna.

Quando il modello scelto non può lavorare (lo strumento di AI è disconnesso
o non è più installato, palaia non può eseguirlo in modo sicuro su questo
server, oppure la chiave API ha raggiunto il limite mensile), la Panoramica
dice **palaia non può riordinare adesso**, con **Correggi**.
