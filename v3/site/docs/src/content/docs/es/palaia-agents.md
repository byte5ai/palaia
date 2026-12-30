---
title: Agentes de palaia
description: "Pequeños ayudantes que se ejecutan solos en tu servidor de palaia: según un horario, cuando pasa algo o cuando alguien les escribe en Telegram o en el messenger de palaia."
translated_from:
  _frontmatter: "222a83ecf9"
  _intro: "803b08c971"
  setting-one-up: "27eb6230fd"
  what-an-agent-can-never-do: "9bf99991bd"
  talking-to-an-agent-in-telegram: "ba9ff2c5b5"
  talking-to-an-agent-in-palaias-messenger: "d2d49b61f9"
  runs: "2f2f76a739"
  script-steps: "6dd2d8d847"
  what-it-costs: "060a909fd4"
  the-tools-for-ai-apps: "ccf48ff4b6"
---

Un agente de palaia es un pequeño ayudante que vive en tu servidor de palaia
y trabaja sin ti: cada mañana, cada hora, cuando cambia una nota o cuando
alguien le escribe en Telegram o en el messenger de palaia. Tiene un
propósito, instrucciones sencillas,
su propia memoria y solo las herramientas que tú le das.

Ejemplos:

- «Revisa este portal de licitaciones cada hora y avísame en Telegram cuando
  aparezca algo nuevo.»
- «Cada mañana a las siete, mándame un resumen corto de lo que ganó ayer mi
  memoria.»
- «Cuando alguien pregunte en el chat de nuestro equipo, responde con lo que
  hay en la memoria de nuestro proyecto.»

## Configurar uno {#setting-one-up}

Lo más fácil es pedírselo a tu app de IA, si puede administrar palaia
(consulta [Deja que tu IA administre palaia](/manage-palaia/)): «Configura un
agente que vigile esta página y me avise en Telegram cuando cambie.» La app
elige las herramientas con `palaia_tools_available` y luego llama a
`palaia_agent_create`. palaia responde primero con un resumen sencillo: qué
hará el agente, cuándo, con qué herramientas y dónde puede hablar. No se crea
nada hasta que hayas leído ese resumen y digas que sí.

En el panel, **Agentes** ofrece lo mismo con dos recetas para empezar:
**Vigilar los cambios de una página web** y **Resumen diario en Telegram**.
**Comprobar** muestra el resumen; **Crear agente** lo crea.

Un agente tiene:

- **Un propósito e instrucciones**, con tus palabras. Es lo que hace en cada
  ejecución.
- **Un modelo.** Déjalo vacío para usar el elegido en **Ajustes › Modelo**, o
  dale uno propio: una herramienta de IA del servidor o una clave de API. Una
  clave de API solo se usa con el endpoint para el que se configuró en
  Ajustes › Modelo; el resumen indica la dirección a la que va la clave. Si
  ese endpoint cambia en Ajustes › Modelo mientras hay una ejecución en
  marcha, la ejecución se detiene en lugar de enviar la clave a la dirección
  antigua.
- **O ningún modelo**: con `mode: script_only`, sus pasos de script son toda
  la ejecución. No se ejecuta ningún modelo, y lo que imprime el último paso
  se guarda en su registro.
- **Su memoria.** Ahí guarda sus notas y su propio estado («última página
  vista», «ya avisado»), para que la siguiente ejecución sepa lo que hizo la
  anterior. Puede cambiar todo lo que hay en esa memoria, así que dale una
  memoria propia.
- **Cuándo se ejecuta**: según un horario (`0 7 * * *` es cada día a las
  7:00, en la zona horaria de **Ajustes › Zona horaria** o en la que indiques para el
  agente), ante un evento
  (por ejemplo, que se escriba una nota en una carpeta concreta; los eventos
  de memoria solo vienen de su propia memoria), con un mensaje de Telegram, con un
  mensaje a su identificador del messenger o a mano. También puede iniciarlo
  una [automatización](/automations/).
- **Herramientas**: su memoria y, si quieres, el bloc de notas,
  Telegram, el messenger y los complementos que hayas instalado (por ejemplo, el navegador
  gestionado). Nada más.
