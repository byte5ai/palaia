---
# Generated from v3/site/docs/src/i18n/synology/<language>.md and v3/deploy/docker-compose.yml by v3/site/docs/scripts/generate-synology-page.mjs.
# Do not hand-edit — change the template or docker-compose.yml and run `npm run gen:synology` from v3/site/docs.
title: "Synology (sans terminal)"
description: "Faire tourner palaia sur un NAS Synology avec Container Manager : un fichier à coller, rien à taper en ligne de commande."
---

L'app Container Manager de Synology fait tourner la même image de conteneur que toutes les autres pages d'installation de ce site — tu y arrives simplement en collant un fichier dans un formulaire au lieu de lancer une commande. Rien de ce qui suit ne demande la ligne de commande du NAS.

## Ce qu'il te faut {#what-you-need}

- Un NAS Synology sous DSM 7.2 ou plus récent, avec **Container Manager** installé (Package Center → cherche « Container Manager » → Install, s'il n'y est pas déjà).
- Quelques minutes et un navigateur ouvert sur l'interface web de ton NAS — celle que tu as utilisée pour installer Container Manager.

<!-- screenshot: Container Manager's own overview screen right after opening it, showing the left-hand navigation (Project, Container, Image, Registry) -->

## Ouvrir Container Manager et créer un nouveau projet {#open-container-manager-and-start-a-new-project}

1. Ouvre **Container Manager** depuis le menu principal de DSM.
2. Va dans la section **Project** de la navigation à gauche.
3. Utilise le bouton qui crée un nouveau projet (dans les versions actuelles de Container Manager, il s'appelle **Create**).
4. Donne-lui un nom — `palaia` convient, et il n'a pas besoin de correspondre à quoi que ce soit d'autre.
5. Choisis ou crée le dossier partagé où Container Manager doit garder les fichiers de ce projet. Le nom du dossier n'a pas d'importance non plus ; c'est seulement là que Container Manager range le fichier que tu colles ensuite, pas là où palaia garde ce que tu y enregistres (plus de détails ci-dessous).

## Coller le fichier compose {#paste-the-compose-file}

L'étape suivante de Container Manager te demande comment fournir la configuration du projet. Cherche l'option qui permet de taper ou de coller directement un fichier compose, plutôt que d'en téléverser un — selon ta version, elle s'appelle à peu près **Create docker-compose.yml**. Colle le fichier ci-dessous tel quel dans cette zone, puis continue.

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

C'est le même fichier que celui de l'option Compose de la page [Installer palaia](/install/) — rien n'y a été modifié pour Synology, il reste donc correct tant que ce fichier l'est.

<!-- rc-channel-note -->
> **Version candidate :** tant que `3.0.0` n'est pas finale, il n'y a pas encore d'image `stable`. Avant de coller le
> fichier ci-dessus, change sa ligne `image:` de `ghcr.io/byte5ai/palaia:stable` en
> `ghcr.io/byte5ai/palaia:beta`.

## À propos de ce dossier partagé, et de l'endroit où vit vraiment ta mémoire {#about-that-shared-folder-and-where-your-memory-actually-lives}

Le dossier choisi deux étapes plus tôt contient le fichier compose du projet — ce n'est pas là que palaia garde ce que tu enregistres. Cela vit dans le volume `palaia_home` que le fichier collé déclare tout en bas ; Docker le gère tout seul et le conserve même si tu supprimes le projet et le recrées plus tard. Tu n'as rien à faire ; on le mentionne seulement pour que, si tu supprimes plus tard le dossier du projet, tu ne croies pas que ta mémoire aurait dû disparaître avec — ce n'est pas le cas.

## Le démarrer {#start-it}

Passe les éventuels écrans de configuration restants (Container Manager peut proposer de configurer aussi un accès web rapide — tu peux l'ignorer sans risque, ce n'est pas nécessaire) et termine la création du projet. Container Manager télécharge l'image et démarre ses deux conteneurs : `palaia`, le hub, et `palaia-addons`, le superviseur des modules, qui fait tourner les modules que tu installes. L'état du projet affiche **Running** dès que les deux tournent.

<!-- screenshot: the finished project showing status Running, with its two containers (palaia, palaia-addons) listed -->

S'il n'atteint pas **Running**, ouvre le journal du conteneur dans Container Manager lui-même — la section **Container**, sélectionne `palaia`, puis son onglet **Log** (ou **Details**) — plutôt qu'un terminal ; les messages de démarrage du hub s'y affichent.

## Ouvrir le hub {#open-the-hub}

Tu viens d'accéder à Container Manager par l'adresse de ton NAS dans un navigateur — la même adresse, avec `:8420` au lieu du port de DSM, mène à palaia :

```text
http://<your-NAS-address>:8420
```

Le fichier compose fait tourner le conteneur sur le réseau du NAS lui-même, il s'annonce donc aussi par son nom : `http://palaia.local:8420` l'ouvre aussi depuis tes autres appareils, comme pour toute autre installation Linux. Que ce nom soit trouvé ou non dépend de ton réseau — certains routeurs l'empêchent de passer d'un réseau séparé à l'autre, la réserve que traite [Installer palaia](/install/#finding-it-on-your-network-palaialocal). Dans tous les cas, l'adresse ci-dessus fonctionne toujours.

Ensuite, un court assistant de configuration prend le relais — vois [Mettre palaia en route](/onboarding/) pour savoir à quoi il ressemble, ou [Ta première mémoire partagée](/first-shared-memory/) pour le pas-à-pas complet une fois terminé.

## Plus tard : mettre à jour {#later-updating}

Reconstruire le projet ne télécharge rien : il réutilise l'image que le NAS a déjà. Télécharge d'abord la nouvelle version, puis construis et démarre le projet avec :

1. Dans la section **Image** de Container Manager, sélectionne `ghcr.io/byte5ai/palaia`, clique sur **Action** → **Update** (ou **Update available** dans sa colonne Tag) et confirme.
2. Dans la section **Project**, sélectionne le projet palaia et clique sur **Action** → **Build**. Cela remplace les conteneurs par des conteneurs sur la nouvelle version.
3. Puis **Action** → **Start**.

Ta mémoire n'est pas touchée : elle vit dans le volume séparé `palaia_home`, pas dans les conteneurs ni dans le dossier du projet.

Un cas qui n'est pas traité ici ? [Dépannage et FAQ](/troubleshooting/) couvre les problèmes que les gens rencontrent vraiment, ou le [suivi des tickets](https://github.com/byte5ai/palaia) du projet pour tout ce qui est nouveau.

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
