---
title: Automatizaciones
description: "Cuando pase esto, haz aquello: pequeñas reglas que reaccionan a lo que ocurre en tu memoria, sin tener que escribir nada."
translated_from:
  _frontmatter: "174011e1b9"
  _intro: "3d90bd74b6"
  the-shape-of-a-rule: "839a186376"
  a-few-to-start-from: "73219c70f0"
  trying-a-rule-before-its-live: "9676467ed0"
  agent-targets: "d0ba6f44e7"
  webhooks: "da8af098ad"
---

Una automatización es una regla sencilla del tipo «cuando pase esto, haz
aquello», que se configura con un formulario en el panel: nada de esto exige
escribir código.

## La forma de una regla {#the-shape-of-a-rule}

Todas las automatizaciones tienen las mismas tres partes:

1. **Cuando**: algo que ha pasado: se crea, cambia o captura una nota, palaia
   necesita tu revisión, palaia termina de ordenar notas, se encuentra un
   problema, una app de IA se conecta por primera vez desde que
   arrancó palaia, o cualquier cosa.
2. **Solo cuando**: una condición opcional que acota la regla, para que solo
   se dispare en los casos que de verdad te importan. Comprueba lo que pasó,
   de dónde vino, la memoria en la que pasó o un detalle del evento: «solo
   para la memoria `work`», por ejemplo.
