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
import { useLocale, useMessages } from "../lib/i18n";
import { managePalaiaMessages } from "./ManagePalaiaCard.messages";
import type { ManageableConnection } from "./manageConnections";

export function ManagePalaiaCard({ connections }: { connections: ManageableConnection[] }) {
  const t = useMessages(managePalaiaMessages);
  const locale = useLocale();
  const toast = useToast();
  const [asking, setAsking] = useState<ManageableConnection | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function change(connection: ManageableConnection, allowed: boolean) {
    setBusy(connection.key);
    setError(null);
    try {
      await connection.allow(allowed);
      toast.show(allowed ? t.allowedToast(connection.name) : t.takenBackToast(connection.name));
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
        title={t.title}
        description={t.description}
      />
      {connections.length === 0 ? (
        <div className="card__body">
          <p className="t-sm t-muted">{t.noApp}</p>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="table table--flush">
            <thead>
              <tr>
                <th scope="col">{t.colConnection}</th>
                <th scope="col" className="table__secondary">
                  {t.colToolSet}
                </th>
                <th scope="col" className="table__secondary">
                  {t.colLastRequest}
                </th>
                <th scope="col">{t.colMay}</th>
                <th scope="col">
                  <span className="sr-only">{t.colAction}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {connections.map((connection) => (
                <tr key={connection.key}>
                  <th scope="row">
                    <span className="table__name">{connection.name}</span>
                    <span className="t-meta">
                      {" · "}
                      {connection.kind === "key" ? t.howKey : t.howSignIn}
                    </span>
                  </th>
                  <td className="table__secondary t-muted">{connection.profile ?? "–"}</td>
                  <td
                    className="table__secondary t-meta"
                    title={connection.lastUsed ? exactTime(connection.lastUsed, locale) : undefined}
                  >
                    {connection.lastUsed ? timeAgo(connection.lastUsed, undefined, locale) : t.noRequestYet}
                  </td>
                  <td>{connection.manages ? t.yes : t.no}</td>
                  <td className="table__action">
                    {connection.manages ? (
                      <Button
                        size="sm"
                        onClick={() => void change(connection, false)}
                        loading={busy === connection.key}
                        aria-label={t.takeBackLabel(connection.name)}
                      >
                        {t.takeBack}
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        onClick={() => setAsking(connection)}
                        disabled={busy !== null}
                        aria-label={t.allowLabel(connection.name)}
                      >
                        {t.allow}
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
        title={asking ? t.confirmTitle(asking.name) : ""}
        confirmLabel={t.allow}
        busy={busy !== null}
      >
        <p>{t.confirmText}</p>
        {asking?.kind === "signIn" ? (
          <p className="t-sm t-muted">{t.renewNote}</p>
        ) : null}
      </ConfirmDialog>
    </Card>
  );
}
