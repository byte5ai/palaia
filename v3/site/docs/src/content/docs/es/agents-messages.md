---
title: Agentes y mensajes
description: Mira qué sesiones de IA están activas ahora mismo y deja que se pasen trabajo entre ellas a través de tu memoria.
translated_from:
  _frontmatter: "17f8114202"
  _intro: "4eada4495d"
  whos-active-right-now: "bc5a2baf6e"
  letting-sessions-hand-work-to-each-other: "4b2c3be93c"
  what-you-can-do-about-it: "b698fd6ec8"
---

Tu memoria no es solo un lugar donde se guardan cosas: las sesiones de IA
conectadas también pueden verse entre ellas y pasarse trabajo, y tú puedes
mirar, intervenir o cortarlo todo en cualquier momento. Esta página trata las
dos cosas.

## Quién está activo ahora mismo {#whos-active-right-now}

La pestaña **Apps de IA › Sesiones activas** del panel lista cada sesión de
IA que se ha registrado, con las columnas **Sesión**, **Trabajando en** (la
tarea que indicó la sesión), **App**, **Visto por última vez** y **Estado**.
Una sesión que lleva un rato en silencio aparece como **Sin actividad**, en
vez de seguir pareciendo activa para siempre.

<!-- screenshot: AI apps › Live sessions, live directory on the left, message
     flows on the right -->

## Dejar que las sesiones se pasen trabajo {#letting-sessions-hand-work-to-each-other}

Una sesión puede buscar otra sesión activa que encaje con lo que necesita
(«un asistente que ya está trabajando en la nueva versión», en vez de un
nombre que le dijeron de antemano) y enviarle un mensaje corto: una
pregunta, una actualización de estado, un traspaso de trabajo de verdad. El
contenido largo nunca viaja dentro del propio mensaje; el mensaje apunta al
sitio de tu memoria donde ya están los detalles, así la sesión que lo recibe
lee el contenido completo en el único lugar donde se guarda, y no en una
copia que puede quedarse desactualizada.

Una sesión de Claude Code arrancada con el plugin de canal de palaia
(consulta [Telegram](/telegram/#talk-to-a-claude-code-session)) recibe un
mensaje así en cuanto llega, sin tener que mirar, y Claude puede responderlo
ahí mismo.

Ves este tráfico en la misma pestaña Sesiones activas, en **Mensajes**, una
fila por mensaje (remitente, destinatario, asunto), primero el titular y el
texto completo al abrir la fila. Esta vista es solo para quien administra;
las propias sesiones no ven el historial completo de las demás, solo lo que
iba dirigido a ellas.

## Qué puedes hacer {#what-you-can-do-about-it}

Tres controles, siempre disponibles en la misma pantalla:

- **Terminar conversación** (abre antes un mensaje): los mensajes de esa
  conversación que nadie ha leído todavía se borran y no se entregarán. No
  bloquea la conversación: un mensaje enviado en ella después sigue
  llegando.
- **Quitar** una sesión de la lista. Esto solo ordena la lista: si la sesión
  sigue en marcha, vuelve a aparecer la próxima vez que se registre. No
  retira ningún acceso; para eso, revoca la clave de acceso o el inicio de
  sesión de la app en **Apps de IA** (**Revocar el acceso**).
- **Enviar un mensaje** tú mismo, como administrador, a una sesión (su ID de
  la lista) o a todas las sesiones (`*`): el mismo mensaje corto que enviaría
  una sesión, rellenado con un formulario en vez de escrito como comandos.

Estos tres controles están solo en el panel a propósito: son el tipo de
acción que siempre debe pasar por una pantalla para la que hayas tenido que
iniciar sesión, nunca solo por un mensaje de chat. Desde un cliente de chat
compatible también hay una versión de solo lectura de esta misma vista, para
echar un vistazo a lo que pasa sin cambiar al panel; todo lo que cambia algo
tiene que hacerse desde el propio panel.
