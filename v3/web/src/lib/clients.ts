/**
 * The client integration catalog (SPEC-110), read straight off
 * MASTERPLAN.md §6's client integration matrix — every entry there gets a
 * row here, so "every §6-matrix client has a connect flow" (this SPEC's
 * acceptance criterion) is checkable by diffing this array against that
 * table, not by memory.
 *
 * Three kinds of entry:
 * - `guided`: the client connects to *this device* (a local process, or a
 *   custom MCP config it owns) — always reachable, in every operating
 *   mode, because nothing outside the operator's own network is involved.
 *   These get the real, working flow: `ConnectPanel` issues a token
 *   through the already-built `/api/auth/tokens` (SPEC-108) and shows the
 *   copy-command / paste-prompt pair, plus a "download the file" one-click
 *   for clients whose real install path is "put this file there"
 *   (SPEC-306 deliverable #3 — `configFile`).
 * - `download`: Claude Desktop (SPEC-306) — a signed bundle assembled
 *   fresh per click by `/api/connect/mcpb`, with the hub's address and a
 *   credential already filled in, so it is a genuine one-click install
 *   rather than a copy/paste.
 * - `notYet`: the client connects *from the vendor's cloud* (claude.ai,
 *   ChatGPT, Grok). `notYetReason(mode)` returns the truthful, mode-aware
 *   explanation this SPEC's acceptance criterion asks for — never a dead
 *   end, always why and what changes it.
 */
import type { ComponentType, SVGProps } from "react";

import {
  ClientsIcon,
  ExplorerIcon,
  LinkIcon,
  SparkleIcon,
  ToolsIcon,
} from "../shell/icons";

import type { SetupStatus, SignedInApp } from "./api/client";

export type HubMode = "locked" | "cloud" | "open";

export interface ConfigFile {
  filename: string;
  content: string;
  mimeType: string;
  /** Issue 1053: the app's own file this one is a complete copy of. The docs
   * site and the dashboard say that saved there, it replaces that file
   * (`CLIENT_TEXTS.replacesFile`, issue 1059). */
  target?: string;
}

/**
 * Issue 318: every mounted profile requires the per-client token
 * (`auth_enabled` defaults to true in every mode; a tokenless call gets a
 * 401), so every snippet below carries it — in each client's own
 * mechanism, verified against `v3/docs/client-matrix-results.md` where
 * that document has evidence. `token` is the plaintext `ConnectPanel`
 * just minted; when it is not known (the docs generator, or a panel
 * revisited after the one-time display) this placeholder stands in, so
 * a tokenless command is never rendered as if it would work.
 */
export const TOKEN_PLACEHOLDER = "<paste-your-token>";

/** Local desktop clients can use an active private HTTPS issuer too. */
export function desktopSignInIssuer(setup: SetupStatus): string | null {
  return setup.sign_in_active && setup.owner_configured && setup.issuer?.startsWith("https://")
    ? setup.issuer
    : null;
}

/** The hub stores use per client and tool set, across successive sign-ins. */
export function requestSinceSignIn(entry: SignedInApp): string | null {
  return entry.last_used_at && Date.parse(entry.last_used_at) >= Date.parse(entry.signed_in_at)
    ? entry.last_used_at
    : null;
}

/** The name palaia's own Claude Desktop extension signs in with
 * (`tools/build-mcpb/proxy/palaia-proxy.mjs`). */
const EXTENSION_CLIENT_NAME = "palaia-proxy";

/**
 * Which listed app a sign-in belongs to. By the published id for the apps
 * that have a fixed one; the cloud apps by where their sign-in returns to,
 * since they may register anew each time; the Claude Desktop extension by
 * the name palaia gave it. Anything else is "Any other AI app", so a
 * connected app is never missing from the list.
 */
export function clientOfSignIn(entry: SignedInApp): ClientEntry {
  const known = CLIENTS.find(
    (c) =>
      c.kind === "guided" &&
      (c.signIn?.clientId === entry.client_id || c.desktopSetup?.clientId === entry.client_id),
  );
  if (known) return known;
  const hosts = entry.redirect_hosts ?? [];
  const cloud = CLIENTS.find(
    (c) =>
      c.kind === "notYet" &&
      c.signInHosts.some((own) => hosts.some((host) => host === own || host.endsWith(`.${own}`))),
  );
  if (cloud) return cloud;
  const id = entry.client_name === EXTENSION_CLIENT_NAME ? "claude-desktop" : "generic";
  return CLIENTS.find((c) => c.id === id)!;
}

