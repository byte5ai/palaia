/**
 * Settings › Updates and the dashboard's update banner (SPEC-501 amendment
 * 2026-12-09, issue 822), in English and German — see `lib/i18n.ts`.
 * Reasons and messages the hub or its updater send stay in their English.
 */
import { defineMessages } from "../../lib/i18n";

export const updatesMessages = defineMessages("updates", {
  en: {
    title: "Updates",
    back: "Settings",
    loading: "Loading…",
    loadErrorTitle: "Couldn't load the update settings",
    loadErrorText: "palaia didn't answer. It may be restarting.",
    retry: "Try again",

    versionTitle: "Version",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "This install came from a release.",
    imageBeta: "This install came from a test version.",
    imageEdge: "This install is a development build. It is not checked for updates.",

    channelTitle: "Which updates",
    channelLabel: "Which updates to offer",
    channelStable: "Releases only",
    channelBeta: "Test versions too",
    channelStableHint: "You get finished releases. Recommended.",
    channelBetaHint:
      "You also get test versions, which come earlier and may still have rough edges. palaia offers whichever is newer: the newest release or the newest test version.",
    channelSaveFailed: "Couldn't change which updates to offer.",

    checkTitle: "Update",
    checkNow: "Check now",
    checking: "Checking…",
    upToDate: "Up to date",
    updateAvailable: "Update available",
    couldNotCheck: "Couldn't check",
    upToDateText: (version: string) => `palaia ${version} is the newest version for this choice.`,
    noReleaseYet:
      "No release has been published yet. Choose “Test versions too” to get the test versions.",
    nothingPublished: "Nothing has been published yet.",
    couldNotCheckText: (reason: string) => `palaia couldn't ask for updates: ${reason}.`,
    noAnswer: "palaia didn't answer",
    unknownReason: "no reason given",
    availableText: (version: string, isTest: boolean) =>
      isTest ? `Version ${version} is available (a test version).` : `Version ${version} is available.`,
    updateNow: "Update now",
    updateNowHint:
      "palaia downloads the new version and restarts with it. This takes a few minutes; your memories, settings and connections stay.",
    requesting: "Starting the update…",
    instructionsTitle: "How to update",
    copy: "Copy",
    copyTitle: "Copy the command",
    copyStepTitle: (step: number) => `Copy step ${step}`,
    copied: "Command copied.",
    copyFailed: "Couldn't copy. Select the command and copy it.",
    guideOpen: "Open the update guide",
    guideMore: "More in the update guide",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (a test version)" : ""}.`,
    openUpdates: "Open Updates",
    dismiss: "Dismiss",

    progressTitle: "Updating",
    waitingForUpdater: (version: string) =>
      `Update to ${version} requested. Waiting for the updater to start…`,
    updating: (version: string) => `Updating to ${version}…`,
    restarting: "palaia is restarting with the new version. This page reconnects by itself.",
    lastRunTitle: "Last update",
    done: (version: string) => `Updated to ${version}.`,
    failed: (version: string) => `The update to ${version} didn't work.`,
    rejected: (version: string) => `The update to ${version} was refused.`,
    stillRunning: (version: string) => `palaia ${version} is still running.`,
    runningNow: (version: string) => `palaia ${version} is running now.`,
    showLog: "Show the last log lines",
    reloadTitle: "A new version is running",
    reloadText: "Reload this page to use the dashboard of the new version.",
    reload: "Reload",

    refusedNoUpdater:
      "The update button doesn't work on this server, so palaia can't update itself here. Use the command shown instead.",
    refusedVersion: "That version is no longer on offer, so palaia checked again.",
    refusedRunning: "An update is already under way.",
    refusedOther: "The update couldn't be started.",
  },
  de: {
    title: "Updates",
    back: "Einstellungen",
    loading: "Wird geladen …",
    loadErrorTitle: "Die Update-Einstellungen ließen sich nicht laden",
    loadErrorText: "palaia hat nicht geantwortet. Vielleicht startet es gerade neu.",
    retry: "Noch mal versuchen",

    versionTitle: "Version",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "Diese Installation stammt aus einem Release.",
    imageBeta: "Diese Installation stammt aus einer Testversion.",
    imageEdge:
      "Diese Installation ist ein Entwicklungsstand. Sie wird nicht auf Updates geprüft.",

    channelTitle: "Welche Updates",
    channelLabel: "Welche Updates angeboten werden",
    channelStable: "Nur Releases",
    channelBeta: "Auch Testversionen",
    channelStableHint: "Du bekommst fertige Releases. Empfohlen.",
    channelBetaHint:
      "Du bekommst auch Testversionen, die früher kommen und noch Ecken haben können. palaia bietet an, was neuer ist: das neueste Release oder die neueste Testversion.",
    channelSaveFailed: "Die Auswahl der Updates ließ sich nicht ändern.",

    checkTitle: "Update",
    checkNow: "Jetzt prüfen",
    checking: "Wird geprüft …",
    upToDate: "Aktuell",
    updateAvailable: "Update verfügbar",
    couldNotCheck: "Prüfen nicht möglich",
    upToDateText: (version: string) =>
      `palaia ${version} ist die neueste Version für diese Auswahl.`,
    noReleaseYet:
      "Es gibt noch kein Release. Wähle „Auch Testversionen“, um die Testversionen zu bekommen.",
    nothingPublished: "Es ist noch nichts veröffentlicht.",
    couldNotCheckText: (reason: string) =>
      `palaia konnte nicht nach Updates fragen: ${reason}.`,
    noAnswer: "palaia hat nicht geantwortet",
    unknownReason: "ohne Angabe eines Grunds",
    availableText: (version: string, isTest: boolean) =>
      isTest
        ? `Version ${version} ist verfügbar (eine Testversion).`
        : `Version ${version} ist verfügbar.`,
    updateNow: "Jetzt aktualisieren",
    updateNowHint:
      "palaia lädt die neue Version und startet damit neu. Das dauert ein paar Minuten; deine Erinnerungen, Einstellungen und Verbindungen bleiben.",
    requesting: "Update wird gestartet …",
    instructionsTitle: "So aktualisierst du",
    copy: "Kopieren",
    copyTitle: "Den Befehl kopieren",
    copyStepTitle: (step: number) => `Schritt ${step} kopieren`,
    copied: "Befehl kopiert.",
    copyFailed: "Kopieren ging nicht. Markiere den Befehl und kopiere ihn.",
    guideOpen: "Anleitung zum Aktualisieren öffnen",
    guideMore: "Mehr in der Anleitung zum Aktualisieren",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (eine Testversion)" : ""}.`,
    openUpdates: "Updates öffnen",
    dismiss: "Ausblenden",

    progressTitle: "Update läuft",
    waitingForUpdater: (version: string) =>
      `Update auf ${version} angefordert. Warte, bis der Updater startet …`,
    updating: (version: string) => `Aktualisiere auf ${version} …`,
    restarting:
      "palaia startet mit der neuen Version neu. Diese Seite verbindet sich von selbst wieder.",
    lastRunTitle: "Letztes Update",
    done: (version: string) => `Auf ${version} aktualisiert.`,
    failed: (version: string) => `Das Update auf ${version} hat nicht geklappt.`,
    rejected: (version: string) => `Das Update auf ${version} wurde abgelehnt.`,
    stillRunning: (version: string) => `palaia ${version} läuft weiter.`,
    runningNow: (version: string) => `Jetzt läuft palaia ${version}.`,
    showLog: "Die letzten Protokollzeilen zeigen",
    reloadTitle: "Eine neue Version läuft",
    reloadText: "Lade diese Seite neu, um das Dashboard der neuen Version zu nutzen.",
    reload: "Neu laden",

    refusedNoUpdater:
      "Der Update-Knopf funktioniert auf diesem Server nicht, palaia kann sich hier also nicht selbst aktualisieren. Nutze stattdessen den angezeigten Befehl.",
    refusedVersion: "Diese Version wird nicht mehr angeboten, darum hat palaia noch einmal geprüft.",
    refusedRunning: "Es läuft schon ein Update.",
    refusedOther: "Das Update ließ sich nicht starten.",
  },
});
