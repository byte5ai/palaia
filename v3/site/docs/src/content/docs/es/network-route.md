---
title: Elegir cómo llega palaia a internet
description: Envía palaia, sus complementos y las herramientas de IA de tu servidor a través de un proxy o de un nodo de salida de tu red de Tailscale, para todos o uno por uno, y comprueba que cada uno lo usa de verdad.
translated_from:
  _frontmatter: "fe8c1c1175"
  _intro: "b980009446"
  choose-a-route: "671e496c50"
  a-proxy: "07164d335c"
  a-tailscale-exit-node: "74fb6283be"
  a-different-route-for-one-part: "796b3acde4"
  what-always-stays-direct: "693cd5776a"
  check-that-it-works: "1c12d8df41"
  if-palaia-asks-for-the-password-again: "d25d17a173"
  let-your-ai-change-the-route: "ba45379da4"
  what-the-route-does-not-cover: "4dadde427b"
  the-browser-add-on: "c9a95005b8"
---

palaia se conecta a internet para muchas cosas: buscar actualizaciones,
cargar el catálogo de complementos, tu mensajería y tus webhooks, los propios
complementos y las herramientas de IA de tu servidor. Normalmente todo eso usa
la conexión propia de este servidor, y la mayoría de los servidores no
necesitan nada más.

En **Ajustes › Ruta de red** puedes enviar ese tráfico por otro camino:

- a través de un **proxy**, para una red de empresa que solo deja salir el
  tráfico por uno;
- a través de un **nodo de salida de Tailscale**, un dispositivo de tu red de
  Tailscale que reenvía el tráfico, por ejemplo un router en casa o en la
  oficina. Úsalo para servicios que rechazan o limitan peticiones desde
  centros de datos, o para salir desde una dirección fija y conocida.

Eliges una ruta para todo el servidor y, donde la necesites, otra para una
sola parte de palaia.

![La página de la ruta de red en los ajustes, con el proxy elegido como ruta para todo el servidor y, debajo, el campo para su dirección](./images/network-route.webp)

## Elegir una ruta {#choose-a-route}

En **Ruta de todo el servidor** elige una de tres:

| Ruta | Qué pasa |
|---|---|
| La conexión propia de este servidor | palaia se conecta como lo hace el propio servidor (lo predeterminado). |
| Proxy | Todo pasa por el proxy que indiques. |
| Nodo de salida de Tailscale | palaia se une a tu red de Tailscale como un dispositivo propio y envía el tráfico por el nodo de salida que indiques. |

Con la conexión propia de este servidor, palaia sigue usando un proxy
configurado en su propio entorno (`HTTPS_PROXY`).

Después rellena lo que necesita la ruta y pulsa **Guardar**. palaia la aplica
enseguida: los complementos que cambian de ruta se reinician una vez.

### Un proxy {#a-proxy}

- **Dirección del proxy** empieza por `http://` o `socks5://`, seguido del
  host y el puerto, como `http://proxy.example.com:3128`. No pongas usuario ni
  contraseña en la dirección.
- **Usuario** y **Contraseña** solo si el proxy los pide. palaia guarda la
  contraseña en su almacén de secretos y no vuelve a mostrarla nunca; escribe
  otra para reemplazarla, o pulsa el botón de papelera
  (**Quitar contraseña**).
- La contraseña pertenece a la dirección del proxy y al usuario con los que la
  guardaste; palaia nunca la envía a otro proxy. Cuando cambias uno de los dos,
  la página borra la contraseña que hayas escrito y vuelve a pedirla, o eliges
  seguir sin ninguna. Por eso, cambia primero la dirección y después escribe la
  contraseña.

### Un nodo de salida de Tailscale {#a-tailscale-exit-node}

- **Nodo de salida** es el nombre del dispositivo o su dirección IP de
  Tailscale. Antes, permítelo como nodo de salida en la consola de
  administración de Tailscale.
- **Clave de autenticación de Tailscale**: créala en la consola de
  administración de Tailscale, en **Settings › Keys**. palaia la necesita una
  vez, para unirse a tu red, y la guarda en su almacén de secretos.
- La clave de autenticación pertenece al nodo de salida con el que la
  guardaste. Cuando cambias el nodo de salida, la página borra la clave que
  hayas escrito y vuelve a pedirla, o eliges seguir sin ninguna.

El dispositivo propio de palaia en tu red solo reenvía el tráfico de palaia.
El propio servidor, y Tailscale si funciona en el servidor, mantienen sus
propias rutas.

## Otra ruta para una parte {#a-different-route-for-one-part}

En **Ruta por componente** cada parte de palaia tiene su propia fila:

- **palaia** en sí: actualizaciones, el catálogo de complementos, mensajería,
  webhooks, destinos de agentes, servidores conectados e inicios de sesión;
- cada **herramienta de IA** de tu servidor, incluidos su inicio de sesión y
  su instalador;
- cada **complemento** instalado.

Cada parte usa la ruta de todo el servidor salvo que elijas para ella
**Conexión propia**, **Proxy** o **Nodo de salida**. Hay un proxy y un nodo de
salida por servidor; una fila solo elige cuál de ellos usa. Así puedes, por
ejemplo, dejar palaia con su conexión propia y enviar solo una herramienta de
IA por el nodo de salida.

