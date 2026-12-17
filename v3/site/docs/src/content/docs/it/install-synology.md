---
# Generated from v3/site/docs/src/i18n/synology/<language>.md and v3/deploy/docker-compose.yml by v3/site/docs/scripts/generate-synology-page.mjs.
# Do not hand-edit — change the template or docker-compose.yml and run `npm run gen:synology` from v3/site/docs.
title: "Synology (senza terminale)"
description: "Fai girare palaia su un NAS Synology con Container Manager: incolli un file e non digiti nulla in una riga di comando."
---

L'app Container Manager di Synology fa girare la stessa immagine container che usano tutte le altre pagine di installazione di questo sito: ci arrivi solo incollando un file in un modulo invece di eseguire un comando. Niente di quello che segue richiede la riga di comando del NAS.

## Cosa ti serve {#what-you-need}

- Un NAS Synology con DSM 7.2 o successivo, con **Container Manager** installato (Package Center → cerca "Container Manager" → Install, se non c'è ancora).
- Qualche minuto e un browser aperto sull'interfaccia web del tuo NAS: la stessa che hai usato per installare Container Manager.

<!-- screenshot: Container Manager's own overview screen right after opening it, showing the left-hand navigation (Project, Container, Image, Registry) -->

## Apri Container Manager e crea un nuovo progetto {#open-container-manager-and-start-a-new-project}

1. Apri **Container Manager** dal menu principale di DSM.
2. Vai alla sezione **Project** nella barra di navigazione a sinistra.
3. Usa il pulsante che crea un nuovo progetto (nelle versioni attuali di Container Manager si chiama **Create**).
4. Dagli un nome: `palaia` va bene, e non deve corrispondere a nient'altro.
5. Scegli o crea la cartella condivisa in cui Container Manager deve tenere i file di questo progetto. Anche il nome della cartella non ha importanza: è solo il posto in cui Container Manager salva il file che incolli dopo, non quello in cui palaia tiene ciò che ci salvi dentro (ne parliamo più sotto).

## Incolla il file compose {#paste-the-compose-file}

Il passaggio successivo di Container Manager chiede come vuoi fornire la configurazione del progetto. Cerca l'opzione che ti permette di scrivere o incollare direttamente un file compose, invece di caricarne uno: a seconda della versione si chiama più o meno **Create docker-compose.yml**. Incolla lì il file qui sotto esattamente com'è, poi continua.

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

È lo stesso file che usa l'opzione Compose della pagina [Installalo](/install/): non è stato cambiato nulla per Synology, quindi resta corretto finché lo è quel file.

<!-- rc-channel-note -->
> **Release candidate:** finché `3.0.0` non è definitiva non esiste ancora un'immagine `stable`. Prima di incollare
> il file qui sopra, cambia la sua riga `image:` da `ghcr.io/byte5ai/palaia:stable` a
> `ghcr.io/byte5ai/palaia:beta`.

## Quella cartella condivisa, e dove vive davvero la tua memoria {#about-that-shared-folder-and-where-your-memory-actually-lives}

La cartella che hai scelto due passaggi fa contiene il file compose del progetto: non è lì che palaia tiene ciò che salvi. Quello vive nel volume `palaia_home` dichiarato in fondo al file incollato, che Docker gestisce da solo e conserva anche se elimini il progetto e lo ricrei più tardi. Non devi fare nulla al riguardo; lo diciamo solo perché, se un giorno elimini la cartella del progetto, non sembri che avrebbe dovuto eliminare anche la tua memoria: non lo fa.

## Avvialo {#start-it}

Prosegui oltre le eventuali schermate di configurazione rimaste (Container Manager può proporti di configurare anche un accesso web rapido: puoi saltarlo, non serve) e completa la creazione del progetto. Container Manager scarica l'immagine e avvia i suoi due container: `palaia`, l'hub, e `palaia-addons`, il supervisore dei componenti aggiuntivi, che fa girare i componenti aggiuntivi che installi. Lo stato del progetto mostra **Running** quando entrambi sono attivi.

<!-- screenshot: the finished project showing status Running, with its two containers (palaia, palaia-addons) listed -->

Se non arriva a **Running**, apri il log del container direttamente da Container Manager, invece che da un terminale: sezione **Container**, seleziona `palaia`, poi la sua scheda **Log** (o **Details**). Lì compaiono i messaggi di avvio dell'hub.

## Apri l'hub {#open-the-hub}

Sei appena arrivato a Container Manager con l'indirizzo del tuo NAS in un browser: lo stesso indirizzo, con `:8420` al posto della porta di DSM, raggiunge palaia:

```text
http://<your-NAS-address>:8420
```

Il file compose fa girare il container sulla rete del NAS, quindi si annuncia anche per nome: `http://palaia.local:8420` lo apre anche dagli altri tuoi dispositivi, come per ogni altra installazione Linux. Se quel nome funziona dipende da come lo gestisce la tua rete: alcuni router non lo lasciano passare tra reti separate, il limite che descrive [Installalo](/install/#finding-it-on-your-network-palaialocal). In ogni caso, l'indirizzo qui sopra funziona sempre.

Da lì prende il via una breve configurazione guidata: vedi [Avvia palaia](/onboarding/) per come si presenta, oppure [La tua prima memoria condivisa](/first-shared-memory/) per la guida completa una volta finita.

## In seguito: aggiornare {#later-updating}

Ricostruire il progetto non scarica nulla: riusa l'immagine che il NAS ha già. Scarica prima la nuova versione, poi ricostruisci e avvia il progetto con quella:

1. Nella sezione **Image** di Container Manager, seleziona `ghcr.io/byte5ai/palaia`, clicca su **Action** → **Update** (oppure **Update available** nella sua colonna Tag) e conferma.
2. Nella sezione **Project**, seleziona il progetto palaia e clicca su **Action** → **Build**. Sostituisce i container con altri sulla nuova versione.
3. Poi **Action** → **Start**.

La tua memoria non viene toccata: vive nel volume separato `palaia_home`, non nei container né nella cartella del progetto.

Qualcosa che qui non trovi? [Risoluzione dei problemi e FAQ](/troubleshooting/) copre i problemi che le persone incontrano davvero, oppure c'è l'[issue tracker](https://github.com/byte5ai/palaia) del progetto per qualsiasi cosa nuova.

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
