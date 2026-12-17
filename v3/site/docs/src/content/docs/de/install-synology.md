---
# Generated from v3/site/docs/src/i18n/synology/<language>.md and v3/deploy/docker-compose.yml by v3/site/docs/scripts/generate-synology-page.mjs.
# Do not hand-edit — change the template or docker-compose.yml and run `npm run gen:synology` from v3/site/docs.
title: "Synology (ohne Terminal)"
description: "palaia auf einem Synology-NAS mit dem Container Manager betreiben — eine Datei einfügen, nichts auf einer Kommandozeile tippen."
---

Die App Container Manager von Synology führt dasselbe Container-Image aus wie jede andere Installationsseite dieser Website — du kommst nur dorthin, indem du eine Datei in ein Formular einfügst, statt einen Befehl auszuführen. Nichts unten braucht die Kommandozeile des NAS.

## Was du brauchst {#what-you-need}

- Ein Synology-NAS mit DSM 7.2 oder neuer und installiertem **Container Manager** (Package Center → nach „Container Manager“ suchen → Install, falls er noch nicht installiert ist).
- Ein paar Minuten und einen Browser mit der Weboberfläche deines NAS — dieselbe, über die du den Container Manager installiert hast.

<!-- screenshot: Container Manager's own overview screen right after opening it, showing the left-hand navigation (Project, Container, Image, Registry) -->

## Container Manager öffnen und ein neues Projekt anlegen {#open-container-manager-and-start-a-new-project}

1. Öffne **Container Manager** aus dem Hauptmenü von DSM.
2. Geh links in der Navigation zum Bereich **Project**.
3. Nimm den Knopf, der ein neues Projekt anlegt (in aktuellen Versionen von Container Manager heißt er **Create**).
4. Gib ihm einen Namen — `palaia` passt und muss zu nichts anderem passen.
5. Wähl den gemeinsamen Ordner, in dem Container Manager die Dateien dieses Projekts ablegen soll, oder leg einen an. Der Name des Ordners ist ebenfalls egal; dort legt Container Manager nur die Datei ab, die du als Nächstes einfügst, nicht das, was palaia für dich speichert (mehr dazu unten).

## Die Compose-Datei einfügen {#paste-the-compose-file}

Im nächsten Schritt fragt Container Manager, wie du die Einrichtung des Projekts angeben willst. Such die Option, mit der du eine Compose-Datei direkt eintippen oder einfügen kannst, statt eine hochzuladen — je nach Version heißt sie ungefähr **Create docker-compose.yml**. Füg die Datei unten genau so in dieses Feld ein, wie sie ist, und mach dann weiter.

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

Das ist dieselbe Datei, die die Compose-Option auf der Seite [Installieren](/install/) nutzt — nichts daran wurde für Synology geändert, also bleibt sie so aktuell wie diese Datei.

<!-- rc-channel-note -->
> **Release Candidate:** Bis `3.0.0` fertig ist, gibt es noch kein `stable`-Image. Bevor du die
> Datei oben einfügst, ändere ihre Zeile `image:` von `ghcr.io/byte5ai/palaia:stable` auf
> `ghcr.io/byte5ai/palaia:beta`.

## Zu diesem gemeinsamen Ordner, und wo dein Gedächtnis wirklich liegt {#about-that-shared-folder-and-where-your-memory-actually-lives}

Der Ordner, den du zwei Schritte vorher gewählt hast, enthält die Compose-Datei des Projekts — dort bewahrt palaia nicht auf, was du speicherst. Das liegt im Volume `palaia_home`, das die eingefügte Datei ganz unten anlegt. Docker verwaltet es selbst und behält es, auch wenn du das Projekt löschst und später neu anlegst. Du musst dafür nichts tun; es steht nur hier, damit es später nicht so aussieht, als hätte das Löschen des Projektordners auch dein Gedächtnis löschen müssen — das tut es nicht.

## Starten {#start-it}

Klick dich durch die restlichen Einrichtungsschritte (Container Manager bietet vielleicht an, zusätzlich einen schnellen Webzugriff einzurichten — das kannst du ruhig überspringen, es wird nicht gebraucht) und schließ das Anlegen des Projekts ab. Container Manager lädt das Image herunter und startet seine beiden Container: `palaia`, den Hub, und `palaia-addons`, den Add-on-Supervisor, der die Add-ons ausführt, die du installierst. Sobald beide laufen, zeigt das Projekt den Status **Running**.

<!-- screenshot: the finished project showing status Running, with its two containers (palaia, palaia-addons) listed -->

Erreicht es **Running** nicht, öffne das Log des Containers direkt im Container Manager statt in einem Terminal — im Bereich **Container** `palaia` auswählen, dann den Reiter **Log** (oder **Details**); dort stehen die Startmeldungen des Hubs.

## Den Hub öffnen {#open-the-hub}

Den Container Manager hast du eben über die eigene Adresse deines NAS im Browser erreicht — dieselbe Adresse, mit `:8420` statt des Ports von DSM, erreicht palaia:

```text
http://<your-NAS-address>:8420
```

Die Compose-Datei lässt den Container im eigenen Netzwerk des NAS laufen, deshalb meldet er sich auch unter seinem Namen: `http://palaia.local:8420` öffnet ihn auch von deinen anderen Geräten aus, wie bei jeder anderen Linux-Installation. Ob der Name gefunden wird, hängt davon ab, wie dein Netzwerk damit umgeht — manche Router lassen ihn nicht zwischen getrennten Netzwerken wandern, die Einschränkung, die [Installieren](/install/#finding-it-on-your-network-palaialocal) beschreibt. So oder so funktioniert die Adresse oben immer.

Von dort übernimmt eine kurze Einrichtung — wie sie aussieht, steht unter [palaia zum Laufen bringen](/onboarding/), und den ganzen Durchgang, wenn sie fertig ist, findest du unter [Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).

## Später: aktualisieren {#later-updating}

Das Projekt neu zu bauen lädt nichts herunter: Es nimmt das Image, das schon auf dem NAS liegt. Lade zuerst die neue Version herunter und bau und starte das Projekt dann damit:

1. Wähl im Bereich **Image** von Container Manager `ghcr.io/byte5ai/palaia`, klick auf **Action** → **Update** (oder auf **Update available** in seiner Spalte Tag) und bestätige.
2. Wähl im Bereich **Project** das palaia-Projekt und klick auf **Action** → **Build**. Das ersetzt die Container durch welche mit der neuen Version.
3. Dann **Action** → **Start**.

Dein Gedächtnis bleibt unberührt: Es liegt im eigenen Volume `palaia_home`, nicht in den Containern oder im Ordner des Projekts.

Etwas, das hier nicht steht? [Fehlerbehebung & FAQ](/troubleshooting/) behandelt die Probleme, auf die Leute tatsächlich stoßen, und für alles Neue gibt es den [Issue-Tracker](https://github.com/byte5ai/palaia) des Projekts.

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
