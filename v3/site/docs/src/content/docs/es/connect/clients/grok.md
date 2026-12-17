---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Grok"
description: "Conecta Grok a tu memoria compartida."
---

Conectores `MCP` personalizados (bring-your-own) — web, iOS y Android

## Lo que tiene que cumplirse antes {#what-has-to-be-true-first}

- **Si tu palaia está en modo Privado:** Grok se conecta desde internet, así que necesita acceso a la nube. Actívalo en la configuración inicial o en Ajustes › Acceso e inicio de sesión; tu panel sigue en tu red privada.
- **Si tu palaia está en modo Nube o Público:** Grok inicia sesión en palaia con tu cuenta, así que el inicio de sesión de palaia debe estar activado. Si aún no lo está, termina de activar el acceso a la nube en Ajustes › Acceso e inicio de sesión. Conéctate desde la web, iOS o Android cuando el acceso a la nube esté activado.

## Cuando el inicio de sesión esté activado {#once-sign-in-is-on}

En Grok, añade un conector personalizado con esta dirección. Cuando te lo pida, inicia sesión con tu cuenta de palaia y permite el acceso.

```text
https://palaia.example.com/mcp/default
```

«default» en la dirección es el conjunto de herramientas predeterminado de palaia, no una memoria. Incluye todas tus memorias, a menos que lo cambies en Ajustes › Avanzado.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Grok conecta servidores `MCP` propios, pero no carga paquetes SKILL.md, así que aquí no hay nada que instalar. La memoria funciona igualmente: las descripciones de las herramientas traen sus propias indicaciones; solo tienes que pedirlas.

## Comprueba que funciona {#check-it-worked}

Pídele que recuerde algo y luego pregunta a otra IA conectada si sabe lo mismo. Si las dos responden igual, la conexión funciona: consulta [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo.
