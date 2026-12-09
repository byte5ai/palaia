/**
 * The setup's model step (SPEC-701 "Choosing", SPEC-702 "The user
 * decides"): the AI tools on the palaia server first, with a way to install
 * or sign in to one right here; then an API key; then no model. Every one
 * of them is an answer, so a palaia without AI tools on its server is never
 * stuck here.
 */
import { useState } from "react";

import { Button } from "../../components/Button";
import { StepperPanel } from "../../components/Stepper";
import type { ModelView, SetupStatus } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { AiToolsPanel } from "../settings/AiToolsPanel";
import { ModelChooser } from "../settings/ModelChooser";
import { useAiTools } from "../settings/useAiTools";
import { modelStepMessages } from "./ModelStep.messages";

export function ModelStep({
  status,
  model,
  onDone,
}: {
  status: SetupStatus;
  model: ModelView;
  onDone: (saved: ModelView) => Promise<void>;
}) {
  const t = useMessages(modelStepMessages);
  const tools = useAiTools();
  const [manage, setManage] = useState(false);

  async function saved(next: ModelView) {
    // "No model" leaves the hub's setting as it is, so the hub also keeps
    // that this question was answered.
    if (next.choice === "none" && !status.skipped.includes("model")) {
      await api.updateSetup({ skipped: [...status.skipped, "model"] });
    }
    await onDone(next);
  }

  return (
    <StepperPanel title={t.title} description={t.description}>
      <ModelChooser
        model={model}
        tools={tools}
        requireAnswer
        saveLabel={t.continue}
        onSaved={saved}
        toolsAction={
          <Button
            size="sm"
            variant="plain"
            aria-expanded={manage}
            onClick={() => setManage((open) => !open)}
          >
            {manage ? t.hideTools : t.manageTools}
          </Button>
        }
        toolsPanel={manage ? <AiToolsPanel tools={tools} modelLink={false} /> : null}
      />
    </StepperPanel>
  );
}
