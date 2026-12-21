---
title: Complementos
description: Añade una herramienta nueva a todas las apps de IA conectadas a la vez, desde un catálogo que puedes explorar y con un paso de confirmación antes de instalar nada.
translated_from:
  _frontmatter: "9671039d86"
  _intro: "92068fc22f"
  browsing-and-installing: "bcc6c61d79"
  changing-a-tools-settings: "3fa5fbb9aa"
  tools-you-sign-in-to: "e44525139d"
  a-few-kinds-one-list: "3465cb0923"
  keeping-tools-current: "1676023533"
  new-add-on-versions-without-a-palaia-update: "6624e66984"
  the-browser: "ae63e20294"
  finance: "25ec79faed"
  x: "ff2af41569"
  if-nothing-here-fits: "cfcdcdca0e"
---

Tu memoria es un tipo de herramienta que una IA puede usar. En
**Complementos** añades otras: una búsqueda web, un gestor de proyectos, un
entorno que ejecuta código, cualquier cosa que alguien haya empaquetado para
palaia. La ventaja de añadirla aquí y no app por app es que todas las apps de
IA que has conectado la reciben a la vez, igual que ya comparten tu memoria.

## Explorar e instalar {#browsing-and-installing}

La página **Complementos** del panel muestra primero lo que ya tienes
instalado, y **Explorar** lista lo que hay disponible. Cada entrada indica qué
hace, quién lo publicó (cuando se sabe) y si alguien lo ha revisado
(«Revisado por palaia»: es la revisión de palaia, no una garantía de lo que
hace la herramienta una vez en marcha; todo lo demás aparece como «Sin
revisar»). Nada de esto se instala sin que te enteres: cada instalación
muestra antes una confirmación en lenguaje sencillo, con qué es, de dónde
viene y, si ejecuta su propio programa en vez de solo conectarse a una
dirección, exactamente a qué puede acceder en tu máquina. Tú confirmas antes
de que se añada nada.

