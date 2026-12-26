---
title: Solución de problemas y preguntas frecuentes
description: Los problemas concretos que de verdad ocurren, y qué hacer con cada uno.
translated_from:
  _frontmatter: "64d198b019"
  _intro: "e4cd60cacd"
  first-let-the-hub-check-itself: "edc4e87eef"
  sign-in-fails-immediately-every-time-for-every-ai-tool: "2adf1fcf50"
  i-forgot-my-password: "d1217f23fe"
  chatgpt-can-look-things-up-but-wont-save-anything: "2a1bae4c0a"
  palaialocal-doesnt-resolve-on-my-network: "93abebddb3"
  is-my-ai-app-still-using-palaia: "3e76624d64"
  how-do-i-know-a-save-actually-happened: "5650283432"
  two-ai-tools-i-connected-dont-seem-to-know-the-same-things: "4f879061ec"
  after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential: "6100216064"
  claude-shows-a-placeholder-instead-of-palaias-icon: "ec65823048"
  still-stuck: "7fd696cc31"
---

Esta página trata problemas reales y observados, no una lista genérica de
«comprueba tu conexión». Si falla otra cosa, importa más lo que pasa
exactamente que una suposición, así que empieza por lo que viste de verdad.

## Primero: deja que el hub se revise a sí mismo {#first-let-the-hub-check-itself}

En la máquina donde funciona tu hub, un solo comando revisa todo el hub: tus
memorias, la búsqueda, las herramientas de IA conectadas, el modelo que
ordena la memoria, la configuración y el almacenamiento. Dice lo que ha encontrado y qué hacer con cada hallazgo:

```bash
palaia doctor
```

Con `--fix` también hace las reparaciones con las que no se puede perder nada,
como quitar un bloqueo que dejó un fallo o reconstruir la búsqueda a partir de
tus notas, y después cuenta lo que hizo. En el contenedor, ejecútalo como
`docker exec palaia palaia doctor`.

## «El inicio de sesión falla al instante, siempre, con todas las herramientas de IA» {#sign-in-fails-immediately-every-time-for-every-ai-tool}

Si tu hub funciona en un sitio que envía su propio tráfico de salida a
internet a través del proxy de una empresa u organización, la comprobación de
seguridad integrada que descarga los datos publicados de una herramienta al
iniciar sesión puede tomar ese proxy por un riesgo y negarse a descargarlos.
Así, cada inicio de sesión falla en el primer paso, con todas las
herramientas, no solo con una.

Si eso describe tu configuración, define esto en el entorno de tu hub antes
de arrancarlo, junto al `HTTPS_PROXY` que indica tu proxy:

```bash
FASTMCP_SSRF_TRUST_PROXY=1
```

Defínelo solo si de verdad trabajas detrás de un proxy de confianza: le dice
a la comprobación de seguridad que confíe en el que ya está configurado en tu
entorno, en vez de desactivar la comprobación en general.

## «He olvidado mi contraseña» {#i-forgot-my-password}

Es la contraseña de tu cuenta de palaia, la que pide la página de inicio de
sesión. Define una nueva en la máquina donde funciona tu hub (la página de
inicio de sesión muestra los mismos comandos en **¿Olvidaste tu
contraseña?**):

```bash
palaia oauth set-password --username <name>
```

Con Docker:

```bash
docker exec -it palaia palaia oauth set-password --username <name>
```

El comando pide la contraseña nueva dos veces. La contraseña que cifra tus
copias de seguridad es otra: consulta
[Copia de seguridad y restauración](/backup-restore/).

## «ChatGPT puede buscar cosas pero no guarda nada» {#chatgpt-can-look-things-up-but-wont-save-anything}

OpenAI fija los permisos de las conexiones directas en la nube. Su página de
ayuda
[Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461)
(consultada el 21/12/2026) indica soporte completo, incluido guardar, para
Business, Enterprise y Edu. En un espacio de trabajo Business, solo un
administrador o el propietario puede añadir palaia; en Enterprise y Edu, un
administrador puede permitir que lo hagan otros miembros. Añade la conexión
en la nube en [chatgpt.com](/connect/clients/chatgpt/).

Con un plan personal, también con Free y Go, usa la
[conexión de ChatGPT de escritorio](/connect/clients/codex/) desde un
ordenador que llegue a tu hub y pruébala en un chat local nuevo de Codex. Si
sigue sin guardar, comprueba que el conjunto de herramientas elegido permite
guardar. Con una clave de acceso, revisa también sus permisos y que el valor
de Authorization empiece por `Bearer `.

## «`palaia.local` no se resuelve en mi red» {#palaialocal-doesnt-resolve-on-my-network}

