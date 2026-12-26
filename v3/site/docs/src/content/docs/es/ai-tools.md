---
title: Usa las herramientas de IA en tu servidor de palaia
description: Deja que palaia ordene tu memoria con Claude Code, Codex, Antigravity o Grok Build, con la sesión iniciada en tu servidor con tu propio plan, o con una clave de API.
translated_from:
  _frontmatter: "5ffea00879"
  _intro: "c3093c8288"
  which-tools: "88c6d05752"
  install-and-sign-in-from-the-dashboard: "5f88e50b7f"
  what-palaia-never-touches: "a7cff2003f"
  what-runs-cost: "cb1d89c4c4"
  if-something-doesnt-work: "11aedf0fbc"
---

palaia puede archivar notas nuevas y ordenar tu memoria en segundo plano.
Para eso necesita un modelo. Lo mejor es una herramienta de IA que ya pagas,
con la sesión iniciada **en tu servidor de palaia** con tu propio plan. Una
clave de API también sirve, pero entonces pagas al proveedor por cada
ejecución.

Lo eliges en **Ajustes › Modelo**. Sin modelo, palaia simplemente no ordena;
todo lo demás funciona igual que antes. Hasta que elijas un modelo o respondas
«No ordenar», el Resumen te lo recuerda, y su botón **Configurar** abre
**Configurar el orden**: el modelo, luego cuándo ordenar cada memoria y
después qué pasa ahora. Si la herramienta de IA elegida tiene la sesión
cerrada o ya no está, o la clave de API alcanzó su límite mensual, el
Resumen te avisa, y **Arreglar** te lleva de vuelta al modelo.

## Qué herramientas {#which-tools}

| Herramienta | Inicio de sesión | Notas |
|---|---|---|
| Claude Code (Anthropic) | tu plan de Claude | pide 4 GB de memoria en el servidor |
| Codex (OpenAI) | tu plan de ChatGPT | necesita activado el inicio de sesión por dispositivo, consulta más abajo |
| Antigravity (Google) | tu cuenta de Google | el cierre de sesión se hace dentro del propio Antigravity |
| Grok Build (xAI) | tu plan de Grok | necesita un Linux más reciente (glibc 2.28 o posterior) |

Las cuatro funcionan en servidores Linux con procesadores Intel/AMD (x86-64)
o ARM (arm64), incluida una Raspberry Pi.

## Instalar e iniciar sesión desde el panel {#install-and-sign-in-from-the-dashboard}

Abre **Ajustes › Herramientas de IA**. Cada herramienta tiene una fila:

- **No instalada**: *Instalar* ejecuta el instalador oficial de la
  herramienta en tu servidor. Ves su salida mientras funciona.
- **Sin sesión iniciada**: *Iniciar sesión* abre una pequeña ventana de
  terminal que solo ejecuta el inicio de sesión de la propia herramienta. La
  herramienta muestra un enlace y a menudo un código. palaia convierte el
  enlace en un botón y muestra el código en grande con un botón para
  copiarlo: abre el enlace, inicia sesión con tu cuenta y escribe el código.
  Con Claude Code y Antigravity, el navegador muestra después un código que
  pegas de vuelta en la ventana de terminal.
  La ventana se cierra cuando termina el inicio de sesión, como mucho tras
  15 minutos.
- **Sesión iniciada**: la fila muestra tu plan. *Cerrar sesión* ejecuta el
  cierre de sesión de la propia herramienta.
- **Inicio de sesión sin comprobar**: palaia no pudo comprobar el inicio de
  sesión ahora mismo, por ejemplo porque la comprobación tardó demasiado.
  Puede que sí esté iniciada. *Comprobar de nuevo* vuelve a preguntar; hasta
  que esa comprobación funcione, no puedes elegir la herramienta como modelo
  de palaia.
- **Comprobando**: palaia se asegura de que la herramienta se puede limitar
  antes de ofrecerla (consulta más abajo). Se hace tras el primer inicio de
  sesión y tras cada actualización de la herramienta, y tarda hasta 5 minutos.
- **Comprobación sin terminar**: la comprobación se detuvo sin resultado, al
  agotar sus 5 minutos o al llegar al límite de uso de la herramienta. palaia
  lo intenta de nuevo a los 10 minutos; *Comprobar de nuevo* en la fila la
  inicia al momento.
- **No se puede usar**: en la comprobación, la herramienta hizo algo que se
  le había dicho que no hiciera. palaia no la ofrece.

**Codex:** antes de iniciar sesión, activa *device code sign-in* en los
ajustes de seguridad de tu cuenta de ChatGPT; si no, el inicio de sesión se
rechaza.

**Grok Build:** palaia mantiene su propio inicio de sesión de Grok separado
del que quizá ya uses en el servidor, porque solo así se puede limitar Grok.
Inicia sesión una vez desde el panel, aunque ya uses Grok allí: en la
ventana de inicio de sesión elige *Sign in with Grok* (con las flechas y
luego Intro) y abre el enlace; puede que la página diga Cursor. Por esa
elección, una app de IA no puede iniciar la sesión de Grok Build por ti.

