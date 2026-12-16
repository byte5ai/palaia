import { LoadingState } from "../components/EmptyState";
import { useMessages } from "../lib/i18n";
import { screenLoadingMessages } from "./ScreenLoading.messages";

/** What a lazily loaded screen shows while its code is on its way (issue
 * 406): grey lines after 300 ms, and "Loading this screen…" for screen
 * readers (and for tests that wait for it to go away). */
export function ScreenLoading() {
  const t = useMessages(screenLoadingMessages);
  return <LoadingState label={t.label} />;
}
