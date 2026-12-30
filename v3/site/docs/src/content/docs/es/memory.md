---
title: Tu memoria
description: Qué es realmente una nota, cómo algo que dices se convierte en una y cómo revisarlas tú mismo.
translated_from:
  _frontmatter: "99e5354839"
  _intro: "1807753f9d"
  notes-are-files: "07ffaeb3c6"
  open-them-in-your-own-editor-today: "ae1d4ad927"
  manage-your-notes: "a5a415bca3"
  how-something-you-say-becomes-a-note: "20ebe44cc0"
  when-a-new-note-looks-like-an-old-one: "0d2acaa0d1"
  when-a-note-has-a-known-problem: "429209c557"
  finding-things-again: "ac46b4e61c"
  is-your-ai-tool-actually-using-it: "95e8788bd6"
  more-than-one-memory: "4f074dedfa"
  a-temporary-memory-for-one-task: "9fff55769a"
  starting-from-something-instead-of-nothing: "a450daa089"
---

Todo lo que guarda palaia es un archivo de texto normal en tu equipo: nada
vive solo dentro de una base de datos que necesitarías un programa especial
para leer. Esta página explica qué ocurre de verdad, en el orden en que
ocurre.

## Las notas son archivos {#notes-are-files}

Una nota es un documento breve: un título, un cuerpo, un par de etiquetas y
una carpeta en la que vive. Abre una en cualquier editor de texto y la
reconocerás al instante: se lee como una página de wiki bien cuidada, no
como una fila de una hoja de cálculo. Cada cambio en cada nota queda
registrado, igual que se registra el código fuente, así que puedes ver
exactamente qué cambió y cuándo, y nunca se sobrescribe nada sin avisar.

Las notas pueden apuntar unas a otras (enlaces de «ver también» dentro del
texto), así que las ideas relacionadas siguen conectadas sin necesidad de una
estructura de carpetas que recoja cada relación posible. La página
**Memorias** del panel muestra una nota junto a las pocas notas con las que
está conectada directamente, así puedes seguir un hilo sin perderte en todo
lo demás que se ha guardado.

## Ábrelas hoy mismo en tu propio editor {#open-them-in-your-own-editor-today}

Como una memoria es solo una carpeta de archivos Markdown, puedes abrirla
directamente con una app de notas: Obsidian abre la carpeta como una
biblioteca de trabajo sin exportar, sin convertir y sin plugin, y los
enlaces entre notas se iluminan en su grafo igual que en cualquier otra
biblioteca. Cualquier otro editor de Markdown funciona igual; también un
editor de texto normal, y también `grep`.

Dos cosas que conviene saber si lo haces:

- **Edita con libertad.** palaia vigila la carpeta, así que una nota que
  cambias en Obsidian se recoge y se puede buscar en unos instantes: no
  estás editando una copia.
- **No es una segunda copia de seguridad.** Leer la carpeta desde otra app es
  cómodo, pero no te protege: el mismo fallo de disco se lleva las dos. Para
  eso usa [Copia de seguridad y restauración](/backup-restore/).

La carpeta está donde tu hub guarda sus datos: en las configuraciones
habituales, `vaults/<name>` dentro de ellos (`/data/vaults/<name>` en
Docker). `vaults.yaml`, en la carpeta de datos, enumera cada memoria con su
carpeta.

Para la configuración completa (una copia para leer a través de git cuando
el hub funciona en un equipo aparte, que es lo habitual, o abrir la carpeta
directamente en Obsidian cuando palaia funciona en tu propio equipo),
consulta [Editar en Obsidian](/edit-in-obsidian/).

## Gestiona tus notas {#manage-your-notes}

**Memorias › Explorar** muestra las carpetas de una memoria con
su número de notas y, al lado, las notas de la carpeta que elijas. Haz clic
en una columna para ordenar, o limita la lista por tipo y etiqueta. Marca una
nota, varias seguidas (con la tecla Mayús) o todas, y elige **Mover** o
**Eliminar**. Una nota abierta tiene los mismos dos botones.
Los enlaces de otras notas siguen a una nota movida.

Una nota eliminada desaparece al momento de la memoria y de toda búsqueda. El
panel no puede recuperarla.

