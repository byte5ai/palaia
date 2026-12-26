---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT Desktop / Codex"
description: "Verbinde Codex mit deinem gemeinsamen Gedächtnis."
---

## Aus der Desktop-App verbinden {#connect-from-the-desktop-app}

Öffne auf dem Computer, auf dem ChatGPT läuft, dein palaia-Dashboard und wähl **ChatGPT Desktop / Codex**. Kopier die URL für das Tool-Set, das du nutzen willst.

1. Öffne in ChatGPT **Settings › MCP servers** und wähl **Add server**. Steht palaia dort schon, bearbeite stattdessen seinen Eintrag.
2. Nenn den Server **palaia**, wähl **Streamable HTTP** und füg die URL ein.
3. Bietet das Dashboard die Anmeldung im Browser an, wähl **Save** und dann **Restart**. Wähl neben palaia **Authenticate** und erlaub den Zugriff im Browser. Hast du abgebrochen, wähl noch einmal **Authenticate**.
4. Verlangt das Dashboard einen Zugangsschlüssel, erstell ihn zuerst. Wähl unter **Headers** den Punkt **Add header**, gib `Authorization` als Namen ein und füg den ganzen Wert ein, samt `Bearer `. Lass **Bearer token env var** leer. Wähl **Save** und dann **Restart**.

Öffne einen neuen lokalen Codex-Chat und mach den [Verbindungstest](#check-it-worked). Mit reinem Lesezugriff bittest du Codex stattdessen, in palaia zu suchen. Fehlt **MCP servers**, aktualisier ChatGPT und prüf deine Rechte im Workspace.

## Die Verbindung über die Einstellungsdatei einrichten {#set-up-the-connection-with-the-settings-file}

Um sie von Hand einzurichten, erstell in palaia einen Zugangsschlüssel (wo palaia die Anmeldung im Browser anbietet, wähl zuerst **Weitere Optionen** › **Stattdessen einen Zugangsschlüssel nutzen**) und öffne dann den Reiter **Einstellungsdatei**.

1. Wechsle in der Desktop-App zu Codex. Wähl unter Settings › Configuration User config und öffne `config.toml`.
2. Füg diese Einstellungen in die Datei ein und speichere sie. Steht palaia dort schon, ersetz nur seinen Servereintrag.
3. Starte ChatGPT neu und beginne einen lokalen Codex-Chat (auch bei Free und Go).

```toml
[mcp_servers.palaia]
url = "http://palaia.local:8420/mcp/default"
http_headers = { Authorization = "Bearer <paste-your-token>" }

```

Lass den Schlüssel in deinen lokalen Einstellungen. Den Test-Prompt kannst du bedenkenlos in den Chat einfügen.

ChatGPT erreicht deinen Hub über dein privates Netzwerk. Für die Cloud-Verbindung siehe [ChatGPT im Browser](/connect/clients/chatgpt/).

## Codex CLI {#codex-cli}

Füg das in ein Terminal ein, in dem das Tool schon eingerichtet ist. Es fügt die Verbindung hinzu.

```bash
export PALAIA_TOKEN=<paste-your-token>
codex mcp add palaia --url http://palaia.local:8420/mcp/default --bearer-token-env-var PALAIA_TOKEN
```

Ersetze `<paste-your-token>` durch den Schlüssel, den das Dashboard anzeigt, wenn du auf seiner Seite **KI-Apps** auf **Zugangsschlüssel erstellen** klickst — er wird nur einmal gezeigt, also kopier ihn gleich. Jede Anfrage braucht ihn; ohne ihn weist der Hub das Tool ab. Ersetze `http://palaia.local:8420` durch die Adresse deines Hubs, also die, unter der du das Dashboard öffnest (nach einer Installation mit `get.palaia.ai` oft `http://palaia`). Oder kopier die Zeile von der Seite **KI-Apps**, dort ist beides schon eingetragen.

Die export-Zeile setzt den Schlüssel nur in diesem Terminal, und Codex liest ihn bei jedem Start. Trag die Zeile auch in die Startdatei deiner Shell ein (zum Beispiel ~/.zshrc oder ~/.bashrc), sonst verliert Codex die Verbindung im nächsten Terminal.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als ZIPs, und sie liegen im palaia-Repository unter [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.

Codex liest Agent Skills aus seinem eigenen Skills-Verzeichnis.

1. Speichere SKILL.md in einem Ordner, der wie der Skill heißt.
2. Verschieb den Ordner in das Skills-Verzeichnis, das Codex liest (seit Juli 2026 mit den ChatGPT-Plugins geteilt — die Doku deiner Codex-Version nennt den genauen Pfad).
3. Starte eine neue Codex-Sitzung, dann steht der Skill bereit.

## Prüfen, ob es geklappt hat {#check-it-worked}

```text
Speichere in palaia eine Testnotiz mit einem eindeutigen Titel, der mit "Palaia connection check" beginnt, und einem kurzen, eindeutigen Satz. Lies die gespeicherte Notiz aus palaia und nenn mir diesen Satz.
```
