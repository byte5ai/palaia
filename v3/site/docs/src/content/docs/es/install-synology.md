---
# Generated from v3/site/docs/src/i18n/synology/<language>.md and v3/deploy/docker-compose.yml by v3/site/docs/scripts/generate-synology-page.mjs.
# Do not hand-edit — change the template or docker-compose.yml and run `npm run gen:synology` from v3/site/docs.
title: "Synology (sin terminal)"
description: "Ejecuta palaia en un NAS Synology con Container Manager: pegas un archivo y no escribes nada en una línea de comandos."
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
# palaia v3 hub — compose deployment.
#
# Usage:
#   cd v3/deploy && docker compose up -d
#   docker compose logs -f      # prints the reachable URL on startup
#
# Then open http://palaia.local:8420/ from any device on the same network
# (http://localhost:8420/ on this machine). The hub runs on the host network
# so that name reaches your other devices — see v3/deploy/README.md, "mDNS".
#
# Docker Desktop (macOS/Windows) runs containers inside a hidden virtual
# machine, where the host network is not your network. There: delete the
# `network_mode: host` line and the PALAIA_CLOUD_BIND line below, remove the
# `#` in front of the `ports:` block, and open http://localhost:8420/.
#
# Data (vault, index, config) lives in the `palaia_home` named volume, so it
# survives `docker compose down` / container recreation — only
# `docker compose down -v` discards it.
services:
  hub:
    # rc-channel-note — release candidate: the `stable` tag is created by the
    # final 3.0.0 release only. Until then, use `:beta` here.
    image: ghcr.io/byte5ai/palaia:stable
    container_name: palaia
    # The host network: the hub's own name announcement (palaia.local)
    # reaches the local network only from here; Docker's bridge network does
    # not forward it. Port 8420 answers on this machine's addresses exactly
    # as a published `8420:8420` would.
    network_mode: host
    # Docker Desktop only (see the header): publish the ports instead.
    # ports:
    #   - "8420:8420"
    #   - "127.0.0.1:8422:8422"
    volumes:
      - palaia_home:/data
      # Where the add-on supervisor's control socket and token appear
      # (ADR-008). The hub has no docker socket of its own.
      - palaia_addons_control:/run/palaia-addons
    environment:
      # The operating mode lives in config.yaml, where the dashboard changes
      # it; a PALAIA_MODE here would silently override every such change.
      # `restart: unless-stopped` below starts the hub again after the
      # dashboard's "Restart" button ends it.
      PALAIA_SELF_RESTART: "1"
      # SPEC-501: tells the dashboard's "Update available" banner how
      # palaia was installed — with this file, so it shows
      # `docker compose pull && docker compose up -d` to run next to it
      # rather than a store's own update button. Leave this as-is; it
      # describes this file, not a preference to change.
      PALAIA_DEPLOYMENT: compose
      # The cloud entry — palaia's AI connection only, for a tunnel on this
      # machine (Tailscale Funnel, cloudflared) — listens on loopback only:
      # never reachable from another device. Docker Desktop: delete this
      # line together with `network_mode: host` (the `ports:` block does
      # the same there).
      PALAIA_CLOUD_BIND: "127.0.0.1"
    restart: unless-stopped
    # SPEC-502 container posture. The image already runs as a non-root user
    # (see Dockerfile: `USER palaia`); this block closes what is left.
    #
    # - `no-new-privileges` stops any setuid binary inside the image from
    #   regaining root — nothing in the image needs to, and an add-on
    #   someone installs later must not be able to.
    # - Every Linux capability is dropped. The hub binds 8421 and nginx
    #   binds 8420, both above 1024, so NET_BIND_SERVICE is not needed
    #   either; nothing here wants a capability.
    # - The root filesystem is read-only. Everything the container writes
    #   at runtime goes to one of the two tmpfs mounts below or to the
    #   `palaia_home` volume: nginx renders its config and keeps its temp
    #   paths under /tmp/nginx (see entrypoint.sh and nginx.conf.template),
    #   and /run is there for anything expecting a runtime directory.
    #   If you add a service that needs to write elsewhere in the image,
    #   give it a tmpfs rather than turning this off.
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    read_only: true
    tmpfs:
      - /tmp
      - /run
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8420/api/health"]
      interval: 30s
      timeout: 5s
      start_period: 20s
      retries: 3

  # The add-on supervisor (ADR-008): the only palaia component with the
  # docker socket. It starts and stops add-on containers under fixed rules
  # (no privileged mode, no host folders, no host network, no published
  # ports) and serves the hub only through a socket in the shared volume.
  # Without it, add-ons from palaia's store cannot run, so it is part of
  # every install.
  addons:
    image: ghcr.io/byte5ai/palaia:stable
    container_name: palaia-addons
    entrypoint: ["palaia", "supervisor"]
    # Not the image's home folder: only its own user may read that, and
    # root without capabilities may not.
    working_dir: /
    # Root opens the docker socket without knowing the host's docker group;
    # every capability except CHOWN (to hand its control socket to the
    # hub's user) is dropped, and it has no network at all.
    user: "0:0"
    network_mode: none
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      - palaia_addons_control:/run/palaia-addons
    environment:
      # The hub container it joins to add-on networks; host-network hubs
      # reach add-ons by address and need no joining.
      PALAIA_HUB_CONTAINER: palaia
    restart: unless-stopped
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    cap_add:
      - CHOWN
    read_only: true
    tmpfs:
      - /tmp
    healthcheck:
      test: ["CMD", "grep", "-qF", "/run/palaia-addons/supervisor.sock", "/proc/net/unix"]
      interval: 30s
      timeout: 5s
      start_period: 10s
      retries: 3

volumes:
  palaia_home:
  palaia_addons_control:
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
