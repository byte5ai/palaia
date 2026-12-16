/** What a lazily loaded screen says while it loads, in every language — see `lib/i18n.ts`. */
import { defineMessages } from "../lib/i18n";

export const screenLoadingMessages = defineMessages("screenLoading", {
  en: { label: "Loading this screen…" },
  de: { label: "Diese Ansicht wird geladen …" },
  es: { label: "Cargando esta pantalla…" },
  fr: { label: "Chargement de cet écran…" },
  it: { label: "Caricamento della schermata…" },
});
