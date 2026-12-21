// Turns one clients.ts / skills.ts catalog entry into a Starlight page.
// Every string that reaches the page either comes straight out of the
// catalog (deliverable #2 — no retyping) or is this module's own connective
// prose (src/i18n/connect/<locale>.json), which is written jargon-free on
// purpose (deliverable #3): no protocol name outside a code span, "your
// memory" rather than the in-house word for it, "sign in" rather than the
// standard's name.
import Slugger from "github-slugger";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// A real address a hub on your own network actually answers at (the
// container's name announcement, with its port: issue #619) — a
// placeholder that reads as genuine rather than <your-hub-address>.
export const PLACEHOLDER_ORIGIN = "http://palaia.local:8420";
export const PLACEHOLDER_PROFILE = "default";
export const PLACEHOLDER_ISSUER = "https://palaia.example.com";

// Issue 318: the catalog renders every snippet with clients.ts's own
// `TOKEN_PLACEHOLDER` when no token is passed (this generator never has
// one — a token exists only in the dashboard, shown once). The `tokenNote`
// text tells the reader what to put there; the shorter `tokenNoteAgain`
// follows the second and third snippet on the same page so it is never left
// implicit. Issue 1053: the address is a placeholder too — the dashboard
// fills in the one it was opened at (often `http://palaia` after a
// get.palaia.ai install).
const TOKEN_PLACEHOLDER = "<paste-your-token>";

// Issue 746: a page per language. The generator's own words are
// src/i18n/connect/<locale>.json; every text from the catalog comes in the
// page's language from the dashboard's own translations (`localize` in
// extract.mjs). A translated heading keeps the English heading's anchor
// (`{#…}`, see markdown-plugins.mjs), so links to a section work in every
// language and scripts/lib/translations.mjs can compare the pages.
const I18N_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../src/i18n/connect");
const textsCache = new Map();
export function connectTexts(locale) {
  if (!textsCache.has(locale)) {
    textsCache.set(locale, JSON.parse(readFileSync(path.join(I18N_DIR, `${locale}.json`), "utf8")));
  }
  return textsCache.get(locale);
}

/** `template` with every `{key}` of `params` filled in. A value that already
 * ends with a period (an abbreviation such as German "Min.") absorbs the
 * template's own period right after the placeholder, so a sentence never
 * ends in ".." (issue #1151). */
export function fill(template, params = {}) {
  return template.replace(/\{(\w+)\}(\.?)/g, (whole, key, period) => {
    if (!(key in params)) return whole;
    const value = String(params[key]);
    return period && value.endsWith(".") ? value : value + period;
  });
}

/** What one page is rendered with: its language's words, the catalog's texts
 * in that language, and the heading anchors so far (`heading`). */
