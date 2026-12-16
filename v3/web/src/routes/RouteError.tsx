/**
 * What the router shows when a URL matches nothing, or a screen throws
 * while rendering (issue 379) — inside the shell when the shell itself is
 * fine, in palaia's own words, with a way on.
 */
import { isRouteErrorResponse, useRouteError } from "react-router-dom";

import { Button, Disclosure, EmptyState, LinkButton } from "../components";
import { useMessages } from "../lib/i18n";
import { ErrorIcon, HomeIcon } from "../shell/icons";
import { routeErrorMessages } from "./RouteError.messages";

export function NotFound() {
  const t = useMessages(routeErrorMessages);
  return (
    <EmptyState
      mark={<HomeIcon className="icon icon--xl" />}
      title={t.notFoundTitle}
      actions={
        <LinkButton variant="primary" to="/">
          {t.goToOverview}
        </LinkButton>
      }
    >
      {t.notFoundText}
    </EmptyState>
  );
}

export function RouteError() {
  const t = useMessages(routeErrorMessages);
  const error = useRouteError();
  if (isRouteErrorResponse(error) && error.status === 404) return <NotFound />;

  const detail =
    error instanceof Error
      ? error.message
      : isRouteErrorResponse(error)
        ? `${error.status} ${error.statusText}`.trim()
        : "";

  return (
    <div className="stack">
      <EmptyState
        mark={<ErrorIcon className="icon icon--xl" />}
        title={t.errorTitle}
        actions={
          <>
            <Button variant="primary" onClick={() => window.location.reload()}>
              {t.reload}
            </Button>
            <LinkButton to="/">{t.goToOverview}</LinkButton>
          </>
        }
      >
        {t.errorText}
      </EmptyState>
      {detail ? (
        <div className="narrow narrow--center">
          <Disclosure summary={t.showDetails}>
            <p className="t-mono">{detail}</p>
          </Disclosure>
        </div>
      ) : null}
    </div>
  );
}
