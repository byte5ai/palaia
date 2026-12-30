---
title: Telegram
description: Sprich über deine eigenen Telegram-Bots mit deinen KI-Apps; der Hub entscheidet, wohin jede Nachricht geht und wer antworten darf.
translated_from:
  _frontmatter: "2bd0f2f21a"
  _intro: "71f71222b1"
  what-happens-to-a-message: "2d063e1c2a"
  set-up-a-bot: "acc1d1d922"
  decide-where-messages-go: "d84cc5a2ba"
  let-an-ai-tool-answer: "ae2d870948"
  keep-an-eye-on-it: "077f549091"
  talk-to-a-claude-code-session: "3aeb0644f4"
---

palaia kann deine Telegram-Bots betreiben. Eine Nachricht, die jemand an
einen davon schickt, landet an der richtigen Stelle in deinem Hub, und deine
KI-Apps können über den Bot antworten, aber nur in den Chats, die du
erlaubt hast. Alles richtest du im Dashboard unter **Einstellungen ›
Telegram** ein; du bearbeitest dafür nie eine Datei und startest palaia nie
neu.

## Was mit einer Nachricht passiert {#what-happens-to-a-message}

Die Nachrichten jedes Bots werden danach sortiert, **aus welchem Chat sie
kommen**. Für jeden Chat (oder für „jeden Chat dieses Bots“) wählst du, wohin
seine Nachrichten gehen:

- **an eine Agenten-Sitzung**, als Nachricht, die sie beim nächsten
  Nachsehen abholt,
- **in eines deiner Gedächtnisse**, als Notiz, die auf das Einsortieren
  wartet,
- **als Ereignis**, das eine deiner [Automationen](/automations/) starten
  kann,
- **an einen [palaia-Agenten](/palaia-agents/)**, der in diesem Chat läuft
  und antwortet,
- **an eine Claude-Code-Sitzung**, die gerade läuft und im selben Chat
  antworten kann (siehe unten),
