import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { MarketConfigSchema } from "../lib/api/client";
import { configDefaults, installValues, missingRequiredFields, orderedValues } from "../lib/configSchema";
import { ConfigSchemaForm, type ConfigFormValues } from "./ConfigSchemaForm";

const SCHEMA: MarketConfigSchema = {
  type: "object",
  properties: {
    api_key: { type: "secret", title: "Access token" },
    region: { type: "string", title: "Region", enum: ["us", "eu"] },
    port: { type: "number", title: "Port" },
    verbose: { type: "boolean", title: "Verbose logging" },
    mount_path: { type: "string", title: "Folder to expose", format: "path" },
  },
  required: ["api_key"],
};

describe("ConfigSchemaForm (SPEC-304 deliverable #2)", () => {
  it("renders nothing to configure when the schema has no properties", () => {
    render(<ConfigSchemaForm schema={null} values={{}} onChange={vi.fn()} />);

    expect(screen.getByText(/nothing to set up/i)).toBeInTheDocument();
  });

  it("renders every field kind and reports value changes", () => {
    const onChange = vi.fn();
    render(
      <ConfigSchemaForm schema={SCHEMA} values={{}} onChange={onChange} />,
    );

    fireEvent.change(screen.getByLabelText(/access token/i), {
      target: { value: "sk-secret" },
    });
    expect(onChange).toHaveBeenCalledWith({ api_key: "sk-secret" });

    fireEvent.change(screen.getByRole("combobox"), { target: { value: "eu" } });
    expect(onChange).toHaveBeenCalledWith({ region: "eu" });

    fireEvent.change(screen.getByLabelText(/^port/i), {
      target: { value: "8080" },
    });
    expect(onChange).toHaveBeenCalledWith({ port: 8080 });

    fireEvent.click(screen.getByRole("switch"));
    expect(onChange).toHaveBeenCalledWith({ verbose: true });

    // The password field never shows a previous value — a config form is
    // always opened blank (the hub never echoes a stored secret back).
    expect(screen.getByLabelText(/access token/i)).toHaveAttribute(
      "type",
      "password",
    );
  });

  it("marks the optional fields, not the required one, and flags the required one as missing", () => {
    render(<ConfigSchemaForm schema={SCHEMA} values={{}} onChange={vi.fn()} />);

    // Region, Port and Folder are optional; the switch carries no marker.
    expect(screen.getAllByText("Optional")).toHaveLength(3);
    expect(screen.getByText("Access token").closest("label")).not.toHaveTextContent("Optional");
    expect(screen.queryByText(/\(required\)/i)).not.toBeInTheDocument();
    expect(missingRequiredFields(SCHEMA, {})).toEqual(["api_key"]);
    expect(missingRequiredFields(SCHEMA, { api_key: "x" })).toEqual([]);
  });

  it("shows each field's description under it", () => {
    const schema: MarketConfigSchema = {
      type: "object",
      properties: {
        mode: {
          type: "string",
          title: "Websites",
          enum: ["all", "listed"],
          description: "All websites, or only the ones you list below.",
        },
        sites: { type: "string", title: "Allowed websites", description: "Domain names." },
        token: { type: "secret", title: "Token", description: "From your account page." },
        loud: { type: "boolean", title: "Verbose", description: "Writes more to the log." },
      },
    };
    render(<ConfigSchemaForm schema={schema} values={{}} onChange={vi.fn()} />);

    expect(screen.getByText("All websites, or only the ones you list below.")).toBeInTheDocument();
    expect(screen.getByText("Domain names.")).toBeInTheDocument();
    expect(
      screen.getByText("From your account page. Saved in palaia and never shown again."),
    ).toBeInTheDocument();
    expect(screen.getByText("Writes more to the log.")).toBeInTheDocument();
  });

  it("starts with each field's default, never a secret's", () => {
    const schema: MarketConfigSchema = {
      type: "object",
      properties: {
        mode: { type: "string", enum: ["all", "listed"], default: "all" },
        retries: { type: "number", default: 3 },
        loud: { type: "boolean", default: true },
        token: { type: "secret", default: "leaked" },
        sites: { type: "string" },
      },
    };
    const values = configDefaults(schema);
    expect(values).toEqual({ mode: "all", retries: 3, loud: true });

    render(<ConfigSchemaForm schema={schema} values={values} onChange={vi.fn()} />);
    expect(screen.getByRole("combobox")).toHaveValue("all");
  });

  it("hints that a path field is a shared folder", () => {
    render(<ConfigSchemaForm schema={SCHEMA} values={{}} onChange={vi.fn()} />);

    expect(screen.getByText(/shared with the add-on/i)).toBeInTheDocument();
  });
});

