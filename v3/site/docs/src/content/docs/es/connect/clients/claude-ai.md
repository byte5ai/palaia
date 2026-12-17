---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude"
description: "Conecta Claude a tu memoria compartida."
---

La app de Claude en Mac, Windows y móvil, y claude.ai — un conector personalizado

## Lo que tiene que cumplirse antes {#what-has-to-be-true-first}

- **Si tu palaia está en modo Privado:** Claude se conecta desde internet, así que necesita acceso a la nube. Actívalo en la configuración inicial o en Ajustes › Acceso e inicio de sesión; tu panel sigue en tu red privada.
- **Si tu palaia está en modo Nube o Público:** Claude inicia sesión en palaia con tu cuenta, así que el inicio de sesión de palaia debe estar activado. Si aún no lo está, termina de activar el acceso a la nube en Ajustes › Acceso e inicio de sesión. Con cualquier plan (también Free) puedes añadir palaia como conector personalizado.

## Cuando el inicio de sesión esté activado {#once-sign-in-is-on}

En Claude en la web o en la app de escritorio, abre Customize → Connectors, haz clic en Add, luego en Add custom connector (o Custom → Web) y añade esta dirección. Cuando te lo pida, inicia sesión con tu cuenta de palaia y permite el acceso.

```text
https://palaia.example.com/mcp/default
```

«default» en la dirección es el conjunto de herramientas predeterminado de palaia, no una memoria. Incluye todas tus memorias, a menos que lo cambies en Ajustes › Avanzado.

En el panel de palaia, el botón **Añadir a Claude** abre el diálogo Add custom connector de Claude con el nombre y esta dirección ya rellenados. Comprueba los dos y confirma; Claude no añade nada antes de que lo hagas. El botón aparece cuando el acceso en la nube está activado.

## Enséñale a consultar y a guardar cosas por sí sola {#teach-it-to-look-things-up-and-save-things-on-its-own}

Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga (**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); **Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el repositorio de palaia, en [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). Una app que muestra prompts MCP también encuentra la principal en la conexión de memoria de palaia, como el prompt `palaia-memory`.

Añádela como skill a tu cuenta de Claude.

1. Descarga el ZIP de la skill: Descargar ZIP, junto a ella en la página Apps de IA de palaia.
2. En claude.ai, abre Customize → Skills, haz clic en + → Create skill → Upload a skill y elige el ZIP.
3. Después se aplica en la web, en el escritorio, en el móvil y en Cowork — la memoria en sí sigue necesitando el conector.

## Comprueba que funciona {#check-it-worked}

Pídele que recuerde algo y luego pregunta a otra IA conectada si sabe lo mismo. Si las dos responden igual, la conexión funciona: consulta [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo.
