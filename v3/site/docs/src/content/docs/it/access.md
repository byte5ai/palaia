---
title: Set di strumenti e accesso
description: Fin dove arriva la tua memoria, chi può accedere e cosa può fare davvero ogni strumento collegato.
translated_from:
  _frontmatter: "930463ee16"
  _intro: "4dba5b2f72"
  where-your-hub-can-be-reached-from: "ca81b2ba9e"
  who-can-sign-in: "cd2bfdc79b"
  what-each-connected-tool-can-do: "cb41f509cf"
  tool-sets: "5e1f560994"
  apps-that-sign-in-with-your-account: "7055ef7015"
  if-something-looks-wrong: "8f4a392543"
---

In questa pagina ci sono tre domande distinte, ed è utile tenerle separate: **da dove**
si può raggiungere il tuo hub, **chi** può accedere per gestirlo e **cosa** può fare
ogni singolo strumento collegato una volta dentro.

## Da dove si può raggiungere il tuo hub {#where-your-hub-can-be-reached-from}

Si imposta durante la prima configurazione e si può cambiare in seguito nella dashboard,
in **Impostazioni › Accesso e login**:

- **Privato**: solo i dispositivi della tua rete o della tua VPN. Niente al di fuori di
  esse può raggiungerlo, punto. È l'impostazione predefinita sicura, e la scelta giusta
  se anche tutti gli strumenti di AI che usi girano sulla tua macchina o nella tua rete.
- **Cloud**: le app di AI possono collegarsi da internet; la dashboard resta privata. È
  per gli strumenti che si collegano dal servizio di un'azienda invece che dal tuo
  dispositivo (un'app sul telefono, un assistente sul web) e che hanno bisogno di un
  indirizzo che possano davvero raggiungere. L'accesso con account si attiva nello stesso
  momento; non c'è modo di esporre la tua memoria a internet senza.
- **Pubblico**: come Cloud, ma in più è raggiungibile da internet anche la dashboard di
  gestione, non solo il punto di connessione della tua memoria. Prima che sia consentito
  passa una checklist più severa, ed è la scelta giusta in meno situazioni rispetto a
  Cloud: la maggior parte di chi vuole raggiungere la propria memoria da internet non ha
  bisogno di esporre anche la dashboard.

Qualunque cosa scegli, [Collega la tua AI](/connect/) ti dice, strumento per strumento,
esattamente cosa serve perché quello specifico strumento ti raggiunga: ad alcuni basta
Privato, altri hanno bisogno che Cloud sia attivo.

## Chi può accedere {#who-can-sign-in}

La dashboard stessa (la schermata in cui sfogli la tua memoria, approvi proposte,
aggiungi strumenti e cambi tutto questo) ha un suo accesso, separato da qualsiasi cosa
usi uno strumento di AI per collegarsi. Durante la prima configurazione, direttamente
nel browser, una persona viene impostata come amministratore. palaia tiene esattamente
un account di questo tipo: per cambiarne la password in seguito, esegui
`palaia oauth set-password --username <name>` dove gira l'hub (in Docker, metti
`docker exec -it palaia` davanti), oppure collega un fornitore di accesso
(GitHub, o l'OpenID Connect della tua azienda): a quel punto è l'elenco di chi è
ammesso presso quel fornitore a decidere chi può accedere.

## Cosa può fare ogni strumento collegato {#what-each-connected-tool-can-do}

Ogni strumento di AI che colleghi riceve una sua connessione con un nome ("Claude Code
sul mio portatile", "l'assistente dell'ufficio") invece di una password condivisa che
usano tutti. Ognuna si può limitare esattamente a ciò che le serve:

- Quale memoria o quali memorie può vedere, se ne hai più di una.
- Se può solo consultare, oppure anche salvare e modificare.

![La pagina delle app di AI: tre app collegate con lo stato e l'ultima richiesta e, sotto, quelle che puoi ancora collegare](./images/access-apps.webp)

Conta soprattutto quando uno strumento si trova in un posto meno affidabile del tuo
portatile (un servizio condiviso, qualcosa che stai provando), dove preferiresti che
potesse consultare ma mai scrivere nulla. Revocare una connessione ha effetto subito e
non tocca nessuna delle altre.

## Set di strumenti {#tool-sets}

Un set di strumenti decide cosa vede un'app di AI: quali memorie, quali [componenti
aggiuntivi](/marketplace/) e se riceve gli strumenti del blocco appunti e di Telegram.
Ogni app si collega tramite uno di essi. Un'app che non ne ha scelto nessuno usa il set
di strumenti **default**, che comprende tutte le memorie; alla maggior parte delle
configurazioni basta quello.

Per crearne un altro, apri **Impostazioni › Avanzate › Set di strumenti** e clicca su
**Nuovo set di strumenti**. Il suo nome nell'indirizzo diventa parte dell'indirizzo
dell'app (`…/mcp/` seguito dal nome) e non si può cambiare in seguito. Nel set di
strumenti spunti:

- **Memorie che questo set di strumenti può vedere** e **Componenti aggiuntivi che
  questo set di strumenti può usare**.
- **Includi gli strumenti del blocco appunti**, per brevi valori condivisi.
- **Includi gli strumenti di Telegram**, così le app con questo set di strumenti possono
  inviare tramite i tuoi bot, ma solo nelle chat che [Telegram](/telegram/) consente a
  questo set di strumenti.
- In **Nascondi singoli strumenti**, qualsiasi strumento che vuoi far sparire
  dall'elenco dell'app.

Anche altre schermate assegnano le cose per set di strumenti: quando installi un
componente aggiuntivo (**Set di strumenti che lo ricevono**, visibile quando ne hai più
di uno) e quando scegli
chi può usare una [credenziale](/credentials/) (**Chi può usarla › Connessioni delle
app di AI**). Cambiare un set di strumenti fa ricollegare le app collegate a esso.

## App che accedono con il tuo account {#apps-that-sign-in-with-your-account}

Le app che si collegano da internet, come Claude e ChatGPT, accedono con il tuo account
palaia invece di usare una chiave. Una volta attivo l'accesso cloud, Claude Code può
fare lo stesso, tramite l'indirizzo cloud di palaia (vedi [Claude Code
CLI](/connect/clients/claude-code-cli/)). Un accesso del genere non ha una chiave da
revocare. Ogni app che ha fatto l'accesso risulta collegata nella pagina **App di AI**.
Il suo pannello dice quando ha fatto l'accesso o inviato l'ultima richiesta e offre
**Esci**. Dopo, l'app non può più rinnovare il suo accesso e smette di consultare e
salvare non appena scade quello attuale, entro 15 minuti per impostazione predefinita.

Un'app resta collegata solo se l'ha chiesto quando si è collegata la prima volta, oppure
se non ha indicato alcun metodo di accesso. Claude, Claude Code, Codex e l'estensione
per Claude Desktop restano collegati. Un'app che non l'ha chiesto rifà l'accesso ogni
volta che il suo accesso scade, dopo 15 minuti per impostazione predefinita.

## Se qualcosa sembra sbagliato {#if-something-looks-wrong}

Lo stato della connessione di uno strumento viene controllato separatamente dallo
strumento e dal tuo hub, e i due controlli non sempre coincidono nel momento esatto in
cui accedi: uno strumento può segnalare per un attimo "not connected" subito prima di
collegarsi davvero. [Risoluzione dei problemi e FAQ](/troubleshooting/)
tratta questo e le altre asperità che conviene conoscere in anticipo.