**Desde tu app de IA:** una app a la que hayas permitido
[administrar palaia](/manage-palaia/) puede hacer lo mismo por ti. Pídele,
por ejemplo, que inicie la sesión de Claude Code: te da el enlace y el código
y, con Claude Code y Antigravity, te pide después el código que te muestra el
navegador. Nunca ve tu contraseña ni los datos de inicio de sesión de la
herramienta.

Si una [ruta de red](/network-route/) envía una herramienta por un proxy o un
nodo de salida, su fila dice si palaia puede bloquear cualquier otra salida a
internet. Una herramienta cuya ruta no funciona no se arranca.

Las filas solo aparecen si palaia se instaló con el instalador
(`get.palaia.ai`) o con la imagen para Raspberry Pi. Con Docker Compose,
Synology o una tienda de apps no hay nada en lo que iniciar sesión en el
servidor; usa allí una clave de API.

## Lo que palaia nunca toca {#what-palaia-never-touches}

- **Tus inicios de sesión.** Cada herramienta guarda su propio inicio de
  sesión donde siempre lo hace. palaia nunca pide, lee, copia ni guarda una
  contraseña, un token o una sesión de estas herramientas, y no se guarda ni
  se registra nada de la ventana de inicio de sesión.
- **Tus archivos y tus ajustes.** Cada ejecución arranca la herramienta en
  una carpeta vacía con todas sus capacidades integradas desactivadas: sin
  comandos, sin acceso a archivos, sin web, sin tus propios ajustes, plugins
  ni otras conexiones. Lo único que puede usar es tu memoria de palaia, con
  un pase que vale para esa única ejecución y solo para archivar y ordenar.
- **Nada que una herramienta no vaya a respetar.** Antes de usar una versión
  de una herramienta por primera vez, palaia le pide que ejecute un comando y
  escriba un archivo. Si pasa cualquiera de las dos cosas, esa herramienta no
  se ofrece. Esta comprobación cuesta una pequeña solicitud de tu plan por
  cada versión de la herramienta.

De esto se encarga un pequeño ayudante en el servidor. Lo configura el
instalador (puedes saltártelo con `PALAIA_NO_AI_TOOLS=1`; las siguientes
ejecuciones y actualizaciones lo recuerdan). Funciona con el usuario que
instaló palaia, así encuentra las herramientas en las que ese usuario ya ha
iniciado sesión; si instalas como `root`, funciona con su propio usuario sin
permisos especiales. En un servidor que palaia
[protegió](/install/#a-new-server) siempre funciona con su propio usuario:
las herramientas que tenías instaladas en tu cuenta se vuelven a instalar
para él, y el Resumen y esta página indican en cuáles tienes que volver a
iniciar sesión, porque tus propios inicios de sesión se quedan en tu cuenta.
No tiene ningún puerto de red; solo palaia puede hablar con él.

## Lo que cuestan las ejecuciones {#what-runs-cost}

- **Con tu plan:** nada extra. Pero cada ejecución cuenta para los mismos
  límites de uso que tu propio uso de la herramienta. Si se alcanza un
  límite, palaia se detiene limpiamente y lo vuelve a intentar más tarde.
- **Con una clave de API:** el proveedor cobra cada ejecución. palaia muestra
  el coste del mes en curso, calculado a partir de lo que informa el
  proveedor, y se detiene al llegar al límite mensual que hayas puesto.
  Compatibles: Anthropic, OpenAI, Google Gemini, xAI y cualquier servicio que
  hable la API de OpenAI (incluido un modelo que funcione en tu propio
  ordenador). La clave va al almacén de secretos cifrado de palaia y nunca se
  vuelve a mostrar. Si palaia no puede leer lo que ha gastado la clave, no
  hace ejecuciones con ella hasta que pueda, y **Ajustes › Modelo** lo
  indica.

## Si algo no funciona {#if-something-doesnt-work}

- **No hay filas en Ajustes › Herramientas de IA:** este palaia no tiene el
  ayudante. Vuelve a ejecutar el instalador con `PALAIA_NO_AI_TOOLS=0` o usa
  una clave de API.
- **El enlace de inicio de sesión no funciona:** los enlaces de inicio de
  sesión duran poco. Cierra la ventana y vuelve a empezar con *Iniciar
  sesión*.
- **La ventana de inicio de sesión se detuvo con un mensaje de demasiada
  salida:** un inicio de sesión que muestra mucho más texto del que muestra
  cualquier inicio de sesión se detiene. Vuelve a empezar con *Iniciar
  sesión*.
- **«No se puede usar»:** actualiza la herramienta (otra vez *Instalar*) y
  pulsa *Comprobar de nuevo*. Si sigue igual, usa otra herramienta o una
  clave de API.
