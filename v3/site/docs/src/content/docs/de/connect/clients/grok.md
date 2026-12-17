---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Grok"
description: "Verbinde Grok mit deinem gemeinsamen Gedächtnis."
---

Eigene (Bring-your-own-)`MCP`-Connectors — Web, iOS und Android

## Was vorher stimmen muss {#what-has-to-be-true-first}

- **Wenn dein palaia im Modus Privat läuft:** Grok verbindet sich aus dem Internet, braucht also Cloud-Zugang. Schalte ihn in der Einrichtung oder unter Einstellungen › Zugang & Anmeldung ein; dein Dashboard bleibt in deinem privaten Netzwerk.
- **Wenn dein palaia im Modus Cloud oder Öffentlich läuft:** Grok meldet sich mit deinem Konto bei palaia an, also muss die Anmeldung von palaia an sein. Falls sie noch nicht an ist, schalte den Cloud-Zugang unter Einstellungen › Zugang & Anmeldung fertig ein. Verbinde Grok im Browser, unter iOS oder Android, sobald der Cloud-Zugang an ist.

## Sobald die Anmeldung an ist {#once-sign-in-is-on}

Füg in Grok einen benutzerdefinierten Connector mit dieser Adresse hinzu. Wenn danach gefragt wird, melde dich mit deinem palaia-Konto an und erlaube den Zugriff.

```text
https://palaia.example.com/mcp/default
```

„default“ in der Adresse ist palaias Standard-Tool-Set, kein Gedächtnis. Es enthält alle deine Gedächtnisse, solange du das nicht unter Einstellungen › Erweitert änderst.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Grok verbindet eigene `MCP`-Server, lädt aber keine SKILL.md-Pakete, hier gibt es also nichts zu installieren. Das Gedächtnis funktioniert trotzdem — die Tool-Beschreibungen bringen ihre eigene Anleitung mit; du musst nur danach fragen.

## Prüfen, ob es geklappt hat {#check-it-worked}

Bitte es, sich etwas zu merken, und frag dann eine andere verbundene KI, ob sie dasselbe weiß. Antworten beide gleich, steht die Verbindung — den ganzen Durchgang findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).
