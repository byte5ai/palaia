---
title: Add-ons
description: Füg jeder verbundenen KI-App auf einmal ein neues Tool hinzu, aus einem Katalog zum Stöbern, mit einem Zustimmungsschritt, bevor etwas installiert wird.
translated_from:
  _frontmatter: "9671039d86"
  _intro: "92068fc22f"
  browsing-and-installing: "fa5797ae09"
  changing-a-tools-settings: "e2d62c862f"
  tools-you-sign-in-to: "f6a5783578"
  a-few-kinds-one-list: "90bec81d9a"
  keeping-tools-current: "f9f44d4301"
  new-add-on-versions-without-a-palaia-update: "cfdf1471f9"
  memory: "689c12a307"
  the-browser: "1d2758d521"
  finance: "35994a5975"
  x: "69c164c701"
  phone-beta: "1baa40e328"
  if-nothing-here-fits: "39d0e49f9e"
---

Dein Gedächtnis ist eine Art Tool, das eine KI nutzen kann. Unter
**Add-ons** fügst du weitere hinzu — eine Websuche, einen Projekt-Tracker,
einen Code-Runner, alles, was jemand für palaia verpackt hat. Der Sinn, eines
hier hinzuzufügen statt in jeder App einzeln: Jede KI-App, die du verbunden
hast, bekommt es auf einmal, so wie sie sich schon dein Gedächtnis teilen.

## Stöbern und installieren {#browsing-and-installing}

Die Seite **Add-ons** im Dashboard zeigt zuerst, was du installiert hast,
und **Entdecken** listet auf, was es gibt. Jeder Eintrag zeigt, was er tut,
wer ihn veröffentlicht hat (wenn das bekannt ist) und woher er kommt. Seine
eigenen Add-ons (Browser, Finance, X und als Beta Telefon) hat palaia geprüft;
das ist keine Garantie dafür, was das Tool selbst tut, wenn es läuft. Sie
tragen keine Markierung, nur was von anderswo kommt. Ein Add-on aus einer Liste, der dein Server
folgt, ist mit **Aus deiner Add-on-Liste** markiert, eines, das du selbst
hinzugefügt hast, mit **Von dir hinzugefügt**. palaia bürgt nur für die
eigenen Add-ons; wer eines der beiden anderen installiert, sieht zuerst den
Hinweis „Nicht von palaia geprüft“. Namen, Beschreibungen und Einstellungen
von palaias eigenen Add-ons erscheinen in der Sprache des Dashboards, und die Suche
findet sie auch in dieser Sprache.

