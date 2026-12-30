import { describe, expect, it } from "vitest";
import type { SelfTestResult } from "../../lib/api/client";
import { cloudStepMessages } from "./CloudStep.messages";
import { checkText } from "./selfTestText";

type Check = SelfTestResult["checks"][number];

function exposed(params: Record<string, string>): Check {
  return { id: "admin_private", passed: false, detail: "", code: "exposed", params } as Check;
}

describe("a tunnel that points at the dashboard", () => {
  it.each(Object.entries(cloudStepMessages.byLocale))("names the real ports in %s", (_, t) => {
    const text = checkText(exposed({ port: "9422", hub_port: "9420" }), t);
    expect(text).toContain("9422");
    expect(text).toContain("9420");
    expect(text).not.toContain("8422");
  });

  it("names the usual ports when an older hub does not say", () => {
    expect(checkText(exposed({}), cloudStepMessages.byLocale.en)).toContain("8422");
  });
});
