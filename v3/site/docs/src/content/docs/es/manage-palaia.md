---
title: Deja que tu IA administre palaia
description: Permite que una app de IA cambie los ajustes de palaia e inicie sus acciones (instalar una actualización, hacer una copia de seguridad, conectar una herramienta) pidiéndoselo con palabras sencillas.
translated_from:
  _frontmatter: "efa4438dc7"
  _intro: "c33f3a1878"
  what-an-allowed-app-can-do: "dc4eb3b73b"
  only-you-in-the-dashboard: "6a3d150b4e"
  it-says-what-happens-before-it-happens: "eba15001f8"
  allow-an-app: "91a1924814"
  see-what-it-did: "e75c4d2650"
  take-it-back: "b2316ed4ad"
  things-to-know: "8f36bd09c7"
---

palaia conecta tus apps de IA con tu memoria y tus herramientas. También
puede dejar que una de esas apps administre el propio palaia: le dices a
Claude «instala la actualización de palaia» o «cambia palaia a versiones de
prueba», y lo hace, por la misma conexión que ya usa.

Esto está desactivado para todas las apps hasta que lo actives para una.

## Lo que puede hacer una app con permiso {#what-an-allowed-app-can-do}

Casi todo lo que el panel puede cambiar o iniciar (lo que queda en tus manos
se lista [más abajo](#only-you-in-the-dashboard)):

- **Estado y actualizaciones**: cómo está palaia, buscar una actualización,
  instalarla, elegir entre solo versiones publicadas o también versiones de
  prueba. La instalación funciona donde el panel tiene el botón **Actualizar
  ahora**. Donde no lo tiene, la app te da en su lugar el único comando que
  instala la actualización, el mismo que muestra Ajustes › Actualizaciones
  (consulta [Más adelante: actualizar](/install/#later-updating)).
- **Ajustes**: leer y cambiar todos los ajustes de **Ajustes › Acceso e
  inicio de sesión**, **Ajustes › Ruta de red** y **Ajustes ›
  Actualizaciones**, y reiniciar palaia.
- **Copias de seguridad**: listar los destinos de copia de seguridad, hacer
  una ahora y configurar, ejecutar o detener **Copiar notas a Git** para una
  memoria.
- **Memorias**: crear una, cerrar una temporal, copiar notas a una
  permanente, decidir sobre propuestas de revisión, importar notas,
  configurar, ejecutar y deshacer el orden.
- **Conexiones**: listar las apps conectadas, crear una clave de acceso,
  revocar una, y conceder o retirar este mismo permiso a otra app.
- **Complementos y herramientas**: instalar, actualizar, cambiar los
  ajustes, activar o desactivar y quitar complementos, cambiar conjuntos de
  herramientas, conectar servidores externos, guardar secretos, borrar los
  datos que conservó un complemento quitado.
- **Herramientas de IA y modelo**: instalar una herramienta de IA en tu
  servidor, iniciar sesión en ella con tu cuenta (la app te da el enlace y el
  código), cerrar su sesión y elegir qué modelo ordena tus memorias. Consulta
  [Herramientas de IA en tu servidor](/ai-tools/).
- **Agentes y reglas de agentes**: crear [agentes de
  palaia](/palaia-agents/) y ejecutarlos, y cambiar las
  [reglas](/agent-rules/) que reciben tus agentes de programación.
- **Mensajes, Telegram, automatizaciones y webhooks**: lo mismo que sus
  páginas del panel.

Lo que el panel no puede hacer, una app tampoco: no hay forma de llegar a la
línea de comandos del servidor a través de palaia. Una copia de seguridad se
restaura en el servidor, como se describe en
[Copia de seguridad y restauración](/backup-restore/).

## Solo tú, en el panel {#only-you-in-the-dashboard}

Hay cosas que ninguna app puede hacer, ni siquiera una que tenga permiso para
administrar palaia. Las haces tú en el panel:

- **La contraseña de las copias de seguridad**: ponerla, cambiarla o
  sustituirla.
- **Credenciales**: escribir una clave, a dónde se puede enviar, quién puede
  usarla, sus reglas, pausarla y borrarla. Una app solo puede preparar una
  credencial y darte el enlace al formulario donde escribes la clave
  (consulta [Credenciales](/credentials/)).
- **Ordenadores**: dejar que un ordenador use tus credenciales cuando lo
  pide, y cerrar su sesión, en **Ajustes › Dispositivos**.
- **Iniciar sesión en herramientas que piden tu cuenta**: iniciar la sesión
  de palaia, escribir un cliente que registraste y cerrar la sesión, en la
  página **Complementos** (consulta
  [Herramientas en las que inicias sesión](/marketplace/#tools-you-sign-in-to)).
  Quitar una de esas herramientas o cambiar su dirección cierra la sesión,
  así que eso también te toca a ti.
- **Responder a un inicio de sesión**: la página donde haces clic en
  **Permitir** cuando una app se conecta con tu cuenta de palaia.

## Dice lo que va a pasar antes de que pase {#it-says-what-happens-before-it-happens}

Algunos cambios son difíciles de deshacer o interrumpen palaia un momento,
por ejemplo: instalar una actualización, reiniciar, cambiar quién puede
llegar a palaia, instalar, actualizar o quitar un complemento o cambiar sus
ajustes, instalar una herramienta de IA o cerrar su sesión, pasar a una
clave de API de pago, cerrar una memoria, importar notas, detener una copia
en Git, revocar una conexión, borrar un conjunto de herramientas, un
secreto, una automatización o un webhook, quitar un bot, una regla o un
permiso de envío de Telegram, desconectar un servidor externo, cambiar o
borrar un agente de palaia, cambiar las reglas de agentes, crear una clave
de acceso que pueda administrar palaia o dejar que otra app lo administre.
Para estos casos, la app recibe primero una descripción sencilla de lo que
pasaría («Nothing was changed yet. This would: …») y se le pide que lo
consulte contigo. palaia solo lo hace cuando la app vuelve a llamar con tu
conformidad.

Si un cambio cortara la propia conexión de la app (revocar su propia clave,
retirar su propio permiso, borrar el conjunto de herramientas que usa), la
descripción también lo dice. Siempre puedes deshacerlo en el panel.

## Dar permiso a una app {#allow-an-app}

Elige uno de estos tres sitios:

- **Cuando una app inicia sesión con tu cuenta de palaia.** La página donde
  haces clic en **Permitir** tiene una casilla aparte, *Dejar que esta app
  administre palaia: actualizaciones, ajustes, copias de seguridad,
  conexiones*. Nunca viene marcada, aunque la app lo pida.
- **Al crear una clave de acceso** en **Apps de IA**, abre **Más opciones** y
  marca *Dejar que … administre palaia*.
- **Más adelante**, en **Apps de IA › Administrar palaia**: aparece cada app
  conectada con su última solicitud y **Permitir** o **Retirar**.

Para dar el permiso a una app necesitas haber iniciado sesión en el panel, en
todos los modos (para retirarlo, no): en un palaia cuyo panel no pide
iniciar sesión, actívalo antes en **Ajustes › Acceso e inicio de sesión**.

Permítelo solo a una app en la que confíes como en ti mismo. Una app que ha
iniciado sesión con tu cuenta recibe el permiso la próxima vez que renueve
su inicio de sesión, en un máximo de 15 minutos.

## Ver lo que hizo {#see-what-it-did}

**Ajustes › Actividad** lista cada llamada: qué app, qué acción, con qué
valores y cómo terminó (hecho, consultado antes o no hecho). Los secretos,
como las claves de API, se muestran como `[hidden]`, y también las cabeceras
adicionales y los ajustes de entorno de un servidor externo que conecte la
app, por si alguien puso ahí una clave; ninguna acción devuelve nunca a una
app un secreto guardado. A la app se le indica que guarde esas claves en el
almacén de secretos de palaia.

## Retirar el permiso {#take-it-back}

En **Apps de IA › Administrar palaia**, haz clic en **Retirar**. Se aplica en
la siguiente llamada de la app. Revocar la clave de acceso de la app, o cerrar
su sesión, también pone fin al permiso.

## Conviene saber {#things-to-know}

- **Por internet.** En los modos Nube y Público, una app se conecta a palaia
  desde donde se ejecute. Una app a la que permitiste administrar palaia
  también puede hacerlo desde allí, así que dale el permiso solo a apps cuya
  cuenta protejas bien.
- **Las copias de seguridad necesitan inicio de sesión en el panel.** Una
  copia de seguridad contiene todas las claves que guarda palaia. En un
  palaia cuyo panel no pide iniciar sesión, los destinos de copia de
  seguridad se rechazan, tanto en el panel como para las apps. Activa antes
  el inicio de sesión en **Ajustes › Acceso e inicio de sesión**.
- **Cambiar una memoria o un conjunto de herramientas reconecta las apps.**
  Crear una memoria o cambiar un conjunto de herramientas reinicia ese
  conjunto, así que las apps conectadas a él, incluida la que lo pidió, se
  vuelven a conectar justo después.
- **Para los curiosos de la técnica**, el permiso es el scope `hub:admin`, y
  cada llamada se publica también como el evento `admin.action`.
