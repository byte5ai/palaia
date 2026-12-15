/** Sign-in state helpers for the Add-ons page (SPEC-706). */
import type { UpstreamSignIn } from "../lib/api/client";

/** What the sign-in dialog signs in to. */
export interface SignInTarget {
  upstreamKey: string;
  name: string;
  signIn: UpstreamSignIn | null;
}

/** Whether a server waits for the owner to sign in (again). */
export function needsSignIn(signIn: UpstreamSignIn | null | undefined): boolean {
  return !!signIn && signIn.state !== "signed_in";
}
