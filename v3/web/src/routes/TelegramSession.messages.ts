import { defineMessages } from "../lib/i18n";

/** Issue 494: the Telegram screen's texts for routing a chat to a Claude
 * Code session, kept apart from the screen's `telegramMessages`. */
export const telegramSessionMessages = defineMessages("telegramSession", {
  en: {
    option: "A Claude Code session",
    profileLabel: "Tool set",
    profileHint:
      "Only a Claude Code session connected with an access key for this tool set gets the messages. It answers in the same chat, so the tool set needs permission to send there (see Who can send).",
    noProfiles: "No tool set may send yet. Add one under Who can send first.",
    nameLabel: "Channel name",
    nameHint:
      "The name a Claude Code session listens under: PALAIA_CHANNEL in the palaia-channel plugin. The session of this tool set listening under this name gets the messages; another one started meanwhile waits until it ends, unless you ask it to take over.",
    listening: (host: string, profile: string) =>
      `Listening now${host ? ` on ${host}` : ""}, through the tool set ${profile}.`,
    notListening:
      "No session is listening on this name right now. Messages that arrive meanwhile are not kept.",
    unavailable:
      "palaia runs without its session directory here, so this rule can't deliver.",
    destination: (name: string, profile: string) =>
      `Claude Code session → ${name}${profile ? ` (${profile})` : ""}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "A Claude Code session is listening on this name."
        : "No Claude Code session is listening on this name right now.",
  },
  de: {
    option: "Eine Claude-Code-Sitzung",
    profileLabel: "Werkzeug-Set",
    profileHint:
      "Nur eine Claude-Code-Sitzung, die mit einem Zugriffsschlüssel für dieses Werkzeug-Set verbunden ist, bekommt die Nachrichten. Sie antwortet im selben Chat, deshalb braucht das Werkzeug-Set die Erlaubnis, dorthin zu senden (siehe „Wer senden darf“).",
    noProfiles:
      "Noch darf kein Werkzeug-Set senden. Füg zuerst eines unter „Wer senden darf“ hinzu.",
    nameLabel: "Kanalname",
    nameHint:
      "Der Name, unter dem eine Claude-Code-Sitzung zuhört: PALAIA_CHANNEL im Plugin palaia-channel. Die Sitzung dieses Werkzeug-Sets, die unter diesem Namen zuhört, bekommt die Nachrichten; eine weitere, die in der Zeit startet, wartet, bis sie endet, außer du bittest sie, zu übernehmen.",
    listening: (host: string, profile: string) =>
      `Hört gerade zu${host ? ` auf ${host}` : ""}, über das Werkzeug-Set ${profile}.`,
    notListening:
      "Gerade hört keine Sitzung unter diesem Namen zu. Nachrichten, die in der Zeit ankommen, werden nicht aufbewahrt.",
    unavailable:
      "palaia läuft hier ohne sein Sitzungsverzeichnis, deshalb kann diese Regel nichts zustellen.",
    destination: (name: string, profile: string) =>
      `Claude-Code-Sitzung → ${name}${profile ? ` (${profile})` : ""}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "Eine Claude-Code-Sitzung hört unter diesem Namen zu."
        : "Gerade hört keine Claude-Code-Sitzung unter diesem Namen zu.",
  },
  es: {
    option: "Una sesión de Claude Code",
    profileLabel: "Conjunto de herramientas",
    profileHint:
      "Solo recibe los mensajes una sesión de Claude Code conectada con una clave de acceso para este conjunto de herramientas. Responde en el mismo chat, así que el conjunto necesita permiso para enviar allí (véase «Quién puede enviar»).",
    noProfiles:
      "Todavía ningún conjunto de herramientas puede enviar. Añade uno primero en «Quién puede enviar».",
    nameLabel: "Nombre del canal",
    nameHint:
      "El nombre con el que escucha una sesión de Claude Code: PALAIA_CHANNEL en el plugin palaia-channel. Recibe los mensajes la sesión de este conjunto que escucha con este nombre; otra que arranque mientras tanto espera a que termine, salvo que le pidas que tome el relevo.",
    listening: (host: string, profile: string) =>
      `Escuchando ahora${host ? ` en ${host}` : ""}, con el conjunto de herramientas ${profile}.`,
    notListening:
      "Ahora mismo ninguna sesión escucha con este nombre. Los mensajes que lleguen mientras tanto no se guardan.",
    unavailable:
      "Aquí palaia funciona sin su directorio de sesiones, así que esta regla no puede entregar nada.",
    destination: (name: string, profile: string) =>
      `Sesión de Claude Code → ${name}${profile ? ` (${profile})` : ""}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "Una sesión de Claude Code escucha con este nombre."
        : "Ahora mismo ninguna sesión de Claude Code escucha con este nombre.",
  },
  fr: {
    option: "Une session Claude Code",
    profileLabel: "Ensemble d’outils",
    profileHint:
      "Seule une session Claude Code connectée avec une clé d’accès pour cet ensemble d’outils reçoit les messages. Elle répond dans le même chat, donc l’ensemble doit avoir le droit d’y envoyer (voir « Qui peut envoyer »).",
    noProfiles:
      "Aucun ensemble d’outils ne peut encore envoyer. Ajoutez-en d’abord un sous « Qui peut envoyer ».",
    nameLabel: "Nom du canal",
    nameHint:
      "Le nom sous lequel une session Claude Code écoute : PALAIA_CHANNEL dans le plugin palaia-channel. La session de cet ensemble qui écoute sous ce nom reçoit les messages ; une autre démarrée entre-temps attend qu’elle se termine, sauf si vous lui demandez de prendre le relais.",
    listening: (host: string, profile: string) =>
      `À l’écoute${host ? ` sur ${host}` : ""}, avec l’ensemble d’outils ${profile}.`,
    notListening:
      "Aucune session n’écoute sous ce nom pour l’instant. Les messages qui arrivent entre-temps ne sont pas conservés.",
    unavailable:
      "Ici, palaia fonctionne sans son annuaire de sessions : cette règle ne peut rien livrer.",
    destination: (name: string, profile: string) =>
      `Session Claude Code → ${name}${profile ? ` (${profile})` : ""}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "Une session Claude Code écoute sous ce nom."
        : "Aucune session Claude Code n’écoute sous ce nom pour l’instant.",
  },
  it: {
    option: "Una sessione di Claude Code",
    profileLabel: "Set di strumenti",
    profileHint:
      "Ricevono i messaggi solo le sessioni di Claude Code collegate con una chiave di accesso per questo set di strumenti. La sessione risponde nella stessa chat, quindi il set deve poter inviare lì (vedi «Chi può inviare»).",
    noProfiles:
      "Nessun set di strumenti può ancora inviare. Aggiungine prima uno in «Chi può inviare».",
    nameLabel: "Nome del canale",
    nameHint:
      "Il nome con cui ascolta una sessione di Claude Code: PALAIA_CHANNEL nel plugin palaia-channel. Riceve i messaggi la sessione di questo set in ascolto con questo nome; un’altra avviata nel frattempo aspetta che finisca, a meno che tu non le chieda di subentrare.",
    listening: (host: string, profile: string) =>
      `In ascolto ora${host ? ` su ${host}` : ""}, con il set di strumenti ${profile}.`,
    notListening:
      "Al momento nessuna sessione ascolta con questo nome. I messaggi che arrivano nel frattempo non vengono conservati.",
    unavailable:
      "Qui palaia funziona senza il suo elenco delle sessioni, quindi questa regola non può consegnare nulla.",
    destination: (name: string, profile: string) =>
      `Sessione di Claude Code → ${name}${profile ? ` (${profile})` : ""}`,
    destinationTitle: (listening: boolean): string =>
      listening
        ? "Una sessione di Claude Code ascolta con questo nome."
        : "Al momento nessuna sessione di Claude Code ascolta con questo nome.",
  },
});
