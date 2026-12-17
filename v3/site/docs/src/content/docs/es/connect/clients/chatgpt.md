---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT"
description: "Conecta ChatGPT a tu memoria compartida."
---

ChatGPT en la web se conecta a través de la dirección en la nube de tu propio hub.

En la misma red privada que tu hub, usa [ChatGPT de escritorio / Codex](/connect/clients/codex/) para un acceso directo. Los pasos de abajo son para ChatGPT en la web.

## Lo que tiene que cumplirse antes {#what-has-to-be-true-first}

- **Si tu palaia está en modo Privado:** ChatGPT se conecta desde internet, así que necesita acceso a la nube. Actívalo en la configuración inicial o en Ajustes › Acceso e inicio de sesión; tu panel sigue en tu red privada.
- **Si tu palaia está en modo Nube o Público:** ChatGPT inicia sesión en palaia con tu cuenta, así que el inicio de sesión de palaia debe estar activado. Si aún no lo está, termina de activar el acceso a la nube en Ajustes › Acceso e inicio de sesión. Para guardar notas en la conexión web necesitas un espacio de trabajo de ChatGPT Business, Enterprise o Edu, donde quizá un administrador tenga que añadir palaia o permitírtelo. Con Pro, ChatGPT solo puede consultar; OpenAI no menciona Plus, Go ni Free (centro de ayuda de OpenAI, comprobado el 2026-11-28).

## Cuando el inicio de sesión esté activado {#once-sign-in-is-on}

En ChatGPT, añade un conector personalizado con esta dirección. Cuando te lo pida, inicia sesión con tu cuenta de palaia y permite el acceso.

```text
https://palaia.example.com/mcp/default
```

«default» en la dirección es el conjunto de herramientas predeterminado de palaia, no una memoria. Incluye todas tus memorias, a menos que lo cambies en Ajustes › Avanzado.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Las skills y los conectores viven en un único directorio de plugins, compartido con Codex.

1. Guarda SKILL.md en una carpeta con el nombre de la skill.
2. Añádela al directorio de plugins que comparten ChatGPT y Codex.
3. La memoria en sí sigue necesitando el conector, y guardar notas a través de él depende de tu plan de ChatGPT.

## Comprueba que funciona {#check-it-worked}

Con permiso de escritura, pide a ChatGPT que guarde una nota de prueba y que la vuelva a leer. Con Pro, pídele que busque en palaia y te diga el resultado, aunque la búsqueda no encuentre nada.