/** SPEC-304 `ordered-list` (review 2026-12-23): Finance's market data services. */
const SERVICES: MarketConfigSchema = {
  type: "object",
  properties: {
    services: {
      type: "string",
      title: "Market data services",
      format: "ordered-list",
      default: "frankfurter, kraken",
      options: [
        { value: "frankfurter", title: "Frankfurter", description: "Exchange rates." },
        { value: "kraken", title: "Kraken", description: "Crypto prices." },
        { value: "coinmarketcap", title: "CoinMarketCap", secret: "cmc_key" },
      ],
    },
    cmc_key: { type: "secret", title: "CoinMarketCap key" },
    region: { type: "string", title: "Region" },
  },
};

function Harness({
  schema = SERVICES,
  initial = { services: "frankfurter, kraken" },
  storedSecrets,
  requiredOnly,
  onValues,
}: {
  schema?: MarketConfigSchema;
  initial?: ConfigFormValues;
  storedSecrets?: string[];
  requiredOnly?: boolean;
  onValues?: (values: ConfigFormValues) => void;
}) {
  const [values, setValues] = useState<ConfigFormValues>(initial);
  return (
    <ConfigSchemaForm
      schema={schema}
      values={values}
      storedSecrets={storedSecrets}
      onClearedChange={storedSecrets ? vi.fn() : undefined}
      requiredOnly={requiredOnly}
      onChange={(next) => {
        setValues(next);
        onValues?.(next);
      }}
    />
  );
}

