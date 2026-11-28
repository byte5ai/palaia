import { describe, expect, it } from "vitest";

import { splitNoteLinks } from "./noteLinks";

const text = (value: string) => ({ kind: "text", text: value });
const link = (target: string, label = target) => ({ kind: "link", target, label });

describe("links in a note's text (issue 683)", () => {
  it("finds a link and keeps the text around it", () => {
    expect(splitNoteLinks("See also [[Staging server]].")).toEqual([
      text("See also "),
      link("Staging server"),
      text("."),
    ]);
  });

  it("shows the text after the bar, drops the heading, and treats an embed as a link", () => {
    expect(splitNoteLinks("[[Staging server|the test box]] [[ Billing #Owners ]] ![[Logo]]")).toEqual([
      link("Staging server", "the test box"),
      text(" "),
      link("Billing"),
      text(" "),
      link("Logo"),
    ]);
  });

  it("leaves code alone: a fenced block and an inline span", () => {
    const body = "Type `[[Name]]` to link.\n```\n[[not a link]]\n```\nThen [[Real]]";

    expect(splitNoteLinks(body)).toEqual([
      text("Type `[[Name]]` to link.\n```\n[[not a link]]\n```\nThen "),
      link("Real"),
    ]);
  });

  it("leaves brackets without a target as typed", () => {
    expect(splitNoteLinks("[[]] and [[#Heading]]")).toEqual([text("[[]] and [[#Heading]]")]);
  });

  it("returns text without links unchanged, line breaks included", () => {
    expect(splitNoteLinks("one\n\ntwo\n")).toEqual([text("one\n\ntwo\n")]);
  });
});
