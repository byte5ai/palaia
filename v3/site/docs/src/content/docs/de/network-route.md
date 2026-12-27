---
title: Wählen, wie palaia ins Internet kommt
description: Schick palaia, seine Add-ons und die KI-Werkzeuge auf deinem Server über einen Proxy oder einen Exit-Node deines Tailscale-Netzes, für alle zusammen oder einzeln, und prüfe, dass jedes ihn wirklich nutzt.
translated_from:
  _frontmatter: "fe8c1c1175"
  _intro: "b980009446"
  choose-a-route: "671e496c50"
  a-proxy: "07164d335c"
  a-tailscale-exit-node: "74fb6283be"
  a-different-route-for-one-part: "796b3acde4"
  what-always-stays-direct: "693cd5776a"
  check-that-it-works: "1c12d8df41"
  if-palaia-asks-for-the-password-again: "d25d17a173"
  let-your-ai-change-the-route: "ba45379da4"
  what-the-route-does-not-cover: "4dadde427b"
  the-browser-add-on: "c9a95005b8"
---

palaia verbindet sich für vieles mit dem Internet: um nach Updates zu suchen,
den Add-on-Katalog zu laden, für deine Messenger und Webhooks, für die Add-ons
selbst und für die KI-Werkzeuge auf deinem Server. Normalerweise nutzt all das
die eigene Verbindung dieses Servers, und die meisten Server brauchen nichts
anderes.

Unter **Einstellungen › Netzwerkroute** kannst du diesen Verkehr einen anderen
Weg nehmen lassen:

- über einen **Proxy**, für ein Firmennetz, das Verkehr nur über einen Proxy
  nach draußen lässt;
- über einen **Tailscale-Exit-Node**, ein Gerät in deinem Tailscale-Netz, das
  den Verkehr weiterleitet, etwa einen Router zu Hause oder im Büro. Nimm ihn
  für Dienste, die Anfragen aus Rechenzentren ablehnen oder drosseln, oder um
  von einer festen, bekannten Adresse aus ins Internet zu gehen.

Du wählst eine Route für den ganzen Server und, wo du sie brauchst, eine
andere für einen einzelnen Teil von palaia.

![Die Seite Netzwerkroute in den Einstellungen: Proxy ist als Route für den ganzen Server gewählt, darunter das Feld für die Proxy-Adresse](./images/network-route.webp)

## Eine Route wählen {#choose-a-route}

Unter **Route für den ganzen Server** wählst du eine von dreien:

| Route | Was passiert |
|---|---|
| Die eigene Verbindung dieses Servers | palaia verbindet sich so wie der Server selbst (die Voreinstellung). |
| Proxy | Alles geht über den Proxy, den du angibst. |
| Tailscale-Exit-Node | palaia tritt deinem Tailscale-Netz als eigenes Gerät bei und schickt den Verkehr über den Exit-Node, den du angibst. |

Mit der eigenen Verbindung dieses Servers nutzt palaia weiterhin einen Proxy,
der in seiner eigenen Umgebung gesetzt ist (`HTTPS_PROXY`).

Fülle dann aus, was die Route braucht, und drück **Speichern**. palaia
übernimmt sie sofort: Add-ons, deren Route sich ändert, starten einmal neu.

### Ein Proxy {#a-proxy}

- **Proxy-Adresse** beginnt mit `http://` oder `socks5://`, danach Host und
  Port, etwa `http://proxy.example.com:3128`. Schreib keinen Benutzernamen und
  kein Passwort in die Adresse.
- **Benutzername** und **Passwort** nur, wenn der Proxy sie verlangt. palaia
  bewahrt das Passwort in seinem Geheimnisspeicher auf und zeigt es nie wieder
  an; gib ein neues ein, um es zu ersetzen, oder klick auf den
  Papierkorb-Knopf (**Passwort entfernen**).
- Das Passwort gehört zu der Proxy-Adresse und dem Benutzernamen, mit denen du
  es gespeichert hast; palaia schickt es nie an einen anderen Proxy. Wenn du
  eins davon änderst, leert die Seite ein schon eingegebenes Passwort und fragt
  noch einmal danach, oder du wählst, ohne eins weiterzumachen. Ändere also
  zuerst die Adresse und gib dann das Passwort ein.

