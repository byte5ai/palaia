---
title: Reglas de agentes
description: Escribe una sola vez en palaia las reglas que deben seguir tus agentes de IA. Cada app las recibe al empezar cada sesión, y tus archivos AGENTS.md y CLAUDE.md se mantienen sincronizados en cada ordenador.
translated_from:
  _frontmatter: "d1e61164f6"
  _intro: "23e0e9d05f"
  what-palaia-promises: "d40d1e8eef"
  write-your-rules: "ff254554a4"
  how-each-app-gets-them: "a7279c5762"
  keep-agentsmd-and-claudemd-in-sync: "132f4af6b0"
  hooks-for-every-app: "635609a053"
  set-up-a-computer: "444570c954"
  let-your-ai-manage-the-rules: "bcc5a300be"
---

Les repites a tus agentes de IA lo mismo una y otra vez: mensajes de commit
en inglés, nunca hacer push a main, ejecutar las pruebas antes de decir que
han terminado. Con **Reglas de agentes** las escribes una sola vez, en el
panel de palaia. Cada app de IA que conectes las recibe al empezar cada
sesión, sin que se las pidas. Los archivos de instrucciones que leen tus
apps, como `AGENTS.md`, `CLAUDE.md` y `GEMINI.md`, también se escriben en
palaia y se mantienen iguales en cada ordenador.

## Lo que palaia promete {#what-palaia-promises}

- **Solo tú cambias una regla.** Cambiar una regla, un texto de agente o un
  hook exige que hayas iniciado sesión en el panel, o una herramienta de
  administración que antes te muestre exactamente qué va a cambiar. Un
  agente puede leer sus reglas; no puede escribirlas.
- **Cada cambio es una versión.** Cada regla y cada texto conservan su
  historial, con quién lo cambió y cuándo, y puedes volver a cualquier
  versión.
- **Cada app recibe sus reglas una vez por sesión**, de la forma en que esa
  app las lee de verdad, y nunca más de lo que admite de una vez. palaia
  comprueba cada cambio frente a ese límite y te dice qué app y qué
  proyecto se pasarían.
- **Tu propio texto sigue siendo tuyo.** En un archivo de instrucciones,
  palaia escribe solo dentro de su propio bloque marcado. Lo que escribiste
  a su alrededor no se toca nunca, y si editas a mano el bloque de palaia,
  palaia lo avisa y lo deja como está hasta que decidas.
- **No pasa nada en un ordenador hasta que lo configures allí.** palaia no
  cambia ningún archivo ni añade ningún hook en un ordenador antes de que
  hayas ejecutado `palaia agents setup` en él, y puedes detenerlo por
  ordenador en cualquier momento.

## Escribe tus reglas {#write-your-rules}

Abre **Reglas de agentes** en el panel. Una regla es una instrucción de
hasta 1000 caracteres. Para cada una eliges:

- **Para qué apps**: todas las apps, o solo algunas (por ejemplo, solo
  Codex).
- **Para qué proyecto**: todos los proyectos, o uno. Un proyecto es un
  repositorio, reconocido por su remoto de git o, si no tiene, por su
  carpeta. Añade tus proyectos en la pestaña **Proyectos**.
- **Siempre, o en una situación**: una regla *siempre* se envía completa.
  Una regla *de situación* ocupa una línea, dice cuándo se aplica y qué
  consultar antes en la memoria de palaia, por ejemplo «Antes de una
  versión: consulta la lista de comprobación de la versión». Úsala para los
  procedimientos largos: se quedan en tu memoria, y el agente los lee
  cuando los necesita.
- **Un motivo y una fecha de revisión**, si quieres. Una regla que ha
  pasado su fecha de revisión se marca en la página.

Cuando dos reglas se contradicen, gana la más específica: una regla para un
proyecto en una app va después de una regla para todas las apps, y el agente
la lee la última. Una regla también puede **sustituir** a otra menos
específica: «Responde en alemán» para un proyecto puede sustituir allí a
«Responde en inglés», mientras que todos los demás proyectos conservan la
regla general.

¿Ya tienes reglas en un archivo? Pégalo en **Importar desde texto**: palaia crea una
regla por cada viñeta o párrafo, te muestra la lista y las añade solo
cuando lo confirmas.

La vista previa de la página muestra exactamente lo que recibe una app para
un proyecto, y cuánto ocupa.

## Cómo las recibe cada app {#how-each-app-gets-them}

| App | Cómo llegan las reglas |
|---|---|
| Claude Code | al empezar la sesión, mediante su hook (o en `CLAUDE.md`, si lo prefieres) |
| Codex | al empezar la sesión, mediante su hook (o en `AGENTS.md`) |
| Gemini CLI | al empezar la sesión, mediante su hook (o en `GEMINI.md`) |
| Antigravity | al empezar la sesión, mediante su hook (o en `GEMINI.md` o `AGENTS.md`) |
| Claude Desktop, claude.ai, ChatGPT, Grok, LM Studio y otras conexiones | un breve resumen de las reglas generales en las instrucciones del servidor, y todas las reglas que se aplican con la herramienta `rules_briefing` |

Las cuatro primeras apps se ejecutan en tu ordenador y necesitan allí el
programa `palaia` (mira más abajo). Las demás no leen ningún archivo de tu
ordenador. Para ellas hay dos vías:

- **Un breve resumen al conectarse.** Las instrucciones que palaia envía
  entonces contienen tus reglas de tipo *siempre* para todas las apps y
  todos los proyectos, tantas como quepan, y piden al agente que obtenga el
  resto. Puedes desactivarlo en la pestaña **Cómo recibe cada app las reglas** con **Enviar las
  reglas para todas las apps cuando una app de IA se conecta**; entonces
  las instrucciones no contienen reglas.
