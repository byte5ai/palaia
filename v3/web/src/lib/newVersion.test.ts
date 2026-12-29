import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { __version__ } from "../version";
import { api, type InfoResponse } from "./api/client";
import type { ConnectionState } from "./events";
import { useOtherHubVersion, useReloadOnNavigation } from "./newVersion";

const running = (version: string) => ({ version }) as InfoResponse;

afterEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("useOtherHubVersion", () => {
  it("notices the new version when the connection comes back after an update", async () => {
    const info = vi.spyOn(api, "info").mockResolvedValue(running(__version__));
    const { result, rerender } = renderHook(
      ({ connection }: { connection: ConnectionState }) => useOtherHubVersion(connection),
      { initialProps: { connection: "open" as ConnectionState } },
    );
    await waitFor(() => expect(info).toHaveBeenCalledTimes(1));
    expect(result.current).toBeNull();

    rerender({ connection: "reconnecting" });
    info.mockResolvedValue(running("9.0.0"));
    rerender({ connection: "open" });
    await waitFor(() => expect(result.current).toBe("9.0.0"));
  });
});

describe("useReloadOnNavigation", () => {
  const mount = (other: string | null, reload: () => void) =>
    renderHook(
      ({ path, version }: { path: string; version: string | null }) =>
        useReloadOnNavigation(version, path, reload),
      { initialProps: { path: "/a", version: other } },
    );

  it("loads the new dashboard with the next change of page, never under the open one", () => {
    const reload = vi.fn();
    const { rerender } = mount(null, reload);
    rerender({ path: "/a", version: "9.0.0" });
    expect(reload).not.toHaveBeenCalled();
    rerender({ path: "/b", version: "9.0.0" });
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads once per version, also when the old dashboard comes back", () => {
    const reload = vi.fn();
    mount("9.0.0", reload).rerender({ path: "/b", version: "9.0.0" });
    mount("9.0.0", reload).rerender({ path: "/b", version: "9.0.0" });
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("leaves navigation alone while the versions match", () => {
    const reload = vi.fn();
    mount(null, reload).rerender({ path: "/b", version: null });
    expect(reload).not.toHaveBeenCalled();
  });
});
