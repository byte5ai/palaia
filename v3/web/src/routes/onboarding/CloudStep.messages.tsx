/**
 * The cloud access step's texts (CloudStep.tsx), in English and German — see
 * `lib/i18n.ts`. Tailscale's own labels (DNS › Enable HTTPS, Access controls ›
 * Add Funnel to policy) stay in English in both: its admin console says them
 * that way.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../../lib/i18n";

export const cloudStepMessages = defineMessages("cloudStep", {
  en: {
    checkDiscovery: "Sign-in details",
    checkMcp: "AI connection",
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
  },
  de: {
    checkDiscovery: "Anmeldedaten",
    checkMcp: "KI-Verbindung",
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
  },
});
