import { describe, expect, it } from "vitest";

import {
  CLAUDE_CODE_CLIENT_ID,
  CLIENTS,
  CODEX_TOKEN_ENV,
  claudeInstallLink,
  desktopSignInIssuer,
  mcpAddress,
  requestSinceSignIn,
  signInAddress,
  TOKEN_PLACEHOLDER,
  guidedClients,
  wizardClients,
} from "./clients";
import type { SetupStatus, SignedInApp } from "./api/client";
import { clientMessages } from "./clients.messages";

describe("client integration catalog", () => {
  it("has one entry per MASTERPLAN §6 client", () => {
    const names = CLIENTS.map((c) => c.name);
    expect(names).toEqual([
      "Claude Code CLI",
      "Codex",
      "Claude Desktop",
      "Claude",
      "ChatGPT",
      "Antigravity / Gemini CLI",
      "Grok",
      "LM Studio",
      "Any other AI app",
    ]);
  });

  it("splits into guided, download, and not-yet clients, never leaving a kind unhandled", () => {
    for (const client of CLIENTS) {
      expect(["guided", "download", "notYet"]).toContain(client.kind);
    }
    expect(guidedClients().length).toBeGreaterThan(0);
    expect(guidedClients().every((c) => c.kind === "guided")).toBe(true);
  });

  it("guided clients target the selected origin and profile in their setup instructions", () => {
    for (const client of guidedClients()) {
      const command = client.command("https://palaia.ts.net", "coding");
      const prompt = client.prompt("https://palaia.ts.net", "coding");
      expect(command).toContain("https://palaia.ts.net/mcp/coding");
      if (!client.desktopSetup) expect(prompt).toContain("https://palaia.ts.net/mcp/coding");
    }
  });

  // Issue 318: every mounted profile refuses a tokenless call, so every
  // snippet must carry the token — in the mechanism each client really
  // uses (v3/docs/client-matrix-results.md §2.1, §3, §7.2).
  describe("guided snippets carry the token (issue 318)", () => {
    const origin = "https://palaia.ts.net";
    const profile = "coding";
    const token = "plt_test_secret";
    const url = `${origin}/mcp/${profile}`;
    const guided = (id: string) => {
      const client = CLIENTS.find((c) => c.id === id);
      if (client?.kind !== "guided")
        throw new Error(`expected ${id} to be guided`);
      return client;
    };

    // Issue 703, every line checked against Claude Code 2.1.332: `remove`
    // without a match prints "No MCP server named …" and changes nothing;
    // `add` for a name that exists fails ("already exists in … config"), so
    // the removes come first; `--scope user` reaches every folder; and
    // `mcp get` connects once, which is the key's first use.
    it("Claude Code CLI: removes palaia first, adds it for every folder with --header, then connects", () => {
      expect(guided("claude-code-cli").command(origin, profile, token)).toBe(
        [
          "claude mcp remove --scope local palaia",
          "claude mcp remove --scope user palaia",
          `claude mcp add --transport http --scope user palaia ${url}/ --header "Authorization: Bearer ${token}"`,
          "claude mcp get palaia",
        ].join("\n"),
      );
    });

    it("Claude Code CLI's prompt asks for exactly that command", () => {
      const claude = guided("claude-code-cli");
      for (const texts of [undefined, clientMessages.byLocale.de]) {
        expect(claude.prompt(origin, profile, token, texts)).toContain(
          claude.command(origin, profile, token),
        );
      }
    });

    it("Codex CLI uses the shell environment while desktop settings supply the header directly", () => {
      const codex = guided("codex");
      const command = codex.command(origin, profile, token);
      expect(command).toContain(`export ${CODEX_TOKEN_ENV}=${token}`);
      expect(command).toContain(
        `codex mcp add palaia --url ${url} --bearer-token-env-var ${CODEX_TOKEN_ENV}`,
      );
      const file = codex.configFile?.(origin, profile, token);
      expect(file?.content).toContain(
        `http_headers = { Authorization = "Bearer ${token}" }`,
      );
      expect(file?.content).not.toContain(CODEX_TOKEN_ENV);
      expect(codex.prompt(origin, profile, token)).not.toContain(token);
    });

    it("Gemini CLI and LM Studio carry it in their config's headers object", () => {
      for (const id of ["gemini-cli", "lm-studio"]) {
        const client = guided(id);
        const parsed = JSON.parse(
          client.configFile?.(origin, profile, token)?.content ?? "{}",
        );
        expect(parsed.mcpServers.palaia.headers, id).toEqual({
          Authorization: `Bearer ${token}`,
        });
        // The text to copy is that object's entry: pasted inside
        // `mcpServers`, as told, the file is valid JSON (issue 1394).
        expect(
          JSON.parse(`{"mcpServers": {${client.command(origin, profile, token)}}}`),
          id,
        ).toEqual(parsed);
      }
    });

    it("the generic entry and prompts that configure a connection name the header outright", () => {
      expect(guided("generic").command(origin, profile, token)).toBe(
        `${url}\nAuthorization: Bearer ${token}`,
      );
      for (const client of guidedClients().filter((entry) => !entry.desktopSetup)) {
        expect(client.prompt(origin, profile, token), client.id).toContain(
          `"Authorization: Bearer ${token}"`,
        );
      }
    });

    it("renders the placeholder, never a tokenless snippet, when no token is known", () => {
      for (const client of guidedClients()) {
        for (const text of [
          client.command(origin, profile),
          ...(client.desktopSetup ? [] : [client.prompt(origin, profile)]),
          client.configFile?.(origin, profile)?.content ?? TOKEN_PLACEHOLDER,
        ]) {
          expect(text, client.id).toContain(TOKEN_PLACEHOLDER);
        }
        // ...and the real token replaces the placeholder in place of it.
        expect(client.command(origin, profile, token), client.id).not.toContain(
          TOKEN_PLACEHOLDER,
        );
        expect(client.prompt(origin, profile, token), client.id).not.toContain(
          TOKEN_PLACEHOLDER,
        );
      }
    });
  });

  // Issue 703: Claude Code signs in with the owner's palaia account instead
  // of a key, through the public sign-in address.
  describe("signing in instead of an access key (issue 703)", () => {
    const claude = CLIENTS.find((c) => c.id === "claude-code-cli");
    if (claude?.kind !== "guided" || !claude.signIn) throw new Error("expected Claude Code to sign in");
    const signIn = claude.signIn;

    it("adds palaia by the sign-in address, ending in a slash", () => {
      // Claude Code refuses to sign in when its address is shorter than the
      // one palaia names for itself (`/mcp/<profile>/`).
      expect(signInAddress("https://hub.example.com", "default")).toBe(
        "https://hub.example.com/mcp/default/",
      );
      expect(signInAddress("https://hub.example.com/", "work")).toBe(
        "https://hub.example.com/mcp/work/",
      );
    });

    it("removes palaia first, adds it for every folder without a key, then signs in", () => {
      const url = signInAddress("https://hub.example.com", "default");
      expect(signIn.command(url)).toBe(
        [
          "claude mcp remove --scope local palaia",
          "claude mcp remove --scope user palaia",
          `claude mcp add --transport http --scope user palaia ${url}`,
          "claude mcp login palaia",
        ].join("\n"),
      );
      expect(signIn.command(url)).not.toMatch(/Authorization|header/i);
    });

    it("its prompt carries the same address and no key, in the language it is given", () => {
      const url = signInAddress("https://hub.example.com", "default");
      const english = signIn.prompt(url);
      const german = signIn.prompt(url, clientMessages.byLocale.de);
      for (const prompt of [english, german]) {
        expect(prompt).toContain(`claude mcp add --transport http --scope user palaia ${url}`);
        expect(prompt).toContain("/mcp");
        expect(prompt).not.toMatch(/Authorization|Bearer/);
      }
      expect(german).not.toBe(english);
    });

    it("is recognised by Claude Code's public sign-in id", () => {
      expect(signIn.clientId).toBe(CLAUDE_CODE_CLIENT_ID);
      expect(CLAUDE_CODE_CLIENT_ID).toBe("https://claude.ai/oauth/claude-code-client-metadata");
    });

    it("no other app claims to sign in", () => {
      expect(guidedClients().filter((c) => c.signIn).map((c) => c.id)).toEqual(["claude-code-cli"]);
    });
  });

  it("not-yet clients give a mode-aware, truthful reason — never a bare 'unavailable'", () => {
    const claudeAi = CLIENTS.find((c) => c.id === "claude-ai");
    expect(claudeAi?.kind).toBe("notYet");
    if (claudeAi?.kind !== "notYet") throw new Error("expected notYet");

    // issues 565/571: the reason names what is missing in the owner's words
    // (cloud access, sign-in) and where to fix it, never a mode name alone.
    const lockedReason = claudeAi.reason("locked");
    expect(lockedReason).toMatch(/needs cloud access/i);
    expect(lockedReason).toMatch(/dashboard stays on your private network/i);

    const cloudReason = claudeAi.reason("cloud");
    expect(cloudReason).toMatch(/sign-in has to be on/i);
    expect(cloudReason).not.toMatch(/phase 2/i);
    expect(cloudReason).not.toBe(lockedReason);
  });

  it("cloud connectors carry an oauthConnect fallback for once sign-in is on", () => {
    for (const id of ["claude-ai", "chatgpt", "grok"]) {
      const client = CLIENTS.find((c) => c.id === id);
      if (client?.kind !== "notYet")
        throw new Error(`expected ${id} to be notYet`);
      const connect = client.oauthConnect?.(
        "https://hub.example.com",
        "default",
      );
      expect(connect?.url).toBe("https://hub.example.com/mcp/default");
      expect(connect?.note).toMatch(
        new RegExp(client.name.replace(".", "\\."), "i"),
      );
    }
  });

  it("builds Anthropic's documented install link from the public MCP address only", () => {
    // Format: claude.com/docs/connectors/building/directory-vs-custom,
    // "Custom connector install link" (checked 2026-11-26).
    expect(
      claudeInstallLink("https://hub.example.com/mcp/default", "default"),
    ).toBe(
      "https://claude.ai/customize/connectors?modal=add-custom-connector" +
        "&connectorName=palaia" +
        "&connectorUrl=https%3A%2F%2Fhub.example.com%2Fmcp%2Fdefault",
    );
  });

  it("percent-encodes the name and the address, so nothing leaks into other parameters", () => {
    const link = claudeInstallLink(
      "https://hub.example.com:8443/mcp/a b&x=1?y#z",
      "a b&x=1",
    );
    const params = new URL(link).searchParams;
    expect([...params.keys()]).toEqual([
      "modal",
      "connectorName",
      "connectorUrl",
    ]);
    expect(params.get("modal")).toBe("add-custom-connector");
    expect(params.get("connectorName")).toBe("palaia-a b&x=1");
    expect(params.get("connectorUrl")).toBe(
      "https://hub.example.com:8443/mcp/a b&x=1?y#z",
    );
    expect(link).not.toMatch(/[ #]/);
  });

  it("only the Claude cloud connector offers the install link, built from its issuer", () => {
    for (const client of CLIENTS) {
      if (client.kind !== "notYet") continue;
      const connect = client.oauthConnect?.("https://hub.example.com/", "work");
      if (client.id === "claude-ai") {
        expect(connect?.installLink).toBe(
          claudeInstallLink("https://hub.example.com/mcp/work", "work"),
        );
      } else {
        expect(connect?.installLink).toBeUndefined();
      }
    }
  });

  it("Claude Desktop is a real one-click download, naming a real per-profile URL", () => {
    const desktop = CLIENTS.find((c) => c.id === "claude-desktop");
    if (desktop?.kind !== "download") throw new Error("expected download");
    const url = desktop.downloadUrl("https://hub.example.com", "coding");
    expect(url).toContain("https://hub.example.com/api/connect/mcpb");
    expect(url).toContain("profile=coding");
  });

  it("Codex, Gemini CLI and LM Studio each offer a real, parseable config file", () => {
    const origin = "https://hub.example.com";
    const profile = "coding";

    const codex = CLIENTS.find((c) => c.id === "codex");
    if (codex?.kind !== "guided") throw new Error("expected guided");
    const codexFile = codex.configFile?.(origin, profile);
    expect(codexFile?.filename).toMatch(/\.toml$/);
    expect(codexFile?.content).toContain("[mcp_servers.palaia]");
    expect(codexFile?.content).toContain(`${origin}/mcp/${profile}`);

    const gemini = CLIENTS.find((c) => c.id === "gemini-cli");
    if (gemini?.kind !== "guided") throw new Error("expected guided");
    const geminiFile = gemini.configFile?.(origin, profile);
    expect(geminiFile?.filename).toMatch(/\.json$/);
    const geminiParsed = JSON.parse(geminiFile?.content ?? "{}");
    expect(geminiParsed.mcpServers.palaia.httpUrl).toBe(
      `${origin}/mcp/${profile}`,
    );

    const lmStudio = CLIENTS.find((c) => c.id === "lm-studio");
    if (lmStudio?.kind !== "guided") throw new Error("expected guided");
    const lmStudioFile = lmStudio.configFile?.(origin, profile);
    expect(lmStudioFile?.filename).toMatch(/\.json$/);
    const lmStudioParsed = JSON.parse(lmStudioFile?.content ?? "{}");
    expect(lmStudioParsed.mcpServers.palaia).toEqual({
      type: "streamable-http",
      url: `${origin}/mcp/${profile}`,
      headers: { Authorization: `Bearer ${TOKEN_PLACEHOLDER}` },
    });
  });

  it("no user-facing catalog string uses protocol jargon (system.md §3 rule 0)", () => {
    const BANNED = [
      /\boidc\b/i,
      /\boauth\b/i,
      /\bjwt\b/i,
      /\bpkce\b/i,
      /\bcimd\b/i,
      /\bdcr\b/i,
      /\bmcpb\b/i,
      /\bstdio\b/i,
      /\bbearer\b/i,
    ];
    // A command or prompt is not a label (system.md §3 rule 0 governs
    // labels, headings, buttons, badges, status lines and option names):
    // it is the technical text itself, shown inside a code block, and the
    // header the hub requires is literally `Authorization: Bearer …`
    // (issue 318) — the one place the word has to appear verbatim.
    const BANNED_IN_SNIPPETS = BANNED.filter(
      (pattern) => pattern.source !== "\\bbearer\\b",
    );
    const origin = "https://hub.example.com";
    const profile = "default";
    for (const client of CLIENTS) {
      const strings: string[] = [client.name];
      const snippets: string[] = [];
      if (client.kind === "guided") {
        strings.push(client.estimate);
        if (client.terminalHint) strings.push(client.terminalHint);
        if (client.earlierSetupHint) strings.push(client.earlierSetupHint);
        snippets.push(
          client.command(origin, profile),
          client.prompt(origin, profile),
        );
        if (client.signIn) {
          const url = signInAddress(origin, profile);
          snippets.push(client.signIn.command(url), client.signIn.prompt(url));
        }
      } else if (client.kind === "download") {
        strings.push(client.subtitle);
      } else {
        strings.push(
          client.subtitle,
          client.reason("cloud"),
          client.reason("locked"),
        );
      }
      for (const text of strings) {
        for (const pattern of BANNED) {
          expect(
            text,
            `jargon ${pattern} in ${client.id}: ${text}`,
          ).not.toMatch(pattern);
        }
      }
      for (const text of snippets) {
        for (const pattern of BANNED_IN_SNIPPETS) {
          expect(
            text,
            `jargon ${pattern} in ${client.id}: ${text}`,
          ).not.toMatch(pattern);
        }
      }
    }
  });
});

describe("Claude Desktop naming (issue 385)", () => {
  it("is called Claude Desktop everywhere the entry speaks — name and token name alike", () => {
    const desktop = CLIENTS.find((c) => c.id === "claude-desktop");
    if (desktop?.kind !== "download") throw new Error("expected download");
    expect(desktop.name).toBe("Claude Desktop");
    expect(desktop.downloadUrl("", "default")).toContain(
      `client_name=${encodeURIComponent("Claude Desktop")}`,
    );
    expect(CLIENTS.filter((c) => c.name.includes("Claude Code"))).toHaveLength(
      1,
    );
  });
});

describe("wizardClients (issue 565)", () => {
  it("offers the Claude app and ChatGPT as cloud connectors and the extension first locally", () => {
    const { cloud, local } = wizardClients();
    expect(cloud.map((c) => c.id)).toEqual(["claude-ai", "chatgpt"]);
    expect(local[0]?.id).toBe("claude-desktop");
    expect(local.map((c) => c.id)).toContain("claude-code-cli");
  });
});

describe("ChatGPT desktop sign-in (issues 1110, 1111)", () => {
  const setup = (over: Partial<SetupStatus>) =>
    ({ sign_in_active: true, owner_configured: true, issuer: "https://hub.example.ts.net", ...over }) as SetupStatus;

  it("offers browser sign-in only on an active HTTPS sign-in with an owner, private or public", () => {
    expect(desktopSignInIssuer(setup({}))).toBe("https://hub.example.ts.net");
    expect(desktopSignInIssuer(setup({ issuer: "http://palaia.local:8420" }))).toBeNull();
    expect(desktopSignInIssuer(setup({ sign_in_active: false }))).toBeNull();
    expect(desktopSignInIssuer(setup({ owner_configured: false }))).toBeNull();
    expect(desktopSignInIssuer(setup({ issuer: null }))).toBeNull();
  });

  it("uses the exact resource address, without the slash Claude Code needs", () => {
    expect(mcpAddress("https://hub.example.com/", "work")).toBe("https://hub.example.com/mcp/work");
    expect(signInAddress("https://hub.example.com/", "work")).toBe("https://hub.example.com/mcp/work/");
  });

  it("counts only a request made after the newest sign-in", () => {
    const entry = (last: string | null): SignedInApp =>
      ({
        client_id: "https://chatgpt.com/oauth/codex/client.json",
        client_name: "Codex",
        profile: "default",
        signed_in_at: "2026-12-21T10:00:00Z",
        last_used_at: last,
      }) as SignedInApp;
    expect(requestSinceSignIn(entry(null))).toBeNull();
    expect(requestSinceSignIn(entry("2026-12-21T09:59:59Z"))).toBeNull();
    expect(requestSinceSignIn(entry("2026-12-21T10:00:05Z"))).toBe("2026-12-21T10:00:05Z");
  });

  it("registers ChatGPT desktop with OpenAI's published Codex client identity", () => {
    const codex = CLIENTS.find((c) => c.id === "codex");
    expect(codex?.kind === "guided" && codex.desktopSetup?.clientId).toBe(
      "https://chatgpt.com/oauth/codex/client.json",
    );
  });
});
