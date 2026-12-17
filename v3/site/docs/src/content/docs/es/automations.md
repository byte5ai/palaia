---
title: Automatizaciones
description: "Cuando pase esto, haz aquello: pequeñas reglas que reaccionan a lo que ocurre en tu memoria, sin tener que escribir nada."
---

Una automatización es una regla sencilla del tipo «cuando pase esto, haz
aquello», que se configura con un formulario en el panel: nada de esto exige
escribir código.

## La forma de una regla {#the-shape-of-a-rule}

Todas las automatizaciones tienen las mismas tres partes:

1. **Cuando**: algo que ha pasado: se crea, cambia o captura una nota, palaia
   necesita tu revisión, palaia termina de ordenar notas, se encuentra un
   problema, una app de IA se conecta por primera vez, o cualquier cosa.
2. **Solo cuando**: una condición opcional que acota la regla, para que solo
   se dispare en los casos que de verdad te importan. Comprueba lo que pasó,
   de dónde vino, la memoria en la que pasó o un detalle del evento: «solo
   para la memoria `work`», por ejemplo.
3. **Entonces**: una de tres acciones: **Enviarme una notificación** (se
   muestra en el panel), **Guardar una nota en una memoria** o **Guardar un
   valor en el bloc de notas**. Para enviar algo a otro sistema fuera de
   palaia, usa en su lugar un [webhook](#webhooks).

<!-- screenshot: the automations editor, three cards (when / if / then)
     stacked in a rule -->

## Algunas para empezar {#a-few-to-start-from}

Cuando la lista está vacía, la pantalla de automatizaciones ofrece unas
cuantas reglas ya hechas; por ejemplo, «Avisarme cuando palaia necesite una
revisión». Al elegir una, el editor se rellena con ella ya construida; no se
ejecuta nada hasta que la revises y la guardes tú.

## Probar una regla antes de activarla {#trying-a-rule-before-its-live}

Cada regla tiene un botón **Probar** que la ejecuta una vez, en ese momento.
La prueba no envía datos de un evento real: por eso, una regla con una
condición suele mostrar que su condición no se cumplió, y no hace nada. Una
regla sin condición sí ejecuta su acción de verdad (envía la notificación,
guarda la nota o pone el valor), así que comprueba qué hace la parte
«Entonces» antes de probarla. Cada vez que se dispara una regla, de verdad o
como prueba, queda registrada con el resultado, así puedes ver de un vistazo
si una regla que configuraste hace tiempo sigue haciendo algo.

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
| `client.connected` | una app de IA se conecta por primera vez |

La lista completa, con lo que lleva cada evento, está en la
[referencia de eventos](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
