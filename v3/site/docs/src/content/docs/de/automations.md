---
title: Automationen
description: "Wenn das passiert, tu dies: kleine Regeln, die auf das reagieren, was in deinem Gedächtnis passiert, ganz ohne Tippen."
translated_from:
  _frontmatter: "174011e1b9"
  _intro: "3d90bd74b6"
  the-shape-of-a-rule: "839a186376"
  a-few-to-start-from: "73219c70f0"
  trying-a-rule-before-its-live: "9676467ed0"
  agent-targets: "d0ba6f44e7"
  webhooks: "da8af098ad"
---

Eine Automation ist eine einfache Regel nach dem Muster „wenn das passiert,
dann tu dies“. Du richtest sie über ein Formular im Dashboard ein; Code
schreiben musst du dafür nicht.

## Wie eine Regel aufgebaut ist {#the-shape-of-a-rule}

Jede Automation hat dieselben drei Teile:

1. **Wenn**: etwas, das passiert ist. Eine Notiz wird erstellt, geändert
   oder erfasst, palaia braucht deine Prüfung, palaia ist mit dem Einordnen
   von Notizen fertig, ein Problem wird gefunden, eine KI-App verbindet sich
   zum ersten Mal, seit palaia gestartet ist, oder einfach irgendetwas.
2. **Nur wenn**: eine optionale Bedingung, die eingrenzt, damit die Regel
   nur in den Fällen auslöst, die dich wirklich interessieren. Sie prüft,
   was passiert ist, woher es kam, in welchem Gedächtnis es passiert ist
   oder ein Detail des Ereignisses, zum Beispiel „nur für das Gedächtnis
   `work`“.
