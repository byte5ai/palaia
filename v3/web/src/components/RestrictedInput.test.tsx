import { fireEvent, render, screen } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { AddressInput, AmountInput, LimitedText, NameInput, NumberInput } from "./RestrictedInput";
import { toName } from "./inputRules";

function Held({ children }: { children: (value: string, set: (value: string) => void) => ReactNode }) {
  const [value, setValue] = useState("");
  return children(value, setValue);
}

const field = () => screen.getByLabelText<HTMLInputElement>("F");
const type = (value: string) => fireEvent.change(field(), { target: { value } });

describe("restricted fields (issue 1358)", () => {
  it.each([
    ["Axe", "axe"],
    ["My Bot", "my-bot"],
    ["Büro Größe", "buero-groesse"],
    ["Café", "cafe"],
    ["-_x!y", "xy"],
    ["a_b", "a-b"],
    ["日本", ""],
  ])("a name shows what will be saved: %s", (typed, saved) => {
    render(<Held>{(v, set) => <NameInput label="F" max={32} value={v} onValue={set} />}</Held>);
    type(typed);
    expect(field()).toHaveValue(saved);
  });

  it("keeps an underscore and the length the hub accepts", () => {
    expect(toName("a_b", { underscore: true, max: 64 })).toBe("a_b");
    expect(toName("x".repeat(40), { max: 32 })).toHaveLength(32);
  });

  it("leaves the cursor where the person types", () => {
    render(<Held>{(v, set) => <NameInput label="F" max={32} value={v} onValue={set} />}</Held>);
    type("abcd");
    fireEvent.change(field(), { target: { value: "abXcd", selectionStart: 3, selectionEnd: 3 } });
    expect(field()).toHaveValue("abxcd");
    expect(field().selectionStart).toBe(3);
  });

  it("does not disturb a letter that is still being composed", () => {
    render(<Held>{(v, set) => <NameInput label="F" max={32} value={v} onValue={set} />}</Held>);
    fireEvent.compositionStart(field());
    type("´");
    expect(field()).toHaveValue("´");
    type("é");
    fireEvent.compositionEnd(field());
    expect(field()).toHaveValue("e");
  });

  it("a number says its range on leaving the field, and stops once it is right", () => {
    render(
      <Held>{(v, set) => <NumberInput label="F" min={1} max={1000} value={v} onValue={set} />}</Held>,
    );
    type("12x");
    expect(field()).toHaveValue("12");
    type("5000");
    expect(screen.queryByText(/from 1 to 1,000/)).toBeNull();
    fireEvent.blur(field());
    expect(screen.getByText("Enter a number from 1 to 1,000.")).toBeInTheDocument();
    expect(field()).toHaveAttribute("aria-invalid", "true");
    type("500");
    expect(screen.queryByText(/from 1 to 1,000/)).toBeNull();
    type("");
    expect(screen.getByText(/from 1 to 1,000/)).toBeInTheDocument();
  });

  it("an amount takes one point or comma", () => {
    render(<Held>{(v, set) => <AmountInput label="F" value={v} onValue={set} />}</Held>);
    type("2,5.1€");
    expect(field()).toHaveValue("2,51");
  });

  it("an address is checked on leaving", () => {
    render(<Held>{(v, set) => <AddressInput label="F" httpsOnly value={v} onValue={set} />}</Held>);
    type(" http://example.com");
    expect(field()).toHaveValue("http://example.com");
    fireEvent.blur(field());
    expect(screen.getByText(/starting with https/)).toBeInTheDocument();
    type("https://example.com");
    expect(screen.queryByText(/starting with https/)).toBeNull();
  });

  it("a text that is too long is kept and says so", () => {
    render(<Held>{(v, set) => <LimitedText label="F" max={5} rows={2} value={v} onValue={set} />}</Held>);
    type("too long");
    expect(field()).toHaveValue("too long");
    expect(screen.getByText("8 of 5 characters. Shorten the text.")).toBeInTheDocument();
  });
});
