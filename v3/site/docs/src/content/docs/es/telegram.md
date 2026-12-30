---
title: Telegram
description: Habla con tus herramientas de IA a través de tus propios bots de Telegram; el hub decide a dónde va cada mensaje y quién puede responder.
translated_from:
  _frontmatter: "2bd0f2f21a"
  _intro: "71f71222b1"
  what-happens-to-a-message: "2d063e1c2a"
  set-up-a-bot: "acc1d1d922"
  decide-where-messages-go: "d84cc5a2ba"
  let-an-ai-tool-answer: "ae2d870948"
  keep-an-eye-on-it: "077f549091"
  talk-to-a-claude-code-session: "3aeb0644f4"
---

palaia puede administrar tus bots de Telegram. Un mensaje que alguien envía a
uno de ellos llega al sitio correcto de tu hub, y tus herramientas de IA
pueden responder a través del bot, pero solo en los chats que hayas
permitido. Todo se configura en el panel, en **Ajustes › Telegram**; para
esto nunca tienes que editar un archivo ni reiniciar palaia.

## Qué pasa con un mensaje {#what-happens-to-a-message}

Los mensajes de cada bot se ordenan según **el chat del que vienen**. Para
cada chat (o para «todos los chats de este bot») eliges a dónde van sus
mensajes:

- **a una sesión de agente**, como un mensaje que recoge la próxima vez que
  mira,
- **a una de tus memorias**, como una nota por archivar,
- **como un evento**, que puede iniciar una de tus
  [automatizaciones](/automations/),
- **a un [agente de palaia](/palaia-agents/)**, que se ejecuta y responde en
  ese chat,
- **a una sesión de Claude Code** que esté en marcha en ese momento, que
  puede responder en el mismo chat (consulta más abajo),
