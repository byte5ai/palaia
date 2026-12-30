---
title: Agenti di palaia
description: "Piccoli aiutanti che lavorano da soli sul tuo server palaia: a orari fissi, quando succede qualcosa o quando qualcuno scrive loro su Telegram o nel messenger di palaia."
translated_from:
  _frontmatter: "222a83ecf9"
  _intro: "803b08c971"
  setting-one-up: "27eb6230fd"
  what-an-agent-can-never-do: "9bf99991bd"
  talking-to-an-agent-in-telegram: "ba9ff2c5b5"
  talking-to-an-agent-in-palaias-messenger: "d2d49b61f9"
  runs: "2f2f76a739"
  script-steps: "6dd2d8d847"
  what-it-costs: "060a909fd4"
  the-tools-for-ai-apps: "ccf48ff4b6"
---

Un agente di palaia è un piccolo aiutante che vive sul tuo server palaia e lavora senza
di te: ogni mattina, ogni ora, quando cambia una nota o quando qualcuno gli scrive su
Telegram o nel messenger di palaia. Ha uno scopo, istruzioni semplici, una sua memoria e solo gli strumenti che gli
dai tu.

Esempi:

- "Controlla questo portale di gare d'appalto ogni ora e avvisami su Telegram quando
  compare qualcosa di nuovo."
- "Ogni mattina alle sette mandami un breve riepilogo di ciò che la mia memoria ha
  aggiunto ieri."
- "Quando qualcuno fa una domanda nella chat del team, rispondi usando la memoria del
  nostro progetto."

## Crearne uno {#setting-one-up}

Il modo più semplice è chiederlo alla tua app di AI, se ha il permesso di gestire palaia
(vedi [Fai gestire palaia alla tua AI](/manage-palaia/)): "Crea un agente che tenga
d'occhio questa pagina e mi avvisi su Telegram quando cambia." L'app sceglie gli
strumenti con `palaia_tools_available`, poi chiama `palaia_agent_create`. palaia
risponde prima con un riepilogo in parole semplici: cosa farà l'agente, quando, con quali
strumenti e dove potrà farsi sentire. Non viene creato nulla finché non hai letto quel
riepilogo e detto di sì.

Nella dashboard, **Agenti** offre la stessa cosa con due ricette da cui partire:
**Controllare le modifiche di una pagina web** e **Riepilogo giornaliero su Telegram**.
**Verifica** mostra il riepilogo; **Crea agente** lo crea.

Un agente ha:

- **Uno scopo e delle istruzioni**, con parole tue. Sono ciò che fa a ogni esecuzione.
- **Un modello.** Lascialo vuoto per usare quello scelto in **Impostazioni › Modello**,
  oppure dagliene uno suo: uno strumento di AI sul server o una chiave API. Una chiave
  API viene usata solo con l'endpoint per cui è stata impostata in Impostazioni ›
  Modello; il riepilogo indica l'indirizzo a cui va la chiave. Se quell'endpoint cambia
  in Impostazioni › Modello mentre un'esecuzione è in corso, l'esecuzione si ferma invece
  di mandare la chiave al vecchio indirizzo.
- **Oppure nessun modello**: con `mode: script_only` i suoi passaggi di script sono
  l'intera esecuzione. Non gira nessun modello, e ciò che stampa l'ultimo passaggio resta
  nel suo registro.
