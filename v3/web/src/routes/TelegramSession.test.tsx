import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LOCALES, messagesFor } from "../lib/i18n";
import { LocaleProvider } from "../lib/LocaleProvider";
import { SessionFields } from "./TelegramSession";
import { telegramMessages } from "./Telegram.messages";
import { telegramSessionMessages } from "./TelegramSession.messages";

describe("the Claude Code session fields of the Telegram rule editor", () => {
  // Review of #1078: the catalog had English and German only, and the
  // editor read undefined texts in the other three languages.
  it.each(LOCALES)("are written out in %s", (locale) => {
    const t = messagesFor(telegramSessionMessages, locale);
    render(
      <LocaleProvider locale={locale}>
        <SessionFields
          name="laptop"
          onNameChange={() => {}}
          profile="desk"
          onProfileChange={() => {}}
          profiles={["desk"]}
          sessions={[]}
          available
        />
      </LocaleProvider>,
    );
    expect(screen.getByLabelText(t.nameLabel)).toHaveValue("laptop");
    expect(screen.getByLabelText(t.profileLabel)).toHaveValue("desk");
    expect(screen.getByText(new RegExp(t.notListening.slice(0, 20)))).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("undefined");
  });

  // Issue #1094: the hints in de/es/fr/it named the English section title
  // "Who can send" instead of the one the reader sees on the page.
  it.each(LOCALES)("point to the send permissions under their %s title", (locale) => {
    const t = messagesFor(telegramSessionMessages, locale);
    const { whoTitle } = messagesFor(telegramMessages, locale);
    expect(t.profileHint).toContain(whoTitle);
    expect(t.noProfiles).toContain(whoTitle);
  });
});