/** The environment variable Codex reads the token from (`bearer_token_env_var`). */
export const CODEX_TOKEN_ENV = "PALAIA_TOKEN";

/** Issue 734: when to pick an app, in one sentence (an English
 * `CLIENT_TEXTS` value, so a page can show it in its own language). The
 * setup's app cards and the AI apps page show it; `whenCloudReady`, where
 * set, replaces it once cloud access works. */
interface WhenToUse {
  when: string;
  whenCloudReady?: string;
}

export interface GuidedClient extends WhenToUse {
  kind: "guided";
  id: string;
  name: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  estimate: string;
  /** Share the same connection and access key with the desktop app. */
  desktopSetup?: { label: string; steps: readonly string[]; clientId: string };
  /** The one-liner for the "copy the command" tab. */
  command: (origin: string, profile: string, token?: string) => string;
  /** The self-configuring prompt for the "paste a prompt" tab, in the
   * language of `texts` (English by default). */
  prompt: (origin: string, profile: string, token?: string, texts?: ClientTexts) => string;
  /** SPEC-306 deliverable #3: a one-click "download config file" — the
   * client's own real config-file format (SPEC-209-corrected), computed
   * client-side (no hub round-trip: it is just the origin, profile and
   * token, templated). Present only on clients whose real install path is
   * "put this file there" rather than "run this command". */
  configFile?: (origin: string, profile: string, token?: string) => ConfigFile;
  /** Issue 703: the snippet is pasted into a terminal; this says what the
   * person sees there and where to find one (an English `CLIENT_TEXTS`
   * value, so the page can show it in its own language). */
  terminalHint?: string;
  /** Issue 1053: where the snippet goes when it is not a terminal command
   * (a settings file, an app's form), for the docs site (Markdown; a
   * `CLIENT_TEXTS` value, so each language's page has it, issue 746). The
   * dashboard's panel names the app instead. */
  snippetWhere?: string;
  /** Issue 703: what to do where an earlier setup of the app still sits in
   * one folder and would win over the new one there (a `CLIENT_TEXTS`
   * value, like `terminalHint`). */
  earlierSetupHint?: string;
  /** Issue 703: the app can sign in with the owner's palaia account in the
   * browser instead of using an access key. Offered first wherever this
   * palaia's sign-in is on; the access key stays the way in without it. */
  signIn?: SignInSetup;
  /** Issue 494: how a running session of this app is reached from Telegram
   * through palaia, for the docs site (Markdown; a `CLIENT_TEXTS` value). */
  telegramChannel?: string;
}

/**
 * Issue 703: how an app adds palaia by its address alone and signs in with
 * the owner's account — palaia's sign-in server (SPEC-203) recognises it by
 * the public `clientId` it signs in with, which is how the connect panel
 * tells when it is connected (`GET /api/auth/sign-ins`).
 */
export interface SignInSetup {
  clientId: string;
  /** What to paste into a terminal: add palaia by `mcpUrl` (no secret in
   * it), then start the sign-in in the browser. */
  command: (mcpUrl: string) => string;
  /** The same, as a request to the app's assistant, in the language of `texts`. */
  prompt: (mcpUrl: string, texts?: ClientTexts) => string;
}

export interface DownloadClient extends WhenToUse {
  kind: "download";
  id: string;
  name: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  subtitle: string;
  /** ``/api/connect/mcpb`` (SPEC-306 deliverable #4) — the hub assembles
   * and signs a bundle personalized for ``profile`` on every request; this
   * just names where. */
  downloadUrl: (origin: string, profile: string) => string;
}

export interface NotYetClient extends WhenToUse {
  kind: "notYet";
  id: string;
  name: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  subtitle: string;
  /** Truthful, mode-aware explanation — never just "not available". In the
   * language of `texts` (English by default). */
  reason: (mode: HubMode, texts?: ClientTexts) => string;
  /** What the vendor's plans allow, said once where the app is connected
   * (the AI apps page and the setup's connect step) and inside `reason`. */
  planNote: string;
  /** The app's own hosts, which its sign-in returns to. */
  signInHosts: readonly string[];
  /** SPEC-205 deliverable #3: once Cloud/Open mode has sign-in actually
   * turned on and configured (Settings › Access & sign-in), a cloud connector
   * unlocks here instead of staying stuck on `reason` above — the address
   * to paste into the client's own "custom connector" settings. Present
   * only on clients that connect through sign-in rather than through
   * this hub's own per-client tokens (claude.ai, ChatGPT, Grok). */
  oauthConnect?: (
    issuer: string,
    profile: string,
    texts?: ClientTexts,
  ) => { url: string; note: string; installLink?: string };
}

