---
title: Fehlerbehebung & FAQ
description: Die Dinge, die tatsächlich schiefgehen, und was du jeweils dagegen tust.
translated_from:
  _frontmatter: "64d198b019"
  _intro: "e4cd60cacd"
  first-let-the-hub-check-itself: "edc4e87eef"
  sign-in-fails-immediately-every-time-for-every-ai-tool: "2adf1fcf50"
  i-forgot-my-password: "d1217f23fe"
  chatgpt-can-look-things-up-but-wont-save-anything: "2a1bae4c0a"
  palaialocal-doesnt-resolve-on-my-network: "93abebddb3"
  is-my-ai-app-still-using-palaia: "3e76624d64"
  how-do-i-know-a-save-actually-happened: "5650283432"
  two-ai-tools-i-connected-dont-seem-to-know-the-same-things: "4f879061ec"
  after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential: "6100216064"
  claude-shows-a-placeholder-instead-of-palaias-icon: "ec65823048"
  still-stuck: "7fd696cc31"
---

Diese Seite behandelt echte, beobachtete Probleme, keine allgemeine Liste
nach dem Muster „prüf deine Verbindung“. Wenn etwas anderes schiefgeht,
zählt das genaue Verhalten mehr als eine Vermutung. Fang also mit dem an,
was du tatsächlich gesehen hast.

## Zuerst: Lass den Hub sich selbst prüfen {#first-let-the-hub-check-itself}

Auf dem Rechner, auf dem dein Hub läuft, prüft ein einziger Befehl den
ganzen Hub: deine Gedächtnisse, die Suche, verbundene KI-Apps, das Modell,
das aufräumt, die Konfiguration und den Speicher. Er sagt, was er gefunden hat und was du
jeweils dagegen tun kannst:

```bash
palaia doctor
```

Mit `--fix` führt er außerdem die Reparaturen aus, bei denen nichts verloren
gehen kann, etwa eine Sperre aufheben, die ein Absturz zurückgelassen hat,
oder die Suche aus deinen Notizen neu aufbauen, und meldet dann, was er
getan hat. Im Container führst du ihn als
`docker exec palaia palaia doctor` aus.

## „Die Anmeldung schlägt sofort fehl, jedes Mal, bei jeder KI-App“ {#sign-in-fails-immediately-every-time-for-every-ai-tool}

Läuft dein Hub an einem Ort, der seinen eigenen ausgehenden
Internetverkehr über einen Proxy einer Firma oder Organisation leitet, kann
die eingebaute Sicherheitsprüfung, die die veröffentlichten Angaben eines
sich anmeldenden Tools abruft, diesen Proxy für ein Risiko halten und den
Abruf verweigern. Dann schlägt jede Anmeldung gleich beim ersten Schritt
fehl, bei jedem Tool, nicht nur bei einem.

Wenn das auf deine Einrichtung zutrifft, setz das in der Umgebung deines
Hubs, bevor du ihn startest, neben `HTTPS_PROXY`, das deinen Proxy nennt:

```bash
FASTMCP_SSRF_TRUST_PROXY=1
```

Setz das nur, wenn du wirklich hinter einem Proxy läufst, dem du vertraust.
Es sagt der Sicherheitsprüfung, dem Proxy zu vertrauen, der in deiner
Umgebung schon eingestellt ist, statt die Prüfung ganz abzuschalten.

## „Ich habe mein Passwort vergessen“ {#i-forgot-my-password}

Gemeint ist das Passwort deines palaia-Kontos, nach dem die Anmeldeseite
fragt. Setz auf dem Rechner, auf dem dein Hub läuft, ein neues (die
Anmeldeseite zeigt dieselben Befehle unter **Passwort vergessen?**):

```bash
palaia oauth set-password --username <name>
```

Mit Docker:

```bash
docker exec -it palaia palaia oauth set-password --username <name>
```

Der Befehl fragt zweimal nach dem neuen Passwort. Das Passwort, das deine
Backups verschlüsselt, ist ein anderes: siehe
[Sichern & wiederherstellen](/backup-restore/).

