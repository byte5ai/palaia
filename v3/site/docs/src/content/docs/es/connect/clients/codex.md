---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT de escritorio / Codex"
description: "Conecta Codex a tu memoria compartida."
---

## Conéctate desde la app de escritorio {#connect-from-the-desktop-app}

En el ordenador donde usas ChatGPT, abre el panel de palaia y elige **ChatGPT de escritorio / Codex**. Copia la URL del conjunto de herramientas que quieras usar.

1. En ChatGPT, abre **Settings › MCP servers** y elige **Add server**. Si palaia ya aparece, edita su entrada.
2. Llama al servidor **palaia**, elige **Streamable HTTP** y pega la URL.
3. Si el panel ofrece iniciar sesión en el navegador, elige **Save** y después **Restart**. Junto a palaia, elige **Authenticate** y permite el acceso en el navegador. Si cancelas, vuelve a elegir **Authenticate**.
4. Si el panel te pide crear una clave de acceso, créala primero. En **Headers**, elige **Add header**, escribe `Authorization` como nombre y pega el valor completo, con `Bearer ` incluido. Deja vacío **Bearer token env var**. Elige **Save** y después **Restart**.

Abre un chat local nuevo de Codex y haz la [prueba de conexión](#check-it-worked). Con acceso de solo lectura, pide a Codex que busque en palaia. Si no aparece **MCP servers**, actualiza ChatGPT y revisa tus permisos en el espacio de trabajo.

## Configura la conexión con el archivo de ajustes {#set-up-the-connection-with-the-settings-file}

Para configurarla a mano, crea una clave de acceso en palaia (si ofrece el inicio de sesión en el navegador, elige antes **Más opciones** › **Usar una clave de acceso en su lugar**) y abre la pestaña **Archivo de ajustes**.

1. En la app de escritorio, cambia a Codex. En Settings › Configuration, elige User config y abre `config.toml`.
2. Pega estos ajustes en ese archivo y guárdalo. Si palaia ya aparece ahí, sustituye solo su entrada de servidor.
3. Reinicia ChatGPT y empieza un chat local de Codex (también con Free y Go).

```toml
[mcp_servers.palaia]
url = "http://palaia.local:8420/mcp/default"
http_headers = { Authorization = "Bearer <paste-your-token>" }

```

Guarda la clave en tus ajustes locales. El prompt de prueba se puede pegar sin riesgo en el chat.

ChatGPT puede llegar a tu hub a través de tu red privada. Para la conexión en la nube, consulta [ChatGPT en la web](/connect/clients/chatgpt/).

## Codex CLI {#codex-cli}

Pega esto en una terminal donde la herramienta ya esté configurada. Añade la conexión.

```bash
export PALAIA_TOKEN=<paste-your-token>
codex mcp add palaia --url http://palaia.local:8420/mcp/default --bearer-token-env-var PALAIA_TOKEN
```

Sustituye `<paste-your-token>` por la clave que muestra el panel cuando haces clic en **Crear clave de acceso** en su página **Apps de IA**: solo se muestra una vez, así que cópiala en ese momento. Cada solicitud la necesita; sin ella, el hub rechaza la herramienta. Sustituye `http://palaia.local:8420` por la dirección de tu hub, la misma con la que abres el panel (a menudo `http://palaia` después de instalar con `get.palaia.ai`). O copia la línea desde la página **Apps de IA**, que ya trae las dos cosas rellenadas.

La línea export define la clave solo en este terminal, y Codex la lee cada vez que arranca. Añade esa línea también al archivo de inicio de tu shell (por ejemplo ~/.zshrc o ~/.bashrc), o Codex perderá la conexión en el próximo terminal.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Codex lee las Agent Skills de su propio directorio de skills.

1. Guarda SKILL.md en una carpeta con el nombre de la skill.
2. Mueve esa carpeta al directorio de skills que lee Codex (compartido con los plugins de ChatGPT desde julio de 2026 — la documentación de tu versión de Codex indica la ruta exacta).
3. Inicia una sesión nueva de Codex y la skill estará disponible.

## Comprueba que funciona {#check-it-worked}

```text
Guarda en palaia una nota de prueba con un título único que empiece por "Palaia connection check" y una frase corta y única. Lee la nota guardada desde palaia y repíteme esa frase.
```
