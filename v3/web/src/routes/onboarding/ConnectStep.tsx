/**
 * Connect an AI app (issue 565): the apps the owner actually uses, by the
 * goal they chose — ChatGPT and the Claude app (Mac, Windows, phones and
 * claude.ai share custom connectors) through cloud access, and apps on
 * their own computers (the Claude Desktop extension, Claude Code, Codex …)
 * over the private network. A cloud connector is offered as ready only once
 * cloud access works; before that it says what is missing, and choosing it
 * never quietly turns into a different app.
 */
import { type MouseEvent, useState } from "react";

import { AddToClaudeButton } from "../../components/AddToClaudeButton";
import { Button, IconButton } from "../../components/Button";
import { Card, CardBody } from "../../components/Card";
import { ConnectPanel } from "../../components/ConnectPanel";
import { StatusPill } from "../../components/StatusPill";
import { StepperPanel } from "../../components/Stepper";
import type { SetupStatus } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import {
  desktopSignInIssuer,
  type DownloadClient,
  type GuidedClient,
  type NotYetClient,
  whenToUse,
  wizardClients,
} from "../../lib/clients";
import { clientMessages, clientText } from "../../lib/clients.messages";
import { nearbyCode } from "../../lib/clipboard";
import { saveBlob } from "../../lib/download";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { useCopy } from "../../lib/useCopy";
import { ArrowRightIcon, CheckIcon, CopyIcon } from "../../shell/icons";
import { connectStepMessages } from "./ConnectStep.messages";
import { goalOf } from "./steps";

type Pick = NotYetClient | GuidedClient | DownloadClient;
type Texts = (typeof connectStepMessages.byLocale)["en"];

/** How to add the address in each cloud app. ChatGPT's come from OpenAI's
 * help center (CHATGPT_PLANS_SOURCE): custom MCP servers are added under
 * Plugins on the web, without developer mode. */
function connectSteps(t: Texts): Record<string, readonly string[]> {
  return { "claude-ai": t.claudeSteps, chatgpt: t.chatgptSteps };
}

