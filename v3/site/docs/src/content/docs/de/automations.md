---
title: Automationen
description: "Wenn das passiert, tu dies: kleine Regeln, die auf das reagieren, was in deinem Gedächtnis passiert, ganz ohne Tippen."
---

Eine Automation ist eine einfache Regel nach dem Muster „wenn das passiert,
dann tu dies“. Du richtest sie über ein Formular im Dashboard ein; Code
schreiben musst du dafür nicht.

## Wie eine Regel aufgebaut ist {#the-shape-of-a-rule}

Jede Automation hat dieselben drei Teile:

1. **Wenn**: etwas, das passiert ist. Eine Notiz wird erstellt, geändert
   oder erfasst, palaia braucht deine Prüfung, palaia ist mit dem Einordnen
   von Notizen fertig, ein Problem wird gefunden, eine KI-App verbindet sich
   zum ersten Mal, oder einfach irgendetwas.
2. **Nur wenn**: eine optionale Bedingung, die eingrenzt, damit die Regel
   nur in den Fällen auslöst, die dich wirklich interessieren. Sie prüft,
   was passiert ist, woher es kam, in welchem Gedächtnis es passiert ist
   oder ein Detail des Ereignisses, zum Beispiel „nur für das Gedächtnis
   `work`“.
3. **Dann**: eine von drei Aktionen: **Benachrichtige mich** (im Dashboard
   angezeigt), **Notiz in einem Gedächtnis speichern** oder **Wert im
   Notizblock speichern**. Willst du etwas an ein anderes System außerhalb
   von palaia schicken, nimm stattdessen einen [Webhook](#webhooks).

<!-- screenshot: the automations editor, three cards (when / if / then)
     stacked in a rule -->

## Ein paar Regeln für den Anfang {#a-few-to-start-from}

Ist die Liste noch leer, bietet die Seite „Automationen“ eine Handvoll
fertiger Regeln an, zum Beispiel „Benachrichtige mich, wenn palaia eine
Prüfung braucht“. Wählst du eine aus, füllt sie den Editor mit der fertig
gebauten Regel. Es läuft nichts, bis du sie selbst geprüft und gespeichert
hast.

## Eine Regel ausprobieren, bevor sie aktiv ist {#trying-a-rule-before-its-live}

Jede Regel hat einen Knopf **Testen**, der sie sofort einmal ausführt. Der
Test schickt keine echten Ereignisdaten mit. Eine Regel mit Bedingung zeigt
deshalb meist, dass ihre Bedingung nicht zutraf, und tut nichts. Eine Regel
ohne Bedingung führt ihre Aktion wirklich aus: Sie schickt die
Benachrichtigung, speichert die Notiz oder setzt den Wert. Prüf also, was
der „Dann“-Teil tut, bevor du testest. Jedes Mal, wenn eine Regel auslöst,
echt oder als Test, wird das mit dem Ergebnis festgehalten. So siehst du auf
einen Blick, ob eine Regel, die du vor einer Weile eingerichtet hast,
überhaupt noch etwas tut.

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
| `client.connected` | eine KI-App verbindet sich zum ersten Mal |

Die vollständige Liste, mit dem, was jedes Ereignis mitbringt, steht in der
[Ereignis-Referenz](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
