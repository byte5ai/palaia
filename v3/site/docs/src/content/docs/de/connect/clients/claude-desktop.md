---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Desktop"
description: "Verbinde Claude Desktop mit deinem gemeinsamen Gedächtnis."
---

Die Claude-App auf einem Computer in deinem privaten Netzwerk — ein Download der Erweiterung mit einem Klick

Nur ohne Cloud-Zugang nötig. Bei eingeschaltetem Cloud-Zugang nimm stattdessen den Connector für [Claude](/connect/clients/claude-ai/).

## Herunterladen und öffnen {#download-and-open-it}

1. Öffne im Dashboard die Seite **KI-Apps**, wähl Claude Desktop und klick auf **Erweiterung herunterladen**. Das erzeugt eine Datei, die schon auf deinen eigenen Hub zeigt, du musst also nichts eintippen oder einfügen.
2. Öffne die heruntergeladene Datei. Das Tool erkennt sie und bittet dich, die Verbindung zu bestätigen.
3. Bestätige. Ohne Anmeldung bist du damit verbunden.
4. Ist die Anmeldung von palaia an (das ist sie immer, wenn der Cloud-Zugang an ist), enthält die Erweiterung keinen Schlüssel: Wenn Claude Desktop palaia zum ersten Mal nutzt, öffnet sich ein Browserfenster. Melde dich mit deinem palaia-Konto an und wähl **Erlauben**.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als ZIPs, und sie liegen im palaia-Repository unter [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.

Füg ihn deinem Claude-Konto als Skill hinzu — Claude Desktop nutzt ihn auch.

1. Lade das ZIP des Skills herunter: ZIP herunterladen daneben auf der Seite KI-Apps von palaia.
2. Öffne in claude.ai Customize → Skills, klick auf + → Create skill → Upload a skill und wähl das ZIP.
3. Claude Desktop übernimmt ihn mit demselben Konto — das Gedächtnis selbst braucht weiter die Erweiterung.

## Prüfen, ob es geklappt hat {#check-it-worked}

Bitte es, sich etwas zu merken, und frag dann eine andere verbundene KI, ob sie dasselbe weiß. Antworten beide gleich, steht die Verbindung — den ganzen Durchgang findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).
