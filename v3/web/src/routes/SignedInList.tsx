/**
 * AI apps › one app's panel: its sign-ins with the owner's account, each
 * with its last request and a way to sign it out. For the apps without a
 * sign-in step of their own in the panel (the cloud apps, the Claude
 * Desktop extension, any other app).
 */
import { useState } from "react";

import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ConfirmDialog } from "../components/Dialog";
import { ListRow } from "../components/ListRow";
import { useToast } from "../components/Toast";
import type { SignedInApp } from "../lib/api/client";
import { api } from "../lib/api/client";
import { requestSinceSignIn } from "../lib/clients";
import { describeApiError } from "../lib/errors";
import { timeAgo } from "../lib/format";
import { useLocale, useMessages } from "../lib/i18n";
import { clientsPageMessages } from "./Clients.messages";

export function SignedInList({
  signIns,
  appName,
  onSignedOut,
}: {
  signIns: SignedInApp[];
  /** The app's name in palaia; `null`: the one it signed in with. */
  appName: string | null;
  onSignedOut: (clientId: string, profile: string) => void;
}) {
  const t = useMessages(clientsPageMessages);
  const locale = useLocale();
  const toast = useToast();
  const [asking, setAsking] = useState<SignedInApp | null>(null);
  const [busy, setBusy] = useState(false);
  const nameOf = (entry: SignedInApp) => appName ?? entry.client_name;

  async function signOut(entry: SignedInApp) {
    if (entry.profile === null) return;
    setBusy(true);
    try {
      await api.revokeSignIn(entry.client_id, entry.profile);
      onSignedOut(entry.client_id, entry.profile);
      toast.show(t.signedOut(nameOf(entry)));
    } catch (err) {
      toast.show(describeApiError(err, locale));
    } finally {
      setBusy(false);
      setAsking(null);
    }
  }

  if (signIns.length === 0) return null;
  return (
    <Card>
      {signIns.map((entry) => {
        const used = requestSinceSignIn(entry);
        return (
          <ListRow
            key={`${entry.client_id}:${entry.profile}`}
            title={nameOf(entry)}
            description={
              used
                ? t.lastRequest(timeAgo(used, undefined, locale))
                : t.signedIn(timeAgo(entry.signed_in_at, undefined, locale))
            }
            meta={entry.profile ? t.toolSet(entry.profile) : undefined}
            trailing={
              entry.profile ? (
                <Button size="sm" variant="destructive" onClick={() => setAsking(entry)}>
                  {t.signOut}
                </Button>
              ) : undefined
            }
          />
        );
      })}
      <ConfirmDialog
        open={asking !== null}
        onCancel={() => setAsking(null)}
        onConfirm={() => asking && void signOut(asking)}
        title={asking ? t.signOutTitle(nameOf(asking)) : ""}
        confirmLabel={t.signOut}
        destructive
        busy={busy}
      >
        <p>{asking ? t.signOutBody(nameOf(asking)) : null}</p>
      </ConfirmDialog>
    </Card>
  );
}