export function ConnectStep({
  status,
  onDone,
  onWantCloud,
}: {
  status: SetupStatus;
  onDone: () => Promise<void>;
  onWantCloud: () => Promise<void>;
}) {
  const t = useMessages(connectStepMessages);
  const ct = useMessages(clientMessages);
  const goal = goalOf(status);
  const { cloud, local } = wizardClients();
  const ordered: Pick[] =
    goal === "cloud" ? [...cloud, ...local] : [...local, ...cloud];
  // Without cloud access the cloud apps can't connect, so one that works
  // without it is preselected (issue 1399).
  const [picked, setPicked] = useState<string>(
    (status.cloud_ready ? ordered[0]! : (local[0] ?? ordered[0]!)).id,
  );
  const client = ordered.find((c) => c.id === picked) ?? ordered[0]!;
  const profile = status.profiles.includes("default")
    ? "default"
    : (status.profiles[0] ?? "default");

  const issuer = client.kind === "guided" && client.desktopSetup
    ? desktopSignInIssuer(status)
    : status.cloud_ready ? status.issuer : null;

  // Without a first request the step is not done, so moving on means
  // "later": saved on the hub, or the wizard would open this step again.
  async function finish() {
    if (!status.client_connected) {
      await api.updateSetup({ skipped: [...status.skipped, "client"] });
    }
    await onDone();
  }

  return (
    <StepperPanel
      title={t.title}
      description={t.description}
      primary={
        // One filled button per view: until the first request arrives it is
        // the selected app's own action (download, create access key), and
        // moving on is the secondary way out.
        status.client_connected ? (
          <Button variant="primary" size="lg" onClick={() => void finish()}>
            {t.continue}
            <ArrowRightIcon className="icon--sm" />
          </Button>
        ) : (
          <Button size="lg" onClick={() => void finish()}>
            {t.skipForNow}
          </Button>
        )
      }
    >
      <div className="clientgrid" role="radiogroup" aria-label={t.appGroup}>
        {ordered.map((item) => {
          const needsCloud = item.kind === "notYet" && !status.cloud_ready;
          return (
            <button
              type="button"
              role="radio"
              aria-checked={item.id === client.id}
              key={item.id}
              className={[
                "clientcard",
                item.id === client.id ? "clientcard--on" : "",
                needsCloud ? "clientcard--later" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              onClick={() => setPicked(item.id)}
            >
              <span className="clientcard__name">
                {clientText(
                  item.kind === "guided" ? (item.desktopSetup?.label ?? item.name) : item.name,
                  ct,
                )}
              </span>
              <span className="t-sm t-muted">
                {item.kind === "notYet"
                  ? needsCloud
                    ? t.needsCloud
                    : t.throughCloud
                  : item.kind === "download"
                    ? t.downloadTheExtension
                    : item.desktopSetup
                      ? t.onPrivateNetwork
                      : clientText(item.estimate, ct)}
              </span>
              {/* Issue 734: when this card is the right one. */}
              <span className="t-sm t-muted">
                {clientText(whenToUse(item, status.cloud_ready), ct)}
              </span>
            </button>
          );
        })}
      </div>

      {client.kind === "notYet" ? (
        <CloudConnector
          client={client}
          status={status}
          profile={profile}
          onWantCloud={onWantCloud}
          onChooseDesktop={() => setPicked("codex")}
        />
      ) : client.kind === "download" ? (
        <ExtensionDownload client={client} profile={profile} signIn={status.sign_in_active} />
      ) : (
        <ConnectPanel
          key={client.id}
          client={client}
          defaultProfile={profile}
          // Issue 703: an app that can sign in does so once cloud access
          // works (an https sign-in address, an owner, a tool set).
          signInIssuer={issuer}
        />
      )}

      {/* Issue 703: the panel above has its own status line, tied to its
          key or sign-in; this one (any app's first request) is for the
          cloud apps and the extension, which have none. A cloud app
          without cloud access can't send one, so nothing waits for it. */}
      {client.kind === "download" ||
      (client.kind === "notYet" && (status.cloud_ready || status.client_connected)) ? (
        <p className="ob__connected" role="status">
          {status.client_connected ? (
            <>
              <StatusPill tone="ok">{t.connected}</StatusPill>
              {t.receivedFirst}
            </>
          ) : (
            <>
              <StatusPill tone="info">{t.waiting}</StatusPill>
              {t.waitingText}
            </>
          )}
        </p>
      ) : null}
    </StepperPanel>
  );
}

function CloudConnector({
  client,
  status,
  profile,
  onWantCloud,
  onChooseDesktop,
}: {
  client: NotYetClient;
  status: SetupStatus;
  profile: string;
  onWantCloud: () => Promise<void>;
  onChooseDesktop: () => void;
}) {
  const t = useMessages(connectStepMessages);
  const ct = useMessages(clientMessages);
  const copy = useCopy();
  const [copied, setCopied] = useState(false);
  const chatgpt = client.id === "chatgpt";
  const desktopOption = chatgpt ? (
    <div className="stack stack--2">
      <p>{ct.chatgptDesktopHint}</p>
      <div>
        <Button onClick={onChooseDesktop}>{ct.chatgptDesktopLabel}</Button>
      </div>
    </div>
  ) : null;
  if (!status.cloud_ready || !status.issuer) {
    return (
      <Card>
        <CardBody className="stack stack--3">
          {desktopOption}
          <p>{t.needsCloudText(chatgpt ? t.chatgptWeb : client.name)}</p>
          {chatgpt ? <p className="t-sm t-muted">{clientText(client.planNote, ct)}</p> : null}
          <div>
            <Button variant="primary" onClick={() => void onWantCloud()}>
              {t.turnOnCloud}
            </Button>
          </div>
        </CardBody>
      </Card>
    );
  }
  const connect = client.oauthConnect?.(status.issuer, profile, ct);
  if (!connect) return null;
  const steps = connectSteps(t)[client.id] ?? [connect.note];
  const copyAddress = (event: MouseEvent<HTMLButtonElement>) =>
    void copy(connect.url, {
      copied: t.addressCopied,
      failed: t.addressCopyFailed,
      select: nearbyCode(event.currentTarget),
    }).then((outcome) => setCopied(outcome === "copied"));
  return (
    <Card>
      <CardBody className="stack stack--3">
        {desktopOption}
        {connect.installLink ? (
          <>
            <div>
              <AddToClaudeButton href={connect.installLink} />
            </div>
            <p className="t-sm t-muted">{t.opensClaude}</p>
          </>
        ) : null}
        <div className="snippet snippet--wrap">
          <code>{connect.url}</code>
          <IconButton title={copied ? t.copied : t.copy} onClick={copyAddress}>
            {copied ? <CheckIcon className="icon" /> : <CopyIcon className="icon" />}
          </IconButton>
        </div>
        {/* Issue 734: the address ends in the tool set, not a memory's name. */}
        <p className="t-sm t-muted">{ct.toolSetAddress(profile)}</p>
        <ol className="numbered">
          {steps.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
        <p className="t-sm t-muted">{clientText(client.planNote, ct)}</p>
      </CardBody>
    </Card>
  );
}

function ExtensionDownload({
  client,
  profile,
  signIn,
}: {
  client: DownloadClient;
  profile: string;
  /** Issue 1059: with palaia's sign-in on, the extension has no key in it
   * and signs in in the browser instead (`mcpb/routes.py`). */
  signIn: boolean;
}) {
  const t = useMessages(connectStepMessages);
  const locale = useLocale();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function download() {
    setBusy(true);
    setError(null);
    try {
      const file = await api.downloadFile(client.downloadUrl("", profile));
      saveBlob(file.blob, file.filename ?? "palaia.mcpb");
    } catch (err) {
      setError(describeApiError(err, locale));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <CardBody className="stack stack--3">
        <ol className="numbered">
          <li>{t.extensionDownload}</li>
          <li>{signIn ? t.extensionOpenSignIn : t.extensionOpen}</li>
          <li>{signIn ? t.extensionInstallSignIn : t.extensionInstall}</li>
        </ol>
        <p className="t-sm t-muted">{t.extensionWhere}</p>
        <div>
          <Button variant="primary" onClick={() => void download()} loading={busy}>
            {busy ? t.preparing : t.downloadExtension}
          </Button>
        </div>
        {error ? <p className="field__error">{error}</p> : null}
      </CardBody>
    </Card>
  );
}
