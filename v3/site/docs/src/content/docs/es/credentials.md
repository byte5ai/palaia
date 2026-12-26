---
title: Credenciales
description: Introduce una clave de API una sola vez en palaia. A partir de ahí, tus apps de IA y tus scripts pueden usarla sin llegar a verla nunca.
translated_from:
  _frontmatter: "6af13c9c85"
  _intro: "ddc0846648"
  what-palaia-promises: "939386cbfd"
  what-it-cannot-prevent: "30bc521623"
  add-a-credential: "35bd7f79e2"
  use-it-from-an-ai-app: "0a82d257c4"
  use-it-from-your-scripts: "e93ae0261a"
  walkthrough-higgsfield: "22203fe476"
  when-a-request-is-refused: "6673019bae"
  behind-an-outbound-proxy: "c9c45d435d"
  the-palaia-command-on-your-computer: "1dd03c0523"
---

Los agentes piden una y otra vez las mismas claves de API, y una clave no
debe quedarse en un archivo `.env` ni en un chat. Con **Credenciales**
introduces una clave una sola vez, en el panel de palaia. A partir de ahí,
cada app de IA y cada ordenador que permitas puede llamar a ese servicio.
Ninguno de ellos tiene nunca la clave: palaia la añade a cada solicitud al
salir. Para cambiar la clave, la sustituyes una vez en el panel y cambia en
todas partes a la vez.

Esto trata de llamar a la API de un servicio con tu clave. El conector propio
de un servicio para apps de IA es una oferta distinta, con su propio inicio
de sesión; para eso no necesitas esta página.

## Lo que promete palaia {#what-palaia-promises}

- **Tu clave nunca sale de palaia salvo hacia su servicio.** Solo sale
  dentro de una solicitud a las direcciones exactas que introdujiste, por una
  conexión segura. Ninguna respuesta de palaia, ningún registro, ninguna
  entrada del historial y ningún mensaje de error la contiene. Si el servicio
  devuelve la clave en una respuesta, palaia la borra.
- **Nadie puede usar una clave nueva hasta que tú lo decidas.** Tú eliges
  los ordenadores y las conexiones de apps de IA que pueden usar cada una.
- **Tú decides para qué se puede usar.** Las reglas bloquean solicitudes que
  tus agentes nunca necesitan, o solo permiten un número al día. Puedes
  poner una clave en pausa en cualquier momento.
- **Ves cada uso.** La pantalla Credenciales muestra quién usó qué clave,
  para qué y qué se rechazó; nunca lo que se envió o se recibió.
- **Una copia de seguridad copiada no revela nada.** Antes de la primera
  clave, palaia te pide una contraseña para las copias de seguridad, y a
  partir de ahí cada copia de seguridad se cifra con ella.

## Lo que no puede evitar {#what-it-cannot-prevent}

Un agente al que engaña un texto que lee, una página web o un documento, no
puede sacar tu clave de palaia. Pero sí puede **usar** la clave, dentro de lo
que permitiste. Para eso están las reglas y el historial: permite solo las
direcciones y solicitudes que el agente necesita, pon un límite diario y
revisa el historial de vez en cuando. Si ya no te fías de un ordenador,
cierra su sesión en **Ajustes › Dispositivos** y ya no podrá usar nada.

## Añadir una credencial {#add-a-credential}

1. Abre **Ajustes › Credenciales** en el panel. Las credenciales y los
   dispositivos necesitan el inicio de sesión del panel, para que nadie más
   de tu red pueda decidir quién usa tus claves: si está desactivado, la
   pantalla te ofrece activarlo. Si palaia te pide primero una contraseña
   para las copias de seguridad, ponla en **Ajustes › Copias de seguridad**
   y vuelve.
2. Haz clic en **Añadir una credencial** y elige el tipo:
   - **Token bearer**: la mayoría de los servicios; la clave se envía como
     `Authorization: Bearer …`.
   - **Clave en una cabecera**: el servicio usa su propia cabecera, como
     `X-Api-Key`.
   - **Clave en la URL**: el servicio solo acepta la clave como parámetro en
     la dirección, como `?api_key=…`; introduce el nombre del parámetro.
   - **API de Higgsfield**: el ID de clave y el secreto de clave de Higgsfield.
