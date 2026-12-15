/**
 * AI apps › "Manage palaia" (SPEC-703): which connections may change
 * palaia's settings and start its actions over MCP, and the switch to allow
 * that or take it back. Allowing is confirmed first; taking back is not —
 * it only ever removes a permission.
 */
import { useState } from "react";

import { Button } from "../components/Button";
import { Card, CardHeader } from "../components/Card";
import { ConfirmDialog } from "../components/Dialog";
import { useToast } from "../components/Toast";
import { describeApiError } from "../lib/errors";
import { exactTime, timeAgo } from "../lib/format";
import type { ManageableConnection } from "./manageConnections";

export function ManagePalaiaCard({ connections }: { connections: ManageableConnection[] }) {
  const toast = useToast();
  const [asking, setAsking] = useState<ManageableConnection | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function change(connection: ManageableConnection, allowed: boolean) {
    setBusy(connection.key);
    setError(null);
    try {
      await connection.allow(allowed);
      toast.show(
        allowed
          ? `${connection.name} may now manage palaia.`
          : `${connection.name} can no longer manage palaia.`,
      );
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(null);
      setAsking(null);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Manage palaia"
        description={
          "Apps you allow here can change palaia's settings and start its actions — updates, " +
          "backups, connections — the way this dashboard does. Every call is listed under " +
          "Settings › Activity."
        }
      />
      {connections.length === 0 ? (
        <div className="card__body">
          <p className="t-sm t-muted">No app is connected yet.</p>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="table table--flush">
            <thead>
              <tr>
                <th scope="col">Connection</th>
                <th scope="col" className="table__secondary">
                  Tool set
                </th>
                <th scope="col" className="table__secondary">
                  Last request
                </th>
                <th scope="col">May manage palaia</th>
                <th scope="col">
                  <span className="sr-only">Action</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {connections.map((connection) => (
                <tr key={connection.key}>
                  <th scope="row">
                    <span className="table__name">{connection.name}</span>
                    <span className="t-meta"> · {connection.how}</span>
                  </th>
                  <td className="table__secondary t-muted">{connection.profile ?? "–"}</td>
                  <td
                    className="table__secondary t-meta"
                    title={connection.lastUsed ? exactTime(connection.lastUsed) : undefined}
                  >
                    {connection.lastUsed ? timeAgo(connection.lastUsed) : "No request yet"}
                  </td>
                  <td>{connection.manages ? "Yes" : "No"}</td>
                  <td className="table__action">
                    {connection.manages ? (
                      <Button
                        size="sm"
                        onClick={() => void change(connection, false)}
                        loading={busy === connection.key}
                        aria-label={`Take back: ${connection.name}`}
                      >
                        Take back
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        onClick={() => setAsking(connection)}
                        disabled={busy !== null}
                        aria-label={`Allow: ${connection.name}`}
                      >
                        Allow
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error ? (
        <div className="card__body">
          <p className="field__error" role="alert">
            {error}
          </p>
        </div>
      ) : null}
      <ConfirmDialog
        open={asking !== null}
        onCancel={() => setAsking(null)}
        onConfirm={() => asking && void change(asking, true)}
        title={asking ? `Let ${asking.name} manage palaia?` : ""}
        confirmLabel="Allow"
        busy={busy !== null}
      >
        <p>
          Only allow this for an app you trust like yourself. It could change every setting and
          start every action this dashboard has, including installing updates and revoking other
          connections.
        </p>
        {asking?.how === "Signed in with your account" ? (
          <p className="t-sm t-muted">
            The app gets the permission the next time it renews its sign-in, within 15 minutes.
          </p>
        ) : null}
      </ConfirmDialog>
    </Card>
  );
}
