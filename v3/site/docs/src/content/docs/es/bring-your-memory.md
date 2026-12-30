---
title: Trae tu memoria actual
description: Pasa a palaia lo que ya recuerdan tus herramientas de IA y tus apps de notas. Lo más fácil es pedírselo a tu IA.
translated_from:
  _frontmatter: "5de1c9086a"
  _intro: "a9af8b58c5"
  the-easiest-way-ask-your-ai: "570b09613e"
  what-you-can-count-on: "7a2437a1c5"
  four-ways-in: "c95f0c73ec"
  every-source: "82fd4c14db"
---

Tus herramientas de IA y tus apps de notas ya saben mucho de ti y de tu
trabajo. palaia puede traer casi todo, de varias herramientas a la vez, sin
cambiar nada en ellas.

## Lo más fácil: pídeselo a tu IA {#the-easiest-way-ask-your-ai}

Abre cualquier app de IA conectada a palaia y di:

> trae mi memoria antigua a palaia

En inglés, «bring my old memory into palaia» funciona igual, y también «Hol
mein altes Gedächtnis nach palaia» en alemán, «rapatrie mon ancienne mémoire
dans palaia» en francés y «porta la mia vecchia memoria in palaia» en
italiano. La IA te pregunta qué herramientas tenían tu memoria, dónde está y a
qué memoria de palaia debe ir, y luego te enseña lo que entraría antes de
escribir nada. palaia da a todas las IA conectadas las mismas instrucciones
para esto, así que no necesitas conocer los detalles de abajo.

## Con qué puedes contar {#what-you-can-count-on}

- **No cambia nada en tu herramienta antigua.** palaia lee una copia y nunca
  borra ni edita el original.
- **Lo ves antes.** Antes de escribir nada, recibes una vista previa: cuántas
  notas entrarían, qué se queda fuera y por qué, y algunos títulos de
  ejemplo. También se lista cada archivo que la importación no lee (una
  carpeta oculta como `.obsidian/`, en una sola línea). No se escribe nada
  hasta que digas que sí.
- **Pregunta cuando no lo tiene claro.** Si los archivos pueden venir de más
  de una herramienta, por ejemplo una biblioteca de notas que también guarda
  los archivos de memoria de Claude Code, te pregunta a cuál te refieres en
  vez de adivinar y dejar fuera tus notas.
- **Solo añade.** Las notas van a su propia carpeta, `imported/<source>/`,
  en la memoria que elegiste. Lo que una app de chat o un servicio de
  memoria recordaba de ti (claude.ai, ChatGPT, Gemini, MemPalace, Mem0, Zep,
  Supermemory, la memoria LanceDB de OpenClaw y otros servicios de memoria)
  entra como entradas cortas que aparecen en **Por ordenar**, en Memorias,
  para que un proceso en segundo plano las convierta en notas (consulta [Tu
  memoria](/memory/)). Ese proceso usa un modelo de IA, así que empieza
  cuando eliges uno en **Ajustes › Modelo** (consulta [Herramientas de IA en
  tu servidor](/ai-tools/)); hasta entonces, esas entradas se quedan en
  **Por ordenar**. Esas entradas también pueden entrar directamente como
  notas terminadas: pídeselo a tu IA o añade `--as note` en la línea de
  comandos.
- **Repetirlo es seguro.** Lo que ya entró antes se salta, así que puedes
  repetir una importación después de añadir cosas en la herramienta antigua.
  Cuando la herramienta da a cada elemento su propio id (una página de
  Notion, una memoria de Mem0, una entrada de palaia v2), palaia lo reconoce
  aunque lo hayas renombrado o movido, y los enlaces a él llevan a la nota que ya tiene. Una nota sin
  identificador (un archivo Markdown, una nota de Evernote) se reconoce
  después de moverla mientras su título y su texto sean los mismos. Un
  elemento cuyo texto cambió nunca se importa por segunda vez: la vista
  previa indica la nota que tienes que actualizar a mano (si el elemento
  entró con una versión anterior de palaia, o si su entrada en **Por
  ordenar** ya se ordenó, solo dice que ya está importado). Una página que
  aparece dos veces en una misma exportación entra una sola vez. Las
  notas de palaia v2 y basic-memory que entraron con una versión anterior de
  palaia también se indican cuando su texto en palaia y en la herramienta
  antigua es distinto. palaia reconoce una nota de basic-memory por su
  dirección allí (su `permalink`): si esta cambió y además editaste la nota,
  puede entrar como una nota nueva.
- **Tú decides si se ordena después.** Antes de que la importación escriba
  nada, te pregunta si palaia debe ordenar la memoria después: unir
  duplicados, colocar las notas importadas donde corresponde y marcar como
  obsoletas las desfasadas, o proponértelo para que lo apruebes, o dejarlo
  todo como está. No se borra nada y cada cambio se puede deshacer (consulta
  [Ordena tu memoria](/tidy-up/)).