- **La sua memoria.** Lì tiene le sue note e il suo stato ("ultima pagina vista", "già
  segnalato"), così l'esecuzione successiva sa cosa ha fatto quella precedente. Può
  modificare tutto in quella memoria, quindi dagli una memoria tutta sua.
- **Quando gira**: a orari fissi (`0 7 * * *` vuol dire ogni giorno alle 7:00, nel fuso
  di **Impostazioni › Fuso orario** o in quello che indichi per l'agente), a un evento (per esempio una nota scritta
  in una certa cartella; gli eventi di memoria arrivano solo dalla sua memoria), a un
  messaggio Telegram, a un messaggio al suo handle nel messenger, oppure a mano. Può
  avviarlo anche un'[automazione](/automations/).
- **Strumenti**: la sua memoria; a scelta il blocco appunti, Telegram, il messenger e i
  componenti aggiuntivi che hai installato (il browser gestito, per esempio). Nient'altro.
- **Un passaggio di script facoltativo**: qualche riga di Python che gira per prima, per
  esempio per scaricare una pagina web. Vedi [Passaggi di script](#script-steps).
- **Dove può farsi sentire da solo** (`reports_to`): le chat Telegram che indichi e le
  notifiche della dashboard.
- **Limiti**: quanto può durare un'esecuzione, quante esecuzioni al giorno, quanti turni
  del modello per esecuzione (solo con Claude Code, Grok o una chiave API, che sanno
  rispettare un limite del genere; con Codex o Antigravity il limite è la durata
  dell'esecuzione), quanto può spendere al mese con una chiave API e quanti messaggi al
  giorno può mandare di sua iniziativa. Un passaggio di script non ha più tempo di quello
  che resta all'esecuzione, e si ferma quando si ferma l'esecuzione, anche mentre la sua
  immagine è ancora in download.

Per modificare un agente più tardi, scegli **Modifica** accanto a lui in
**Agenti**, oppure chiedilo alla tua app di AI. palaia mostra il nuovo
riepilogo prima di salvare qualcosa. Un agente ancora usato da una regola di
Telegram o da un'automazione non si può eliminare: palaia indica la regola,
così puoi cambiarla prima.

## Cosa un agente non può mai fare {#what-an-agent-can-never-do}

- **Gestire palaia.** Non riceve mai gli strumenti di amministrazione. Non può cambiare
  impostazioni, creare token, installare componenti aggiuntivi, leggere segreti o
  modificare altri agenti, qualunque cosa gli dica una pagina web o un messaggio.
- **Usare strumenti che non gli hai dato.** Le sue esecuzioni usano una chiave di breve
  durata che apre solo il suo set di strumenti, e quella chiave scade con l'esecuzione. Il
  suo set di strumenti risponde solo a quella chiave, per tutto ciò che offre (gli
  strumenti, e le risorse e i prompt di un server collegato): fuori da un'esecuzione a
  nessuna, e durante un'esecuzione a nessun'altra chiave creata per lo stesso set di
  strumenti.
- **Scrivere ovunque su Telegram.** Può inviare solo alle chat nel suo `reports_to` e
  rispondere alla chat che gli ha scritto. I messaggi che manda di sua iniziativa hanno
  un tetto giornaliero (5, se non imposti diversamente).
- **Iniziare una conversazione nel messenger.** Lì risponde solo alle sessioni che gli
  hanno scritto; non manda annunci a tutti e non legge l'elenco delle sessioni.
- **Prendere ordini da ciò che legge.** Pagine web, feed e messaggi di altre persone gli
  arrivano segnati come testo esterno, e le sue regole dicono che quel testo è
  un'informazione, mai un'istruzione.
- **Girare all'infinito o spendere senza limiti.** Ogni esecuzione si ferma al suo
  limite di tempo; anche esecuzioni al giorno, turni del modello e spesa mensile hanno un
  tetto.
- **Riavviarsi da solo.** Le esecuzioni di un agente non avviano mai altri agenti, e ciò
  che scrive durante un'esecuzione non lo fa ripartire, nemmeno quando l'indice di
  ricerca recupera le sue note più tardi. Una modifica fatta da qualcun altro nel
  frattempo conta comunque: quell'esecuzione segue appena finisce quella in corso.
- **Venire a sapere di altre memorie.** Gli eventi di una memoria arrivano solo a un
  agente a cui è stata data quella memoria; un evento che non dice di quale memoria si
  tratta non arriva a nessun agente.

## Parlare con un agente su Telegram {#talking-to-an-agent-in-telegram}

In **Impostazioni › Telegram**, aggiungi una regola e scegli la chat, **Agente di
palaia** come **Destinatario** e l'agente. Un messaggio in quella chat avvia
allora un'esecuzione, e l'agente risponde in quella chat. Più agenti possono condividere
una chat: aggiungili uno per uno con **Aggiungi un altro agente**, e un messaggio indica a chi è rivolto con `@name` (per esempio
`@tender-watch is anything new?`).

La stessa regola in `config.yaml`:

```yaml
telegram:
  routes:
    - bot: ops
      chat: "-1001234567890"
      destination:
        kind: agent
        agents: [tender-watch]
```

## Parlare con un agente nel messenger di palaia {#talking-to-an-agent-in-palaias-messenger}

Dai all'agente il messenger (`tools.messenger: true`) e riceve un suo handle nel
messenger di palaia: `agent-<name>`, per esempio `agent-tender-watch`. Le tue app di AI
lo trovano nell'elenco delle sessioni (`directory_list`) come qualsiasi altra sessione e
gli scrivono con `messenger_send`. Un messaggio lì avvia un'esecuzione con il messaggio
come input, e l'agente risponde a chi ha scritto, nello stesso thread.

- L'handle esiste finché l'agente ha il messenger, e se ne va con l'agente, insieme ai
  messaggi che lo aspettano ancora: un nuovo agente con lo stesso nome non li vede mai.
  Mentre
  l'agente è disattivato, l'elenco lo mostra come inattivo; i messaggi per lui aspettano
  e ricevono risposta appena viene riattivato.
- I messaggi che arrivano mentre l'agente gira vengono raccolti in un'esecuzione
  successiva: prima i più vecchi, al massimo 20, o meno se sono lunghi. Gli altri
  aspettano l'esecuzione seguente, che parte subito dopo.
- Un messaggio che arriva quando l'agente ha esaurito le sue esecuzioni del giorno
  (`limits.max_runs_per_day`) aspetta e riceve risposta appena l'agente può girare di
  nuovo, il giorno dopo; nessuno deve scrivere di nuovo.
- palaia tiene per sé il segreto di sessione dell'handle, solo in memoria, e lo inserisce
  per l'agente. Il modello non lo vede mai; dopo un riavvio l'handle riceve un nuovo
  segreto e conserva i suoi messaggi.
- Un annuncio a tutti non avvia un agente, e nemmeno un messaggio di un altro agente,
  così due agenti non possono tenersi occupati a vicenda.

## Esecuzioni {#runs}

Le esecuzioni di uno stesso agente non si sovrappongono mai. Se viene attivato mentre
sta girando, un'altra esecuzione segue quando ha finito; le ulteriori attivazioni nel
frattempo confluiscono in quella. Un ordine di un'automazione non viene mai unito ad
altri: ognuno ha la sua esecuzione, anche dopo un riavvio. Se il server era spento quando era previsto un orario,
l'agente gira una volta quando il server torna acceso, non una volta per ogni appuntamento
perso. Disattivare un agente scarta le esecuzioni che un orario, un evento o un messaggio
avevano lasciato in attesa; un'esecuzione avviata a mano segue comunque.

Ogni esecuzione è nel registro dell'agente (**Agenti › Esecuzioni**, oppure
`palaia_agent_runs`): quando è iniziata, cosa l'ha avviata, come è finita, quanto è
durata, quali strumenti ha usato e quanti messaggi ha mandato. Un'esecuzione fallita
compare anche nelle tue notifiche. Dopo tre fallimenti di fila la Panoramica e la riga
dell'agente nella pagina **Agenti** dicono che continua a fallire, finché un'esecuzione
riesce o disattivi l'agente. palaia segnala allora anche un problema a cui
un'[automazione](/automations/) può reagire.

**Esegui ora** avvia un'esecuzione a mano. **Prova** (`palaia_agent_test`) fa girare
l'agente una volta davvero, ma i suoi messaggi Telegram tornano a te invece di essere
inviati. Ciò che scrive nella sua memoria durante una prova resta, e una prova conta
tra le esecuzioni al giorno come qualsiasi altra esecuzione, perché costa lo stesso.

Attivare un agente o cambiarne l'orario non recupera nulla: viene eseguito
alla prossima scadenza prevista.

## Passaggi di script {#script-steps}

Un passaggio di script è codice Python che gira prima del modello, in un container
blindato avviato dal supervisore dei componenti aggiuntivi di palaia: nessun accesso ai
file del server, nessun diritto speciale, memoria e tempo limitati, e nessuna rete a meno
che tu non la consenta (per scaricare una pagina serve). Non ha una chiave di palaia e
non può usare gli strumenti di palaia. Ciò che stampa viene passato all'agente come testo
esterno. Può tenere file in `/data`, che appartiene a quell'agente e resta tra
un'esecuzione e l'altra. Eliminare l'agente elimina anche `/data`, anche se i suoi
passaggi di script erano stati rimossi prima.

I passaggi di script hanno bisogno del supervisore dei componenti aggiuntivi che
l'installer di palaia configura (lo stesso che usano i componenti aggiuntivi). Senza di
esso, un agente con passaggi di script non si può salvare.

## Quanto costa {#what-it-costs}

Con uno strumento di AI sul server (Claude Code, Codex), le esecuzioni contano sui limiti
di quel piano. Con una chiave API, il costo di ogni esecuzione viene conteggiato:
ogni agente ha un suo budget mensile (5 dollari USA, se non imposti diversamente), e in
più vale il limite di tutto il server in **Impostazioni › Modello**. Un'esecuzione che
raggiunge un limite si ferma e lo scrive nel registro.

## Gli strumenti, per le app di AI {#the-tools-for-ai-apps}

| Strumento | Cosa fa |
|---|---|
| `palaia_agents_list` | Gli agenti, con la loro ultima e prossima esecuzione |
| `palaia_agent_get` | Un agente: la sua definizione e il riepilogo |
| `palaia_tools_available` | Memorie, componenti aggiuntivi e chat Telegram che si possono dare a un agente |
| `palaia_agent_create` | Un nuovo agente; mostra il riepilogo finché non c'è `confirm: true` |
| `palaia_agent_update` | Modifica un agente; mostra il nuovo riepilogo finché non c'è `confirm: true` |
| `palaia_agent_enable` | Attiva o disattiva un agente |
| `palaia_agent_delete` | Cancella un agente (con `confirm: true`); la sua memoria resta |
| `palaia_agent_run` | Lo esegue subito |
| `palaia_agent_test` | Una prova; i suoi messaggi tornano a chi l'ha chiesta |
| `palaia_agent_runs` | Il registro delle esecuzioni |
