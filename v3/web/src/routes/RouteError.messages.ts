/** What the router shows for a missing page or a failed screen, in every language — see `lib/i18n.ts`. */
import { defineMessages } from "../lib/i18n";

export const routeErrorMessages = defineMessages("routeError", {
  en: {
    notFoundTitle: "That page doesn't exist",
    notFoundText: "The address may have a typo, or the page moved.",
    goToOverview: "Go to Overview",
    errorTitle: "Something went wrong on this page",
    errorText: "Reload to try again.",
    reload: "Reload",
    showDetails: "Show details",
  },
  de: {
    notFoundTitle: "Diese Seite gibt es nicht",
    notFoundText: "Vielleicht steckt ein Tippfehler in der Adresse, oder die Seite wurde verschoben.",
    goToOverview: "Zur Übersicht",
    errorTitle: "Auf dieser Seite ist etwas schiefgelaufen",
    errorText: "Lade die Seite neu, um es noch einmal zu versuchen.",
    reload: "Neu laden",
    showDetails: "Details anzeigen",
  },
  es: {
    notFoundTitle: "Esa página no existe",
    notFoundText: "Puede que la dirección tenga un error tipográfico o que la página se haya movido.",
    goToOverview: "Ir al resumen",
    errorTitle: "Algo salió mal en esta página",
    errorText: "Recarga para volver a intentarlo.",
    reload: "Recargar",
    showDetails: "Mostrar detalles",
  },
  fr: {
    notFoundTitle: "Cette page n'existe pas",
    notFoundText: "L'adresse contient peut-être une faute de frappe, ou la page a été déplacée.",
    goToOverview: "Aller à l'aperçu",
    errorTitle: "Un problème est survenu sur cette page",
    errorText: "Recharge la page pour réessayer.",
    reload: "Recharger",
    showDetails: "Afficher les détails",
  },
  it: {
    notFoundTitle: "Questa pagina non esiste",
    notFoundText: "L'indirizzo potrebbe avere un errore di battitura, oppure la pagina è stata spostata.",
    goToOverview: "Vai alla panoramica",
    errorTitle: "Qualcosa è andato storto in questa pagina",
    errorText: "Ricarica per riprovare.",
    reload: "Ricarica",
    showDetails: "Mostra dettagli",
  },
});
