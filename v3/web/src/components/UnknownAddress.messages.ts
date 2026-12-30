/** The page shown when palaia refuses the address it was opened at, in every language — see `lib/i18n.ts`. */
import { defineMessages } from "../lib/i18n";

export const unknownAddressMessages = defineMessages("unknownAddress", {
  en: { title: "palaia does not open at this address" },
  de: { title: "palaia öffnet sich unter dieser Adresse nicht" },
  es: { title: "palaia no se abre en esta dirección" },
  fr: { title: "palaia ne s'ouvre pas à cette adresse" },
  it: { title: "palaia non si apre a questo indirizzo" },
});