## „ChatGPT kann nachschlagen, speichert aber nichts“ {#chatgpt-can-look-things-up-but-wont-save-anything}

OpenAI legt die Berechtigungen für direkte Cloud-Verbindungen fest. Seine
Hilfeseite
[Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461)
(geprüft am 21.12.2026) nennt volle Unterstützung, Speichern inklusive, für
Business, Enterprise und Edu. In einem Business-Workspace kann nur ein Admin
oder Owner palaia hinzufügen; bei Enterprise und Edu kann ein Admin es
anderen Mitgliedern erlauben. Füg die Cloud-Verbindung auf
[chatgpt.com](/connect/clients/chatgpt/) hinzu.

Mit einem persönlichen Tarif, auch mit Free und Go, nimm die
[Verbindung über die ChatGPT-Desktop-App](/connect/clients/codex/) auf einem
Computer, der deinen Hub erreicht, und teste sie in einem neuen lokalen
Codex-Chat. Speichert es dann immer noch nichts, prüf, ob das gewählte
Tool-Set Speichern erlaubt. Mit einem Zugangsschlüssel prüf außerdem seine
Rechte und ob der Wert bei Authorization mit `Bearer ` beginnt.

## „`palaia.local` wird in meinem Netzwerk nicht gefunden“ {#palaialocal-doesnt-resolve-on-my-network}

