import { describe, expect, it } from "vitest";

import { crc32 } from "./crc32";

describe("crc32", () => {
  it("gives the numbers Python's zlib.crc32 gives", () => {
    // python3 -c "import zlib; print(zlib.crc32(b''), zlib.crc32(b'PK'), zlib.crc32(b'123456789'))"
    const text = new TextEncoder();
    expect(crc32(new Uint8Array())).toBe(0);
    expect(crc32(text.encode("PK"))).toBe(443340723);
    expect(crc32(text.encode("123456789"))).toBe(0xcbf43926);
  });
});