export type ClientEntry = GuidedClient | NotYetClient | DownloadClient;

/** When to pick `client`, in English: with cloud access working, the Claude
 * connector covers Claude Desktop too, so the extension says it is only
 * needed without (issue 734). */
export function whenToUse(client: ClientEntry, cloudReady: boolean): string {
  return cloudReady && client.whenCloudReady ? client.whenCloudReady : client.when;
}

/**
 * Issue 648: which ChatGPT plans can use a custom MCP server, and how far.
 * OpenAI's help center, "Connecting custom MCP servers in ChatGPT": full MCP
 * (write actions) for Business and Enterprise/Edu. Business admins and
 * owners add a server. Enterprise/Edu admins grant that by role.
 * The install skill and the troubleshooting page cite the same
 * source and date (test_install_skill_drift.py keeps the three in step).
 */
export const CHATGPT_PLANS_SOURCE = "https://help.openai.com/en/articles/12584461";
export const CHATGPT_PLANS_CHECKED = "2026-12-21";

/**
 * Issue 704: the texts of this list that palaia's setup shows, in English.
 * This is the one English source (the entries below and the docs site read
 * it); `clients.messages.ts` holds the same keys in every language, and its
 * `clientText` turns an entry's English text into the page's language.
 */
export const CLIENT_TEXTS = {
  oneCommand: "one command · 1 min",
  onePaste: "one paste · 1 min",
  aFewMinutes: "a couple of minutes",
  anyOtherApp: "Any other AI app",
  chatgptDesktopLabel: "ChatGPT desktop / Codex",
  chatgptDesktopHint:
    "On your computer, connect ChatGPT directly to palaia over your private network.",
  codexDesktopSteps: [
    "In the desktop app, switch to Codex. In Settings › Configuration, select User config and open config.toml.",
    "Paste these settings into that file and save it. If palaia is already listed there, replace only its server entry.",
    "Restart ChatGPT and start a local Codex chat (including on Free and Go).",
  ] as readonly string[],
  claudeWhen: "For Claude on the web, in Claude Desktop and on your phone.",
  chatgptWhen: "For ChatGPT in the browser.",
  grokWhen: "For Grok on the web, on iOS and on Android.",
  claudeDesktopWhen: "For Claude Desktop without cloud access.",
  claudeDesktopWhenCloud: "Only needed without cloud access.",
  claudeCodeWhen: "For Claude Code in the terminal.",
  codexWhen: "For the ChatGPT desktop app and Codex.",
  geminiWhen: "For Antigravity and Gemini CLI.",
  lmStudioWhen: "For local models in LM Studio.",
  genericWhen: "For any app that can add a server by its address.",
  /** Issue 734: the cloud address ends in the tool set's path, which people
   * read as a memory's name. `default` is the tool set every memory joins
   * when it is created (`palaia_hub.dashboard_api`'s `create_vault`); the
   * owner can change it under Settings › Advanced. */
  toolSetAddress: (path: string) =>
    path === "default"
      ? "“default” in the address is palaia's default tool set, not a memory. It includes all " +
        "your memories, unless you change that under Settings › Advanced."
      : `“${path}” in the address is a tool set, not a memory. Settings › Advanced shows which ` +
        "memories it includes.",
  /** Issue 1059: a downloaded settings file is a complete copy of the
   * app's own file (`ConfigFile.target`), so saved there it replaces it.
   * `target` comes formatted for where it is shown (the docs site puts it in
   * a code span). */
  replacesFile: (target: string) =>
    `This is a complete ${target} with only palaia in it. Use it only if that file holds ` +
    "nothing else yet: saved there, it replaces everything in it. Otherwise add the entry " +
    "above to the file you have.",
  claudeDesktopSubtitle:
    "The Claude app on a computer in your private network — a one-click extension download",
  claudeSubtitle: "The Claude app on Mac, Windows and phones, and claude.ai — a custom connector",
  chatgptSubtitle: "ChatGPT on the web connects through your own hub's cloud address.",
  grokSubtitle: "Custom (bring-your-own) MCP connectors — web/iOS/Android",
  /** Why a cloud app cannot connect yet: the hub is private (`reasonCloudOff`)
   * or its sign-in is not on yet (`reasonSignInOff`, ending with the app's
   * plan note). */
  reasonCloudOff: (name: string) =>
    `${name} connects from the internet, so it needs cloud access. Turn it on in setup or ` +
    `in Settings › Access & sign-in; your dashboard stays on your private network.`,
  reasonSignInOff: (name: string, planNote: string) =>
    `${name} signs in to palaia with your account, so palaia's sign-in has to be on. If it ` +
    `is not on yet, finish turning on cloud access in Settings › Access & sign-in. ${planNote}`,
  /** How to add the connector by hand, and what happens next. */
  addCustomConnector: (name: string) => `In ${name}, add a custom connector with this address.`,
  claudeByHand:
    "In Claude on the web or in the desktop app, open Customize → Connectors, click Add, then " +
    "Add custom connector (or Custom → Web), and add this address.",
  connectorNote: (byHand: string) =>
    `${byHand} When it asks, sign in with your palaia account and allow access.`,
  claudePlanNote: "Every plan (including Free) can add palaia as a custom connector.",
  chatgptPlanNote:
    "For the web connection, saving notes needs a ChatGPT Business, Enterprise or Edu workspace, where an admin may have " +
    "to add palaia or allow you to. For personal plans, use Codex in the desktop app " +
    `(OpenAI help center, checked ${CHATGPT_PLANS_CHECKED}).`,
  grokPlanNote: "Connect from web, iOS or Android once it is on.",
  readCheck: "Search my palaia memory for a note called Palaia connection check.",
  writeCheck:
    'Save a test note in palaia with a unique title starting with "Palaia connection check" and a short unique phrase. ' +
    "Read the saved note from palaia and quote that phrase back to me.",
  saveCheck:
    'Save a test note in palaia titled "Palaia connection check" and tell me what palaia returned.',
  connectPrompt: (address: string, header: string) =>
    `Please connect yourself to my palaia hub as an MCP server:\n${address}\n` +
    `Send the header "${header}" with every request.\n` +
    `Then run a test recall and tell me what you found.`,
  claudeCodeTerminal:
    'Lines saying "No MCP server named palaia" are fine. No terminal open? In the Claude app\'s ' +
    'Code tab, choose Terminal (Ctrl+`). It says "command not found: claude"? Then install ' +
    "Claude Code for the terminal first: code.claude.com/docs/en/setup",
  codexTokenEnv:
    "The export line sets the key only in this terminal, and Codex reads it whenever it starts. " +
    "Add that line to your shell's startup file too (for example ~/.zshrc or ~/.bashrc), " +
    "or Codex loses the connection in the next terminal.",
  claudeCodeEarlierFolder:
    "Added palaia to Claude Code before, for one folder only? Paste this once in that folder " +
    "too, or Claude Code keeps the old setup there.",
  claudeCodeKeyPrompt: (commands: string) =>
    "Please connect Claude Code to my palaia memory for all my folders. Run these commands " +
    `in a terminal, one after the other (a "No MCP server named palaia" message is fine):\n` +
    `${commands}\n` +
    "Then tell me whether the last one says Connected.",
  claudeCodeSignInPrompt: (commands: string) =>
    "Please connect Claude Code to my palaia memory for all my folders. Run these commands " +
    `in a terminal, one after the other (a "No MCP server named palaia" message is fine):\n` +
    `${commands}\n` +
    "Then tell me to start a new session, type /mcp, choose palaia, choose Authenticate and " +
    "sign in with my palaia account in the browser.",
  /** Issue 746: where a settings snippet goes (`snippetWhere`) and how Telegram
   * reaches a running session (`telegramChannel`), for the docs site's connect
   * pages in every language (Markdown; the dashboard's panel names the app
   * instead). */
  geminiSnippetWhere:
    "Add the `palaia` entry to `~/.gemini/settings.json`, inside its `mcpServers` section " +
    "(add that section if the file has none), then start Gemini CLI again.",
  lmStudioSnippetWhere:
    "In LM Studio, open `mcp.json` (Program › mcp.json) and add the `palaia` entry inside its " +
    "`mcpServers` section.",
  genericSnippetWhere:
    "Where your app adds a server by its address, enter the first line as the address and " +
    "the second as a header it sends with every request.",
  claudeCodeTelegram:
    "A running Claude Code session can also get messages from a Telegram chat and answer " +
    "there: route the chat to **A Claude Code session** and start Claude Code with the " +
    "`palaia-channel` plugin. [Telegram](/telegram/#talk-to-a-claude-code-session) has the " +
    "steps.\n\nIn an organisation on a claude.ai Team or Enterprise plan, or a Console " +
    "organisation with managed settings, an admin can allow the plugin for everyone instead " +
    "of the development flag: add it to `allowedChannelPlugins` in Claude Code's managed " +
    "settings, with `channelsEnabled` on. That list replaces Anthropic's own, so keep the " +
    "official channel plugins your members use on it.\n\n" +
    "```json\n{\n  \"channelsEnabled\": true,\n  \"allowedChannelPlugins\": [\n" +
    "    { \"marketplace\": \"palaia\", \"plugin\": \"palaia-channel\" }\n  ]\n}\n```\n\n" +
    "Members then start it with `claude --channels plugin:palaia-channel@palaia` " +
    "([Claude Code channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).",
};
export type ClientTexts = typeof CLIENT_TEXTS;

