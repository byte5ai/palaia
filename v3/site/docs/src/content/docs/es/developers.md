---
title: Para desarrolladores
description: El formato de archivo, el protocolo de conexión y el SDK para crear tu propia herramienta; el detalle técnico que el resto de esta guía se salta.
translated_from:
  _frontmatter: "61536d2d7d"
  _intro: "da442d95c5"
  the-memorys-file-format: "9b6a2b522c"
  the-connection-protocol: "6304184cfc"
  building-an-add-on: "6dfe84fe57"
  automating-and-reacting-to-activity: "6796d0fde8"
  coming-from-the-previous-version: "688320bcfd"
  running-the-server-yourself: "5a5ded3de3"
---

El resto de este sitio está escrito a propósito para quien usa palaia. Esta
página es la excepción: es para quien desarrolla sobre palaia, lo amplía o
simplemente tiene curiosidad por saber qué pasa de verdad bajo las
explicaciones sencillas del resto del sitio.

## El formato de archivo de la memoria {#the-memorys-file-format}

Lo que esta guía llama una memoria es lo que la documentación técnica llama
un `vault`: una carpeta de archivos Markdown con un pequeño bloque YAML al
principio de cada uno, notas que se enlazan entre sí por su nombre con
`[[Note name]]`, y todo ello versionado con `git`. El formato completo y
normativo (cada campo, cada regla que hace válido un archivo) está en el
repositorio:

- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs): el
  formato en sí está especificado por completo en el archivo llamado
  `vault-format.md` de esa carpeta.
- [`v3/decisions/`](https://github.com/byte5ai/palaia/tree/main/v3/decisions):
  las decisiones registradas que hay detrás, incluido por qué es un diseño
  propio desde cero y no derivado del código de ningún proyecto existente.

Como solo son archivos, puedes leer una memoria, escribir scripts sobre ella
o ponerla bajo control de versiones con herramientas normales: nada de esto
requiere que el código de palaia esté en marcha.

## El protocolo de conexión {#the-connection-protocol}

Todas las herramientas de IA de [Conecta tu IA](/connect/) hablan con palaia
por `MCP` (el Model Context Protocol), un estándar abierto, común a todos los
fabricantes, que define cómo una herramienta de IA descubre y llama a
herramientas; no es algo propio de palaia. Cualquier cosa que lo hable puede
conectarse, también una herramienta que escribas tú; consulta
[Cualquier otra app de IA](/connect/clients/generic/) para ver los datos de
conexión básicos que necesita un cliente nuevo.

El inicio de sesión de las herramientas que se conectan desde fuera de tu
propia red sigue el flujo estándar `OAuth 2.1`; de nuevo, no es un invento de
palaia, así que cualquier biblioteca cliente que ya lo hable funciona sin
código específico para palaia.

Algunos detalles con los que se encuentra quien escribe un cliente:

- La forma principal de iniciar sesión es un ID de cliente que es la
  dirección `https://` del documento de metadatos publicado por el propio
  cliente, como hacen Claude, Claude Code y ChatGPT. El registro dinámico de
  clientes sigue funcionando y se mantiene para clientes antiguos.
- Todo cliente que inicia sesión así es un cliente público, con `PKCE` y sin
  secreto ni clave propios. Un documento de metadatos que liste
  `token_endpoint_auth_methods_supported` debe incluir ahí `none` (sin esa
  lista, no debe nombrar otro `token_endpoint_auth_method`); una solicitud
  de inicio de sesión que envía un secreto de todas formas recibe
  `invalid_client`.
- La única excepción es un cliente de máquina que quien opera el servidor
  configura con
  `palaia oauth machine-client --name <name> --profile <tool set>` (por
  ejemplo `default` para `/mcp/default`): recibe un secreto e inicia sesión
  con el grant `client_credentials`, ligado a esa única conexión, sin que
  inicie sesión ninguna persona.
- palaia emite y acepta un `refresh_token` solo para un cliente cuyo registro
  incluye ese grant o no indica ningún `grant_types`. Sin él, el cliente
  vuelve a iniciar sesión cuando caduca su token de acceso (por defecto, a
  los 15 minutos).
- Los datos de inicio de sesión de una dirección de conexión se publican en
  `/.well-known/oauth-protected-resource/mcp/<tool set>`, y cada dirección de
  conexión responde con o sin barra al final.

## Crear un complemento {#building-an-add-on}

Las herramientas del catálogo de complementos se crean con un SDK pequeño
que se instala por separado: no depende del código del hub, así que sigue
siendo útil aunque no tengas en marcha el servidor de palaia. Cubre lo que
una herramienta declara sobre sí misma (lo que necesita de un usuario, a qué
puede acceder) y las comprobaciones de envío que tiene que pasar una
publicación, incluida la misma comprobación de lenguaje sencillo que cumple
todo este sitio.

- [`v3/sdk/`](https://github.com/byte5ai/palaia/tree/main/v3/sdk): el propio
  SDK, el paquete `palaia-addon-sdk` con su comando `palaia-addon`. Todavía
  no está publicado; hasta entonces, ejecútalo desde una copia del
  repositorio con `uv run --project v3/sdk palaia-addon --help`.
- [`v3/docs/addon-submission.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/addon-submission.md):
  el proceso de envío de principio a fin.

## Automatizar y reaccionar a la actividad {#automating-and-reacting-to-activity}

Todo lo que pasa en un hub (una nota guardada, una propuesta creada, una
sesión que se conecta) se publica como un evento al que puede reaccionar un
script o una automatización, incluso con mensajes salientes a otro sistema.
La forma de los eventos y el subconjunto seguro de condiciones que puede
expresar una automatización (nunca un lenguaje de scripts general: es un
límite deliberado) están documentados en
[`v3/docs/events.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).

## Si vienes de la versión anterior {#coming-from-the-previous-version}

La versión anterior a esta está retirada: no recibe funciones nuevas, y solo
una corrección crítica (seguridad, pérdida de datos, una versión rota) puede
llegar todavía a su propia rama separada. Si eres uno de sus usuarios,
empieza mejor por la
[guía de migración](https://github.com/byte5ai/palaia/blob/main/v3/docs/migrate-from-v2.md):
explica qué se conserva, qué cambia y qué no hace todavía esta versión.

## Ejecutar el servidor tú mismo {#running-the-server-yourself}

El propio hub (el programa *del que* es documentación todo este sitio) es de
código abierto. Su documentación técnica, sus notas de arquitectura y el
conjunto completo de especificaciones con el que se construyó están en la
carpeta `v3/` del repositorio:

- [`v3/MASTERPLAN.md`](https://github.com/byte5ai/palaia/blob/main/v3/MASTERPLAN.md):
  qué es y por qué está hecho así.
- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs): la
  referencia propia de cada subsistema.
- [`v3/specs/`](https://github.com/byte5ai/palaia/tree/main/v3/specs): los
  paquetes de trabajo, si quieres la historia completa de una decisión y no
  solo su resultado.
