---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Code CLI"
description: "Verbinde Claude Code CLI mit deinem gemeinsamen Gedächtnis."
---

Dauer: etwa einmal einfügen · 1 Min..

## Mit deinem palaia-Konto anmelden {#sign-in-with-your-palaia-account}

Sobald der Cloud-Zugang an ist, kann sich Claude Code CLI im Browser mit deinem palaia-Konto anmelden, ohne dass du einen Schlüssel kopieren musst. Füg das in ein Terminal ein und drück Enter:

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia https://palaia.example.com/mcp/default/
claude mcp login palaia
```

Die Seite **KI-Apps** im Dashboard zeigt das mit der öffentlichen Adresse deines Hubs anstelle von `https://palaia.example.com`. Ein Browserfenster öffnet sich: Melde dich an und wähl **Erlauben**. Öffnet sich keins, zeigt das Terminal den Link, den du selbst öffnen kannst.

Die Seite **KI-Apps** zeigt „Warte auf Claude Code CLI …“, bis die Anmeldung fertig ist, dann **Verbunden** mit der Zeit, zu der sich Claude Code CLI angemeldet hat. Ab dann bietet sie **Neu verbinden** an, für einen anderen Computer oder nachdem du palaia aus Claude Code CLI entfernt hast, und **Abmelden**.

Zeilen wie „No MCP server named palaia“ sind in Ordnung. Kein Terminal offen? Im Code-Tab der Claude-App öffnest du mit „Terminal“ (Ctrl+`) eins. Dort steht „command not found: claude“? Dann installier zuerst Claude Code fürs Terminal: code.claude.com/docs/en/setup

palaia schon einmal nur für einen Ordner zu Claude Code hinzugefügt? Füg das einmal auch in diesem Ordner ein, sonst nutzt Claude Code dort weiter die alte Einrichtung.

## Oder einen Zugangsschlüssel nutzen {#or-use-an-access-key}

Ohne Cloud-Zugang, oder wenn du lieber einen Schlüssel nutzt, füg stattdessen das in ein Terminal ein. Wie die Zeilen für die Anmeldung entfernt es zuerst einen früheren palaia-Eintrag, funktioniert also auch mit einem neuen Schlüssel wieder. Bei eingeschaltetem Cloud-Zugang findest du den Schlüssel auf der Seite **KI-Apps** unter **Weitere Optionen** › **Stattdessen einen Zugangsschlüssel nutzen**.

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
```

Ersetze `<paste-your-token>` durch den Schlüssel, den das Dashboard anzeigt, wenn du auf seiner Seite **KI-Apps** auf **Zugangsschlüssel erstellen** klickst — er wird nur einmal gezeigt, also kopier ihn gleich. Jede Anfrage braucht ihn; ohne ihn weist der Hub das Tool ab. Ersetze `http://palaia.local:8420` durch die Adresse deines Hubs, also die, unter der du das Dashboard öffnest (nach einer Installation mit `get.palaia.ai` oft `http://palaia`). Oder kopier die Zeile von der Seite **KI-Apps**, dort ist beides schon eingetragen.

Zeilen wie „No MCP server named palaia“ sind in Ordnung. Kein Terminal offen? Im Code-Tab der Claude-App öffnest du mit „Terminal“ (Ctrl+`) eins. Dort steht „command not found: claude“? Dann installier zuerst Claude Code fürs Terminal: code.claude.com/docs/en/setup

palaia schon einmal nur für einen Ordner zu Claude Code hinzugefügt? Füg das einmal auch in diesem Ordner ein, sonst nutzt Claude Code dort weiter die alte Einrichtung.

## Oder frag es einfach {#or-just-ask-it}

Wenn du lieber kein Terminal anfasst, füg das hier bei der KI selbst ein und lass sie sich selbst einrichten:

```text
Bitte verbinde Claude Code für alle meine Ordner mit meinem palaia-Gedächtnis. Führ diese Befehle nacheinander in einem Terminal aus (die Meldung „No MCP server named palaia“ ist in Ordnung):
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
Sag mir danach, ob beim letzten Befehl Connected steht.
```

Auch hier: Ersetze `<paste-your-token>` durch deinen Schlüssel und die Adresse durch die deines Hubs.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als ZIPs, und sie liegen im palaia-Repository unter [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.

Installier das Plugin von palaia: Es bringt alle palaia-Skills in einem Schritt.

1. Füg in Claude Code den Marketplace von palaia hinzu: /plugin marketplace add byte5ai/palaia
2. Installier das Plugin: /plugin install palaia@palaia — oder führ den Befehl unten in einem Terminal aus.
3. Starte eine neue Sitzung; die Skills laden sich selbst, wenn eine Aufgabe sie braucht. Nach einem palaia-Release holt /plugin marketplace update palaia die neuen Versionen.
4. Ohne das Plugin: Leg ~/.claude/skills/<name>/ an und speichere SKILL.md darin, ein Ordner pro Skill. Oder tipp /mcp__<server>__palaia-memory, um den wichtigsten für eine Sitzung aus der Gedächtnis-Verbindung von palaia zu laden.

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

## Prüfen, ob es geklappt hat {#check-it-worked}

Bitte es, sich etwas zu merken, und frag dann eine andere verbundene KI, ob sie dasselbe weiß. Antworten beide gleich, steht die Verbindung — den ganzen Durchgang findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).

## Aus Telegram mit ihm sprechen {#talk-to-it-from-telegram}

Eine laufende Claude-Code-Sitzung kann auch Nachrichten aus einem Telegram-Chat bekommen und dort antworten: Leite den Chat an **Eine Claude-Code-Sitzung** weiter und starte Claude Code mit dem Plugin `palaia-channel`. Die Schritte stehen unter [Telegram](/telegram/#talk-to-a-claude-code-session).

In einer Organisation mit einem Team- oder Enterprise-Tarif von claude.ai oder in einer Console-Organisation mit verwalteten Einstellungen kann ein Admin das Plugin für alle erlauben, statt des Entwickler-Schalters: Er trägt es in den verwalteten Einstellungen von Claude Code unter `allowedChannelPlugins` ein, mit eingeschaltetem `channelsEnabled`. Diese Liste ersetzt die von Anthropic, also lass die offiziellen Channel-Plugins darauf, die deine Mitglieder nutzen.

```json
{
  "channelsEnabled": true,
  "allowedChannelPlugins": [
    { "marketplace": "palaia", "plugin": "palaia-channel" }
  ]
}
```

Die Mitglieder starten es dann mit `claude --channels plugin:palaia-channel@palaia` ([Claude Code channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).