**Vaciar memoria**, debajo de las carpetas, elimina de una vez todo lo que
hay en una memoria: las notas, su historial y el índice de búsqueda. Después
la memoria se crea de nuevo con el mismo nombre, y tus apps de IA siguen
conectadas. Escribes el nombre para confirmar. Así repites una importación
desde el principio. Una memoria en una carpeta propia, o que se envía a un
repositorio Git, no se puede vaciar así.

## Cómo algo que dices se convierte en una nota {#how-something-you-say-becomes-a-note}

Cuando una herramienta de IA conectada guarda algo por ti (una decisión,
una corrección, un detalle que merece la pena conservar), no lo escribe
directamente en una nota pulida. Deja un registro breve y estructurado: de
qué trata, por qué merece la pena conservarlo, el contenido en sí y de dónde
viene. Piensa en ello como un montón de apuntes rápidos sin revisar, no como
un documento terminado.

Un proceso en segundo plano lee ese montón y hace una de dos cosas. Usa un
modelo de IA, así que empieza a funcionar cuando eliges uno en **Ajustes ›
Modelo**: una herramienta de IA con sesión iniciada en tu servidor de palaia
con tu propio plan, o una clave de API (consulta
[Herramientas de IA en tu servidor](/ai-tools/)). Hasta entonces, los
apuntes esperan en **Por ordenar**, dentro de Memorias. Cuando funciona:

- **Lo archiva por sí solo** cuando la tarea es sencilla: crear una nota
  nueva o añadir un detalle nuevo a una nota que ya existe. Esto ocurre sin
  preguntarte nada.
- **Propone un cambio en lugar de hacerlo** siempre que la tarea tocaría
  algo que ya existe de forma más amplia: unir dos notas, cambiar el nombre
  de una, retirar una que se ha quedado obsoleta. Nada de eso ocurre nunca
  automáticamente. Ves la propuesta y la apruebas o la rechazas tú mismo: en
  el panel, en **Memorias › Por revisar**, o en la vista de revisión que te
  puede mostrar tu herramienta de IA.

Esta separación es deliberada: añadir algo nuevo tiene poco riesgo y pasa
constantemente, así que sigue siendo automático; cambiar algo que ya existe
puede perder información si sale mal, así que una persona decide en cada
caso.

![Una propuesta pendiente de revisión: palaia sugiere unir dos notas y muestra por qué, con los botones para aprobarla o rechazarla debajo](./images/memory-review.webp)

### Cuando una nota nueva se parece a una antigua {#when-a-new-note-looks-like-an-old-one}

El conocimiento se queda obsoleto sin hacer ruido: una herramienta de IA
guarda «el health check devuelve 404» mientras una nota anterior sigue
diciendo «devuelve 200», y a partir de ahí salen las dos respuestas cada vez
que alguien pregunta. Para detectar ese momento, palaia compara cada nota
nueva con lo que ya hay en tu memoria. Cuando una significa casi lo mismo,
la herramienta de IA recibe un breve aviso junto con la confirmación de
«guardado», con el nombre de la nota existente, para que pueda actualizar
esa nota en lugar de mantener dos versiones una al lado de la otra.

La nota nueva se guarda de todos modos; el aviso es un consejo, no una
barrera. Solo funciona cuando la búsqueda por significado está en marcha
(ver más abajo), y no distingue una actualización de una nota que
simplemente está escrita igual, como dos actas de reuniones semanales: por
eso habla de un *posible* solapamiento. Cuánto parecido cuenta como «casi
lo mismo», o desactivar la comprobación, se configura en `config.yaml` en el
equipo donde funciona palaia:

```yaml
nudges:
  similar_note_check: true
  similar_note_threshold: 0.7   # 0.5-1.0; higher = fewer, surer warnings
```

### Cuando una nota tiene un problema conocido {#when-a-note-has-a-known-problem}

