/**
 * The API client's half of the admin session gate (SPEC-401).
 *
 * Two obligations, both invisible in a screenshot and both load-bearing:
 * every state-changing call carries the double-submit token the hub
 * requires, and a session that has expired mid-use costs exactly one
 * redirect to the sign-in page.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, resetSignInRedirect } from "./client";

const CSRF_HEADER = "X-Palaia-CSRF";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as Response;
}

function headersOf(call: unknown[]): Record<string, string> {
  const init = call[1] as RequestInit;
  return (init.headers ?? {}) as Record<string, string>;
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  document.cookie = "palaia_oauth_csrf=token-from-the-cookie";
  fetchMock = vi.fn(async () => jsonResponse({ ok: true }));
  vi.stubGlobal("fetch", fetchMock);
  resetSignInRedirect();
});

afterEach(() => {
  document.cookie = "palaia_oauth_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the double-submit token", () => {
  it("travels with every state-changing call", async () => {
    await api.createVault({ key: "work" });
    await api.updateAutomation("a1", { name: "renamed" });
    await api.setHookEnabled("h1", false);
    await api.revokeToken("t1");
    await api.uninstallAddon("u1", 1);
    await api.deleteGatewayProfile("default");

    expect(fetchMock).toHaveBeenCalledTimes(6);
    for (const call of fetchMock.mock.calls) {
      const init = call[1] as RequestInit;
      expect(["POST", "PUT", "PATCH", "DELETE"]).toContain(init.method);
      expect(headersOf(call)[CSRF_HEADER]).toBe("token-from-the-cookie");
    }
  });

  it("is sent twice when the browser has one from http and one from https", async () => {
    document.cookie = "palaia_http_csrf=token-over-http";
    await api.createVault({ key: "work" });
    document.cookie = "palaia_http_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";

    expect(headersOf(fetchMock.mock.calls[0]!)[CSRF_HEADER]).toBe(
      "token-over-http,token-from-the-cookie",
    );
  });

  it("is left off reads, which the hub does not ask for it on", async () => {
    await api.listVaults();
    await api.health();

    for (const call of fetchMock.mock.calls) {
      expect(headersOf(call)[CSRF_HEADER]).toBeUndefined();
    }
  });

  it("is simply absent when the browser has no token yet", async () => {
    document.cookie =
      "palaia_oauth_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";

    await api.createVault({ key: "work" });

    expect(headersOf(fetchMock.mock.calls[0])[CSRF_HEADER]).toBeUndefined();
  });
});

describe("the page's language (issue 718)", () => {
  it("goes with every call, so the hub's texts match the page", async () => {
    vi.spyOn(navigator, "languages", "get").mockReturnValue(["fr-CH", "de"]);
    await api.listVaults();
    await api.createVault({ key: "work" });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    for (const call of fetchMock.mock.calls) {
      expect(headersOf(call)["Accept-Language"]).toBe("fr");
    }
  });
});

describe("a session that expired mid-use", () => {
  it("sends the browser to the sign-in page the hub names, once", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", {
      pathname: "/explorer",
      search: "?vault=work",
      assign,
    });
    fetchMock.mockResolvedValue(
      jsonResponse(
        { detail: "Please sign in to continue.", sign_in_url: "/oauth/login" },
        401,
      ),
    );

    await expect(api.listVaults()).rejects.toBeInstanceOf(ApiError);
    await expect(api.listNotes("work")).rejects.toBeInstanceOf(ApiError);

    expect(assign).toHaveBeenCalledTimes(1);
    expect(assign).toHaveBeenCalledWith(
      "/oauth/login?next=%2Fexplorer%3Fvault%3Dwork",
    );
  });

  it("bounces the shell to sign-in even when only the session probe fails", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { pathname: "/", search: "", assign });
    fetchMock.mockResolvedValue(
      jsonResponse(
        { detail: "Please sign in.", sign_in_url: "/oauth/login" },
        401,
      ),
    );

    // A hub with the gate off answers 200 here, so a 401 means exactly
    // "this hub wants a session and this browser has none".
    await expect(api.session()).rejects.toBeInstanceOf(ApiError);

    expect(assign).toHaveBeenCalledWith("/oauth/login?next=%2F");
  });

  it("leaves a refused request alone when the hub names no sign-in page", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { pathname: "/", search: "", assign });
    fetchMock.mockResolvedValue(jsonResponse({ detail: "nope" }, 401));

    await expect(api.listVaults()).rejects.toBeInstanceOf(ApiError);

    expect(assign).not.toHaveBeenCalled();
  });
});

describe("signing out", () => {
  it("posts to the sign-in flow's own endpoint", async () => {
    await api.signOut();

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/oauth/logout");
    expect(init.method).toBe("POST");
  });

  it("carries the double-submit token (SPEC-502)", async () => {
    await api.signOut();

    expect(headersOf(fetchMock.mock.calls[0])[CSRF_HEADER]).toBe(
      "token-from-the-cookie",
    );
  });

  it("omits the header when there is no cookie to echo", async () => {
    document.cookie =
      "palaia_oauth_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";

    await api.signOut();

    expect(headersOf(fetchMock.mock.calls[0])[CSRF_HEADER]).toBeUndefined();
  });
});

describe("request coalescing and cancellation (issue 384)", () => {
  it("answers simultaneous /api/info callers with one request, and fetches afresh afterwards", async () => {
    fetchMock.mockImplementation(async () =>
      jsonResponse({ version: "3.0.0-rc1" }),
    );

    const [first, second] = await Promise.all([api.info(), api.info()]);

    expect(first).toEqual(second);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await api.info();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("hands a caller's AbortSignal to fetch so a stale search can be cancelled", async () => {
    fetchMock.mockImplementation(async () => jsonResponse([]));
    const controller = new AbortController();

    await api.search("work", "abc", controller.signal);

    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(init.signal).toBe(controller.signal);
  });
});

describe("path parameters are encoded (issue 399)", () => {
  it("keeps a permalink's slashes but encodes the characters that would rewrite the request", async () => {
    fetchMock.mockImplementation(async () => jsonResponse({}));

    await api.readNote("my vault", "notes/what?#really");
    await api.revokeToken("tok/1");

    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls[0]).toBe("/api/vaults/my%20vault/notes/notes/what%3F%23really");
    expect(urls[1]).toBe("/api/auth/tokens/tok%2F1");
  });
});

describe("the import upload (issue 739, 782)", () => {
  it("sends a chunk as the file's bytes, at its offset, with the token", async () => {
    const chunk = new Blob(["PK"]);
    fetchMock.mockImplementation(async () => jsonResponse({ id: "j1", upload_received: 2 }));

    await api.uploadImportChunk("j1", 0, chunk);

    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("/api/import/jobs/j1/upload?offset=0");
    expect(init.method).toBe("PUT");
    expect(init.body).toBe(chunk);
    expect(headersOf(fetchMock.mock.calls[0]!)["Content-Type"]).toBe("application/octet-stream");
    expect(headersOf(fetchMock.mock.calls[0]!)[CSRF_HEADER]).toBe("token-from-the-cookie");
  });

  it("starts the preview and the import as JSON writes, naming a picked source", async () => {
    fetchMock.mockImplementation(async () => jsonResponse({ id: "j1" }));

    await api.previewImportJob("j1", { source: "notion" });
    await api.startImportJob("j1");

    const [previewUrl, preview] = fetchMock.mock.calls[0]! as [string, RequestInit];
    const [startUrl, start] = fetchMock.mock.calls[1]! as [string, RequestInit];
    expect(previewUrl).toBe("/api/import/jobs/j1/preview?source=notion");
    expect(startUrl).toBe("/api/import/jobs/j1/start");
    for (const init of [preview, start]) {
      expect(init.method).toBe("POST");
      expect(init.body).toBe("{}");
    }
  });

  it("refuses like every other call", async () => {
    fetchMock.mockImplementation(async () => jsonResponse({ detail: "no room" }, 507));

    await expect(
      api.createImportJob("work", { source: "auto", filename: "a.zip", size: 3 }),
    ).rejects.toBeInstanceOf(ApiError);
  });
});
