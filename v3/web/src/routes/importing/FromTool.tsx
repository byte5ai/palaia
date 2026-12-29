/**
 * Import, the page of one tool: exactly what that tool needs. A tool palaia
 * can read asks for its address, a chat app gets a question to paste there
 * and a place for its answer, every other one says how its export is made and
 * takes the file.
 */
import { useState } from "react";

import { Button, Callout, Card, CardBody, Disclosure, Field, LabeledInput } from "../../components";
import { docsUrl } from "../../lib/docs";
import { useLocale, useMessages } from "../../lib/i18n";
import { useCopy } from "../../lib/useCopy";
import { chatPrompt } from "./chatPrompts";
import { hostOf, useConnection } from "./connection";
import { FileDrop } from "./FileDrop";
import { importMessages } from "./messages";
import { toolStepsMessages } from "./toolSteps.messages";
import type { ImportSource, Tool } from "./tools";

export function FromTool({
  tool,
  maxSize,
  busy,
  onFile,
  onRead,
  onService,
}: {
  tool: Tool;
  maxSize: string;
  busy: boolean;
  onFile: (file: File) => void;
  onRead: (source: string, server: string) => void;
  onService: (source: string, address: string, accessKey: string) => void;
}) {
  const t = useMessages(importMessages);
  const live = tool.sources.find((source) => source.live);
  const prompt = chatPrompt(tool.id);
  if (prompt) return <FromChat tool={tool} prompt={prompt} busy={busy} onFile={onFile} />;
  const file = <FromFile tool={tool} maxSize={maxSize} busy={busy} onFile={onFile} />;
  if (!live) return file;
  return (
    <div className="stack stack--6">
      {live.live_kind === "api" ? (
        <ServiceForm tool={tool} source={live} busy={busy} onService={onService} />
      ) : (
        <ServerForm tool={tool} source={live} busy={busy} onRead={onRead} />
      )}
      <Disclosure summary={t.fileInstead}>{file}</Disclosure>
    </div>
  );
}

function ServerForm({
  tool,
  source,
  busy,
  onRead,
}: {
  tool: Tool;
  source: ImportSource;
  busy: boolean;
  onRead: (source: string, server: string) => void;
}) {
  const t = useMessages(importMessages);
  const [address, setAddress] = useState("");
  const [accessKey, setAccessKey] = useState("");
  const connection = useConnection({
    source: source.name,
    label: tool.name,
    onReady: (key) => onRead(source.name, key),
  });
  const waiting = busy || connection.busy;
  return (
    <Card>
      <CardBody>
        <form
          className="stack stack--4 narrow"
          onSubmit={(event) => {
            event.preventDefault();
            if (!waiting && hostOf(address)) void connection.connect(address, accessKey);
          }}
        >
          <LabeledInput
            label={t.addressLabel(tool.name)}
            hint={t.addressHint}
            type="url"
            inputMode="url"
            placeholder={source.example_url ?? ""}
            value={address}
            disabled={waiting}
            onChange={(event) => setAddress(event.target.value)}
          />
          <Disclosure summary={t.keySummary}>
            <LabeledInput
              label={t.keyLabel}
              hint={t.keyHint}
              optional
              type="password"
              autoComplete="new-password"
              value={accessKey}
              disabled={waiting}
              onChange={(event) => setAccessKey(event.target.value)}
            />
          </Disclosure>
          {connection.problem ? (
            <Callout tone="error" title={t.errorTitle} role="alert">
              {connection.problem}
            </Callout>
          ) : null}
          <div className="row row--wrap">
            <Button
              type="submit"
              variant="primary"
              disabled={waiting || !hostOf(address)}
              loading={connection.busy}
            >
              {connection.busy ? t.connecting : t.connectAndRead}
            </Button>
            <span className="t-sm t-muted">{t.copiesOnly(tool.name)}</span>
          </div>
        </form>
        {connection.dialog}
      </CardBody>
    </Card>
  );
}

