---
title: Zugangsdaten
description: Gib einen API-Schlüssel einmal in palaia ein. Deine KI-Apps und deine Skripte können ihn ab dann nutzen, ohne ihn je zu sehen.
translated_from:
  _frontmatter: "6af13c9c85"
  _intro: "ddc0846648"
  what-palaia-promises: "939386cbfd"
  what-it-cannot-prevent: "30bc521623"
  add-a-credential: "35bd7f79e2"
  use-it-from-an-ai-app: "0a82d257c4"
  use-it-from-your-scripts: "e93ae0261a"
  walkthrough-higgsfield: "22203fe476"
  when-a-request-is-refused: "6673019bae"
  behind-an-outbound-proxy: "c9c45d435d"
  the-palaia-command-on-your-computer: "1dd03c0523"
---

Agenten fragen immer wieder nach denselben API-Schlüsseln, und ein Schlüssel
darf weder in einer `.env`-Datei noch in einem Chat liegen. Mit
**Zugangsdaten** gibst du einen Schlüssel einmal ein, im Dashboard von
palaia. Ab dann kann jede KI-App und jeder Computer, den du zulässt, diesen
Dienst aufrufen. Keiner von ihnen hat den Schlüssel je in der Hand: palaia
fügt ihn jeder Anfrage auf dem Weg nach draußen hinzu. Um den Schlüssel zu
ändern, ersetzt du ihn einmal im Dashboard, und er ändert sich überall
gleichzeitig.

Hier geht es darum, die API eines Dienstes mit deinem Schlüssel aufzurufen.
Ein eigener Connector eines Dienstes für KI-Apps ist ein anderes Angebot mit
eigener Anmeldung; dafür brauchst du diese Seite nicht.

## Was palaia verspricht {#what-palaia-promises}

- **Dein Schlüssel verlässt palaia nur in Richtung seines Dienstes.** Er geht
  nur innerhalb einer Anfrage an genau die Adressen hinaus, die du
  eingetragen hast, über eine sichere Verbindung. Keine Antwort von palaia,
  kein Log, kein Verlaufseintrag und keine Fehlermeldung enthält ihn. Schickt
  der Dienst den Schlüssel in einer Antwort zurück, schwärzt palaia ihn.
- **Niemand kann einen neuen Schlüssel nutzen, bis du es festlegst.** Du
  wählst für jeden die Computer und Verbindungen von KI-Apps aus, die ihn
  nutzen dürfen.
- **Du entscheidest, wofür er genutzt werden darf.** Regeln blockieren
  Anfragen, die deine Agenten nie brauchen, oder erlauben nur eine bestimmte
  Zahl pro Tag. Du kannst einen Schlüssel jederzeit pausieren.
- **Du siehst jede Nutzung.** Die Seite Zugangsdaten listet auf, wer welchen
  Schlüssel wofür genutzt hat und was abgelehnt wurde; nie, was gesendet
  oder empfangen wurde.
- **Ein kopiertes Backup verrät nichts.** Vor dem ersten Schlüssel fragt
  palaia dich nach einem Backup-Passwort, und ab dann wird jedes Backup damit
  verschlüsselt.

## Was es nicht verhindern kann {#what-it-cannot-prevent}

Ein Agent, der von einem Text, den er liest, einer Webseite oder einem
Dokument, hereingelegt wird, kann deinen Schlüssel nicht aus palaia
herausholen. Er kann den Schlüssel aber trotzdem **nutzen**, im Rahmen
dessen, was du erlaubt hast. Dafür gibt es die Regeln und den Verlauf:
Erlaube nur die Adressen und Anfragen, die der Agent braucht, setz ein
Tageslimit und schau ab und zu in den Verlauf. Einen Computer, dem du nicht
mehr traust, meldest du unter **Einstellungen › Geräte** ab, dann kann er
nichts mehr nutzen.

## Zugangsdaten hinzufügen {#add-a-credential}

1. Öffne im Dashboard **Einstellungen › Zugangsdaten**. Zugangsdaten und
   Geräte brauchen die Anmeldung am Dashboard, damit niemand sonst in deinem
   Netzwerk festlegen kann, wer deine Schlüssel nutzen darf: Ist sie aus,
   bietet dir die Seite an, sie einzuschalten. Fragt palaia zuerst nach
   einem Backup-Passwort, leg es unter **Einstellungen › Backups** fest und
   komm zurück.
2. Klick auf **Zugangsdaten hinzufügen** und wähl die Art:
   - **Bearer-Token** — die meisten Dienste: Der Schlüssel wird als
     `Authorization: Bearer …` gesendet.
   - **Schlüssel im Header** — der Dienst nennt seinen eigenen Header, etwa
     `X-Api-Key`.
   - **Schlüssel in der URL** — der Dienst nimmt den Schlüssel nur als
     Parameter in der Adresse an, etwa `?api_key=…`; gib den Namen des
     Parameters ein.
   - **Higgsfield-API** — Schlüssel-ID und Schlüsselgeheimnis von Higgsfield.
