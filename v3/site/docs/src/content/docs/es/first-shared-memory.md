---
title: Tu primera memoria compartida
description: "Instala, conecta dos herramientas de IA y mira cómo comparten un mismo dato: todo el sentido de palaia, en un solo recorrido."
translated_from:
  _frontmatter: "f00c3b9b31"
  _intro: "417bc2f9b9"
  1-install-about-five-minutes: "09d334533e"
  2-connect-your-first-ai-tool: "07623c19fa"
  3-connect-a-second-different-ai-tool: "b1f286fe80"
  4-what-just-happened: "5ef374dd8a"
---

Para este momento existe palaia: dos herramientas de IA distintas, ante la
misma pregunta, dan la misma respuesta, porque comparten una sola memoria en
lugar de empezar de cero cada vez. Quince minutos de principio a fin, la
mayor parte esperando descargas.

## 1. Instala (unos cinco minutos) {#1-install-about-five-minutes}

Sigue [Instálalo](/install/) si aún no lo has hecho: un solo comando, y
después la configuración en el navegador crea tu primera memoria. Este
recorrido da por hecho que le pusiste un nombre que reconozcas, como
«trabajo» o «casa».

## 2. Conecta tu primera herramienta de IA {#2-connect-your-first-ai-tool}

Elige una de [Conecta tu IA](/connect/). [Claude Code
CLI](/connect/clients/claude-code-cli/) es una buena primera opción si ya
lo tienes instalado. En el panel, abre **Apps de IA** y haz clic en
**Conectar** junto a Claude Code CLI. El panel muestra un paso cada vez, ya
rellenado con la dirección de tu propio hub:

- **Con el acceso en la nube activado**, Claude Code inicia sesión con tu
  cuenta de palaia. Pega en una terminal las líneas que muestra el panel y
  pulsa Enter. Se abre tu navegador: inicia sesión y haz clic en
  **Permitir**. No hay ninguna clave que copiar.
- **Sin acceso en la nube**, haz clic en **Crear clave de acceso** y luego
  pega en una terminal el comando que muestra el panel. La clave ya va
  dentro, y palaia solo la muestra una vez.

El panel dice «Esperando a Claude Code CLI…» hasta que palaia recibe noticias
suyas, y después **Conectado**. Ahora pregúntale a Claude Code qué encuentra
en tu memoria de palaia. Debería decirte que la conexión funciona y que tu
memoria todavía está vacía: es lo esperado, aún no has guardado nada.

Ahora dale algo que merezca la pena guardar:

> Este proyecto se llama «Fieldnotes». Los mensajes de commit empiezan con
> el número de ticket entre corchetes, como `[FN-42] fix the export bug`.
> Lo decidimos después de que se fusionara un PR sin él y nadie supiera a
> qué versión pertenecía.

Una herramienta bien conectada lo guarda por sí sola, en el mismo turno, sin
que se lo pidas. Si no lo hace, puedes pedírselo directamente: «guarda eso,
por favor».

## 3. Conecta una segunda herramienta de IA, distinta {#3-connect-a-second-different-ai-tool}

Esta es la parte que importa: una memoria que solo usa una herramienta no
es más que las notas de esa herramienta. Elige una herramienta *distinta*
de la misma lista. [Codex](/connect/clients/codex/) es la segunda natural si
la primera fue Claude Code, o usa cualquier otra de la lista. Mismo
procedimiento: haz clic en **Conectar** junto a ella en la página **Apps de
IA** y sigue el paso que muestra el panel (la página de cada herramienta en
[Conecta tu IA](/connect/) tiene los detalles).

Luego pregúntale algo que a ella nunca se le dijo directamente:

> ¿Qué sabes del formato de los mensajes de commit del proyecto Fieldnotes?

Si la conexión ha funcionado, responde correctamente (`[FN-42] fix the
export bug`) aunque *esta* herramienta nunca vio esa conversación. Lo
encontró porque la primera herramienta lo guardó, y las dos apuntaban a la
misma memoria.

## 4. Qué acaba de pasar {#4-what-just-happened}

No se copió nada entre las dos herramientas. Hay una sola memoria; las dos
herramientas leyeron y escribieron en ella directamente, cada una por su
propia conexión, en el momento en que lo necesitaba. Añade mañana una
tercera herramienta y empezará sabiendo ya todo lo que le enseñaron las dos
primeras.

![La página de memorias con la nota Fieldnotes abierta: el texto en el centro y, a la derecha, sus campos, enlaces e historial](./images/first-memory-note.webp)

A partir de aquí:

- [Tu memoria](/memory/) explica qué ocurre de verdad cuando se guarda algo,
  y cómo revisarlo tú mismo.
- [Trae tu memoria actual](/bring-your-memory/) lleva a palaia lo que
  recuerdan tus otras herramientas de IA y apps de notas. Un asistente de IA
  que te configure palaia te lo pregunta una vez al final; cualquier app de
  IA conectada lo inicia cuando dices «trae mi memoria antigua a palaia».
- [Enséñale a consultar y a guardar cosas por sí sola](/connect/) (la
  página de conexión de cada herramienta tiene esta sección) hace que lo
  anterior sea automático, en lugar de algo que tengas que pedir cada vez.
- [Solución de problemas y preguntas frecuentes](/troubleshooting/) explica
  qué comprobar si el paso 2 o el 3 no salió como describe esta página.