export const CHATGPT_DESKTOP_LABEL = CLIENT_TEXTS.chatgptDesktopLabel;
export const CHATGPT_DESKTOP_HINT = CLIENT_TEXTS.chatgptDesktopHint;
export const CHATGPT_READ_CHECK = CLIENT_TEXTS.readCheck;
export const CHATGPT_WRITE_CHECK = CLIENT_TEXTS.writeCheck;

/** An English text of `CLIENT_TEXTS` in the language of `texts`; a text the
 * list does not hold (an app's own name) comes back as it is. This is
 * `clientText` of `clients.messages.ts`, which cannot be imported here. */
export function translateClientText<T extends string | readonly string[]>(
  english: T,
  texts: ClientTexts,
): T {
  for (const key of Object.keys(CLIENT_TEXTS) as (keyof ClientTexts)[]) {
    if (CLIENT_TEXTS[key] === english) return texts[key] as T;
  }
  return english;
}

const CLOUD_CONNECTOR_REASON =
  (name: string, planNote: string) =>
  (mode: HubMode, texts: ClientTexts = CLIENT_TEXTS): string =>
    mode === "locked"
      ? texts.reasonCloudOff(name)
      : texts.reasonSignInOff(name, translateClientText(planNote, texts));

/** A cloud app's plan note, and the "not yet" reason that ends with it. */
const CLOUD_CONNECTOR = (name: string, planNote: string) => ({
  reason: CLOUD_CONNECTOR_REASON(name, planNote),
  planNote,
});