3. Gib ihnen einen Namen (zum Beispiel `github`), schreib dazu, wofür sie
   sind (das lesen deine KI-Apps), und trag ein, wohin sie gesendet werden
   dürfen: die genaue Adresse des Dienstes, etwa `api.github.com`.
4. Trag unter **Umgebungsvariablen** den Namen ein, aus dem dein Programm den
   Schlüssel liest, zum Beispiel `GITHUB_TOKEN` (mehrere: mit Kommas
   trennen). Das brauchen nur Programme auf deinen Computern, und nur die
   Namen, die du hier einträgst, bekommen einen Platzhalter; ohne einen gibt
   `palaia run` deinem Programm nichts zu lesen. Namen, die palaia selbst
   braucht, etwa `PATH`, `HOME`, `SSL_CERT_FILE` oder `HTTPS_PROXY`, werden
   abgelehnt. Die Art Higgsfield bringt ihre Namen schon mit und zeigt kein
   solches Feld.
5. Füg den Schlüssel ein. Er wird verschlüsselt gespeichert und nie wieder
   angezeigt; um ihn zu ändern, gibst du einen neuen ein.
6. Hak unter **Wer sie nutzen darf** die Computer unter **Geräte** und die
   [Tool-Sets](/access/#tool-sets) unter **Verbindungen von KI-Apps** an, die
   sie nutzen dürfen.

Eine KI-App, die palaia verwalten darf, kann Zugangsdaten für dich
vorbereiten. Sie gibt dir dann den Link zu dieser Seite, wo du den Schlüssel
selbst eintippst. Keine KI-App kann einen Schlüssel eingeben, lesen oder
ändern oder sich selbst Zugriff geben.

## Aus einer KI-App nutzen {#use-it-from-an-ai-app}

Hak bei den Zugangsdaten unter **Wer sie nutzen darf › Verbindungen von
KI-Apps** das [Tool-Set](/access/#tool-sets) an, über das sich die KI-App
verbindet (die meisten Apps nutzen das Standard-Set). Jede App mit diesem
Tool-Set hat dann zwei Tools mehr: eins, das die Zugangsdaten auflistet, die
sie nutzen darf, und eins, das den Dienst mit einem davon aufruft. Bitte
deinen Assistenten, sie zu nutzen, zum Beispiel: „Nutze meine
Zugangsdaten `github`, um meine offenen Issues aufzulisten.“

## Aus deinen Skripten nutzen {#use-it-from-your-scripts}

Programme auf deinem Computer nutzen den Schlüssel über den kleinen Befehl
`palaia`.

1. Öffne im Dashboard **Einstellungen › Geräte**. Kopier unter **Gerät
   hinzufügen** die Zeile für das System des Computers und füg sie in sein
   Terminal ein. Sie installiert `palaia` und meldet den Computer an; du
   bestätigst ihn im Dashboard, nachdem du geprüft hast, dass der Code
   übereinstimmt.
2. Erteile diesem Computer die Zugangsdaten.
3. Starte dein Programm über palaia:

   ```sh
   palaia run -- python make_video.py
   ```

Dein Programm sieht einen Platzhalter in den Umgebungsvariablen, die du für
die Zugangsdaten angegeben hast (zum Beispiel `GITHUB_TOKEN` oder `HF_KEY`
für Higgsfield), und seine Anfragen an den Dienst laufen über palaia, das
den echten Schlüssel einsetzt. Anfragen an jede andere Adresse gehen direkt
und unverändert hinaus. Ein Programm, das palaia umgeht, sendet nur den
Platzhalter, den der Dienst ablehnt, also gelangt nichts nach außen.

Außerhalb deines Heimnetzes funktioniert das über deinen Cloud-Zugang
(siehe [Tool-Sets & Zugang](/access/)), sobald er eingeschaltet ist.

## Schritt für Schritt: Higgsfield {#walkthrough-higgsfield}

1. **Einstellungen › Zugangsdaten › Zugangsdaten hinzufügen**, Art
   **Higgsfield-API**. Die Adresse `api.higgsfield.ai` ist schon eingetragen;
   behalte den Namen `higgsfield-api`.
2. Füg deine **Schlüssel-ID** und dein **Schlüsselgeheimnis** aus den API-Einstellungen
   von Higgsfield ein.
3. Hak den Computer an, auf dem du Videos machst, und, wenn du willst, das
   Tool-Set, über das sich deine KI-App verbindet.
4. Optional: Füg eine Regel **POST an /** mit Tageslimit hinzu, damit ein
   außer Kontrolle geratenes Skript nicht deine Credits verbraucht.
5. Auf dem Computer: `palaia run -- python make_video.py`. Die Python- und
   JavaScript-Bibliotheken von Higgsfield finden die Platzhalter in
   `HF_KEY`, `HF_CREDENTIALS`, `HF_API_KEY` und `HF_API_SECRET` von selbst;
   du änderst nichts an deinem Skript.

## Wenn eine Anfrage abgelehnt wird {#when-a-request-is-refused}

Dein Programm oder deine KI-App bekommt eine kurze Antwort mit dem Grund,
und die Seite Zugangsdaten zeigt sie im Verlauf:

| Antwort | Was du tun kannst |
|---|---|
| not allowed for this caller | Hak den Computer oder die KI-App unter **Wer sie nutzen darf** an |
| not an address it may be sent to | Füg die Adresse oder den Pfad unter **Wohin sie geht** hinzu |
| the address is on a private network | Der Name des Dienstes zeigt in ein privates Netzwerk (ein Heim- oder Firmennetz, ein VPN oder Tailnet). Ist es ein Dienst, den du selbst betreibst, schalte unter **Wohin sie geht** **Der Dienst läuft in meinem eigenen Netzwerk** ein |
| could not be reached through the hub's outbound proxy | Dein palaia erreicht das Internet über einen Proxy, und der Proxy hat die Verbindung abgelehnt. Siehe [Hinter einem ausgehenden Proxy](#behind-an-outbound-proxy) |
| blocked by a rule / today's limit is used up | Ändere die Regel oder warte bis morgen |
| paused | Schalte **Pausiert** aus |
| no value entered yet | Füg den Schlüssel ein |
| the device is not signed in | Führ `palaia signin` auf diesem Computer aus |

## Hinter einem ausgehenden Proxy {#behind-an-outbound-proxy}

Erreicht dein palaia das Internet nur über einen Proxy (die Route **Proxy**
unter [Einstellungen › Netzwerkroute](/network-route/) oder die Einstellung
`HTTPS_PROXY`, üblich in Firmennetzen), gehen Schlüssel trotzdem nur an
Adressen außerhalb deiner privaten Netzwerke. palaia schlägt selbst nach,
wohin der Name des Dienstes zeigt, prüft diese Adresse und bittet den Proxy,
sich mit genau dieser Adresse zu verbinden, nicht mit dem Namen. Sonst würde
der Proxy den Namen selbst nachschlagen und könnte in deinem Netzwerk
landen. Ein Schlüssel, für den du **Der Dienst läuft in meinem eigenen
Netzwerk** eingeschaltet hast, wird über den Namen gesendet, weil es keine
Adresse gibt, an die sich der Proxy halten könnte.

Dafür muss palaia den Namen des Dienstes nachschlagen können. Ein Proxy, der
nur Verbindungen zu Namen erlaubt, die er kennt, lehnt eine Verbindung zu
einer bloßen Adresse ab. Die Anfrage scheitert dann mit „could not be
reached through the hub's outbound proxy“, und der Schlüssel geht nirgendwo
anders hin. Erlaube auf dem Proxy Verbindungen zu den Adressen des Dienstes.
Ein in
`HTTPS_PROXY` genannter SOCKS-Proxy kann keine Schlüssel übertragen: Nutze dort
einen HTTP- oder HTTPS-Proxy, oder trag den SOCKS-Proxy stattdessen unter
**Einstellungen › Netzwerkroute** ein.

## Der Befehl `palaia` auf deinem Computer {#the-palaia-command-on-your-computer}

Die Zeile aus **Einstellungen › Geräte** lädt den Befehl `palaia` in der
Version deines eigenen palaia herunter, prüft, dass es die veröffentlichte
Datei ist, und installiert ihn nach `~/.local/bin` (Mac und Linux) oder in
den Ordner `Programs\palaia` deines Benutzers (Windows). Dann meldet sie den
Computer an. Danach gilt:

| Befehl | Was er tut |
|---|---|
| `palaia run -- <command>` | Startet ein Programm, das die Zugangsdaten nutzen kann, die diesem Computer erteilt sind |
| `palaia status` | Zeigt dein palaia, diesen Computer und die Zugangsdaten, die er nutzen darf, nie ihre Werte |
| `palaia signin --hub <address>` | Meldet den Computer wieder an, zum Beispiel nachdem er abgemeldet wurde; `<address>` ist die Adresse, unter der du das Dashboard öffnest |
| `palaia signout` | Meldet den Computer ab und entfernt seinen Schlüssel. Kann palaia deinen Hub nicht erreichen oder den Schlüssel nicht lesen, ändert sich nichts, und es sagt dir Bescheid; entferne den Computer dann unter **Einstellungen › Geräte** und führ `palaia signout --local` aus |
| `palaia version` | Zeigt die Version |

Der eigene Schlüssel des Computers, mit dem er palaia beweist, dass er dieser
Computer ist, liegt im Schlüsselbund des Systems, wo es einen gibt (die
macOS Keychain, der Windows Credential Manager oder ein entsperrter Keyring
auf einem Linux-Desktop), sonst in einer Datei, die nur dein Benutzer lesen
kann.

Zwei Arten von Programmen können Zugangsdaten nicht über `palaia run` nutzen:
Programme, die mit Go älter als 1.27 auf einem Mac oder unter Windows gebaut
wurden, und `curl -q`. Ihre Anfragen scheitern, und der echte Schlüssel wird
nie gesendet.
