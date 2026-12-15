/**
 * CRC-32 (the zip/zlib polynomial), the same number Python's `zlib.crc32`
 * gives: the hub records one per received upload chunk, and the import
 * screen compares its file with them before it continues a cut-off upload
 * (issue 921). A checksum against an accidental mix-up of two files, not
 * against tampering; it also works where the browser offers no
 * `crypto.subtle` (a dashboard opened over plain HTTP).
 */

const TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

/** The CRC-32 of `bytes`, as an unsigned number. */
export function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) crc = TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}
