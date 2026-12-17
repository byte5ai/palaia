---
title: La skill de palaia en tu app de IA
description: Cómo recibe cada app de IA la skill de palaia, la guía breve que hace que consulte y guarde lo importante, y qué tienes que hacer en cada una.
translated_from:
  _frontmatter: "8cdb14cbf3"
  _intro: "b3536ea2d5"
  every-connected-app-nothing-to-install: "cbedcbb0b9"
  claude-code-the-plugin: "61e705a301"
  claude-on-the-web-claude-desktop-mobile: "5b0f42b326"
  codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd: "607e78372d"
  apps-that-cannot-load-a-skill: "1d33b64cb4"
---

Al conectar una app de IA, esta obtiene la memoria de palaia. La **skill** de
palaia le enseña a usar esa memoria por sí sola: consultar antes de responder
o decidir, y guardar decisiones y correcciones sin que se lo pidas. La skill
principal se llama `palaia-memory`; unas cuantas más cubren tareas más
concretas (solo guardar, trabajar junto a otras sesiones de IA, traer una
memoria antigua).

Todas las apps reciben el mismo texto. De dónde viene depende de la app.

## Cualquier app conectada: nada que instalar {#every-connected-app-nothing-to-install}

palaia ofrece `palaia-memory` en cada conexión de memoria, como **prompt**
MCP llamado `palaia-memory` y como el archivo
`skill://palaia-memory/SKILL.md`. Una app que muestra prompts MCP lo incluye
en su lista:

- **Claude Code**: escribe `/mcp__<server>__palaia-memory`, donde `<server>`
  es el nombre que le diste a palaia al añadirlo (a menudo `palaia`). La skill
  queda cargada para esa sesión.
- **Otras apps** muestran los prompts en un menú, como comandos con barra, o
  no los muestran. Busca `palaia-memory` donde tu app enumera lo que ofrece
  una conexión.

Un prompt se carga cuando lo eliges, no por sí solo. Si quieres que una app
conozca siempre la skill, instálala como se explica más abajo.

## Claude Code: el plugin {#claude-code-the-plugin}

El repositorio de palaia es un marketplace de plugins de Claude Code. El
plugin `palaia` trae todas las skills de palaia de una vez:

```text
/plugin marketplace add byte5ai/palaia
/plugin install palaia@palaia
```

O en una terminal:

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

Después, inicia una sesión nueva. Tras una nueva versión de palaia,
`/plugin marketplace update palaia` descarga las versiones nuevas.

El plugin también incluye `palaia-install`, la guía paso a paso que sigue
una IA para configurarte palaia.

## Claude en la web, Claude Desktop, móvil {#claude-on-the-web-claude-desktop-mobile}

Las apps de Claude comparten un mismo ajuste de skills en tu cuenta de
Claude, y reciben la skill como ZIP:

1. En el panel de palaia, abre **Apps de IA**, elige **Claude** o **Claude
   Desktop**, abre **Instalar la skill** y haz clic en **Descargar ZIP**.
2. En claude.ai, abre **Customize → Skills**, haz clic en **+ → Create
   skill → Upload a skill** y elige el ZIP.

A partir de ahí, la skill funciona en todos los sitios donde uses esa
cuenta de Claude. Cada versión de palaia también trae los ZIP, uno por
skill, en su [página de la versión](https://github.com/byte5ai/palaia/releases).

La extensión de palaia para Claude Desktop (el archivo `.mcpb`) también
declara `palaia-memory` como prompt.

## Codex, ChatGPT, Gemini CLI y otras apps que leen `SKILL.md` {#codex-chatgpt-gemini-cli-and-other-apps-that-read-skillmd}

Estas apps leen una skill desde una carpeta: una carpeta con el nombre de la
skill y su `SKILL.md` dentro. En el panel de palaia, abre **Apps de IA**,
elige la app y usa **Copiar la skill** o **Descargar SKILL.md**; los pasos
para esa app están justo al lado. [Conecta tu IA](/connect/) tiene los
mismos pasos para cada app.

## Apps que no pueden cargar una skill {#apps-that-cannot-load-a-skill}

Algunas apps (Grok, LM Studio) se conectan a palaia pero no tienen dónde
poner una skill. Aun así, la memoria funciona: pídele a la app que consulte
o guarde algo, o pon las indicaciones en las instrucciones del modelo.
