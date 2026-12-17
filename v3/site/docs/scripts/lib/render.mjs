// Turns one clients.ts / skills.ts catalog entry into a Starlight page.
// Every string that reaches the page either comes straight out of the
// catalog (deliverable #2 — no retyping) or is this module's own connective
// prose, which is written jargon-free on purpose (deliverable #3): no
// protocol name outside a code span, "your memory" rather than the
// in-house word for it, "sign in" rather than the standard's name.

// A real address a hub on your own network actually answers at (the
// container's name announcement, with its port: issue #619) — a
// placeholder that reads as genuine rather than <your-hub-address>.
export const PLACEHOLDER_ORIGIN = "http://palaia.local:8420";
export const PLACEHOLDER_PROFILE = "default";
export const PLACEHOLDER_ISSUER = "https://palaia.example.com";

// Issue 318: the catalog renders every snippet with clients.ts's own
// `TOKEN_PLACEHOLDER` when no token is passed (this generator never has
// one — a token exists only in the dashboard, shown once). This sentence
// tells the reader what to put there; the shorter form follows the second
// and third snippet on the same page so it is never left implicit.
// Issue 1053: the address is a placeholder too — the dashboard fills in the
// one it was opened at (often `http://palaia` after a get.palaia.ai install).
const TOKEN_PLACEHOLDER = "<paste-your-token>";
const TOKEN_NOTE =
  `Replace \`${TOKEN_PLACEHOLDER}\` with the key the dashboard shows when you click **Create access key** ` +
  "on its **AI apps** page — it is shown once, so copy it then. Every request needs it; without it the hub turns the tool away. " +
  `Replace \`${PLACEHOLDER_ORIGIN}\` with your hub's address, the one you open the dashboard at ` +
  "(often `http://palaia` after an install with `get.palaia.ai`). Or copy the line from the **AI apps** page, " +
  "which has both filled in.";
const TOKEN_NOTE_AGAIN = `Same here: replace \`${TOKEN_PLACEHOLDER}\` with your key and the address with your hub's.`;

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

