/**
 * Settings › AI tools (SPEC-701): Claude Code, Codex, Antigravity and Grok
 * Build on the palaia server — install them, sign in with your own account,
 * sign out. palaia never sees the sign-ins; each tool keeps its own.
 * Speaks the browser's language (issue 704).
 */
import { useState } from "react";

import { Button } from "../../components/Button";
import { PageHeader } from "../../components/PageHeader";
import { browserLocale, useMessages } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { aiToolsMessages } from "./AiTools.messages";
import { AiToolsPanel } from "./AiToolsPanel";
import { useAiTools } from "./useAiTools";

export function AiTools() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <AiToolsScreen />
    </LocaleProvider>
  );
}

function AiToolsScreen() {
  const t = useMessages(aiToolsMessages);
  const tools = useAiTools();
  return (
    <div className="stack narrow">
      <PageHeader
        back={{ to: "/settings", label: t.settings }}
        title={t.title}
        description={t.description}
        actions={
          tools.view?.available ? (
            <Button loading={tools.checking} onClick={() => void tools.checkAgain()}>
              {tools.checking ? t.checking : t.checkAgain}
            </Button>
          ) : undefined
        }
      />
      <p className="t-sm t-muted">{t.privacy}</p>
      <AiToolsPanel tools={tools} />
    </div>
  );
}