Algunos problemas de una nota no se ven en su texto. Un enlace puede seguir
usando el nombre antiguo de una nota que se renombró después, dos notas
pueden reclamar la misma dirección, o un archivo guardado con una
codificación de texto antigua no se puede editar a través de palaia. El hub
revisa tu memoria en busca de estos problemas una vez cada vez que arranca.
Cuando después una herramienta de IA lee una de esas notas, recibe un aviso
de una línea con lo que hay que hacer: arreglar el enlace (y en qué línea),
o poner el cambio en una nota nueva en lugar de editarla.

Antes de mostrar el aviso, palaia lo comprueba con tu memoria tal como está
ahora (un enlace que alguien ya arregló, o una dirección duplicada que ya se
resolvió, no se menciona), y en cuanto una nota cambia, palaia olvida lo que
sabía de ella. Los problemas que surgen después de arrancar el hub aparecen
tras el siguiente reinicio. Para la comprobación completa, ejecuta
`palaia doctor` (consulta [Solución de problemas](/troubleshooting/)).

## Volver a encontrar las cosas {#finding-things-again}

La barra de búsqueda del panel busca tanto las palabras que escribes como
notas que significan más o menos lo mismo aunque estén escritas de otra
forma: así, «proceso de despliegue» puede sacar una nota titulada «lista de
comprobación de versiones» si es la que de verdad responde a la pregunta. Es
la misma búsqueda que usa una herramienta de IA cuando consulta tu memoria
antes de responder algo por ti; en
[Tu primera memoria compartida](/first-shared-memory/) ves cómo se ve eso
desde el lado de la IA.

Encontrar notas por su significado necesita un modelo pequeño (unos 90 MB).
palaia lo descarga una vez, la primera vez que lo necesita, en su propia
carpeta de datos (`/data/models` en la instalación con Docker), y lo carga
desde allí después de cada reinicio. Mientras el modelo no está, por ejemplo
si el equipo no tiene internet, la búsqueda encuentra las notas solo por
sus palabras y lo indica.

Basta con el principio de una palabra, y una nota que no contiene ninguna de
tus palabras aparece en la lista marcada como **Contenido parecido**. Mientras
palaia rehace su búsqueda después de una actualización, encuentra las notas
solo por sus palabras.

Para buscar en todas las memorias a la vez, pulsa Ctrl+K (⌘K en un Mac) o `/`
en cualquier parte del panel, o usa el campo de búsqueda de la parte
superior de la barra lateral. Escribe unas letras y elige una nota: se abre
en su memoria. El mismo campo te lleva a cualquier página del panel.

Cuando una herramienta de IA consulta algo y varias notas responden más o
menos igual de bien, aparecen primero las que tus herramientas consultan una
y otra vez, y una nota que nadie ha pedido en meses va cediendo poco a poco
ese puesto. Para esto no se borra ni se mueve nada: solo cambia un poco el
orden de los resultados parecidos, nunca si una nota se puede encontrar o
no.

## ¿Tu herramienta de IA la usa de verdad? {#is-your-ai-tool-actually-using-it}

La página **Apps de IA** del panel muestra, para cada app de IA, cuántas
veces consultó algo y cuántas veces guardó algo en los últimos siete días.
También indica cuántas de sus sesiones guardaron antes de consultar nada,
que es la señal de una herramienta que escribe sin leer lo que ya hay. Solo
se guardan los recuentos, nunca lo que se buscó o se guardó, y se mantienen
aunque el hub se reinicie.

Una herramienta de IA que no está segura de poder llegar a tu memoria puede
preguntárselo directamente al hub: cada conexión tiene una comprobación de
estado que enumera las memorias que puede leer y escribir.

## Más de una memoria {#more-than-one-memory}

Puedes tener memorias separadas (trabajo y personal es la división más
común) y decidir para cada herramienta de IA, o para cada conexión, cuál
puede ver. Siguen separadas de verdad: nada pasa de una a otra por sí solo.
[Conjuntos de herramientas y acceso](/access/) explica cómo se configura.

## Una memoria temporal para una tarea {#a-temporary-memory-for-one-task}

Algunos trabajos necesitan mucha lectura que solo sirve durante un tiempo:
la investigación para un viaje, las fuentes de un informe, el contexto de
una migración. Meter todo eso en tu memoria de cada día enterraría lo que de
verdad quieres conservar. En su lugar, dale a la tarea una memoria propia,
una temporal:

1. **Créala**, si quieres con una fecha de fin. Tus herramientas de IA la ven
   como una memoria aparte con su propio nombre, así que sus búsquedas en
   ella se quedan en la tarea y nunca se mezclan con tus notas de cada día.
2. **Trabaja en ella.** Pide a tu herramienta de IA que reúna allí las
   fuentes y notas de la tarea, y que responda a partir de ella.
3. **Conserva lo importante.** Cuando termines la tarea, elige las pocas
   notas que merecen la pena y cópialas a tu memoria de cada día. Llegan con
   sus títulos, etiquetas y enlaces intactos; si ya existe allí una nota con
   el mismo nombre, no se copia nada y se te indica cuál choca.
4. **Ciérrala.** Al cerrarla, la memoria temporal deja de estar disponible
   para todas las herramientas de IA y su carpeta pasa a un archivo junto a
   los datos de tu hub. No se borra nada: aún puedes abrir la carpeta
   archivada, o borrarla tú cuando estés seguro.

Cuando pasa la fecha de fin no ocurre nada por sí solo: la memoria sigue
funcionando, y la comprobación de estado del hub la muestra como vencida
hasta que la cierres. Solo una memoria temporal se puede cerrar así; tus
memorias de cada día nunca se retiran de esta forma.

Todo ocurre en la página **Memorias** del panel:

- **Crea una** con **Nueva memoria temporal**, junto al selector de memoria:
  un nombre (pasa a formar parte de los nombres de herramienta que ven tus
  herramientas de IA), para qué es y en cuántos días vence.
- **Elígela** en el selector de memoria. Un aviso encima de sus notas indica
  cuándo vence, o que ya ha vencido.
- **Conservar notas…** enumera sus notas: marca las que merecen la pena,
  elige la memoria de cada día a la que copiarlas y cópialas.
- **Cerrar…** te pide que escribas el nombre de la memoria y después la
  cierra.

## Empezar con algo en lugar de con nada {#starting-from-something-instead-of-nothing}

Si vienes de una configuración existente en lugar de empezar de cero,
palaia puede traer lo que tienes: tus notas antiguas de palaia, tus notas de
basic-memory, los archivos de memoria y de reglas de Claude Code, Codex,
Gemini CLI, Cline, Cursor, Windsurf, OpenClaw, Hermes Agent, Letta y
MemPalace, lo que claude.ai, ChatGPT y Gemini recuerdan de ti, lo que
guardan los servicios de memoria Mem0, Zep, Graphiti, Supermemory, Honcho,
Hindsight, OpenViking y Holographic, las notas de Obsidian, Logseq, Foam,
Dendron, Joplin, Notion, Evernote, Roam Research, Bear y Apple Notes, o
cualquier carpeta de archivos Markdown, con sus títulos, etiquetas, enlaces
entre notas y fechas originales. Lo más fácil es pedirle a cualquier IA
conectada que «traiga mi memoria antigua a palaia»: te pregunta dónde está
tu memoria, te muestra lo que crearía y lo que no puede llevarse, y solo
importa cuando das el visto bueno. En la herramienta antigua no cambia nada.
[Trae tu memoria actual](/bring-your-memory/) enumera cada origen con su
estado y las tres formas de hacerlo: tu herramienta de IA, el panel
(**Memorias › Importar**, con un zip de la carpeta o el archivo exportado), o
la línea de comandos en el equipo donde funciona tu hub
(`palaia import auto <folder> --vault <memory folder> --dry-run` para
obtener solo el informe, sin `--dry-run` para importar).
[Para desarrolladores](/developers/) tiene los detalles técnicos del
formato de archivo, para quien quiera trabajar con él directamente desde
scripts.

Hay un límite que se aplica a cada nota, importada o escrita: el bloque de
campos del principio de una nota puede tener como máximo 256 KB y no estar
anidado demasiado hondo; si no, palaia no podría volver a leer la nota. Una
importación informa de ese archivo como dañado y lo deja fuera, y una nota
que una herramienta de IA guarda o edita así se rechaza con una indicación
de qué arreglar, de modo que la nota se queda como estaba.