function ServiceForm({
  tool,
  source,
  busy,
  onService,
}: {
  tool: Tool;
  source: ImportSource;
  busy: boolean;
  onService: (source: string, address: string, accessKey: string) => void;
}) {
  const t = useMessages(importMessages);
  const hosted = source.address ?? "";
  const [address, setAddress] = useState(hosted);
  const [accessKey, setAccessKey] = useState("");
  const complete = hostOf(address) !== "" && (!source.key_required || accessKey.trim() !== "");
  const addressField = (
    <LabeledInput
      label={t.addressLabel(tool.name)}
      hint={hosted ? t.hostedHint : t.serviceHint}
      type="url"
      inputMode="url"
      placeholder={source.example_url ?? ""}
      value={address}
      disabled={busy}
      onChange={(event) => setAddress(event.target.value)}
    />
  );
  return (
    <Card>
      <CardBody>
        <form
          className="stack stack--4 narrow"
          onSubmit={(event) => {
            event.preventDefault();
            if (complete && !busy) onService(source.name, address.trim(), accessKey);
          }}
        >
          {hosted ? null : addressField}
          <LabeledInput
            label={t.keyLabel}
            hint={t.serviceKeyHint(tool.name)}
            optional={!source.key_required}
            type="password"
            autoComplete="new-password"
            value={accessKey}
            disabled={busy}
            onChange={(event) => setAccessKey(event.target.value)}
          />
          {hosted ? <Disclosure summary={t.selfHosted}>{addressField}</Disclosure> : null}
          <div className="row row--wrap">
            <Button type="submit" variant="primary" disabled={busy || !complete}>
              {t.connectAndRead}
            </Button>
            <span className="t-sm t-muted">{t.copiesOnly(tool.name)}</span>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}

function FromChat({
  tool,
  prompt,
  busy,
  onFile,
}: {
  tool: Tool;
  prompt: string;
  busy: boolean;
  onFile: (file: File) => void;
}) {
  const t = useMessages(importMessages);
  const copy = useCopy();
  const [answer, setAnswer] = useState("");
  return (
    <Card>
      <CardBody>
        <ol className="import-steps">
          <li>
            <h2 className="t-strong">{t.chatAskTitle(tool.name)}</h2>
            <p className="t-sm t-muted">{t.chatAskText}</p>
            <Button
              variant={answer ? "secondary" : "primary"}
              onClick={() => void copy(prompt, { copied: t.copied, failed: t.copyFailed })}
            >
              {t.chatCopy}
            </Button>
            <Disclosure summary={t.chatShow}>
              <pre className="snippet snippet--block import-prompt">{prompt}</pre>
            </Disclosure>
          </li>
          <li>
            <h2 className="t-strong">{t.chatAnswerTitle}</h2>
            <Field label={t.chatAnswerLabel(tool.name)} hint={t.chatAnswerHint}>
              <textarea
                className="input"
                rows={8}
                value={answer}
                disabled={busy}
                onChange={(event) => setAnswer(event.target.value)}
              />
            </Field>
            <Button
              variant={answer ? "primary" : "secondary"}
              disabled={busy || !answer.trim()}
              onClick={() =>
                onFile(new File([answer], `${tool.id}-memory.txt`, { type: "text/plain" }))
              }
            >
              {t.toPreview}
            </Button>
          </li>
        </ol>
      </CardBody>
    </Card>
  );
}

function FromFile({
  tool,
  maxSize,
  busy,
  onFile,
}: {
  tool: Tool;
  maxSize: string;
  busy: boolean;
  onFile: (file: File) => void;
}) {
  const t = useMessages(importMessages);
  const how = useMessages(toolStepsMessages);
  const locale = useLocale();
  const known: Record<string, readonly string[]> = {
    notion: how.notion,
    obsidian: how.obsidian,
    evernote: how.evernote,
    bear: how.bear,
    joplin: how.joplin,
    logseq: how.logseq,
    roam: how.roam,
    foam: how.folder,
    dendron: how.folder,
    markdown: how.folder,
    "basic-memory": how.folder,
  };
  const steps = known[tool.id];
  return (
    <div className="stack stack--4">
      {steps ? (
        <Card>
          <CardBody>
            <ol className="import-steps">
              {steps.map((step) => (
                <li key={step}>
                  <p>{step}</p>
                </li>
              ))}
            </ol>
          </CardBody>
        </Card>
      ) : (
        <p>
          {how.other(tool.name)}{" "}
          <a href={docsUrl("/bring-your-memory/#every-source", locale)} target="_blank" rel="noreferrer">
            {how.guide}
          </a>
        </p>
      )}
      <FileDrop
        title={t.dropTitle}
        text={t.dropTool(maxSize)}
        disabled={busy}
        onFile={onFile}
      />
    </div>
  );
}
