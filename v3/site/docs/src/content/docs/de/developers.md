---
title: Für Entwickler
description: Das Dateiformat, das Verbindungsprotokoll und das SDK, um dein eigenes Tool zu bauen — die technischen Details, die diese Anleitung sonst auslässt.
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

Der Rest dieser Website ist bewusst für Menschen geschrieben, die palaia
benutzen. Diese Seite ist die Ausnahme: für alle, die damit etwas bauen, es
erweitern oder einfach wissen wollen, was unter den einfachen Erklärungen
auf den anderen Seiten wirklich passiert.

## Das Dateiformat des Gedächtnisses {#the-memorys-file-format}

Was diese Anleitung ein Gedächtnis nennt, heißt in der technischen
Dokumentation `vault`: ein Ordner mit Markdown-Dateien, jede mit einem
kleinen YAML-Block am Anfang. Notizen verweisen über ihren Namen mit
`[[Note name]]` aufeinander, und das Ganze wird mit `git` versioniert. Das
vollständige, verbindliche Format — jedes Feld, jede Regel, wann eine Datei
gültig ist — steht im Repository:

- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs): Das
  Format selbst ist dort vollständig in der Datei `vault-format.md`
  beschrieben.
- [`v3/decisions/`](https://github.com/byte5ai/palaia/tree/main/v3/decisions):
  die festgehaltenen Entscheidungen dahinter, auch warum es eine
  Eigenentwicklung ist und nicht aus dem Code eines bestehenden Projekts
  abgeleitet.

Weil es nur Dateien sind, kannst du ein Gedächtnis mit ganz normalen
Werkzeugen lesen, per Skript bearbeiten oder versionieren. Dafür muss
palaias eigener Code nicht laufen.

## Das Verbindungsprotokoll {#the-connection-protocol}

Jede KI-App unter [Deine KI verbinden](/connect/) spricht mit palaia
über `MCP` (das Model Context Protocol). Das ist ein offener,
herstellerübergreifender Standard dafür, wie eine KI-App Tools findet
und aufruft, nichts speziell für palaia. Alles, was ihn spricht, kann sich
verbinden, auch ein Tool, das du selbst schreibst. Unter
[Eine andere KI-App](/connect/clients/generic/) findest du die reinen
Verbindungsdaten, die ein neuer Client braucht.

Die Anmeldung für Tools, die sich von außerhalb deines eigenen Netzwerks
verbinden, folgt dem Standardablauf `OAuth 2.1`. Auch das ist keine
Erfindung von palaia, also funktioniert jede Client-Bibliothek, die ihn schon
spricht, ohne palaia-eigenen Code.

Ein paar Details, auf die du beim Schreiben eines Clients stößt:

- Der Hauptweg zur Anmeldung ist eine Client-ID, die die `https://`-Adresse
  des veröffentlichten Metadaten-Dokuments des Clients ist, so wie es
  Claude, Claude Code und ChatGPT machen. Die dynamische
  Client-Registrierung funktioniert weiterhin, für ältere Clients.
- Jeder Client, der sich so anmeldet, ist ein öffentlicher Client, mit
  `PKCE` und ohne eigenes Geheimnis oder eigenen Schlüssel. Ein
  Metadaten-Dokument mit einer Liste
  `token_endpoint_auth_methods_supported` muss darin `none` nennen (ohne
  diese Liste darf es keine andere `token_endpoint_auth_method` angeben);
  eine Anmeldeanfrage, die trotzdem ein Geheimnis schickt, bekommt
  `invalid_client`.
- Die einzige Ausnahme ist ein Maschinen-Client, den der Betreiber des
  Servers mit
  `palaia oauth machine-client --name <name> --profile <tool set>`
  einrichtet (zum Beispiel `default` für `/mcp/default`): Er bekommt ein
  Geheimnis und meldet sich mit dem Grant `client_credentials` an,
  gebunden an diese eine Verbindung, ohne dass sich eine Person anmeldet.
- palaia stellt ein `refresh_token` nur für einen Client aus und akzeptiert
  es nur von ihm, wenn seine Registrierung diesen Grant enthält oder gar
  keine `grant_types` nennt. Ohne ihn meldet sich der Client neu an, wenn
  sein Zugriffstoken abläuft (standardmäßig nach 15 Minuten).
- Die Anmeldedaten für eine Verbindungsadresse werden unter
  `/.well-known/oauth-protected-resource/mcp/<tool set>` veröffentlicht, und
  jede Verbindungsadresse antwortet mit oder ohne Schrägstrich am Ende.

## Ein Add-on bauen {#building-an-add-on}

Die Tools unter Add-ons werden mit einem kleinen SDK gebaut, das sich
eigenständig installieren lässt. Es hängt nicht vom Code des Hubs ab und
bleibt deshalb auch nutzbar, wenn du palaias Server gar nicht betreibst. Es
deckt ab, was ein Tool über sich selbst angibt (was es von einem Nutzer
braucht, was es anfassen darf), und die Prüfungen, die ein Eintrag beim
Einreichen bestehen muss, darunter dieselbe Prüfung auf einfache Sprache,
nach der diese ganze Website geschrieben ist.

- [`v3/sdk/`](https://github.com/byte5ai/palaia/tree/main/v3/sdk): das SDK
  selbst, das Paket `palaia-addon-sdk` mit seinem Befehl `palaia-addon`. Es
  ist noch nicht veröffentlicht; bis dahin führst du es aus einem Checkout
  des Repositorys aus, mit `uv run --project v3/sdk palaia-addon --help`.
- [`v3/docs/addon-submission.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/addon-submission.md):
  das Einreichen von Anfang bis Ende.

## Automatisieren und auf Aktivität reagieren {#automating-and-reacting-to-activity}

Alles, was in einem Hub passiert — eine Notiz wird gespeichert, ein
Vorschlag erstellt, eine Sitzung verbindet sich —, wird als Ereignis
veröffentlicht, auf das ein Skript oder eine Automation reagieren kann, auch
mit Nachrichten an ein anderes System. Der Aufbau der Ereignisse und die
sichere Auswahl an Bedingungen, die eine Automation ausdrücken kann (nie
eine allgemeine Skriptsprache, eine bewusste Grenze), sind unter
[`v3/docs/events.md`](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md)
beschrieben.

## Von der Vorgängerversion kommen {#coming-from-the-previous-version}

Die Version vor dieser ist eingestellt: Sie bekommt keine neuen Funktionen,
und nur eine kritische Korrektur (Sicherheit, Datenverlust, ein kaputtes
Release) kann noch auf ihrem eigenen, getrennten Zweig landen. Wenn du sie
benutzt, fang stattdessen mit der
[Migrationsanleitung](https://github.com/byte5ai/palaia/blob/main/v3/docs/migrate-from-v2.md)
an. Sie erklärt, was übernommen wird, was sich ändert und was diese Version
noch nicht kann.

## Den Server selbst betreiben {#running-the-server-yourself}

Der Hub selbst — das Programm, *für* das diese ganze Website die
Dokumentation ist — ist Open Source. Seine eigene technische Dokumentation,
Notizen zur Architektur und die vollständigen Spezifikationen, nach denen
er gebaut wurde, liegen im Ordner `v3/` des Repositorys:

- [`v3/MASTERPLAN.md`](https://github.com/byte5ai/palaia/blob/main/v3/MASTERPLAN.md):
  was er ist und warum er so gebaut ist, wie er ist.
- [`v3/docs/`](https://github.com/byte5ai/palaia/tree/main/v3/docs): die
  eigene Referenz jedes Teilsystems.
- [`v3/specs/`](https://github.com/byte5ai/palaia/tree/main/v3/specs): die
  Arbeitspakete, falls du die ganze Geschichte einer Entscheidung willst und
  nicht nur ihr Ergebnis.
