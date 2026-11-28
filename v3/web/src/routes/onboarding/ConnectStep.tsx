/**
 * Connect an AI app (issue 565): the apps the owner actually uses, by the
 * goal they chose — ChatGPT and the Claude app (Mac, Windows, phones and
 * claude.ai share custom connectors) through cloud access, and apps on
 * their own computers (the Claude Desktop extension, Claude Code, Codex …)
 * over the private network. A cloud connector is offered as ready only once
 * cloud access works; before that it says what is missing, and choosing it
 * never quietly turns into a different app.
 */
import { useState } from "react";

import { AddToClaudeButton } from "../../components/AddToClaudeButton";
import { Button } from "../../components/Button";
import { Card, CardBody } from "../../components/Card";
import { ConnectPanel } from "../../components/ConnectPanel";
import { StatusPill } from "../../components/StatusPill";
import { StepperPanel } from "../../components/Stepper";
import type { SetupStatus } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import {
  CHATGPT_DESKTOP_HINT,
  CHATGPT_DESKTOP_LABEL,
  type DownloadClient,
  type GuidedClient,
  type NotYetClient,
  wizardClients,
} from "../../lib/clients";
import { saveBlob } from "../../lib/download";
import { describeApiError } from "../../lib/errors";
import { ArrowRightIcon, CopyIcon } from "../../shell/icons";
import { goalOf } from "./steps";

type Pick = NotYetClient | GuidedClient | DownloadClient;

const CONNECT_STEPS: Record<string, string[]> = {
  "claude-ai": [
    "In the Claude app or on claude.ai, open Settings → Connectors.",
    "Choose Add custom connector, name it palaia and paste the address.",
    "Click Connect, sign in with your palaia account and allow access.",
  ],
  // OpenAI's help center (CHATGPT_PLANS_SOURCE): custom
  // MCP servers are added under Plugins on the web, without developer mode.
  chatgpt: [
    "On chatgpt.com (not the phone app), open Plugins, click +, then Add custom MCP server.",
    "Name it palaia, paste this address, choose OAuth and tick I understand and want to continue.",
    "Click Create as a plugin, sign in with your palaia account, allow access, then install it.",
  ],
};

export function ConnectStep({
  status,
  onDone,
  onWantCloud,
}: {
  status: SetupStatus;
  onDone: () => Promise<void>;
  onWantCloud: () => Promise<void>;
}) {
  const goal = goalOf(status);
  const { cloud, local } = wizardClients();
  const ordered: Pick[] =
    goal === "cloud" ? [...cloud, ...local] : [...local, ...cloud];
  const [picked, setPicked] = useState<string>(ordered[0]!.id);
  const client = ordered.find((c) => c.id === picked) ?? ordered[0]!;
  const profile = status.profiles.includes("default")
    ? "default"
    : (status.profiles[0] ?? "default");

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
      title="Connect your AI app"
      description="Pick an app to connect first. You can add more later."
      primary={
        // One filled button per view: until the first request arrives it is
        // the selected app's own action (download, create access key), and
        // moving on is the secondary way out.
        status.client_connected ? (
          <Button variant="primary" size="lg" onClick={() => void finish()}>
            Continue
            <ArrowRightIcon className="icon--sm" />
          </Button>
        ) : (
          <Button size="lg" onClick={() => void finish()}>
            Skip for now
          </Button>
        )
      }
    >
      <div className="clientgrid" role="radiogroup" aria-label="AI app">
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
                {item.kind === "guided" ? item.desktopSetup?.label ?? item.name : item.name}
              </span>
              <span className="t-sm t-muted">
                {item.kind === "notYet"
                  ? needsCloud
                    ? "Needs cloud access"
                    : "Through cloud access"
                  : item.kind === "download"
                    ? "Download the extension"
                    : item.desktopSetup ? "On your private network" : item.estimate}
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
        <ExtensionDownload client={client} profile={profile} />
      ) : (
        <ConnectPanel key={client.id} client={client} defaultProfile={profile} />
      )}

      <p className="ob__connected" role="status">
        {status.client_connected ? (
          <>
            <StatusPill tone="ok">Connected</StatusPill>
            palaia received the first request.
          </>
        ) : (
          <>
            <StatusPill tone="info">Waiting</StatusPill>
            Waiting for the first request from your AI app…
          </>
        )}
      </p>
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
  const [copied, setCopied] = useState(false);
  const chatgpt = client.id === "chatgpt";
  const desktopOption = chatgpt ? (
    <div className="stack stack--2">
      <p>{CHATGPT_DESKTOP_HINT}</p>
      <div>
        <Button onClick={onChooseDesktop}>{CHATGPT_DESKTOP_LABEL}</Button>
      </div>
    </div>
  ) : null;
  if (!status.cloud_ready || !status.issuer) {
    return (
      <Card>
        <CardBody className="stack stack--3">
          {desktopOption}
          <p>
            {chatgpt ? "ChatGPT on the web" : client.name} connects from the internet, so it needs
            cloud access. Your dashboard stays on your private network either way.
          </p>
          {chatgpt ? <p className="t-sm t-muted">{client.planNote}</p> : null}
          <div>
            <Button variant="primary" onClick={() => void onWantCloud()}>
              Turn on cloud access
            </Button>
          </div>
        </CardBody>
      </Card>
    );
  }
  const connect = client.oauthConnect?.(status.issuer, profile);
  if (!connect) return null;
  const steps = CONNECT_STEPS[client.id] ?? [connect.note];
  return (
    <Card>
      <CardBody className="stack stack--3">
        {desktopOption}
        {connect.installLink ? (
          <>
            <div>
              <AddToClaudeButton href={connect.installLink} />
            </div>
            <p className="t-sm t-muted">
              Opens Claude with the name and address filled in; check them and
              click Add. Or add it by hand with this address:
            </p>
          </>
        ) : null}
        <div className="snippet snippet--wrap">
          <code>{connect.url}</code>
          <Button
            size="sm"
            onClick={() =>
              void navigator.clipboard
                ?.writeText(connect.url)
                .then(() => setCopied(true))
                .catch(() => setCopied(false))
            }
          >
            <CopyIcon className="icon--sm" />
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
        <ol className="numbered">
          {steps.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
        <p className="t-sm t-muted">{client.planNote}</p>
      </CardBody>
    </Card>
  );
}

function ExtensionDownload({
  client,
  profile,
}: {
  client: DownloadClient;
  profile: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function download() {
    setBusy(true);
    setError(null);
    try {
      const file = await api.downloadFile(client.downloadUrl("", profile));
      saveBlob(file.blob, file.filename ?? "palaia.mcpb");
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <CardBody className="stack stack--3">
        <ol className="numbered">
          <li>Download the palaia extension for Claude Desktop.</li>
          <li>
            Open the file. Claude Desktop shows palaia's address and a new
            access key.
          </li>
          <li>Click Install.</li>
        </ol>
        <p className="t-sm t-muted">
          For a computer on your private network. For the Claude app on your
          phone, use cloud access with the Claude connector.
        </p>
        <div>
          <Button variant="primary" onClick={() => void download()} loading={busy}>
            {busy ? "Preparing…" : "Download extension"}
          </Button>
        </div>
        {error ? <p className="field__error">{error}</p> : null}
      </CardBody>
    </Card>
  );
}