Prüf zuerst die Adresse: Bei einer Docker-Installation lautet sie
`http://palaia.local:8420/`, mit dem Port. Ohne `:8420` klopft der Browser
an einer Tür des Rechners an, hinter der palaia nicht antwortet. Öffnet sie
sich dann immer noch nicht, ist das bei ein paar gängigen Einrichtungen zu
erwarten: Docker Desktop unter macOS/Windows lässt Container in einer
versteckten VM laufen, über die diese Art Netzwerk-Ankündigung nicht
hinauskommt. Ein Container, der unter Linux mit `-p 8420:8420` gestartet
wurde (statt mit dem Linux-Befehl unter [Installieren](/install/), der das
eigene Netzwerk des Rechners mitbenutzt), kommt ebenfalls nicht über
Dockers eigenes Netzwerk hinaus. Und manche Router lassen den Namen nicht
zwischen getrennten Netzwerken hin und her, etwa in ein Gäste-WLAN. Unter
[Installieren](/install/#finding-it-on-your-network-palaialocal) steht
genau, bei welchen Einrichtungen es funktioniert. Es ist immer eine
Bequemlichkeit, nie eine Voraussetzung: Die normale Adresse deines Hubs
(steht im Startprotokoll und im Dashboard) funktioniert immer. Auf einem
Server, der mit dem `get.palaia.ai`-Befehl eingerichtet wurde, nimm
stattdessen die Adresse, die die Einrichtung ausgegeben hat (meist
`http://palaia/`); diesen Server erreichst du über dein Tailnet, nicht über
diesen Namen.

## „Nutzt meine KI-App palaia noch?“ {#is-my-ai-app-still-using-palaia}

Öffne **KI-Apps**. **palaia verwalten** listet jede Verbindung auf — jeden
Zugangsschlüssel und jede App, die sich mit deinem palaia-Konto angemeldet
hat, unter dem Namen, den sie sich selbst gegeben hat — mit der Spalte
**Letzte Anfrage**: wann sie palaia zuletzt erreicht hat. *Noch keine Anfrage*
heißt, sie hat ihren Schlüssel bekommen oder sich angemeldet, palaia aber
seitdem nichts gefragt. palaia speichert diese Zeit höchstens einmal pro
Minute, direkt nach einem Neustart kann sie also bis zu einer Minute
hinterherhinken. Eine App, die du auf ihrer eigenen Seite entfernt hast,
behält ihre Anmeldung in palaia, bis diese abläuft; ihre letzte Anfrage
bewegt sich dann nicht mehr.

## „Woher weiß ich, dass wirklich gespeichert wurde?“ {#how-do-i-know-a-save-actually-happened}

Frag die KI-App direkt. Eine gut verbundene sagt dir gleich nach dem
Speichern in einer kurzen Zeile, was sie gespeichert hat. Um es unabhängig
davon zu prüfen, öffne dein Gedächtnis im Dashboard unter
**Gedächtnisse**: Was sich eine KI-App von selbst notiert, erscheint zuerst
in seinem Ordner `inbox` (oben im Baum als **Einzusortieren** aufgeführt) und bleibt dort,
bis ein Hintergrundschritt es in eine richtige Notiz einsortiert. Dieser
Schritt läuft, sobald du unter **Einstellungen › Modell** ein Modell
wählst; was er tut, steht unter [Dein Gedächtnis](/memory/). Taucht etwas,
das du gespeichert erwartet hast, nirgends auf, hat das Tool die
Speicheraktion wahrscheinlich gar nicht aufgerufen. Dann lohnt sich ein
zweiter Blick in den Abschnitt von [Deine KI verbinden](/connect/) für
dieses Tool, der erklärt, wie es von selbst nachschlägt und speichert.

## „Zwei KI-Apps, die ich verbunden habe, scheinen nicht dasselbe zu wissen“ {#two-ai-tools-i-connected-dont-seem-to-know-the-same-things}

Prüf, ob beide wirklich auf *dasselbe* Gedächtnis zeigen. Hast du mehr als
eins (etwa Arbeit und Privat), passiert es leicht, dass du aus Versehen
jedes Tool mit einem anderen verbindest. Im Dashboard zeigt **KI-Apps** ›
**palaia verwalten** das Tool-Set jeder Verbindung, und unter
**Einstellungen › Erweitert** siehst du, welche Gedächtnisse jedes Tool-Set
enthält.

## „Nach dem Update auf rc17 kann eine KI-App Zugangsdaten nicht mehr nutzen“ {#after-the-update-to-rc17-an-ai-app-can-no-longer-use-a-credential}

Frühere Versionen haben Tool-Sets nicht unterschieden, wenn du einem davon
Zugangsdaten freigegeben hast. Beim ersten Start nach dem Update behält
palaia jede Freigabe, bei der es erkennen kann, dass es dasselbe Tool-Set
ist. Eine Freigabe an ein Tool-Set, das seitdem gelöscht oder neu angelegt
wurde, gilt nicht mehr. Die **Übersicht** im Dashboard sagt das unter
„palaia hat beim Start Folgendes gefunden“, mit einem Knopf zu
**Einstellungen › Zugangsdaten**, und diese Seite listet unter „Erteile
diese Zugangsdaten noch einmal“ alle Zugangsdaten auf, die du neu freigeben
musst. Öffne dort die Zugangsdaten, hak das Tool-Set unter **Wer sie nutzen
darf › Verbindungen von KI-Apps** an und speichere.

Dasselbe Update nutzt außerdem keinen gespeicherten Git-Push-Schlüssel mehr,
den auch ein verbundenes Tool nennt. Unter **Einstellungen › Backups ›
Notizen nach Git kopieren** sagt das betroffene Gedächtnis das: Klick auf
**Er gehört zu dieser Kopie** oder **Er gehört zum Tool**.

## „Claude zeigt einen Platzhalter statt des palaia-Symbols“ {#claude-shows-a-placeholder-instead-of-palaias-icon}

Das liegt an Claude und hat keinen Einfluss auf die Verbindung. Claude holt
das Symbol eines eigenen Connectors über Googles Favicon-Dienst für die
letzten beiden Teile seiner Adresse. palaias Cloud-Adresse endet auf
`ts.net`, der Domain von Tailscale, also fragt Claude nach `ts.net` und
zeigt seinen Platzhalter, wie bei jedem Connector unter einer
`ts.net`-Adresse. Claude liest das Symbol, das ein Server selbst angibt,
noch nicht aus
([anthropics/claude-ai-mcp#152](https://github.com/anthropics/claude-ai-mcp/issues/152)).

## Immer noch nicht weiter? {#still-stuck}

Für alles, was hier nicht steht, ist der Issue-Tracker des Projekts die
richtige Stelle: [github.com/byte5ai/palaia](https://github.com/byte5ai/palaia).
