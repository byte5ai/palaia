---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "LM Studio"
description: "Verbinde LM Studio mit deinem gemeinsamen Gedächtnis."
---

Dauer: etwa ein Befehl · 1 Min.

## Eine Zeile kopieren {#copy-one-line}

Öffne in LM Studio `mcp.json` (Program › mcp.json) und füg den Eintrag `palaia` in den Abschnitt `mcpServers` ein. Trenne ihn mit einem Komma von anderen Einträgen dort.

```text
"palaia": {"type": "streamable-http", "url": "http://palaia.local:8420/mcp/default", "headers": {"Authorization": "Bearer <paste-your-token>"}}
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

## Oder eine Datei speichern {#or-save-a-file}

Das ist eine vollständige `mcp.json`, in der nur palaia steht. Nimm sie nur, wenn diese Datei noch nichts anderes enthält: Dort gespeichert, ersetzt sie alles darin. Sonst füg den Eintrag oben in deine vorhandene Datei ein.

```json
{
  "mcpServers": {
    "palaia": {
      "type": "streamable-http",
      "url": "http://palaia.local:8420/mcp/default",
      "headers": {
        "Authorization": "Bearer <paste-your-token>"
      }
    }
  }
}

```

Auch hier: Ersetze `<paste-your-token>` durch deinen Schlüssel und die Adresse durch die deines Hubs.

## Bring ihm bei, selbst nachzuschlagen und zu speichern {#teach-it-to-look-things-up-and-save-things-on-its-own}

LM Studio ist ein `MCP`-Host, kein Skill-Loader — es hat keinen Platz für eine SKILL.md. Das Gedächtnis funktioniert trotzdem. Schreib dieselbe Anleitung in den System-Prompt des Modells oder frag direkt danach.

## Prüfen, ob es geklappt hat {#check-it-worked}

Bitte es, sich etwas zu merken, und frag dann eine andere verbundene KI, ob sie dasselbe weiß. Antworten beide gleich, steht die Verbindung — den ganzen Durchgang findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).