/** The link Anthropic documents for opening Claude's "Add custom connector"
 * dialog with name and address already filled in
 * (claude.com/docs/connectors/building/directory-vs-custom, "Custom
 * connector install link"). It carries only what the user would paste by
 * hand — a display name and the public MCP address — and claude.ai shows
 * both for review before anything is added. */
const CLAUDE_CONNECTORS_URL = "https://claude.ai/customize/connectors";

export function claudeInstallLink(mcpUrl: string, profile: string): string {
  const name = profile === "default" ? "palaia" : `palaia-${profile}`;
  return (
    `${CLAUDE_CONNECTORS_URL}?modal=add-custom-connector` +
    `&connectorName=${encodeURIComponent(name)}` +
    `&connectorUrl=${encodeURIComponent(mcpUrl)}`
  );
}

/** The connector note: where a custom connector is added by hand (for Claude,
 * as Anthropic's help pages name it — support.claude.com articles 11176164
 * and 11175166, claude.com/docs/connectors/custom/add-unlisted; checked
 * 2026-11-29: `CLIENT_TEXTS.claudeByHand`), then the sign-in. The setup's
 * connect step names the same labels in each language
 * (`ConnectStep.messages.tsx`); test_install_skill_drift.py pins both. */
const OAUTH_CONNECT =
  (
    name: string,
    installLink?: (mcpUrl: string, profile: string) => string,
    byHand?: (texts: ClientTexts) => string,
  ) =>
  (issuer: string, profile: string, texts: ClientTexts = CLIENT_TEXTS) => {
    const url = mcpAddress(issuer, profile);
    return {
      url,
      note: texts.connectorNote(byHand ? byHand(texts) : texts.addCustomConnector(name)),
      ...(installLink ? { installLink: installLink(url, profile) } : {}),
    };
  };

const tokenOr = (token?: string): string => token ?? TOKEN_PLACEHOLDER;

/** The `Authorization` header value every HTTP client sends. */
const authHeader = (token?: string): string => `Bearer ${tokenOr(token)}`;

/** The shared "paste a prompt" text: the address, the header the hub
 * requires, and the one thing to do afterwards. */
const connectPrompt = (
  origin: string,
  profile: string,
  token?: string,
  texts: ClientTexts = CLIENT_TEXTS,
): string => texts.connectPrompt(`${origin}/mcp/${profile}`, `Authorization: ${authHeader(token)}`);