### Ein Tailscale-Exit-Node {#a-tailscale-exit-node}

- **Exit-Node** ist der Name des Geräts oder seine Tailscale-IP-Adresse. Gib
  das Gerät vorher in der Tailscale-Admin-Konsole als Exit-Node frei.
- **Tailscale-Auth-Key**: Erstelle einen in der Tailscale-Admin-Konsole unter
  **Settings › Keys**. palaia braucht ihn einmal, um deinem Netz beizutreten,
  und bewahrt ihn in seinem Geheimnisspeicher auf.
- Der Auth-Key gehört zu dem Exit-Node, mit dem du ihn gespeichert hast. Wenn
  du den Exit-Node änderst, leert die Seite einen schon eingegebenen Key und
  fragt noch einmal danach, oder du wählst, ohne einen weiterzumachen.

palaias eigenes Gerät in deinem Netz leitet nur palaias Verkehr weiter. Der
Server selbst und Tailscale, falls es auf dem Server läuft, behalten ihre
eigenen Routen.

## Eine andere Route für einen Teil {#a-different-route-for-one-part}

Unter **Route je Komponente** hat jeder Teil von palaia seine eigene Zeile:

- **palaia** selbst: Updates, der Add-on-Katalog, Messenger, Webhooks,
  Agenten-Ziele, verbundene Server und Anmeldungen;
- jedes **KI-Werkzeug** auf deinem Server, einschließlich seiner Anmeldung und
  seiner Installation;
- jedes installierte **Add-on**.

Jeder Teil nutzt die Route für den ganzen Server, außer du wählst für ihn
**Eigene Verbindung**, **Proxy** oder **Exit-Node**. Es gibt einen Proxy und
einen Exit-Node pro Server; eine Zeile wählt nur, welchen davon sie nutzt. So
kannst du zum Beispiel palaia bei seiner eigenen Verbindung lassen und nur ein
KI-Werkzeug über den Exit-Node schicken.

## Was immer direkt bleibt {#what-always-stays-direct}

Adressen in deinen eigenen Netzen gehen nie über die Route: der Server selbst,
dein Netz zu Hause oder im Büro und dein Tailscale-Netz (Adressen von `10.x`,
`172.16.x` bis `172.31.x`, `192.168.x` und `100.64.x` bis `100.127.x`, die
lokalen IPv6-Adressen, Namen ohne Punkt wie `nas` sowie Namen, die auf
`.local`, `.lan`, `.internal`, `.home.arpa` oder `.ts.net` enden). Ein verbundener Server oder Webhook in deinem eigenen Netz
funktioniert weiter wie bisher.

## Prüfen, ob es funktioniert {#check-that-it-works}

**Zustand der Route** oben auf der Seite zeigt den Proxy und den Exit-Node: ob
palaia sie erreichen kann und über welche Adresse palaia ins Internet geht.
**Jetzt prüfen** versucht es sofort noch einmal.

Jede Zeile unter **Route je Komponente** zeigt, wie es um diesen Teil steht:

| Zustand | Bedeutung |
|---|---|
| Funktioniert | Sein Verkehr geht über die Route; die Zeile zeigt die Adresse, über die er ins Internet geht. |
| Fehlgeschlagen | Die Route ist gesetzt, funktioniert aber gerade nicht. Die Zeile sagt, warum. |
| Noch nicht geprüft | palaia hat diesen Teil noch nicht geprüft. |
| Noch kein Verkehr über die Route | Die Route ist gesetzt, aber der Teil hat sich seitdem mit nichts verbunden. |
| Ignoriert die Route | Er lief, seit die Route gesetzt ist, aber nichts von seinem Verkehr ging über sie. Steht auch bei einem Add-on, das Proxy-Einstellungen nicht nutzt: Über eine Route hat es keinen Internetzugang. |
| Auf diesem Server nicht erzwungen | Dieser Server kann ihn nicht an die Route binden; er könnte sich also weiterhin direkt verbinden. |

