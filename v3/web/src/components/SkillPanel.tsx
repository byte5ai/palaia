/**
 * The skill half of connecting an AI app (SPEC-207 #3).
 *
 * Connecting gives an app palaia's tools; a skill teaches it to use them —
 * look things up before answering, save what is worth keeping. One skill is
 * the recommendation (palaia-memory); the others sit under "More skills".
 * Everything is collapsed: the connect flow above is the task, this is the
 * next layer (report §3.5). An app that cannot load a skill gets the reason
 * instead of a download it cannot use.
 *
 * Copy hands over the SKILL.md verbatim; download hands over the same bytes
 * as a file.
 */
import { useEffect, useMemo } from "react";

import { useLocale, useMessages } from "../lib/i18n";
import type { SkillPackage } from "../lib/skills";
import { SKILLS } from "../lib/skills";
import { skillAudience, skillSupportIn } from "../lib/skills.messages";
import { useCopy } from "../lib/useCopy";
import { CopyIcon } from "../shell/icons";
import { Button } from "./Button";
import { Card, CardBody, CardHeader } from "./Card";
import { Disclosure } from "./Disclosure";
import { skillPanelMessages } from "./SkillPanel.messages";
import { StatusPill } from "./StatusPill";

const RECOMMENDED = "palaia-memory";

function SkillDownload({ skill }: { skill: SkillPackage }) {
  const t = useMessages(skillPanelMessages);
  // An object URL so the file arrives with a real name; revoked on unmount.
  const href = useMemo(
    () => URL.createObjectURL(new Blob([skill.source], { type: "text/markdown" })),
    [skill.source],
  );
  useEffect(() => () => URL.revokeObjectURL(href), [href]);
  return (
    <a className="btn btn--sm" href={href} download="SKILL.md">
      {t.download}
    </a>
  );
}

function SkillActions({ skill }: { skill: SkillPackage }) {
  const t = useMessages(skillPanelMessages);
  const copyText = useCopy();
  function copy() {
    // The skill text sits in a closed disclosure: nothing visible to select.
    void copyText(skill.source, { copied: t.copied, failed: t.copyFailed });
  }
  return (
    <div className="stack stack--3">
      <div className="row row--wrap">
        <Button size="sm" onClick={copy}>
          <CopyIcon className="icon--sm" />
          {t.copy}
        </Button>
        <SkillDownload skill={skill} />
      </div>
      <Disclosure summary={t.showText}>
        <div className="snippet snippet--block">
          <code>{skill.source}</code>
        </div>
      </Disclosure>
    </div>
  );
}

export function SkillPanel({ clientId, clientName }: { clientId: string; clientName: string }) {
  const t = useMessages(skillPanelMessages);
  const locale = useLocale();
  const support = skillSupportIn(clientId, locale);
  const recommended = SKILLS.find((skill) => skill.slug === RECOMMENDED) ?? SKILLS[0]!;
  const others = SKILLS.filter((skill) => skill !== recommended);

  if (support.kind === "unsupported") {
    return (
      <Card>
        <CardHeader
          title={t.title}
          description={t.cantLoad(clientName)}
          actions={<StatusPill tone="neutral">{t.notAvailable}</StatusPill>}
        />
        <CardBody>
          <p className="t-sm t-muted">{support.reason}</p>
        </CardBody>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        title={t.recommended}
        description={t.teaches(clientName)}
      />
      <CardBody className="stack stack--4">
        <Disclosure summary={t.install}>
          {support.kind === "unknown" ? (
            <p>{support.note}</p>
          ) : (
            <div className="stack stack--3">
              <p className="t-strong">{support.install.headline}</p>
              <ol className="numbered">
                {support.install.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
              {support.install.command ? (
                <div className="snippet snippet--wrap">
                  <code>{support.install.command}</code>
                </div>
              ) : null}
            </div>
          )}
          <p className="t-strong">{recommended.slug}</p>
          <SkillActions skill={recommended} />
        </Disclosure>
        <Disclosure summary={t.moreSkills}>
          {others.map((skill) => (
            <div key={skill.slug} className="stack stack--2">
              <p className="t-strong">{skill.slug}</p>
              <p>{skillAudience(skill, locale)}</p>
              <SkillActions skill={skill} />
            </div>
          ))}
        </Disclosure>
      </CardBody>
    </Card>
  );
}