function pageContext(catalog) {
  const locale = catalog.locale ?? "en";
  const texts = connectTexts(locale);
  const english = connectTexts("en");
  const slugger = new Slugger();
  return {
    locale,
    text: (key, params) => fill(texts[key], params),
    heading: (key, level = 2) => {
      const anchor = slugger.slug(english[key]);
      return `${"#".repeat(level)} ${texts[key]}${locale === "en" ? "" : ` {#${anchor}}`}`;
    },
    t: catalog.t ?? ((english) => english),
  };
}

// A YAML comment, not an HTML one — it has to live *inside* the
// frontmatter fence, because the fence must be the first bytes of the
// file for Astro's frontmatter parser to recognize it at all.
const GENERATED_NOTE =
  "# Generated from v3/web/src/lib/clients.ts and skills.ts by " +
  "v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —\n" +
  "# change the source and run `npm run gen:connect` from v3/site/docs.";

function frontmatter(title, description) {
  const esc = (s) => s.replace(/"/g, '\\"');
  return `---\n${GENERATED_NOTE}\ntitle: "${esc(title)}"\ndescription: "${esc(description)}"\n---\n`;
}

function fence(lang, text) {
  return `\`\`\`${lang}\n${text}\n\`\`\`\n`;
}

// clients.ts/skills.ts say "MCP" in a handful of their own UI strings
// (grok's subtitle, a couple of unsupported-skill explanations) — the
// dashboard's own lint allows that acronym in its copy, but this site's
// shared blocklist does not allow it outside a code span. Rather than
// retype those strings (deliverable #2 forbids that), this marks the one
// acronym as code wherever it appears in prose pulled from the catalog —
// same words, same meaning, just typeset as the term it is. Never applied
// to command/prompt/config text, which is already inside a fenced block.
function codeSpanProtocolAcronyms(text) {
  return text.replace(/\bMCP\b/g, "`MCP`");
}

function renderSkillSection(support, catalog, page) {
  const lines = [page.heading("skillHeading"), ""];
  // Issue 1053: the dashboard shows the files next to the steps; here they
  // need a pointer to where they are.
  if (support.kind !== "unsupported") lines.push(catalog.skillFilesWhere, "");
  if (support.kind === "supported") {
    lines.push(support.install.headline, "");
    for (const [i, step] of support.install.steps.entries()) {
      lines.push(`${i + 1}. ${step}`);
    }
    if (support.install.command) {
      lines.push("", fence("bash", support.install.command).trimEnd());
    }
  } else if (support.kind === "unsupported") {
    lines.push(codeSpanProtocolAcronyms(support.reason));
  } else {
    lines.push(codeSpanProtocolAcronyms(support.note));
  }
  return lines.join("\n") + "\n";
}

// client.reason(mode) legitimately returns the identical string for two
// modes when the underlying condition is the same (today: cloud and open
// both just need sign-in turned on) — grouping those modes under one
// bullet keeps the page honest without repeating a sentence twice. The
// modes go by the names the dashboard shows (`MODE_LABEL`, issue 1053),
// and as a condition: the page cannot know which one the reader's hub is in.
function modeReasonBlock(client, catalog, page) {
  const byReason = new Map();
  for (const mode of ["locked", "cloud", "open"]) {
    const reason = client.reason(mode, catalog.clientTexts);
    if (!byReason.has(reason)) byReason.set(reason, []);
    byReason.get(reason).push(catalog.modeLabel[mode]);
  }
  return [...byReason.entries()]
    .map(([reason, labels]) => `- ${page.text("modeReason", { modes: labels.join(page.text("modesJoin")), reason })}`)
    .join("\n");
}

// Issue 703: an app that can sign in with the palaia account gets that
// way first, the same order as the dashboard's connect page, which offers
// it wherever cloud access is on. `signInAddress` is the catalog's own
// (clients.ts), so the address on the page is the one the dashboard fills in.
function renderSignInSection(client, signInAddress, page) {
  const placeholderAddress = signInAddress(PLACEHOLDER_ISSUER, PLACEHOLDER_PROFILE);
  const name = page.t(client.name);
  return [
    page.heading("signInHeading"),
    "",
    page.text("signInIntro", { name }),
    "",
    fence("bash", client.signIn.command(placeholderAddress)).trimEnd(),
    "",
    page.text("signInAddressNote", { issuer: PLACEHOLDER_ISSUER }),
    "",
    page.text("signInStatus", { name }),
    "",
    ...(client.terminalHint ? [page.t(client.terminalHint), ""] : []),
    ...(client.earlierSetupHint ? [page.t(client.earlierSetupHint), ""] : []),
  ].join("\n");
}

function tokenNote(page) {
  return page.text("tokenNote", { token: TOKEN_PLACEHOLDER, origin: PLACEHOLDER_ORIGIN });
}

export function renderGuidedPage(client, skillSupport, catalog) {
  const page = pageContext(catalog);
  const { signInAddress } = catalog;
  const name = page.t(client.name);
  const command = client.command(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
  const prompt = client.prompt(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE, undefined, catalog.clientTexts);
  const desktop = client.desktopSetup;
  const desktopLabel = desktop ? page.t(desktop.label) : undefined;
  const parts = [frontmatter(desktopLabel ?? name, page.text("description", { name }))];
  if (desktop) {
    const file = client.configFile(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
    parts.push(
      page.heading("desktopHeading"),
      "",
      page.text("desktopIntro", { label: desktopLabel }),
      "",
      ...["desktopStepAdd", "desktopStepName", "desktopStepSignIn", "desktopStepKey"].map(
        (key, index) => `${index + 1}. ${page.text(key)}`,
      ),
      "",
      page.text("desktopNativeCheck"),
      "",
      page.heading("desktopFileHeading"),
      "",
      page.text("desktopFileIntro"),
      "",
      ...page.t(desktop.steps).map((step, index) => `${index + 1}. ${step.replace("config.toml", "`config.toml`")}`),
      "",
      fence("toml", file.content).trimEnd(),
      "",
      page.text("desktopKeepKey"),
      "",
      page.text("desktopCloud"),
      "",
    );
  } else {
    parts.push(page.text("time", { estimate: page.t(client.estimate) }), "");
  }
  if (client.signIn) parts.push(renderSignInSection(client, signInAddress, page));
  parts.push(
    page.heading(desktop ? "codexCliHeading" : client.signIn ? "orKeyHeading" : "copyLineHeading"),
    "",
    client.signIn
      ? page.text("orKeyIntro")
      : client.snippetWhere ? page.t(client.snippetWhere) : page.text("terminalIntro"),
    "",
    // Issue 1053: a settings entry or an address is no shell command.
    fence(client.snippetWhere ? "text" : "bash", command).trimEnd(),
    "",
    tokenNote(page),
    "",
    ...(client.terminalHint ? [page.t(client.terminalHint), ""] : []),
    ...(client.earlierSetupHint ? [page.t(client.earlierSetupHint), ""] : []),
  );
  if (!desktop) parts.push(
    page.heading("askHeading"),
    "",
    page.text("askIntro"),
    "",
    fence("text", prompt).trimEnd(),
    "",
    page.text("tokenNoteAgain", { token: TOKEN_PLACEHOLDER }),
    "",
  );
  if (client.configFile && !desktop) {
    const file = client.configFile(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
    // Issue 1053: name the app's real file, and that this copy replaces it,
    // in the dashboard's words (issue 1059).
    parts.push(
      page.heading("fileHeading"),
      "",
      catalog.clientTexts.replacesFile(`\`${file.target}\``),
      "",
      fence(file.mimeType.includes("json") ? "json" : "toml", file.content).trimEnd(),
      "",
      page.text("tokenNoteAgain", { token: TOKEN_PLACEHOLDER }),
      "",
    );
  }
  parts.push(
    renderSkillSection(skillSupport, catalog, page),
    "",
    page.heading("checkHeading"),
    "",
    desktop ? fence("text", prompt).trimEnd() : page.text("checkBody"),
    "",
  );
  // Issue 494: an app whose running sessions Telegram can reach says how.
  if (client.telegramChannel) {
    parts.push(page.heading("telegramHeading"), "", page.t(client.telegramChannel), "");
  }
  return tidy(parts.join("\n"));
}

export function renderDownloadPage(client, skillSupport, catalog) {
  const page = pageContext(catalog);
  const name = page.t(client.name);
  const parts = [
    frontmatter(name, page.text("description", { name })),
    codeSpanProtocolAcronyms(page.t(client.subtitle)),
    "",
    // Issue 1053: with cloud access the Claude connector covers this app.
    ...(client.whenCloudReady
      ? [page.text("downloadCloudInstead", { when: page.t(client.whenCloudReady) }), ""]
      : []),
    page.heading("downloadHeading"),
    "",
    `1. ${page.text("downloadStep1", { name })}`,
    `2. ${page.text("downloadStep2")}`,
    `3. ${page.text("downloadStep3")}`,
    // Issue 1053: with palaia's sign-in on, the extension has no key in it
    // and signs in in the browser on first use (mcpb/routes.py).
    `4. ${page.text("downloadStep4", { name })}`,
    "",
    renderSkillSection(skillSupport, catalog, page),
    "",
    page.heading("checkHeading"),
    "",
    page.text("checkBody"),
    "",
  ];
  return tidy(parts.join("\n"));
}

export function renderNotYetPage(client, skillSupport, catalog) {
  const page = pageContext(catalog);
  const name = page.t(client.name);
  const parts = [
    frontmatter(name, page.text("description", { name })),
    codeSpanProtocolAcronyms(page.t(client.subtitle)),
    "",
  ];
  if (client.id === "chatgpt") parts.push(page.text("chatgptPrivateNetwork"), "");
  parts.push(
    page.heading("firstHeading"),
    "",
    modeReasonBlock(client, catalog, page),
    "",
  );
  if (client.oauthConnect) {
    const example = client.oauthConnect(PLACEHOLDER_ISSUER, PLACEHOLDER_PROFILE, catalog.clientTexts);
    parts.push(
      page.heading("signInOnHeading"),
      "",
      example.note,
      "",
      fence("text", example.url).trimEnd(),
      "",
      // Issue 1053: the address ends in a tool set, which reads like a memory.
      catalog.clientTexts.toolSetAddress(PLACEHOLDER_PROFILE),
      "",
    );
    if (example.installLink) parts.push(page.text("addToClaude", { name }), "");
  }
  parts.push(
    renderSkillSection(skillSupport, catalog, page),
    "",
    page.heading("checkHeading"),
    "",
    client.id === "chatgpt" ? page.text("chatgptCheck") : page.text("checkBody"),
    "",
  );
  return tidy(parts.join("\n"));
}

/** Collapse the incidental double-blank-lines that fall out of joining a
 * section (which already ends in "\n") into an array that adds its own
 * blank-line separator. Purely cosmetic — Markdown treats any run of blank
 * lines as one, but a stray double blank reads as a generation glitch. */
function tidy(markdown) {
  return markdown.replace(/\n{3,}/g, "\n\n");
}

/** One client's page, in the language of `catalog` (`localize` in
 * extract.mjs; English when it names none). */
export function renderClientPage(client, skillSupport, catalog) {
  if (client.kind === "guided") return renderGuidedPage(client, skillSupport, catalog);
  if (client.kind === "download") return renderDownloadPage(client, skillSupport, catalog);
  return renderNotYetPage(client, skillSupport, catalog);
}

export function slugFor(client) {
  return client.id;
}

export function renderIndexPage(clients, catalog = {}) {
  const page = pageContext(catalog);
  const readyNow = clients.filter((c) => c.kind !== "notYet");
  const needsSignIn = clients.filter((c) => c.kind === "notYet");
  // Issue 1053: an app that is only needed without cloud access says so.
  const line = (c) => `- **[${page.t(c.desktopSetup?.label ?? c.name)}](/connect/clients/${slugFor(c)}/)** — ${
    c.desktopSetup ? page.text("indexDirect")
      : c.kind === "guided" ? page.text("indexAbout", { estimate: page.t(c.estimate) })
        : codeSpanProtocolAcronyms(page.t(c.subtitle))
  }${c.whenCloudReady ? `. ${page.t(c.whenCloudReady)}` : ""}`;
  const parts = [
    frontmatter(page.text("indexTitle"), page.text("indexDescription")),
    page.text("indexIntro"),
    "",
    page.heading("indexReadyHeading"),
    "",
    ...readyNow.map(line),
    "",
    page.heading("indexNeedsHeading"),
    "",
    page.text("indexNeedsIntro"),
    "",
    ...needsSignIn.map(line),
    "",
    page.text("indexElse"),
    "",
  ];
  return tidy(parts.join("\n"));
}
