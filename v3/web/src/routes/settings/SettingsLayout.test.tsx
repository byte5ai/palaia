import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { routes } from "../index";
import { SETTINGS_AREAS } from "./settingsAreas";
import { SettingsLayout } from "./SettingsLayout";

function mount(at: string) {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route path="/settings" element={<SettingsLayout />}>
          <Route index element={<p>general area</p>} />
          <Route path="backups" element={<p>backups area</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe("Settings navigation", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("lists every area and marks the open one", () => {
    mount("/settings/backups");

    const nav = screen.getByRole("navigation", { name: "Settings" });
    expect(within(nav).getAllByRole("link").map((link) => link.textContent)).toEqual(
      SETTINGS_AREAS.map((area) => area.label),
    );
    expect(within(nav).getByRole("link", { name: "Backups" })).toHaveAttribute("aria-current", "page");
    // "General" is /settings itself and must not read as open on a sub-page.
    expect(within(nav).getByRole("link", { name: "General" })).not.toHaveAttribute("aria-current");
    expect(screen.getByText("backups area")).toBeInTheDocument();
  });

  it("scrolls the row to the open area and shows where it continues (#1373)", () => {
    // A phone: 390 px of a 1300 px row, the open area 800 px in.
    const sizes = { clientWidth: 390, scrollWidth: 1300, offsetLeft: 800, offsetWidth: 90 };
    for (const [name, value] of Object.entries(sizes)) {
      vi.spyOn(HTMLElement.prototype, name as "offsetLeft", "get").mockReturnValue(value);
    }
    mount("/settings/backups");

    const nav = screen.getByRole("navigation", { name: "Settings" });
    expect(nav.scrollLeft).toBe(650);
    expect(nav).toHaveClass("settings-nav--before", "settings-nav--after");
    nav.scrollLeft = 910;
    fireEvent.scroll(nav);
    expect(nav).toHaveClass("settings-nav--before");
    expect(nav).not.toHaveClass("settings-nav--after");
  });

  it("has a navigation entry for every settings route, and no entry without one", () => {
    const shell = routes.find((route) => route.path === "/")!;
    const settings = shell.children![0]!.children!.find((route) => route.path === "settings")!;
    const paths = settings.children!.map((child) => (child.index ? "/settings" : `/settings/${child.path}`));

    expect(SETTINGS_AREAS.map((area) => area.to).sort()).toEqual(paths.sort());
  });
});
