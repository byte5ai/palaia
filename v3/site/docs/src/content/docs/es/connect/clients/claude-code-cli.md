---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Code CLI"
description: "Conecta Claude Code CLI a tu memoria compartida."
---

Tiempo aproximado: un pegado · 1 min.

## Inicia sesión con tu cuenta de palaia {#sign-in-with-your-palaia-account}

Con el acceso en la nube activado, Claude Code CLI puede iniciar sesión con tu cuenta de palaia en el navegador, sin ninguna clave que copiar. Pega esto en una terminal y pulsa Enter:

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia https://palaia.example.com/mcp/default/
claude mcp login palaia
```

La página **Apps de IA** del panel lo muestra con la dirección pública de tu hub en lugar de `https://palaia.example.com`. Se abre una ventana del navegador: inicia sesión y elige **Permitir**. Si no se abre ninguna, la terminal muestra el enlace para que lo abras tú.

La página **Apps de IA** dice «Esperando a Claude Code CLI …» hasta que termina el inicio de sesión, y después **Conectado**, con la hora a la que Claude Code CLI inició sesión. A partir de ahí ofrece **Volver a conectar**, para otro ordenador o después de quitar palaia de Claude Code CLI, y **Cerrar sesión**.

Las líneas que dicen «No MCP server named palaia» no son un problema. ¿No tienes un terminal abierto? En la pestaña Code de la app de Claude, elige Terminal (Ctrl+`). ¿Dice «command not found: claude»? Entonces instala primero Claude Code para el terminal: code.claude.com/docs/en/setup

¿Ya añadiste palaia a Claude Code antes, solo para una carpeta? Pega esto una vez también en esa carpeta, o Claude Code seguirá usando allí la configuración antigua.

## O usa una clave de acceso {#or-use-an-access-key}

Sin acceso en la nube, o si prefieres usar una clave, pega esto en una terminal. Igual que lo que se pega para iniciar sesión, primero quita una entrada anterior de palaia, así que vuelve a funcionar con una clave nueva. Con el acceso en la nube activado, la página **Apps de IA** tiene la clave en **Más opciones** › **Usar una clave de acceso en su lugar**.

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
```

Sustituye `<paste-your-token>` por la clave que muestra el panel cuando haces clic en **Crear clave de acceso** en su página **Apps de IA**: solo se muestra una vez, así que cópiala en ese momento. Cada solicitud la necesita; sin ella, el hub rechaza la herramienta. Sustituye `http://palaia.local:8420` por la dirección de tu hub, la misma con la que abres el panel (a menudo `http://palaia` después de instalar con `get.palaia.ai`). O copia la línea desde la página **Apps de IA**, que ya trae las dos cosas rellenadas.

Las líneas que dicen «No MCP server named palaia» no son un problema. ¿No tienes un terminal abierto? En la pestaña Code de la app de Claude, elige Terminal (Ctrl+`). ¿Dice «command not found: claude»? Entonces instala primero Claude Code para el terminal: code.claude.com/docs/en/setup

¿Ya añadiste palaia a Claude Code antes, solo para una carpeta? Pega esto una vez también en esa carpeta, o Claude Code seguirá usando allí la configuración antigua.

## O simplemente pídeselo {#or-just-ask-it}

Si prefieres no tocar una terminal, pega esto a la propia IA y deja que se configure sola:

```text
Conecta Claude Code con mi memoria de palaia para todas mis carpetas. Ejecuta estos comandos en un terminal, uno tras otro (un mensaje «No MCP server named palaia» no es un problema):
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
Después dime si el último dice Connected.
```

Aquí igual: sustituye `<paste-your-token>` por tu clave y la dirección por la de tu hub.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Instala el plugin de palaia: trae todas las skills de palaia en un solo paso.

1. En Claude Code, añade el marketplace de palaia: /plugin marketplace add byte5ai/palaia
2. Instala el plugin: /plugin install palaia@palaia — o ejecuta el comando de abajo en una terminal.
3. Empieza una sesión nueva; las skills se cargan solas cuando una tarea las necesita. Tras una nueva versión de palaia, /plugin marketplace update palaia trae las versiones nuevas.
4. Sin el plugin: crea ~/.claude/skills/<nombre>/ y guarda SKILL.md dentro, una carpeta por skill. O escribe /mcp__<server>__palaia-memory para cargar la principal desde la conexión de memoria de palaia durante una sesión.

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

## Comprueba que funciona {#check-it-worked}

Pídele que recuerde algo y luego pregunta a otra IA conectada si sabe lo mismo. Si las dos responden igual, la conexión funciona: consulta [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo.

## Háblale desde Telegram {#talk-to-it-from-telegram}

Una sesión de Claude Code en marcha también puede recibir mensajes de un chat de Telegram y responder allí: dirige el chat a **Una sesión de Claude Code** y arranca Claude Code con el plugin `palaia-channel`. [Telegram](/telegram/#talk-to-a-claude-code-session) tiene los pasos.

En una organización con un plan Team o Enterprise de claude.ai, o en una organización de Console con ajustes gestionados, un administrador puede permitir el plugin para todos en lugar de usar la opción de desarrollo: añádelo a `allowedChannelPlugins` en los ajustes gestionados de Claude Code, con `channelsEnabled` activado. Esa lista sustituye a la de Anthropic, así que mantén en ella los plugins de canal oficiales que usen tus miembros.

```json
{
  "channelsEnabled": true,
  "allowedChannelPlugins": [
    { "marketplace": "palaia", "plugin": "palaia-channel" }
  ]
}
```

Después, los miembros lo arrancan con `claude --channels plugin:palaia-channel@palaia` ([Claude Code channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).