describe("ConfigSchemaForm ordered-list (SPEC-304)", () => {
  it("lists the ticked services in their order, then the rest", () => {
    render(<Harness initial={{ services: "kraken, frankfurter" }} />);
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((box) => box.closest("label")!.querySelector("span span")!.textContent)).toEqual([
      "Kraken",
      "Frankfurter",
      "CoinMarketCap",
    ]);
    expect(boxes.map((box) => box.checked)).toEqual([true, true, false]);
  });

  it("appends a ticked service, drops an unticked one, and reorders with the arrows", () => {
    const seen: ConfigFormValues[] = [];
    render(<Harness onValues={(values) => seen.push(values)} />);

    fireEvent.click(screen.getByRole("checkbox", { name: /coinmarketcap/i }));
    expect(seen.at(-1)!.services).toBe("frankfurter, kraken, coinmarketcap");

    fireEvent.click(screen.getByRole("checkbox", { name: /frankfurter/i }));
    expect(seen.at(-1)!.services).toBe("kraken, coinmarketcap");

    fireEvent.click(screen.getByRole("button", { name: "Move CoinMarketCap up" }));
    expect(seen.at(-1)!.services).toBe("coinmarketcap, kraken");
    expect(orderedValues(seen.at(-1)!.services)).toEqual(["coinmarketcap", "kraken"]);

    fireEvent.click(screen.getByRole("button", { name: "Move CoinMarketCap down" }));
    expect(seen.at(-1)!.services).toBe("kraken, coinmarketcap");
    // The first can't go up, the last can't go down, an unticked one has no arrows.
    expect(screen.getByRole("button", { name: "Move Kraken up" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Move CoinMarketCap down" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /move frankfurter/i })).toBeNull();
  });

  it("shows a service's key with the service, only while it is ticked", () => {
    render(<Harness />);
    expect(screen.queryByLabelText(/coinmarketcap key/i)).toBeNull();

    fireEvent.click(screen.getByRole("checkbox", { name: /coinmarketcap/i }));
    const key = screen.getByLabelText(/coinmarketcap key/i);
    const row = screen.getByRole("checkbox", { name: /coinmarketcap/i }).closest("li")!;
    expect(within(row).getByLabelText(/coinmarketcap key/i)).toBe(key);
    // Shown once, not also on its own.
    expect(screen.getAllByLabelText(/coinmarketcap key/i)).toHaveLength(1);
  });

  it("keeps a saved key of an unticked service reachable on its own, to remove it", () => {
    render(<Harness storedSecrets={["cmc_key"]} />);
    const key = screen.getByLabelText(/coinmarketcap key/i);
    expect(key.closest("li")).toBeNull();
    expect(screen.getByRole("checkbox", { name: /remove the saved value/i })).toBeInTheDocument();
  });

  it("shows every key a service names with the service (a key and its secret)", () => {
    const schema: MarketConfigSchema = {
      type: "object",
      properties: {
        services: {
          type: "string",
          format: "ordered-list",
          options: [
            { value: "kraken", title: "Kraken" },
            { value: "cointracking", title: "CoinTracking", secret: ["ct_key", "ct_secret"] },
          ],
        },
        ct_key: { type: "secret", title: "CoinTracking key" },
        ct_secret: { type: "secret", title: "CoinTracking secret" },
      },
    };
    render(<Harness schema={schema} initial={{ services: "kraken" }} />);
    expect(screen.queryByLabelText(/cointracking key/i)).toBeNull();
    expect(screen.queryByLabelText(/cointracking secret/i)).toBeNull();

    fireEvent.click(screen.getByRole("checkbox", { name: /coinTracking/i }));
    const row = screen.getByRole("checkbox", { name: /cointracking/i }).closest("li")!;
    expect(within(row).getByLabelText(/coinTracking key/i)).toBeInTheDocument();
    expect(within(row).getByLabelText(/coinTracking secret/i)).toBeInTheDocument();
    expect(screen.getAllByLabelText(/coinTracking secret/i)).toHaveLength(1);
  });

  it("leaves out what is not required before an install", () => {
    const schema: MarketConfigSchema = { ...SERVICES, required: ["region"] };
    render(<Harness schema={schema} requiredOnly />);
    expect(screen.getByLabelText(/^region/i)).toBeVisible();
    expect(screen.queryByRole("checkbox", { name: /kraken/i })).toBeNull();
  });

  it("keeps the list whose choice needs a required key", () => {
    const schema: MarketConfigSchema = {
      type: "object",
      properties: {
        services: {
          type: "string",
          format: "ordered-list",
          default: "kraken",
          options: [{ value: "kraken", title: "Kraken", secret: "kraken_key" }],
        },
        kraken_key: { type: "secret", title: "Kraken key" },
        note: { type: "string", title: "Note" },
      },
      required: ["kraken_key"],
    };
    render(<Harness schema={schema} initial={{ services: "kraken" }} requiredOnly />);
    expect(screen.getByLabelText(/kraken key/i)).toBeVisible();
    expect(screen.queryByLabelText(/note/i)).toBeNull();
  });

  it("shows everything without requiredOnly", () => {
    render(<Harness />);
    expect(screen.getByRole("checkbox", { name: /kraken/i })).toBeVisible();
    expect(screen.getByLabelText(/^region/i)).toBeVisible();
  });
});

/** rc24 review B10: a key the owner typed for a service and then left out
 * must not reach the add-on. */
const KEYED: MarketConfigSchema = {
  type: "object",
  properties: {
    services: {
      type: "string",
      format: "ordered-list",
      options: [
        { value: "free", title: "Free" },
        { value: "pair", title: "Pair", secret: ["pair_key", "shared_key"] },
        { value: "other", title: "Other", secret: "shared_key" },
        { value: "plan", title: "Plan", secret: "plan_name" },
      ],
    },
    pair_key: { type: "secret", title: "Pair key" },
    shared_key: { type: "secret", title: "Shared key" },
    plan_name: { type: "string", title: "Plan name", default: "basic" },
  },
};

describe("unticking a choice drops what was typed for it", () => {
  const box = (name: string) => screen.getByRole("checkbox", { name });
  const type = (label: RegExp, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });

  it("drops every field only that choice uses, and a shared one with the last choice", () => {
    let values: ConfigFormValues = {};
    render(<Harness schema={KEYED} initial={{ services: "pair, other" }} onValues={(v) => (values = v)} />);
    type(/pair key/i, "sk-pair");
    fireEvent.change(screen.getAllByLabelText(/shared key/i)[0]!, { target: { value: "sk-shared" } });

    fireEvent.click(box("Pair"));
    expect(values).toEqual({ services: "other", shared_key: "sk-shared" });
    fireEvent.click(box("Other"));
    expect(values).toEqual({ services: "" });
    // Ticked again, the field is empty: nothing typed before comes back unseen.
    fireEvent.click(box("Pair"));
    expect(screen.getByLabelText(/pair key/i)).toHaveValue("");
  });

  it("puts a plain field back to its default", () => {
    let values: ConfigFormValues = {};
    render(<Harness schema={KEYED} initial={{ services: "plan", plan_name: "basic" }} onValues={(v) => (values = v)} />);
    type(/plan name/i, "gold");
    fireEvent.click(box("Plan"));
    expect(values).toEqual({ services: "", plan_name: "basic" });
  });

  it("keeps what was typed to replace a saved key that stays on screen", () => {
    let values: ConfigFormValues = {};
    render(
      <Harness schema={KEYED} initial={{ services: "free" }} storedSecrets={["pair_key"]} onValues={(v) => (values = v)} />,
    );
    type(/pair key/i, "sk-new");
    fireEvent.click(box("Other"));
    expect(values).toEqual({ services: "free, other", pair_key: "sk-new" });
  });

  it("sends an install only what the form shows, and no empty key", () => {
    expect(
      installValues(KEYED, { services: "pair", pair_key: "", shared_key: "sk", plan_name: "gold", gone: "x" }),
    ).toEqual({ services: "pair", shared_key: "sk", plan_name: "basic" });
    expect(installValues(SCHEMA, { api_key: "", port: "", verbose: false, region: "" })).toEqual({
      verbose: false,
      region: "",
    });
  });
});
