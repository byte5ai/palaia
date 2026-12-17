---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Cualquier otra app de IA"
description: "Conecta Cualquier otra app de IA a tu memoria compartida."
---

Tiempo aproximado: un par de minutos.

## Copia una línea {#copy-one-line}

Donde tu app añade un servidor por su dirección, pon la primera línea como dirección y la segunda como una cabecera que envía con cada solicitud.

```text
http://palaia.local:8420/mcp/default
Authorization: Bearer <paste-your-token>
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

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Si tu herramienta lee carpetas SKILL.md (unas cuarenta lo hacen), estos archivos sirven tal cual: una carpeta por skill, con SKILL.md dentro, en el directorio que escanee tu herramienta. Si no lo hace, la memoria funciona igualmente sin ellos.

## Comprueba que funciona {#check-it-worked}

Pídele que recuerde algo y luego pregunta a otra IA conectada si sabe lo mismo. Si las dos responden igual, la conexión funciona: consulta [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo.
