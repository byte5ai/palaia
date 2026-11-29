/**
 * A password to suggest for the owner account (issue 704), for browsers
 * without a password manager of their own — the Claude app's built-in
 * browser has none.
 *
 * Four groups of five characters, e.g. `Vq7cE-mR3xk-9HwTa-pZ4ns`: 20
 * characters drawn from 56 that cannot be mistaken for each other (no 0/O/o,
 * 1/l/I), about 116 bits of randomness from `crypto.getRandomValues` (which
 * also works on the plain-HTTP dashboard). Dashes make it easy to read out
 * and type; they are part of the password.
 */
export const PASSWORD_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
export const PASSWORD_GROUPS = 4;
export const PASSWORD_GROUP_LENGTH = 5;

/** Fills `bytes` with random values; replaceable only in tests. */
export type RandomSource = (bytes: Uint8Array<ArrayBuffer>) => Uint8Array<ArrayBuffer>;

const cryptoRandom: RandomSource = (bytes) => crypto.getRandomValues(bytes);

export function suggestPassword(random: RandomSource = cryptoRandom): string {
  const size = PASSWORD_ALPHABET.length;
  // The largest multiple of `size` a byte can hold: bytes at or above it are
  // dropped, so every character is equally likely (no modulo bias).
  const limit = 256 - (256 % size);
  const wanted = PASSWORD_GROUPS * PASSWORD_GROUP_LENGTH;
  const chars: string[] = [];
  while (chars.length < wanted) {
    for (const byte of random(new Uint8Array(wanted * 2))) {
      if (byte < limit && chars.length < wanted) chars.push(PASSWORD_ALPHABET[byte % size]!);
    }
  }
  const groups: string[] = [];
  for (let i = 0; i < wanted; i += PASSWORD_GROUP_LENGTH) {
    groups.push(chars.slice(i, i + PASSWORD_GROUP_LENGTH).join(""));
  }
  return groups.join("-");
}
