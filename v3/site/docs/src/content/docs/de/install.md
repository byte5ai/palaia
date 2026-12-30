---
title: Installieren
description: Fünf Minuten, ein Befehl, dann dein Browser — so installierst du palaia auf jeder Plattform.
translated_from:
  _frontmatter: "1eb7c066b3"
  _intro: "8a48df9444"
  the-one-command: "67988bd140"
  raspberry-pi: "7ced49d695"
  prefer-a-config-file-or-already-run-other-containers: "899bc90072"
  on-a-server-that-already-runs-other-things: "b40f42c327"
  a-new-server: "c430ef7f27"
  check-first: "bcb1c025c2"
  options: "6edb283e05"
  when-a-port-is-taken: "c50de0b954"
  when-a-container-has-palaias-name: "c0d35377c2"
  update-or-start-fresh: "fbfa28672d"
  from-a-claude-chat-the-setup-extension: "44c93d5369"
  finding-it-on-your-network-palaialocal: "16f6b89435"
  later-updating: "161171e3da"
---

palaia läuft als ein einziger Container. Hast du schon Docker (Docker
Engine unter Linux oder Docker Desktop unter macOS/Windows), ist das hier
die ganze Installation.

![Der erste Schritt der Einrichtung: Du wählst, ob du palaia mit ChatGPT und Claude nutzt oder nur auf deinen eigenen Geräten](./images/install-welcome.webp)

## Der eine Befehl {#the-one-command}

Auf einem Linux-Rechner — einem Heimserver, einem NAS, einem Raspberry Pi:

```bash
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v palaia_addons_control:/run/palaia-addons \
  -e PALAIA_HUB_CONTAINER=palaia \
  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \
  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \
  --read-only --tmpfs /tmp \
  ghcr.io/byte5ai/palaia:stable supervisor
```

Der zweite Befehl startet den Add-on-Supervisor. Mit ihm kann palaia die Add-ons ausführen, die du aus seinem Store installierst; er ist der einzige Container von palaia mit Zugriff auf Docker, und er hat kein Netzwerk.

Mit Docker Desktop unter macOS oder Windows — jeder Befehl ist eine Zeile, also lassen sie sich genauso in
Terminal, PowerShell oder die Eingabeaufforderung einfügen:

```bash
docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp ghcr.io/byte5ai/palaia:stable supervisor
```

