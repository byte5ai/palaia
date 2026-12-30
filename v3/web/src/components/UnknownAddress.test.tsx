import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { api } from "../lib/api/client";
import { resetUnknownAddress } from "../lib/unknownAddress";
import { UnknownAddressGate } from "./UnknownAddress";

afterEach(() => {
  resetUnknownAddress();
  vi.unstubAllGlobals();
});

it("shows what the hub says instead of the dashboard at an address it refuses", async () => {
  const detail = "palaia does not know the address notes.example.com.";
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ detail }), { status: 421 })),
  );
  render(<UnknownAddressGate>the dashboard</UnknownAddressGate>);
  expect(screen.getByText("the dashboard")).toBeInTheDocument();

  await expect(api.updateCheck()).rejects.toThrow();

  expect(await screen.findByText(detail)).toBeInTheDocument();
  expect(screen.queryByText("the dashboard")).not.toBeInTheDocument();
});