3. **Dann**: was passiert. **Mir eine Benachrichtigung schicken** (im
   Dashboard angezeigt), **Eine Notiz im Eingang eines Gedächtnisses
   speichern** (bei den neuen Notizen, die palaia einordnet), **Einen Wert im Notizblock speichern**, **Einen meiner
   palaia-Agenten starten**, **Über den Messenger von palaia eine Nachricht
   senden** (an eine KI-Sitzung, auch an eine Claude-Code-Sitzung) oder
   **An einen externen Agenten übergeben (Agenten-Ziel)**, siehe
   [Agenten-Ziele](#agent-targets). Willst du jedes Ereignis an ein anderes
   System schicken, nimm einen [Webhook](#webhooks).

Was palaia für eine Regel selbst erledigt, passiert pro Ereignis einmal.
Hält palaia mittendrin an, bringt es die Regel nach dem Neustart zu Ende,
ohne eine zweite Nachricht, Benachrichtigung, Notiz oder einen zweiten
Agentenlauf.

Regeln drehen sich nicht im Kreis. Eine Notiz, die eine Regel speichert,
löst keine andere Regel aus, und eine Regel startet nie einen palaia-Agenten
wegen etwas, das er selbst getan hat. Notizen, die Regeln und Agenten
speichern, ordnet palaia beim nächsten regulären Durchgang ein, meist
innerhalb von 15 Minuten.

![Das Formular für eine neue Automation: Name, Wenn ein Problem gefunden wird, eine optionale Bedingung, Dann eine Benachrichtigung schicken](./images/automations-editor.webp)

## Ein paar Regeln für den Anfang {#a-few-to-start-from}

Ist die Liste noch leer, bietet die Seite „Automationen“ eine Handvoll
fertiger Regeln an, zum Beispiel „Benachrichtige mich, wenn palaia eine
Prüfung braucht“. Wählst du eine aus, füllt sie den Editor mit der fertig
gebauten Regel. Es läuft nichts, bis du sie selbst geprüft und gespeichert
hast.

## Eine Regel ausprobieren, bevor sie aktiv ist {#trying-a-rule-before-its-live}

Jede Regel hat einen Knopf **Testen**, der sie sofort einmal ausführt. Der
Test schickt keine echten Ereignisdaten mit. Eine Regel mit Bedingung zeigt
deshalb meist **Bedingung nicht erfüllt** und tut nichts. Eine Regel
ohne Bedingung führt ihre Aktion wirklich aus: Sie schickt die
Benachrichtigung, speichert die Notiz oder setzt den Wert. Prüf also, was
der „Dann“-Teil tut, bevor du testest. Jedes Mal, wenn eine Regel auslöst,
echt oder als Test, wird das mit dem Ergebnis festgehalten. So siehst du auf
einen Blick, ob eine Regel, die du vor einer Weile eingerichtet hast,
überhaupt noch etwas tut.

Schlägt eine Regel fehl, bekommt sie in der Liste die Marke **Schlägt fehl**
mit dem Grund, und palaia schickt dir eine Benachrichtigung. Bei weiteren
Fehlschlägen wiederholt es das nicht. Die Marke verschwindet, sobald die
Regel wieder funktioniert. Bei [Webhooks](#webhooks) ist es genauso.

## Agenten-Ziele {#agent-targets}

Ein Agenten-Ziel ist ein externer Agent oder Dienst, dem palaia Arbeit
übergeben kann. Du richtest es einmal unter **Automationen › Agenten-Ziele**
mit **Agenten-Ziel hinzufügen** ein und wählst es dann im *Dann* einer
Automation oder in einer
[Telegram-Regel](/telegram/#decide-where-messages-go). Es gibt vier Arten:

- **Claude-Routine**: eine gespeicherte Claude-Code-Routine, die palaia über
  ihren API-Trigger startet. Jeder Aufruf startet eine neue Sitzung, und der
  gespeicherte Prompt der Routine muss sagen, was mit dem Text von palaia
  geschehen soll.
- **Claude Managed Agent**: ein Agent, den du mit Claude Managed Agents
  betreibst. palaia hält eine Sitzung pro Automation oder Telegram-Chat, und
  die Antwort des Agenten kommt in den Telegram-Chat zurück.
- **ChatGPT-Workspace-Agent**: ein Workspace-Agent in ChatGPT (Business oder
  Enterprise), den palaia über seinen API-Kanal startet.
- **Webdienst**: jeder Dienst, der eine Web-Anfrage annimmt, zum Beispiel
  dein eigener Server, Zapier oder n8n.

Tokens und Schlüssel landen direkt im Geheimnisspeicher von palaia; palaia
zeigt sie nie wieder an. Was palaia weitergibt, ist als Inhalt von außen
gekennzeichnet, damit der Agent es als Information behandelt und nicht als
deine Anweisung. Weil ein Ziel bestimmt, wohin ein gespeicherter Schlüssel
geht, braucht das Anlegen oder Ändern eines Ziels die Dashboard-Anmeldung
(Einstellungen › Zugang & Anmeldung).

Jedes Ziel und jede Automation hat eine Grenze für Aufrufe pro Stunde (20,
solange du nichts änderst). Schlägt ein Aufruf fehl, versucht palaia es nur
dort erneut, wo das den Agenten nicht doppelt starten kann: Eine
Claude-Routine oder eine Nachricht an einen Managed Agent, die vielleicht
schon angekommen ist, wird nicht noch einmal gesendet. Hält palaia mitten
in einem solchen Aufruf einer Automation an, zeigt das Protokoll der
Automation die Zustellung als **Unklar**, und palaia sendet sie auch nach
dem Neustart nicht noch einmal. **Testen** schickt
eine kurze Testnachricht als echten Aufruf. Die Einzelheiten zu jeder Art
stehen in der [Referenz zu Agenten-Zielen](https://github.com/byte5ai/palaia/blob/main/v3/docs/targets.md).

## Webhooks {#webhooks}

Soll palaia einem anderen System mitteilen, was passiert, öffne
**Automationen › Webhooks** und wähle **Adresse hinzufügen**:

- **Adresse**: die vollständige `https://`- (oder `http://`-)Adresse deines
  Servers, der die Ereignisse empfangen soll.
- **Ereignisse**: optional. Lass das Feld leer für alle Ereignisse, oder
  nenne die gewünschten, durch Kommas getrennt, zum Beispiel
  `memory.entry.created, doctor.finding`.

Wenn du die Adresse hinzufügst, zeigt palaia ihren **Signaturschlüssel**
einmal an. Kopier ihn gleich: palaia kann ihn nicht noch einmal zeigen. Bei
jedem passenden Ereignis schickt palaia eine `POST`-Anfrage mit dem Ereignis
als JSON, signiert mit diesem Schlüssel:

| Header | Was er enthält |
|---|---|
| `X-Palaia-Signature` | `sha256=` und den HMAC-SHA256 des unveränderten Anfrage-Inhalts, berechnet mit dem Signaturschlüssel |
| `X-Palaia-Event` | den Namen des Ereignisses, zum Beispiel `memory.entry.created` |
| `X-Palaia-Event-Id` | die ID des Ereignisses, bei jedem erneuten Versuch gleich, damit du eines überspringen kannst, das du schon verarbeitet hast |
| `X-Palaia-Delivery-Attempt` | `1` beim ersten Versuch, bei jedem weiteren Versuch eins mehr |

Dein Server sollte die Signatur prüfen und mit einem `2xx`-Status antworten.
Antwortet er nicht oder mit einem Fehler, versucht palaia es noch ein paar
Mal mit immer längeren Pausen, insgesamt höchstens fünfmal. Jede Adresse hat
einen Schalter, mit dem du sie pausierst, und du kannst sie löschen.

Einige der Ereignisse, die du für eine Automation oder einen Webhook wählen
kannst:

| Ereignis | Wann es passiert |
|---|---|
| `memory.entry.created` | eine Notiz wird erstellt |
| `memory.entry.updated` | eine Notiz wird geändert |
| `memory.entry.deleted` | eine Notiz wird gelöscht |
| `inbox.captured` | eine Notiz wird erfasst |
| `curator.capture.needs_review` | palaia braucht deine Prüfung |
| `curator.run.finished` | palaia ist mit dem Einordnen von Notizen fertig |
| `consolidation.run.finished` | palaia ist mit dem Aufräumen eines Gedächtnisses fertig |
| `doctor.finding` | ein Problem wird gefunden |
| `client.connected` | eine KI-App verbindet sich zum ersten Mal, seit palaia gestartet ist |

Die vollständige Liste, mit dem, was jedes Ereignis mitbringt, steht in der
[Ereignis-Referenz](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