Ein Teil, der auf einen Proxy oder einen Exit-Node gesetzt ist, weicht nie auf
die eigene Verbindung dieses Servers aus. Funktioniert die Route nicht, bleibt
dieser Teil offline, bis sie wieder funktioniert, und die Seite sagt das. Das
gilt auch für ein Add-on, das du selbst mit Docker startest: Es bleibt offline,
bis palaia es auf seine Route gesetzt hat, etwa innerhalb einer Minute.

Ein KI-Werkzeug ist an seine Route gebunden: Es kann sich nur mit der Route
und mit palaia selbst verbinden. Das braucht einen Linux-Kernel 6.7 oder
neuer; auf einem älteren steht in seiner Zeile **Auf diesem Server nicht
erzwungen**.

**Einstellungen › KI-Werkzeuge** zeigt das auch für jedes Werkzeug und sagt,
wenn seine Route nicht funktioniert.

## Wenn palaia noch einmal nach dem Passwort fragt {#if-palaia-asks-for-the-password-again}

palaia übernimmt das Proxy-Passwort und den Tailscale-Auth-Key einer früheren
Version einmal, beim ersten Start nach dem Update. Wenn du zur früheren Version
zurückgehst, dort eins davon änderst und wieder aktualisierst, oder wenn du
eine Testversion benutzt hast, kann palaia nicht erkennen, zu welcher Adresse
es gehört. Dann benutzt palaia es nicht, und auf der Seite steht **Gib das
Proxy-Passwort noch einmal ein** oder **Gib den Tailscale-Auth-Key noch einmal
ein**. Gib es für die gezeigte Adresse ein oder wähle, ohne eins
weiterzumachen.

Ein Backup enthält beide zusammen mit ihrer Adresse. Wenn du es mit einer
früheren Version von palaia wiederherstellst, findet diese Version keins von
beiden; gib sie dort noch einmal ein.

## Deine KI die Route ändern lassen {#let-your-ai-change-the-route}

Deine KI-App kann die Route mit den Einstellungs-Tools lesen und ändern, so
wie jede andere Einstellung (siehe
[Lass deine KI palaia verwalten](/manage-palaia/)). Bitte sie zum Beispiel:
„Schick die KI-Werkzeuge auf meinem palaia-Server über den Proxy.“ Sie setzt
das Proxy-Passwort und den Tailscale-Auth-Key als Geheimnisse, nie als
Einstellung, damit sie nie in einer Antwort auftauchen.

Bevor sie die Proxy-Adresse, den Benutzernamen oder den Exit-Node ändert,
entfernt sie das Passwort oder den Key, die für die bisherigen Angaben
gespeichert sind, und speichert danach die neuen. Hat inzwischen jemand anders
die Route geändert, speichern oder entfernen weder die Seite im Dashboard noch
deine KI etwas; die Seite zeigt dir zuerst die aktuellen Einstellungen.

## Was die Route nicht abdeckt {#what-the-route-does-not-cover}

- **Add-ons und Updates herunterladen.** Docker lädt sie selbst herunter und
  folgt Dockers eigener Proxy-Einstellung, nicht dieser.
- **palaia installieren.** Der Installationsbefehl läuft, bevor palaia läuft.
- **Der eigene Verkehr des Servers.** Programme auf dem Server, die palaia
  nicht gestartet hat, behalten die Verbindung des Servers.
- **Programme für verbundene Server.** Startet palaia einen verbundenen
  Server als Programm auf dem Server, bekommt es die Proxy-Einstellungen der
  Route, aber palaia kann es nicht daran binden: Ein Programm, das sie
  übergeht, verbindet sich direkt.

## Das Browser-Add-on {#the-browser-add-on}

Der [Browser](/marketplace/#the-browser) hatte früher eine eigene
Routen-Einstellung. Jetzt folgt er dieser Seite wie jedes andere Add-on. Eine
Route, die du dort eingestellt hattest, ist einmalig hierher umgezogen: Die
Zeile des Browsers unter **Route je Komponente** zeigt sie, und sein Proxy oder
Exit-Node hat die Felder oben ausgefüllt, falls sie noch leer waren. Das
frühere Gerät des Browsers in deinem Tailscale-Netz wird nicht mehr genutzt;
du kannst es in der Tailscale-Admin-Konsole entfernen.
