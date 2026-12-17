---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Antigravity / Gemini CLI"
description: "Conecta Antigravity / Gemini CLI a tu memoria compartida."
---

Tiempo aproximado: un comando · 1 min.

## Copia una línea {#copy-one-line}

Añade la entrada `palaia` a `~/.gemini/settings.json`, dentro de su sección `mcpServers` (añade esa sección si el archivo no la tiene), y luego vuelve a iniciar Gemini CLI.

```text
# add to ~/.gemini/settings.json under "mcpServers"
{"palaia": {"httpUrl": "http://palaia.local:8420/mcp/default", "headers": {"Authorization": "Bearer <paste-your-token>"}}}
```

Sustituye `<paste-your-token>` por la clave que muestra el panel cuando haces clic en **Crear clave de acceso** en su página **Apps de IA**: solo se muestra una vez, así que cópiala en ese momento. Cada solicitud la necesita; sin ella, el hub rechaza la herramienta. Sustituye `http://palaia.local:8420` por la dirección de tu hub, la misma con la que abres el panel (a menudo `http://palaia` después de instalar con `get.palaia.ai`). O copia la línea desde la página **Apps de IA**, que ya trae las dos cosas rellenadas.

## O simplemente pídeselo {#or-just-ask-it}

Si prefieres no tocar una terminal, pega esto a la propia IA y deja que se configure sola:

```text
Conéctate como servidor MCP a mi hub de palaia:
http://palaia.local:8420/mcp/default
Envía el encabezado "Authorization: Bearer <paste-your-token>" en cada petición.
Después haz una consulta de prueba y cuéntame qué encontraste.
```

Aquí igual: sustituye `<paste-your-token>` por tu clave y la dirección por la de tu hub.

## O guarda un archivo {#or-save-a-file}

Este es un `~/.gemini/settings.json` completo con solo palaia dentro. Úsalo únicamente si ese archivo aún no contiene nada más: guardado ahí, sustituye todo lo que tenga. Si no, añade la entrada de arriba al archivo que ya tienes.

```json
{
  "mcpServers": {
    "palaia": {
      "httpUrl": "http://palaia.local:8420/mcp/default",
      "headers": {
        "Authorization": "Bearer <paste-your-token>"
      }
    }
  }
}

```

Aquí igual: sustituye `<paste-your-token>` por tu clave y la dirección por la de tu hub.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Gemini CLI admite Agent Skills.

1. Guarda SKILL.md en una carpeta con el nombre de la skill.
2. Pon esa carpeta en el directorio de skills que lee tu versión de Gemini CLI (su documentación indica la ruta).
3. Inicia una sesión nueva para que la recoja.

## Comprueba que funciona {#check-it-worked}

Pídele que recuerde algo y luego pregunta a otra IA conectada si sabe lo mismo. Si las dos responden igual, la conexión funciona: consulta [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo.
