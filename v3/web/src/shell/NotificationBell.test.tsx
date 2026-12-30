import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "../lib/api/client";
import { NotificationBell } from "./NotificationBell";

afterEach(() => {
  vi.restoreAllMocks();
});

function Address() {
  const { pathname, search } = useLocation();
  return <p>{pathname + search}</p>;
}

function mount() {
  return render(
    <MemoryRouter>
      <NotificationBell />
      <Address />
    </MemoryRouter>,
  );
}

describe("NotificationBell (SPEC-307)", () => {
  it("leads to the page an entry is about", async () => {
    vi.spyOn(api, "unreadNotificationCount").mockResolvedValue({ count: 1 });
    const entry = {
      id: 3,
      title: "Import ready to check",
      body: "",
      source: "import",
      created_at: new Date().toISOString(),
      read: false,
      link: "/memories/import?job=j1",
    };
    vi.spyOn(api, "listNotifications").mockResolvedValue([entry]);
    const read = vi.spyOn(api, "markNotificationRead").mockResolvedValue({ ...entry, read: true });

    mount();
    fireEvent.click(await screen.findByRole("button"));
    fireEvent.click(await screen.findByRole("button", { name: /Import ready to check/ }));

    expect(await screen.findByText("/memories/import?job=j1")).toBeInTheDocument();
    expect(read).toHaveBeenCalledWith(3);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("says when the list did not load, and loads it on Try again (#1376)", async () => {
    vi.spyOn(api, "unreadNotificationCount").mockResolvedValue({ count: 1 });
    const list = vi
      .spyOn(api, "listNotifications")
      .mockRejectedValueOnce(new ApiError("/api/notifications", 503, undefined));

    mount();
    fireEvent.click(await screen.findByRole("button", { name: /1/ }));
    expect(await screen.findByText("Couldn't load the notifications")).toBeInTheDocument();
    expect(screen.queryByText(/^No notifications/)).not.toBeInTheDocument();

    list.mockResolvedValue([]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/^No notifications/)).toBeInTheDocument();
  });

  it("hides entirely when the hub has no notification center mounted", async () => {
    vi.spyOn(api, "unreadNotificationCount").mockRejectedValue(
      new ApiError("/api/notifications/unread_count", 404, undefined),
    );

    mount();

    await waitFor(() => expect(api.unreadNotificationCount).toHaveBeenCalled());
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows the unread count and lists notifications when opened", async () => {
    vi.spyOn(api, "unreadNotificationCount").mockResolvedValue({ count: 2 });
    vi.spyOn(api, "listNotifications").mockResolvedValue([
      {
        id: 1,
        title: "Review needed: inbox/x",
        body: "reason: ambiguous",
        source: "automation",
        created_at: new Date().toISOString(),
        read: false,
      },
    ]);
    vi.spyOn(api, "markNotificationRead").mockResolvedValue({
      id: 1,
      title: "Review needed: inbox/x",
      body: "reason: ambiguous",
      source: "automation",
      created_at: new Date().toISOString(),
      read: true,
    });

    mount();
    await waitFor(() => expect(api.unreadNotificationCount).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button"));

    expect(await screen.findByText("Review needed: inbox/x")).toBeInTheDocument();
  });

  it("shows the hub's refusal instead of silently doing nothing (issue 376)", async () => {
    vi.spyOn(api, "unreadNotificationCount").mockResolvedValue({ count: 1 });
    vi.spyOn(api, "listNotifications").mockResolvedValue([
      {
        id: 7,
        title: "Something to look at",
        body: "",
        source: "automation",
        created_at: new Date().toISOString(),
        read: false,
      },
    ]);
    vi.spyOn(api, "markNotificationRead").mockRejectedValue(
      new ApiError("/api/notifications/7/read", 403, {
        detail: "Your sign-in changed in another tab — reload this page.",
      }),
    );

    mount();
    await waitFor(() => expect(api.unreadNotificationCount).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button"));
    fireEvent.click(await screen.findByText("Something to look at"));

    expect(
      await screen.findByText(/your sign-in changed in another tab/i),
    ).toBeInTheDocument();
  });
});
