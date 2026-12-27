---
title: Conjuntos de herramientas y acceso
description: Hasta dónde llega tu memoria, quién puede iniciar sesión y qué puede hacer de verdad cada herramienta conectada.
translated_from:
  _frontmatter: "930463ee16"
  _intro: "4dba5b2f72"
  where-your-hub-can-be-reached-from: "ca81b2ba9e"
  who-can-sign-in: "cd2bfdc79b"
  what-each-connected-tool-can-do: "cb41f509cf"
  tool-sets: "5e1f560994"
  apps-that-sign-in-with-your-account: "7055ef7015"
  if-something-looks-wrong: "8f4a392543"
---

En esta página hay tres preguntas distintas, y ayuda mantenerlas separadas:
**desde dónde** se puede llegar a tu hub, **quién** puede iniciar sesión para
administrarlo y **qué** puede hacer cada herramienta conectada una vez
dentro.

## Desde dónde se puede llegar a tu hub {#where-your-hub-can-be-reached-from}

Se elige durante la configuración inicial y se puede cambiar después en el
panel, en **Ajustes › Acceso e inicio de sesión**:

- **Privado**: solo los dispositivos de tu propia red o VPN. Nada de fuera
  puede llegar a él, sin más. Es la opción segura por defecto, y la correcta
  si todas las herramientas de IA que usas también funcionan en tu propia
  máquina o red.
- **Nube**: las apps de IA pueden conectarse desde internet; el panel sigue
  siendo privado. Es para herramientas que se conectan desde el propio
  servicio de una empresa y no desde tu dispositivo (una app del móvil, un
  asistente en la web), que necesitan una dirección a la que puedan llegar de
  verdad. El inicio de sesión se activa en el mismo momento que esta opción;
  no hay forma de abrir tu memoria a internet sin él.
- **Público**: como Nube, pero además el propio panel de administración es
  accesible desde internet, no solo el punto de conexión de tu memoria. Antes
  de permitirlo se pasa una lista de comprobación más estricta, y es la
  opción correcta en menos casos que Nube: la mayoría de la gente que quiere
  llegar a su memoria desde internet no necesita además exponer el panel.

Elijas lo que elijas, [Conecta tu IA](/connect/) te dice, herramienta por
herramienta, qué necesita exactamente cada una para llegar a ti: a algunas
les basta con Privado, otras necesitan Nube activado.

## Quién puede iniciar sesión {#who-can-sign-in}

El propio panel (la pantalla donde exploras tu memoria, apruebas propuestas,
añades herramientas y cambias todo esto) tiene su propio inicio de sesión,
separado de lo que usa una herramienta de IA para conectarse. Durante la
configuración inicial se nombra a una persona como administradora, en el
mismo navegador. palaia tiene exactamente una cuenta así: para cambiar su
contraseña más adelante, ejecuta `palaia oauth set-password --username <name>`
donde funciona el hub (en Docker, pon `docker exec -it palaia` delante), o
conecta en su lugar un proveedor de inicio de sesión (GitHub, o el
OpenID Connect de tu empresa); entonces la lista de permitidos de ese
proveedor decide quién puede iniciar sesión.

## Lo que puede hacer cada herramienta conectada {#what-each-connected-tool-can-do}

Cada herramienta de IA que conectas recibe su propia conexión con nombre
(«Claude Code en mi portátil», «el asistente de la oficina»), en vez de una
contraseña compartida que usan todos. Cada una se puede limitar exactamente a
lo que necesita:

- Qué memoria o memorias puede ver, si tienes más de una.
- Si solo puede buscar cosas o también guardarlas y cambiarlas.

![La página de apps de IA: tres apps conectadas con su estado y su última petición y, debajo, las que aún puedes conectar](./images/access-apps.webp)

Esto importa sobre todo cuando una herramienta está en un sitio menos fiable
que tu propio portátil (un servicio compartido, algo que estás probando),
donde prefieres que pueda buscar cosas pero nunca escribir nada. Revocar una
conexión tiene efecto inmediato y no afecta a ninguna de las demás.

## Conjuntos de herramientas {#tool-sets}

Un conjunto de herramientas decide lo que ve una app de IA: qué memorias, qué
[complementos](/marketplace/) y si recibe las herramientas del bloc de notas
y de Telegram. Cada app se conecta a través de uno. Una app que no eligió
ninguno usa el conjunto de herramientas **default**, que incluye todas las
memorias; a la mayoría de las configuraciones les basta con ese.

Para crear otro, abre **Ajustes › Avanzado › Conjuntos de herramientas** y
haz clic en **Nuevo conjunto de herramientas**. Su nombre en la dirección
pasa a formar parte de la dirección de la app (`…/mcp/` seguido del nombre)
y no se puede cambiar después. En el conjunto de herramientas marcas:

- **Memorias que puede ver este conjunto de herramientas** y **Complementos
  que puede usar este conjunto de herramientas**.
- **Incluir las herramientas del bloc de notas**, para valores breves
  compartidos.
- **Incluir las herramientas de Telegram**, para que las apps con este
  conjunto de herramientas puedan enviar a través de tus bots, pero solo en
  los chats que [Telegram](/telegram/) permite a este conjunto de
  herramientas.
- En **Ocultar herramientas concretas**, cualquier herramienta que quieras
  quitar de la lista de la app.

Otras pantallas también reparten cosas por conjunto de herramientas: al
instalar un complemento (**Conjuntos de herramientas que lo reciben**,
visible en cuanto tienes más de uno) y al elegir quién puede usar una [credencial](/credentials/)
(**Quién puede usarla › Conexiones de apps de IA**). Cambiar un conjunto de
herramientas hace que las apps conectadas a él se vuelvan a conectar.

## Apps que inician sesión con tu cuenta {#apps-that-sign-in-with-your-account}

Las apps que se conectan desde internet, como Claude y ChatGPT, inician
sesión con tu cuenta de palaia en vez de usar una clave. Con el acceso en la
nube activado, Claude Code puede hacer lo mismo, a través de la dirección en
la nube de palaia (consulta [Claude Code CLI](/connect/clients/claude-code-cli/)).
Un inicio de sesión así no tiene clave que revocar. Cada app que inició
sesión figura como conectada en la página **Apps de IA**. Su panel dice
cuándo inició sesión o hizo su última petición y ofrece **Cerrar sesión**.
Después, la app ya no puede renovar su inicio de sesión y deja de leer y
guardar cuando caduca el actual, por defecto en un máximo de 15 minutos.

Una app solo mantiene la sesión iniciada si lo pidió al conectarse por
primera vez o si no indicó ningún método de inicio de sesión. Claude, Claude
Code, Codex y la extensión de Claude Desktop mantienen la sesión iniciada.
Una app que no lo pidió vuelve a iniciar sesión cada vez que caduca su
acceso, por defecto a los 15 minutos.

## Si algo no cuadra {#if-something-looks-wrong}

El estado de la conexión de una herramienta lo comprueban por separado esa
herramienta y tu hub, y las dos comprobaciones no siempre coinciden justo en
el momento de iniciar sesión: una herramienta puede decir «not connected»
durante un instante justo antes de conectarse bien.
[Solución de problemas y preguntas frecuentes](/troubleshooting/) trata esto
y otros detalles que conviene conocer de antemano.
