import { render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, matchRoutes, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../components/Toast";
import { api } from "../lib/api/client";
import { ThemeProvider } from "../lib/theme";
import { REDIRECTS, routes } from "./index";

afterEach(() => {
  vi.restoreAllMocks();
});

function mountAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <ThemeProvider>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </ThemeProvider>,
  );
  return router;
}

describe("old dashboard addresses (issue 570)", () => {
  it.each(Object.entries(REDIRECTS))("%s lands on %s", async (from, to) => {
    vi.spyOn(api, "info").mockRejectedValue(new Error("no hub"));
    const router = mountAt(from);
    await waitFor(() => expect(router.state.location.pathname).toBe(to));
  });

  it("keeps the query string, so the MCP apps' install links still work", async () => {
    vi.spyOn(api, "info").mockRejectedValue(new Error("no hub"));
    const router = mountAt("/marketplace?install=palaia.fetch");
    await waitFor(() => expect(router.state.location.pathname).toBe("/add-ons"));
    expect(router.state.location.search).toBe("?install=palaia.fetch");
  });

  it("every new address renders a page inside the shell, not the not-found page", async () => {
    vi.spyOn(api, "info").mockRejectedValue(new Error("no hub"));
    for (const to of new Set(Object.values(REDIRECTS))) {
      document.body.innerHTML = "";
      mountAt(to);
      await waitFor(() =>
        expect(screen.getByRole("navigation", { name: "Primary" })).toBeInTheDocument(),
      );
      expect(screen.queryByText(/that page doesn't exist/i)).not.toBeInTheDocument();
    }
  });
});

/** Every fixed address a link in the dashboard's source leads to. */
const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../**/*.test.*"], {
  eager: true,
  import: "default",
  query: "?raw",
});

describe("links inside the dashboard (issue 1368)", () => {
  it("lead to a page that exists", () => {
    const links = Object.entries(sources).flatMap(([file, source]) =>
      [...source.matchAll(/\bto(?:=|: ?)\{?["`](\/[^"`$]*)["`]/g)].map((match) => ({ file, to: match[1]! })),
    );
    expect(links.length).toBeGreaterThan(50);
    const dead = links.filter(({ to }) => {
      const matches = matchRoutes(routes, to);
      return !matches || matches.at(-1)!.route.path === "*";
    });
    expect(dead).toEqual([]);
  });
});
