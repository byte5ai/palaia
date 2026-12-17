---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT"
description: "Verbinde ChatGPT mit deinem gemeinsamen Gedächtnis."
---

ChatGPT im Browser verbindet sich über die Cloud-Adresse deines eigenen Hubs.

Im selben privaten Netzwerk wie dein Hub nimm [ChatGPT Desktop / Codex](/connect/clients/codex/) für den direkten Zugriff. Die Schritte unten sind für ChatGPT im Browser.

## Was vorher stimmen muss {#what-has-to-be-true-first}

- **Wenn dein palaia im Modus Privat läuft:** ChatGPT verbindet sich aus dem Internet, braucht also Cloud-Zugang. Schalte ihn in der Einrichtung oder unter Einstellungen › Zugang & Anmeldung ein; dein Dashboard bleibt in deinem privaten Netzwerk.
- **Wenn dein palaia im Modus Cloud oder Öffentlich läuft:** ChatGPT meldet sich mit deinem Konto bei palaia an, also muss die Anmeldung von palaia an sein. Falls sie noch nicht an ist, schalte den Cloud-Zugang unter Einstellungen › Zugang & Anmeldung fertig ein. Damit ChatGPT im Browser Notizen speichern kann, brauchst du einen Business-, Enterprise- oder Edu-Workspace; dort muss vielleicht ein Admin palaia hinzufügen oder es dir erlauben. Mit Pro kann ChatGPT nur nachschlagen; Plus, Go und Free nennt OpenAI nicht (OpenAI-Hilfe, Stand 2026-11-28).

## Sobald die Anmeldung an ist {#once-sign-in-is-on}

Füg in ChatGPT einen benutzerdefinierten Connector mit dieser Adresse hinzu. Wenn danach gefragt wird, melde dich mit deinem palaia-Konto an und erlaube den Zugriff.

```text
https://palaia.example.com/mcp/default
```

„default“ in der Adresse ist palaias Standard-Tool-Set, kein Gedächtnis. Es enthält alle deine Gedächtnisse, solange du das nicht unter Einstellungen › Erweitert änderst.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als ZIPs, und sie liegen im palaia-Repository unter [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.

Skills und Connectors liegen in einem Plugin-Verzeichnis, das ChatGPT und Codex sich teilen.

1. Speichere SKILL.md in einem Ordner, der wie der Skill heißt.
2. Füg ihn dem Plugin-Verzeichnis hinzu, das ChatGPT und Codex gemeinsam nutzen.
3. Das Gedächtnis selbst braucht weiter den Connector, und ob du darüber Notizen speichern kannst, hängt von deinem ChatGPT-Tarif ab.

## Prüfen, ob es geklappt hat {#check-it-worked}

Mit Schreibzugriff bittest du ChatGPT, eine Testnotiz zu speichern und wieder vorzulesen. Mit Pro bittest du es, in palaia zu suchen und das Ergebnis zu nennen, auch wenn die Suche nichts findet.
