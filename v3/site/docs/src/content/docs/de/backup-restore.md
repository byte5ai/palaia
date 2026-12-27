---
title: Sichern & wiederherstellen
description: Ein Knopf lädt eine Kopie deiner Gedächtnisse und Einstellungen herunter. Hier steht, was in dieser Datei steckt und wie du sie zurückholst.
translated_from:
  _frontmatter: "1873ccff3f"
  _intro: "e3b0c44298"
  back-up: "89d8f4b0e2"
  encrypt-your-backups-with-a-password: "2d56b2c294"
  have-palaia-write-the-file-for-you: "d83df780a5"
  back-up-on-a-schedule: "ad3fd601e2"
  copy-notes-to-git: "9831b6fde1"
  restore: "20c90c37d3"
  where-palaias-data-is: "f1c66ad569"
  an-encrypted-backup-zip: "1d00595e2f"
  a-backup-without-a-password-targz: "e80dae57f4"
  not-yet-supported: "cd93988382"
---

## Sichern {#back-up}

Im Dashboard speichert **Einstellungen › Backups › Backup herunterladen**
eine Datei mit allem, was palaia für dich gespeichert hat: jedes Gedächtnis
im Datenordner von palaia samt Verlauf, die Einstellungen von palaia, dein
Inhaber-Konto, der Zugangsschlüssel jeder KI-App, gespeicherte Schlüssel
für Add-ons und verbundene Tools sowie deine Automationen und Webhooks.

Ein Gedächtnis, das du in einem eigenen Ordner angelegt hast (die Option
**Ordner** beim Anlegen), ist nicht in dieser Datei. Einstellungen › Backups
nennt jedes solche Gedächtnis mit seinem Ordner; diese Ordner sicherst du
selbst.

Was ein Add-on für sich selbst speichert (zum Beispiel ein Depot oder eine
Merkliste, die du darin führst), ist ebenfalls nicht in dieser Datei: Es
liegt außerhalb des Datenordners von palaia. Es bleibt auf dem Rechner, auf
dem es ist; auf einem neuen Rechner fängt das Add-on also leer an.

**Ohne Backup-Passwort bewahrst du diese Datei auf wie ein Passwort.** Sie
enthält private Daten und Zugangsschlüssel: Wer sie hat, kann alles darin
lesen und, wenn er sie irgendwo wiederherstellt, diese Schlüssel nutzen.
Bewahre sie in einem Passwortmanager oder auf einem verschlüsselten Laufwerk
auf, nie an einem ungeschützten, geteilten oder öffentlichen Ort, und schick
sie nie einfach so per E-Mail oder Chat. Mit einem Backup-Passwort (nächster
Abschnitt) ist die Datei verschlüsselt, und eine Kopie ist ohne das Passwort
nutzlos.

Zum Herunterladen musst du am Dashboard angemeldet sein. Verlangt das
Dashboard von niemandem eine Anmeldung (der Standard, wenn palaia nur in
deinem eigenen Netzwerk läuft), bietet Einstellungen › Backups stattdessen
**Dashboard-Anmeldung einschalten** an und zeigt, wie du dieselbe Datei auf
dem Server schreibst: `palaia backup` bei einer Installation ohne Docker,
oder bei der Docker-Installation

```sh
docker exec palaia sh -c 'palaia backup --out /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz
```

Ist ein Backup-Passwort festgelegt, ist die Datei ein `.zip`: Nimm dann an
allen vier Stellen `palaia-backup.zip` statt `palaia-backup.tar.gz`.

Die Datei kommt über die Ausgabe des Befehls heraus, weil `/tmp` im
Container im Arbeitsspeicher liegt, wo `docker cp` sie nicht lesen kann.

Sichere nicht, indem du das Daten-Volume von palaia selbst archivierst (zum
Beispiel mit `tar`). So eine Kopie enthält die gespeicherten Schlüssel von
palaia und den Schlüssel, der sie entsperrt, unverschlüsselt, auch wenn ein
Backup-Passwort festgelegt ist; nur das eigene Backup von palaia wird damit
verschlüsselt.