Die beiden Befehle für den Hub unterscheiden sich nur im Netzwerkteil; der
Befehl für den Supervisor ist auf beiden gleich. Unter Linux teilt sich der
Container das Netzwerk des Rechners, sodass sein Name, `palaia.local`, deine
anderen Geräte erreicht (siehe [unten](#finding-it-on-your-network-palaialocal)),
und `PALAIA_CLOUD_BIND` hält den Eingang für Cloud-KI-Apps auf dem Rechner
selbst. Docker Desktop führt Container in einer versteckten virtuellen
Maschine aus, deshalb werden dort stattdessen die Ports nach außen gereicht: 8420
für das Dashboard und 8422, der Eingang für Cloud-KI-Apps, nur für diesen
Rechner.

Die fünf zusätzlichen Flags beim Hub sperren ab, was ein Container-Prozess
ohne root-Rechte sonst noch erreichen könnte — an der Installation ändert
sich nichts, wenn du sie weglässt; sie machen es nur schwerer, aus dem
Container auszubrechen, falls darin je etwas kompromittiert würde.

Das holt das Image, startet beide Container und hält sie am Laufen (auch nach
einem Neustart des Rechners). Alles, was palaia speichert, liegt im Volume
`palaia_home`, der Container selbst ist also austauschbar — du kannst ihn
entfernen und neu anlegen, ohne etwas zu verlieren.

Öffne `http://palaia.local:8420/` in deinem Browser auf einem beliebigen
Gerät im selben Netzwerk — einem Laptop, einem Handy — oder
`http://localhost:8420/` auf dem Rechner selbst (mit Docker Desktop immer
`http://localhost:8420/`). Die Einrichtung von palaia öffnet sich von selbst
und führt dich Schritt für Schritt durch:

1. **Wie du palaia nutzt** — mit ChatGPT und Claude (sie erreichen palaia
   über eine sichere Webadresse und melden sich an; das Dashboard bleibt in
   deinem privaten Netzwerk) oder nur auf deinen eigenen Geräten.
2. **Dein erstes Gedächtnis** — ein Name wie `work`. Wofür es ist, ist
   optional; KI-Apps lesen das, um das passende Gedächtnis zu wählen.
3. **Dein Konto** — ein Benutzername und ein Passwort mit mindestens 12
   Zeichen. Nötig für ChatGPT und Claude; optional, wenn palaia privat
   bleibt. Der Passwortmanager deines Browsers kann ein starkes erzeugen und
   aufbewahren. Kein Passwortmanager? **Passwort vorschlagen** trägt ein
   langes, gut lesbares Passwort in beide Felder ein und zeigt es an, mit
   einem Knopf **Kopieren**. Speichere es, bevor du weitermachst: palaia kann
   es nicht noch einmal zeigen. Danach startet palaia einmal neu, und ab dann
   fragt das Dashboard nach diesem Konto.
4. **Cloud-Zugang** — nur für ChatGPT und Claude: die öffentliche
   `https://`-Adresse von palaia. palaia startet noch einmal neu und
   prüft dann diese Adresse so, wie ChatGPT und Claude sie erreichen. Mit
   **Nicht jetzt** bleibt die Anmeldung am Dashboard an.
5. **Eine KI-App verbinden** — die Schritte für die App, die du nutzt; sie
   enden, sobald palaia ihre erste Anfrage bekommt.
6. **Aufräumen** — ob palaia deine Gedächtnisse im Hintergrund mit einem
   KI-Modell aufräumt (Doppeltes zusammenführen, Zusammengehöriges
   verknüpfen) und mit welchem: ein KI-Werkzeug auf dem palaia-Server, ein
   API-Schlüssel oder gar kein Modell.

Die Einrichtung merkt sich, wo du bist: Nach einem Neuladen, einem Neustart
oder in einem anderen Browser unter derselben Adresse macht sie beim ersten
Schritt weiter, der noch offen ist. Unter [Deine KI verbinden](/connect/)
findest du jede App.

palaia spricht Englisch, Deutsch, Spanisch, Französisch und Italienisch: Die
Einrichtungsseite, die Einrichtung, das ganze Dashboard und die eigenen
Anmeldeseiten von palaia folgen der Sprache, die dein Browser bevorzugt, bei
jeder anderen Sprache Englisch. Um palaia in einer anderen dieser Sprachen zu
sehen, setz sie in den Spracheinstellungen deines Browsers an die erste
Stelle und lade die Seite neu.

Installierst du stattdessen auf einem Linux-Server?
[palaia zum Laufen bringen](/onboarding/) hat den einen Befehl, der auch
Docker und Tailscale einrichtet.
[Auf einem Server, auf dem schon anderes läuft](#on-a-server-that-already-runs-other-things)
weiter unten sagt, was er dort ändert, und nennt seine Optionen.

## Raspberry Pi {#raspberry-pi}

**Empfohlen:** Installier auf einem Raspberry Pi 4 oder 5 das 64-Bit-Raspberry-Pi-OS
mit Docker und führ [den einen Befehl](#the-one-command) aus, wie auf jedem
anderen Linux-Rechner.

> **Das Karten-Image ist experimentell.** Jedes
> [palaia-Release](https://github.com/byte5ai/palaia/releases) bringt ein
> Karten-Image mit, `palaia-appliance-v<version>.img.xz`, das weder ein
> Terminal noch ein eigenes Docker braucht. Es wird mit jedem Release gebaut
> und geprüft, wurde aber noch nie auf einem echten Pi gestartet
> ([#280](https://github.com/byte5ai/palaia/issues/280)). Bis das passiert
> ist, nutze es nur zum Ausprobieren, und nimm für ein palaia, auf das du
> dich verlässt, den Weg oben.

So probierst du das Image aus:

1. Lade das Image aus dem Release herunter.
2. Schreib es mit dem
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/) auf eine
   microSD-Karte oder eine USB-SSD: **Choose OS** › **Use custom**, dann
   die heruntergeladene Datei. Der Imager entpackt sie selbst.
3. Steck die Karte in den Pi, verbinde den Pi per Kabel mit deinem Netzwerk
   und schalte ihn ein. Beim ersten Start lädt er palaia herunter, das
   dauert ein paar Minuten.
4. Öffne `http://palaia.local/` (oder `http://palaia.local:8420/`) auf einem
   Laptop oder Handy im selben Netzwerk. Die Einrichtung von palaia öffnet
   sich, mit den Schritten oben.

SSH ist auf dem Image aus. Willst du dich über das Netzwerk am Pi anmelden,
schalte SSH in den Einstellungen des Raspberry Pi Imager ein (**Edit
settings** › **Services** › **Enable SSH**), bevor du die Karte schreibst.
Updates kommen über den Knopf **Jetzt aktualisieren** im Dashboard; siehe
[Später: aktualisieren](#later-updating).

## Lieber eine Konfigurationsdatei, oder laufen schon andere Container? {#prefer-a-config-file-or-already-run-other-containers}

Eine fertige Datei liegt unter `v3/deploy/docker-compose.yml` im
palaia-Repository. Sie ist eingerichtet wie der Linux-Befehl oben; ihre
ersten Zeilen nennen die drei Änderungen für Docker Desktop.

```bash
git clone https://github.com/byte5ai/palaia.git
cd palaia/v3/deploy && docker compose up -d
```

Oder ein Skript, das den passenden der beiden Befehle ausführt, ein paar
Plausibilitätsprüfungen macht (Docker vorhanden, Docker läuft wirklich) und
am Ende die Adresse ausgibt, die du öffnen sollst:

```bash
curl -fsSL https://get.palaia.ai/docker | bash
```

Keiner dieser drei Wege ist „richtiger“ als ein anderer — nimm den, der dazu
passt, wie du deine Container sowieso verwaltest.

## Auf einem Server, auf dem schon anderes läuft {#on-a-server-that-already-runs-other-things}

Auf einem Linux-Server, an dem du dich per SSH anmeldest, installiert eine
Zeile Docker und Tailscale, falls sie fehlen, nimmt den Server in dein
Tailnet auf, falls er noch in keinem ist, und startet palaia dort:

```bash
curl -fsSL https://get.palaia.ai | sh
```

Auf einem Server, auf dem schon andere Dienste laufen, weicht palaia aus,
nie die anderen. Es teilt sich Docker und die Tailscale-Verbindung samt
Namen des Servers, legt nur eigene Tailscale-Einträge an und stoppt,
zurücksetzt oder löscht nie etwas anderes. SSH, die Firewall, die Konten und
die Updates lässt es genau so, wie sie sind. Am Ende sagt der Installer, ob
die anderen Dienste so sind wie vorher, und nennt alle, bei denen das nicht
so ist.

### Ein neuer Server {#a-new-server}

Ein Server, auf dem vorher nichts lief, verlässt sich für seine Sicherheit
auf palaia. Deshalb bietet die KI-geführte Einrichtung an, ihn abzusichern,
und tut das erst, wenn du zustimmst: dein eigener Login mit einem Schlüssel
von deinem Computer und einem Passwort, das du wählst, Passwort-Logins
abgeschaltet (für jedes Konto, auch das des Anbieters), automatische
Sicherheitsupdates, Schutz gegen das Erraten von Passwörtern und eine
Firewall, die nur SSH und dein privates Tailscale-Netzwerk hereinlässt. Der
Login deines Anbieters bleibt, mit deinem Schlüssel. SSH bleibt mit deinem
Schlüssel aus dem Internet erreichbar, es sei denn, du entscheidest dich, es
zu schließen: Die Einrichtung fragt einmal und empfiehlt, es offen zu
lassen, denn falls Tailscale je ausfällt, kommst du mit deinem Schlüssel
trotzdem hinein. Schließt du es, prüft die Einrichtung zuerst, ob dein Login
über Tailscale funktioniert; besteht diese Prüfung nicht innerhalb von 10
Minuten, öffnet der Server SSH von selbst wieder (nur mit Schlüssel). Ohne
Terminal auf deinem Computer gibt es keinen Schlüssel: Du bekommst
automatische Updates, das Sperren von Passwort-Ratern und die Firewall, aber
der Passwort-Login bleibt, sodass jeder im Internet weiterhin versuchen
kann, das Passwort zu erraten. Die Einrichtung bietet an, die Absicherung
später von einem Computer mit Terminal aus abzuschließen. Die Prüfung unten
sagt, ob ein Server als neu gilt; ist sie sich nicht sicher, gilt er als
einer, der schon vorher eingerichtet war, und nichts ändert sich.

Auf einem abgesicherten Server läuft der Helfer von palaia für die
[KI-Werkzeuge auf deinem Server](/ai-tools/) unter dem eigenen Benutzer von
palaia. Lief er vorher unter deinem Konto, installiert der Installer die
Tools aus deinem Konto noch einmal für den Benutzer von palaia, und das Ende
der Installation, die Übersicht und **Einstellungen › KI-Werkzeuge** nennen
die Tools, bei denen du dich neu anmelden musst; deine eigenen Anmeldungen
bleiben bei deinem Konto. Eine Firewall-Regel, die du später hinzufügst,
bleibt, wie sie ist, und die Prüfung nennt sie. Die Einrichtungsdatei für
einen neuen Cloud-Server unter
[palaia zum Laufen bringen](/onboarding/) sichert den Server standardmäßig
genauso ab; `PALAIA_SECURE="no"` darin lässt den Server so, wie dein Anbieter
ihn eingerichtet hat.

Ist der Server noch nicht in deinem Tailnet, öffnet der Installer dieselbe
einmalige Einrichtungsseite wie bei einem neuen Cloud-Server, unter
`http://<server-address>:8420/`, und gibt ihre Adresse und ihren Code aus.
Diese Seite spricht Englisch, Deutsch, Spanisch, Französisch oder
Italienisch, je nachdem, was dein Browser bevorzugt.

### Erst prüfen {#check-first}

Um zu sehen, was der Installer tun würde, führ die Prüfung aus. Sie schaut
nur und ändert nichts:

```bash
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

Sie listet auf, ob palaia schon da ist, die anderen Container und Programme,
Tailscale mit seinem Namen und seinen Einträgen und die Firewall. Dann sagt
sie, was palaia nutzen würde: seinen Port, seine Adresse und seine
Cloud-Adresse, und ob der Server neu ist.
Ihre letzte Zeile nennt die Optionen, die du an die Installationszeile
anhängen sollst, oder sagt `options: none`. Die KI-geführte Einrichtung unter
[palaia zum Laufen bringen](/onboarding/) führt diese Prüfung als Erstes
aus.

### Optionen {#options}

Eine Option kommt direkt vor `sh`, so wie bei der Prüfung oben. Mehrere
stehen nebeneinander, zum Beispiel
`curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=memory PALAIA_INSTALL_PORT=8430 sh`.

- **`PALAIA_TS_HOSTNAME=<name>`** — der Name von palaia in deinem Tailnet
  und damit seine Adresse: `http://<name>/`. Standard ist `palaia`. Ein
  Server, der schon in deinem Tailnet ist, behält den Namen, den er dort hat,
  weil andere Dienste über ihn erreicht werden; der Installer sagt das. In
  der Einrichtungsdatei für einen neuen Cloud-Server macht die Zeile
  `PALAIA_TS_HOSTNAME` dasselbe. Einen Server später umzubenennen geht nur,
  bevor die Einrichtung von palaia abgeschlossen ist; die
  [Deploy-Hinweise](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md)
  haben die Schritte.
- **`PALAIA_INSTALL_PORT=<port>`** — der Port von palaia für seine
  Einrichtungsseite und das Dashboard. Standard ist `8420`.
- **`PALAIA_FRESH=1`** — neu anfangen statt aktualisieren (siehe unten).
- **`PALAIA_CLOUD=0`** — palaia privat halten: kein Cloud-Zugang für
  ChatGPT und Claude. Spätere Läufe und Updates halten es privat, so wie nach
  „Privat lassen“ auf der Einrichtungsseite, bis ein Lauf mit
  `PALAIA_CLOUD=1` kommt.
  Ein vorher eingerichteter Cloud-Zugang bleibt, und der Installer sagt das:
  Wähl im Dashboard von palaia unter Einstellungen › Zugang & Anmeldung
  **Privat**, um KI-Apps aus dem Internet draußen zu halten.

Der Kommentar oben im
[Installer](https://github.com/byte5ai/palaia/blob/main/v3/deploy/get-palaia.sh)
listet jede Option auf.

### Wenn ein Port belegt ist {#when-a-port-is-taken}

Nutzt schon ein anderes Programm, ein anderer Container oder ein
Tailscale-Eintrag den Port von palaia, hält der Installer an, bevor er
palaia startet. Er nennt, was den Port nutzt, und einen freien Port, den du
nehmen kannst. Führ die Zeile mit diesem Port noch einmal aus, zum Beispiel
`curl -fsSL https://get.palaia.ai | PALAIA_INSTALL_PORT=8430 sh`; die
Einrichtungsseite und die Adresse von palaia nutzen ihn dann. Nutzt im
Tailnet schon etwas anderes Port 80, behält die Adresse von palaia ihre
Portnummer, zum Beispiel `http://palaia:8420/`.

Der Cloud-Zugang läuft über Tailscale auf Port 443 des Servernamens. Hat
schon ein anderer Dienst diesen Port, nutzt palaia 8443 oder 10000, und
seine Cloud-Adresse endet auf diesen Port, zum Beispiel
`https://palaia.<your-tailnet>.ts.net:8443`. Der Installer sagt, warum. Sind
alle drei belegt, lässt palaia den Cloud-Zugang weg und funktioniert nur in
deinem privaten Netzwerk.

### Wenn ein Container den Namen von palaia hat {#when-a-container-has-palaias-name}

Die Container von palaia heißen `palaia` und `palaia-addons`. Gibt es schon
einen Container mit einem dieser Namen, den nicht palaia gestartet hat,
entfernt der Installer ihn nie. Die Prüfung sagt das, und die Installation
hält an, bevor sie etwas ändert, mit dem einen Befehl, der das löst, zum
Beispiel
`curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh`,
der palaia unter einem anderen Namen daneben installiert.

### Aktualisieren oder neu anfangen {#update-or-start-fresh}

Führst du die Zeile auf einem Server mit palaia noch einmal aus, wird palaia
aktualisiert. Es behält die Daten von palaia, seine Ports, seinen Namen und
deine Entscheidung zum Cloud-Zugang: Ein privat gehaltenes palaia bleibt
privat, eins mit Cloud-Zugang behält ihn, bis ein Lauf mit `PALAIA_CLOUD=1`
oder `PALAIA_CLOUD=0` kommt. Ist palaia schon da, fragt die KI-geführte
Einrichtung, ob aktualisiert oder neu angefangen werden soll.

Die Zeile installiert das neueste Release von palaia. Solange es noch kein
Release gibt, installiert sie die neueste Testversion und sagt das. Mit
`PALAIA_CHANNEL=beta` installiert sie, was neuer ist: das neueste Release
oder die neueste Testversion.

**Aus dem Dashboard aktualisieren.** Die Zeile richtet auch den kleinen
Updater hinter dem Knopf **Jetzt aktualisieren** im Dashboard ein; siehe
[Später: aktualisieren](#later-updating).

Um stattdessen neu anzufangen, häng `PALAIA_FRESH=1` an. Der Installer
stoppt palaia und sichert seine Daten nach `/var/backups/palaia/`, in eine
Datei, die nur root lesen kann. Erst wenn dieses Backup geklappt hat und auf
der Festplatte liegt, löscht er den Container und die Daten von palaia, und
sonst nichts: Das Backup muss jede Datei enthalten (der Installer prüft
zuerst, dass palaia sie alle lesen kann), es wird bis zu seinem Ende so
zurückgelesen, wie `palaia restore` es liest, und mit festgelegtem
Backup-Passwort muss es verschlüsselt sein. Scheitert etwas davon, wird
nichts gelöscht, und palaia läuft weiter. Um diese Daten später
zurückzuholen, siehe
[Sichern & wiederherstellen](/backup-restore/#restore).

### Aus einem Claude-Chat: die Einrichtungs-Erweiterung {#from-a-claude-chat-the-setup-extension}

Mit Claude Desktop auf einem Mac- oder Windows-Computer kann Claude palaia aus
einem ganz normalen Chat auf deinem Server installieren, ohne Terminal und
ohne den Code-Tab. Eine kleine Erweiterung, **palaia setup**, gibt ihm die
drei Schritte, die es braucht: den Server prüfen, den Installer starten und
die Installation verfolgen, bis die Adresse und der Code der
Einrichtungsseite erscheinen.

Du brauchst einen Linux-Server, an dem du dich als `root` anmelden kannst
(die meisten Anbieter geben dir root), oder als Benutzer, der `sudo` ohne
Passworteingabe nutzen darf, und ein kostenloses
[Tailscale](https://tailscale.com/)-Konto mit der Tailscale-App auf dem
Gerät, von dem aus du palaia öffnen wirst.

1. Lade `palaia-setup.mcpb` aus dem neuesten v3-Release auf der
   [Release-Seite von palaia](https://github.com/byte5ai/palaia/releases)
   herunter (unter **Assets**).
2. Klick doppelt auf die Datei. Claude Desktop zeigt die Erweiterung und
   bittet dich, sie zu installieren (oder: **Settings › Extensions ›
   Advanced settings › Install Extension…**).
3. Gib in den Einstellungen der Erweiterung die Adresse deines Servers ein,
   den Benutzernamen, den dir dein Anbieter gegeben hat, und das
   Server-Passwort, das dein Anbieter dir angezeigt oder gemailt hat. Meldest
   du dich mit einem SSH-Schlüssel an, lass das Passwort leer: Dein üblicher
   Schlüssel (`~/.ssh/id_ed25519`, `id_ecdsa` oder `id_rsa`) und ein
   laufender SSH-Agent werden zuerst versucht, und **SSH key** wählt eine
   andere Schlüsseldatei. Das Passwort und die Passphrase eines Schlüssels
   bleiben im sicheren Speicher deines Computers (Keychain auf einem
   Mac, Credential Manager unter Windows); sie landen nie in
   einem Chat.
4. Bitte Claude in einem neuen Chat: „Richte palaia auf meinem Server ein.“
   Es prüft zuerst den Server, was nichts ändert, sagt dir, was es gefunden
   hat, und fragt, bevor sich etwas ändert. Dann startet es den Installer
   und gibt dir Adresse und Code der Einrichtungsseite; die Seite geht weiter
   wie unter [Ein neuer Server](#a-new-server) und
   [palaia zum Laufen bringen](/onboarding/).

Um palaia später zu aktualisieren, frag Claude genauso: Die Erweiterung führt
den Installer noch einmal aus, und der behält deine Daten.

**Was die Erweiterung kann und was nicht.** Sie führt genau drei feste
Befehle auf deinem Server aus: die Prüfung von palaia (`PALAIA_CHECK=1`), die
Installationszeile von palaia (die oben, mit den Optionen, die die Prüfung
nennt) und das Lesen des Installer-Logs. Einen anderen Befehl kann sie nicht
ausführen, also kann sie auch keinen neuen Server absichern; das macht die
KI-geführte Einrichtung unter [palaia zum Laufen bringen](/onboarding/) über
ein Terminal. Bei der ersten Verbindung merkt sie sich den Schlüssel deines
Servers; zeigt der Server später einen anderen, hält sie an, bevor sie dein
Passwort sendet, und nennt dir seinen neuen Fingerabdruck. Claude kann diesen
Schlüssel nicht für dich annehmen. Nur wenn du den Server neu eingerichtet
hast: Vergleich den Fingerabdruck mit dem, den die Konsole deines
Server-Anbieters zeigt, trag ihn in den Einstellungen der Erweiterung unter
**Accept a changed server key** ein, beende dann die Claude-App und öffne
sie neu.
Das übernimmt genau diese eine Änderung, einmal; danach kannst du das Feld
leeren.

Sobald palaia läuft, leere das Passwortfeld der Erweiterung und entferne die
Erweiterung unter **Settings › Extensions**. Die Sicherheitshinweise stehen
im [Bedrohungsmodell](https://github.com/byte5ai/palaia/blob/main/v3/docs/security/threat-model.md#79-the-setup-extension-issue-656).

## Im Netzwerk finden: `palaia.local` {#finding-it-on-your-network-palaialocal}

Der Container meldet sich in deinem lokalen Netzwerk als `palaia.local`,
sodass du dir keine IP-Adresse merken musst: `http://palaia.local:8420/`
öffnet ihn von deinen anderen Geräten aus, so wie eine Home-Assistant-Box
unter ihrem Namen und `:8123` aufgeht. Das `:8420` bleibt Teil der Adresse —
der Container läuft ohne besondere Rechte, und der normale Web-Port (80)
bräuchte sie. Ob der Name deine Geräte erreicht, hängt davon ab, wie deine
Container-Umgebung Netzwerkverkehr behandelt:

- **Docker unter Linux** — der Linux-Befehl und die Compose-Datei lassen den
  Container im eigenen Netzwerk des Rechners laufen, sodass `palaia.local`
  für andere Geräte im selben Netzwerk auflöst, die das unterstützen (die
  meisten Desktops und Handys tun das). Manche Router lassen den Namen nicht
  zwischen getrennten Netzwerken wandern, etwa in ein Gäste-WLAN.
- **Docker Desktop (macOS/Windows)** führt Container in einer versteckten VM
  aus, sodass die Ankündigung nie dein echtes Netzwerk erreicht.
  `palaia.local` löst hier nicht auf — nimm `http://localhost:8420/` auf
  diesem Computer.

So oder so hängt an der Einrichtung nichts davon ab, dass das klappt. Unter
Linux funktioniert immer die eigene IP-Adresse des Rechners mit `:8420`, zum
Beispiel `http://192.168.1.20:8420/`, und auch der Einrichtungsassistent ist
dort erreichbar. `docker logs palaia` listet die Adressen des Rechners in der
Zeile auf, die mit `mdns_announce: advertising` beginnt.

## Später: aktualisieren {#later-updating}

**Einstellungen › Updates** im Dashboard zeigt die Version, die du nutzt, und
ob es eine neuere gibt. **Jetzt prüfen** fragt sofort nach; wird eine neuere
Version veröffentlicht, erscheint außerdem oben im Dashboard ein Hinweis, mit
demselben Knopf **Jetzt aktualisieren** oder Befehl wie unter
Einstellungen › Updates.

**Welche Updates du bekommst**, entscheidest du dort:

- **Nur Releases** (der Standard) — fertige Releases.
- **Auch Testversionen** — auch die Testversionen, die früher kommen und
  noch Ecken und Kanten haben können. palaia bietet dann an, was neuer ist:
  das neueste Release oder die neueste Testversion.

Die Auswahl gilt sofort; palaia startet dafür nicht neu. Vor dem ersten
Release hat „Nur Releases“ noch nichts anzubieten und sagt das.

**Jetzt aktualisieren.** Auf einem Server, der mit der Zeile
`get.palaia.ai` eingerichtet wurde, und auf dem Raspberry-Pi-Image hat
palaia einen kleinen Updater neben sich. Dann zeigt Einstellungen › Updates
**Jetzt aktualisieren**, wenn ein Update bereitsteht: palaia lädt die neue
Version herunter, startet damit neu, und die Seite zeigt, wie es gelaufen
ist. Deine Daten, Ports, dein Name und dein Cloud-Zugang bleiben. Startet die
neue Version nicht, läuft die alte weiter, und die Seite sagt, warum. Ein
Server, der eingerichtet wurde, bevor es den Updater gab, bekommt ihn, wenn
du die Zeile `get.palaia.ai` noch einmal ausführst.

Was der Updater kann und was nicht:

- Er aktualisiert nur auf eine neuere, veröffentlichte Version von palaia. Er
  geht nie auf eine ältere zurück und installiert nie etwas anderes.
- Auf einem mit der Zeile eingerichteten Server führt er den Installer der
  neuen Version mit den Optionen aus, mit denen dein palaia installiert
  wurde, genau wie ein erneuter Lauf der Zeile. Auf dem Raspberry Pi stellt
  er palaia auf das neue Image um und bringt den Helfer für die
  KI-Werkzeuge und sich selbst auf dieselbe Version; das nächste Update
  läuft also schon mit dem neuen Updater. Ein Pi, der mit einem Image vor
  `3.0.0-rc23` bespielt wurde, behält Helfer und Updater seines Images:
  Sein Updater erneuert sie noch nicht.
- Er öffnet keinen Port und lauscht nicht im Netzwerk. Er reagiert nur auf
  eine Anfrage, die palaia in seinen eigenen Datenordner schreibt.

**Ohne den Updater** sagen der Hinweis oben im Dashboard und
Einstellungen › Updates, was bei deiner Art von Installation zu tun ist: der
eine Befehl, der das Update installiert, mit einem Kopierknopf, oder der App
Store, der es erledigt. Deine Daten bleiben in jedem Fall erhalten: Sie
liegen im Volume `palaia_home`, getrennt vom Programm.

- **Eingerichtet mit der Zeile `get.palaia.ai`**, bevor es den Updater gab
  oder wo er sich nicht einrichten ließ: Führ die Zeile auf dem
  palaia-Server noch einmal aus. Sie installiert die neue Version und den
  Updater und behält deine Daten, deinen Namen, deine Ports und deinen
  Cloud-Zugang; danach sind Updates ein Klick.

  ```bash
  curl -fsSL https://get.palaia.ai | sh
  ```

  Hast du **Auch Testversionen** gewählt, sagt die Zeile im Dashboard
  zusätzlich `PALAIA_CHANNEL=beta`, und eine Installation mit anderen
  Optionen (anderer Container-Name, kein Tailscale) bekommt diese Optionen
  ebenfalls in die Zeile.
- **Raspberry-Pi-Image**: Der Updater kommt mit dem Image. Fehlt der Knopf
  trotzdem, melde dich am Pi an (Tastatur und Bildschirm oder SSH) und führ
  die Zeile aus, die das Dashboard zeigt. Sie lädt die neue Version herunter,
  startet palaia damit neu und schaltet den Knopf wieder ein; für Version
  `3.0.0` lautet sie:

  ```bash
  sudo docker pull ghcr.io/byte5ai/palaia:3.0.0 && echo PALAIA_IMAGE=ghcr.io/byte5ai/palaia:3.0.0 | sudo tee /etc/palaia/palaia.env >/dev/null && sudo systemctl restart palaia palaia-addons && sudo systemctl start --no-block palaia-updater-setup
  ```

  Ein Pi, der mit einem Image von `3.0.0-rc12` bis `3.0.0-rc14` beschrieben
  wurde, hat keinen Updater. Er wird mit
  `sudo docker pull ghcr.io/byte5ai/palaia:beta && sudo systemctl restart palaia`
  aktualisiert; der Knopf und der Add-on-Supervisor kommen erst mit einem
  neueren Pi-Image.
- **Gestartet mit den beiden `docker run`-Befehlen** aus
  [Der eine Befehl](#the-one-command): Lade die neue Version herunter und
  entferne erst, wenn das geklappt hat, beide Container und führ beide
  Befehle erneut aus. Das Dashboard zeigt alles davon, fertig zum Kopieren,
  mit dem Tag der angebotenen Version: unter Linux ein Befehl, der bei einem
  gescheiterten Download anhält, mit Docker Desktop zwei Schritte, zuerst
  der Download. Wurde palaia ohne Port 8422 gestartet, prüft ein Schritt
  dazwischen, ob der Port frei ist. Für ein Release:

  ```bash
  docker pull ghcr.io/byte5ai/palaia:stable
  # only once the download worked:
  docker rm -f palaia palaia-addons
  # then both `docker run` commands from "The one command", unchanged
  ```

  Hast du in diesen Befehlen einen Namen, einen Port oder das Volume
  geändert, ändere es wieder genauso. Mit einem anderen Volume-Namen startet
  ein leeres palaia. Deine Daten liegen weiter im alten Volume.
- **Docker Compose**: Führ im Ordner mit deiner Compose-Datei die Zeile aus,
  die das Dashboard zeigt. Sie setzt zuerst beide palaia-Images in
  `docker-compose.yml` auf den Tag der angebotenen Version und behält die
  alte Datei als `docker-compose.yml.bak`. Dann fragt sie Docker Compose,
  welche Version es starten würde, und hält vor dem Download an, wenn eine
  Variable (`palaia:${PALAIA_TAG}`) oder ein Digest (`@sha256:…`) in der
  Datei noch eine andere auswählt; setz diese Zeilen dann selbst. Für ein
  Release:

  ```bash
  sed -i.bak -E 's#(ghcr\.io/byte5ai/palaia):[A-Za-z0-9_.-]+#\1:stable#' docker-compose.yml && docker compose config --images | awk -v repo=ghcr.io/byte5ai/palaia -v want=ghcr.io/byte5ai/palaia:stable -v msg='palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' 'index($0, repo ":") == 1 || index($0, repo "@") == 1 { n++; if ($0 != want) bad = 1 } END { if (bad || n == 0) { print msg > "/dev/stderr"; exit 1 } }' && docker compose pull && docker compose up -d
  ```

  Unter Windows, ohne `sed`: Ändere in beiden palaia-Zeilen von
  `docker-compose.yml` selbst, was auf `palaia:` folgt, auf den Tag
  (`stable` für ein Release), und führ dann den Befehl für Windows aus dem
  Dashboard in PowerShell aus. Er prüft dasselbe und funktioniert in Windows
  PowerShell und PowerShell 7:

  ```powershell
  $p = @(docker compose config --images | Where-Object { $_ -like 'ghcr.io/byte5ai/palaia:*' -or $_ -like 'ghcr.io/byte5ai/palaia@*' }); if ($p.Count -gt 0 -and @($p | Where-Object { $_ -ne 'ghcr.io/byte5ai/palaia:stable' }).Count -eq 0) { docker compose pull; if ($?) { docker compose up -d } } else { Write-Host 'palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' }
  ```

  `docker compose pull && docker compose up -d` allein holt die Version, die
  deine Compose-Datei nennt: `ghcr.io/byte5ai/palaia:stable` für Releases,
  `ghcr.io/byte5ai/palaia:beta`, wenn du auch Testversionen bekommst. Auf einem
  Synology-NAS ohne Terminal aktualisierst du stattdessen im Container
  Manager: [Synology: später aktualisieren](/install-synology/#later-updating).
- **Ein App Store zum Selbsthosten** (Umbrel, CasaOS, Runtipi, TrueNAS
  SCALE): Der Store aktualisiert palaia. Öffne ihn dort, wo du palaia
  installiert hast, und installier das Update dort; das Dashboard nennt den
  Store. Ein Eintrag ist eventuell noch nicht in jedem Store verfügbar.
- **Alles andere** — eine Installation, die palaia nicht erkennt — verlinkt
  auf diesen Abschnitt. Such oben deine Art von Installation und nimm ihren
  Befehl.