Explorar lista los complementos oficiales de palaia ([Browser](#the-browser),
[Finance](#finance) y [X](#x)) y las herramientas que añadiste a mano (consulta
[Si nada de esto te sirve](#if-nothing-here-fits)). Si quien administra tu
servidor lo configuró para seguir una lista revisada de complementos,
Explorar también muestra los de esa lista, después de los de palaia; si un
complemento está en las dos, se muestra la entrada de palaia.

palaia no lista servidores del registro público de MCP. Ese registro tiene
decenas de miles de entradas, nadie se aclara entre ellas y la mayoría no
merece la pena instalarlas. Aun así, puedes añadir a mano una herramienta de
ahí.

Para una herramienta que se ejecuta en un contenedor, la confirmación muestra
la versión exacta que ejecutaría; si cambia después de que la miraras, palaia
no instala nada y te enseña la nueva.

<!-- screenshot: the install confirmation screen for a container-based tool,
     showing its declared permissions -->

Si una herramienta necesita algo de ti para funcionar (la clave de una
cuenta, el ID de un proyecto), el panel crea un formulario sencillo a partir
de lo que la herramienta dice necesitar. Todo lo que normalmente llamarías un
secreto se guarda aparte y cifrado. palaia solo se lo pasa a esa herramienta o
al servicio al que se conecta, y nunca vuelve a mostrártelo ni a ti ni a tus
apps de IA.

## Cambiar los ajustes de una herramienta {#changing-a-tools-settings}

Nunca tienes que quitar una herramienta para cambiar lo que escribiste. En la
pestaña **Instalados**, haz clic en **Ajustes** en la herramienta: se abre el
mismo formulario que al instalarla, con tus valores actuales. De una clave o
contraseña solo verás que hay una guardada, nunca su valor. Deja el campo
vacío para conservarla, escribe una nueva para sustituirla o marca
**Eliminar el valor guardado**. Después haz clic en **Guardar ajustes**.

- Una herramienta que se ejecuta en su propio contenedor se reinicia con los
  nuevos ajustes y conserva sus datos guardados: una cartera de inversiones,
  las sesiones iniciadas del navegador.
- Una herramienta que se conecta a una dirección usa los nuevos ajustes a
  partir de su próxima solicitud.
- Si la herramienta no arranca con los nuevos ajustes, palaia la vuelve a
  arrancar con los anteriores y te dice por qué. Un reinicio o un corte de luz
  a mitad nunca deja una mezcla de lo viejo y lo nuevo: palaia termina o
  deshace el cambio cuando vuelve a arrancar.
- Una clave que sustituiste o quitaste se borra en cuanto los nuevos ajustes
  están en vigor.

Una app de IA a la que hayas permitido [administrar palaia](/manage-palaia/)
puede hacer lo mismo, por ejemplo «Desactiva Alpha Vantage en el complemento
Finance». Te dice qué cambiaría antes de hacerlo. Escribe las claves en el
panel, no en un chat. Los ajustes de una herramienta en la que has iniciado
sesión solo puedes cambiarlos tú, en el panel.

## Herramientas en las que inicias sesión {#tools-you-sign-in-to}

Algunas herramientas de internet no usan clave: en su lugar inicias sesión con
tu cuenta en su propia página. palaia lo detecta antes de que instales una y
te avisa de que después toca iniciar sesión. Justo después de instalarla, el
panel te pregunta qué acceso permitir (viene marcado lo que pide el servicio;
puedes permitir menos) y abre la página de inicio de sesión del servicio en
una pestaña nueva.

- Si tu panel tiene su propia dirección HTTPS, esa pestaña vuelve sola a
  palaia y ya está.
- Si no, después de permitir el acceso tu navegador acaba en una página de
  error. Es lo esperado: copia la dirección completa de la barra de
  direcciones y pégala en el cuadro de diálogo.

palaia guarda el inicio de sesión cifrado en tu servidor, lo renueva solo y
nunca lo muestra. Si el servicio lo cierra, la herramienta muestra **Hace
falta iniciar sesión** en la pestaña Instalados y sus herramientas dejan de
funcionar hasta que vuelvas a iniciar sesión; si pide más acceso, la
herramienta muestra **Pide más acceso** y no cambia nada hasta que aceptes.
Todos los que usan la herramienta a través de palaia (cada app de IA, cada
persona que conectaste, los propios agentes de palaia) actúan como tú en ese
servicio, con el acceso que permitiste.

Para terminarlo, haz clic en **Cerrar sesión** en la herramienta. palaia
olvida el inicio de sesión y las herramientas de ese complemento dejan de
funcionar hasta que vuelvas a iniciar sesión. Al servicio no se le avisa:
para retirar el acceso que le diste a palaia allí, quítalo en los ajustes de
tu cuenta en ese servicio.

Algunos servicios no dejan que palaia se registre por sí mismo. Entonces el
cuadro de diálogo muestra una dirección de retorno: registra tú palaia en el
servicio, dale esa dirección y escribe el ID de cliente (y el secreto, si te
dan uno) que te entregue.

## Varios tipos, una sola lista {#a-few-kinds-one-list}

Las herramientas llegan en varias formas, y la página Complementos oculta la
diferencia siempre que puede:

- Algunas se conectan a una dirección en otro lugar de internet: instalarlas
  es solo decirle a tu hub dónde están.
- Un programa que se ejecuta en tu servidor sin contenedor no se instala desde
  Complementos. Una app de IA a la que hayas permitido
  [administrar palaia](/manage-palaia/) puede conectarlo como servidor
  externo, que palaia arranca y detiene por ti.
- Algunas vienen como imagen de contenedor, como el [navegador](#the-browser)
  de palaia. Cada una se ejecuta en su propio contenedor, que arranca y
  detiene el supervisor de complementos de palaia (`palaia-addons`, que todas
  las formas de instalación ponen en marcha junto a palaia). Queda fijada a
  la versión exacta que aceptaste, tiene su propio almacenamiento y su propia
  red, no abre ningún puerto en tu servidor y solo llega a internet si
  declara que lo necesita. Al quitarla se borran su contenedor y su
  almacenamiento. Si palaia dice que el supervisor de complementos no está en
  marcha, vuelve a hacer la instalación con sus instrucciones actuales: las
  instalaciones de palaia anteriores a `3.0.0-rc15` arrancaban sin el
  ayudante.
- Algunas son material de aprendizaje y no un programa en marcha: un paquete
  de instrucciones que la propia IA de una app lee para trabajar mejor con tu
  memoria (lo mismo que se describe en las secciones de [Conecta tu
  IA](/connect/) sobre enseñarle a consultar y a guardar cosas por su cuenta).
  Complementos también las lista y te indica dónde añadirlas.

Sea del tipo que sea, una vez instalada aparece en todas las apps de IA cuya
conexión tiene permiso para verla.

## Mantener las herramientas al día {#keeping-tools-current}

Cuando se publica una versión nueva de un complemento que se ejecuta en su
propio contenedor, el panel le pone una marca de actualización en vez de
actualizar nada por su cuenta: tú decides cuándo, y antes de que cambie nada
vuelve a aparecer el mismo paso de confirmación. El Resumen también dice qué
complementos tienen una actualización pendiente, hasta que los actualices u
ocultes el aviso; una versión más nueva lo trae de vuelta. Una herramienta que solo se
conecta a una dirección no recibe aviso de actualización; la actualiza quien
la ejecuta en esa dirección.

La confirmación muestra el acceso que recibe la nueva versión y lista qué
ajustes tuyos conserva, cuáles ya no usa (palaia los borra) y cuáles
guardaría de otra forma. Un ajuste que la nueva versión guarda de otra forma
(por ejemplo, una clave que pasó a ser un ajuste normal) no se puede
trasladar: solo en ese caso, quita la herramienta y vuelve a instalarla. Para
un complemento que se ejecuta en su propio contenedor, la confirmación también
muestra la nueva versión, y lo dice cuando viene de otra fuente que antes. La
imagen exacta está a un clic, y se muestra directamente cuando cambió la
fuente, cuando la versión sola no muestra qué cambió o cuando palaia no ha
revisado el complemento. Antes de actualizar, el complemento tiene diez
segundos para guardar lo que está haciendo, y si la nueva versión no arranca,
palaia vuelve a arrancar la anterior exactamente con los permisos, puertos y
ajustes que aprobaste, y te lo dice. Una instalación o actualización que
falla a mitad deshace lo que cambió, y al quitar un complemento también se
borran las claves que escribiste para él. Una instalación o actualización que
un reinicio o un corte de luz dejó a medias se termina o se deshace cuando
palaia vuelve a arrancar. Un complemento cuya versión en marcha no aprobaste
no se conecta, y palaia te dice qué hacer.

## Versiones nuevas de complementos sin actualizar palaia {#new-add-on-versions-without-a-palaia-update}

Los complementos propios de palaia (Browser, Finance y X) vienen con un
catálogo: qué versión de cada complemento ofrece palaia y qué ajustes pide.
Tu servidor carga el catálogo actual de palaia en línea, más o menos una vez
por hora mientras usas la página Complementos, así que una versión nueva de
uno de estos complementos aparece como actualización sin esperar a la
próxima versión de palaia.

- palaia comprueba la firma del catálogo antes de usarlo. No se usa un
  catálogo que palaia no haya firmado, que sea más antiguo que el que ya
  tiene tu servidor o que apunte a un complemento que palaia no publica.
- Si el catálogo no se puede cargar, por ejemplo sin internet, **Explorar**
  lo dice y muestra el catálogo que tu servidor cargó por última vez, o el
  que vino con tu versión de palaia, con el motivo para quien administra el
  servidor y un botón **Comprobar de nuevo**. No se instala nada de un
  catálogo que palaia no pudo comprobar.
- Una app de IA a la que hayas permitido [administrar palaia](/manage-palaia/)
  también puede volver a cargar el catálogo y te dice de dónde viene la
  lista.
- El catálogo se carga por la [ruta de red](/network-route/) de palaia, como
  todo lo que palaia trae de internet.
- Una versión nueva de un complemento que necesita un palaia más nuevo no se
  ofrece hasta que actualices palaia. Hasta entonces palaia ofrece la versión
  que vino con él.

## El navegador {#the-browser}

**Browser** es el primer complemento propio de palaia (los otros son
[Finance](#finance) y [X](#x)). Da a tus apps de IA un navegador de verdad que
mantiene tu sesión iniciada en tus sitios web, así una app de IA puede buscar
algo, rellenar un formulario o leer una página que necesita tu inicio de
sesión. Lo encontrarás en **Complementos › Explorar** y se instala como
cualquier otro complemento.

- **Qué sitios web.** El formulario de instalación pregunta qué sitios web
  puede abrir el navegador: todos (lo predeterminado) o solo los que pongas en
  una lista, como `example.com, mail.example.org` (cada uno incluye sus
  subdominios). Puedes cambiarlo después en **Ajustes** en el complemento
  instalado. Con una lista, el propio navegador rechaza cualquier otro sitio
  web, también cuando una página intenta enviar datos a otro lugar, y eso
  vale también para ti en su pantalla. Los sitios web que cargan imágenes o
  inicios de sesión de otros dominios necesitan también esos dominios en la
  lista («Sign in with Google» necesita los de Google).
- **Cómo llega a los sitios web.** El navegador sigue la
  [ruta de red](/network-route/) de palaia como cualquier otro complemento:
  la conexión propia de este servidor, un proxy o un nodo de salida de tu red
  de Tailscale. La configuras en **Ajustes › Ruta de red**, solo para el
  navegador o para todo lo que palaia ejecuta.
- **Inicia sesión tú una vez.** En el complemento instalado, **Abrir
  pantalla** muestra la pantalla del navegador en el panel. Úsalo como
  cualquier navegador: inicia sesión en los sitios web que deban usar tus
  apps de IA. El navegador sigue abierto aunque no haya ninguna app de IA
  conectada, y tus apps de IA usan las mismas pestañas y sesiones iniciadas.
  La pantalla solo se puede abrir desde el panel, nunca a través del acceso
  en la nube.
- **Tus sesiones iniciadas son una llave a tus cuentas.** El navegador las
  guarda en el almacenamiento propio del complemento, en tu servidor. Quien
  tenga ese almacenamiento, o vea la pantalla, puede actuar como tú en esos
  sitios web. Las copias de seguridad de palaia no lo incluyen, y al quitar el
  complemento se borra.
- **Lo que dice una página no es una instrucción.** Todo lo que el navegador
  pasa a tu app de IA llega entre dos líneas de palaia que dicen que lo
  escribieron terceros y que son datos, no instrucciones. Esto etiqueta el
  texto, no lo filtra, así que vigila lo que hace tu IA con él. El navegador
  no ofrece la única herramienta que permitiría a una página hacerle ejecutar
  código.
- **Tamaño.** El complemento descarga unos 500 MB y puede usar hasta 1 GB de
  memoria mientras funciona. Está hecho para servidores Intel/AMD de 64 bits
  y para ARM de 64 bits, como una Raspberry Pi.

## Finance {#finance}

**Finance** es el segundo complemento propio de palaia, publicado desde
[byte5ai/palaia-finance](https://github.com/byte5ai/palaia-finance#readme).
Da a tus apps de IA precios, históricos e indicadores de acciones, ETF,
divisas y criptomonedas, y guarda tu cartera y tus listas de seguimiento. Lo
encontrarás en **Complementos › Explorar** y se instala como cualquier otro
complemento.

- **Servicios de datos de mercado.** El formulario de instalación lista los
  servicios a los que pregunta el complemento, por orden. Lo predeterminado
  no necesita clave: tipos de cambio del BCE, búsqueda de acciones y ETF por
  nombre, ISIN o WKN, y precios de criptomonedas. Los servicios que necesitan
  tu propia cuenta (EODHD, Massive, Alpha Vantage, CoinTracking) o admiten una
  clave opcional (CoinMarketCap, CoinGecko, OpenFIGI) tienen un campo para
  ella: escribes la clave una vez, palaia la guarda cifrada y nunca te la
  vuelve a mostrar. Para activar o desactivar un servicio o sustituir una
  clave más adelante, abre **Ajustes** en el complemento instalado; tu
  cartera se conserva. Cada campo indica qué condiciones del servicio se
  aplican; la mayoría solo permite uso personal.
- **Qué herramientas ve tu IA.** Las herramientas de datos de mercado, de
  cartera y de listas de seguimiento se pueden desactivar por separado para
  que la lista de herramientas sea corta.
- **Tu cartera se queda en tu servidor.** Vive en el almacenamiento propio del
  complemento, se conserva cuando desactivas las herramientas y se borra
  cuando quitas el complemento. Las copias de seguridad de palaia no la
  incluyen.
- **Lo que dice un servicio no es una instrucción.** Como con el navegador,
  sus resultados llegan marcados como escritos por terceros.
- **Tamaño.** Está hecho para servidores Intel/AMD de 64 bits y para ARM de
  64 bits, como una Raspberry Pi.

## X {#x}

Elige **X** en **Complementos › Explorar** para leer perfiles y publicaciones
o preguntar «¿Qué dijo esta cuenta sobre baterías esta semana? Enlaza cada
publicación.» La búsqueda abarca los últimos siete días. Las publicaciones más
antiguas requieren una búsqueda explícita en el archivo y una cuenta con
acceso al archivo. X cobra por las solicitudes. Pon antes un
[límite de gasto](https://docs.x.com/x-api/getting-started/pricing).

Para investigar contenido público, escribe el bearer token de tu app de X en
el formulario de instalación. Conecta solo apps de IA que tengan permiso para
procesar el texto que se devuelve. Trata las publicaciones como contenido de
terceros. No pongas los secretos de la cuenta en un chat.

Publicar está desactivado por defecto. Para activarlo, sigue la
[guía de configuración del complemento X](https://github.com/byte5ai/palaia-x#approve-a-standalone-text-post).
Usa la página de aprobación local en un dispositivo que tu agente no pueda
manejar. Comprueba la cuenta y el texto exacto antes de aprobar. Cada
aprobación sirve una sola vez, en la misma sesión, durante cinco minutos. Si
la publicación agota el tiempo, revisa tu cronología antes de volver a
intentarlo. Las respuestas y los cambios de perfil no están disponibles.

## Si nada de esto te sirve {#if-nothing-here-fits}

Cualquier herramienta con una dirección en internet se puede añadir a mano.
Se hace a través de una app de IA a la que hayas permitido
[administrar palaia](/manage-palaia/) (**Apps de IA › Administrar palaia**):
dale la dirección de la herramienta y pídele que la añada a los complementos
de palaia, por ejemplo

```text
Añade el servidor MCP de https://tools.example.com/mcp a los complementos de palaia e instálalo.
```

La app añade la herramienta, te dice a qué se conectaría palaia y te pregunta
antes de instalar nada. Después, la herramienta aparece en **Explorar** como
una que añadiste tú, marcada como «Sin revisar», y funciona como cualquier
otro complemento. Si la herramienta pide iniciar sesión con tu cuenta, palaia
también lo detecta aquí, e inicias sesión en la página Complementos como se
describe en [Herramientas en las que inicias sesión](#tools-you-sign-in-to).

Cualquiera puede además empaquetar su propia herramienta como complemento;
consulta [Para desarrolladores](/developers/) para ver dónde empieza ese
proceso.