Zwei Dinge bleiben absichtlich draußen, damit die Datei kleiner ist. Der
Teil, der die Suche schnell macht, hält selbst nichts fest — er wird
automatisch aus deinen echten Notizen neu aufgebaut, sobald eine
wiederhergestellte Installation startet. Das kleine Modell, das palaia
herunterlädt, um Notizen nach Bedeutung zu finden (etwa 90 MB), wird erneut
heruntergeladen, wenn eine wiederhergestellte Installation es zum ersten Mal
braucht. Dass beides fehlt, kostet dich nichts.

![Die Seite Backups in den Einstellungen mit dem Knopf Backup herunterladen, dem Hinweis, dass die Datei Zugangsschlüssel enthält, und darunter dem Backup-Passwort](./images/backup-download.webp)

## Backups mit einem Passwort verschlüsseln {#encrypt-your-backups-with-a-password}

Wähl unter **Einstellungen › Backups › Backup-Passwort** ein Passwort mit
mindestens 12 Zeichen und gib es zweimal ein. Ab dann wird jedes Backup damit verschlüsselt: der Download,
die Backups, die palaia von selbst in Ordner schreibt, und `palaia backup`
auf dem Server. Eine Kopie einer solchen Datei ist für jeden ohne das
Passwort nutzlos.

- **Verlierst du das Passwort, sind seine Backups verloren.** Niemand kann
  sie ohne das Passwort öffnen, auch palaia nicht. Bewahre es in deinem
  Passwortmanager auf.
- **palaia speichert das Passwort nicht.** Es speichert einen Schlüssel, den
  nur das Passwort entsperrt — deshalb kann es nachts ohne dich
  verschlüsselte Backups schreiben. Jedes Backup trägt diesen gesperrten
  Schlüssel in sich, sodass du zum Wiederherstellen nur die Datei und das
  Passwort brauchst, auf jedem Rechner.
- **Passwort ändern** fragt nach dem aktuellen Passwort. Backups von vor der
  Änderung brauchen weiter das alte Passwort.
- **Ich habe es vergessen** legt ein neues Passwort mit einem neuen
  Schlüssel fest. Es schützt nur neue Backups; die früheren brauchen weiter
  das alte Passwort.
- palaia fragt nach einem Backup-Passwort, bevor es Schlüssel für andere
  Dienste aufbewahrt, weil diese Schlüssel in jedem Backup stecken.
- Ein Ordner namens `.palaia-restore-old-…` in den Daten von palaia enthält
  die Dateien von vor einer Wiederherstellung, die in einer früheren Version
  gescheitert ist. Backups schließen ihn ein. Enthält er gespeicherte
  Geheimnisse oder Schlüssel (Schlüssel für andere Dienste, ein
  Telegram-Bot-Token, den Backup-Schlüssel eines Passworts), schreibt palaia
  kein Backup, bis du ein Backup-Passwort
  festlegst oder das, was du brauchst, aus diesem Ordner zurückholst und ihn
  löschst.

Auf einem Server, dessen Dashboard keine Anmeldung hat, legt
`palaia backup-password` es im Terminal fest (`--change`, um es zu ändern,
`--forgot`, um ein verlorenes zu ersetzen; in Docker stellst du
`docker exec -it palaia` davor).

Ein verschlüsseltes Backup ist eine `.zip`-Datei mit drei Dateien darin:
`key.age` (der gesperrte Schlüssel), `backup.tar.gz.age` (deine Daten) und
eine `README.txt`, die erklärt, wie man es öffnet. Ohne Backup-Passwort
ändert sich nichts: Das Backup ist dasselbe `.tar.gz` wie bisher.

## Lass palaia die Datei für dich schreiben {#have-palaia-write-the-file-for-you}

Zum Herunterladen braucht es einen Browser und dich. Stattdessen kannst du
einmal einen Ordner angeben und palaia genau dieselbe Datei selbst dorthin
schreiben lassen — eine externe Festplatte oder ein Ordner auf deinem
Netzwerkspeicher, den der Rechner mit palaia erreicht. Nichts läuft über
deinen Browser, also spielt die Größe der Datei keine Rolle mehr.

Trag ihn in `config.yaml` im Datenordner von palaia ein:

```yaml
backup:
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

Mit `name` sprichst du diesen Ordner an: Kleinbuchstaben, Ziffern und
Bindestriche. `path` muss der vollständige Pfad sein, wie palaia ihn sieht
(in Docker der Pfad im Container; siehe unten), und der Ordner wird
angelegt, falls es ihn nicht gibt. `keep_last` löscht die ältesten
Backup-Dateien in diesem Ordner, sobald es mehr als so viele sind; ohne eine
Zeile `keep_last` behält palaia die neuesten 7. Jede
Datei namens `palaia-backup-….tar.gz` oder `palaia-backup-….zip` zählt mit,
auch eine, die du selbst dort hinlegst; gib palaia also einen eigenen
Ordner. Andere Dateien werden nie angefasst. Schreib `keep_last: null`, um
alle zu behalten.

**palaia in Docker.** Der Container von palaia sieht nur seine eigenen
Daten, nicht die Ordner des Rechners, auf dem er läuft. Reich ihm den Ordner zuerst herein, als `/backups` im
Container, und schreib `path: /backups` in `config.yaml`. palaia läuft in
seinem Container als Benutzer-ID `1000`, also muss dieser Benutzer in den
Ordner schreiben dürfen (bei einem lokalen Ordner
`sudo chown 1000:1000 /mnt/nas/palaia-backups`; bei einer Netzwerkfreigabe
die passende Option der Freigabe).

- **Compose-Datei**, auch ein Synology-Projekt: Füg den Ordner unter
  `volumes:` des Hubs hinzu und führ dann `docker compose up -d` im Ordner
  mit deiner Compose-Datei aus.

  ```yaml
      volumes:
        - palaia_home:/data
        - palaia_addons_control:/run/palaia-addons
        - /mnt/nas/palaia-backups:/backups
  ```

- **Die `docker run`-Befehle** aus [Installieren](/install/): Entferne den
  Container des Hubs mit `docker rm -f palaia` (deine Daten bleiben in ihrem
  Volume) und führ seinen Befehl dann erneut aus, mit
  `-v /mnt/nas/palaia-backups:/backups` hinter
  `-v palaia_home:/data`. Füg es jedes Mal wieder hinzu, wenn du diesen
  Befehl erneut ausführst, auch nach einem Update.
- **Installiert mit der Zeile `get.palaia.ai` oder dem Raspberry-Pi-Image**:
  palaia hat dafür schon einen Ordner, `/var/lib/palaia/backups/palaia` auf
  dem Server, den palaia als `/backups` sieht. Nur der Benutzer von palaia
  kann hineinschreiben. Schreib `path: /backups` in `config.yaml`; es gibt
  nichts hereinzureichen. Der Ordner bleibt bei jedem Update und jedem neuen
  Lauf des Installers erhalten. Eine Installation von vor der Einführung des
  Ordners bekommt ihn mit ihrem nächsten Update.

  Dieser Ordner liegt auf derselben Festplatte wie die Daten von palaia: Er
  schützt dich vor Fehlern, nicht vor dem Verlust dieser Festplatte. Willst
  du die Dateien stattdessen auf eine externe Festplatte oder eine
  Netzwerkfreigabe legen, häng sie an diesem Ordner ein, beschreibbar für
  Benutzer-ID `1000`, und starte palaia neu: `docker restart palaia`, oder
  `sudo systemctl restart palaia` auf dem Pi. Unter einem anderen Namen mit
  `PALAIA_CONTAINER_NAME` installiert? Dann hat der Ordner diesen Namen
  anstelle des letzten `palaia`.

  Ein Pi, der aus einem Image von `3.0.0-rc17` oder älter geschrieben wurde,
  hat den Ordner nicht, und seine Updates fügen ihn nicht hinzu: Er kommt
  nur mit einem neueren Pi-Image. Bis dahin führst du dort den Befehl
  `docker exec palaia …` aus [Sichern](#back-up) aus, von Hand oder per
  Timer, und lässt ihn in einen Ordner schreiben; er löscht alte Dateien
  nicht so, wie `keep_last` es tut.

`config.yaml` liegt im Daten-Volume von palaia, unter `/data/config.yaml`.
Der Container hat keinen Texteditor, also kopier die Datei heraus, bearbeite
sie und schreib sie zurück:

```bash
docker exec palaia cat /data/config.yaml > config.yaml
# edit config.yaml: add the backup section, with path: /backups
docker exec -i palaia sh -c 'cat > /data/config.yaml' < config.yaml
docker restart palaia
```

Ohne Docker ist `path` einfach der Ordner auf diesem Rechner.

Sobald palaia neu gestartet ist, listet die Seite **Einstellungen › Backups**
im Dashboard diesen Ordner auf, wann palaia zuletzt hineingesichert hat und
ob das geklappt hat, mit einem Knopf **Jetzt sichern** daneben. Die Datei geht direkt von palaia in den Ordner,
nie über deinen Browser. Nur du kannst sie lesen, vom ersten Byte an, und
sie liegt vollständig auf der Festplatte, bevor `keep_last` eine ältere
löscht — ein Stromausfall direkt nach einem Backup lässt dich also nie ohne
eins dastehen.

Auf dem Rechner, auf dem palaia läuft, geht dasselbe über die Kommandozeile:

```bash
palaia backup --target nas     # one folder
palaia backup --all-targets    # every folder you've configured
palaia backup --list-targets   # which ones are configured, and how the last backup went
```

Läuft es in Docker, stell `docker exec palaia` davor, z. B.
`docker exec palaia palaia backup --target nas`.

### Nach Zeitplan sichern {#back-up-on-a-schedule}

Damit palaia von selbst sichert, trag im selben Abschnitt `backup` ein, wie
viele Stunden zwischen zwei Backups liegen sollen:

```yaml
backup:
  interval_hours: 24
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