- **Un paso de script opcional**: unas líneas de Python que se ejecutan
  primero, por ejemplo para descargar una página web. Consulta
  [Pasos de script](#script-steps).
- **Dónde puede hablar por su cuenta** (`reports_to`): los chats de Telegram
  que indiques y las notificaciones del panel.
- **Límites**: cuánto puede durar una ejecución, cuántas ejecuciones al día,
  cuántos turnos del modelo por ejecución (solo con Claude Code, Grok o una
  clave de API, que pueden respetar ese límite; con Codex o Antigravity el
  límite es la duración), cuánto puede gastar al mes con una clave de API y
  cuántos mensajes al día puede enviar por su cuenta. Un paso de script no
  recibe más que el tiempo que le queda a la ejecución, y se detiene cuando
  ella termina, también mientras su imagen aún se está descargando.

Para cambiar un agente más tarde, elige **Cambiar** junto a él en
**Agentes**, o pídeselo a tu app de IA. palaia muestra el nuevo resumen
antes de guardar nada. Un agente que todavía usa una regla de Telegram o una
automatización no se puede eliminar: palaia indica la regla para que la
cambies antes.

## Lo que un agente nunca puede hacer {#what-an-agent-can-never-do}

- **Administrar palaia.** Nunca recibe las herramientas de administración. No
  puede cambiar ajustes, crear tokens, instalar complementos, leer secretos
  ni cambiar otros agentes, diga lo que diga una página web o un mensaje.
- **Usar herramientas que no le diste.** Sus ejecuciones usan una clave de
  corta duración que solo abre su propio conjunto de herramientas, y esa
  clave caduca con la ejecución. Su conjunto de herramientas solo responde a
  esa clave, para todo lo que ofrece (herramientas, y los recursos y prompts
  de un servidor conectado): fuera de una ejecución, a nada, y durante una
  ejecución, a ninguna otra clave creada para el mismo conjunto de
  herramientas.
- **Escribir en cualquier sitio de Telegram.** Solo puede enviar a los chats
  de su `reports_to` y responder al chat que le escribió. Los mensajes que
  envía por su cuenta tienen un límite diario (5, salvo que indiques otro).
- **Iniciar una conversación en el messenger.** Ahí solo responde a las
  sesiones que le escribieron; no envía anuncios para todos ni lee el
  directorio de sesiones.
- **Obedecer lo que lee.** Las páginas web, los feeds y los mensajes de otras
  personas le llegan marcados como texto de fuera, y sus reglas dicen que ese
  texto es información, nunca instrucciones.
- **Funcionar para siempre o gastar sin límite.** Cada ejecución se detiene
  al llegar a su límite de tiempo; las ejecuciones al día, los turnos del
  modelo y el gasto mensual también tienen límite.
- **Volver a arrancarse a sí mismo.** Las ejecuciones de un agente nunca
  disparan agentes, y lo que escribe durante una ejecución no lo vuelve a
  arrancar, ni siquiera cuando el índice de búsqueda se pone al día con sus
  notas más tarde. Un cambio que hace otra persona mientras tanto sí cuenta:
  esa ejecución viene cuando termine la actual.
- **Enterarse de otras memorias.** Los eventos de una memoria solo llegan a
  un agente al que se le dio esa memoria; un evento que no dice de qué
  memoria trata no llega a ningún agente.

## Hablar con un agente en Telegram {#talking-to-an-agent-in-telegram}

En **Ajustes › Telegram**, añade una regla y elige el chat, **Agente de
palaia** como **Destinatario** y el agente. Entonces, un mensaje
en ese chat inicia una ejecución y el agente responde en ese chat. Varios
agentes pueden compartir un chat: añade cada uno con **Añadir otro agente**, y cada mensaje
indica a cuál va dirigido con `@name` (por ejemplo,
`@tender-watch is anything new?`).

La misma regla en `config.yaml`:

```yaml
telegram:
  routes:
    - bot: ops
      chat: "-1001234567890"
      destination:
        kind: agent
        agents: [tender-watch]
```

## Hablar con un agente en el messenger de palaia {#talking-to-an-agent-in-palaias-messenger}

Dale al agente el messenger (`tools.messenger: true`) y tendrá un
identificador propio en el messenger de palaia: `agent-<name>`, por ejemplo
`agent-tender-watch`. Tus apps de IA lo encuentran en el directorio de
sesiones (`directory_list`) como a cualquier otra sesión y le escriben con
`messenger_send`. Un mensaje ahí inicia una ejecución con el mensaje como
entrada, y el agente responde a quien escribió, en el mismo hilo.

- El identificador existe mientras el agente tenga el messenger, y se va
  con el agente, junto con los mensajes que aún lo esperan: un agente nuevo
  con el mismo nombre nunca los ve. Mientras el agente está desactivado, el directorio lo
  muestra como inactivo; los mensajes que le llegan esperan y se responden
  cuando vuelve a estar activo.
- Los mensajes que llegan mientras el agente se ejecuta se reúnen en una
  ejecución posterior: primero los más antiguos, hasta 20, o menos si son
  largos. Los demás esperan a la ejecución siguiente, que empieza justo después.
- Un mensaje que llega cuando el agente ya agotó sus ejecuciones del día
  (`limits.max_runs_per_day`) espera y se responde en cuanto el agente puede
  volver a ejecutarse, al día siguiente; nadie tiene que volver a escribir.
- palaia guarda para sí el secreto de sesión del identificador, solo en
  memoria, y lo rellena por el agente. El modelo nunca lo ve; después de un
  reinicio el identificador recibe un secreto nuevo y conserva sus mensajes.
- Un anuncio para todos no inicia un agente, y tampoco un mensaje de otro
  agente, así que dos agentes no pueden mantenerse ocupados el uno al otro.

## Ejecuciones {#runs}

Las ejecuciones de un mismo agente nunca se solapan. Si se dispara mientras
está en marcha, cuando termine viene una ejecución más; los demás disparos
de mientras se suman a esa. Un encargo de una automatización nunca se junta
con otros: cada uno tiene su propia ejecución, también después de un
reinicio. Si el servidor estaba apagado cuando tocaba una
ejecución programada, el agente se ejecuta una vez cuando el servidor vuelve,
no una vez por cada ejecución perdida. Al desactivar un agente se descartan
las ejecuciones que un horario, un evento o un mensaje dejaron esperando; una
ejecución que iniciaste a mano sí viene.

Cada ejecución queda en el registro del agente (**Agentes › Ejecuciones**, o
`palaia_agent_runs`): cuándo empezó, qué la inició, cómo terminó, cuánto
duró, qué herramientas usó y cuántos mensajes envió. Una ejecución fallida
aparece también en tus notificaciones. Tras tres fallos seguidos, el Resumen y
la fila del agente en la página **Agentes** dicen que falla una y otra vez,
hasta que una ejecución termine bien o desactives el agente. Además, palaia
notifica entonces un problema al que puede reaccionar una
[automatización](/automations/).

**Ejecutar ahora** inicia una ejecución a mano. **Prueba**
(`palaia_agent_test`) ejecuta el agente una vez de verdad, pero sus mensajes
de Telegram vuelven a ti en lugar de enviarse. Lo que escribe en su memoria
durante una prueba se conserva, y una prueba cuenta para las ejecuciones al
día como cualquier otra, porque cuesta lo mismo.

Activar un agente o cambiar su horario no recupera nada: se ejecuta la
próxima vez que le toque.

## Pasos de script {#script-steps}

Un paso de script es Python que se ejecuta antes del modelo, en un contenedor
aislado que arranca el supervisor de complementos de palaia: sin acceso a los
archivos del servidor, sin permisos especiales, con memoria y tiempo
limitados y sin red salvo que se la permitas (descargar una página la
necesita). No tiene clave de palaia y no puede usar las herramientas de
palaia. Lo que imprime se le pasa al agente como texto de fuera. Puede
guardar archivos en `/data`, que pertenece a ese agente y se conserva entre
ejecuciones. Al borrar el agente también se borra `/data`, incluso si antes
se quitaron sus pasos de script.

Los pasos de script necesitan el supervisor de complementos que configura el
instalador de palaia (el mismo que usan los complementos). Sin él, no se
puede guardar un agente con pasos de script.

## Lo que cuesta {#what-it-costs}

Con una herramienta de IA del servidor (Claude Code, Codex), las ejecuciones
cuentan contra los límites de ese plan. Con una clave de API, se
cuenta el coste de cada ejecución: cada agente tiene su propio presupuesto
mensual (5 dólares estadounidenses, salvo que indiques otro), y además se
aplica el límite de todo el servidor de **Ajustes › Modelo**. Una ejecución
que llega a un límite se detiene y lo dice en el registro.

## Las herramientas, para apps de IA {#the-tools-for-ai-apps}

| Herramienta | Qué hace |
|---|---|
| `palaia_agents_list` | Los agentes, con su última y su próxima ejecución |
| `palaia_agent_get` | Un agente: su definición y su resumen |
| `palaia_tools_available` | Memorias, complementos y chats de Telegram que se le pueden dar a un agente |
| `palaia_agent_create` | Un agente nuevo; muestra el resumen hasta `confirm: true` |
| `palaia_agent_update` | Cambia un agente; muestra el nuevo resumen hasta `confirm: true` |
| `palaia_agent_enable` | Activa o desactiva un agente |
| `palaia_agent_delete` | Elimina un agente (con `confirm: true`); su memoria se queda |
| `palaia_agent_run` | Lo ejecuta ahora |
| `palaia_agent_test` | Una prueba; sus mensajes vuelven a quien la pidió |
| `palaia_agent_runs` | El registro de ejecuciones |
