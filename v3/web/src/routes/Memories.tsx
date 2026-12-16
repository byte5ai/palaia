import { Outlet, useOutletContext } from "react-router-dom";

import { LinkButton } from "../components/Button";
import { PageHeader } from "../components/PageHeader";
import { TabLinks } from "../components/TabLinks";
import type { EventStreamState } from "../lib/events";
import { useMessages } from "../lib/i18n";
import { memoriesMessages } from "./Memories.messages";

/** Memories: Browse (the notes) and Needs review (what palaia asks you to
 * decide). Each tab is its own address. */
export function Memories() {
  const t = useMessages(memoriesMessages);
  const stream = useOutletContext<EventStreamState>();
  return (
    <div className="stack">
      <PageHeader
        title={t.title}
        description={t.description}
        actions={<LinkButton to="/memories/import">{t.import}</LinkButton>}
      />
      <TabLinks
        label={t.title}
        items={[
          { to: "/memories", label: t.browse, end: true },
          { to: "/memories/review", label: t.needsReview },
          { to: "/memories/consolidation", label: t.consolidation },
        ]}
      />
      <Outlet context={stream} />
    </div>
  );
}