Nach einem Neustart schreibt palaia einmal am Tag ein Backup in jeden
Ordner, den du aufgeführt hast — im Abstand von `24` Stunden; der kürzeste
Abstand, den du einstellen kannst, ist `1`. Zusammen mit `keep_last` ergibt
das eine rollierende Woche täglicher Backups, die sich selbst pflegt.
Einstellungen › Backups zeigt, wann das nächste fällig ist.

Ein paar Dinge erledigt es für dich:

- **Neustarts setzen die Uhr nicht zurück.** palaia merkt sich, wann es
  zuletzt gesichert hat. War es ausgeschaltet, als ein Backup fällig war,
  schreibt es etwa eine Minute nach dem nächsten Start eins.
- **Ein Ordner, der scheitert, hält die anderen nicht auf.** Eine
  abgesteckte Festplatte wird gemeldet, und der nächste Ordner bekommt
  trotzdem sein Backup.
- **Nie zweimal gleichzeitig.** Drückst du **Jetzt sichern**, während
  gerade ein geplantes Backup in diesen Ordner geschrieben wird, sagt es dir
  nur, dass es schon unterwegs ist.

Hast du bisher `palaia backup --all-targets` über deinen eigenen Zeitplaner
ausgeführt (einen `cron`-Eintrag oder einen Timer), entferne ihn, sobald
`interval_hours` gesetzt ist — zwei Zeitplaner, die im selben Moment in
denselben Ordner schreiben, können sich in die Quere kommen.

**Ohne Backup-Passwort gilt dieselbe Warnung, und zwar umso mehr:** Diese
Datei kann als dein Hub dienen.
Richte das nur auf einen Ort, an dem du auch ein Passwort aufbewahren
würdest — ein verschlüsseltes Laufwerk oder eine Freigabe, die nur du lesen
kannst. Ein Ordner innerhalb der gespeicherten Daten von palaia selbst wird
glatt abgelehnt: Jedes Backup würde jedes frühere enthalten, und der Verlust
dieser Festplatte würde alle auf einmal mitnehmen.

Scheitert ein Backup — die Festplatte ist nicht eingehängt, die Freigabe ist
voll —, erfährst du es sofort statt erst später: Einstellungen › Backups
zeigt neben diesem Ordner, was schiefgegangen ist, und der Befehl sagt genau,
was schiefging, und endet mit einem Fehler. Jedes Backup, das palaia von
selbst oder aus dem Dashboard schreibt, löst außerdem ein Ereignis aus, das
du wie jedes andere an eine Benachrichtigung weiterleiten kannst —
einschließlich der Unterscheidung, ob es ein geplantes war oder eins, das du
gestartet hast.

![Automatische Backups mit einem Ordner: das letzte Backup, der Knopf Jetzt sichern und der nächste Lauf](./images/backup-folders.webp)

## Notizen nach Git kopieren {#copy-notes-to-git}

