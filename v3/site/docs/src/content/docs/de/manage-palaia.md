---
title: Lass deine KI palaia verwalten
description: Erlaube einer KI-App, palaias Einstellungen zu ändern und seine Aktionen zu starten — ein Update installieren, ein Backup machen, ein Tool verbinden —, indem du sie einfach in normalen Worten darum bittest.
translated_from:
  _frontmatter: "efa4438dc7"
  _intro: "c33f3a1878"
  what-an-allowed-app-can-do: "dc4eb3b73b"
  only-you-in-the-dashboard: "6a3d150b4e"
  it-says-what-happens-before-it-happens: "eba15001f8"
  allow-an-app: "91a1924814"
  see-what-it-did: "e75c4d2650"
  take-it-back: "b2316ed4ad"
  things-to-know: "8f36bd09c7"
---

palaia verbindet deine KI-Apps mit deinem Gedächtnis und deinen Tools. Es
kann eine dieser Apps auch palaia selbst verwalten lassen: Du sagst Claude
„installier das palaia-Update“ oder „stell palaia auf Testversionen um“, und
Claude tut es, über dieselbe Verbindung, die es schon nutzt.

Das ist für jede App aus, bis du es für diese App einschaltest.

## Was eine erlaubte App tun kann {#what-an-allowed-app-can-do}