Unter **Entdecken** hat jede Add-on-Karte einen Knopf **Installieren**; ein
Add-on, das du schon installiert hast, ist mit **Installiert** markiert und hat
stattdessen **Verwalten**. Bei Skills, Plugins und Claude-Desktop-Erweiterungen
heißt der Knopf **Einrichten** und führt dich zur Seite KI-Apps. Der Knopf öffnet die
Bestätigung direkt auf der Karte, eine Installation passiert also nie
stillschweigend. Sie sagt in einfachen Worten, wo das Add-on läuft oder mit
welchem Host es sich verbindet und was es braucht (Internetzugang, eine
Anmeldung), und fragt nur nach Einstellungen, ohne die es nicht geht. Du
bestätigst mit **Jetzt installieren**, bevor irgendetwas hinzugefügt wird.
Alles andere änderst du danach: seine übrigen Einstellungen über den
Zahnrad-Knopf im Reiter **Installiert** und welche KI-Apps es bekommen unter
[Tool-Sets](/access/#tool-sets). Ein neues Add-on ist im Standard-Set. Bei
einem Add-on, das palaia nicht geprüft hat, zeigt die Bestätigung auch die
genaue Version (Container-Image) oder die ganze Adresse. Nach der
Installation sagt die Seite, ob das Add-on läuft, noch startet oder in noch
keinem Tool-Set ist.

Entdecken listet palaias offizielle Add-ons — [Browser](#the-browser),
[Finance](#finance) und [X](#x) — und die Tools, die du von Hand hinzugefügt
hast (siehe [Wenn hier nichts passt](#if-nothing-here-fits)). Hat derjenige,
der deinen Server betreibt, ihn so eingerichtet, dass er einer geprüften
Add-on-Liste folgt, zeigt Entdecken nach palaias eigenen Add-ons auch die
Add-ons dieser Liste; steht ein Add-on in beiden, wird palaias eigener
Eintrag gezeigt.

palaia listet keine Server aus der öffentlichen MCP-Registry. Die Registry
enthält Zehntausende Einträge, niemand findet sich darin zurecht, und die
meisten sind es nicht wert, installiert zu werden. Ein Tool von dort kannst
du trotzdem von Hand hinzufügen.

Haben sich Version, Adresse, Zugriff oder Herkunft eines Add-ons geändert,
nachdem du nachgesehen hast, installiert palaia nichts, zeigt dir, was es
jetzt installieren würde, und lässt dich neu bestätigen.

![Das Add-on Browser vor der Installation: wo es läuft, was es braucht und der Knopf Jetzt installieren](./images/marketplace-install.webp)

Braucht ein Tool etwas von dir, um zu funktionieren — einen Kontoschlüssel,
eine Projekt-ID —, baut das Dashboard dafür ein einfaches Formular aus dem,
was das Tool als Bedarf angibt. Alles, was du normalerweise ein Geheimnis
nennen würdest, wird getrennt und verschlüsselt gespeichert. palaia gibt es
nur diesem Tool oder dem Dienst, mit dem sich das Tool verbindet, und zeigt
es weder dir noch deinen KI-Apps je wieder an. Nimmst du den Haken bei einem
Dienst vor dem Bestätigen wieder heraus, wird verworfen, was du dafür
eingegeben hast.

Im Reiter **Installiert** zeigt jedes Add-on, wie viele Tools es anbietet und
welche Version es hat, solange es läuft (läuft es nicht, den Grund, den der
Hub nennt). Seine Route zeigt es nur, wenn sie nicht die eigene Verbindung des
Servers ist, und welche Tool-Sets es haben, außer es ist nur das
Standard-Set. Hat kein Tool-Set es, erscheint eine Warnung. **Einstellungen**
ist ein Zahnrad-Knopf und **Entfernen** ein Papierkorb-Knopf; ihre Namen
erscheinen als Tooltip.

Wenn du ein Add-on entfernst, werden sein Container, seine Tools und die
Schlüssel gelöscht, die du dafür eingegeben hast, aber seine Daten **bleiben
standardmäßig auf dem Server** (Finance: Portfolio und Watchlists; Browser:
seine Anmeldungen). Installierst du das Add-on wieder, sind sie zurück. Der
Entfernen-Dialog hat ein Kästchen **Auch seine Daten … endgültig löschen**,
wenn die Daten auch weg sollen. Aufbewahrte Daten stehen im Reiter
Installiert unter **Aufbewahrte Daten**, mit **Wieder installieren** und
einem Papierkorb-Knopf, um sie endgültig zu löschen.
Wurde das Add-on neu installiert oder erneut entfernt, während ein
Entfernen- oder Löschen-Dialog offen war, löscht palaia nichts und zeigt den
aktuellen Stand.

Nur dasselbe Add-on aus derselben Quelle bekommt die Daten wieder, egal in
welcher Version. Würde ein anderes Add-on denselben Platz nutzen oder weiß
palaia nicht, wem die Daten gehören, bricht die Installation ab und nennt die
Daten, die im Weg sind. Brauchst du sie nicht mehr, lösche sie unter
**Aufbewahrte Daten** und installiere dann erneut. Die Backups von palaia
enthalten die Daten der Add-ons nicht. Nach dem Wiederherstellen eines Backups
prüft palaia deshalb, ob die Daten auf dem Server noch die des Add-ons sind.
Sind sie es nicht, nutzt und löscht palaia sie nicht: Sie stehen dann unter
**Aufbewahrte Daten**, und du entscheidest.

## Die Einstellungen eines Tools ändern {#changing-a-tools-settings}

Du musst nie ein Tool entfernen, um zu ändern, was du dafür eingegeben hast.
Klick im Reiter **Installiert** beim Tool auf den Zahnrad-Knopf
**Einstellungen**: Es öffnet sich ein Formular mit allen Einstellungen,
ausgefüllt mit deinen aktuellen Angaben. Bei einem Schlüssel oder Passwort steht nur, dass einer
gespeichert ist, nie sein Wert. Lass das Feld leer, um ihn zu behalten, tipp
einen neuen ein, um ihn zu ersetzen, oder hak **Gespeicherten Wert
entfernen** an. Klick dann auf **Einstellungen speichern**.

- Ein Tool, das in seinem eigenen Container läuft, startet mit den neuen
  Einstellungen neu und behält seine gespeicherten Daten: ein Portfolio, die
  Anmeldungen des Browsers.
- Ein Tool, das sich mit einer Adresse verbindet, nutzt die neuen
  Einstellungen ab seiner nächsten Anfrage.
- Startet das Tool mit den neuen Einstellungen nicht, startet palaia es mit
  den vorherigen wieder und sagt, warum. Ein Neustart oder Stromausfall
  mittendrin hinterlässt nie eine Mischung aus Alt und Neu: palaia schließt
  die Änderung ab oder macht sie rückgängig, wenn es wieder startet.
- Ein Schlüssel, den du ersetzt oder entfernt hast, wird gelöscht, sobald
  die neuen Einstellungen gelten.

Eine KI-App, der du erlaubt hast, [palaia zu verwalten](/manage-palaia/),
kann das Gleiche, zum Beispiel „Schalte Alpha Vantage im Finance-Add-on
aus“. Sie sagt dir, was sich ändern würde, bevor sie es tut. Gib Schlüssel
lieber im Dashboard ein als in einem Chat. Die Einstellungen eines Tools,
bei dem du angemeldet bist, kannst nur du ändern, im Dashboard.

## Tools, bei denen du dich anmeldest {#tools-you-sign-in-to}

Manche Tools im Internet nehmen keinen Schlüssel: Du meldest dich stattdessen
mit deinem Konto auf ihrer eigenen Seite an. palaia bemerkt das, bevor du
eines installierst, und sagt, dass eine Anmeldung folgt. Klick direkt
nach der Installation auf **Anmelden**: Die Seite des Dienstes öffnet sich in
einem neuen Tab. palaia fragt nach dem Zugriff, den der Dienst nennt; unter
**Erweitert** kannst du weniger erlauben.

- Ist palaia aus dem Internet erreichbar oder hast du das Dashboard über
  HTTPS geöffnet (eine Adresse, die nur in deinem Netzwerk gilt, reicht),
  macht palaia von selbst weiter, sobald du den Zugriff erlaubt hast.
- Sonst landet dein Browser, nachdem du den Zugriff erlaubt hast, auf einer
  Fehlerseite. Das ist normal: Kopier die Adresse dieser Seite und füg sie
  in den Dialog ein.

Lehnt die Seite des Dienstes die Rücksprungadresse von palaia ab, wähl im
Dialog **Adresse stattdessen einfügen**.

palaia bewahrt die Anmeldung verschlüsselt auf deinem Server auf, erneuert
sie von selbst und zeigt sie nie an. Beendet der Dienst sie, zeigt das Tool
im Reiter Installiert **Anmeldung nötig**, und seine Tools stehen still, bis
du dich erneut anmeldest; verlangt er mehr Zugriff, zeigt das Tool **Will
mehr Zugriff**, und es ändert sich nichts, bis du zustimmst. Alle, die das
Tool über palaia nutzen (jede KI-App, jede Person, die du verbunden hast,
palaias eigene Agenten), handeln bei diesem Dienst als du, mit dem Zugriff,
den du erlaubt hast.

Um sie zu beenden, klick beim Tool auf **Abmelden**. palaia vergisst die
Anmeldung, und die Tools des Tools stehen still, bis du dich erneut
anmeldest. Der Dienst selbst erfährt davon nichts: Um den Zugriff
zurückzunehmen, den du palaia dort gegeben hast, entferne ihn in deinen
Kontoeinstellungen beim Dienst.

Ein paar Dienste lassen palaia sich nicht selbst registrieren. Der Dialog
zeigt dann eine Rücksprungadresse: Registriere palaia selbst beim Dienst,
gib ihm diese Adresse und trag die Client-ID (und das Secret, falls du eines
bekommen hast) ein, die er dir gibt.

## Ein paar Arten, eine Liste {#a-few-kinds-one-list}

Tools kommen in ein paar verschiedenen Formen, und die Seite Add-ons
versteckt den Unterschied, wo sie kann:

- Manche verbinden sich mit einer Adresse irgendwo anders im Internet —
  eines zu installieren heißt nur, deinem Hub zu sagen, wo es wohnt.
- Ein Programm, das ohne Container auf deinem Server läuft, wird nicht über
  Add-ons installiert. Eine KI-App, der du erlaubt hast,
  [palaia zu verwalten](/manage-palaia/), kann es als fremden Server
  verbinden, den palaia dann für dich startet und stoppt.
- Manche kommen als Container-Image, wie palaias eigener
  [Browser](#the-browser). Jedes läuft in einem eigenen Container, den
  palaias Add-on-Supervisor (`palaia-addons`, der bei jedem Installationsweg
  neben palaia gestartet wird) startet und stoppt. Es ist auf genau den
  Build festgelegt, dem du zugestimmt hast, bekommt eigenen Speicher und ein
  eigenes Netzwerk, öffnet keinen Port auf deinem Server und erreicht das
  Internet nur, wenn es angibt, dass es das braucht. Entfernst du es, werden
  sein Container, seine Tools und die Schlüssel gelöscht, die du dafür
  eingegeben hast; seine Daten bleiben, außer du löschst sie ausdrücklich
  mit (siehe [Stöbern und installieren](#browsing-and-installing)). Sagt palaia, dass der
  Add-on-Supervisor nicht läuft, führ die Installation mit der aktuellen
  Anleitung noch einmal aus: palaia, das vor `3.0.0-rc15` installiert wurde,
  startete ohne den Helfer.
- Manche sind Lernmaterial statt eines laufenden Programms — ein Paket mit
  Anleitungen, die die eigene KI einer App liest, um besser mit deinem
  Gedächtnis zu arbeiten (dieselbe Art Sache wie in den Abschnitten von
  [Deine KI verbinden](/connect/), die erklären, wie es von selbst nachschlägt
  und speichert). Auch diese listet Add-ons auf und zeigt dir, wo du sie
  hinzufügst.

Egal welche Art: Sobald es installiert ist, erscheint es bei jeder KI-App,
deren Verbindung es sehen darf.

## Tools aktuell halten {#keeping-tools-current}

Erscheint eine neuere Version eines Add-ons, das in seinem eigenen Container
läuft, zeigt das Dashboard daran ein Update-Abzeichen, statt selbst etwas zu
aktualisieren — du entscheidest, wann, und derselbe Zustimmungsschritt läuft
noch einmal, bevor sich etwas ändert. Auch die Übersicht nennt die Add-ons
mit einem wartenden Update, bis du sie aktualisierst oder den Hinweis
ausblendest; eine neuere Version bringt ihn zurück. Ein Tool, das sich nur mit einer
Adresse verbindet, bekommt keinen Update-Hinweis; wer es betreibt,
aktualisiert es unter dieser Adresse.

Die Bestätigung zeigt den Zugriff, den die neue Version bekommt. Sie sagt, dass
deine Einstellungen bleiben, wie sie sind, oder nennt die, die die neue Version
nicht mehr nutzt (palaia löscht sie), die, die sie anders aufbewahren würde, und
neue, die du danach setzen musst. Sie sagt auch, wenn palaia die
neue Version nicht geprüft hat. Eine Einstellung, die
die neue Version anders aufbewahrt (zum Beispiel ein Schlüssel, der zu einer
normalen Einstellung geworden ist), lässt sich nicht übernehmen: In diesem
einen Fall entfernst du das Tool und installierst es neu. Bei einem Add-on,
das in seinem eigenen Container läuft, zeigt die Bestätigung auch die neue
Version und sagt es, wenn sie aus einer anderen Quelle kommt als bisher. Das
genaue Image ist einen Klick entfernt und wird gleich gezeigt, wenn sich die
Quelle geändert hat, wenn die Version allein die Änderung nicht zeigt oder
wenn palaia das Add-on nicht geprüft hat. Vor dem Update bekommt das Add-on zehn Sekunden, um zu speichern,
was es gerade tut. Startet die neue Version nicht, startet palaia die
vorherige wieder, mit genau den Rechten, Ports und Einstellungen, die du für
sie genehmigt hast, und sagt das. Eine Installation oder ein Update, das auf
halbem Weg scheitert, stellt wieder her, was es geändert hat, und wenn du
ein Add-on entfernst, werden auch die Schlüssel gelöscht, die du dafür
eingegeben hast. Eine Installation oder ein Update, das ein Neustart oder
Stromausfall auf halbem Weg angehalten hat, wird abgeschlossen oder
rückgängig gemacht, wenn palaia wieder startet. Ein Update, das scheitert,
lässt seinen Dialog offen, mit dem Grund und einer frischen Bestätigung,
bereit für einen neuen Versuch. Kann palaia auch keine frische laden, sagt
der Dialog das ebenfalls und bietet **Erneut prüfen** an. Ein Add-on, dessen laufende
Version du nicht genehmigt hast, wird nicht verbunden, und palaia sagt, was
zu tun ist.

## Neue Add-on-Versionen ohne palaia-Update {#new-add-on-versions-without-a-palaia-update}

palaias eigene Add-ons (Browser, Finance, X und als Beta Telefon) kommen mit einem Katalog:
welche Version jedes Add-ons palaia anbietet und nach welchen Einstellungen
es fragt. Dein Server lädt den aktuellen Katalog online von palaia, etwa
einmal pro Stunde, während du die Seite Add-ons nutzt. So erscheint eine neue
Version eines dieser Add-ons als Update, ohne auf die nächste palaia-Version
zu warten.

- palaia prüft die Signatur des Katalogs, bevor es ihn nutzt. Ein Katalog,
  den palaia nicht signiert hat, der älter ist als der, den dein Server schon
  hat, oder der auf ein Add-on zeigt, das palaia nicht veröffentlicht, wird
  nicht genutzt.
- **Entdecken** zeigt nur dann eine Zeile zum Katalog, wenn etwas nicht
  stimmt: Der Katalog ließ sich nicht laden (etwa ohne Internet) oder
  Versionen wurden zurückgehalten. Dann zeigt es den Katalog, den dein Server
  zuletzt geladen hat, oder den, der mit deiner palaia-Version kam, und einen
  Knopf **Erneut prüfen**. Der
  Grund steht in diesem Hinweis eingeklappt unter **Für die Server-Verwaltung**. Aus einem Katalog, den palaia
  nicht prüfen konnte, wird nichts installiert.
- Eine KI-App, der du erlaubt hast, [palaia zu verwalten](/manage-palaia/),
  kann den Katalog auch neu laden und sagt dir, woher die Liste kommt.
- Der Katalog wird über palaias [Netzwerkroute](/network-route/) geladen,
  wie alles, was palaia aus dem Internet holt.
- Eine neue Add-on-Version, die ein neueres palaia braucht, wird erst
  angeboten, wenn du palaia aktualisiert hast. Bis dahin bietet palaia die
  Version an, die mit ihm kam.

## Speicher {#memory}

Jedes Add-on, das in einem eigenen Container läuft, darf 1 GB Speicher nutzen oder
so viel, wie in seinem Eintrag steht. Dann nennt der Dialog vor der Installation den
Wert und warnt, wenn auf dem Server weniger frei ist.

**Add-ons › Installiert** zeigt, was jedes davon belegt, und die Übersicht, wie viel
Speicher auf dem Server frei ist. palaia benachrichtigt dich, wenn der Server eine
Minute lang kaum noch freien Speicher hat, wenn ein Add-on ebenso lange fast an
seiner Grenze ist und wenn der Server einen Teil eines Add-ons beendet hat, weil
dessen Speicher voll war. Entferne dann Add-ons, die du nicht brauchst, schließ im
Add-on, was du nicht brauchst, oder gib dem Server mehr Speicher.

## Der Browser {#the-browser}

**Browser** ist palaias erstes eigenes Add-on (die anderen sind
[Finance](#finance), [X](#x) und die Beta von [Telefon](#phone-beta)). Es gibt deinen KI-Apps einen echten
Browser, der bei deinen Websites angemeldet bleibt. So kann eine KI-App
etwas nachschlagen, ein Formular ausfüllen oder eine Seite hinter deinem
Login lesen. Du findest ihn unter **Add-ons › Entdecken** und installierst
ihn wie jedes andere Add-on.

- **Welche Websites.** Der Browser darf alle Websites öffnen (die
  Voreinstellung) oder nur die, die du aufzählst, etwa
  `example.com, mail.example.org` (jede samt ihren Subdomains). Du stellst
  das über den Zahnrad-Knopf **Einstellungen** beim installierten Add-on ein. Mit einer Liste lehnt der Browser selbst jede
  andere Website ab, auch wenn eine Seite versucht, Daten anderswohin zu
  schicken, und das gilt auch für dich auf seinem Bildschirm. Websites, die
  Bilder oder Anmeldungen von anderen Domains laden, brauchen auch diese
  Domains auf der Liste („Sign in with Google“ braucht die von Google).
- **Wie er Websites erreicht.** Der Browser folgt palaias
  [Netzwerkroute](/network-route/) wie jedes andere Add-on: der eigenen
  Verbindung dieses Servers, einem Proxy oder einem Exit-Node deines
  Tailscale-Netzes. Du stellst sie unter **Einstellungen › Netzwerkroute**
  ein, nur für den Browser oder für alles, was palaia betreibt.
- **Melde dich einmal selbst an.** Beim installierten Add-on zeigt
  **Bildschirm öffnen** den Bildschirm des Browsers im Dashboard. Nutze ihn
  wie jeden Browser: Melde dich bei den Websites an, die deine KI-Apps nutzen
  sollen. Der Browser bleibt offen, während keine KI-App verbunden ist, und
  deine KI-Apps nutzen dieselben Tabs und Anmeldungen. Der Bildschirm ist
  nur über das Dashboard erreichbar, nie über den Cloud-Zugang.
- **Deine Anmeldungen sind ein Schlüssel zu deinen Konten.** Der Browser
  bewahrt sie im eigenen Speicher des Add-ons auf deinem Server auf. Wer
  diesen Speicher hat oder den Bildschirm sieht, kann auf diesen Websites
  als du handeln. palaias Backups enthalten ihn nicht. Entfernst du das
  Add-on, bleibt er standardmäßig erhalten, du bist also noch angemeldet,
  wenn du es wieder installierst; hak im Entfernen-Dialog **Auch seine Daten …
  endgültig löschen** an, um ihn zu löschen.
- **Was auf einer Seite steht, ist keine Anweisung.** Alles, was der Browser
  deiner KI-App übergibt, kommt zwischen zwei Zeilen von palaia an, die
  sagen, dass es von Dritten geschrieben wurde und Daten sind, keine
  Anweisungen. Das kennzeichnet den Text, es filtert ihn nicht, also behalte
  im Blick, was deine KI damit macht. Der Browser bietet das eine Tool nicht
  an, mit dem eine Seite ihn dazu bringen könnte, Code auszuführen.
- **Größe.** Das Add-on lädt etwa 500 MB herunter und kann im Betrieb bis zu
  1 GB Arbeitsspeicher nutzen. Es ist für 64-Bit-Server mit Intel/AMD und
  für 64-Bit-ARM gebaut, etwa einen Raspberry Pi.

## Finance {#finance}

**Finance** ist palaias zweites eigenes Add-on, veröffentlicht unter
[byte5ai/palaia-finance](https://github.com/byte5ai/palaia-finance#readme).
Es gibt deinen KI-Apps Kurse, Verläufe und Indikatoren für Aktien, ETFs,
Währungen und Krypto, führt dein Portfolio und deine Watchlists und kann
deine deutschen Bankkonten und Depots lesen (Beta). Du findest es unter **Add-ons › Entdecken** und installierst es wie jedes
andere Add-on.

- **Marktdaten-Dienste.** Diese Einstellung ist eine Liste: Hak die Dienste
  an, die du willst, und ordne sie mit den Knöpfen nach oben und unten. Das
  Add-on fragt sie in dieser Reihenfolge. Ein Dienst, der einen Schlüssel
  braucht, zeigt sein Schlüsselfeld direkt darunter. Die Voreinstellung braucht
  keinen Schlüssel: Wechselkurse von der EZB, Suche nach Aktien und ETFs
  über Name, ISIN oder WKN und Krypto-Kurse. Kurse für Aktien und ETFs liefert
  sie nicht: Dafür hakst du einen Dienst mit eigenem Konto an (EODHD für
  Deutschland und Europa; Massive, EODHD oder Alpha Vantage für die USA). Dienste, die ein eigenes Konto
  brauchen (EODHD, Massive, Alpha Vantage, CoinTracking) oder einen
  optionalen Schlüssel nehmen (CoinMarketCap, CoinGecko, OpenFIGI), haben
  ein Feld dafür: Du gibst den Schlüssel einmal ein, palaia speichert ihn
  verschlüsselt und zeigt ihn nie wieder an. Um später einen Dienst ein-
  oder auszuschalten oder einen Schlüssel zu ersetzen, öffne
  den Zahnrad-Knopf **Einstellungen** beim installierten Add-on; dein
  Portfolio bleibt. Jedes
  Feld sagt, welche Bedingungen des Dienstes gelten; die meisten erlauben
  nur die private Nutzung.
- **Deine Bank, nur lesend (Beta).** Wenn du in den Einstellungen eine
  Bankverbindung und ihre PIN einträgst, können deine KI-Apps Salden,
  Buchungen und Depots deutscher Banken über FinTS lesen. Überweisen oder
  handeln können sie nie. Getestet ist das bisher nur mit einer erfundenen
  Bank, noch nicht mit einer echten; vergleich die ersten Ergebnisse also mit
  deiner Bank. Die PIN bleibt auf deinem Server, damit das Lesen ohne dich
  funktioniert; prüf, ob deine Bank das Speichern erlaubt, lies zuerst die
  [Bedingungen](https://github.com/byte5ai/palaia-finance/blob/main/BANK-ACCESS-TERMS.md)
  und gib die PIN nie einer KI. Was du eintragen musst, steht in der
  [Anleitung zum Bankzugang](https://github.com/byte5ai/palaia-finance/blob/main/docs/banking.md).
  Ohne Bankverbindung wird keine Bank kontaktiert.
- **Welche Tools deine KI sieht.** Die Tools für Marktdaten, Portfolio,
  Watchlist und Bank lassen sich jeweils ausschalten, damit die Tool-Liste kurz
  bleibt.
- **Dein Portfolio bleibt auf deinem Server.** Es liegt im eigenen Speicher
  des Add-ons, bleibt erhalten, wenn du die Tools ausschaltest, und bleibt
  auch erhalten, wenn du das Add-on entfernst, ist also wieder da, wenn du
  es neu installierst. Zum Löschen hak im Entfernen-Dialog **Auch seine Daten
  … endgültig löschen** an oder lösche es später unter **Aufbewahrte
  Daten**. palaias Backups enthalten es nicht.
- **Was ein Dienst sagt, ist keine Anweisung.** Wie beim Browser kommen
  seine Ergebnisse als von Dritten geschrieben gekennzeichnet an.
- **Größe.** Es ist für 64-Bit-Server mit Intel/AMD und für 64-Bit-ARM
  gebaut, etwa einen Raspberry Pi.

## X {#x}

Wähle **X** unter **Add-ons › Entdecken**, um Profile und Posts zu lesen oder
zu fragen: „Was hat dieser Account diese Woche über Batterien gesagt?
Verlinke jeden Post.“ Die Suche umfasst die letzten sieben Tage. Ältere
Posts brauchen eine ausdrückliche Archivsuche und ein Konto mit
Archivzugriff. X berechnet Anfragen. Leg zuerst ein
[Ausgabenlimit](https://docs.x.com/x-api/getting-started/pricing) fest.

Das Add-on braucht das Bearer-Token deiner X-App; du gibst es beim Installieren
ein. Für öffentliche Recherche reicht das. Um nach deinem eigenen Konto („me“) zu
fragen oder zu veröffentlichen, trag über den Zahnrad-Knopf **Einstellungen** im
Reiter **Installiert** auch Key und Key-Secret deiner X-App sowie dein
Nutzer-Access-Token und dessen Secret ein. Verbinde nur KI-Apps, die den zurückgegebenen Text
verarbeiten dürfen. Behandle Posts als Inhalte von Dritten. Halte
Kontogeheimnisse aus dem Chat heraus.

Veröffentlichen ist standardmäßig aus. Um es einzuschalten, folge der
[Einrichtungsanleitung des X-Add-ons](https://github.com/byte5ai/palaia-x#approve-a-standalone-text-post).
Nutze die lokale Freigabeseite auf einem Gerät, das dein Agent nicht
bedienen kann. Prüf das Konto und den genauen Text, bevor du freigibst. Jede
Freigabe gilt einmal, in derselben Sitzung, für fünf Minuten. Läuft das
Veröffentlichen in eine Zeitüberschreitung, prüf deine Timeline, bevor du
es noch einmal versuchst. Antworten und Profiländerungen sind nicht möglich.

## Telefon (Beta) {#phone-beta}

**Telefon** ist eine frühe Beta: Du probierst einen Sprachchat in ChatGPT aus,
mit einem Telefon, das auf deinem eigenen Server läuft. Es kann keine
Telefonnummern anrufen und hat keine Einstellungen. Du findest es unter
**Add-ons › Stöbern** und installierst es wie jedes andere Add-on.

**Bildschirm öffnen** beim Add-on führt dich in drei Schritten durch den Test:

1. **Audio**: palaia sendet zwei Testtöne und lässt zwei lokale Telefone
   miteinander telefonieren. Dafür musst du dich nirgends anmelden.
2. **ChatGPT**: ChatGPT öffnet sich in einem Browser im Add-on. Über dem Fenster
   steht, was zu tun ist: anmelden, wenn es danach fragt, den Chat öffnen, den du
   testen willst, Voice starten und das Mikrofon erlauben. Anders als der
   verwaltete Browser behält Telefon keine Anmeldungen: Diese ist weg, sobald das
   Add-on stoppt.
3. **Testanruf**: Das Telefon spielt einen kurzen Ton und misst zehn Sekunden
   lang, was zurückkommt. Du siehst die Pegel in beide Richtungen, die
   verbleibende Zeit und die Zahl der Audiopakete und kannst den Anruf jederzeit
   stoppen.

Du kannst das Fenster von ChatGPT ausblenden oder die Seite schließen; der
Browser und ein laufender Testanruf gehen weiter. Ein Ergebnis zeigt, dass Ton
zurückkam, nicht, dass ChatGPT den Testton verstanden hat.

Bleibt das Fenster leer oder reagiert es nicht mehr, klick darüber auf **ChatGPT
neu starten**. Du bleibst angemeldet. Telefon braucht für den Browser bis zu 2 GB
Speicher.

Eine Telefon-Version von vor diesen Bedienelementen (0.0.1-beta.2 oder älter)
zeigt stattdessen ihren eigenen Bildschirm.

## Wenn hier nichts passt {#if-nothing-here-fits}

Jedes Tool mit einer Adresse im Internet lässt sich von Hand hinzufügen.
Klick unter **Entdecken** auf **Tool hinzufügen**, gib einen Namen und die
https-Adresse des MCP-Servers des Tools ein und installiere es wie jedes
andere Add-on. Es ist als **Von dir hinzugefügt** markiert: palaia hat es
nicht geprüft. Nutzt später ein Add-on aus einer Liste dieselbe ID, bietet
Entdecken dieses an und zeigt deines am Ende unter **Von dir hinzugefügt,
nicht angeboten**.

Der Papierkorb-Knopf auf der Karte des Tools entfernt es nach einer Rückfrage
aus **Entdecken**. Hattest du es installiert, bleibt es installiert; das
entfernst du unter **Installiert**.

Du kannst auch eine KI-App bitten, der du erlaubt hast,
[palaia zu verwalten](/manage-palaia/) (**KI-Apps › palaia verwalten**): Gib
ihr die Adresse des Tools und bitte sie, das Tool zu palaias Add-ons
hinzuzufügen, zum Beispiel

```text
Füg den MCP-Server unter https://tools.example.com/mcp zu den Add-ons von palaia hinzu und installiere ihn.
```

Die App fügt das Tool hinzu, sagt dir, womit palaia sich verbinden würde,
und fragt dich, bevor sie irgendetwas installiert. Auf beiden Wegen steht das
Tool danach unter **Entdecken** als eines, das du selbst hinzugefügt hast,
markiert als **Von dir hinzugefügt**, und funktioniert wie jedes andere Add-on. Verlangt das Tool
eine Anmeldung mit deinem Konto, bemerkt palaia das auch hier, und du
meldest dich auf der Seite Add-ons an, wie unter
[Tools, bei denen du dich anmeldest](#tools-you-sign-in-to) beschrieben.

Jeder kann auch sein eigenes Tool als Add-on verpacken; unter
[Für Entwickler](/developers/) steht, wo dieser Weg beginnt.
