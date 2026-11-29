import { Callout } from "../../components/Callout";
import { RESTART_COMMAND } from "../../components/RestartHub";
import { useMessages } from "../../lib/i18n";
import { onboardingMessages } from "./Onboarding.messages";

/** Where the hub cannot restart itself (no supervisor said it may): the
 * command, and the promise that the wizard notices when it is back. */
export function RestartByHand() {
  const t = useMessages(onboardingMessages);
  return (
    <Callout tone="info" title={t.restartByHandTitle}>
      <p>{t.restartByHandText(<code>{RESTART_COMMAND}</code>)}</p>
      <p>{t.restartByHandContinues}</p>
    </Callout>
  );
}
