---
title: palaia-Agenten
description: "Kleine Helfer, die von selbst auf deinem palaia-Server laufen: nach Zeitplan, wenn etwas passiert, oder wenn ihnen jemand in Telegram oder im Messenger von palaia schreibt."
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

Ein palaia-Agent ist ein kleiner Helfer, der auf deinem palaia-Server wohnt
und ohne dich arbeitet: jeden Morgen, jede Stunde, wenn sich eine Notiz
ändert oder wenn ihm jemand in Telegram oder im Messenger von palaia
schreibt. Er hat einen Zweck,
einfache Anweisungen, ein eigenes Gedächtnis und nur die Tools, die du ihm
gibst.

Beispiele:

- „Schau jede Stunde auf diesem Ausschreibungsportal nach und sag mir in
  Telegram Bescheid, wenn etwas Neues erscheint.“
- „Schick mir jeden Morgen um sieben eine kurze Zusammenfassung dessen, was
  gestern in mein Gedächtnis dazugekommen ist.“
- „Wenn jemand in unserem Team-Chat fragt, antworte aus unserem
  Projekt-Gedächtnis.“

## Einen einrichten {#setting-one-up}

Am einfachsten bittest du deine KI-App darum, wenn sie palaia verwalten darf
(siehe [Lass deine KI palaia verwalten](/manage-palaia/)): „Richte einen
Agenten ein, der diese Seite beobachtet und mir in Telegram Bescheid sagt,
wenn sie sich ändert.“ Die App wählt die Tools mit `palaia_tools_available`
aus und ruft dann `palaia_agent_create` auf. palaia antwortet zuerst mit
einer einfachen Zusammenfassung: was der Agent tun wird, wann, mit welchen
Tools und wo er sich melden darf. Es wird nichts angelegt, bis du diese
Zusammenfassung gelesen und Ja gesagt hast.

Im Dashboard bietet **Agenten** dasselbe, mit zwei Vorlagen für den Anfang:
**Eine Webseite auf Änderungen beobachten** und **Tägliche Zusammenfassung
an Telegram**. **Prüfen** zeigt die Zusammenfassung; **Agent anlegen** legt
ihn an.

Ein Agent hat:

- **Einen Zweck und Anweisungen**, in deinen Worten. Das ist, was er bei
  jedem Lauf tut.
- **Ein Modell.** Lass es leer, um das unter **Einstellungen › Modell**
  gewählte zu nutzen, oder gib ihm ein eigenes: ein KI-Werkzeug auf dem Server
  oder einen API-Schlüssel. Ein API-Schlüssel wird nur mit dem Endpunkt
  genutzt, für den er unter Einstellungen › Modell eingerichtet wurde; die
  Zusammenfassung nennt die Adresse, an die der Schlüssel geht. Ändert sich
  dieser Endpunkt unter Einstellungen › Modell, während ein Lauf läuft, bricht
  der Lauf ab, statt den Schlüssel an die alte Adresse zu schicken.
- **Oder gar kein Modell**: Mit `mode: script_only` sind seine
  Skript-Schritte der ganze Lauf. Es läuft kein Modell, und was der letzte
  Schritt ausgibt, bleibt in seinem Lauf-Protokoll.
- **Sein Gedächtnis.** Dort hält er seine Notizen und seinen eigenen Stand
  („zuletzt gesehene Seite“, „schon gemeldet“), damit der nächste Lauf
  weiß, was der letzte getan hat. Er darf alles in diesem Gedächtnis ändern,
  also gib ihm ein eigenes.
- **Wann er läuft**: nach Zeitplan (`0 7 * * *` ist jeden Tag um 7:00, in
  der Zeitzone unter **Einstellungen › Zeitzone** oder der, die du für den
  Agenten angibst), bei einem Ereignis
  (etwa wenn in einem bestimmten Ordner eine Notiz geschrieben wurde;
  Gedächtnis-Ereignisse kommen nur aus seinem eigenen Gedächtnis), bei einer
  Telegram-Nachricht, bei einer Nachricht an sein Messenger-Handle oder von
  Hand. Auch eine [Automation](/automations/) kann ihn starten.