Primero comprueba la dirección: en una instalación con Docker es
`http://palaia.local:8420/`, con el puerto; sin `:8420`, el navegador llama a
una puerta de la máquina en la que palaia no responde. Si aun así no se abre,
es lo esperado en un par de configuraciones habituales: Docker Desktop en
macOS/Windows ejecuta los contenedores dentro de una máquina virtual oculta
más allá de la cual no llega este tipo de anuncio de red; un contenedor
arrancado con `-p 8420:8420` en Linux (en vez del comando para Linux de
[Instálalo](/install/), que comparte la red de la propia máquina) tampoco
llega más allá de la red propia de Docker; y algunos routers impiden que el
nombre pase entre redes separadas, como una Wi-Fi de invitados. Consulta
[Instálalo](/install/#finding-it-on-your-network-palaialocal) para ver
exactamente en qué configuraciones funciona. Siempre es una comodidad, nunca
un requisito: la dirección normal de tu hub (la muestra su registro de
arranque, y también el panel) siempre funciona. En un servidor configurado
con el comando de `get.palaia.ai`, usa en su lugar la dirección que mostró la
configuración (normalmente `http://palaia/`); a ese servidor se llega por tu
tailnet, no por este nombre.

## «¿Mi app de IA sigue usando palaia?» {#is-my-ai-app-still-using-palaia}

Abre **Apps de IA**. **Administrar palaia** lista cada conexión (cada clave de
acceso, y cada app que inició sesión con tu cuenta de palaia, con el nombre
que se dio a sí misma) con su **Última solicitud**: cuándo llegó a palaia por
última vez. *Aún sin solicitudes* significa que recibió su clave o inició
sesión, pero desde entonces no le ha pedido nada a palaia. palaia guarda este
momento como mucho una vez por minuto, así que justo después de un reinicio
puede ir hasta un minuto por detrás. Una app que quitaste por su lado
conserva su inicio de sesión en palaia hasta que caduca; su última solicitud
deja entonces de moverse.

## «¿Cómo sé que algo se guardó de verdad?» {#how-do-i-know-a-save-actually-happened}

Pregúntaselo directamente a la herramienta de IA: una bien conectada te dice
en una línea corta lo que ha guardado, justo después de guardarlo. Para
comprobarlo por tu cuenta, abre tu memoria en el panel, en **Memorias**: lo que
una app de IA apunta por su cuenta aparece primero en su carpeta `inbox` (arriba del todo en el
árbol, como **Por ordenar**) y se queda allí hasta que un paso en segundo
plano lo convierte en una nota en su sitio; ese paso funciona cuando eliges
un modelo en **Ajustes › Modelo** (consulta [Tu memoria](/memory/) para ver
qué hace). Si algo que esperabas que se guardara no aparece en ninguna
parte, lo más probable es que la herramienta no haya llamado a la acción de
guardar: merece la pena volver a la sección de
[Conecta tu IA](/connect/) sobre enseñarle a consultar y a guardar cosas por su
cuenta para esa herramienta.

## «Dos herramientas de IA que conecté no parecen saber lo mismo» {#two-ai-tools-i-connected-dont-seem-to-know-the-same-things}

Comprueba que las dos apuntan de verdad a la *misma* memoria: si tienes más
de una (trabajo y personal, por ejemplo), es fácil conectar por error cada
herramienta a una distinta. En el panel, **Apps de IA** › **Administrar
palaia** muestra el conjunto de herramientas de cada conexión, y en
**Ajustes › Avanzado** ves qué memorias incluye cada conjunto.

## «Tras la actualización a rc17, una app de IA ya no puede usar una credencial» {#after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential}

Las versiones anteriores no distinguían entre conjuntos de herramientas al
conceder una credencial a uno. En su primer arranque tras la actualización,
palaia conserva cada permiso cuando puede saber que se trata del mismo
conjunto de herramientas. Un permiso para un conjunto de herramientas que
desde entonces se borró o se volvió a crear ya no se usa. El **Resumen** del
panel lo indica en «palaia encontró esto al arrancar», con un botón a
**Ajustes › Credenciales**, y esa página lista cada credencial que hay que
volver a conceder en «Concede de nuevo estas credenciales». Abre allí la
credencial, marca el conjunto de herramientas en **Quién puede usarla ›
Conexiones de apps de IA** y guarda.

La misma actualización también deja de usar una clave de push de git
guardada que también nombra una herramienta conectada. En **Ajustes › Copias
de seguridad › Copiar notas a Git**, la memoria lo indica: haz clic en **Es
de esta copia** o en **Es de la herramienta**.

## «Claude muestra un icono genérico en vez del icono de palaia» {#claude-shows-a-placeholder-instead-of-palaias-icon}

Es cosa de Claude, y no afecta a la conexión. Claude toma el icono de un
conector personalizado del servicio de favicons de Google, a partir de las
dos últimas partes de su dirección. La dirección en la nube de palaia termina
en `ts.net`, el dominio de Tailscale, así que Claude busca `ts.net` y muestra
su icono genérico, como hace con todos los conectores con una dirección
`ts.net`. Claude todavía no lee el icono que anuncia el propio servidor
([anthropics/claude-ai-mcp#152](https://github.com/anthropics/claude-ai-mcp/issues/152)).

## ¿Sigues atascado? {#still-stuck}

El gestor de incidencias del proyecto es el sitio adecuado para todo lo que
no se trata aquí:
[github.com/byte5ai/palaia](https://github.com/byte5ai/palaia).
