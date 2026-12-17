---
title: "Synology (sin terminal)"
description: "Ejecuta palaia en un NAS Synology con Container Manager: pegas un archivo y no escribes nada en una línea de comandos."
translated_from:
  _frontmatter: "a9e6ed25ca"
  _intro: "f2a897d362"
  what-you-need: "865352a4f8"
  open-container-manager-and-start-a-new-project: "678b053d92"
  paste-the-compose-file: "dbd763699a"
  about-that-shared-folder-and-where-your-memory-actually-lives: "d46fbd9341"
  start-it: "e6fa4eb7d6"
  open-the-hub: "554b56bd1f"
  later-updating: "652a9466a4"
---

La app Container Manager de Synology ejecuta la misma imagen de contenedor que usan todas las demás páginas de instalación de este sitio; solo que llegas a ella pegando un archivo en un formulario en lugar de ejecutar un comando. Nada de lo que sigue necesita la línea de comandos del NAS.

## Lo que necesitas {#what-you-need}

- Un NAS Synology con DSM 7.2 o posterior y **Container Manager** instalado (Package Center → busca «Container Manager» → Install, si aún no lo tienes).
- Unos minutos y un navegador abierto en la interfaz web de tu NAS, la misma que usaste para instalar Container Manager.

<!-- screenshot: Container Manager's own overview screen right after opening it, showing the left-hand navigation (Project, Container, Image, Registry) -->

## Abre Container Manager y empieza un proyecto nuevo {#open-container-manager-and-start-a-new-project}

1. Abre **Container Manager** desde el menú principal de DSM.
2. Ve a la sección **Project** de la navegación de la izquierda.
3. Usa el botón que crea un proyecto nuevo (en las versiones actuales de Container Manager se llama **Create**).
4. Ponle un nombre: `palaia` sirve, y no tiene que coincidir con nada más.
5. Elige o crea la carpeta compartida en la que Container Manager debe guardar los archivos de este proyecto. El nombre de la carpeta tampoco importa; es solo donde Container Manager guarda el archivo que pegas a continuación, no donde palaia guarda lo que guardas en él (más sobre esto abajo).

## Pega el archivo Compose {#paste-the-compose-file}

El siguiente paso de Container Manager pregunta cómo quieres indicar la configuración del proyecto. Busca la opción que te deja escribir o pegar un archivo Compose directamente, en lugar de subir uno; según tu versión se llama algo parecido a **Create docker-compose.yml**. Pega el archivo de abajo en ese cuadro tal cual y continúa.

<!-- screenshot: the project-creation step with this page's compose file pasted into Container Manager's text box, before continuing to the next step -->

```yaml
%COMPOSE%
```

Es el mismo archivo que usa la opción Compose de la página [Instálalo](/install/): no se ha cambiado nada específico para Synology, así que sigue siendo correcto mientras lo sea ese archivo.

<!-- rc-channel-note -->
> **Versión candidata:** hasta que `3.0.0` sea definitiva todavía no hay
> imagen `stable`. Antes de pegar el archivo de arriba, cambia su línea
> `image:` de `ghcr.io/byte5ai/palaia:stable` a
> `ghcr.io/byte5ai/palaia:beta`.

## Esa carpeta compartida, y dónde vive de verdad tu memoria {#about-that-shared-folder-and-where-your-memory-actually-lives}

La carpeta que elegiste hace dos pasos contiene el propio archivo Compose del proyecto; no es donde palaia guarda lo que guardas. Eso vive en el volumen `palaia_home` que declara el archivo pegado al final, que Docker gestiona por su cuenta y conserva aunque borres el proyecto y lo vuelvas a crear más tarde. No tienes que hacer nada al respecto; se menciona aquí solo para que, si más adelante borras la carpeta del proyecto, no parezca que eso debería haber borrado también tu memoria: no lo hace.

## Arráncalo {#start-it}

Sigue por las pantallas de configuración que queden (Container Manager puede ofrecerte configurar también un acceso web rápido; puedes saltarlo, no hace falta) y termina de crear el proyecto. Container Manager descarga la imagen e inicia sus dos contenedores: `palaia`, el hub, y `palaia-addons`, el supervisor de complementos, que ejecuta los complementos que instalas. El estado del proyecto muestra **Running** cuando los dos están en marcha.

<!-- screenshot: the finished project showing status Running, with its two containers (palaia, palaia-addons) listed -->

Si no llega a **Running**, abre el registro del contenedor desde el propio Container Manager (la sección **Container**, selecciona `palaia` y luego su pestaña **Log** o **Details**) en lugar de una terminal; ahí aparecen los mensajes de arranque del hub.

## Abre el hub {#open-the-hub}

Acabas de llegar a Container Manager con la dirección de tu NAS en un navegador; esa misma dirección, con `:8420` en lugar del puerto de DSM, te lleva a palaia:

```text
http://<your-NAS-address>:8420
```

El archivo Compose ejecuta el contenedor en la red del propio NAS, así que también se anuncia por su nombre: `http://palaia.local:8420` lo abre también desde tus otros dispositivos, igual que en cualquier otra instalación en Linux. Que ese nombre funcione depende de cómo lo gestione tu red: algunos routers impiden que pase entre redes separadas, el detalle que explica [Instálalo](/install/#finding-it-on-your-network-palaialocal). En cualquier caso, la dirección de arriba siempre funciona.

A partir de ahí te guía una configuración breve: consulta [Pon palaia en marcha](/onboarding/) para ver cómo es, o [Tu primera memoria compartida](/first-shared-memory/) para el recorrido completo una vez terminada.

## Más adelante: actualizar {#later-updating}

Volver a crear el proyecto no descarga nada: reutiliza la imagen que ya tiene el NAS. Descarga primero la versión nueva y luego crea y arranca el proyecto con ella:

1. En la sección **Image** de Container Manager, selecciona `ghcr.io/byte5ai/palaia`, haz clic en **Action** → **Update** (o en **Update available** en su columna Tag) y confirma.
2. En la sección **Project**, selecciona el proyecto de palaia y haz clic en **Action** → **Build**. Sustituye los contenedores por otros con la versión nueva.
3. Después, **Action** → **Start**.

Tu memoria no se toca: vive en el volumen aparte `palaia_home`, no en los contenedores ni en la carpeta del proyecto.

¿Falta algo aquí? [Solución de problemas y preguntas frecuentes](/troubleshooting/) trata los problemas que la gente de verdad se encuentra, o el [gestor de incidencias](https://github.com/byte5ai/palaia) del proyecto para cualquier cosa nueva.

<!--
Owner verification checklist (for whoever owns a real Synology device — not part of the guide above):
- [ ] Walk through every numbered step on an actual Synology NAS running Container Manager, and fix any
      step whose wording no longer matches what's on screen.
- [ ] Confirm the compose block above still pastes cleanly into Container Manager's project editor with
      no manual edits needed.
- [ ] Replace each screenshot marker above (the "screenshot: ..." comments) with a real image,
      following SHOTLIST.md's instructions, then delete that marker's row from SHOTLIST.md.
- [ ] Once every marker above is replaced, delete this comment block too.
-->