- **La herramienta `rules_briefing`.** Devuelve todas las reglas que se
  aplican, también las de situación y las de una app o un proyecto.

Que una app siga las instrucciones del servidor depende de esa app.

Si un agente empieza igualmente sin sus reglas, díselo una vez: «Consigue
tus reglas en palaia». La skill de palaia le dice lo mismo.

## Mantén AGENTS.md y CLAUDE.md sincronizados {#keep-agentsmd-and-claudemd-in-sync}

En la pestaña **Archivos de agentes** escribes un **texto de agente
global**, para todas las sesiones, y en la pestaña **Proyectos** un texto
por proyecto, cada uno de hasta 8.000 caracteres. En cada ordenador que configures, palaia los escribe en los
archivos que lee cada app:

| App | Para todas las sesiones | En un proyecto que registraste |
|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` | `CLAUDE.local.md` |
| Codex | `~/.codex/AGENTS.md` | `AGENTS.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` | `GEMINI.md` |
| Antigravity | `~/.gemini/GEMINI.md` o `~/.gemini/AGENTS.md` | `AGENTS.md` o `GEMINI.md` |

El texto de palaia queda entre dos líneas de marca:

```
<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->
…
<!-- palaia:end -->
```

Todo lo que queda fuera es tuyo. Un archivo que palaia crea en un
repositorio se mantiene fuera de tus commits: palaia lo anota en el archivo
de exclusión local de ese repositorio, nunca en `.gitignore`.

Si un bloque se editó a mano o se eliminó en un ordenador, palaia lo deja
como está y lo muestra en la pestaña **Ordenadores**. Tú decides en ese
ordenador:

```
palaia agents diff
palaia agents resolve ~/.codex/AGENTS.md --take-palaia
palaia agents resolve ~/.codex/AGENTS.md --keep-mine
```

`--take-palaia` vuelve a escribir la versión de palaia; `--keep-mine`
conserva la tuya y pone palaia en pausa para ese archivo hasta que vuelvas
a aceptar la versión de palaia.

## Hooks para cada app {#hooks-for-every-app}

En la pestaña **Hooks** añades comandos que tus apps ejecutan en momentos
fijos: cuando empieza una sesión, antes o después de que se ejecute una
herramienta, cuando el agente se detiene. palaia configura cada hook para
cada app que elijas y que tenga ese momento, en el formato propio de esa
app.

Un hook es un comando que se ejecuta en tu ordenador, así que **cada
ordenador ejecuta un hook nuevo o modificado solo después de que lo hayas
aprobado allí**:

```
palaia agents approve
```

muestra cada hook en espera con su comando y te pregunta. Hasta entonces
sigue ejecutándose la versión que aprobaste antes, o ninguna.

Además, Codex solo ejecuta una entrada de hook cuando confías en ella en
`/hooks`, y vuelve a preguntarte cuando la entrada cambia:

- **La entrada propia de palaia**, que trae las reglas al empezar una sesión,
  no cambia cuando cambian tus reglas, textos o hooks. Confías en ella una
  vez por ordenador.
- **La entrada de cada uno de tus propios hooks** cambia cuando apruebas para
  él un nuevo evento, filtro de herramientas, comando o tiempo límite. Codex
  te pregunta entonces de nuevo y no ejecuta el hook hasta que confías en la
  nueva entrada.

## Configurar un ordenador {#set-up-a-computer}

Primero instala el pequeño programa `palaia` e inicia sesión con el
ordenador: en el panel, abre **Ajustes › Dispositivos** y, en **Añadir un
dispositivo**, copia en su terminal la línea para el sistema del ordenador.
Después ejecuta:

```
palaia agents setup
```

Encuentra las apps de ese ordenador y te pregunta, para cada una, si las
reglas llegan por hook o en el archivo, si palaia puede escribir el texto
de agente y, para cada archivo de instrucciones que ya existe, si palaia
puede añadir su bloque. Registra un repositorio para el texto de su
proyecto con:

```
palaia agents repo add ~/code/my-project
```

Para una app que recibe sus reglas por hook, palaia también actualiza los
archivos al empezar una sesión, si la última sincronización fue hace más de
diez minutos. Si no, y cuando quieras, ejecuta
`palaia agents sync`, a mano o desde tu propio planificador;
`palaia agents status` muestra cada archivo y cada hook con su estado.
`palaia agents remove` quita todo lo que palaia añadió en ese ordenador.

Para detener palaia en un ordenador sin ir hasta él, usa **Detener en este
ordenador** en la pestaña **Ordenadores**: en su próxima sincronización,
palaia quita allí sus bloques y hooks, y el ordenador no recibe reglas,
archivos ni hooks hasta que elijas **Reanudar**. Después ejecuta en él una
vez `palaia agents sync` para volver a configurarlo todo. Al detenerlo
también se borran allí tus aprobaciones, así que vuelve a aprobar tus
propios hooks con `palaia agents approve`.

## Deja que tu IA administre las reglas {#let-your-ai-manage-the-rules}

Con las herramientas de administración activadas, una app de IA puede
listar, añadir, cambiar y quitar por ti reglas, proyectos y hooks, escribir
los textos de agente e importar reglas de tus notas antiguas. Puede
recuperar una versión anterior de una regla o de un texto de agente, pero no
de un proyecto ni de un hook. Cada cambio te
muestra primero qué va a cambiar y espera tu confirmación. Mira
[Deja que tu IA administre palaia](/manage-palaia/).
