import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MarketConfigSchema } from "../lib/api/client";
import { configDefaults, missingRequiredFields } from "../lib/configSchema";
import { ConfigSchemaForm } from "./ConfigSchemaForm";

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