/** The public id Claude Code signs in with: its Client ID Metadata
 * Document, the same for every Claude Code install. */
export const CLAUDE_CODE_CLIENT_ID = "https://claude.ai/oauth/claude-code-client-metadata";

/**
 * Issue 703: the address an app that signs in adds palaia by — the public
 * sign-in address, ending in "/". Claude Code compares it with the address
 * palaia names for itself when the sign-in starts and accepts it only if
 * that one's path is a prefix of the one it was given. The slashed address
 * signed in with Claude Code 2.1.332 while palaia named `/mcp/<profile>/`
 * (the bare one was refused: "Protected resource … does not match expected
 * …"); since issue 705 palaia names `/mcp/<profile>` and serves both, a
 * prefix of the slashed address too (client-matrix-results.md §2.4).
 */
export function signInAddress(issuer: string, profile: string): string {
  return `${mcpAddress(issuer, profile)}/`;
}

/** Exact resource URL in the hub's protected-resource metadata. */
export function mcpAddress(origin: string, profile: string): string {
  return `${origin.replace(/\/$/, "")}/mcp/${profile}`;
}

/** `claude mcp add` for every folder (`--scope user`): without a scope it
 * lands in the one folder it ran in (issue 703). */
const claudeCodeAdd = (mcpUrl: string): string =>
  `claude mcp add --transport http --scope user palaia ${mcpUrl}`;

/**
 * Issue 703: Claude Code refuses `claude mcp add` for a name it already has
 * ("MCP server palaia already exists in … config"), so a new key never
 * arrived. The paste removes palaia first, from the user scope and from the
 * current folder's local one (an earlier unscoped add, which would hide the
 * user entry there), then adds it. A remove that finds nothing prints "No
 * MCP server named palaia …" and changes nothing. One command per line and
 * no `&&` between them, which not every shell reads the same way (checked in
 * bash only).
 */
const claudeCodeCommand = (add: string, ...after: string[]): string =>
  [
    "claude mcp remove --scope local palaia",
    "claude mcp remove --scope user palaia",
    add,
    ...after,
  ].join("\n");

/** Claude Code with an access key: its address ends in "/" like the
 * sign-in one (no redirect on the way), and `claude mcp get palaia` ends
 * the paste by connecting once — Claude Code says "Connected" in the
 * terminal, and palaia sees the key's first use at the same moment. */
const claudeCodeKeyCommand = (origin: string, profile: string, token?: string): string =>
  claudeCodeCommand(
    `${claudeCodeAdd(`${origin}/mcp/${profile}/`)} --header "Authorization: ${authHeader(token)}"`,
    "claude mcp get palaia",
  );