- **an ein [Agenten-Ziel](/automations/#agent-targets)**, einen externen
  Agenten wie eine Claude-Routine, einen Claude Managed Agent, einen
  ChatGPT-Workspace-Agenten oder einen Webdienst. Die Antwort eines Claude
  Managed Agent kommt als Antwort in den Chat zurück; die anderen können
  mit den Telegram-Tools von palaia antworten. Jede solche Regel hat ihre
  eigene Grenze für Aufrufe pro Stunde.

Eine Nachricht aus einem Chat ohne Regel wird nirgendwohin zugestellt. Sie
erscheint unter *Letzte Nachrichten* als „Keine Regel hat gepasst“, zusammen mit
den Chat-Schlüsseln, die eine Regel nutzen könnte.

Deine KI-Apps können deine Telegram-Chats **nicht** lesen. Nachrichten
erreichen sie nur auf dem Weg, den du ihnen vorgegeben hast.

## Einen Bot einrichten {#set-up-a-bot}

1. **Leg den Bot an.** Schreib in Telegram mit
   [@BotFather](https://t.me/botfather), leg einen Bot an und kopier das
   Token, das du bekommst.
2. **Füg ihn im Dashboard hinzu.** Öffne **Einstellungen › Telegram**, wähle **Bot
   hinzufügen**, gib ihm einen kurzen Namen (zum Beispiel `support`) und füg
   das Token ein. Das Token wird verschlüsselt in deinem Hub gespeichert und
   nie wieder angezeigt.
   Unter **Wie Nachrichten zu palaia kommen** wählst du:
   - **palaia holt sie ab** — palaia fragt Telegram nach neuen Nachrichten.
     Das funktioniert hinter einer Firewall und im Modus Privat und ist die
     einfache Wahl.
   - **Telegram schickt sie** — Telegram liefert jede Nachricht an palaias
     öffentliche Adresse, das braucht also den Modus Cloud oder Öffentlich
     (siehe [Tool-Sets & Zugang](/access/)). Gib ein **Zustellgeheimnis** ein,
     einen zufälligen Wert deiner Wahl. Richte den Bot dann selbst mit
     Telegrams Aufruf `setWebhook` auf palaia aus: Die Adresse ist die
     öffentliche Adresse deines palaia, gefolgt von `/telegram/webhook/` und
     dem Namen des Bots, und `secret_token` ist dasselbe Zustellgeheimnis.
     palaia lehnt Nachrichten ab, die es nicht mitbringen.
3. **Prüf die Verbindung.** **Verbindung prüfen** fragt Telegram, ob das
   Token funktioniert, und zeigt den `@username` des Bots oder warum
   Telegram es abgelehnt hat.
4. **Lass ihn den Chat sehen.** In einer Gruppe sieht ein Bot nur
   Nachrichten, die ihn erwähnen, außer du schaltest in BotFather
   **Group Privacy** aus (`/setprivacy`). Für einen Kanal füg den Bot als
   Administrator hinzu.

## Festlegen, wohin Nachrichten gehen {#decide-where-messages-go}

Schick eine Nachricht in den Chat. Unter *Letzte Nachrichten* erscheint sie
als „Keine Regel hat gepasst“, mit der ID des Chats. Klick auf die ID, wähle, wohin
Nachrichten aus diesem Chat gehen sollen, und speichere. Die nächste
Nachricht folgt der Regel.

IDs von Gruppen und Kanälen beginnen mit einem Minuszeichen
(`-1001234567890`); das ist normal. Eine Regel für einen bestimmten Chat
gewinnt immer gegen eine Regel für „jeden Chat“.

**Nur bestimmte Personen.** Eine Regel kann auch die Personen nennen, die sie
annimmt, unter **Erweitert › Nur diese Personen**, über ihre Telegram-Benutzer-ID (eine
Zahl). Nachrichten von allen anderen in diesem Chat werden nicht zugestellt;
*Letzte Nachrichten* zeigt ihre ID, damit du sie hinzufügen kannst, wenn sie
durchkommen sollen. Lass das Feld leer, um alle im Chat anzunehmen.

Eine Regel gehört zum Chat selbst, nicht zu seinem öffentlichen `@Namen`:
palaia speichert die Nummer des Chats. So bekommt niemand deine Nachrichten,
indem er den Namen übernimmt.

**Der Messenger einer KI-App.** Wähle eine KI-App oder ein Projekt, und
palaia gibt jede Nachricht an die Sitzung, die dort gerade offen ist. Sind
mehrere offen, nimmt es die zuletzt benutzte. Ist keine offen, wird die
Nachricht nicht zugestellt und auch nicht für später aufgehoben.

## Eine KI-App antworten lassen {#let-an-ai-tool-answer}

Senden ist **standardmäßig aus**. Klick unter *Wer senden darf* auf **Ein
Tool-Set senden lassen** und wähle, welches [Tool-Set](/access/#tool-sets)
über welchen Bot in welche Chats senden darf. Unter **Einstellungen ›
Erweitert › Tool-Sets** muss bei diesem Tool-Set außerdem **Telegram-Tools
einbeziehen** eingeschaltet sein. Eine KI-App mit diesem Tool-Set kann dann
genau in diesen Chats senden, antworten und ihre eigenen Nachrichten
bearbeiten oder löschen, und nirgendwo sonst.

## Behalte es im Blick {#keep-an-eye-on-it}

Einstellungen › Telegram zeigt den Zustand jedes Bots (verbunden,
fehlerhaft mit dem letzten Fehler, ausgeschaltet oder ohne Token), wann er
zuletzt eine Nachricht empfangen hat, und die letzten 50 Nachrichten über
alle Bots: wohin jede ging oder warum sie nicht zugestellt wurde. Den Text
einer Nachricht speichert oder zeigt es nie, und die Liste beginnt neu, wenn
der Hub neu startet.

Erreicht eine Nachricht niemanden, etwa weil der Agent ausgeschaltet ist
oder der externe Agent sie ablehnt, steht beim Eintrag der Grund. Hätte ein
Agent antworten sollen, sagt der Bot es auch im Chat.

## Mit einer Claude-Code-Sitzung sprechen {#talk-to-a-claude-code-session}

Du kannst einer Claude-Code-Sitzung auf deinem Computer aus Telegram
schreiben, und sie antwortet im selben Chat. Das nutzt die *channels* von
Claude Code, die Anthropic noch eine Research Preview nennt.

1. **Leite den Chat weiter.** Gib dem Chat auf der Telegram-Seite eine Regel
   und wähle **Claude-Code-Sitzung**. Eine Sitzung, die schon zuhört,
   steht in der Liste. Wähle sonst das Tool-Set, dessen
   Sitzung die Nachrichten bekommt, und behalte den Kanalnamen `claude-code`
   oder gib jedem Computer einen eigenen Namen (zum Beispiel `laptop`). Nur
   eine Sitzung, die mit einem Zugangsschlüssel für dieses Tool-Set
   verbunden ist, bekommt sie.
2. **Lass das Tool-Set dort antworten.** Erlaube unter *Wer senden darf* dem
   Tool-Set, das die Sitzung nutzt, in diesen Chat zu senden. Eine Sitzung
   bekommt nur Nachrichten aus Chats, in denen sie antworten darf.
3. **Richte das Plugin ein.** Erstell einen Zugangsschlüssel für dieses
   Tool-Set und speichere diese Zeilen auf deinem Computer in
   `~/.claude/channels/palaia/.env`:

   ```text
   PALAIA_HUB_URL=https://your-palaia/mcp/default/
   PALAIA_TOKEN=dein Zugangsschlüssel
   PALAIA_CHANNEL=claude-code
   ```

   Setzt du `PALAIA_HUB_URL` stattdessen in der Umgebung, setz dort auch den
   Schlüssel: Das Plugin ignoriert dann Adresse und Schlüssel in der Datei.

4. **Installier es und starte Claude Code damit.** Das Plugin braucht
   Node.js 18 oder neuer:

   ```bash
   claude plugin marketplace add byte5ai/palaia
   claude plugin install palaia-channel@palaia
   claude --dangerously-load-development-channels plugin:palaia-channel@palaia
   ```

   Claude Code fragt einmal, ob es den Kanal laden soll. Das funktioniert
   nur in einer normalen interaktiven Sitzung, nicht mit `claude -p`.

Solange die Sitzung läuft, zeigt die Regel auf der Telegram-Seite, welcher
Computer zuhört. Eine zweite Sitzung desselben Tool-Sets mit demselben
Kanalnamen nimmt ihr die Nachrichten nicht weg: Sie wartet und übernimmt,
wenn die erste Sitzung endet, oder sofort, wenn du Claude in dieser Sitzung
bittest zu übernehmen. Eine Claude-Code-Sitzung, die ohne den Kanal-Schalter
gestartet wurde, bietet die Tools des Plugins trotzdem an, hört aber nicht
zu.

**Tool-Nutzung aus Telegram freigeben.** Nennt die Regel ihre Personen
(*Nur diese Personen*, siehe oben), schickt die Sitzung ihre
Tool-Freigaben auch an sie: Will Claude ein Tool ausführen, das dein Ja
braucht, kommt die Frage in den Chat, und du antwortest `yes` oder `no` mit
dem kurzen Code, den sie zeigt. Das Terminal fragt weiterhin auch; die erste
Antwort zählt. Antworten von allen, die nicht auf der Liste stehen, werden
ignoriert, und eine Antwort zählt nur einmal und nur für eine Frage, die noch
offen ist. Nenn nur Personen, die du auch an deine Tastatur lassen würdest.
Um diese Liste zu ändern, braucht es die Anmeldung am Dashboard: Das können
nur du, angemeldet, oder eine App, die [palaia verwalten](/manage-palaia/)
darf.

**Nachrichten von anderen Agenten.** Andere KI-Sitzungen, die mit palaia
verbunden sind, können dieser Sitzung auch [Nachrichten](/agents-messages/)
schicken. Hat das Tool-Set den Messenger eingeschaltet, erscheinen sie in der
Claude-Code-Sitzung, sobald sie ankommen, und Claude kann sie in derselben
Unterhaltung beantworten. Der Absender sieht eine Nachricht erst als gelesen,
wenn Claude sie beantwortet oder als gelesen markiert hat; bis dahin gilt sie
als zugestellt.

Gut zu wissen:

- **Nachrichten werden nicht aufbewahrt.** Hört keine Sitzung zu, wird die
  Nachricht nicht zugestellt, und *Letzte Nachrichten* sagt das.
- **Freigaben brauchen genannte Personen.** Bei einer Regel, die für alle im
  Chat offen ist, fragt die Sitzung Freigaben weiterhin nur im Terminal ab.
- **Jeder im Chat kann der Sitzung Anweisungen geben.** Leite nur Chats
  weiter, in denen du jedem Mitglied so vertraust wie jemandem an deiner
  Tastatur.
