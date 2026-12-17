---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude"
description: "Verbinde Claude mit deinem gemeinsamen Gedächtnis."
---

Die Claude-App auf Mac, Windows und dem Handy sowie claude.ai — ein benutzerdefinierter Connector

## Was vorher stimmen muss {#what-has-to-be-true-first}

- **Wenn dein palaia im Modus Privat läuft:** Claude verbindet sich aus dem Internet, braucht also Cloud-Zugang. Schalte ihn in der Einrichtung oder unter Einstellungen › Zugang & Anmeldung ein; dein Dashboard bleibt in deinem privaten Netzwerk.
- **Wenn dein palaia im Modus Cloud oder Öffentlich läuft:** Claude meldet sich mit deinem Konto bei palaia an, also muss die Anmeldung von palaia an sein. Falls sie noch nicht an ist, schalte den Cloud-Zugang unter Einstellungen › Zugang & Anmeldung fertig ein. Mit jedem Tarif (auch Free) kannst du palaia als benutzerdefinierten Connector hinzufügen.

## Sobald die Anmeldung an ist {#once-sign-in-is-on}

Öffne in Claude im Browser oder in der Desktop-App Customize → Connectors, klick auf Add, dann auf Add custom connector (oder Custom → Web) und füg diese Adresse hinzu. Wenn danach gefragt wird, melde dich mit deinem palaia-Konto an und erlaube den Zugriff.

```text
https://palaia.example.com/mcp/default
```

„default“ in der Adresse ist palaias Standard-Tool-Set, kein Gedächtnis. Es enthält alle deine Gedächtnisse, solange du das nicht unter Einstellungen › Erweitert änderst.

Im Dashboard von palaia öffnet der Knopf **Zu Claude hinzufügen** den Dialog „Add custom connector“ von Claude, mit dem Namen und dieser Adresse schon ausgefüllt. Prüf beides und bestätige; Claude fügt nichts hinzu, bevor du das tust. Der Knopf erscheint, sobald der Cloud-Zugang an ist.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als ZIPs, und sie liegen im palaia-Repository unter [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.

Füg ihn deinem Claude-Konto als Skill hinzu.

1. Lade das ZIP des Skills herunter: ZIP herunterladen daneben auf der Seite KI-Apps von palaia.
2. Öffne in claude.ai Customize → Skills, klick auf + → Create skill → Upload a skill und wähl das ZIP.
3. Er gilt dann im Browser, auf dem Desktop, auf dem Handy und in Cowork — das Gedächtnis selbst braucht weiter den Connector.

## Prüfen, ob es geklappt hat {#check-it-worked}

Bitte es, sich etwas zu merken, und frag dann eine andere verbundene KI, ob sie dasselbe weiß. Antworten beide gleich, steht die Verbindung — den ganzen Durchgang findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).
