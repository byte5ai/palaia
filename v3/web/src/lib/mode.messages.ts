/**
 * The access modes' names and one-line meanings in every language — see
 * `i18n.ts`. The English names stay in `modeLabel.ts` (the docs site reads
 * them from there); the config values stay locked/cloud/open.
 */
import { defineMessages } from "./i18n";
import { MODE_LABEL } from "./modeLabel";

export const modeMessages = defineMessages("mode", {
  en: {
    labelLocked: MODE_LABEL.locked,
    labelCloud: MODE_LABEL.cloud,
    labelOpen: MODE_LABEL.open,
    outcomeLocked: "Only devices on your network or VPN. claude.ai and ChatGPT can't connect.",
    outcomeCloud: "AI apps can connect from the internet. The dashboard stays private.",
    outcomeOpen: "The dashboard is on the internet too. Requires sign-in and the security checklist.",
  },
  de: {
    labelLocked: "Privat",
    labelCloud: "Cloud",
    labelOpen: "Öffentlich",
    outcomeLocked:
      "Nur Geräte in deinem Netzwerk oder VPN. claude.ai und ChatGPT können sich nicht verbinden.",
    outcomeCloud: "KI-Apps können sich aus dem Internet verbinden. Das Dashboard bleibt privat.",
    outcomeOpen:
      "Auch das Dashboard ist im Internet erreichbar. Dafür brauchst du eine Anmeldung und die Sicherheits-Checkliste.",
  },
  es: {
    labelLocked: "Privado",
    labelCloud: "Nube",
    labelOpen: "Público",
    outcomeLocked:
      "Solo dispositivos de tu red o VPN. claude.ai y ChatGPT no pueden conectarse.",
    outcomeCloud: "Las apps de IA pueden conectarse desde internet. El panel sigue siendo privado.",
    outcomeOpen:
      "El panel también está en internet. Requiere inicio de sesión y la lista de comprobación de seguridad.",
  },
  fr: {
    labelLocked: "Privé",
    labelCloud: "Cloud",
    labelOpen: "Public",
    outcomeLocked:
      "Uniquement les appareils de ton réseau ou de ton VPN. claude.ai et ChatGPT ne peuvent pas se connecter.",
    outcomeCloud: "Les apps d'IA peuvent se connecter depuis Internet. Le tableau de bord reste privé.",
    outcomeOpen:
      "Le tableau de bord est lui aussi sur Internet. Il faut une connexion et la liste de contrôle de sécurité.",
  },
  it: {
    labelLocked: "Privato",
    labelCloud: "Cloud",
    labelOpen: "Pubblico",
    outcomeLocked:
      "Solo i dispositivi della tua rete o VPN. claude.ai e ChatGPT non possono connettersi.",
    outcomeCloud: "Le app di AI possono connettersi da internet. La dashboard resta privata.",
    outcomeOpen:
      "Anche la dashboard è su internet. Servono un accesso e la checklist di sicurezza.",
  },
});
