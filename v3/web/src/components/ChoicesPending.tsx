import type { ReactNode } from "react";

import { useMessages } from "../lib/i18n";
import type { Load } from "../lib/useList";
import { Button } from "./Button";
import { LoadingState } from "./EmptyState";
import { Field } from "./Field";
import { sharedComponentsMessages } from "./SharedComponents.messages";

/** Stands in for a field whose choices are not there yet or could not be
 * loaded, so neither looks like an empty list (issue 1362). */
export function ChoicesPending({
  label,
  load,
  onRetry,
}: {
  label: ReactNode;
  load: Load<unknown>;
  onRetry: () => void;
}) {
  const t = useMessages(sharedComponentsMessages);
  return (
    <Field label={label}>
      {load.state === "error" ? (
        <div className="row row--wrap" role="alert">
          <span className="field__error">
            {t.choicesFailed} {load.error}
          </span>
          <Button size="sm" onClick={onRetry}>
            {t.tryAgain}
          </Button>
        </div>
      ) : (
        <LoadingState lines={1} />
      )}
    </Field>
  );
}
