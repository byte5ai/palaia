import { Outlet, useOutletContext } from "react-router-dom";

import { PageHeader } from "../components/PageHeader";
import { TabLinks } from "../components/TabLinks";
import type { EventStreamState } from "../lib/events";
import { useMessages } from "../lib/i18n";
import { aiAppsMessages } from "./AiApps.messages";

/** AI apps: the apps you connect, and the live sessions of agents that
 * registered with palaia. Each tab is its own address. */
export function AiApps() {
  const t = useMessages(aiAppsMessages);
  const stream = useOutletContext<EventStreamState>();
  return (
    <div className="stack">
      <PageHeader
        title={t.title}
        description={t.description}
      />
      <TabLinks
        label={t.title}
        items={[
          { to: "/apps", label: t.apps, end: true },
          { to: "/apps/sessions", label: t.liveSessions },
        ]}
      />
      <Outlet context={stream} />
    </div>
  );
}