3. Ponle un nombre (por ejemplo `github`), di para qué sirve (tus apps de IA
   lo leen) e introduce a dónde se puede enviar: la dirección exacta del
   servicio, como `api.github.com`.
4. En **Variables de entorno**, introduce el nombre del que tu programa lee
   la clave, por ejemplo `GITHUB_TOKEN` (varios: sepáralos con comas). Solo
   lo necesitan los programas de tus ordenadores, y solo los nombres que
   introduces aquí reciben un valor de relleno; sin ninguno, `palaia run` no
   le da nada que leer a tu programa. Los nombres que necesita el propio
   palaia, como `PATH`, `HOME`, `SSL_CERT_FILE` o `HTTPS_PROXY`, se
   rechazan. El tipo Higgsfield trae sus nombres incorporados y no muestra
   este campo.
5. Pega la clave. Se guarda cifrada y no se vuelve a mostrar nunca; para
   cambiarla, introduces una nueva.
6. En **Quién puede usarla**, marca los ordenadores en **Dispositivos** y
   los [conjuntos de herramientas](/access/#tool-sets) en **Conexiones de
   apps de IA** que pueden usarla.

Una app de IA con permiso para administrar palaia puede prepararte una
credencial. Después te da el enlace a esta pantalla, donde escribes tú la
clave. Ninguna app de IA puede introducir, leer ni cambiar una clave, ni
darse acceso a sí misma.

## Usarla desde una app de IA {#use-it-from-an-ai-app}

En la credencial, en **Quién puede usarla › Conexiones de apps de IA**,
marca el [conjunto de herramientas](/access/#tool-sets) a través del que se
conecta la app de IA (la mayoría de las apps usan el predeterminado). Todas
las apps de ese conjunto de herramientas tienen entonces dos herramientas
más: una que enumera las credenciales que pueden usar y otra que llama al
servicio con una de ellas. Pídele a tu asistente que la use, por ejemplo:
«Usa mi credencial `github` para enumerar mis issues abiertas».

## Usarla desde tus scripts {#use-it-from-your-scripts}

Los programas de tu ordenador usan la clave mediante el pequeño comando
`palaia`.

1. En el panel, abre **Ajustes › Dispositivos**. En **Añadir un
   dispositivo**, copia la línea para el sistema del ordenador y pégala en
   su terminal. Instala `palaia` e inicia la sesión del ordenador; tú lo
   confirmas en el panel después de comprobar que el código coincide.
2. Concede la credencial a ese ordenador.
3. Inicia tu programa a través de palaia:

   ```sh
   palaia run -- python make_video.py
   ```

Tu programa ve un valor de relleno en las variables de entorno que indicaste
para la credencial (por ejemplo `GITHUB_TOKEN`, o `HF_KEY` para Higgsfield),
y sus solicitudes al servicio pasan por palaia, que pone la clave real. Las
solicitudes a cualquier otra dirección salen directamente, sin tocarlas. Un
programa que se salta palaia solo envía el valor de relleno, que el servicio
rechaza, así que no se filtra nada.

Fuera de la red de tu casa, esto funciona a través de tu acceso en la nube
(consulta [Conjuntos de herramientas y acceso](/access/)) una vez que lo activas.

## Paso a paso: Higgsfield {#walkthrough-higgsfield}

1. **Ajustes › Credenciales › Añadir una credencial**, tipo **API de
   Higgsfield**. La dirección `api.higgsfield.ai` ya viene rellenada; deja el
   nombre `higgsfield-api`.
2. Pega tu **ID de clave** y tu **Secreto de clave** de los ajustes de API de
   Higgsfield.
3. Marca el ordenador en el que haces vídeos y, si quieres, el conjunto de
   herramientas a través del que se conecta tu app de IA.
4. Opcional: añade una regla **POST a /** con un límite diario, para que un
   script desbocado no pueda gastar tus créditos.
5. En el ordenador: `palaia run -- python make_video.py`. Las bibliotecas de
   Python y JavaScript de Higgsfield encuentran por sí solas los valores de
   relleno en `HF_KEY`, `HF_CREDENTIALS`, `HF_API_KEY` y `HF_API_SECRET`; no
   cambias nada en tu script.

## Cuando se rechaza una solicitud {#when-a-request-is-refused}

Tu programa o tu app de IA recibe una respuesta breve que dice por qué, y la
pantalla Credenciales la muestra en el historial:

| Respuesta | Qué hacer |
|---|---|
| not allowed for this caller | Marca el ordenador o la app de IA en **Quién puede usarla** |
| not an address it may be sent to | Añade la dirección, o la ruta, en **A dónde va** |
| the address is on a private network | El nombre del servicio apunta a una red privada (la red de una casa u oficina, una VPN o una tailnet). Si es un servicio que ejecutas tú, activa **El servicio funciona en mi propia red** en **A dónde va** |
| could not be reached through the hub's outbound proxy | Tu palaia sale a internet a través de un proxy, y el proxy rechazó la conexión. Consulta [Detrás de un proxy de salida](#behind-an-outbound-proxy) |
| blocked by a rule / today's limit is used up | Cambia la regla o espera a mañana |
| paused | Desactiva **En pausa** |
| no value entered yet | Pega la clave |
| the device is not signed in | Ejecuta `palaia signin` en ese ordenador |

## Detrás de un proxy de salida {#behind-an-outbound-proxy}

Si tu palaia solo sale a internet a través de un proxy (la ruta
**Proxy** en [Ajustes › Ruta de red](/network-route/) o el ajuste
`HTTPS_PROXY`, habitual en redes de empresa), las claves siguen yendo solo a
direcciones fuera de tus redes privadas. palaia busca por sí mismo a dónde
apunta el nombre del servicio, comprueba esa dirección y le pide al proxy
que se conecte exactamente a esa dirección, no al nombre. Si no, el proxy
buscaría el nombre por su cuenta y podría acabar dentro de tu red. Una clave
para la que activaste **El servicio funciona en mi propia red** se envía por
nombre, porque no hay ninguna dirección a la que atar el proxy.

Para esto, palaia tiene que poder buscar el nombre del servicio. Un proxy que
solo permite conexiones a nombres que conoce rechaza una conexión a una
dirección sin nombre. La solicitud falla entonces con «could not be reached
through the hub's outbound proxy», y la clave no va a ningún otro sitio.
Permite en el proxy las conexiones a las direcciones del servicio. Un proxy SOCKS indicado en `HTTPS_PROXY` no puede llevar claves: usa ahí un
proxy HTTP o HTTPS, o escribe el proxy SOCKS en **Ajustes › Ruta de red**.

## El comando `palaia` en tu ordenador {#the-palaia-command-on-your-computer}

La línea de **Ajustes › Dispositivos** descarga el comando `palaia` de la
misma versión que tu palaia, comprueba que es el archivo publicado y lo
instala en `~/.local/bin` (Mac y Linux) o en la carpeta `Programs\palaia` de
tu usuario (Windows). Después inicia la sesión del ordenador. A partir de
ahí:

| Comando | Qué hace |
|---|---|
| `palaia run -- <command>` | Inicia un programa que puede usar las credenciales concedidas a este ordenador |
| `palaia status` | Muestra tu palaia, este ordenador y las credenciales que puede usar, nunca sus valores |
| `palaia signin --hub <address>` | Vuelve a iniciar la sesión del ordenador, por ejemplo después de que se cerrara; `<address>` es la dirección en la que abres el panel |
| `palaia signout` | Cierra la sesión del ordenador y borra su clave. Si palaia no puede llegar a tu hub o leer la clave, no cambia nada y te lo dice; quita el ordenador en **Ajustes › Dispositivos** y luego ejecuta `palaia signout --local` |
| `palaia version` | Muestra la versión |

La clave propia del ordenador, que le demuestra a palaia que es este
ordenador, se guarda en el llavero del sistema si lo hay (el Llavero de
macOS, el Administrador de credenciales de Windows o un keyring
desbloqueado en un escritorio Linux); si no, en un archivo que solo puede
leer tu usuario.

Hay dos tipos de programa que no pueden usar credenciales a través de
`palaia run`: los programas hechos con Go anterior a la 1.27 en un Mac o en
Windows, y `curl -q`. Sus solicitudes fallan, y la clave real nunca se
envía.