export const CLIENTS: ClientEntry[] = [
  {
    kind: "guided",
    id: "claude-code-cli",
    name: "Claude Code CLI",
    icon: SparkleIcon,
    estimate: CLIENT_TEXTS.onePaste,
    when: CLIENT_TEXTS.claudeCodeWhen,
    // The integrated terminal: code.claude.com/docs/en/desktop, "Terminal".
    // The integrated terminal of the desktop app's Code tab
    // (code.claude.com/docs/en/desktop, "Terminal"). The docs do not say
    // the app puts a `claude` command there, and install the terminal
    // version separately (code.claude.com/docs/en/setup), so the hint says
    // where to get it.
    terminalHint: CLIENT_TEXTS.claudeCodeTerminal,
    // A folder's own entry (local scope) wins over the one for every folder
    // (code.claude.com/docs/en/mcp, "Scope hierarchy and precedence"), and
    // the paste can only remove the entry of the folder it runs in.
    earlierSetupHint: CLIENT_TEXTS.claudeCodeEarlierFolder,
    // `--header` is how the CLI attaches the token
    // (client-matrix-results.md §2.1/§7.2). Issue 703: the same paste works
    // the first time, the second time, and after a new key — see
    // `claudeCodeCommand`.
    command: claudeCodeKeyCommand,
    prompt: (origin, profile, token, texts = CLIENT_TEXTS) =>
      texts.claudeCodeKeyPrompt(claudeCodeKeyCommand(origin, profile, token)),
    // Issue 703, checked against Claude Code 2.1.332: it signs in to palaia
    // with this public id (a Client ID Metadata Document, which palaia's
    // sign-in server accepts), from a browser window `claude mcp login`
    // opens (code.claude.com/docs/en/mcp, "Authenticate from the command
    // line"). Removing the server also deletes the sign-in Claude Code
    // stored for it, so a second paste signs in afresh.
    signIn: {
      clientId: CLAUDE_CODE_CLIENT_ID,
      command: (mcpUrl) => claudeCodeCommand(claudeCodeAdd(mcpUrl), "claude mcp login palaia"),
      prompt: (mcpUrl, texts = CLIENT_TEXTS) =>
        texts.claudeCodeSignInPrompt(claudeCodeCommand(claudeCodeAdd(mcpUrl))),
    },
    // Issue 494: Claude Code's channels push messages into a running
    // session through a local plugin (code.claude.com/docs/en/channels).
    telegramChannel: CLIENT_TEXTS.claudeCodeTelegram,
  },
  {
    kind: "guided",
    id: "codex",
    name: "Codex",
    icon: ToolsIcon,
    estimate: CLIENT_TEXTS.oneCommand,
    when: CLIENT_TEXTS.codexWhen,
    desktopSetup: {
      label: CLIENT_TEXTS.chatgptDesktopLabel,
      steps: CLIENT_TEXTS.codexDesktopSteps,
      clientId: "https://chatgpt.com/oauth/codex/client.json",
    },
    // Codex never takes the token itself — only the name of an environment
    // variable holding it (`codex mcp add <name> --url <url>
    // --bearer-token-env-var VAR`, client-matrix-results.md §3), so the
    // export comes first and has to be in place whenever Codex starts.
    terminalHint: CLIENT_TEXTS.codexTokenEnv,
    command: (origin, profile, token) =>
      `export ${CODEX_TOKEN_ENV}=${tokenOr(token)}\n` +
      `codex mcp add palaia --url ${origin}/mcp/${profile} --bearer-token-env-var ${CODEX_TOKEN_ENV}`,
    prompt: (_origin, _profile, _token, texts = CLIENT_TEXTS) => texts.writeCheck,
    // Static headers work when the desktop app was launched outside a shell.
    // The CLI command still supports an environment variable for the key.
    configFile: (origin, profile, token) => ({
      filename: "palaia-codex-mcp.toml",
      mimeType: "text/plain",
      content:
        `[mcp_servers.palaia]\n` +
        `url = "${origin}/mcp/${profile}"\n` +
        `http_headers = { Authorization = ${JSON.stringify(authHeader(token))} }\n`,
    }),
  },
  {
    kind: "download",
    id: "claude-desktop",
    // Issue 385: this is the Claude Desktop app (the MCPB bundle target),
    // not Claude Code — the name, the token name and the docs page agree.
    name: "Claude Desktop",
    icon: ExplorerIcon,
    subtitle: CLIENT_TEXTS.claudeDesktopSubtitle,
    when: CLIENT_TEXTS.claudeDesktopWhen,
    whenCloudReady: CLIENT_TEXTS.claudeDesktopWhenCloud,
    downloadUrl: (origin, profile) =>
      `${origin}/api/connect/mcpb?profile=${encodeURIComponent(profile)}&client_name=${encodeURIComponent(
        "Claude Desktop",
      )}`,
  },
  {
    kind: "notYet",
    id: "claude-ai",
    // issue 565: the Claude app (Mac, Windows, phones) and claude.ai share
    // custom connectors, so one cloud entry covers all of them.
    name: "Claude",
    icon: LinkIcon,
    subtitle: CLIENT_TEXTS.claudeSubtitle,
    when: CLIENT_TEXTS.claudeWhen,
    ...CLOUD_CONNECTOR("Claude", CLIENT_TEXTS.claudePlanNote),
    signInHosts: ["claude.ai", "claude.com"],
    oauthConnect: OAUTH_CONNECT("Claude", claudeInstallLink, (texts) => texts.claudeByHand),
  },
  {
    kind: "notYet",
    id: "chatgpt",
    name: "ChatGPT",
    icon: LinkIcon,
    subtitle: CLIENT_TEXTS.chatgptSubtitle,
    when: CLIENT_TEXTS.chatgptWhen,
    ...CLOUD_CONNECTOR("ChatGPT", CLIENT_TEXTS.chatgptPlanNote),
    signInHosts: ["chatgpt.com", "openai.com"],
    oauthConnect: OAUTH_CONNECT("ChatGPT"),
  },
  {
    kind: "guided",
    id: "gemini-cli",
    name: "Antigravity / Gemini CLI",
    icon: ClientsIcon,
    estimate: CLIENT_TEXTS.oneCommand,
    when: CLIENT_TEXTS.geminiWhen,
    // `mcpServers.*.headers` is Gemini CLI's documented way to attach a
    // header to an `httpUrl` server (client-matrix-results.md §3 confirmed
    // the `httpUrl` shape against geminicli.com/docs/tools/mcp-server).
    command: (origin, profile, token) =>
      `# add to ~/.gemini/settings.json under "mcpServers"\n` +
      `{"palaia": {"httpUrl": "${origin}/mcp/${profile}", ` +
      `"headers": {"Authorization": "${authHeader(token)}"}}}`,
    snippetWhere: CLIENT_TEXTS.geminiSnippetWhere,
    prompt: connectPrompt,
    // A real, complete ~/.gemini/settings.json — not just the snippet to
    // merge in, since a settings.json with only this key is itself valid.
    configFile: (origin, profile, token) => ({
      filename: "palaia-gemini-settings.json",
      target: "~/.gemini/settings.json",
      mimeType: "application/json",
      content: `${JSON.stringify(
        {
          mcpServers: {
            palaia: {
              httpUrl: `${origin}/mcp/${profile}`,
              headers: { Authorization: authHeader(token) },
            },
          },
        },
        null,
        2,
      )}\n`,
    }),
  },
  {
    kind: "notYet",
    id: "grok",
    name: "Grok",
    icon: ClientsIcon,
    subtitle: CLIENT_TEXTS.grokSubtitle,
    when: CLIENT_TEXTS.grokWhen,
    ...CLOUD_CONNECTOR("Grok", CLIENT_TEXTS.grokPlanNote),
    signInHosts: ["grok.com", "x.ai"],
    oauthConnect: OAUTH_CONNECT("Grok"),
  },
  {
    kind: "guided",
    id: "lm-studio",
    name: "LM Studio",
    icon: ToolsIcon,
    estimate: CLIENT_TEXTS.oneCommand,
    when: CLIENT_TEXTS.lmStudioWhen,
    // mcp.json's per-server `headers` object (lmstudio.ai/docs/app/mcp —
    // the same page client-matrix-results.md §3 corrected the shape against).
    command: (origin, profile, token) =>
      `# LM Studio → Program → mcp.json\n` +
      `{"mcpServers": {"palaia": {"type": "streamable-http", "url": "${origin}/mcp/${profile}", ` +
      `"headers": {"Authorization": "${authHeader(token)}"}}}}`,
    snippetWhere: CLIENT_TEXTS.lmStudioSnippetWhere,
    prompt: connectPrompt,
    configFile: (origin, profile, token) => ({
      filename: "palaia-lmstudio-mcp.json",
      target: "mcp.json",
      mimeType: "application/json",
      content: `${JSON.stringify(
        {
          mcpServers: {
            palaia: {
              type: "streamable-http",
              url: `${origin}/mcp/${profile}`,
              headers: { Authorization: authHeader(token) },
            },
          },
        },
        null,
        2,
      )}\n`,
    }),
  },
  {
    kind: "guided",
    id: "generic",
    name: CLIENT_TEXTS.anyOtherApp,
    icon: ExplorerIcon,
    estimate: CLIENT_TEXTS.aFewMinutes,
    when: CLIENT_TEXTS.genericWhen,
    // No vendor syntax to follow here: the address, and the one header
    // every request to it must carry.
    snippetWhere: CLIENT_TEXTS.genericSnippetWhere,
    command: (origin, profile, token) =>
      `${origin}/mcp/${profile}\nAuthorization: ${authHeader(token)}`,
    prompt: connectPrompt,
  },
];

export function guidedClients(): GuidedClient[] {
  return CLIENTS.filter((c): c is GuidedClient => c.kind === "guided");
}

/** issue 565: what the setup wizard offers, by the owner's goal. Cloud
 * connectors lead for the cloud goal; for a private hub they stay visible,
 * marked as needing cloud access, so choosing Claude never silently turns
 * into a different app. */
export function wizardClients(): {
  cloud: NotYetClient[];
  local: (GuidedClient | DownloadClient)[];
} {
  const cloud = CLIENTS.filter(
    (c): c is NotYetClient => c.kind === "notYet" && c.id !== "grok",
  );
  const local = CLIENTS.filter(
    (c): c is GuidedClient | DownloadClient =>
      c.kind === "guided" || c.kind === "download",
  );
  // The extension first for a private hub: it is the Claude app's way in there.
  local.sort(
    (a, b) => Number(b.kind === "download") - Number(a.kind === "download"),
  );
  return { cloud, local };
}
