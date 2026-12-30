/** The hub's refusal of the address in the address bar (a 421), once it came. */
import { useSyncExternalStore } from "react";

let detail = "";
const listeners = new Set<() => void>();

export function reportUnknownAddress(text: string): void {
  if (!text || text === detail) return;
  detail = text;
  for (const listener of listeners) listener();
}

/** Test seam: forget the refusal. */
export function resetUnknownAddress(): void {
  detail = "";
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** What the hub said, in the owner's language, or "" while the address is fine. */
export function useUnknownAddress(): string {
  return useSyncExternalStore(subscribe, () => detail);
}
