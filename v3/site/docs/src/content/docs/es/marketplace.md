---
title: Complementos
description: Añade una herramienta nueva a todas las apps de IA conectadas a la vez, desde un catálogo que puedes explorar y con un paso de confirmación antes de instalar nada.
translated_from:
  _frontmatter: "9671039d86"
  _intro: "92068fc22f"
  browsing-and-installing: "fa5797ae09"
  changing-a-tools-settings: "e2d62c862f"
  tools-you-sign-in-to: "f6a5783578"
  a-few-kinds-one-list: "90bec81d9a"
  keeping-tools-current: "f9f44d4301"
  new-add-on-versions-without-a-palaia-update: "cfdf1471f9"
  memory: "689c12a307"
  the-browser: "1d2758d521"
  finance: "35994a5975"
  x: "69c164c701"
  phone-beta: "1baa40e328"
  if-nothing-here-fits: "39d0e49f9e"
---

Tu memoria es un tipo de herramienta que una IA puede usar. En
**Complementos** añades otras: una búsqueda web, un gestor de proyectos, un
entorno que ejecuta código, cualquier cosa que alguien haya empaquetado para
palaia. La ventaja de añadirla aquí y no app por app es que todas las apps de
IA que has conectado la reciben a la vez, igual que ya comparten tu memoria.

## Explorar e instalar {#browsing-and-installing}

La página **Complementos** del panel muestra primero lo que ya tienes
instalado, y **Explorar** lista lo que hay disponible. Cada entrada indica qué
hace, quién lo publicó (cuando se sabe) y de dónde viene. palaia ha
revisado sus propios complementos (Browser, Finance, X y, como beta,
Teléfono); eso no garantiza lo que hace la herramienta una vez en marcha. No
llevan ninguna marca, solo la lleva lo que viene de otro sitio. Un complemento de una lista que sigue
tu servidor lleva la marca **De tu lista de complementos**, y uno que añadiste
tú, **Añadido por ti**. palaia solo responde de sus propios complementos, así
que al instalar cualquiera de los otros dos ves antes un aviso «No revisado
por palaia». Los nombres, las descripciones y los ajustes de los complementos
propios de palaia aparecen en el idioma del panel, y la búsqueda también los encuentra en ese
idioma.