Jedes Gedächtnis bewahrt seine Notizen mit ihrem vollständigen Verlauf auf.
palaia kann das in ein Git-Repository kopieren, das dir gehört, zum Beispiel
ein privates Repository auf GitHub, sodass eine Kopie deiner Notizen auch
woanders liegt. Nur die Notizen kommen dorthin: keine Schlüssel, keine
Passwörter, keine Einstellungen von palaia selbst. Deshalb darf das zu einem
gehosteten Dienst gehen, wo ein vollständiges Backup das nicht sollte.

Dafür brauchst du die Anmeldung am Dashboard: Nur ein angemeldeter Inhaber
kann es einrichten, weil das hier eingegebene Zugriffstoken in dein
Repository schreiben kann.

1. Leg ein **leeres** privates Repository an und ein Zugriffstoken, das
   hineinschreiben darf. Auf GitHub: ein Fine-grained Token für genau dieses
   Repository mit **Contents: read and write**.
2. Öffne im Dashboard **Einstellungen › Backups**. Wähl auf der Karte
   **Notizen nach Git kopieren** neben dem Gedächtnis **Einrichten**.
3. Gib die HTTPS-Adresse des Repositorys ein (zum Beispiel
   `https://github.com/you/notes.git`), einen Branch (`main` passt) und das
   Token. Lass den Benutzernamen für GitHub leer; manche anderen Anbieter
   wollen deinen Kontonamen zusammen mit dem Token. **Speichern.**
4. **Jetzt kopieren.**

Danach werden die Notizen jedes Mal kopiert, wenn du auf **Jetzt kopieren**
drückst, und bei jedem geplanten Backup, falls du eins eingerichtet hast
(siehe oben). Die Kopie geht nur in eine Richtung, von palaia ins
Repository: palaia übernimmt nie Änderungen daraus.

- **Das Token wird verschlüsselt** im Geheimnis-Speicher von palaia abgelegt
  und nie wieder angezeigt. Um es zu ersetzen, klick auf den Stift
  (**Ändern**) und gib ein neues ein; lass das Feld leer, um es zu behalten.
- **Nur HTTPS.** Eine `http://`-Adresse, eine SSH-Adresse (`git@…`) oder
  eine Adresse mit einem Passwort darin wird abgelehnt.
- **Nichts wird je überschrieben.** Hat der Branch schon Commits, die nicht
  aus diesem Gedächtnis stammen, hört das Kopieren auf und sagt das. Nimm
  ein leeres Repository oder einen Branch, in den nur dieses Gedächtnis
  schreibt.
- **Nicht mehr kopieren** vergisst die Adresse und löscht das Token. Was
  schon kopiert wurde, bleibt in deinem Repository.
- **Ein mit rc15 oder rc16 gespeichertes Token**, mit dem auch ein externer
  Server oder ein Telegram-Bot eingerichtet ist, wird für keins von beiden
  genutzt, bis du sagst, wem es gehört: Die Zeile des Gedächtnisses unter
  **Notizen nach Git kopieren** fragt danach, mit **Er gehört zu dieser
  Kopie** und **Er gehört zum Tool**.

## Wiederherstellen {#restore}

Das Wiederherstellen besteht aus ein paar Schritten von Hand statt eines
Knopfs, und das mit Absicht — einen vollständigen Download wie diesen zurückzuholen ist ein
größerer, seltenerer Vorgang als alles andere, was das Dashboard im Alltag
tut, und es ist sicherer, ihn bewusst Schritt für Schritt zu machen, als ihn
versehentlich auf einer Webseite auszulösen.

Die Idee in drei Schritten: **palaia stoppen, seine gespeicherten Daten
durch den Inhalt deines Downloads ersetzen, wieder starten.**

### Wo die Daten von palaia liegen {#where-palaias-data-is}

Die Schritte unten stellen in das Docker-Volume `palaia_home` wieder her, den
Namen, den der Installer und die `docker run`-Befehle verwenden. Compose
stellt seinen Projektnamen davor: Aus `palaia/v3/deploy` gestartet, liegen
die Daten von palaia in `deploy_palaia_home`. Dort in `palaia_home`
wiederherzustellen, würde ein neues, leeres Volume füllen, und palaia würde
ohne jeden Fehler mit den alten Daten starten. Frag Docker deshalb zuerst
nach dem echten Namen, solange der Container von palaia noch existiert:

```bash
docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}'
```

