/**
 * Settings › Model (SPEC-701 "Choosing"): which model the curator and
 * consolidation use — an AI tool on the palaia server with the person's own
 * subscription, an API key billed per use, or none. Speaks the browser's
 * language (issue 704).
 */

import { Button, LinkButton } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { Card } from "../../components/Card";
import { PageHeader } from "../../components/PageHeader";
import { useToast } from "../../components/Toast";
import { api } from "../../lib/api/client";
import { describeApiError } from "../../lib/errors";
import { useLocale, useMessages } from "../../lib/i18n";
import { modelMessages } from "./Model.messages";
import { ModelChooser } from "./ModelChooser";
import { useAiTools } from "./useAiTools";
import { useModel } from "./useModel";

/** Choosing "none" here answers "Don't tidy up" (issue 1221), as it does
 * in the first-run setup, so the Overview stops asking. Best effort: when
 * it fails, the Overview just asks once more. */
async function recordDecline(): Promise<void> {
  try {
    const setup = await api.setupStatus();
    if (!setup.skipped.includes("model")) {
      await api.updateSetup({ skipped: [...setup.skipped, "model"] });
    }
  } catch {
    // the choice itself is saved; only the Overview's question comes back
  }
}

export function Model() {
  const t = useMessages(modelMessages);
  const locale = useLocale();
  const toast = useToast();
  const tools = useAiTools();
  const { model, setModel, error, load } = useModel();

  return (
    <div className="stack narrow">
      <PageHeader back={{ to: "/settings", label: t.settings }} title={t.title} description={t.description} />
      {model ? (
        <Card>
          <div className="settings-body">
            <ModelChooser
              model={model}
              tools={tools}
              toolsAction={
                <LinkButton size="sm" variant="plain" to="/settings/ai-tools">
                  {t.manageTools}
                </LinkButton>
              }
              onSaved={async (saved) => {
                setModel(saved);
                toast.show(t.saved);
                if (saved.choice === "none") await recordDecline();
              }}
            />
          </div>
        </Card>
      ) : error ? (
        <Callout
          tone="error"
          title={t.loadFailed}
          actions={<Button onClick={() => void load()}>{t.tryAgain}</Button>}
        >
          <p>{describeApiError(error, locale)}</p>
        </Callout>
      ) : (
        <p className="t-muted" role="status">
          {t.loading}
        </p>
      )}
    </div>
  );
}
