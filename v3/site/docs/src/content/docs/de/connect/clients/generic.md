---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Eine andere KI-App"
description: "Verbinde Eine andere KI-App mit deinem gemeinsamen Gedächtnis."
---

Dauer: etwa ein paar Minuten.

## Eine Zeile kopieren {#copy-one-line}

Trag dort, wo deine App einen Server über seine Adresse hinzufügt, die erste Zeile als Adresse ein und die zweite als Header, den sie bei jeder Anfrage mitschickt.

```text
http://palaia.local:8420/mcp/default
Authorization: Bearer <paste-your-token>
```

Ersetze `<paste-your-token>` durch den Schlüssel, den das Dashboard anzeigt, wenn du auf seiner Seite **KI-Apps** auf **Zugangsschlüssel erstellen** klickst — er wird nur einmal gezeigt, also kopier ihn gleich. Jede Anfrage braucht ihn; ohne ihn weist der Hub das Tool ab. Ersetze `http://palaia.local:8420` durch die Adresse deines Hubs, also die, unter der du das Dashboard öffnest (nach einer Installation mit `get.palaia.ai` oft `http://palaia`). Oder kopier die Zeile von der Seite **KI-Apps**, dort ist beides schon eingetragen.

## Oder frag es einfach {#or-just-ask-it}

Wenn du lieber kein Terminal anfasst, füg das hier bei der KI selbst ein und lass sie sich selbst einrichten:

```text
Bitte verbinde dich als MCP-Server mit meinem palaia-Hub:
http://palaia.local:8420/mcp/default
Schick bei jeder Anfrage den Header "Authorization: Bearer <paste-your-token>" mit.
Ruf danach zum Test etwas aus palaia ab und sag mir, was du gefunden hast.
```

Auch hier: Ersetze `<paste-your-token>` durch deinen Schlüssel und die Adresse durch die deines Hubs.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als ZIPs, und sie liegen im palaia-Repository unter [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.

Wenn dein Tool SKILL.md-Ordner liest (etwa vierzig tun das), funktionieren diese Dateien unverändert: ein Ordner pro Skill, darin die SKILL.md, in dem Verzeichnis, das dein Tool durchsucht. Wenn nicht, funktioniert das Gedächtnis auch ohne sie.

## Prüfen, ob es geklappt hat {#check-it-worked}

Bitte es, sich etwas zu merken, und frag dann eine andere verbundene KI, ob sie dasselbe weiß. Antworten beide gleich, steht die Verbindung — den ganzen Durchgang findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).