## Lo que siempre va directo {#what-always-stays-direct}

Las direcciones de tus propias redes nunca pasan por la ruta: el propio
servidor, la red de tu casa u oficina y tu red de Tailscale (direcciones de
`10.x`, de `172.16.x` a `172.31.x`, `192.168.x` y de `100.64.x` a
`100.127.x`, las direcciones IPv6 locales, nombres sin punto como `nas` y
nombres que terminan en `.local`, `.lan`, `.internal`, `.home.arpa` o
`.ts.net`). Un servidor conectado o un webhook en tu propia red
sigue funcionando como antes.

## Comprobar que funciona {#check-that-it-works}

**Estado de la ruta**, arriba en la página, muestra el proxy y el nodo de
salida: si palaia puede llegar a ellos y por qué dirección sale palaia.
**Comprobar ahora** vuelve a intentarlo enseguida.

Cada fila de **Ruta por componente** dice cómo va esa parte:

| Estado | Significado |
|---|---|
| Funciona | Su tráfico pasa por la ruta; la fila muestra la dirección por la que sale. |
| Falla | La ruta está fijada, pero ahora mismo no funciona. La fila dice por qué. |
| Sin comprobar todavía | palaia aún no ha comprobado esta parte. |
| Aún sin tráfico por la ruta | La ruta está fijada, pero la parte no se ha conectado a nada desde entonces. |
| Ignora la ruta | Se ha ejecutado desde que se fijó la ruta, pero nada de su tráfico pasó por ella. También aparece en un complemento que no usa los ajustes de proxy: con una ruta no tiene acceso a internet. |
| No se impone en este servidor | Este servidor no puede obligarla a usar la ruta, así que aún podría conectarse directamente. |

Una parte configurada con un proxy o un nodo de salida nunca recurre a la
conexión propia de este servidor. Si la ruta no funciona, esa parte se queda
sin conexión hasta que funcione, y la página lo dice. Eso vale también para un
complemento que inicies tú con Docker: se queda sin conexión hasta que palaia
lo haya puesto en su ruta, en cosa de un minuto.

Una herramienta de IA está obligada a usar su ruta: solo puede conectarse a la
ruta y al propio palaia. Eso necesita un kernel de Linux 6.7 o más reciente;
en uno más antiguo, su fila dice **No se impone en este servidor**.

**Ajustes › Herramientas de IA** también lo muestra para cada herramienta y
avisa cuando su ruta no funciona.

## Si palaia vuelve a pedir la contraseña {#if-palaia-asks-for-the-password-again}

palaia toma la contraseña del proxy y la clave de autenticación de Tailscale de
una versión anterior una sola vez, en el primer inicio tras la actualización.
Si vuelves a la versión anterior, cambias allí una de ellas y actualizas de
nuevo, o si usaste una versión de prueba, palaia no puede saber a qué dirección
pertenece. Entonces no la usa, y la página dice **Escribe de nuevo la
contraseña del proxy** o **Escribe de nuevo la clave de autenticación de
Tailscale**. Escríbela para la dirección que se muestra o elige seguir sin
ninguna.

Una copia de seguridad guarda las dos junto con su dirección. Si la restauras
con una versión anterior de palaia, esa versión no encuentra ninguna; escríbelas
allí de nuevo.

## Dejar que tu IA cambie la ruta {#let-your-ai-change-the-route}

Tu app de IA puede leer y cambiar la ruta con las herramientas de ajustes,
igual que cualquier otro ajuste (consulta
[Deja que tu IA administre palaia](/manage-palaia/)): pídele, por ejemplo,
«envía las herramientas de IA de mi servidor palaia por el proxy». Guarda la
contraseña del proxy y la clave de autenticación de Tailscale como secretos,
nunca como ajuste, así que nunca aparecen en una respuesta.

Antes de cambiar la dirección del proxy, el usuario o el nodo de salida,
elimina la contraseña o la clave guardada para los anteriores y después guarda
la nueva. Si mientras tanto otra persona cambió la ruta, ni la página del panel
ni tu IA guardan o eliminan nada; la página te muestra primero los ajustes
actuales.

## Lo que la ruta no cubre {#what-the-route-does-not-cover}

- **Descargar complementos y actualizaciones.** Docker los descarga él mismo y
  sigue su propio ajuste de proxy, no este.
- **Instalar palaia.** El comando de instalación se ejecuta antes que palaia.
- **El tráfico propio del servidor.** Los programas del servidor que palaia no
  inició mantienen la conexión del servidor.
- **Programas de servidores conectados.** Si palaia inicia un servidor
  conectado como programa en el servidor, este recibe los ajustes de proxy de
  la ruta, pero palaia no puede obligarlo a usarlos: un programa que los
  ignora se conecta directamente.

## El complemento del navegador {#the-browser-add-on}

El [navegador](/marketplace/#the-browser) tenía antes su propio ajuste de
ruta. Ahora sigue esta página como cualquier otro complemento. Una ruta que
hubieras fijado allí se trasladó aquí una vez: la fila del navegador en **Ruta
por componente** la muestra, y su proxy o nodo de salida rellenó los campos de
arriba si aún estaban vacíos. El antiguo dispositivo del navegador en tu red de
Tailscale ya no se usa; puedes quitarlo en la consola de administración de
Tailscale.
