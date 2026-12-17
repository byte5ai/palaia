---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Desktop"
description: "Conecta Claude Desktop a tu memoria compartida."
---

La app de Claude en un ordenador de tu red privada — una extensión que se descarga con un clic

Solo hace falta sin acceso a la nube. Con el acceso en la nube activado, usa en su lugar el conector de [Claude](/connect/clients/claude-ai/).

## Descárgala y ábrela {#download-and-open-it}

1. Abre la página **Apps de IA** de tu panel, elige Claude Desktop y haz clic en **Descargar la extensión**. Crea un archivo dirigido a tu propio hub, así que no hay nada que escribir ni pegar.
2. Abre el archivo descargado. La herramienta lo reconoce y te pide que confirmes la conexión.
3. Confirma. Sin inicio de sesión, ya estás conectado.
4. Con el inicio de sesión de palaia activado (lo está siempre que el acceso en la nube está activado), la extensión no lleva ninguna clave: la primera vez que Claude Desktop usa palaia, se abre una ventana del navegador. Inicia sesión con tu cuenta de palaia y elige **Permitir**.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Añádela como skill a tu cuenta de Claude — Claude Desktop también la usa.

1. Descarga el ZIP de la skill: Descargar ZIP, junto a ella en la página Apps de IA de palaia.
2. En claude.ai, abre Customize → Skills, haz clic en + → Create skill → Upload a skill y elige el ZIP.
3. Claude Desktop la recoge con la misma cuenta — la memoria en sí sigue necesitando la extensión.

## Comprueba que funciona {#check-it-worked}

Pídele que recuerde algo y luego pregunta a otra IA conectada si sabe lo mismo. Si las dos responden igual, la conexión funciona: consulta [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo.
