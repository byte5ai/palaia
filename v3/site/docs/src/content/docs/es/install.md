---
title: Instálalo
description: "Cinco minutos, un comando y luego tu navegador: cómo instalar palaia en cualquier plataforma."
translated_from:
  _frontmatter: "1eb7c066b3"
  _intro: "8a48df9444"
  the-one-command: "67988bd140"
  raspberry-pi: "7ced49d695"
  prefer-a-config-file-or-already-run-other-containers: "899bc90072"
  on-a-server-that-already-runs-other-things: "b40f42c327"
  a-new-server: "c430ef7f27"
  check-first: "bcb1c025c2"
  options: "6edb283e05"
  when-a-port-is-taken: "c50de0b954"
  when-a-container-has-palaias-name: "c0d35377c2"
  update-or-start-fresh: "fbfa28672d"
  from-a-claude-chat-the-setup-extension: "44c93d5369"
  finding-it-on-your-network-palaialocal: "16f6b89435"
  later-updating: "161171e3da"
---

palaia funciona como un único contenedor. Si ya tienes Docker (Docker Engine
en Linux, o Docker Desktop en macOS/Windows), esta es toda la instalación.

![El primer paso de la configuración: eliges si usas palaia con ChatGPT y Claude o solo en tus propios dispositivos](./images/install-welcome.webp)

## El comando {#the-one-command}

En un equipo Linux (un servidor de casa, un NAS, una Raspberry Pi):

```bash
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v palaia_addons_control:/run/palaia-addons \
  -e PALAIA_HUB_CONTAINER=palaia \
  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \
  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \
  --read-only --tmpfs /tmp \
  ghcr.io/byte5ai/palaia:stable supervisor
```

El segundo comando inicia el supervisor de complementos. Permite que palaia ejecute los complementos que instalas desde su tienda; es el único contenedor de palaia con acceso a Docker, y no tiene red.

Con Docker Desktop en macOS o Windows, cada comando ocupa una sola línea, así
que se pegan igual en Terminal, PowerShell o Command Prompt:

```bash
docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp ghcr.io/byte5ai/palaia:stable supervisor
```

