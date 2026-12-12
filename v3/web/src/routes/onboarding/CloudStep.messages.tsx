/**
 * The cloud access step's texts (CloudStep.tsx), in English and German — see
 * `lib/i18n.ts`. The self-test's results are worded here from the hub's
 * result codes; addresses, status numbers and a connection error's own
 * wording come in as values and stay as the hub sent them. Tailscale's own labels (DNS › Enable HTTPS, Access controls ›
 * Add Funnel to policy) stay in English in both: its admin console says them
 * that way.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../../lib/i18n";

/** `text` with its first letter capitalised, for a sentence that starts
 * with a part named by a value ("the dashboard" → "The dashboard"). */
const sentence = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

export const cloudStepMessages = defineMessages("cloudStep", {
  en: {
    checkDiscovery: "Sign-in details",
    checkMcp: "AI connection",
    checkGateway: "Credentials for your devices",
    checkAdminPrivate: "Admin stays private",
    checkDashboardPrivate: "Dashboard stays private",
    addressError: "Use the https:// address only, without a path.",
    turnOnTitle: "Turn on cloud access",
    turnOnText:
      "ChatGPT and Claude connect to palaia over the internet. They reach only palaia's " +
      "AI connection, at a secure web address, and each one signs in with your account. " +
      "This dashboard stays on your private network.",
    notNow: "Not now",
    turnOn: "Turn on cloud access",
    publicAddress: "Public address",
    hintFromInstall: "Set up during installation (Tailscale Funnel).",
    hintManual: "The https address that leads to palaia's cloud entry on the server.",
    addressPlaceholder: "https://palaia.your-tailnet.ts.net",
    noAddressYet: "I don't have an address yet",
    runOnce: (suffix: ReactNode) => (
      <>
        Run this once on the server. Tailscale then shows the address (it ends in {suffix}); if
        it prints a link first, open it and allow Funnel.
      </>
    ),
    noTerminal:
      "No terminal on the server? If palaia was set up with its installer or setup file, " +
      "paste this line into your provider’s web console instead. It keeps your data, opens " +
      "only the AI connection and restarts palaia; reload this page afterwards and the " +
      "address is filled in.",
    cantOpenLink: (host: ReactNode) => (
      <>
        If it prints a {host} link you can’t open: in Tailscale’s admin console, choose{" "}
        <strong>DNS</strong> → <strong>Enable HTTPS</strong> and{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong>, then run the
        line again.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Cloudflare Tunnel works too: point it at {target} on the server.</>
    ),
    restartsOnce:
      "palaia then restarts once and asks you to sign in with the account you just created.",
    restartTitle: "Restart palaia to turn on cloud access",
    yourPublicAddress: "your public address",
    restartText: (address: ReactNode) => (
      <>
        Cloud access is saved for {address}. After the restart, palaia asks you to sign in, then
        setup continues here.
      </>
    ),
    worksTitle: "Cloud access works",
    checkingTitle: "Checking cloud access",
    checkText: (address: ReactNode) => (
      <>palaia checks its public address {address} the way ChatGPT and Claude reach it.</>
    ),
    checking: "Checking…",
    checkAgain: "Check again",
    continue: "Continue",
    passed: "Passed",
    notYet: "Not yet",
    notReachableTitle: "Not reachable yet",
    notReachableText:
      "A new address can take a few minutes to work. palaia checks again by itself every few " +
      "seconds.",
    notWorkingTitle: "Not working yet",
    // What each check found (issue 734), worded from the hub's result code
    // and values (`palaia_hub.modes.selftest.SelfTestCode`).
    adminArea: "the admin area",
    dashboardArea: "the dashboard",
    signinFound: (issuer: string) => `Sign-in details found for ${issuer}.`,
    aiConnectionAnswers: "The AI connection answers and asks for sign-in.",
    gatewayAnswers: "Your devices can reach palaia's credentials here and must sign in.",
    gatewayNotAnswering: (url: string, status: string) =>
      `${url} answered with HTTP ${status} instead of palaia. Point the tunnel at palaia's ` +
      "cloud entry (port 8422 on the server).",
    staysPrivate: (what: string) => `${sentence(what)} stays private.`,
    redirected: (url: string, location: string) =>
      `${url} redirects to ${location} instead of answering, so the address does not lead to ` +
      "palaia's cloud entry.",
    cloudAccessOff:
      "The tunnel reaches palaia, but cloud access is off. Turn it on in Settings › Access & " +
      "sign-in and restart palaia.",
    wrongStatus: (url: string, status: string) =>
      `${url} answered with HTTP ${status}, not with palaia's sign-in details.`,
    notSigninDetails: (url: string) => `${url} answered, but not with palaia's sign-in details.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} names the sign-in address ${seen}, but palaia's is ${issuer}. Use the same ` +
      "public address for both.",
    noIssuer: (url: string, issuer: string) =>
      `${url} names no sign-in address, but palaia's is ${issuer}. Use the same public ` +
      "address for both.",
    noSignInRequest: (url: string, status: string) =>
      `${url} answered with HTTP ${status} instead of asking the AI app to sign in.`,
    exposed: (what: string) =>
      `${sentence(what)} answers at this public address. Point the tunnel at palaia's cloud ` +
      "entry (port 8422 on the server), not at the dashboard (port 8420).",
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (a redirect to ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (a sign-in prompt)`,
    notRefused: (url: string, answer: string, what: string) =>
      `${url} answered with ${answer} instead of refusing, so palaia can't confirm that ` +
      `${what} stays private. Point the tunnel at palaia's cloud entry (port 8422 on the ` +
      "server), which refuses it.",
    unconfirmed: (what: string, reason: string) =>
      `palaia can't confirm that ${what} stays private: ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Nothing answered at ${url} within ${seconds} seconds.`,
    tooSlow: (address: string, seconds: string) =>
      `Checking ${address} took longer than ${seconds} seconds.`,
    connectFailed: (url: string, reason: string) => `Couldn't connect to ${url}: ${reason}`,
    notHttps: (address: string) =>
      `${address || "The address"} is not an https:// address. ChatGPT and Claude connect ` +
      "only over https, so enter your tunnel's public https address.",
    badPort: (address: string) => `${address} has no valid port.`,
    notResolving: (host: string) =>
      `${host} doesn't lead anywhere yet (its name is not known yet). A new public address ` +
      "can take a few minutes; check again shortly.",
    notPublic: (host: string, addresses: string) =>
      `${host} leads to ${addresses}, which is not a public address. Enter the public https ` +
      "address your tunnel gives palaia.",
    nothingToCheck: "There was nothing to check.",
  },
  de: {
    checkDiscovery: "Anmeldedaten",
    checkMcp: "KI-Verbindung",
    checkGateway: "Zugangsdaten für deine Geräte",
    checkAdminPrivate: "Verwaltung bleibt privat",
    checkDashboardPrivate: "Dashboard bleibt privat",
    addressError: "Nimm nur die https://-Adresse, ohne Pfad.",
    turnOnTitle: "Cloud-Zugang einschalten",
    turnOnText:
      "ChatGPT und Claude verbinden sich über das Internet mit palaia. Sie erreichen nur " +
      "palaias KI-Verbindung, unter einer sicheren Webadresse, und jede App meldet sich mit " +
      "deinem Konto an. Dieses Dashboard bleibt in deinem privaten Netzwerk.",
    notNow: "Nicht jetzt",
    turnOn: "Cloud-Zugang einschalten",
    publicAddress: "Öffentliche Adresse",
    hintFromInstall: "Bei der Installation eingerichtet (Tailscale Funnel).",
    hintManual: "Die https-Adresse, die auf dem Server zu palaias Cloud-Eingang führt.",
    addressPlaceholder: "https://palaia.dein-tailnet.ts.net",
    noAddressYet: "Ich habe noch keine Adresse",
    runOnce: (suffix: ReactNode) => (
      <>
        Führ das einmal auf dem Server aus. Tailscale zeigt dann die Adresse an (sie endet auf{" "}
        {suffix}); gibt es zuerst einen Link aus, öffne ihn und erlaube Funnel.
      </>
    ),
    noTerminal:
      "Kein Terminal auf dem Server? Wenn palaia mit seinem Installationsprogramm oder seiner " +
      "Setup-Datei eingerichtet wurde, füg stattdessen diese Zeile in die Web-Konsole deines " +
      "Anbieters ein. Sie behält deine Daten, öffnet nur die KI-Verbindung und startet palaia " +
      "neu. Lad danach diese Seite neu, dann ist die Adresse schon eingetragen.",
    cantOpenLink: (host: ReactNode) => (
      <>
        Gibt es einen {host}-Link aus, den du nicht öffnen kannst: Wähl in der Admin-Konsole von
        Tailscale <strong>DNS</strong> → <strong>Enable HTTPS</strong> und{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong> und führ die
        Zeile dann noch einmal aus.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Cloudflare Tunnel geht auch: Richte ihn auf dem Server auf {target}.</>
    ),
    restartsOnce:
      "Danach startet palaia einmal neu und bittet dich, dich mit dem Konto anzumelden, das du " +
      "gerade angelegt hast.",
    restartTitle: "Starte palaia neu, um den Cloud-Zugang einzuschalten",
    yourPublicAddress: "deine öffentliche Adresse",
    restartText: (address: ReactNode) => (
      <>
        Der Cloud-Zugang ist für {address} gespeichert. Nach dem Neustart bittet palaia dich, dich
        anzumelden, dann geht die Einrichtung hier weiter.
      </>
    ),
    worksTitle: "Der Cloud-Zugang funktioniert",
    checkingTitle: "Der Cloud-Zugang wird geprüft",
    checkText: (address: ReactNode) => (
      <>palaia prüft seine öffentliche Adresse {address} so, wie ChatGPT und Claude sie erreichen.</>
    ),
    checking: "Wird geprüft…",
    checkAgain: "Noch einmal prüfen",
    continue: "Weiter",
    passed: "Bestanden",
    notYet: "Noch nicht",
    notReachableTitle: "Noch nicht erreichbar",
    notReachableText:
      "Eine neue Adresse kann ein paar Minuten brauchen, bis sie funktioniert. palaia prüft " +
      "alle paar Sekunden von selbst noch einmal.",
    notWorkingTitle: "Funktioniert noch nicht",
    adminArea: "die Verwaltung",
    dashboardArea: "das Dashboard",
    signinFound: (issuer: string) => `Anmeldedaten für ${issuer} gefunden.`,
    aiConnectionAnswers: "Die KI-Verbindung antwortet und verlangt eine Anmeldung.",
    gatewayAnswers:
      "Deine Geräte erreichen palaias Zugangsdaten hier und müssen sich anmelden.",
    gatewayNotAnswering: (url: string, status: string) =>
      `${url} hat mit HTTP ${status} geantwortet statt palaia. Richte den Tunnel auf ` +
      "palaias Cloud-Eingang (Port 8422 auf dem Server).",
    staysPrivate: (what: string) => `${sentence(what)} bleibt privat.`,
    redirected: (url: string, location: string) =>
      `${url} leitet auf ${location} weiter, statt zu antworten. Die Adresse führt also ` +
      "nicht zu palaias Cloud-Eingang.",
    cloudAccessOff:
      "Der Tunnel erreicht palaia, aber der Cloud-Zugang ist aus. Schalt ihn unter Settings › " +
      "Access & sign-in ein und starte palaia neu.",
    wrongStatus: (url: string, status: string) =>
      `${url} hat mit HTTP ${status} geantwortet, nicht mit palaias Anmeldedaten.`,
    notSigninDetails: (url: string) =>
      `${url} hat geantwortet, aber nicht mit palaias Anmeldedaten.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} nennt die Anmeldeadresse ${seen}, palaias ist aber ${issuer}. Nimm für beides ` +
      "dieselbe öffentliche Adresse.",
    noIssuer: (url: string, issuer: string) =>
      `${url} nennt keine Anmeldeadresse, palaias ist aber ${issuer}. Nimm für beides ` +
      "dieselbe öffentliche Adresse.",
    noSignInRequest: (url: string, status: string) =>
      `${url} hat mit HTTP ${status} geantwortet, statt die KI-App um eine Anmeldung zu bitten.`,
    exposed: (what: string) =>
      `${sentence(what)} antwortet unter dieser öffentlichen Adresse. Richte den Tunnel auf ` +
      "palaias Cloud-Eingang (Port 8422 auf dem Server), nicht auf das Dashboard (Port 8420).",
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (eine Weiterleitung auf ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (eine Anmeldeaufforderung)`,
    notRefused: (url: string, answer: string, what: string) =>
      `${url} hat mit ${answer} geantwortet, statt abzulehnen. palaia kann also nicht ` +
      `bestätigen, dass ${what} privat bleibt. Richte den Tunnel auf palaias Cloud-Eingang ` +
      "(Port 8422 auf dem Server); der lehnt das ab.",
    unconfirmed: (what: string, reason: string) =>
      `palaia kann nicht bestätigen, dass ${what} privat bleibt: ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Unter ${url} hat innerhalb von ${seconds} Sekunden nichts geantwortet.`,
    tooSlow: (address: string, seconds: string) =>
      `Die Prüfung von ${address} hat länger als ${seconds} Sekunden gedauert.`,
    connectFailed: (url: string, reason: string) => `Keine Verbindung zu ${url}: ${reason}`,
    notHttps: (address: string) =>
      `${address || "Die Adresse"} ist keine https://-Adresse. ChatGPT und Claude verbinden ` +
      "sich nur über https, also trag die öffentliche https-Adresse deines Tunnels ein.",
    badPort: (address: string) => `${address} hat keinen gültigen Port.`,
    notResolving: (host: string) =>
      `${host} führt noch nirgendwohin (der Name ist noch nicht bekannt). Eine neue ` +
      "öffentliche Adresse kann ein paar Minuten brauchen; prüf gleich noch einmal.",
    notPublic: (host: string, addresses: string) =>
      `${host} führt zu ${addresses}, und das ist keine öffentliche Adresse. Trag die ` +
      "öffentliche https-Adresse ein, die dein Tunnel palaia gibt.",
    nothingToCheck: "Es gab nichts zu prüfen.",
  },
});