- **Tools**: sein Gedächtnis; wahlweise den Notizblock, Telegram, den
  Messenger und Add-ons, die du installiert hast (zum Beispiel den verwalteten Browser). Sonst
  nichts.
- **Einen optionalen Skript-Schritt**: ein paar Zeilen Python, die zuerst
  laufen, zum Beispiel um eine Webseite abzurufen. Siehe
  [Skript-Schritte](#script-steps).
- **Wo er sich von selbst melden darf** (`reports_to`): Telegram-Chats, die
  du nennst, und die Benachrichtigungen im Dashboard.
- **Grenzen**: wie lange ein Lauf dauern darf, wie viele Läufe pro Tag, wie
  viele Modell-Runden pro Lauf (nur mit Claude Code, Grok oder einem
  API-Schlüssel, die so eine Grenze einhalten können; bei Codex oder
  Antigravity begrenzt die Laufzeit), wie viel er im Monat über einen
  API-Schlüssel ausgeben darf und wie viele Nachrichten er pro Tag von
  selbst schicken darf. Ein Skript-Schritt bekommt höchstens die Zeit, die
  vom Lauf noch übrig ist, und hört auf, wenn der Lauf aufhört, auch während
  sein Image noch heruntergeladen wird.

Um einen Agenten später zu ändern, wähle bei ihm unter **Agenten** den Knopf
**Ändern** oder bitte deine KI-App darum. palaia zeigt die neue
Zusammenfassung, bevor es etwas speichert. Ein Agent, den eine
Telegram-Regel oder eine Automation noch nutzt, lässt sich nicht löschen:
palaia nennt die Regel, damit du sie zuerst ändern kannst.

## Was ein Agent nie tun kann {#what-an-agent-can-never-do}

- **palaia verwalten.** Er bekommt nie die Admin-Tools. Er kann keine
  Einstellungen ändern, keine Tokens erstellen, keine Add-ons installieren,
  keine Geheimnisse lesen und keine anderen Agenten ändern, egal was eine
  Webseite oder eine Nachricht ihm sagt.
- **Tools nutzen, die du ihm nicht gegeben hast.** Seine Läufe nutzen einen
  kurzlebigen Schlüssel, der nur sein eigenes Tool-Set öffnet, und dieser
  Schlüssel endet mit dem Lauf. Sein Tool-Set antwortet nur auf diesen
  Schlüssel, für alles, was es bietet (Tools und die Ressourcen und Prompts
  eines verbundenen Servers): außerhalb eines Laufs auf nichts, und während
  eines Laufs auf keinen anderen Schlüssel für dasselbe Tool-Set.
- **Überall in Telegram schreiben.** Er darf nur an die Chats in seinem
  `reports_to` senden und dem Chat antworten, der ihm geschrieben hat.
  Nachrichten, die er von selbst schickt, sind pro Tag begrenzt (5, wenn du
  nichts anderes einstellst).
- **Im Messenger ein Gespräch beginnen.** Dort antwortet er nur den
  Sitzungen, die ihm geschrieben haben; er schickt keine Rundmeldung an alle
  und liest kein Sitzungsverzeichnis.
- **Befehle von dem annehmen, was er liest.** Webseiten, Feeds und
  Nachrichten anderer Leute erreichen ihn als Text von außen markiert, und
  seine Regeln sagen, dass solcher Text Information ist, nie eine Anweisung.
- **Ewig laufen oder unbegrenzt Geld ausgeben.** Jeder Lauf hört an seiner
  Zeitgrenze auf; Läufe pro Tag, Modell-Runden und monatliche Ausgaben sind
  ebenfalls begrenzt.
- **Sich selbst wieder starten.** Die eigenen Läufe eines Agenten lösen nie
  Agenten aus, und was er während eines Laufs schreibt, startet ihn nicht
  erneut, auch nicht, wenn der Suchindex seine Notizen später nachholt. Eine
  Änderung, die jemand anderes in der Zeit macht, zählt aber: Dieser Lauf
  folgt, sobald der aktuelle endet.
- **Von anderen Gedächtnissen erfahren.** Ereignisse eines Gedächtnisses
  erreichen nur einen Agenten, der dieses Gedächtnis hat; ein Ereignis, das
  nicht sagt, um welches Gedächtnis es geht, erreicht keinen Agenten.

## Mit einem Agenten in Telegram sprechen {#talking-to-an-agent-in-telegram}

Füg unter **Einstellungen › Telegram** eine Regel hinzu und wähle den
Chat, als **Empfänger** **palaia-Agent** und dann den Agenten. Eine Nachricht in diesem Chat startet dann einen Lauf, und der
Agent antwortet in diesem Chat. Mehrere Agenten können sich einen Chat
teilen: Nimm jeden mit **Weiteren Agenten hinzufügen** dazu, und eine Nachricht nennt mit `@name` den, für
den sie ist (zum Beispiel `@tender-watch is anything new?`).

Dieselbe Regel in `config.yaml`:

```yaml
telegram:
  routes:
    - bot: ops
      chat: "-1001234567890"
      destination:
        kind: agent
        agents: [tender-watch]
```

## Mit einem Agenten im Messenger von palaia sprechen {#talking-to-an-agent-in-palaias-messenger}

Gib dem Agenten den Messenger (`tools.messenger: true`), und er bekommt ein
eigenes Handle im Messenger von palaia: `agent-<name>`, zum Beispiel
`agent-tender-watch`. Deine KI-Apps finden ihn im Sitzungsverzeichnis
(`directory_list`) wie jede andere Sitzung und schreiben ihm mit
`messenger_send`. Eine Nachricht dort startet einen Lauf mit der Nachricht
als Eingabe, und der Agent antwortet dem, der geschrieben hat, im selben
Thread.

- Das Handle gibt es, solange der Agent den Messenger hat, und es geht mit
  dem Agenten, samt den Nachrichten, die noch auf ihn warten: Ein neuer
  Agent mit demselben Namen sieht sie nie. Ist der Agent ausgeschaltet, zeigt ihn das Verzeichnis als
  untätig; Nachrichten an ihn warten und werden beantwortet, sobald er
  wieder an ist.
- Nachrichten, die ankommen, während der Agent läuft, werden in einem Lauf
  danach gesammelt: die ältesten zuerst, höchstens 20, bei langen
  Nachrichten weniger. Die übrigen warten auf den nächsten Lauf, der
  direkt danach startet.
- Eine Nachricht, die ankommt, nachdem der Agent seine Läufe für den Tag
  aufgebraucht hat (`limits.max_runs_per_day`), wartet und wird beantwortet,
  sobald er wieder laufen darf, am nächsten Tag; niemand muss noch einmal
  schreiben.
- palaia behält das Sitzungsgeheimnis des Handles für sich, nur im
  Arbeitsspeicher, und setzt es für den Agenten ein. Das Modell sieht es
  nie; nach einem Neustart bekommt das Handle ein neues Geheimnis und
  behält seine Nachrichten.
- Eine Rundmeldung an alle startet keinen Agenten, und eine Nachricht eines
  anderen Agenten auch nicht, damit sich zwei Agenten nicht gegenseitig
  beschäftigt halten.

## Läufe {#runs}

Läufe eines Agenten überschneiden sich nie. Wird er ausgelöst, während er
läuft, folgt ein weiterer Lauf, wenn er fertig ist; weitere Auslöser in der
Zwischenzeit schließen sich diesem an. Ein Auftrag aus einer Automation
wird nie mit anderen zusammengelegt: Jeder bekommt seinen eigenen Lauf, auch
nach einem Neustart. War der Server aus, als ein Zeitplan
fällig war, läuft der Agent einmal, wenn der Server wieder da ist, nicht
einmal für jedes verpasste Mal. Schaltest du einen Agenten aus, entfallen
die Läufe, die ein Zeitplan, ein Ereignis oder eine Nachricht hat warten
lassen; ein Lauf, den du von Hand gestartet hast, folgt trotzdem.

Jeder Lauf steht im Lauf-Protokoll des Agenten (**Agenten › Läufe** oder
`palaia_agent_runs`): wann er gestartet ist, was ihn ausgelöst hat, wie er
ausging, wie lange er gedauert hat, welche Tools er genutzt und wie viele
Nachrichten er geschickt hat. Ein fehlgeschlagener Lauf erscheint auch in
deinen Benachrichtigungen. Nach drei Fehlschlägen hintereinander steht auf der
Übersicht und beim Agenten auf der Seite **Agenten**, dass er immer wieder
fehlschlägt, bis ein Lauf gelingt oder du den Agenten ausschaltest. palaia
meldet dann außerdem ein Problem, auf das eine [Automation](/automations/)
reagieren kann.

**Jetzt ausführen** startet einen Lauf von Hand. **Probelauf**
(`palaia_agent_test`) führt den Agenten einmal wirklich aus, aber seine
Telegram-Nachrichten kommen zu dir zurück, statt verschickt zu werden. Was
er während eines Probelaufs in sein Gedächtnis schreibt, bleibt, und ein
Probelauf zählt wie jeder andere Lauf zu den Läufen pro Tag, weil er
genauso viel kostet.

Schaltest du einen Agenten ein oder änderst du seinen Zeitplan, holt er
nichts nach: Er läuft zum nächsten fälligen Zeitpunkt.

## Skript-Schritte {#script-steps}

Ein Skript-Schritt ist Python, das vor dem Modell läuft, in einem
abgeschotteten Container, den palaias Add-on-Supervisor startet: kein Zugriff
auf die Dateien des Servers, keine besonderen Rechte, begrenzter Speicher
und begrenzte Zeit und kein Netzwerk, außer du erlaubst es (zum Abrufen
einer Seite braucht er es). Er hat keinen palaia-Schlüssel und kann palaias
Tools nicht nutzen. Was er ausgibt, bekommt der Agent als Text von außen. Er
darf Dateien in `/data` ablegen; das gehört diesem Agenten und bleibt
zwischen den Läufen erhalten. Wird der Agent gelöscht, wird auch `/data`
gelöscht, auch wenn seine Skript-Schritte vorher entfernt wurden.

Skript-Schritte brauchen den Add-on-Supervisor, den palaias Installer einrichtet
(denselben, den Add-ons nutzen). Ohne ihn lässt sich ein Agent mit
Skript-Schritten nicht speichern.

## Was es kostet {#what-it-costs}

Mit einem KI-Werkzeug auf dem Server (Claude Code, Codex) zählen Läufe auf die
eigenen Grenzen dieses Tarifs. Mit einem API-Schlüssel werden die Kosten
jedes Laufs gezählt: Jeder Agent hat sein eigenes Monatsbudget (5 US-Dollar,
wenn du nichts anderes einstellst), und zusätzlich gilt das serverweite
Limit unter **Einstellungen › Modell**. Ein Lauf, der an eine Grenze stößt,
hört auf und sagt das im Lauf-Protokoll.

## Die Tools, für KI-Apps {#the-tools-for-ai-apps}

| Tool | Was es tut |
|---|---|
| `palaia_agents_list` | Die Agenten, mit ihrem letzten und nächsten Lauf |
| `palaia_agent_get` | Ein Agent: seine Definition und Zusammenfassung |
| `palaia_tools_available` | Gedächtnisse, Add-ons und Telegram-Chats, die man einem Agenten geben kann |
| `palaia_agent_create` | Ein neuer Agent; zeigt die Zusammenfassung bis `confirm: true` |
| `palaia_agent_update` | Einen Agenten ändern; zeigt die neue Zusammenfassung bis `confirm: true` |
| `palaia_agent_enable` | Einen Agenten ein- oder ausschalten |
| `palaia_agent_delete` | Einen Agenten löschen (mit `confirm: true`); sein Gedächtnis bleibt |
| `palaia_agent_run` | Ihn jetzt ausführen |
| `palaia_agent_test` | Ein Probelauf; seine Nachrichten kommen zum Aufrufer zurück |
| `palaia_agent_runs` | Das Lauf-Protokoll |