function renderSkillSection(support, catalog) {
  const lines = ["## Teach it to look things up and save things on its own", ""];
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
function modeReasonBlock(client, modeLabel) {
  const byReason = new Map();
  for (const mode of ["locked", "cloud", "open"]) {
    const reason = client.reason(mode);
    if (!byReason.has(reason)) byReason.set(reason, []);
    byReason.get(reason).push(modeLabel[mode]);
  }
  return [...byReason.entries()]
    .map(([reason, labels]) => `- **If your palaia is ${labels.join(" or ")}:** ${reason}`)
    .join("\n");
}

// Issue 703: an app that can sign in with the palaia account gets that
// way first, the same order as the dashboard's connect page, which offers
// it wherever cloud access is on. `signInAddress` is the catalog's own
// (clients.ts), so the address on the page is the one the dashboard fills in.
function renderSignInSection(client, signInAddress) {
  const placeholderAddress = signInAddress(PLACEHOLDER_ISSUER, PLACEHOLDER_PROFILE);
  return [
    "## Sign in with your palaia account",
    "",
    `Once cloud access is on, ${client.name} can sign in with your palaia account in the browser, ` +
      "with no key to copy. Paste this into a terminal and press Enter:",
    "",
    fence("bash", client.signIn.command(placeholderAddress)).trimEnd(),
    "",
    `The dashboard's **AI apps** page shows it with your hub's public address in place of \`${PLACEHOLDER_ISSUER}\`. ` +
      "A browser window opens: sign in and choose **Allow**. If none opens, the terminal shows the link to open yourself.",
    "",
    `The **AI apps** page says "Waiting for ${client.name} …" until the sign-in is done, then **Connected** with ` +
      `the time ${client.name} signed in. From then on it offers **Connect again**, for another computer or after ` +
      `you removed palaia from ${client.name}, and **Sign out**.`,
    "",
    ...(client.terminalHint ? [client.terminalHint, ""] : []),
    ...(client.earlierSetupHint ? [client.earlierSetupHint, ""] : []),
  ].join("\n");
}

export function renderGuidedPage(client, skillSupport, catalog) {
  const { signInAddress } = catalog;
  const command = client.command(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
  const prompt = client.prompt(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
  const desktop = client.desktopSetup;
  const parts = [
    frontmatter(desktop?.label ?? client.name, `Connect ${client.name} to your shared memory.`),
  ];
  if (desktop) {
    const file = client.configFile(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
    parts.push(
      "## Connect from the desktop app",
      "",
      `On the computer running ChatGPT, open your palaia dashboard and choose **${desktop.label}**. ` +
        "Copy the URL for the tool set you want to use.",
      "",
      "1. Open **Settings › MCP servers** in ChatGPT and choose **Add server**. If the same hub is listed, edit its entry.",
      "2. Name the server **palaia**, choose **Streamable HTTP** and paste the URL.",
      "3. If the dashboard offers browser sign-in, choose **Save**, then **Restart** and **Authenticate**. Allow access in the browser.",
      "4. If the dashboard asks you to create an access key, do that first. In **Headers › Add header**, enter `Authorization` and paste the complete value including `Bearer `. Leave **Bearer token env var** empty. Choose **Save**, then **Restart**.",
      "",
      "Open a new local Codex chat and run the [connection check](#check-it-worked). With read-only access, ask Codex to search palaia instead. If MCP servers is missing, update ChatGPT and check your workspace permissions.",
      "",
      "## Set up the connection using the settings file",
      "",
      "For manual setup, choose the access key option in palaia and open **Settings file**.",
      "",
      ...desktop.steps.map((step, index) => `${index + 1}. ${step.replace("config.toml", "`config.toml`")}`),
      "",
      fence("toml", file.content).trimEnd(),
      "",
      "Keep the key in your local settings. The test prompt is safe to paste into chat.",
      "",
      "ChatGPT can reach your hub over your private network. For the cloud connection, see [ChatGPT on the web](/connect/clients/chatgpt/).",
      "",
    );
  } else {
    parts.push(`Time: about ${client.estimate}.`, "");
  }
  if (client.signIn) parts.push(renderSignInSection(client, signInAddress));
  parts.push(
    desktop ? "## Codex CLI" : client.signIn ? "## Or use an access key" : "## Copy one line",
    "",
    client.signIn
      ? "Without cloud access, or if you would rather use a key, paste this into a terminal instead. " +
          "Like the sign-in paste, it first removes an earlier palaia entry, so it works again for a new key. " +
          "With cloud access on, the **AI apps** page has the key under **More options** › **Use an access key instead**."
      : client.snippetWhere ?? "Paste this into a terminal where the tool is already set up. It adds the connection.",
    "",
    // Issue 1053: a settings entry or an address is no shell command.
    fence(client.snippetWhere ? "text" : "bash", command).trimEnd(),
    "",
    TOKEN_NOTE,
    "",
    ...(client.terminalHint ? [client.terminalHint, ""] : []),
    ...(client.earlierSetupHint ? [client.earlierSetupHint, ""] : []),
  );
  if (!desktop) parts.push(
    "## Or just ask it",
    "",
    "If you would rather not touch a terminal, paste this to the AI itself and let it set itself up:",
    "",
    fence("text", prompt).trimEnd(),
    "",
    TOKEN_NOTE_AGAIN,
    "",
  );
  if (client.configFile && !desktop) {
    const file = client.configFile(PLACEHOLDER_ORIGIN, PLACEHOLDER_PROFILE);
    // Issue 1053: name the app's real file, and that this copy replaces it,
    // in the dashboard's words (issue 1059).
    parts.push(
      "## Or save a file",
      "",
      catalog.clientTexts.replacesFile(`\`${file.target}\``),
      "",
      fence(file.mimeType.includes("json") ? "json" : "toml", file.content).trimEnd(),
      "",
      TOKEN_NOTE_AGAIN,
      "",
    );
  }
  parts.push(
    renderSkillSection(skillSupport, catalog),
    "",
    "## Check it worked",
    "",
    desktop ? fence("text", prompt).trimEnd() : "Ask it to remember something, then ask a different connected AI whether it knows the same thing. " +
      "If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) " +
      "for the full walkthrough.",
    "",
  );
  // Issue 494: an app whose running sessions Telegram can reach says how.
  if (client.telegramChannel) parts.push("## Talk to it from Telegram", "", client.telegramChannel, "");
  return tidy(parts.join("\n"));
}

export function renderDownloadPage(client, skillSupport, catalog) {
  const parts = [
    frontmatter(client.name, `Connect ${client.name} to your shared memory.`),
    codeSpanProtocolAcronyms(client.subtitle),
    "",
    // Issue 1053: with cloud access the Claude connector covers this app.
    ...(client.whenCloudReady
      ? [`${client.whenCloudReady} With cloud access on, use the [Claude](/connect/clients/claude-ai/) connector instead.`, ""]
      : []),
    "## Download and open it",
    "",
    `1. Open your dashboard's **AI apps** page, choose ${client.name} and click **Download extension**. It builds a file ` +
      "addressed to your own hub, so there is nothing to type or paste.",
    "2. Open the downloaded file. The tool recognizes it and asks you to confirm the connection.",
    "3. Confirm. Without sign-in, you are connected.",
    // Issue 1053: with palaia's sign-in on, the extension has no key in it
    // and signs in in the browser on first use (mcpb/routes.py).
    "4. With palaia's sign-in on (it is whenever cloud access is on), the extension carries no key: the first time " +
      `${client.name} uses palaia, a browser window opens. Sign in with your palaia account and choose **Allow**.`,
    "",
    renderSkillSection(skillSupport, catalog),
    "",
    "## Check it worked",
    "",
    "Ask it to remember something, then ask a different connected AI whether it knows the same thing. " +
      "If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) " +
      "for the full walkthrough.",
    "",
  ];
  return tidy(parts.join("\n"));
}

export function renderNotYetPage(client, skillSupport, catalog) {
  const parts = [
    frontmatter(client.name, `Connect ${client.name} to your shared memory.`),
    codeSpanProtocolAcronyms(client.subtitle),
    "",
  ];
  if (client.id === "chatgpt") parts.push(
    "On the same private network as your hub, use [ChatGPT desktop / Codex](/connect/clients/codex/) for direct access. " +
      "The steps below are for ChatGPT on the web.",
    "",
  );
  parts.push(
    "## What has to be true first",
    "",
    modeReasonBlock(client, catalog.modeLabel),
    "",
  );
  if (client.oauthConnect) {
    const example = client.oauthConnect(PLACEHOLDER_ISSUER, PLACEHOLDER_PROFILE);
    parts.push(
      "## Once sign-in is on",
      "",
      example.note,
      "",
      fence("text", example.url).trimEnd(),
      "",
      // Issue 1053: the address ends in a tool set, which reads like a memory.
      catalog.clientTexts.toolSetAddress(PLACEHOLDER_PROFILE),
      "",
    );
    if (example.installLink) {
      parts.push(
        `In palaia's dashboard, the **Add to Claude** button opens ${client.name}'s Add custom connector ` +
          "dialog with the name and this address already filled in. Check both and confirm; " +
          `${client.name} adds nothing before you do. The button appears once cloud access is on.`,
        "",
      );
    }
  }
  parts.push(
    renderSkillSection(skillSupport, catalog),
    "",
    "## Check it worked",
    "",
    client.id === "chatgpt"
      ? "With write access, ask ChatGPT to save a test note and read it back. With read-only access, ask it to search palaia and report the result, even when the search finds nothing."
      : "Ask it to remember something, then ask a different connected AI whether it knows the same thing. " +
      "If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) " +
      "for the full walkthrough.",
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

export function renderClientPage(client, skillSupport, catalog) {
  if (client.kind === "guided") return renderGuidedPage(client, skillSupport, catalog);
  if (client.kind === "download") return renderDownloadPage(client, skillSupport, catalog);
  return renderNotYetPage(client, skillSupport, catalog);
}

export function slugFor(client) {
  return client.id;
}

export function renderIndexPage(clients) {
  const readyNow = clients.filter((c) => c.kind !== "notYet");
  const needsSignIn = clients.filter((c) => c.kind === "notYet");
  // Issue 1053: an app that is only needed without cloud access says so.
  const line = (c) => `- **[${c.desktopSetup?.label ?? c.name}](/connect/clients/${slugFor(c)}/)** — ${
    c.desktopSetup ? "Direct access over your private network"
      : c.kind === "guided" ? `about ${c.estimate}` : codeSpanProtocolAcronyms(c.subtitle)
  }${c.whenCloudReady ? `. ${c.whenCloudReady}` : ""}`;
  const parts = [
    frontmatter("Connect your AI", "Every AI tool palaia can connect to, and how to do it."),
    "Pick the tool you use. Connected tools can share the same memory, within the permissions you give them and the features their plans support.",
    "",
    "## Works right now",
    "",
    ...readyNow.map(line),
    "",
    "## Needs one thing turned on first",
    "",
    "These connect from a company's own service rather than from your device, so they need your hub reachable from the " +
      "internet and sign-in turned on. Each page says exactly what to turn on and how.",
    "",
    ...needsSignIn.map(line),
    "",
    "Using something else? Any tool that speaks the open connector protocol works the same way — see " +
      "[Any other AI app](/connect/clients/generic/).",
    "",
  ];
  return tidy(parts.join("\n"));
}
