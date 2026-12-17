---
title: Der Skill von palaia in deiner KI-App
description: Wie jede KI-App den Skill von palaia bekommt, die kurze Anleitung, mit der sie selbst nachschlägt und speichert, was wichtig ist, und was du dafür in jeder App tust.
translated_from:
  _frontmatter: "8cdb14cbf3"
  _intro: "b3536ea2d5"
  every-connected-app-nothing-to-install: "cbedcbb0b9"
  claude-code-the-plugin: "61e705a301"
  claude-on-the-web-claude-desktop-mobile: "5b0f42b326"
  codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd: "607e78372d"
  apps-that-cannot-load-a-skill: "1d33b64cb4"
---

Wenn du eine KI-App verbindest, bekommt sie das Gedächtnis von palaia. Der
**Skill** von palaia bringt ihr bei, dieses Gedächtnis von selbst zu nutzen:
nachschlagen, bevor sie antwortet oder entscheidet, und Entscheidungen und
Korrekturen speichern, ohne dass man sie darum bittet. Der wichtigste Skill
heißt `palaia-memory`; ein paar weitere decken engere Aufgaben ab (nur
speichern, mit anderen KI-Sitzungen zusammenarbeiten, ein altes Gedächtnis
mitbringen).

Jede App bekommt denselben Text. Woher er kommt, hängt von der App ab.

## Jede verbundene App: nichts zu installieren {#every-connected-app-nothing-to-install}

palaia bietet `palaia-memory` über jede Gedächtnis-Verbindung an, als
MCP-**Prompt** namens `palaia-memory` und als Datei
`skill://palaia-memory/SKILL.md`. Eine App, die MCP-Prompts anzeigt, führt
ihn dort auf:

- **Claude Code**: Tipp `/mcp__<server>__palaia-memory`, wobei `<server>` der
  Name ist, den du palaia beim Hinzufügen gegeben hast (oft `palaia`). Der
  Skill ist dann für diese Sitzung geladen.
- **Andere Apps** zeigen Prompts in einem Menü, als Slash-Befehle oder gar
  nicht. Such nach `palaia-memory` dort, wo deine App auflistet, was eine
  Verbindung anbietet.

Ein Prompt wird geladen, wenn du ihn auswählst, nicht von selbst. Soll eine
App den Skill immer kennen, installier ihn wie unten beschrieben.

## Claude Code: das Plugin {#claude-code-the-plugin}

Das Repository von palaia ist ein Plugin-Marktplatz für Claude Code. Das
Plugin `palaia` bringt alle palaia-Skills auf einmal:

```text
/plugin marketplace add byte5ai/palaia
/plugin install palaia@palaia
```

Oder in einem Terminal:

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

Starte danach eine neue Sitzung. Nach einem palaia-Release holt
`/plugin marketplace update palaia` die neuen Versionen.

Das Plugin enthält auch `palaia-install`, die Schritt-für-Schritt-Anleitung,
der eine KI folgt, um palaia für dich einzurichten.

## Claude im Browser, Claude Desktop, mobil {#claude-on-the-web-claude-desktop-mobile}

Die Claude-Apps teilen sich eine Skill-Einstellung in deinem Claude-Konto,
und sie nehmen einen Skill als ZIP an:

1. Öffne im Dashboard von palaia **KI-Apps**, wähl **Claude** oder **Claude
   Desktop**, öffne **Skill installieren** und klick auf **ZIP herunterladen**.
2. Öffne in claude.ai **Customize → Skills**, klick auf **+ → Create skill →
   Upload a skill** und wähl das ZIP.

Der Skill gilt dann überall, wo du dieses Claude-Konto nutzt. Jedes
palaia-Release enthält die ZIPs außerdem auf seiner
[Release-Seite](https://github.com/byte5ai/palaia/releases), eins pro Skill.

Die palaia-Erweiterung für Claude Desktop (die Datei `.mcpb`) meldet
`palaia-memory` ebenfalls als Prompt an.

## Codex, ChatGPT, Gemini CLI und andere Apps, die `SKILL.md` lesen {#codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd}

Diese Apps lesen einen Skill aus einem Ordner: ein Ordner, der wie der Skill
heißt, mit seiner `SKILL.md` darin. Öffne im Dashboard von palaia
**KI-Apps**, wähl die App und nutze **Skill kopieren** oder **SKILL.md
herunterladen**; die Schritte für diese App stehen direkt daneben.
[Deine KI verbinden](/connect/) hat dieselben Schritte für jede App.

## Apps, die keinen Skill laden können {#apps-that-cannot-load-a-skill}

Manche Apps (Grok, LM Studio) verbinden sich mit palaia, haben aber keinen
Platz für einen Skill. Das Gedächtnis funktioniert dort trotzdem: Bitte die
App, etwas nachzuschlagen oder zu speichern, oder schreib die Anleitung in
die Anweisungen des Modells.