Fast alles, was das Dashboard ändern oder starten kann (was bei dir bleibt,
steht [weiter unten](#only-you-in-the-dashboard)):

- **Status und Updates** — wie es palaia geht, nach einem Update suchen, es
  installieren, zwischen nur Releases und auch Testversionen wählen. Das
  Installieren klappt dort, wo das Dashboard den Knopf **Jetzt
  aktualisieren** hat. Wo es keinen hat, gibt dir die App stattdessen den
  einen Befehl, der das Update installiert, denselben, den Einstellungen ›
  Updates anzeigt (siehe [Später: aktualisieren](/install/#later-updating)).
- **Einstellungen** — jede Einstellung unter **Einstellungen › Zugang &
  Anmeldung**, **Einstellungen › Netzwerkroute** und **Einstellungen ›
  Updates** lesen und ändern und palaia neu starten.
- **Backups** — Backup-Ziele auflisten, jetzt eines machen und **Notizen
  nach Git kopieren** für ein Gedächtnis einrichten, ausführen oder stoppen.
- **Gedächtnisse** — eines anlegen, ein temporäres schließen, Notizen in ein
  Alltags-Gedächtnis kopieren, über Vorschläge zur Prüfung entscheiden,
  Notizen importieren, das Aufräumen einrichten, starten und rückgängig
  machen.
- **Verbindungen** — verbundene Apps auflisten, einen Zugangsschlüssel
  erstellen, einen widerrufen und genau diese Erlaubnis einer anderen App
  geben oder wieder entziehen.
- **Add-ons und Tools** — Add-ons installieren, aktualisieren, ihre
  Einstellungen ändern, ein- oder ausschalten und entfernen, Tool-Sets
  ändern, fremde Server verbinden, Geheimnisse speichern, die aufbewahrten
  Daten eines entfernten Add-ons löschen.
- **KI-Werkzeuge und Modell** — ein KI-Werkzeug auf deinem Server installieren,
  es bei deinem Konto anmelden (die App gibt dir den Link und den Code), es
  abmelden und wählen, welches Modell deine Gedächtnisse einsortiert und
  aufräumt. Siehe [KI-Werkzeuge auf deinem Server](/ai-tools/).
- **Agenten und Agent-Regeln** — [palaia-Agenten](/palaia-agents/) anlegen
  und starten, und die [Regeln](/agent-rules/) ändern, die deine
  Coding-Agenten bekommen.
- **Nachrichten, Telegram, Automationen und Webhooks** — dasselbe wie auf
  ihren Seiten im Dashboard.

Was das Dashboard nicht kann, kann auch eine App nicht: Über palaia kommt
man nicht an die Kommandozeile des Servers. Ein Backup wird auf dem Server
wiederhergestellt, wie es unter [Sichern & wiederherstellen](/backup-restore/)
steht.

## Nur du, im Dashboard {#only-you-in-the-dashboard}

Manches kann keine App, nicht einmal eine, die palaia verwalten darf. Das
machst du selbst im Dashboard:

- **Das Backup-Passwort** — festlegen, ändern oder ersetzen.
- **Zugangsdaten** — einen Schlüssel eintippen, festlegen, wohin er gesendet
  werden darf, wer ihn nutzen darf, seine Regeln, ihn pausieren und löschen.
  Eine App kann Zugangsdaten nur vorbereiten und dir den Link zum Formular
  geben, in dem du den Schlüssel eintippst (siehe
  [Zugangsdaten](/credentials/)).
- **Computer** — einem Computer erlauben, deine Zugangsdaten zu nutzen, wenn
  er fragt, und einen abmelden, unter **Einstellungen › Geräte**.
- **Bei Tools anmelden, die nach deinem Konto fragen** — palaia anmelden,
  einen Client eintragen, den du registriert hast, und abmelden, auf der
  Seite **Add-ons** (siehe
  [Tools, bei denen du dich anmeldest](/marketplace/#tools-you-sign-in-to)).
  Ein solches Tool zu entfernen oder seine Adresse zu ändern beendet die
  Anmeldung, also liegt auch das bei dir.
- **Eine Anmeldung beantworten** — die Seite, auf der du **Erlauben**
  klickst, wenn sich eine App mit deinem palaia-Konto verbindet.

## Es sagt, was passiert, bevor es passiert {#it-says-what-happens-before-it-happens}

Manche Änderungen lassen sich schwer rückgängig machen oder unterbrechen
palaia kurz, zum Beispiel: ein Update installieren, neu starten, ändern, wer
palaia erreichen kann, ein Add-on installieren, aktualisieren oder entfernen
oder seine Einstellungen ändern, ein KI-Werkzeug installieren oder abmelden,
auf einen bezahlten API-Schlüssel umstellen, ein Gedächtnis schließen,
Notizen importieren, eine Git-Kopie stoppen, eine Verbindung widerrufen, ein
Tool-Set, ein Geheimnis, eine Automation oder einen Webhook löschen, einen
Telegram-Bot, eine Regel oder eine Sendeerlaubnis entfernen, einen fremden
Server trennen, einen palaia-Agenten ändern oder löschen, Agent-Regeln
ändern, einen Zugangsschlüssel erstellen, der palaia verwalten darf, oder
eine andere App palaia verwalten lassen. Dafür bekommt die App zuerst eine
schlichte Beschreibung dessen, was passieren würde („Nothing was changed
yet. This would: …“), und wird gebeten, bei dir nachzufragen. Erst wenn sie
mit deiner Zustimmung noch einmal aufruft, tut palaia es.

Würde eine Änderung die eigene Verbindung der App kappen — ihren eigenen
Schlüssel widerrufen, ihre eigene Erlaubnis entziehen, das Tool-Set löschen,
das sie nutzt —, sagt die Beschreibung auch das. Im Dashboard kannst du es
immer rückgängig machen.

## Einer App erlauben {#allow-an-app}

Wähl eine von drei Stellen:

- **Wenn sich eine App mit deinem palaia-Konto anmeldet.** Die Seite, auf
  der du **Erlauben** klickst, hat ein eigenes Kästchen, *Diese App darf palaia
  verwalten: Updates, Einstellungen, Backups, Verbindungen*. Es wird
  nie für dich angehakt, auch nicht, wenn die App danach fragt.
- **Wenn du einen Zugangsschlüssel erstellst** unter **KI-Apps**, öffne
  **Weitere Optionen** und hak *… darf palaia verwalten* an.
- **Später**, unter **KI-Apps › palaia verwalten**: Dort steht jede
  verbundene App mit ihrer letzten Anfrage und **Erlauben** oder
  **Entziehen**.

Um einer App das zu erlauben, musst du im Dashboard angemeldet sein, in
jedem Modus (zum Entziehen nicht): Bei einem palaia, dessen Dashboard nach
keiner Anmeldung fragt, schalte sie zuerst unter **Einstellungen › Zugang &
Anmeldung** ein.

Erlaube das nur einer App, der du so vertraust wie dir selbst. Eine App, die
mit deinem Konto angemeldet ist, bekommt die Erlaubnis, wenn sie das nächste
Mal ihre Anmeldung erneuert, innerhalb von 15 Minuten.

## Sieh nach, was sie getan hat {#see-what-it-did}

**Einstellungen › Aktivität** listet jeden Aufruf: welche App, welche
Aktion, mit welchen Werten und wie es ausging — erledigt, erst nachgefragt
oder nicht erledigt. Geheimnisse wie API-Schlüssel erscheinen als
`[hidden]`, ebenso die zusätzlichen Header und Umgebungseinstellungen eines
fremden Servers, den die App verbindet, falls dort ein Schlüssel steht;
keine Aktion gibt einer App je ein gespeichertes Geheimnis zurück. Eine App
wird angewiesen, solche Schlüssel stattdessen in palaias Geheimnis-Speicher
abzulegen.

## Wieder entziehen {#take-it-back}

Klick unter **KI-Apps › palaia verwalten** auf **Entziehen**. Das gilt ab
dem nächsten Aufruf der App. Widerrufst du den Zugangsschlüssel der App oder
meldest du die App ab, endet die Erlaubnis ebenfalls.

## Gut zu wissen {#things-to-know}

- **Über das Internet.** Im Modus Cloud und Öffentlich verbindet sich eine
  App mit palaia von dort aus, wo sie läuft. Eine App, die palaia verwalten
  darf, kann das auch von dort, also erlaube es nur Apps, deren Konto du gut
  schützt.
- **Backups brauchen eine Anmeldung im Dashboard.** Ein Backup enthält jeden
  Schlüssel, den palaia aufbewahrt. Bei einem palaia, dessen Dashboard nach
  keiner Anmeldung fragt, werden Backup-Ziele abgelehnt — im Dashboard wie
  bei Apps. Schalte zuerst die Anmeldung unter **Einstellungen › Zugang &
  Anmeldung** ein.
- **Ein Gedächtnis oder Tool-Set zu ändern verbindet Apps neu.** Ein
  Gedächtnis anzulegen oder ein Tool-Set zu ändern startet dieses Tool-Set
  neu, also verbinden sich die Apps daran, auch die, die gefragt hat, gleich
  danach neu.
- **Für technisch Neugierige:** Die Erlaubnis ist der Scope `hub:admin`, und
  jeder Aufruf wird auch als Ereignis `admin.action` veröffentlicht.