3. **Entonces**: lo que pasa. **Enviarme una notificación** (se muestra
   en el panel), **Guardar una nota en la bandeja de entrada de una
   memoria** (con las notas nuevas que palaia tiene que ordenar),
   **Guardar un valor en el bloc de notas**, **Iniciar uno de mis
   agentes de palaia**, **Enviar un mensaje por el mensajero de palaia** (a
   una sesión de IA, también a una sesión de Claude Code) o **Pasarlo a un
   agente externo (destino de agente)**; mira
   [Destinos de agentes](#agent-targets). Para enviar cada evento a otro
   sistema, usa un [webhook](#webhooks).

Lo que palaia hace por sí mismo para una regla ocurre una vez por evento.
Si palaia se detiene justo en medio, termina la regla después del reinicio,
sin un segundo mensaje, notificación, nota o ejecución de un agente.

Las reglas no dan vueltas en círculo. Una nota que guarda una regla no
inicia ninguna otra regla, y una regla nunca inicia un agente de palaia por
algo que hizo ese mismo agente. Las notas que guardan las reglas y los
agentes, palaia las ordena en su siguiente pasada normal, por lo general en
menos de 15 minutos.

![El formulario de una automatización nueva: el nombre, cuándo se inicia (se encuentra un problema), una condición opcional y qué hace (enviar una notificación)](./images/automations-editor.webp)

## Algunas para empezar {#a-few-to-start-from}

Cuando la lista está vacía, la pantalla de automatizaciones ofrece unas
cuantas reglas ya hechas; por ejemplo, «Avisarme cuando palaia necesite una
revisión». Al elegir una, el editor se rellena con ella ya construida; no se
ejecuta nada hasta que la revises y la guardes tú.

## Probar una regla antes de activarla {#trying-a-rule-before-its-live}

Cada regla tiene un botón **Probar** que la ejecuta una vez, en ese momento.
La prueba no envía datos de un evento real: por eso, una regla con una
condición suele mostrar **Condición no cumplida** y no hace nada. Una
regla sin condición sí ejecuta su acción de verdad (envía la notificación,
guarda la nota o pone el valor), así que comprueba qué hace la parte
«Entonces» antes de probarla. Cada vez que se dispara una regla, de verdad o
como prueba, queda registrada con el resultado, así puedes ver de un vistazo
si una regla que configuraste hace tiempo sigue haciendo algo.

Cuando una regla falla, la lista la marca con **Falla** e indica el motivo,
y palaia te envía una notificación. No la repite con cada fallo posterior.
La marca desaparece en cuanto la regla vuelve a funcionar. Los
[webhooks](#webhooks) lo muestran igual.

## Destinos de agentes {#agent-targets}

Un destino de agente es un agente o servicio externo al que palaia puede
pasar trabajo. Lo configuras una vez en **Automatizaciones › Destinos de
agentes** con **Añadir destino de agente** y luego lo eliges en el
*Entonces* de una automatización o en una
[regla de Telegram](/telegram/#decide-where-messages-go). Hay cuatro tipos:

- **Rutina de Claude**: una rutina guardada de Claude Code que palaia inicia
  con su disparador de API. Cada llamada inicia una sesión nueva, y el
  prompt guardado de la rutina tiene que decir qué hacer con el texto que
  envía palaia.
- **Claude Managed Agent**: un agente que alojas con Claude Managed Agents.
  palaia mantiene una sesión por automatización o por chat de Telegram, y
  la respuesta del agente vuelve al chat de Telegram.
- **Agente de espacio de trabajo de ChatGPT**: un agente de espacio de
  trabajo de ChatGPT (Business o Enterprise) que palaia inicia con su canal
  de API.
- **Servicio web**: cualquier servicio que acepte una petición web, como tu
  propio servidor, Zapier o n8n.

Los tokens y las claves van directos al almacén de secretos de palaia;
palaia no vuelve a mostrarlos. Lo que palaia pasa va marcado como contenido
de fuera, para que el agente lo trate como información y no como
instrucciones tuyas. Como un destino decide a dónde va una clave guardada,
añadir o cambiar uno necesita el inicio de sesión del panel (Ajustes ›
Acceso e inicio de sesión).

Cada destino y cada automatización tienen un límite de llamadas por hora
(20 si no lo cambias). Si una llamada falla, palaia solo lo reintenta donde
eso no puede iniciar el agente dos veces: una rutina de Claude, o un
mensaje a un Managed Agent, que quizá ya llegó no se vuelve a enviar. Si
palaia se detiene en medio de una llamada así de una automatización, el
registro de la automatización muestra la entrega como **Incierto**, y palaia
tampoco la vuelve a enviar después del reinicio.
**Probar** envía un mensaje de prueba corto como una llamada real. Los
detalles de cada tipo están en la
[referencia de destinos de agentes](https://github.com/byte5ai/palaia/blob/main/v3/docs/targets.md).

## Webhooks {#webhooks}

Para que palaia avise a otro sistema de lo que pasa, abre
**Automatizaciones › Webhooks** y elige **Añadir dirección**:

- **Dirección**: la dirección `https://` (o `http://`) completa de tu
  servidor que debe recibir los eventos.
- **Eventos**: opcional. Déjalo vacío para todos los eventos, o escribe los
  que quieras separados por comas, por ejemplo
  `memory.entry.created, doctor.finding`.

Cuando añades la dirección, palaia muestra su **clave de firma** una sola
vez. Cópiala en ese momento: palaia no puede volver a mostrarla. Para cada
evento que coincide, palaia envía una solicitud `POST` con el evento como
JSON, firmada con esa clave:

| Cabecera | Qué contiene |
|---|---|
| `X-Palaia-Signature` | `sha256=` y el HMAC-SHA256 del cuerpo de la solicitud tal cual, con la clave de firma como clave |
| `X-Palaia-Event` | el nombre del evento, por ejemplo `memory.entry.created` |
| `X-Palaia-Event-Id` | el ID del evento, el mismo en cada reintento, así puedes saltarte uno que ya procesaste |
| `X-Palaia-Delivery-Attempt` | `1` en el primer intento, y sube en cada reintento |

Tu servidor debe comprobar la firma y responder con un estado `2xx`. Si no
responde o responde con un error, palaia lo vuelve a intentar unas cuantas
veces con pausas cada vez más largas, hasta cinco intentos en total. Cada
dirección tiene un interruptor para pausarla, y puedes eliminarla.

Algunos de los eventos que puedes elegir, para una automatización o un
webhook:

| Evento | Cuándo pasa |
|---|---|
| `memory.entry.created` | se crea una nota |
| `memory.entry.updated` | se cambia una nota |
| `memory.entry.deleted` | se borra una nota |
| `inbox.captured` | se captura una nota |
| `curator.capture.needs_review` | palaia necesita tu revisión |
| `curator.run.finished` | palaia termina de ordenar notas |
| `consolidation.run.finished` | palaia termina de ordenar una memoria |
| `doctor.finding` | se encuentra un problema |
| `client.connected` | una app de IA se conecta por primera vez desde que arrancó palaia |

La lista completa, con lo que lleva cada evento, está en la
[referencia de eventos](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