Los dos comandos del hub solo se diferencian en la parte de red; el comando
del supervisor es el mismo en los dos casos. En Linux, el contenedor comparte
la red del propio equipo, así que su nombre, `palaia.local`, llega a tus
otros dispositivos (consulta [más abajo](#finding-it-on-your-network-palaialocal)),
y `PALAIA_CLOUD_BIND` mantiene la entrada para las apps de IA en la nube en
el propio equipo. Docker Desktop ejecuta los contenedores dentro de una
máquina virtual oculta, así que allí, en su lugar, se publican los puertos: el
8420 para el panel y el 8422, la entrada para las apps de IA en la nube, solo
para este equipo.

Las cinco opciones extra del hub cierran lo que un proceso sin root dentro
del contenedor podría alcanzar todavía. La instalación no cambia en nada si
las quitas; simplemente hacen más difícil escapar del contenedor si algo
dentro de él llegara a verse comprometido.

Esto descarga la imagen, inicia los dos contenedores y los mantiene en marcha
(también se reinician después de reiniciar el equipo). Todo lo que guarda
palaia vive en el volumen `palaia_home`, así que el contenedor en sí es
desechable: puedes eliminarlo y volver a crearlo sin perder nada.

Abre `http://palaia.local:8420/` en tu navegador desde cualquier dispositivo
de la misma red (un portátil, un móvil), o `http://localhost:8420/` en el
propio equipo (con Docker Desktop, siempre `http://localhost:8420/`). La
configuración de palaia se abre sola y te guía paso a paso:

1. **Cómo usarás palaia**: con ChatGPT y Claude (llegan a palaia por una
   dirección web segura e inician sesión; el panel sigue en tu red
   privada), o solo en tus propios dispositivos.
2. **Tu primera memoria**: un nombre como `work`. Para qué sirve es
   opcional; las apps de IA lo leen para elegir la memoria correcta.
3. **Tu cuenta**: un nombre de usuario y una contraseña de al menos 12
   caracteres. Necesaria para ChatGPT y Claude; opcional si palaia se queda
   en privado. El gestor de contraseñas de tu navegador habitual puede
   crear y guardar una segura. ¿No tienes gestor de contraseñas?
   **Sugerir una contraseña** pone una contraseña larga y fácil de leer en
   los dos campos y te la muestra, con un botón **Copiar**. Guárdala antes
   de continuar: palaia no puede volver a mostrarla. Después palaia se
   reinicia una vez y, a partir de entonces, el panel pide esta cuenta.
4. **Acceso en la nube**: solo para ChatGPT y Claude; la dirección pública
   `https://` de palaia. palaia se reinicia otra vez y luego comprueba esa
   dirección igual que llegan a ella ChatGPT y Claude. Con **Ahora no**, el
   inicio de sesión en el panel sigue activado.
5. **Conectar una app de IA**: los pasos para la app que usas, hasta que
   palaia recibe su primera solicitud.
6. **Ordenar**: si palaia ordena tus memorias en segundo plano con un
   modelo de IA (uniendo duplicados, enlazando lo que va junto), y con
   cuál: una herramienta de IA en el servidor de palaia, una clave de API o
   ningún modelo.

La configuración recuerda dónde te quedaste: después de recargar, de un
reinicio o en otro navegador en la misma dirección, continúa en el primer
paso que sigue pendiente. Consulta [Conecta tu IA](/connect/) para cada
app.

palaia habla inglés, alemán, español, francés e italiano: la página de
configuración, la configuración, todo el panel y las páginas de inicio de
sesión de palaia siguen el idioma que prefiere tu navegador, e inglés para
cualquier otro idioma. Para ver palaia en otro de estos idiomas, ponlo el
primero en los ajustes de idioma de tu navegador y recarga la página.

¿Vas a instalarlo en un servidor Linux? [Pon palaia en marcha](/onboarding/)
tiene el comando que además configura Docker y Tailscale.
[En un servidor que ya ejecuta otras cosas](#on-a-server-that-already-runs-other-things),
más abajo, explica qué cambia allí y sus opciones.

## Raspberry Pi {#raspberry-pi}

**Recomendado:** en una Raspberry Pi 4 o 5, instala Raspberry Pi OS de 64
bits con Docker y ejecuta [el comando](#the-one-command), como en
cualquier otro equipo Linux.

> **La imagen para la tarjeta es experimental.** Cada
> [versión de palaia](https://github.com/byte5ai/palaia/releases) trae una
> imagen para la tarjeta, `palaia-appliance-v<version>.img.xz`, que no
> necesita terminal ni un Docker propio. Se crea y se comprueba con cada
> versión, pero nunca se ha arrancado en una Pi real
> ([#280](https://github.com/byte5ai/palaia/issues/280)). Hasta que eso
> ocurra, úsala solo para probar, y sigue el camino de arriba para un
> palaia del que dependas.

Para probar la imagen:

1. Descarga la imagen de la versión.
2. Grábala en una tarjeta microSD o un SSD USB con
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/): **Choose
   OS** › **Use custom** y luego el archivo descargado. Imager lo
   descomprime solo.
3. Mete la tarjeta en la Pi, conecta la Pi a tu red con un cable y
   enciéndela. El primer arranque descarga palaia, lo que tarda unos
   minutos.
4. Abre `http://palaia.local/` (o `http://palaia.local:8420/`) desde un
   portátil o un móvil de la misma red. Se abre la configuración de palaia,
   con los pasos de arriba.

SSH está desactivado en la imagen. Si quieres entrar en la Pi por la red,
activa SSH en los ajustes de Raspberry Pi Imager (**Edit settings** ›
**Services** › **Enable SSH**) antes de grabar la tarjeta. Las
actualizaciones llegan con el botón **Actualizar ahora** del panel; consulta
[Más adelante: actualizar](#later-updating).

## ¿Prefieres un archivo de configuración, o ya tienes otros contenedores? {#prefer-a-config-file-or-already-run-other-containers}

Hay un archivo listo para usar en `v3/deploy/docker-compose.yml`, en el
repositorio de palaia. Está configurado como el comando de Linux de arriba;
sus primeras líneas indican los tres cambios para Docker Desktop.

```bash
git clone https://github.com/byte5ai/palaia.git
cd palaia/v3/deploy && docker compose up -d
```

O un script que ejecuta el comando correcto de los dos con un par de
comprobaciones (que Docker está instalado y que de verdad está en marcha) y
al final muestra la dirección que tienes que abrir:

```bash
curl -fsSL https://get.palaia.ai/docker | bash
```

Ninguno de estos tres caminos es más «correcto» que otro: elige el que mejor
encaje con cómo gestionas ya tus contenedores.

## En un servidor que ya ejecuta otras cosas {#on-a-server-that-already-runs-other-things}

En un servidor Linux al que entras por SSH, una sola línea instala Docker y
Tailscale si faltan, une el servidor a tu tailnet si aún no está en una e
inicia palaia allí:

```bash
curl -fsSL https://get.palaia.ai | sh
```

En un servidor que ya ejecuta otros servicios, es palaia quien se aparta,
nunca ellos. Comparte Docker y la conexión y el nombre de Tailscale del
servidor, añade solo entradas de Tailscale propias, y nunca detiene,
restablece ni borra nada más. Deja SSH, el cortafuegos, las cuentas y las
actualizaciones exactamente como están. Al final, el instalador dice si los
otros servicios siguen como antes, y nombra los que no.

### Un servidor nuevo {#a-new-server}

Un servidor que antes no ejecutaba nada depende de palaia para su
seguridad, así que la configuración guiada por IA ofrece protegerlo, y solo
lo hace si estás de acuerdo: tu propio inicio de sesión con una clave de tu
ordenador y una contraseña que eliges tú, los inicios de sesión con
contraseña desactivados (para todas las cuentas, también la del
proveedor), actualizaciones de seguridad automáticas, protección contra
quienes intentan adivinar contraseñas y un cortafuegos que solo deja pasar
SSH y tu red privada de Tailscale. El inicio de sesión de tu proveedor se
mantiene, con tu clave. SSH sigue accesible desde internet con tu clave, a
menos que decidas cerrarlo: la configuración lo pregunta una vez y
recomienda mantenerlo, porque si Tailscale falla alguna vez, tu clave te
sigue dejando entrar. Si lo cierras, la configuración comprueba primero que
tu inicio de sesión funciona a través de Tailscale; si esa comprobación no
se supera en 10 minutos, el servidor vuelve a abrir SSH por sí solo (solo
con clave). Sin una terminal en tu ordenador no hay clave: tienes
actualizaciones automáticas, el bloqueo de quienes intentan adivinar
contraseñas y el cortafuegos, pero el inicio de sesión con contraseña se
mantiene, así que cualquiera en internet puede seguir intentando adivinar la
contraseña. La configuración ofrece terminar la protección más adelante
desde un ordenador con terminal. La comprobación de abajo dice si un
servidor cuenta como nuevo; si no está segura, lo trata como uno que ya
estaba configurado, y no cambia nada.

En un servidor protegido, el ayudante de palaia para las
[herramientas de IA en tu servidor](/ai-tools/) funciona con el usuario
propio de palaia. Si antes funcionaba con tu cuenta, el instalador vuelve a
instalar las herramientas de tu cuenta para el usuario de palaia, y el
final de la instalación, el Resumen y **Ajustes › Herramientas de IA**
indican en qué herramientas tienes que volver a iniciar sesión; tus propios
inicios de sesión se quedan en tu cuenta. Una regla de cortafuegos que
añadas después se queda como está, y la comprobación la menciona. El
archivo de configuración para un servidor en la nube nuevo de
[Pon palaia en marcha](/onboarding/) protege el servidor de la misma forma
de forma predeterminada; `PALAIA_SECURE="no"` en él deja el servidor tal
como lo dejó tu proveedor.

Si el servidor todavía no está en tu tailnet, el instalador abre la misma
página de configuración de un solo uso que un servidor en la nube nuevo, en
`http://<server-address>:8420/`, y muestra su dirección y su código. Esa
página habla inglés, alemán, español, francés o italiano, el que prefiera
tu navegador.

### Primero, comprueba {#check-first}

Para ver qué haría el instalador, ejecuta la comprobación. Solo mira y no
cambia nada:

```bash
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

Indica si palaia ya está instalado, los otros contenedores y programas,
Tailscale con su nombre y sus entradas, y el cortafuegos. Luego dice qué
usaría palaia: su puerto, su dirección y su dirección en la nube, y si el
servidor es nuevo.
Su última línea nombra las opciones que hay que añadir a la línea de
instalación, o dice `options: none`. La configuración guiada por IA de
[Pon palaia en marcha](/onboarding/) ejecuta primero esta comprobación.

### Opciones {#options}

Una opción va justo antes de `sh`, como hace la comprobación de arriba.
Varias van una al lado de otra, por ejemplo
`curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=memory PALAIA_INSTALL_PORT=8430 sh`.

- **`PALAIA_TS_HOSTNAME=<name>`**: el nombre de palaia en tu tailnet y, por
  tanto, su dirección: `http://<name>/`. El valor predeterminado es
  `palaia`. Un servidor que ya está en tu tailnet conserva el nombre que
  tiene allí, porque otros servicios se alcanzan con él; el instalador lo
  dice. En el archivo de configuración para un servidor en la nube nuevo,
  la línea `PALAIA_TS_HOSTNAME` hace lo mismo. Cambiar después el nombre de
  un servidor solo es posible antes de que termine la configuración de
  palaia; las
  [notas de despliegue](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md)
  tienen los pasos.
- **`PALAIA_INSTALL_PORT=<port>`**: el puerto de palaia para su página de
  configuración y su panel. El valor predeterminado es `8420`.
- **`PALAIA_FRESH=1`**: empezar de cero en lugar de actualizar (ver más
  abajo).
- **`PALAIA_CLOUD=0`**: mantener palaia privado, sin acceso en la nube para
  ChatGPT y Claude. Las siguientes ejecuciones y actualizaciones lo
  mantienen privado, igual que después de «Mantenerlo privado» en la página
  de configuración, hasta una ejecución con `PALAIA_CLOUD=1`. El acceso en
  la nube configurado antes se mantiene, y el instalador lo dice: elige
  **Privado** en el panel de palaia, en Ajustes › Acceso e inicio de
  sesión, para dejar fuera a las apps de IA en internet.

El comentario del principio del
[instalador](https://github.com/byte5ai/palaia/blob/main/v3/deploy/get-palaia.sh)
enumera todas las opciones.

### Cuando un puerto está ocupado {#when-a-port-is-taken}

Si otro programa, contenedor o entrada de Tailscale ya usa el puerto de
palaia, el instalador se detiene antes de iniciar palaia. Nombra lo que usa
el puerto y un puerto libre que puedes usar. Vuelve a ejecutar la línea con
ese puerto, por ejemplo
`curl -fsSL https://get.palaia.ai | PALAIA_INSTALL_PORT=8430 sh`; la página
de configuración y la dirección de palaia lo usan entonces. Si otra cosa usa
el puerto 80 en la tailnet, la dirección de palaia mantiene su número de
puerto, por ejemplo `http://palaia:8420/`.

El acceso en la nube va a través de Tailscale por el puerto 443 del nombre
del servidor. Si otro servicio ya tiene ese puerto, palaia usa el 8443 o el
10000, y su dirección en la nube termina en ese puerto, por ejemplo
`https://palaia.<your-tailnet>.ts.net:8443`. El instalador dice por qué. Si
los tres están ocupados, palaia prescinde del acceso en la nube y funciona
solo en tu red privada.

### Cuando un contenedor tiene el nombre de palaia {#when-a-container-has-palaias-name}

Los contenedores de palaia se llaman `palaia` y `palaia-addons`. Si ya
existe un contenedor con uno de esos nombres y no lo inició palaia, el
instalador nunca lo elimina. La comprobación lo dice, y la instalación se
detiene antes de cambiar nada, con el comando que lo resuelve, por ejemplo
`curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh`,
que instala palaia a su lado con otro nombre.

### Actualizar o empezar de cero {#update-or-start-fresh}

Volver a ejecutar la línea en un servidor que tiene palaia lo actualiza.
Conserva los datos de palaia, sus puertos, su nombre y lo que elegiste sobre
el acceso en la nube: un palaia privado sigue siendo privado, uno con acceso
en la nube lo conserva, hasta una ejecución con `PALAIA_CLOUD=1` o
`PALAIA_CLOUD=0`. Si palaia ya está instalado, la configuración guiada por
IA pregunta si actualizar o empezar de cero.

La línea instala la versión publicada más reciente de palaia. Mientras
todavía no haya ninguna versión publicada, instala la versión de prueba más
reciente y lo dice. Con `PALAIA_CHANNEL=beta` instala la que sea más
reciente: la última versión publicada o la última versión de prueba.

**Actualizar desde el panel.** La línea también configura el pequeño
actualizador que hay detrás del botón **Actualizar ahora** del panel;
consulta [Más adelante: actualizar](#later-updating).

Para empezar de cero, añade `PALAIA_FRESH=1`. El instalador detiene palaia
y hace una copia de seguridad de sus datos en `/var/backups/palaia/`, en un
archivo que solo root puede leer. Solo cuando esa copia ha funcionado y está
en el disco borra el contenedor y los datos de palaia, y nada más: la copia
tiene que contener todos los archivos (el instalador comprueba primero que
palaia puede leerlos todos), se vuelve a leer hasta el final igual que la
lee `palaia restore`, y si hay una contraseña de copia de seguridad tiene
que estar cifrada. Si algo de eso falla, no se borra nada y palaia sigue
funcionando. Para recuperar esos datos más adelante, consulta
[Copia de seguridad y restauración](/backup-restore/#restore).

### Desde un chat de Claude: la extensión de configuración {#from-a-claude-chat-the-setup-extension}

Con Claude Desktop en un ordenador Mac o Windows, Claude puede instalar
palaia en tu servidor desde un chat normal, sin terminal y sin la pestaña
Code. Una pequeña extensión, **palaia setup**, le da los tres pasos que
necesita: comprobar el servidor, iniciar el instalador y seguir la
instalación hasta que aparecen la dirección y el código de la página de
configuración.

Necesitas un servidor Linux en el que puedas entrar como `root` (la mayoría
de los proveedores te dan root), o como un usuario que pueda usar `sudo` sin
escribir una contraseña, y una cuenta gratuita de
[Tailscale](https://tailscale.com/) con la app de Tailscale en el
dispositivo desde el que vayas a abrir palaia.

1. Descarga `palaia-setup.mcpb` de la versión v3 más reciente en la
   [página de versiones de palaia](https://github.com/byte5ai/palaia/releases)
   (en **Assets**).
2. Haz doble clic en el archivo. Claude Desktop muestra la extensión y te
   pide que la instales (o: **Settings › Extensions › Advanced settings ›
   Install Extension…**).
3. En los ajustes de la extensión, introduce la dirección de tu servidor, el
   nombre de usuario que te dio tu proveedor y la contraseña del servidor
   que tu proveedor te mostró o te envió por correo. Si entras con una
   clave SSH, deja vacía la contraseña: primero se prueban tu clave
   habitual (`~/.ssh/id_ed25519`, `id_ecdsa` o `id_rsa`) y un agente SSH en
   marcha, y **SSH key** elige otro archivo de clave. La contraseña y la
   frase de contraseña de una clave se quedan en el almacenamiento seguro
   de tu ordenador (el Llavero en un Mac, el Administrador de credenciales
   en Windows); nunca entran en un chat.
4. En un chat nuevo, pídele a Claude: «Configura palaia en mi servidor».
   Primero comprueba el servidor, lo que no cambia nada, te dice lo que ha
   encontrado y pregunta antes de cambiar nada. Después inicia el
   instalador y te da la dirección y el código de la página de
   configuración; la página continúa como en
   [Un servidor nuevo](#a-new-server) y [Pon palaia en marcha](/onboarding/).

Para actualizar palaia más adelante, pídeselo a Claude de la misma forma: la
extensión vuelve a ejecutar el instalador, que conserva tus datos.

**Lo que la extensión puede hacer y lo que no.** Ejecuta exactamente tres
comandos fijos en tu servidor: la comprobación de palaia (`PALAIA_CHECK=1`),
la línea del instalador de palaia (la de arriba, con las opciones que nombra
la comprobación) y una lectura del registro del instalador. No puede
ejecutar ningún otro comando, así que tampoco puede proteger un servidor
nuevo; eso lo hace desde una terminal la configuración guiada por IA de
[Pon palaia en marcha](/onboarding/). En la primera conexión recuerda la
clave de tu servidor; si más adelante el servidor muestra otra, se detiene
antes de enviar tu contraseña y te dice su nueva huella. Claude no puede
aceptar esa clave por ti. Solo si has vuelto a configurar el servidor:
compara la huella con la que muestra la consola de tu proveedor,
introdúcela en los ajustes de la extensión en
**Accept a changed server key** y luego cierra y vuelve a abrir la app de
Claude. Eso acepta este único cambio, una sola vez; después puedes vaciar
el campo.

Cuando palaia esté funcionando, vacía el campo de contraseña de la extensión
y quita la extensión en **Settings › Extensions**. Las notas de seguridad
están en el
[modelo de amenazas](https://github.com/byte5ai/palaia/blob/main/v3/docs/security/threat-model.md#79-the-setup-extension-issue-656).

## Encontrarlo en tu red: `palaia.local` {#finding-it-on-your-network-palaialocal}

El contenedor se anuncia como `palaia.local` en tu red local, así que no
tienes que recordar ninguna dirección IP: `http://palaia.local:8420/` lo
abre desde tus otros dispositivos, igual que un equipo de Home Assistant se
abre con su nombre y `:8123`. El `:8420` sigue formando parte de la
dirección: el contenedor funciona sin permisos especiales, y el puerto web
normal (80) los necesita. Que el nombre llegue a tus dispositivos depende
de cómo gestione el tráfico de red tu motor de contenedores:

- **Docker en Linux**: el comando de Linux y el archivo Compose ejecutan el
  contenedor en la red del propio equipo, así que `palaia.local` funciona
  en otros dispositivos de la misma red que lo admitan (la mayoría de los
  ordenadores y móviles lo admiten). Algunos routers impiden que el nombre
  pase entre redes separadas, como una wifi de invitados.
- **Docker Desktop (macOS/Windows)** ejecuta los contenedores dentro de una
  máquina virtual oculta, así que el anuncio nunca llega a tu red real.
  `palaia.local` no funcionará aquí: usa `http://localhost:8420/` en ese
  ordenador.

En cualquier caso, la configuración no depende de que esto funcione. En
Linux, la dirección IP del propio equipo con `:8420` funciona siempre, por
ejemplo `http://192.168.1.20:8420/`, y el asistente también está accesible
allí. `docker logs palaia` muestra las direcciones del equipo en la línea
que empieza por `mdns_announce: advertising`.

## Más adelante: actualizar {#later-updating}

**Ajustes › Actualizaciones**, en el panel, muestra la versión que estás
usando y si existe una más reciente. **Comprobar ahora** lo pregunta en el
momento; cuando se publica una versión más reciente, también aparece un
aviso en la parte de arriba del panel, con el mismo botón **Actualizar
ahora** o el mismo comando que en Ajustes › Actualizaciones.

**Qué actualizaciones recibes** lo eliges allí:

- **Solo versiones publicadas** (lo predeterminado): versiones terminadas.
- **También versiones de prueba**: también las versiones de prueba, que
  llegan antes y todavía pueden tener detalles sin pulir. palaia ofrece
  entonces la que sea más reciente: la última versión publicada o la última
  versión de prueba.

La elección se aplica en el momento; palaia no se reinicia para ello. Antes
de la primera versión publicada, «Solo versiones publicadas» todavía no
tiene nada que ofrecer, y lo dice.

**Actualizar ahora.** En un servidor configurado con la línea de
`get.palaia.ai`, y en la imagen para Raspberry Pi, palaia tiene un pequeño
actualizador a su lado. Entonces Ajustes › Actualizaciones muestra
**Actualizar ahora** cuando hay una actualización disponible: palaia
descarga la versión nueva, se reinicia con ella y la página muestra cómo ha
ido. Tus datos, puertos, nombre y acceso en la nube se mantienen. Si la
versión nueva no arranca, la antigua sigue funcionando y la página dice por
qué. Un servidor configurado antes de que existiera el actualizador lo
recibe cuando vuelves a ejecutar la línea de `get.palaia.ai`.

Lo que el actualizador puede y no puede hacer:

- Solo actualiza a una versión de palaia más reciente y publicada. Nunca
  vuelve a una anterior y nunca instala nada más.
- En un servidor configurado con la línea, ejecuta el instalador de la
  versión nueva con las opciones con las que se instaló tu palaia, igual
  que si volvieras a ejecutar la línea. En la Raspberry Pi cambia palaia a
  la imagen nueva y lleva el ayudante de las herramientas de IA y el propio
  actualizador a esa versión, así que la siguiente actualización ya la hace
  el actualizador nuevo. Una Raspberry Pi grabada con una imagen anterior a
  `3.0.0-rc23` conserva el ayudante y el actualizador de su imagen: su
  actualizador todavía no los renueva.
- No abre ningún puerto ni escucha en la red. Solo actúa ante una
  solicitud que palaia escribe en su propia carpeta de datos.

**Sin el actualizador**, el aviso de la parte de arriba del panel y
Ajustes › Actualizaciones dicen qué hacer en tu tipo de instalación: el
comando que instala la actualización, con un botón para copiarlo, o la
tienda de apps que lo hace. Tus datos se mantienen en todos los casos:
viven en el volumen `palaia_home`, separados del programa.

- **Configurado con la línea de `get.palaia.ai`**, antes de que existiera
  el actualizador o donde no se pudo configurar: vuelve a ejecutar la línea
  en el servidor de palaia. Instala la versión nueva y el actualizador, y
  conserva tus datos, nombre, puertos y acceso en la nube; a partir de ahí,
  actualizar es un clic.

  ```bash
  curl -fsSL https://get.palaia.ai | sh
  ```

  Con **También versiones de prueba** elegido, la línea del panel también
  incluye `PALAIA_CHANNEL=beta`, y una instalación hecha con otras opciones
  (otro nombre de contenedor, sin Tailscale) también recibe esas opciones
  en la línea.
- **Imagen para Raspberry Pi**: el actualizador viene con la imagen. Si
  faltara el botón, entra en la Pi (teclado y pantalla, o SSH) y ejecuta la
  línea que muestra el panel. Descarga la versión nueva, reinicia palaia
  con ella y vuelve a activar el botón; para la versión `3.0.0` dice:

  ```bash
  sudo docker pull ghcr.io/byte5ai/palaia:3.0.0 && echo PALAIA_IMAGE=ghcr.io/byte5ai/palaia:3.0.0 | sudo tee /etc/palaia/palaia.env >/dev/null && sudo systemctl restart palaia palaia-addons && sudo systemctl start --no-block palaia-updater-setup
  ```

  Una Pi grabada con una imagen de `3.0.0-rc12` a `3.0.0-rc14` no tiene
  actualizador. Se actualiza con
  `sudo docker pull ghcr.io/byte5ai/palaia:beta && sudo systemctl restart palaia`;
  el botón y el supervisor de complementos solo llegan con una imagen más
  reciente para la Pi.
- **Iniciado con los dos comandos `docker run`** de
  [El comando](#the-one-command): descarga la versión nueva y, solo cuando
  eso haya funcionado, elimina los dos contenedores y vuelve a ejecutar los
  dos comandos. El panel lo muestra todo, listo para copiar, con la
  etiqueta de la versión disponible: en Linux, un comando que se detiene si
  falla la descarga; con Docker Desktop, dos pasos, primero la descarga.
  Si palaia se inició sin el puerto 8422, un paso intermedio comprueba que
  el puerto está libre. Para una versión publicada:

  ```bash
  docker pull ghcr.io/byte5ai/palaia:stable
  # only once the download worked:
  docker rm -f palaia palaia-addons
  # then both `docker run` commands from "The one command", unchanged
  ```

  Si cambiaste un nombre, un puerto o el volumen en esos comandos, vuelve a
  cambiarlo de la misma forma. Con otro nombre de volumen se inicia un palaia
  vacío. Tus datos siguen en el volumen anterior.
- **Docker Compose**: en la carpeta donde está tu archivo Compose, ejecuta
  la línea que muestra el panel. Primero pone las dos imágenes de palaia de
  `docker-compose.yml` en la etiqueta de la versión disponible, y guarda el
  archivo anterior como `docker-compose.yml.bak`. Luego pregunta a Docker
  Compose qué versión iniciaría, y se detiene antes de la descarga si una
  variable (`palaia:${PALAIA_TAG}`) o un digest (`@sha256:…`) del archivo
  sigue eligiendo otra; en ese caso, cambia tú esas líneas. Para una
  versión publicada:

  ```bash
  sed -i.bak -E 's#(ghcr\.io/byte5ai/palaia):[A-Za-z0-9_.-]+#\1:stable#' docker-compose.yml && docker compose config --images | awk -v repo=ghcr.io/byte5ai/palaia -v want=ghcr.io/byte5ai/palaia:stable -v msg='palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' 'index($0, repo ":") == 1 || index($0, repo "@") == 1 { n++; if ($0 != want) bad = 1 } END { if (bad || n == 0) { print msg > "/dev/stderr"; exit 1 } }' && docker compose pull && docker compose up -d
  ```

  En Windows, sin `sed`: en las dos líneas de palaia de
  `docker-compose.yml`, cambia tú lo que va después de `palaia:` por la
  etiqueta (`stable` para una versión publicada) y luego ejecuta en
  PowerShell el comando del panel para Windows. Comprueba lo mismo y
  funciona en Windows PowerShell y en PowerShell 7:

  ```powershell
  $p = @(docker compose config --images | Where-Object { $_ -like 'ghcr.io/byte5ai/palaia:*' -or $_ -like 'ghcr.io/byte5ai/palaia@*' }); if ($p.Count -gt 0 -and @($p | Where-Object { $_ -ne 'ghcr.io/byte5ai/palaia:stable' }).Count -eq 0) { docker compose pull; if ($?) { docker compose up -d } } else { Write-Host 'palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' }
  ```

  `docker compose pull && docker compose up -d` por sí solo descarga la
  versión que indica tu archivo Compose: `ghcr.io/byte5ai/palaia:stable`
  para versiones publicadas, `ghcr.io/byte5ai/palaia:beta` para incluir
  también las de prueba. En un NAS Synology sin terminal, actualiza en su
  lugar en Container Manager:
  [Synology: más adelante, actualizar](/install-synology/#later-updating).
- **Una tienda de apps para autoalojamiento** (Umbrel, CasaOS, Runtipi,
  TrueNAS SCALE): la tienda actualiza palaia. Ábrela donde instalaste
  palaia e instala allí la actualización; el panel nombra la tienda. Puede
  que todavía no haya una ficha publicada en todas las tiendas.
- **Cualquier otra cosa** (una instalación que palaia no reconoce) enlaza a
  esta sección. Busca arriba tu tipo de instalación y usa su comando.