- **Tu IA nunca ve una contraseña ni una clave.** Cuando una herramienta
  necesita una clave para exportar, haces la exportación en tu propio
  ordenador, y a palaia solo llegan los archivos exportados. O escribes tú la
  clave en la página de importación (mira más abajo **Conecta palaia con la
  herramienta antigua**): tu hub la guarda cifrada mientras lee y después la
  borra.

## Cuatro caminos {#four-ways-in}

Tu IA elige el que encaja; también puedes elegir tú.

- **Tu IA lee los archivos.** Cuando la IA puede leer archivos en el
  ordenador donde está tu memoria antigua (Claude Code, Codex, Gemini CLI y
  similares), los lee y se los envía a palaia. La biblioteca de una app de
  notas, o una exportación demasiado grande para un solo envío, la manda por
  partes dentro de una misma sesión de importación: palaia la trata como una
  sola importación, así que los enlaces entre notas siguen funcionando. La
  importación se hace en tu hub, también cuando el chat ya ha terminado.
- **Conecta palaia con la herramienta antigua.** Con basic-memory no
  necesitas ninguna exportación: en **Memorias › Importar**, elige
  basic-memory, escribe la dirección que usa tu app de IA y pulsa **Conectar
  y leer**. Un servidor que palaia ya conoce aparece arriba en esa página,
  listo para leer. Si pide iniciar sesión, lo haces allí; tu hub guarda ese
  acceso cifrado hasta que lo desconectes. Tras la importación, palaia
  pregunta si quieres conservar la conexión. palaia lee todas las notas por sí solo y no
  cambia nada allí. Los datos de MemPalace entran igual. Hindsight, Honcho,
  Mem0, OpenViking, Roam, Supermemory y Zep piden en su lugar una clave de
  acceso, que creas en la herramienta y escribes junto a su dirección. Si
  palaia no puede leerlo todo, no importa nada y dice por qué. Si la clave o
  tu inicio de sesión caduca a mitad de camino, introduce una clave nueva o
  vuelve a iniciar sesión en el plazo de un día: palaia continúa donde se
  quedó. Mientras palaia
  aún está leyendo, puedes cancelar: se eliminan lo leído hasta entonces y la
  clave de acceso.
  Tu hub debe poder alcanzar la dirección; una herramienta que solo funciona
  en tu ordenador entra por uno de los otros caminos.
- **Sube la exportación en el panel.** Si usas tu IA solo en un navegador o
  en el móvil, sube la exportación (un zip de la carpeta o el único archivo
  de exportación) en **Memorias › Importar**. Ves la misma vista previa e
  importas con un clic (hasta 8 GB, siempre que tu hub tenga espacio en
  disco). El hub importa por su cuenta: puedes cerrar la página y recibirás
  una notificación cuando termine.