- **a un [destino de agente](/automations/#agent-targets)**, un agente
  externo como una rutina de Claude, un Claude Managed Agent, un agente de
  espacio de trabajo de ChatGPT o un servicio web. La respuesta de un
  Claude Managed Agent vuelve al chat como respuesta al mensaje; los demás
  pueden responder con las herramientas de Telegram de palaia. Cada una de
  estas reglas tiene su propio límite de llamadas por hora.

Un mensaje de un chat sin regla no se entrega a ninguna parte. Aparece en
*Mensajes recientes* como «Ninguna regla coincidió», junto con las claves de
chat que podría usar una regla.

Tus herramientas de IA **no** pueden leer tus chats de Telegram. Los mensajes
solo les llegan por el camino que tú hayas configurado.

## Configurar un bot {#set-up-a-bot}

1. **Crea el bot.** En Telegram, habla con
   [@BotFather](https://t.me/botfather), crea un bot y copia el token que te
   da.
2. **Añádelo en el panel.** Abre **Ajustes › Telegram**, elige **Añadir un bot**, ponle
   un nombre corto (por ejemplo `support`) y pega el token. El token se
   guarda cifrado en tu hub y nunca se vuelve a mostrar.
   En **Cómo llegan los mensajes a palaia**, elige:
   - **palaia los recoge**: palaia pide a Telegram los mensajes nuevos. Esto
     funciona detrás de un cortafuegos y en modo Privado, y es la opción
     sencilla.
   - **Telegram los envía**: Telegram entrega cada mensaje a la dirección
     pública de palaia, así que necesita el modo Nube o Público (consulta
     [Conjuntos de herramientas y acceso](/access/)). Escribe un **Secreto de entrega**, un
     valor aleatorio que elijas tú. Después apunta tú mismo el bot a palaia
     con la llamada `setWebhook` de Telegram: la dirección es la dirección
     pública de tu palaia seguida de `/telegram/webhook/` y el nombre del
     bot, y `secret_token` es ese mismo secreto de entrega. palaia rechaza
     los mensajes que no lo llevan.
3. **Comprueba la conexión.** **Comprobar conexión** pregunta a Telegram si el
   token funciona y muestra el `@username` del bot, o por qué Telegram lo
   rechazó.
4. **Deja que vea el chat.** En un grupo, un bot solo ve los mensajes que lo
   mencionan, salvo que desactives **Group Privacy** en BotFather
   (`/setprivacy`). En un canal, añade el bot como administrador.

## Decidir a dónde van los mensajes {#decide-where-messages-go}

Envía un mensaje al chat. En *Mensajes recientes* aparece como «Ninguna regla
coincidió», con el id del chat. Haz clic en el id, elige a dónde deben ir los
mensajes de ese chat y guarda. El siguiente mensaje sigue la regla.

Los ids de grupos y canales empiezan por un signo menos (`-1001234567890`); es
normal. Una regla para un chat concreto siempre gana a una regla para «todos
los chats».

**Solo algunas personas.** Una regla también puede indicar las personas que
acepta, en **Avanzado › Solo estas personas**, por su id de usuario de Telegram (un
número). Los mensajes de cualquier otra persona de ese chat no se entregan;
*Mensajes recientes* muestra su id, así que puedes añadirla si sus mensajes
deben pasar. Deja el campo vacío para aceptar a todos los del chat.

Una regla pertenece al chat mismo, no a su `@nombre` público: palaia guarda
el número del chat, así que nadie recibe tus mensajes por quedarse con el
nombre.

**El messenger de una app de IA.** Elige una app de IA o un proyecto, y
palaia entrega cada mensaje a la sesión que esté abierta ahí en ese momento.
Si hay varias abiertas, toma la última que se usó. Si no hay ninguna, el
mensaje no se entrega y tampoco se guarda para más tarde.

## Dejar que responda una herramienta de IA {#let-an-ai-tool-answer}

El envío está **desactivado por defecto**. En *Quién puede enviar*, haz clic
en **Dejar que un conjunto de herramientas envíe** y elige qué
[conjunto de herramientas](/access/#tool-sets) puede enviar por qué bot a qué
chats. En **Ajustes › Avanzado › Conjuntos de herramientas**, ese mismo
conjunto de herramientas también necesita activado **Incluir las
herramientas de Telegram**. Así, una herramienta de IA con ese conjunto de
herramientas puede enviar mensajes, responder y editar o borrar los suyos
propios exactamente en esos chats, y en ningún otro.

## Vigílalo {#keep-an-eye-on-it}

Ajustes › Telegram muestra el estado de cada bot (conectado, con errores y el
último error, desactivado o sin token), cuándo recibió el último mensaje y
los últimos 50 mensajes de todos los bots: a dónde fue cada uno o por qué no
se entregó. Nunca guarda ni muestra el texto de un mensaje, y la lista
empieza de cero cuando el hub se reinicia.

Cuando un mensaje no llega a nadie, por ejemplo porque el agente está
desactivado o el agente externo lo rechaza, la entrada indica el motivo. Si
debía responder un agente, el bot también lo dice en el chat.

## Hablar con una sesión de Claude Code {#talk-to-a-claude-code-session}

Puedes escribir desde Telegram a una sesión de Claude Code de tu ordenador, y
responde en el mismo chat. Esto usa los *channels* de Claude Code, que
Anthropic todavía llama una versión preliminar de investigación.

1. **Dirige el chat.** En la página de Telegram, dale una regla al chat y
   elige **Sesión de Claude Code**. Una sesión que ya está escuchando aparece
   en la lista. Si no, elige el conjunto de herramientas
   cuya sesión recibe los mensajes, y deja el nombre de canal `claude-code`
   o dale a cada ordenador su propio nombre (por ejemplo `laptop`). Solo los
   recibe una sesión conectada con una clave de acceso para ese conjunto de
   herramientas.
2. **Deja que el conjunto de herramientas responda allí.** En *Quién puede
   enviar*, permite que el conjunto de herramientas que usa la sesión envíe a
   ese chat. Una sesión solo recibe mensajes de chats a los que puede
   responder.
3. **Configura el plugin.** Crea una clave de acceso para ese conjunto de
   herramientas y guarda estas líneas en `~/.claude/channels/palaia/.env` en
   tu ordenador:

   ```text
   PALAIA_HUB_URL=https://your-palaia/mcp/default/
   PALAIA_TOKEN=your access key
   PALAIA_CHANNEL=claude-code
   ```

   Si en vez de eso defines `PALAIA_HUB_URL` en el entorno, pon también ahí
   la clave: entonces el plugin ignora la dirección y la clave del archivo.

4. **Instálalo y arranca Claude Code con él.** El plugin necesita Node.js 18
   o posterior:

   ```bash
   claude plugin marketplace add byte5ai/palaia
   claude plugin install palaia-channel@palaia
   claude --dangerously-load-development-channels plugin:palaia-channel@palaia
   ```

   Claude Code pregunta una vez si debe cargar el canal. Solo funciona en una
   sesión interactiva normal, no con `claude -p`.

Mientras la sesión está en marcha, la regla de la página de Telegram dice qué
ordenador está escuchando. Una segunda sesión del mismo conjunto de
herramientas con el mismo nombre de canal no le quita los mensajes: espera, y
toma el relevo cuando termina la primera sesión, o enseguida si le pides a
Claude en esa sesión que tome el relevo. Una sesión de Claude Code arrancada
sin la opción del canal sigue ofreciendo las herramientas del plugin, pero no
escucha.

**Aprueba desde Telegram el uso de herramientas.** Si la regla indica sus
personas (*Solo estas personas*, arriba), la sesión también les envía sus
peticiones de aprobación: cuando Claude quiere usar una herramienta que
necesita tu sí, la pregunta llega al chat y respondes `yes` o `no` con el
código corto que muestra. La terminal también sigue preguntando; cuenta la
primera respuesta. Las respuestas de cualquiera que no esté en la lista se
ignoran, y una respuesta cuenta solo una vez y solo para una pregunta que
sigue abierta. Pon solo a personas a las que dejarías usar tu teclado. Cambiar
quién está en esta lista requiere iniciar sesión en el panel: solo puedes
hacerlo tú, con la sesión iniciada, o una app a la que hayas permitido
[administrar palaia](/manage-palaia/).

**Mensajes de otros agentes.** Otras sesiones de IA conectadas a palaia
también pueden enviar [mensajes](/agents-messages/) a esta sesión. Si el
conjunto de herramientas tiene el messenger activado, aparecen en la sesión
de Claude Code en cuanto llegan, y Claude puede responderlos en la misma
conversación. Quien los envió ve un mensaje como leído solo cuando Claude lo
ha respondido o marcado como leído; hasta entonces figura como entregado.

Conviene saber:

- **Los mensajes no se guardan.** Si ninguna sesión está escuchando, el
  mensaje no se entrega, y *Mensajes recientes* lo indica.
- **Las aprobaciones necesitan personas indicadas.** Con una regla abierta a
  todos los del chat, la sesión sigue pidiendo las aprobaciones solo en la
  terminal.
- **Cualquiera del chat puede darle instrucciones a la sesión.** Dirige solo
  chats en los que confíes en cada miembro como confiarías en alguien
  sentado a tu teclado.
