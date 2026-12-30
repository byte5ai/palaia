/**
 * Settings › About: which palaia this is, and how the owner signs in to this
 * dashboard (SPEC-204 #4: in words a non-developer reads, "Sign in with
 * GitHub", never a protocol name). Updates have their own area, Settings ›
 * Updates (SPEC-501 amendment 2026-12-09).
 */
import { useEffect, useState } from "react";

import {
  Card,
  CardHeader,
  ErrorState,
  ListRow,
  LoadingState,
  PageHeader,
  StatusPill,
} from "../../components";
import type { InfoResponse, SignInInfo } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { docsUrl } from "../../lib/docs";
import { useLocale, useMessages } from "../../lib/i18n";
import { __version__ } from "../../version";
import { aboutMessages } from "./About.messages";
import { settingsHubMessages } from "./SettingsHub.messages";

type AboutText = ReturnType<typeof useMessages<(typeof aboutMessages.byLocale)["en"]>>;

function signInSummary(
  signIn: SignInInfo,
  t: AboutText,
): { label: string; detail: string } {
  if (signIn.method === "idp" && signIn.provider_name) {
    return { label: t.signInWith(signIn.provider_name), detail: t.idpDetail };
  }
  if (signIn.method === "password") {
    return { label: t.signInPassword, detail: t.passwordDetail };
  }
  return { label: t.noSignIn, detail: t.noSignInDetail };
}

export function About() {
  const t = useMessages(aboutMessages);
  const locale = useLocale();
  const header = <PageHeader title={t.title} back={{ to: "/settings", label: t.settings }} />;
  const [info, setInfo] = useState<InfoResponse | null | undefined>(undefined);
  // Issue 1364: an account exists, but does the dashboard ask for it?
  const [owner, setOwner] = useState<boolean | null>(null);
  const [attempt, setAttempt] = useState(0);
  const tHub = useMessages(settingsHubMessages);

  useEffect(() => {
    let cancelled = false;
    api
      .ownerAccount()
      .then((value) => {
        if (!cancelled) setOwner(value.configured);
      })
      .catch(() => {
        if (!cancelled) setOwner(null);
      });
    api
      .info()
      .then((value) => {
        if (!cancelled) setInfo(value);
      })
      .catch(() => {
        if (!cancelled) setInfo(null);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  if (info === undefined) {
    return (
      <div className="stack narrow">
        {header}
        <LoadingState label={t.loading} />
      </div>
    );
  }
  if (info === null) {
    return (
      <div className="stack narrow">
        {header}
        <ErrorState title={t.loadFailedTitle} onRetry={() => setAttempt((n) => n + 1)}>
          {t.loadFailedText}
        </ErrorState>
      </div>
    );
  }

  const signIn = (info as { sign_in?: SignInInfo }).sign_in ?? null;
  const accountUnused = signIn !== null && !signIn.required && owner === true;
  const version = typeof info.version === "string" ? info.version : __version__;

  return (
    <div className="stack narrow">
      {header}
      <Card>
        <CardHeader title={t.versionTitle} />
        <ListRow
          to="/settings/updates"
          title={`palaia ${version}`}
          description={t.updatesDescription}
        />
        <div className="card__foot">
          <a href={docsUrl("/", locale)} target="_blank" rel="noreferrer">
            {t.documentation}
          </a>
        </div>
      </Card>

      <Card>
        <CardHeader
          title={t.signInTitle}
          actions={
            accountUnused ? (
              <StatusPill tone="warn">{tHub.off}</StatusPill>
            ) : signIn ? (
              <StatusPill tone={signIn.method === "none" ? "warn" : "ok"}>
                {signIn.method === "none" ? t.notSetUp : t.setUp}
              </StatusPill>
            ) : undefined
          }
        />
        {accountUnused ? (
          <ListRow to="/settings/access" title={tHub.signInOff} description={t.accountUnused} />
        ) : signIn ? (
          <ListRow
            title={signInSummary(signIn, t).label}
            description={
              <>
                {signInSummary(signIn, t).detail}{" "}
                {signIn.required ? t.signInRequired : t.signInNotRequired}
              </>
            }
          />
        ) : (
          <ListRow title={t.noSignIn} description={t.noSignInShort} />
        )}
      </Card>
    </div>
  );
}