Gibt das nichts aus, ist der Container schon weg: `docker volume ls` listet
die Volumes auf, und das von palaia ist das, dessen Name auf `palaia_home`
endet. Nimm diesen Namen überall dort, wo ein Schritt unten `palaia_home`
sagt.

### Ein verschlüsseltes Backup (`.zip`) {#an-encrypted-backup-zip}

Der eigene Befehl `restore` von palaia fragt nach dem Backup-Passwort, prüft
es, bevor er irgendetwas anfasst, und entpackt das Backup in die Daten von
palaia. Führ diese Befehle in dem Ordner aus, in dem die Datei liegt:

```bash
docker rm -f palaia

docker run --rm -it \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  --entrypoint palaia \
  ghcr.io/byte5ai/palaia:stable \
  restore /backup/palaia-backup-YOUR-FILE.zip --into /data --replace
```

`--replace` löscht zuerst die aktuellen Daten von palaia, und zwar erst,
nachdem das Passwort angenommen wurde: Ein falsches Passwort ändert nichts.
Wird die Wiederherstellung abgebrochen, während sie die Daten ersetzt
(beendet oder durch einen Stromausfall), schließt die nächste
Wiederherstellung, das nächste Backup oder der nächste Start von palaia sie
ab, sodass der Ordner entweder die alten Daten oder das ganze Backup
enthält, nie eine Mischung. Ein Backup, das während einer Wiederherstellung
startet, hält stattdessen mit einer Meldung an. Starte palaia dann wieder so, wie du es installiert hast:
`curl -fsSL https://get.palaia.ai | sh` beim Installer, den Befehl
`docker run -d …` unten bei der Einzeilen-Installation oder
`docker compose up -d` bei der Compose-Datei. Mit der Compose-Datei stoppst
du es mit `docker compose down` statt `docker rm -f palaia` und nimmst den
Namen seines Daten-Volumes anstelle von `palaia_home` (siehe
[Wo die Daten von palaia liegen](#where-palaias-data-is)).

**Ohne palaia** öffnet das kostenlose Tool [age](https://age-encryption.org)
die Datei auf jedem Computer, mit dem Backup-Passwort:

```bash
unzip palaia-backup-YOUR-FILE.zip
age -d -i key.age -o backup.tar.gz backup.tar.gz.age
```

age fragt nach dem Backup-Passwort. `backup.tar.gz` ist dann ein normales
Backup, und die Schritte unten stellen es wieder her, mit `backup.tar.gz`
als Dateinamen.

### Ein Backup ohne Passwort (`.tar.gz`) {#a-backup-without-a-password-targz}

Wenn du auf einem Server mit `curl -fsSL https://get.palaia.ai | sh`
installiert hast:

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

curl -fsSL https://get.palaia.ai | sh
```

Die letzte Zeile ist wieder der Installer: Er startet palaia mit denselben
Einstellungen wie vorher und behält die wiederhergestellten Daten. Er merkt
sich die Entscheidungen deiner ersten Installation, etwa palaia mit
`PALAIA_CLOUD=0` privat zu halten, also reicht die einfache Zeile.

palaia mit `PALAIA_FRESH=1` neu gestartet (siehe
[Installieren](/install/#update-or-start-fresh))? Sein Backup der alten
Daten liegt in `/var/backups/palaia/`, heißt
`palaia-backup-<date>T<time>Z.tar.gz`, und nur root kann es lesen. Es lässt
sich mit denselben Schritten wiederherstellen: Führ sie als root (`sudo -i`)
in diesem Ordner aus, mit dem Namen dieser Datei anstelle von
`palaia-backup-YOUR-FILE.tar.gz`. Ist ein Backup-Passwort festgelegt, ist es
stattdessen ein `.zip`, verschlüsselt wie jedes andere Backup, und wird so
wiederhergestellt, wie unter
[Ein verschlüsseltes Backup](#an-encrypted-backup-zip) beschrieben, mit dem
Passwort. `restore` von palaia läuft als eigener Benutzer von palaia, der
diesen Ordner nicht lesen kann; kopier die Datei deshalb vorher dafür heraus
und führ diese Schritte in `/tmp` aus:

```bash
sudo install -o 1000 -g 1000 -m 600 \
  /var/backups/palaia/palaia-backup-YOUR-FILE.zip /tmp/
cd /tmp
```

Wenn du mit dem einzeiligen Befehl aus [Installieren](/install/)
installiert hast:

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
```

Der Add-on-Supervisor (`palaia-addons`) bleibt von `docker rm -f palaia`
unberührt; er muss nur laufen. Hast du ihn auch entfernt, starte ihn wieder
mit dem zweiten Befehl aus [Installieren](/install/).

Der letzte Befehl ist der für Linux. Mit Docker Desktop (macOS/Windows)
startest du es stattdessen mit dem Docker-Desktop-Befehl aus
[Installieren](/install/) wieder — derselbe, mit `-p 8420:8420` anstelle der
Zeile `--network host`.

<!-- rc-channel-note -->
> **Release Candidate:** Bis `3.0.0` fertig ist, gibt es noch kein `stable`-Image. Wo ein
> Befehl oder eine Datei auf dieser Seite `ghcr.io/byte5ai/palaia:stable` sagt, nimm
> vorerst `ghcr.io/byte5ai/palaia:beta`.

Wenn du mit der docker-compose-Datei installiert hast, schlagen die ersten
Zeilen den Namen ihres Daten-Volumes nach (siehe
[Wo die Daten von palaia liegen](#where-palaias-data-is)):

```bash
cd palaia/v3/deploy     # the folder with your docker-compose.yml
VOLUME=$(docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
echo "$VOLUME"          # for example deploy_palaia_home
docker compose down

docker run --rm \
  -v "$VOLUME":/data \
  -v "$HOME/Downloads":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker compose up -d
```

`"$HOME/Downloads"` ist der Ordner, in dem deine Backup-Datei liegt; ändere
ihn, wenn du sie woanders gespeichert hast. Führ diese Befehle im Ordner mit
deiner Compose-Datei aus, damit `docker compose` sie findet.

Ersetze `palaia-backup-YOUR-FILE.tar.gz` durch den echten Namen der Datei,
die du heruntergeladen hast; die Schritte für die anderen Installationen
führst du in dem Ordner aus, in dem du sie gespeichert hast. Das `chown` gibt die Dateien dem Benutzer zurück, als der palaia
läuft (`1000`); ohne es kann palaia nach einer Wiederherstellung aus einem
älteren Backup seine Datenbanken nicht öffnen.

Öffne das Dashboard, sobald es wieder läuft — alles sollte genau so
aussehen wie zu dem Zeitpunkt, als du das Backup gemacht hast,
einschließlich deiner verbundenen Tools. Ausgenommen ist, was Add-ons für
sich selbst gespeichert haben: Das ist in keinem Backup (siehe
[Sichern](#back-up)).

Add-ons, die auf dem Server von palaia laufen, kommen von selbst zurück:
palaia lädt jedes noch einmal herunter und startet es in genau der Version,
die du freigegeben hast, mit denselben Einstellungen und auf derselben
Netzwerkroute. Dafür braucht der Server das Internet, und es kann ein paar
Minuten dauern. Solange steht unter **Add-ons › Installiert**, was palaia
gerade tut. Lässt sich ein Add-on nicht herunterladen oder starten, steht dort
der Grund, und palaia versucht es von selbst noch einmal. Ein Add-on, das
palaia nicht genau so starten kann, wie du es freigegeben hast, bleibt aus,
und dort steht, was zu tun ist.

Auf einem ganz neuen Rechner
funktioniert das genauso: Installier palaia dort zuerst (damit der leere
Speicherort für die Daten existiert) und führ dann die Schritte zum
Wiederherstellen darauf aus, bevor du irgendetwas verbindest.

## Noch nicht unterstützt {#not-yet-supported}

Wiederherstellen, indem du eine Datei direkt im Dashboard hochlädst, gibt es
noch nicht — die Offline-Schritte oben sind in diesem Release der einzige Weg
zurück.

Ein vollständiges Backup kann nur in einen Ordner gehen (ein lokales
Laufwerk oder eine eingehängte Freigabe). Andere Ziele, etwa ein
Cloud-Speicher-Bucket, gibt es nicht.

Um aus einem Ordner wiederherzustellen, in den palaia geschrieben hat, nimm
die neueste Datei `palaia-backup-*` darin (`.zip` mit Backup-Passwort,
`.tar.gz` ohne) — es ist dieselbe Art Datei, die dir der Knopf **Backup
herunterladen** gibt, und die Schritte oben funktionieren unverändert.
