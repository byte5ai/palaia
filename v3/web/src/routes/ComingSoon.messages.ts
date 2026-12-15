/** The placeholder screen's texts in every language — see `lib/i18n.ts`. */
import { defineMessages } from "../lib/i18n";

export const comingSoonMessages = defineMessages("comingSoon", {
  en: {
    title: (label: string) => `${label} isn't built yet.`,
    text: "This screen is coming in a later phase. The shell around it — navigation, health, live updates — already works.",
  },
  de: {
    title: (label: string) => `${label} gibt es noch nicht.`,
    text: "Diese Ansicht kommt in einer späteren Phase. Die Hülle drumherum — Navigation, Zustand, Live-Updates — funktioniert schon.",
  },
  es: {
    title: (label: string) => `${label} aún no está listo.`,
    text: "Esta pantalla llegará en una fase posterior. La estructura que la rodea — navegación, estado, actualizaciones en vivo — ya funciona.",
  },
  fr: {
    title: (label: string) => `${label} n'est pas encore prêt.`,
    text: "Cet écran arrivera dans une phase ultérieure. Ce qui l'entoure — navigation, état, mises à jour en direct — fonctionne déjà.",
  },
  it: {
    title: (label: string) => `${label} non è ancora pronto.`,
    text: "Questa schermata arriverà in una fase successiva. Il guscio intorno — navigazione, stato, aggiornamenti in tempo reale — funziona già.",
  },
});