- **La línea de comandos de tu hub.** Si puedes abrir una terminal en la
  máquina donde funciona palaia, `palaia import <source> <folder, zip or file>
  --vault <memory folder> --dry-run` muestra la vista previa; vuelve a
  ejecutarlo sin `--dry-run` para importar. En la instalación con Docker,
  copia antes la exportación dentro del contenedor: la [guía de
  despliegue](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md#importing-memory-from-another-tool-issue-739)
  explica los pasos.

Herramientas de IA como Claude Code guardan archivos con el mismo nombre en
varias carpetas: un `CLAUDE.md` en tu carpeta personal y otro en cada
proyecto. Tu IA los envía con su ruta desde tu carpeta personal, así que no
se mezclan; uno que esté fuera de tu carpeta personal conserva su ruta
completa. Para el panel o la línea de comandos, cópialos antes en una sola
carpeta con esas rutas; si no, el segundo archivo con un mismo nombre se
queda fuera como ya importado. La [referencia de
importación](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md#ai-tools)
dice desde qué carpeta cuenta cada herramienta.

Las apps de chat (claude.ai, ChatGPT, Gemini) no tienen descarga para su
memoria. Tu IA te da una petición corta para pegar en un chat nuevo de esa
app; tú le devuelves la respuesta y pasa por la misma vista previa. Si no
tienes una IA a mano, elige la app en **Memorias › Importar**: allí puedes
copiar la petición y pegar la respuesta.

## Todas las fuentes {#every-source}

**Compatible**: palaia ya la importa. **Bajo demanda**: aún no hay
importador; se hace cuando la gente lo pide. **Sin salida**: la herramienta
no ofrece ninguna exportación.

| Fuente | Estado | Cómo traerla |
|---|---|---|
| palaia v2 | compatible | La carpeta `.palaia/` de tu instalación v2. |
| basic-memory | compatible | Conecta palaia directamente, o su carpeta de proyecto, por defecto `~/basic-memory`. |
| Datos de MemPalace (su grafo de conocimiento) | compatible | Conecta palaia directamente, o una lista de sus datos, que tu IA hace con las propias herramientas de MemPalace. |
| Cajones de MemPalace | compatible | La carpeta que escribe `mempalace export`. |
| Mem0 | compatible | Conecta palaia directamente con el servicio alojado de Mem0, o una lista que tu IA te ayuda a hacer en tu propio ordenador, así tu clave se queda allí. |
| Zep | compatible | Conecta palaia directamente, o una lista que tu IA te ayuda a hacer en tu propio ordenador con las propias herramientas de Zep, así tu clave se queda allí. |
| Graphiti | compatible | Una lista hecha donde funciona tu app, con las propias funciones de lectura de Graphiti. |
| Supermemory | compatible | Conecta palaia directamente, o una lista que tu IA te ayuda a hacer en tu propio ordenador, así tu clave se queda allí. |
| Memoria LanceDB de OpenClaw (plugin `memory-lancedb`) | compatible | Una lista que tu IA hace con `openclaw ltm list` de OpenClaw en tu ordenador, un archivo por agente. |
| Memoria Honcho de OpenClaw (plugin `openclaw-honcho`) | compatible | Una lista que tu IA te ayuda a hacer en tu propio ordenador, como con Honcho en Hermes. |
| Intenciones permanentes de OpenClaw | compatible | Una lista que tu IA hace desde el Gateway de OpenClaw en marcha en tu ordenador, un archivo por agente; su clave se queda allí. |
| Archivo de agente de Letta (`.af`) | compatible | El archivo `.af` que exporta Letta; entran sus bloques de memoria, no el historial del chat. |
| Proveedor de memoria Honcho de Hermes | compatible | Conecta palaia directamente, o una lista que tu IA te ayuda a hacer en tu propio ordenador, así tu clave se queda allí. |
| Proveedor de memoria Hindsight de Hermes | compatible | Conecta palaia directamente, o una lista hecha con la propia herramienta de línea de comandos de Hindsight. |
| Proveedor de memoria OpenViking de Hermes | compatible | Conecta palaia directamente, o el paquete que escribe `ov export`, de OpenViking. |
| Proveedor de memoria Holographic de Hermes | compatible | Una lista hecha con el propio mapa de memoria de Holographic, donde funciona Hermes. |
| Claude Code | compatible | Sus archivos de memoria e instrucciones en `~/.claude/` y en tus proyectos. |
| OpenAI Codex | compatible | Sus memorias en `~/.codex/`. |
| Gemini CLI | compatible | `GEMINI.md` y sus memorias en `~/.gemini/`. |
| Cline | compatible | El banco de memoria y los archivos de reglas de tu proyecto. |
| Cursor | compatible | Los archivos de reglas de tu proyecto. |
| OpenClaw | compatible | Los archivos de memoria del espacio de trabajo de cada agente, su memory-wiki y sus bibliotecas Knowledge, todo en `~/.openclaw`. |
| Hermes Agent | compatible | Sus archivos de memoria en `~/.hermes/memories/`. |
| Letta | compatible | La carpeta de memoria del agente en `~/.letta/agents/`. |
| Reglas de Windsurf | compatible | Los archivos de reglas, como Markdown normal. |
| claude.ai | compatible | Su respuesta a una petición que te da tu IA, una vez por proyecto. |
| ChatGPT | compatible | Su respuesta a una petición que te da tu IA. |
| App de Gemini | compatible | Su respuesta a una petición que te da tu IA. |
| Memoria de GitHub Copilot | sin salida | — |
| Memorias de Windsurf | sin salida | — |
| Obsidian | compatible | La carpeta de tu biblioteca. |
| Logseq | compatible | La carpeta de tu grafo. |
| Versión DB de Logseq | compatible | Su Markdown Mirror (app de escritorio: Settings, Markdown Mirror), la carpeta `mirror/markdown/` del grafo. |
| Foam | compatible | La carpeta de tu espacio de trabajo. |
| Dendron | compatible | La carpeta de tu espacio de trabajo. |
| Joplin | compatible | Una exportación como Markdown. |
| Joplin JEX | compatible | Un archivo JEX descomprimido en una carpeta, o la exportación RAW de Joplin. |
| Notion | compatible | La exportación de Notion como Markdown & CSV, en una sola importación: el panel, la línea de comandos o una sesión de importación de tu IA. |
| Evernote | compatible | Archivos `.enex` exportados desde la app de escritorio de Evernote. |
| Roam Research | compatible | Conecta palaia directamente, o su exportación JSON. |
| Bear | compatible | Una copia de seguridad de Bear (`.bear2bk`): File, Backup Notes. |
| Apple Notes | compatible | La carpeta que escribe en tu Mac el script de exportación de palaia; tu IA te da el script. |
| Cualquier carpeta de Markdown | compatible | Cualquier carpeta de archivos `.md`. |

Los adjuntos (imágenes, PDF) no se traen; la vista previa nombra cada uno que
se queda fuera. [Para desarrolladores](/developers/) y la [referencia de
importación](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md)
explican exactamente qué conserva y qué pierde cada fuente.
