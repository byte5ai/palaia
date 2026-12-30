import { fireEvent, render, screen } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { AddressInput, AmountInput, CountInput, LimitedText, NameInput, NumberInput } from "./RestrictedInput";
import { amountOf, amountText, toName } from "./inputRules";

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
    expect(screen.getByText("Enter a whole number from 1 to 1,000.")).toBeInTheDocument();
    expect(field()).toHaveAttribute("aria-invalid", "true");
    type("500");
    expect(screen.queryByText(/from 1 to 1,000/)).toBeNull();
    type("");
    expect(screen.getByText(/from 1 to 1,000/)).toBeInTheDocument();
  });

  it("an amount loses its currency, and never becomes another amount", () => {
    render(<Held>{(v, set) => <AmountInput label="F" value={v} onValue={set} />}</Held>);
    type("2,5 €");
    expect(field()).toHaveValue("2,5");
    fireEvent.blur(field());
    expect(screen.queryByText(/Enter an amount/)).toBeNull();
    for (const text of ["1,000.50", "-5", "1e3"]) {
      type(text);
      expect(field()).toHaveValue(text);
      expect(screen.getByText(/Enter an amount/)).toBeInTheDocument();
    }
  });

  it("asks about an amount that can mean two, and takes one that can't (issue 1362)", () => {
    render(<Held>{(v, set) => <AmountInput label="F" value={v} onValue={set} />}</Held>);
    type("1,000");
    fireEvent.blur(field());
    expect(screen.getByText("1,000 can mean two amounts. Write 1000 or 1,00.")).toBeInTheDocument();
    type("1.125");
    expect(screen.getByText("1.125 can mean two amounts. Write 1125 or 1.1250.")).toBeInTheDocument();
    for (const text of ["1000", "1,00", "1.1250", "0.125", ",125", "1000,125"]) {
      type(text);
      expect(field()).not.toHaveAttribute("aria-invalid", "true");
    }
    // A saved price is shown in a way the field takes back.
    expect(amountOf(amountText(1.125))).toBe(1.125);
    expect(amountOf("1,000")).toBeNaN();
  });

  it("a whole number is not made out of another one", () => {
    const kept: number[] = [];
    render(
      <CountInput label="F" min={1} max={100} value={20} onValue={(value) => kept.push(value)} />,
    );
    type("2.5");
    type("30");
    expect(kept).toEqual([0, 30]);
  });

  it("a kept count shows what is typed until it is right", () => {
    function Count() {
      const [count, setCount] = useState(20);
      return <CountInput label="F" min={1} max={100} value={count} onValue={setCount} />;
    }
    render(<Count />);
    type("2.5");
    expect(field()).toHaveValue("2.5");
    fireEvent.blur(field());
    expect(screen.getByText("Enter a whole number from 1 to 100.")).toBeInTheDocument();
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
