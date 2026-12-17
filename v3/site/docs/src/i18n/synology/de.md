---
title: "Synology (ohne Terminal)"
description: "palaia auf einem Synology-NAS mit dem Container Manager betreiben — eine Datei einfügen, nichts auf einer Kommandozeile tippen."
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
%COMPOSE%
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
