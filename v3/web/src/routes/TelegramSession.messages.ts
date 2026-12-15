import { defineMessages } from "../lib/i18n";

/** Issue 494: the Telegram screen's texts for routing a chat to a Claude
 * Code session. Its own catalog so the rest of the screen can adopt one
 * without touching these. */
export const telegramSessionMessages = defineMessages("telegramSession", {
  en: {
    option: "A Claude Code session",
    nameLabel: "Channel name",
    nameHint:
      "The name a Claude Code session listens under: PALAIA_CHANNEL in the palaia-channel plugin. The newest session with this name gets the messages and answers in the same chat, so its tool set needs permission to send there (Who may send).",
    listening: (host: string, profile: string) =>
      `Listening now${host ? ` on ${host}` : ""}, through the tool set ${profile}.`,
    notListening:
      "No session is listening on this name right now. Messages that arrive meanwhile are not kept.",
    unavailable:
      "palaia runs without its session directory here, so this rule can't deliver.",
    destination: (name: string) => `Claude Code session → ${name}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "A Claude Code session is listening on this name."
        : "No Claude Code session is listening on this name right now.",
  },
  de: {
    option: "Eine Claude-Code-Sitzung",
    nameLabel: "Kanalname",
    nameHint:
      "Der Name, unter dem eine Claude-Code-Sitzung zuhört: PALAIA_CHANNEL im Plugin palaia-channel. Die neueste Sitzung mit diesem Namen bekommt die Nachrichten und antwortet im selben Chat, deshalb braucht ihr Werkzeug-Set die Erlaubnis, dorthin zu senden (Wer senden darf).",
    listening: (host: string, profile: string) =>
      `Hört gerade zu${host ? ` auf ${host}` : ""}, über das Werkzeug-Set ${profile}.`,
    notListening:
      "Gerade hört keine Sitzung unter diesem Namen zu. Nachrichten, die in der Zeit ankommen, werden nicht aufbewahrt.",
    unavailable:
      "palaia läuft hier ohne sein Sitzungsverzeichnis, deshalb kann diese Regel nichts zustellen.",
    destination: (name: string) => `Claude-Code-Sitzung → ${name}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "Eine Claude-Code-Sitzung hört unter diesem Namen zu."
        : "Gerade hört keine Claude-Code-Sitzung unter diesem Namen zu.",
  },
});
