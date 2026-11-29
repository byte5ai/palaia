/**
 * Issue 704: the password the account step suggests — long, readable, and
 * drawn from the browser's cryptographic random source.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { PASSWORD_ALPHABET, suggestPassword } from "./password";

const SHAPE = new RegExp(
  `^[${PASSWORD_ALPHABET}]{5}-[${PASSWORD_ALPHABET}]{5}-[${PASSWORD_ALPHABET}]{5}-[${PASSWORD_ALPHABET}]{5}$`,
);

describe("suggestPassword", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("is four groups of five readable characters, well over the 12-character minimum", () => {
    for (let i = 0; i < 200; i += 1) {
      const password = suggestPassword();
      expect(password).toMatch(SHAPE);
      expect(password).toHaveLength(23);
    }
  });

  it("leaves out characters that read alike", () => {
    expect(PASSWORD_ALPHABET).not.toMatch(/[0O1lIo]/);
    expect(new Set(PASSWORD_ALPHABET).size).toBe(PASSWORD_ALPHABET.length);
    // 56 characters × 20 positions: about 116 bits.
    expect(PASSWORD_ALPHABET).toHaveLength(56);
    expect(20 * Math.log2(PASSWORD_ALPHABET.length)).toBeGreaterThan(115);
  });

  it("draws from crypto.getRandomValues", () => {
    const spy = vi.spyOn(crypto, "getRandomValues");
    suggestPassword();
    expect(spy).toHaveBeenCalled();
    expect(spy.mock.calls[0]![0]).toBeInstanceOf(Uint8Array);
  });

  it("never repeats itself", () => {
    const seen = new Set(Array.from({ length: 2000 }, () => suggestPassword()));
    expect(seen.size).toBe(2000);
  });

  it("maps random bytes to characters without bias: bytes above the last full round are dropped", () => {
    // 224 = 4 × 56: bytes 224–255 would make the first 32 characters likelier.
    const rounds = [
      [224, 255, 0, 1, 55, 56, 111, 112, 167, 168, 223, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],
    ];
    let call = 0;
    const source = (bytes: Uint8Array<ArrayBuffer>) => {
      const round = rounds[call] ?? [];
      call += 1;
      bytes.fill(0);
      bytes.set(round.slice(0, bytes.length));
      return bytes;
    };
    const a = PASSWORD_ALPHABET;
    const expected =
      [a[0], a[1], a[55], a[0], a[55]].join("") +
      "-" +
      [a[0], a[55], a[0], a[55], a[2]].join("") +
      "-" +
      [a[3], a[4], a[5], a[6], a[7]].join("") +
      "-" +
      [a[8], a[9], a[10], a[11], a[12]].join("");
    expect(suggestPassword(source)).toBe(expected);
  });

  it("asks for more randomness when too many bytes were dropped", () => {
    let call = 0;
    const source = (bytes: Uint8Array<ArrayBuffer>) => {
      call += 1;
      bytes.fill(call === 1 ? 250 : 7);
      return bytes;
    };
    expect(suggestPassword(source)).toBe(
      Array.from({ length: 4 }, () => PASSWORD_ALPHABET[7]!.repeat(5)).join("-"),
    );
    expect(call).toBe(2);
  });

  it("can produce every character of its alphabet", () => {
    const seen = new Set<string>();
    for (let i = 0; i < 200; i += 1) {
      for (const ch of suggestPassword().replaceAll("-", "")) seen.add(ch);
    }
    expect([...seen].sort().join("")).toBe([...PASSWORD_ALPHABET].sort().join(""));
  });
});
