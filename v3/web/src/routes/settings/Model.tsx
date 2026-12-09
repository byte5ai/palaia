/**
 * Settings › Model (SPEC-701 "Choosing"): which model the curator and
 * consolidation use — an AI tool on the palaia server with the person's own
 * subscription, an API key billed per use, or none. Speaks the browser's
 * language (issue 704).
 */
import { useState } from "react";

import { Button, LinkButton } from "../../components/Button";
import { Callout } from "../../components/Callout";
import { Card } from "../../components/Card";
import { PageHeader } from "../../components/PageHeader";
import { useToast } from "../../components/Toast";
import { describeApiError } from "../../lib/errors";
import { browserLocale, useLocale, useMessages } from "../../lib/i18n";
import { LocaleProvider } from "../../lib/LocaleProvider";
import { modelMessages } from "./Model.messages";
import { ModelChooser } from "./ModelChooser";
import { useAiTools } from "./useAiTools";
import { useModel } from "./useModel";

export function Model() {
  const [locale] = useState(() => browserLocale());
  return (
    <LocaleProvider locale={locale}>
      <ModelScreen />
    </LocaleProvider>
  );
}

function ModelScreen() {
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
              onSaved={(saved) => {
                setModel(saved);
                toast.show(t.saved);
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
