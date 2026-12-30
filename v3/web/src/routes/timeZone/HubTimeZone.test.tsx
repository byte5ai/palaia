import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { HubTimezone } from "../../lib/api/client";
import { api, ApiError } from "../../lib/api/client";
import { ScheduleZone, TimeZoneRow } from "./HubTimeZone";
import { offsetOf, runsElsewhere } from "./useHubTime";

const SERVER: HubTimezone = { timezone: null, zone: "UTC", now: "2026-07-01T05:30:00+00:00" };
const BERLIN: HubTimezone = {
  timezone: "Europe/Berlin",
  zone: "Europe/Berlin",
  now: "2026-07-01T07:30:00+02:00",
};

beforeEach(() => {
  const real = Intl.DateTimeFormat.prototype.resolvedOptions;
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockImplementation(function (
    this: Intl.DateTimeFormat,
  ) {
    return { ...real.call(this), timeZone: "Europe/Berlin" };
  });
});
afterEach(() => {
  vi.restoreAllMocks();
});

describe("whose clock a schedule means (issue 1365)", () => {
  it("says that the server's clock differs, and moves to the browser's zone on a click", async () => {
    vi.spyOn(api, "hubTimezone").mockResolvedValue(SERVER);
    const set = vi.spyOn(api, "setHubTimezone").mockResolvedValue(BERLIN);
    render(<ScheduleZone />);
    expect(await screen.findByText(/server's time zone \(UTC\)/)).toBeInTheDocument();
    expect(screen.getByText(/It is 05:30 AM there now/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use Europe/Berlin" }));
    expect(await screen.findByText(/The time zone is Europe\/Berlin, it is 07:30 AM/)).toBeInTheDocument();
    expect(set).toHaveBeenCalledWith("Europe/Berlin");
  });

  it("names the agent's own zone, which keeps precedence", () => {
    vi.spyOn(api, "hubTimezone").mockResolvedValue(BERLIN);
    render(<ScheduleZone own="Asia/Tokyo" />);
    expect(screen.getByText(/its own time zone: Asia\/Tokyo/)).toBeInTheDocument();
  });

  it("is changed in Settings, and says when that failed", async () => {
    vi.spyOn(api, "hubTimezone").mockResolvedValue(BERLIN);
    const set = vi
      .spyOn(api, "setHubTimezone")
      .mockRejectedValue(new ApiError("/x", 400, { detail: "palaia does not know it" }));
    render(<TimeZoneRow />, { wrapper: MemoryRouter });
    fireEvent.change(await screen.findByRole("combobox", { name: "Time zone" }), {
      target: { value: "Asia/Tokyo" },
    });
    await waitFor(() => expect(set).toHaveBeenCalledWith("Asia/Tokyo"));
    expect(await screen.findByText(/palaia does not know it/)).toBeInTheDocument();
  });

  it("stays quiet where the clocks agree or a zone was chosen", () => {
    expect(runsElsewhere(BERLIN, "Asia/Tokyo")).toBe(false);
    expect(runsElsewhere(SERVER, "UTC")).toBe(false);
    // Winter in London shows the same clock as UTC, summer does not.
    expect(runsElsewhere(SERVER, "Europe/London")).toBe(true);
    expect(offsetOf("2026-07-01T05:30:00-03:30")).toBe(-210);
  });
});
