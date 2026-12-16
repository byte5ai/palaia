/** The connections AI apps › "Manage palaia" lists (SPEC-703). */
import type { SignedInApp, TokenInfo } from "../lib/api/client";
import { api, MANAGE_PALAIA_SCOPE } from "../lib/api/client";

/** One connection that could manage palaia: an access key or a signed-in app. */
export interface ManageableConnection {
  key: string;
  name: string;
  /** How it connects: with an access key or by signing in with the account. */
  kind: "key" | "signIn";
  profile: string | null;
  /** Issue 589: its last request, ISO 8601; `null` before the first. */
  lastUsed: string | null;
  manages: boolean;
  allow: (allowed: boolean) => Promise<void>;
}

export function connectionsOf(
  tokens: TokenInfo[],
  signIns: SignedInApp[],
  onToken: (info: TokenInfo) => void,
  onSignIn: (signIn: SignedInApp) => void,
): ManageableConnection[] {
  const keys = tokens
    .filter((token) => !token.revoked_at)
    .map((token) => ({
      key: `token:${token.id}`,
      name: token.name,
      kind: "key" as const,
      profile: token.profile,
      lastUsed: token.last_used_at ?? null,
      manages: token.scopes.includes(MANAGE_PALAIA_SCOPE),
      allow: async (allowed: boolean) => {
        onToken(await api.setTokenManagesPalaia(token.id, allowed));
      },
    }));
  const apps = signIns
    .filter((signIn) => signIn.profile !== null)
    .map((signIn) => ({
      key: `oauth:${signIn.client_id}:${signIn.profile}`,
      name: signIn.client_name,
      kind: "signIn" as const,
      profile: signIn.profile,
      lastUsed: signIn.last_used_at ?? null,
      manages: Boolean(signIn.manages_palaia),
      allow: async (allowed: boolean) => {
        await api.setSignInManagesPalaia(signIn.client_id, signIn.profile ?? "", allowed);
        onSignIn({ ...signIn, manages_palaia: allowed });
      },
    }));
  return [...keys, ...apps];
}