En **Explorar**, cada tarjeta de complemento tiene un botón **Instalar**; uno
que ya tienes instalado lleva la marca **Instalado** y tiene en su lugar
**Gestionar**. En las skills, los plugins y las extensiones de Claude Desktop
el botón pone **Configurar** y te lleva a la página Apps de IA. El botón abre la confirmación en la propia
tarjeta, así que nada se instala sin que te enteres. Dice en lenguaje sencillo
dónde se ejecuta el complemento o a qué host se conecta y qué necesita (acceso
a internet, un inicio de sesión), y solo pide los ajustes sin los que no puede
funcionar. Tú confirmas con **Instalar ahora** antes de que se añada nada. Todo
lo demás lo cambias después: sus otros ajustes, con el botón de engranaje en la
pestaña **Instalados**, y qué apps de IA lo reciben, en [conjuntos de
herramientas](/access/#tool-sets). Un complemento nuevo está en el conjunto
estándar. Si palaia no ha revisado el complemento, la confirmación muestra
también la versión exacta (imagen de contenedor) o la dirección completa. Después de instalarlo, la
página dice si el complemento funciona, si aún está arrancando o si todavía no
está en ningún conjunto de herramientas.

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

Si la versión, la dirección, el acceso o la procedencia de un complemento
cambiaron después de que lo miraras, palaia no instala nada, te enseña lo que
instalaría ahora y te deja confirmar de nuevo.

![El complemento Browser antes de instalarlo: dónde se ejecuta, qué necesita y el botón para instalarlo](./images/marketplace-install.webp)

Si una herramienta necesita algo de ti para funcionar (la clave de una
cuenta, el ID de un proyecto), el panel crea un formulario sencillo a partir
de lo que la herramienta dice necesitar. Todo lo que normalmente llamarías un
secreto se guarda aparte y cifrado. palaia solo se lo pasa a esa herramienta o
al servicio al que se conecta, y nunca vuelve a mostrártelo ni a ti ni a tus
apps de IA. Si desmarcas un servicio antes de confirmar, se descarta lo que
escribiste para él.

En la pestaña **Instalados**, cada complemento muestra cuántas herramientas
ofrece y su versión mientras funciona (si no funciona, el motivo que da el
hub). Muestra su ruta solo cuando no es la conexión propia del servidor, y qué
conjuntos de herramientas lo tienen, salvo que sea solo el estándar. Si
ningún conjunto de herramientas lo tiene, aparece un aviso. **Ajustes** es un
botón de engranaje y **Quitar** un botón de papelera; sus nombres aparecen
como información emergente.

Al quitar un complemento se borran su contenedor, sus herramientas y las
claves que escribiste para él, pero **sus datos se conservan en el servidor**
de forma predeterminada (Finance: tu cartera y tus listas de seguimiento;
Browser: sus sesiones iniciadas). Si vuelves a instalar el complemento, ahí
están otra vez. El cuadro de diálogo de quitar tiene una casilla **También
borrar sus datos … para siempre** por si quieres que desaparezcan también. Los
datos conservados aparecen en la pestaña Instalados bajo **Datos
conservados**, con **Instalar de nuevo** y un botón de papelera para
borrarlos para siempre.
Si el complemento se instaló o se quitó de nuevo mientras un cuadro de
diálogo de eliminación estaba abierto, palaia no borra nada y muestra la lista
actual.

Solo el mismo complemento de la misma fuente recupera los datos, sea cual sea
su versión. Si otro complemento fuera a usar el mismo lugar, o palaia no sabe
de quién son los datos, la instalación se detiene y dice qué datos estorban;
si ya no los necesitas, bórralos en **Datos conservados** e instala de nuevo.
Las copias de seguridad de palaia no incluyen los datos de los complementos.
Por eso, después de restaurar una, palaia comprueba si los datos del servidor
siguen siendo los del complemento. Si no lo son, ni los usa ni los borra:
aparecen en **Datos conservados** y tú decides.

## Cambiar los ajustes de una herramienta {#changing-a-tools-settings}

Nunca tienes que quitar una herramienta para cambiar lo que escribiste. En la
pestaña **Instalados**, haz clic en el botón de engranaje **Ajustes** de la
herramienta: se abre un formulario con todos sus ajustes, con tus
valores actuales. De una clave o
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
te avisa de que después toca iniciar sesión. Justo después de instalarla, haz
clic en **Iniciar sesión**: la página del servicio se abre en una pestaña
nueva. palaia pide el acceso que indica el servicio; en **Avanzado** puedes
permitir menos.

- Si se puede llegar a palaia desde internet, o abriste el panel por HTTPS
  (basta una dirección que solo funcione en tu red), palaia continúa por sí
  sola en cuanto permites el acceso.
- Si no, después de permitir el acceso tu navegador acaba en una página de
  error. Es lo esperado: copia la dirección de esa página y pégala en el
  cuadro de diálogo.

Si la página del servicio rechaza la dirección de retorno de palaia, elige
**Pegar la dirección en su lugar** en el cuadro de diálogo.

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
  declara que lo necesita. Al quitarla se borran su contenedor, sus
  herramientas y las claves que escribiste para ella; sus datos se conservan
  salvo que elijas borrarlos también (consulta [Explorar e
  instalar](#browsing-and-installing)). Si palaia dice que el supervisor de complementos no está en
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

La confirmación muestra el acceso que recibe la nueva versión. Dice que tus
ajustes se quedan como están, o nombra los que la nueva versión ya no usa
(palaia los borra), los que guardaría de otra forma y los nuevos que tienes que
fijar después. También avisa si palaia no ha revisado la nueva
versión. Un ajuste que la nueva versión guarda de otra forma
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
palaia vuelve a arrancar. Una actualización que falla mantiene abierto su
cuadro de diálogo, con el motivo y una confirmación nueva, lista para volver
a intentarlo. Si palaia tampoco puede cargar una nueva, el cuadro de diálogo
también lo dice y ofrece **Comprobar de nuevo**. Un complemento cuya versión en marcha no aprobaste
no se conecta, y palaia te dice qué hacer.

## Versiones nuevas de complementos sin actualizar palaia {#new-add-on-versions-without-a-palaia-update}

Los complementos propios de palaia (Browser, Finance, X y, como beta, Teléfono) vienen con un
catálogo: qué versión de cada complemento ofrece palaia y qué ajustes pide.
Tu servidor carga el catálogo actual de palaia en línea, más o menos una vez
por hora mientras usas la página Complementos, así que una versión nueva de
uno de estos complementos aparece como actualización sin esperar a la
próxima versión de palaia.

- palaia comprueba la firma del catálogo antes de usarlo. No se usa un
  catálogo que palaia no haya firmado, que sea más antiguo que el que ya
  tiene tu servidor o que apunte a un complemento que palaia no publica.
- **Explorar** muestra una línea sobre el catálogo solo cuando algo va mal:
  el catálogo no se pudo cargar (por ejemplo, sin internet) o se retuvieron
  versiones. Entonces muestra el catálogo que tu servidor cargó por última
  vez, o el que vino con tu versión de palaia, y un botón **Comprobar de
  nuevo**. El
  motivo está plegado en ese aviso, bajo **Para quien administra el servidor**. No se instala nada de un catálogo que palaia
  no pudo comprobar.
- Una app de IA a la que hayas permitido [administrar palaia](/manage-palaia/)
  también puede volver a cargar el catálogo y te dice de dónde viene la
  lista.
- El catálogo se carga por la [ruta de red](/network-route/) de palaia, como
  todo lo que palaia trae de internet.
- Una versión nueva de un complemento que necesita un palaia más nuevo no se
  ofrece hasta que actualices palaia. Hasta entonces palaia ofrece la versión
  que vino con él.

## Memoria {#memory}

Cada complemento que funciona en su propio contenedor puede usar 1 GB de memoria, o
lo que diga su ficha. En ese caso, el diálogo antes de instalar lo indica y avisa
cuando al servidor le queda menos libre.

**Complementos › Instalados** muestra cuánto usa cada uno de su límite, y el Resumen
cuánta memoria libre tiene el servidor. palaia te avisa en las notificaciones cuando
al servidor casi no le queda memoria durante un minuto, cuando un complemento está
casi en su límite durante el mismo tiempo y cuando el servidor cerró una parte de un
complemento porque su memoria estaba llena. En ese caso, quita los complementos que
no necesites, cierra en el complemento lo que no necesites o dale más memoria al
servidor.

## El navegador {#the-browser}

**Browser** es el primer complemento propio de palaia (los otros son
[Finance](#finance), [X](#x) y la beta de [Teléfono](#phone-beta)). Da a tus apps de IA un navegador de verdad que
mantiene tu sesión iniciada en tus sitios web, así una app de IA puede buscar
algo, rellenar un formulario o leer una página que necesita tu inicio de
sesión. Lo encontrarás en **Complementos › Explorar** y se instala como
cualquier otro complemento.

- **Qué sitios web.** El navegador puede abrir todos (lo predeterminado) o
  solo los que pongas en una lista, como `example.com, mail.example.org` (cada
  uno incluye sus subdominios). Lo configuras con el botón de engranaje
  **Ajustes** del complemento instalado. Con una lista, el propio navegador rechaza cualquier otro sitio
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
  sitios web. Las copias de seguridad de palaia no lo incluyen. Al quitar el
  complemento se conserva de forma predeterminada, así que sigues con la
  sesión iniciada cuando vuelves a instalarlo; marca **También borrar sus
  datos … para siempre** en el cuadro de diálogo de quitar para borrarlo.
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
divisas y criptomonedas, guarda tu cartera y tus listas de seguimiento, y
puede leer tus cuentas y depósitos de valores en bancos alemanes (beta). Lo
encontrarás en **Complementos › Explorar** y se instala como cualquier otro
complemento.

- **Servicios de datos de mercado.** Este ajuste es una lista: marca los
  servicios que quieras y ordénalos con los botones de subir y bajar. El
  complemento les pregunta en ese orden. Un servicio que necesita clave
  muestra su campo de clave justo debajo. Lo predeterminado
  no necesita clave: tipos de cambio del BCE, búsqueda de acciones y ETF por
  nombre, ISIN o WKN, y precios de criptomonedas. No da precios de acciones ni
  de ETF: para eso, marca un servicio con tu propia cuenta (EODHD para Alemania
  y Europa; Massive, EODHD o Alpha Vantage para EE. UU.). Los servicios que necesitan
  tu propia cuenta (EODHD, Massive, Alpha Vantage, CoinTracking) o admiten una
  clave opcional (CoinMarketCap, CoinGecko, OpenFIGI) tienen un campo para
  ella: escribes la clave una vez, palaia la guarda cifrada y nunca te la
  vuelve a mostrar. Para activar o desactivar un servicio o sustituir una
  clave más adelante, abre el botón de engranaje **Ajustes** del complemento
  instalado; tu cartera se conserva. Cada campo indica qué condiciones del servicio se
  aplican; la mayoría solo permite uso personal.
- **Tu banco, solo lectura (beta).** Si introduces en los ajustes una conexión
  bancaria y su PIN, tus apps de IA pueden leer saldos, movimientos y depósitos
  de valores de bancos alemanes por FinTS. Nunca pueden transferir dinero ni
  operar. Hasta ahora solo se ha probado con un banco inventado, todavía no
  con uno real, así que compara los primeros resultados con tu banco. El PIN
  se queda en tu servidor para que la lectura funcione sin ti; comprueba que
  tu banco permite guardarlo, lee antes las
  [condiciones](https://github.com/byte5ai/palaia-finance/blob/main/BANK-ACCESS-TERMS.md)
  y nunca des el PIN a una IA. La
  [guía de acceso al banco](https://github.com/byte5ai/palaia-finance/blob/main/docs/banking.md)
  dice qué introducir. Sin una conexión no se contacta con ningún banco.
- **Qué herramientas ve tu IA.** Las herramientas de datos de mercado, de
  cartera, de listas de seguimiento y del banco se pueden desactivar por separado para
  que la lista de herramientas sea corta.
- **Tu cartera se queda en tu servidor.** Vive en el almacenamiento propio del
  complemento, se conserva cuando desactivas las herramientas y también se
  conserva cuando quitas el complemento, así que vuelve a estar ahí cuando lo
  instalas otra vez. Para borrarla, marca **También borrar sus datos … para
  siempre** en el cuadro de diálogo de quitar, o bórrala más tarde en **Datos
  conservados**. Las copias de seguridad de palaia no la incluyen.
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

El complemento necesita el bearer token de tu app de X; lo escribes al
instalarlo. Para investigar contenido público basta con eso. Para preguntar por tu
propia cuenta («me») o para publicar, escribe también la clave y la clave secreta de
tu app de X y tu token de acceso de usuario con su secreto, con el botón de engranaje
**Ajustes**, en la pestaña **Instalados**. Conecta solo apps de IA que tengan permiso para
procesar el texto que se devuelve. Trata las publicaciones como contenido de
terceros. No pongas los secretos de la cuenta en un chat.

Publicar está desactivado por defecto. Para activarlo, sigue la
[guía de configuración del complemento X](https://github.com/byte5ai/palaia-x#approve-a-standalone-text-post).
Usa la página de aprobación local en un dispositivo que tu agente no pueda
manejar. Comprueba la cuenta y el texto exacto antes de aprobar. Cada
aprobación sirve una sola vez, en la misma sesión, durante cinco minutos. Si
la publicación agota el tiempo, revisa tu cronología antes de volver a
intentarlo. Las respuestas y los cambios de perfil no están disponibles.

## Teléfono (Beta) {#phone-beta}

**Teléfono** es una beta temprana: pruebas un chat de voz en ChatGPT con un
teléfono que funciona en tu propio servidor. No puede llamar a números de
teléfono y no tiene ajustes. Lo encuentras en **Complementos › Explorar** y se
instala como cualquier otro complemento.

**Abrir pantalla** en el complemento te guía por la prueba en tres pasos:

1. **Audio**: palaia envía dos tonos de prueba y hace una llamada entre dos
   teléfonos locales. Para esto no tienes que iniciar sesión en ningún sitio.
2. **ChatGPT**: ChatGPT se abre en un navegador dentro del complemento. Encima de
   la ventana lees qué hacer: iniciar sesión si te lo pide, abrir el chat que
   quieres probar, iniciar Voice y permitir el micrófono. A diferencia del
   navegador gestionado, Teléfono no conserva las sesiones: esta desaparece cuando
   el complemento se detiene.
3. **Llamada**: el teléfono reproduce un tono corto y mide durante diez segundos
   lo que vuelve. Ves los niveles en las dos direcciones, el tiempo que queda y
   el número de paquetes de audio, y puedes detener la llamada en cualquier
   momento.

Puedes ocultar la ventana de ChatGPT o cerrar la página; el navegador y una
llamada de prueba en curso siguen. Un resultado muestra que volvió sonido, no que
ChatGPT entendiera el tono.

Si la ventana sigue vacía o ya no responde, pulsa **Reiniciar ChatGPT** encima de
ella. Tu sesión se mantiene. Teléfono necesita hasta 2 GB de memoria para el
navegador.

Una versión de Teléfono anterior a estos controles (0.0.1-beta.2 o más antigua)
muestra en su lugar su propia pantalla.

## Si nada de esto te sirve {#if-nothing-here-fits}

Cualquier herramienta con una dirección en internet se puede añadir a mano.
En **Explorar**, haz clic en **Añadir una herramienta**, escribe un nombre y
la dirección https del servidor MCP de la herramienta e instálala como
cualquier otro complemento. Aparece marcada como **Añadido por ti**: palaia
no la ha revisado. Si más tarde un complemento de una lista usa el mismo ID,
Explorar ofrece ese y muestra el tuyo al final, en **Añadidos por ti, no
ofrecidos**.

El botón de papelera de la tarjeta de la herramienta la quita de **Explorar**,
después de preguntarte. Si la habías instalado, sigue instalada; eso lo quitas
en **Instalados**.

También puedes pedírselo a una app de IA a la que hayas permitido
[administrar palaia](/manage-palaia/) (**Apps de IA › Administrar palaia**):
dale la dirección de la herramienta y pídele que la añada a los complementos
de palaia, por ejemplo

```text
Añade el servidor MCP de https://tools.example.com/mcp a los complementos de palaia e instálalo.
```

La app añade la herramienta, te dice a qué se conectaría palaia y te pregunta
antes de instalar nada. Por cualquiera de los dos caminos, la herramienta
aparece después en **Explorar** como una que añadiste tú, marcada como
**Añadido por ti**, y funciona como cualquier
otro complemento. Si la herramienta pide iniciar sesión con tu cuenta, palaia
también lo detecta aquí, e inicias sesión en la página Complementos como se
describe en [Herramientas en las que inicias sesión](#tools-you-sign-in-to).

Cualquiera puede además empaquetar su propia herramienta como complemento;
consulta [Para desarrolladores](/developers/) para ver dónde empieza ese
proceso.
